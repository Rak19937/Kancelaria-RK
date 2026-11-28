"""Backup contract and bounded, verified encrypted writes.
No automatic plaintext fallback, even on an unconfigured installation.
Explicit legacy exports and transactional recovery evidence are separate.
"""
from pathlib import Path
from datetime import datetime
import io
from rk_core.safe_paths import checked_chain, open_regular
from rk_core.files import atomic_write_bytes
from rk_core.memory_backup import sqlite_snapshot_bytes, MAX_DATABASE_BYTES

MAX_ENCRYPTED_DATABASE_BYTES = MAX_DATABASE_BYTES * 2 + 1024 * 1024


def backup_ok(result):
    return isinstance(result,(tuple,list)) and len(result)==2 and bool(result[0]) and result[0] not in ('błąd','—','pominięto') and bool(result[1])


def require_backup_result(result):
    if not backup_ok(result):
        raise RuntimeError('Nie potwierdzono wykonania kopii bezpieczeństwa. Operację przerwano.')
    return result


def read_bounded(path, maximum):
    with open_regular(path) as stream:
        raw=stream.read(maximum+1)
    if len(raw)>maximum:raise RuntimeError('Plik kopii przekracza bezpieczny limit rozmiaru.')
    return raw


def checked_write(path, data):
    path=Path(path)
    if checked_chain(path,missing=True) is not None:raise FileExistsError("Nie nadpisano istniejącej kopii bezpieczeństwa.")
    atomic_write_bytes(path,data)
    if read_bounded(path,len(data))!=data:raise RuntimeError('Nie potwierdzono zapisanych bajtów kopii.')


def write_encrypted_database(source,dest,secret,encrypt,decrypt):
    if not isinstance(secret,str) or len(secret)<12:
        raise RuntimeError('Automatyczne kopie wymagają dostępnego klucza (minimum 12 znaków). Nie utworzono jawnej kopii.')
    raw=sqlite_snapshot_bytes(source)
    encrypted=encrypt(raw,secret)
    if len(encrypted)>MAX_ENCRYPTED_DATABASE_BYTES or decrypt(encrypted,secret)!=raw:
        raise RuntimeError('Nie potwierdzono szyfrowania kopii.')
    checked_write(dest,encrypted)
    return datetime.fromtimestamp(Path(dest).stat().st_mtime).strftime('%d.%m.%Y %H:%M'),str(dest)


class BoundedBytesIO(io.BytesIO):
    def __init__(self, maximum):
        super().__init__();self.maximum=maximum
    def write(self,data):
        if self.tell()+len(data)>self.maximum:raise RuntimeError('Archiwum przekracza limit bezpiecznej kopii w pamięci.')
        return super().write(data)
