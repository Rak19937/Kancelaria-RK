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
from rk_core.memory_backup import snapshot_connection, serialized_image, MAX_DATABASE_BYTES
from rk_core.backup_policy import BoundedBytesIO
from rk_core.safe_paths import tree, check_db_path, open_regular
import stat

MAX_MEMBER = 256 * 1024 * 1024  # existing restore limit for attachments
MAX_UNPACKED = 2 * 1024**3
MAX_ZIP = 256 * 1024**2
MAX_MEMBERS = 25000


def _columns(con, table):
    return {r[1] for r in con.execute(f'PRAGMA table_info({table})')}


def expected_file_records(con):
    """Existing table references, including compatible legacy schemas."""
    def records(table, sql, prefix, required):
        cols=_columns(con,table)
        if not cols: return
        if not set(required)<=cols: raise RuntimeError('Nieobsługiwany schemat tabeli '+table)
        for row in con.execute(sql.format(hash='file_hash' if 'file_hash' in cols else "''")):
            *parts,digest=row
            parts=[str(x) for x in parts]
            for p in parts:
                if not p or '\\' in p or ':' in p or p.startswith('/') or any(x in ('.','..','') for x in p.split('/')):
                    raise RuntimeError('Nieprawidłowa ścieżka w bazie snapshotu')
            yield prefix+'/'.join(parts),str(digest or '').lower()
    yield from records('documents',"SELECT 'sprawa_' || case_id,stored_name,{hash} FROM documents WHERE stored_name<>''",'dokumenty/',('case_id','stored_name'))
    yield from records('document_versions',"SELECT 'sprawa_' || d.case_id,v.stored_name,"+('v.file_hash' if 'file_hash' in _columns(con,'document_versions') else "''")+" FROM document_versions v JOIN documents d ON d.id=v.document_id WHERE v.stored_name<>''",'dokumenty/',('document_id','stored_name'))
    # Draft hashes (schema 334) identify stored bytes; legacy backups lack them.
    yield from records('writing_projects',"SELECT stored_name,{hash} FROM writing_projects WHERE stored_name<>''",'projekty_pism/',('stored_name',))
    yield from records('draft_versions',"SELECT stored_name,{hash} FROM draft_versions WHERE stored_name<>''",'projekty_pism/',('stored_name',))
    yield from records('dev3_vault_files',"SELECT stored_name,'' FROM dev3_vault_files WHERE stored_name<>''",'dokumenty/_vault/',('stored_name',))
    yield from records('inbox_items',"SELECT stored_name,{hash} FROM inbox_items WHERE status='pending' AND stored_name<>''",'dokumenty/_inbox/',('stored_name','status'))


    if _columns(con,'recycle_bin'):
        for row in con.execute("SELECT payload_json FROM recycle_bin WHERE entity_type='document'"):
            item=json.loads(row[0]); name=item.get('stored_name'); cid=item.get('case_id')
            if name and cid:
                if not str(cid).isdigit() or '\\' in name or ':' in name or any(x in ('.','..','') for x in name.split('/')):
                    raise RuntimeError('Nieprawidłowa ścieżka dokumentu w koszu')
                yield f'dokumenty/sprawa_{cid}/{name}',str(item.get('file_hash') or '').lower()
            for version in item.get('_rk_versions',[]):
                name=version['stored_name']
                if not str(cid).isdigit() or not name or '\\' in name or ':' in name or any(x in ('.','..','') for x in name.split('/')):
                    raise RuntimeError('Nieprawidłowa ścieżka wersji dokumentu w koszu')
                yield f'dokumenty/sprawa_{cid}/{name}',str(version.get('file_hash') or '').lower()


def expected_files(con):
    yield from (name for name,_ in expected_file_records(con))


def verify_restorable_database(db_path, archive_names, hashes=None, *, max_schema=None):
    from rk_core.db_identity import check_identity
    from rk_core.schema_version import SCHEMA_VERSION
    if isinstance(db_path,sqlite3.Connection):
        manager=contextlib.nullcontext(db_path)
    else:
        check_db_path(db_path)
        manager=contextlib.closing(sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro",uri=True))
    with manager as con:
        con.execute('PRAGMA trusted_schema=OFF')
        check_identity(con, SCHEMA_VERSION if max_schema is None else max_schema)
        if max_schema is not None and con.execute('PRAGMA user_version').fetchone()[0]>max_schema:
            raise RuntimeError('Baza korzysta z nowszego schematu')
        if con.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise RuntimeError('Snapshot: błąd integralności SQLite')
        if con.execute('PRAGMA foreign_key_check').fetchone() is not None:
            raise RuntimeError('Snapshot: naruszenie kluczy obcych')
        if _columns(con,'dev5_vault_journal') and con.execute('SELECT 1 FROM dev5_vault_journal LIMIT 1').fetchone():
            raise RuntimeError('Snapshot: niedokończona transakcja sejfu')
        if con.execute("PRAGMA user_version").fetchone()[0]>=334:
            for table in ("writing_projects","draft_versions"):
                if con.execute(f"SELECT 1 FROM {table} WHERE stored_name<>'' AND (file_hash IS NULL OR length(file_hash)<>64 OR file_hash GLOB '*[^0-9a-f]*')").fetchone():
                    raise RuntimeError("Brak prawidłowej sumy projektu pisma")
        records=list(expected_file_records(con))
        missing=sorted({name for name,_ in records}-set(archive_names))
        if missing: raise RuntimeError(f'Niekompletny snapshot: brak {len(missing)} plików. Pierwszy: {missing[0]}')
        if hashes is not None:
            for name,digest in records:
                if digest and hashes.get(name)!=digest:
                    raise RuntimeError('Niezgodna suma dokumentu z bazą: '+name)


def sha256_file(path):
    h=hashlib.sha256()
    with open_regular(path) as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()


def inventory_hashes(db_path, docs, drafts):
    check_db_path(db_path)
    files=_files(((Path(docs),'dokumenty'),(Path(drafts),'projekty_pism')))
    return {'sprawnik.sqlite3':sha256_file(db_path), **{name:sha256_file(row[0]) for name,row in files.items()}}


def verify_data_tree(db_path, docs, drafts, *, max_schema, expected=None):
    hashes=inventory_hashes(db_path,docs,drafts)
    if expected is not None and hashes != expected:
        raise RuntimeError('Przygotowany stan zmienił się od chwili weryfikacji')
    verify_restorable_database(db_path,hashes,hashes,max_schema=max_schema)
    return hashes


def _files(roots):
    result = {}
    for root, prefix in roots:
        for f, st in tree(root):
            if stat.S_ISREG(st.st_mode):
                arc = prefix + '/' + f.relative_to(root).as_posix()
                if '\\' in arc or ':' in arc or '..' in PurePosixPath(arc).parts:
                    raise RuntimeError('Niedozwolona nazwa pliku')
                if st.st_size > MAX_MEMBER:
                    raise RuntimeError(f'Plik przekracza limit przywracania: {f.name}')
                result[arc] = (f, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    return result


def capture_snapshot(*, db_path, data_dir, files_dir, drafts_dir, sqlite_backup,
                     version, schema_version, stamp, temporary_name):
    """Authenticated-format ZIP, with a bounded in-memory DB snapshot.

    sqlite_backup is an optional dependency-injection hook used by synthetic
    tests; it receives a memory connection, never a plaintext path.
    data_dir and temporary_name remain accepted for API compatibility.
    """
    with data_guard():
        roots=((files_dir,'dokumenty'),(drafts_dir,'projekty_pism'))
        before=_files(roots)
        if len(before)+1>MAX_MEMBERS:raise RuntimeError('Za dużo plików do przywrócenia')
        with snapshot_connection(db_path) as con:
            if sqlite_backup is not None:sqlite_backup(db_path,con)
            con.execute('PRAGMA secure_delete=ON')
            with con:
                con.execute('DELETE FROM user_sessions')
                con.execute("DELETE FROM app_settings WHERE key IN ('backup_key_dpapi','backup_key_verifier','cloud_token')")
            # Deleted tokens must not survive in free pages of the exported DB.
            con.execute('VACUUM')
            if con.execute('PRAGMA foreign_key_check').fetchone() is not None:
                raise RuntimeError('Snapshot: naruszenie kluczy obcych')
            missing=sorted(set(expected_files(con))-set(before))
            if missing:raise RuntimeError(f'Brak {len(missing)} plików powiązanych z bazą. Pierwszy: {missing[0]}')
            image=serialized_image(con)
        if len(image)+sum(x[1] for x in before.values())>MAX_UNPACKED:raise RuntimeError('Snapshot przekracza limit przywracania')
        out=BoundedBytesIO(MAX_ZIP)
        hashes={'sprawnik.sqlite3':hashlib.sha256(image).hexdigest()}
        with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('sprawnik.sqlite3',image)
            for name,(f,_,_,_) in before.items():
                h=hashlib.sha256()
                with open_regular(f) as src,z.open(name,'w',force_zip64=True) as dst:
                    for chunk in iter(lambda:src.read(1024*1024),b''):
                        h.update(chunk);dst.write(chunk)
                hashes[name]=h.hexdigest()
            with contextlib.closing(sqlite3.connect(':memory:')) as check:
                check.deserialize(image)
                verify_restorable_database(check,hashes,hashes,max_schema=schema_version)
            if before!=_files(roots):raise RuntimeError('Dane zmieniły się podczas snapshotu. Ponów operację po zamknięciu edytorów.')
            meta={'format':'RK-KANCELARIA-DATA-SNAPSHOT','version':1,'app_version':version,'schema_version':schema_version,'created_at':stamp,'file_sha256':hashes}
            z.writestr('snapshot.json',json.dumps(meta,ensure_ascii=False,indent=2))
        raw=out.getvalue()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            from rk_dev5_snapshot import validate_snapshot_members
            validate_snapshot_members(z)
            for name,digest in hashes.items():
                h=hashlib.sha256()
                with z.open(name) as src:
                    for chunk in iter(lambda:src.read(1024*1024),b''):h.update(chunk)
                if h.hexdigest()!=digest:raise RuntimeError('Błąd weryfikacji snapshotu: '+name)
        return raw
