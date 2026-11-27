"""Durable file replacement; Windows uses MoveFileExW with WRITE_THROUGH."""
from __future__ import annotations
import os
import uuid
import time
from pathlib import Path


def sync_parent(path: Path) -> None:
    # Windows has no portable directory-fsync contract. durable_replace uses
    # WRITE_THROUGH instead; deletion and device cache durability remain gated.
    if os.name == 'nt': return
    fd=os.open(str(Path(path).parent),os.O_RDONLY | getattr(os,'O_DIRECTORY',0))
    try: os.fsync(fd)
    finally: os.close(fd)


def _move_with_retry(move, last_error, win_error, src, dst, *, sleep=time.sleep):
    """Retry only transient Windows sharing/locking errors; never copy/delete."""
    delays=(0.05,0.10,0.20,0.40)
    for attempt in range(len(delays)+1):
        if move(src,dst,0x1|0x8):return
        code=last_error()
        if code not in (32,33) or attempt==len(delays):
            raise win_error(code)
        sleep(delays[attempt])


def durable_replace(src, dst):
    src,dst=Path(src),Path(dst)
    if os.name=='nt':
        import ctypes
        from ctypes import wintypes
        fn=ctypes.WinDLL('kernel32',use_last_error=True).MoveFileExW
        fn.argtypes=(wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.DWORD)
        fn.restype=wintypes.BOOL
        # No COPY_ALLOWED: a cross-volume move must fail, not copy/delete.
        try:
            _move_with_retry(fn,ctypes.get_last_error,ctypes.WinError,str(src.absolute()),str(dst.absolute()))
        except OSError as exc:
            exc.add_note(f'MoveFileExW WRITE_THROUGH: {src} -> {dst}')
            raise
    else:
        os.replace(src,dst)
        sync_parent(dst)
        if src.parent!=dst.parent: sync_parent(src)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_name(path.name+f'.tmp_{uuid.uuid4().hex}')
    try:
        with tmp.open('xb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        durable_replace(tmp,path)
    finally:
        try: tmp.unlink(missing_ok=True)
        except OSError: pass
