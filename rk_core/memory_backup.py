"""Consistent SQLite backup via an in-memory destination; no plaintext temp file."""
from contextlib import closing
from pathlib import Path
import sqlite3
from rk_core.safe_paths import check_db_path


def sqlite_snapshot_bytes(path):
    path=Path(path);check_db_path(path)
    if not path.is_file():raise FileNotFoundError('Brak bazy źródłowej')
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=15)) as source:
        with closing(sqlite3.connect(':memory:')) as target:
            source.backup(target)
            # SQLite backup may copy WAL header flags. Normalize serialized image for standalone use.
            if target.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
                raise RuntimeError('Kopia SQLite w pamięci nie przeszła integrity_check')
            raw=target.serialize()
    if raw[:16]!=b'SQLite format 3\x00' or len(raw)<100:
        raise RuntimeError('Nieprawidłowy obraz SQLite')
    # Header bytes 18/19 are read/write format versions; a complete backup has no external WAL.
    if raw[18:20]==b'\x02\x02': raw=raw[:18]+b'\x01\x01'+raw[20:]
    return raw
