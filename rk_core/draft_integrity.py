"""Persisted hashes of project attachments and immutable versions."""
from pathlib import Path, PurePosixPath
from rk_core.safe_paths import checked
from rk_core.snapshot_consistency import sha256_file


def attachment_hash(root,name):
    if not name:return ''
    if '\\' in name or ':' in name or any(x in ('','.','..') for x in name.split('/')):raise RuntimeError('Nieprawidłowa ścieżka projektu')
    p=Path(root)
    checked(p)
    for part in PurePosixPath(name).parts:
        p=p/part;checked(p)
    if not p.is_file():raise RuntimeError('Brak pliku projektu')
    return sha256_file(p)


def verify_attachment(root,name,digest):
    if attachment_hash(root,name)!=str(digest or ''):raise RuntimeError('Niezgodna suma projektu pisma')
    return str(digest or '')


def migrate_hashes(con,root):
    # Only the one-time schema migration may establish baseline hashes for legacy data.
    for table in ('writing_projects','draft_versions'):
        cols={r[1] for r in con.execute(f'PRAGMA table_info({table})')}
        if 'file_hash' not in cols:
            con.execute(f"ALTER TABLE {table} ADD COLUMN file_hash TEXT NOT NULL DEFAULT ''")
            for row in con.execute(f'SELECT id,stored_name FROM {table}').fetchall():
                con.execute(f'UPDATE {table} SET file_hash=? WHERE id=?',(attachment_hash(root,row[1]),row[0]))
        for row in con.execute(f'SELECT stored_name,file_hash FROM {table}'):
            verify_attachment(root,row[0],row[1])
