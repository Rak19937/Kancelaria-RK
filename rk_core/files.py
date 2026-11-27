"""Durable file replacement; Windows uses MoveFileExW with WRITE_THROUGH."""
from __future__ import annotations
import os
import uuid
from pathlib import Path


def sync_parent(path: Path) -> None:
    # Windows has no portable directory-fsync contract. durable_replace uses
    # WRITE_THROUGH instead; deletion and device cache durability remain gated.
    if os.name == 'nt': return
    fd=os.open(str(Path(path).parent),os.O_RDONLY | getattr(os,'O_DIRECTORY',0))
    try: os.fsync(fd)
    finally: os.close(fd)


def durable_replace(src, dst):
    src,dst=Path(src),Path(dst)
    if os.name=='nt':
        import ctypes
        from ctypes import wintypes
        fn=ctypes.WinDLL('kernel32',use_last_error=True).MoveFileExW
        fn.argtypes=(wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.DWORD)
        fn.restype=wintypes.BOOL
        # No COPY_ALLOWED: a cross-volume move must fail, not copy/delete.
        if not fn(str(src.absolute()),str(dst.absolute()),0x1|0x8):
            raise ctypes.WinError(ctypes.get_last_error())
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
