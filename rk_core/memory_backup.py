"""Bounded SQLite snapshot, no application-created plaintext disk destination."""
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
import time
from rk_core.safe_paths import check_db_path

# Bound DB images independently of the ZIP upload limit. Encryption and
# serialization require additional memory; never silently spill to disk.
MAX_DATABASE_BYTES = 128 * 1024 * 1024

@contextmanager
def snapshot_connection(path, *, max_bytes=MAX_DATABASE_BYTES, timeout=30):
    path=Path(path);check_db_path(path)
    if not path.is_file():raise FileNotFoundError('Brak bazy źródłowej')
    if not 4096 <= max_bytes <= MAX_DATABASE_BYTES:raise ValueError('Niedozwolony limit kopii SQLite')
    deadline=time.monotonic()+timeout
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)) as source:
        source.execute('PRAGMA trusted_schema=OFF')
        page_size=source.execute('PRAGMA page_size').fetchone()[0]
        if source.execute('PRAGMA page_count').fetchone()[0]*page_size>max_bytes:
            raise RuntimeError('Baza przekracza limit bezpiecznej kopii w pamięci.')
        with closing(sqlite3.connect(':memory:')) as target:
            target.execute('PRAGMA temp_store=MEMORY')
            target.execute('PRAGMA trusted_schema=OFF')
            def progress(status,remaining,total):
                if total*page_size>max_bytes:raise RuntimeError('Baza przekracza limit bezpiecznej kopii w pamięci.')
                if time.monotonic()>=deadline:raise TimeoutError('Przekroczono czas kopiowania SQLite.')
            source.backup(target,pages=128,progress=progress,sleep=.05)
            if target.execute('PRAGMA page_count').fetchone()[0]*target.execute('PRAGMA page_size').fetchone()[0]>max_bytes:
                raise RuntimeError('Baza przekracza limit bezpiecznej kopii w pamięci.')
            yield target


def serialized_image(con, *, max_bytes=MAX_DATABASE_BYTES):
    if con.execute('PRAGMA page_count').fetchone()[0]*con.execute('PRAGMA page_size').fetchone()[0]>max_bytes:
        raise RuntimeError('Baza przekracza limit bezpiecznej kopii w pamięci.')
    if con.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
        raise RuntimeError('Kopia SQLite w pamięci nie przeszła integrity_check')
    if con.execute('PRAGMA foreign_key_check').fetchone() is not None:
        raise RuntimeError('Kopia SQLite narusza klucze obce.')
    raw=con.serialize()
    if raw[:16]!=b'SQLite format 3\x00' or not 100<=len(raw)<=max_bytes:
        raise RuntimeError('Nieprawidłowy obraz SQLite')
    if raw[18:20]==b'\x02\x02':raw=raw[:18]+b'\x01\x01'+raw[20:]
    return raw


def sqlite_snapshot_bytes(path, *, max_bytes=MAX_DATABASE_BYTES):
    with snapshot_connection(path,max_bytes=max_bytes) as target:
        return serialized_image(target,max_bytes=max_bytes)
