"""Consistency checks for a portable snapshot; fail closed on missing files."""
from __future__ import annotations
import contextlib
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import sqlite3
import zipfile
from rk_core.data_guard import data_guard

MAX_MEMBER = 256 * 1024 * 1024  # existing restore limit for attachments
MAX_UNPACKED = 2 * 1024**3
MAX_ZIP = 512 * 1024**2
MAX_MEMBERS = 25000


def expected_files(con):
    """References verified for the current schema; no guessing missing tables."""
    def names(sql, prefix):
        for row in con.execute(sql):
            parts = [str(x) for x in row]
            for p in parts:
                if not p or '\\' in p or ':' in p or p.startswith('/') or any(x in ('.','..','') for x in p.split('/')):
                    raise RuntimeError('Nieprawidłowa ścieżka w bazie snapshotu')
            yield prefix + '/'.join(parts)
    yield from names("SELECT 'sprawa_' || case_id,stored_name FROM documents WHERE stored_name<>''", 'dokumenty/')
    yield from names("SELECT 'sprawa_' || d.case_id,v.stored_name FROM document_versions v JOIN documents d ON d.id=v.document_id WHERE v.stored_name<>''", 'dokumenty/')
    yield from names("SELECT stored_name FROM writing_projects WHERE stored_name<>''", 'projekty_pism/')
    yield from names("SELECT stored_name FROM draft_versions WHERE stored_name<>''", 'projekty_pism/')
    yield from names("SELECT stored_name FROM dev3_vault_files WHERE stored_name<>''", 'dokumenty/_vault/')
    # Approved/discarded inbox records can outlive their staging file.
    yield from names("SELECT stored_name FROM inbox_items WHERE status='pending' AND stored_name<>''", 'dokumenty/_inbox/')


def verify_restorable_database(db_path, archive_names):
    with contextlib.closing(sqlite3.connect(db_path)) as con:
        if con.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise RuntimeError('Snapshot: błąd integralności SQLite')
        if con.execute('PRAGMA foreign_key_check').fetchone() is not None:
            raise RuntimeError('Snapshot: naruszenie kluczy obcych')
        missing=sorted(set(expected_files(con))-set(archive_names))
        if missing:
            raise RuntimeError(f'Niekompletny snapshot: brak {len(missing)} plików. Pierwszy: {missing[0]}')


def _files(roots):
    result = {}
    for root, prefix in roots:
        if root.is_symlink():
            raise RuntimeError('Katalog snapshotu nie może być dowiązaniem')
        if not root.exists():
            continue
        for f in sorted(root.rglob('*')):
            if f.is_symlink() or (hasattr(f, 'is_junction') and f.is_junction()):
                raise RuntimeError(f'Dowiązanie w danych: {f.name}')
            if f.is_file():
                arc = prefix + '/' + f.relative_to(root).as_posix()
                if '\\' in arc or ':' in arc or '..' in PurePosixPath(arc).parts:
                    raise RuntimeError('Niedozwolona nazwa pliku')
                st = f.stat()
                if st.st_size > MAX_MEMBER:
                    raise RuntimeError(f'Plik przekracza limit przywracania: {f.name}')
                result[arc] = (f, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    return result


def capture_snapshot(*, db_path, data_dir, files_dir, drafts_dir, sqlite_backup,
                     version, schema_version, stamp, temporary_name):
    """Return a validated ZIP in the existing RK restore format.

    Hash the exact streamed bytes, not a second read of a changing file.
    Compare the complete inventory and metadata before/after copying. The
    process data lock covers DB snapshot and managed files together.
    """
    with data_guard():
        tmp = data_dir / temporary_name
        roots = ((files_dir, 'dokumenty'), (drafts_dir, 'projekty_pism'))
        try:
            before = _files(roots)
            if len(before) + 1 > MAX_MEMBERS:
                raise RuntimeError('Za dużo plików do przywrócenia')
            sqlite_backup(db_path, tmp)
            with contextlib.closing(sqlite3.connect(tmp)) as con:
                with con:
                    con.execute('DELETE FROM user_sessions')
                    con.execute("DELETE FROM app_settings WHERE key IN ('backup_key_dpapi','backup_key_verifier','cloud_token')")
                if con.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                    raise RuntimeError('Snapshot: błąd integralności SQLite')
                if con.execute('PRAGMA foreign_key_check').fetchone() is not None:
                    raise RuntimeError('Snapshot: naruszenie kluczy obcych')
                missing = sorted(set(expected_files(con)) - set(before))
                if missing:
                    raise RuntimeError(f'Brak {len(missing)} plików powiązanych z bazą. Pierwszy: {missing[0]}')
            db_size = tmp.stat().st_size
            if db_size > 1024**3 or db_size + sum(x[1] for x in before.values()) > MAX_UNPACKED:
                raise RuntimeError('Snapshot przekracza limit przywracania')
            out = io.BytesIO()
            hashes = {}
            with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED) as z:
                for name, f in [('sprawnik.sqlite3', tmp)] + [(n,x[0]) for n,x in before.items()]:
                    h = hashlib.sha256()
                    with f.open('rb') as src, z.open(name, 'w', force_zip64=True) as dst:
                        for chunk in iter(lambda: src.read(1024*1024), b''):
                            h.update(chunk); dst.write(chunk)
                    hashes[name] = h.hexdigest()
                if before != _files(roots):
                    raise RuntimeError('Dane zmieniły się podczas snapshotu. Ponów operację po zamknięciu edytorów.')
                meta = {'format':'RK-KANCELARIA-DATA-SNAPSHOT', 'version':1,
                        'app_version':version, 'schema_version':schema_version,
                        'created_at':stamp, 'file_sha256':hashes}
                z.writestr('snapshot.json', json.dumps(meta, ensure_ascii=False, indent=2))
            if out.tell() > MAX_ZIP:
                raise RuntimeError('ZIP przekracza limit przywracania 512 MB')
            raw = out.getvalue()
            # Reopen archive and confirm all streamed bytes match the manifest.
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for name, digest in hashes.items():
                    h = hashlib.sha256()
                    with z.open(name) as src:
                        for chunk in iter(lambda: src.read(1024*1024), b''):
                            h.update(chunk)
                    if h.hexdigest() != digest:
                        raise RuntimeError('Błąd weryfikacji snapshotu: '+name)
            return raw
        finally:
            tmp.unlink(missing_ok=True)
