"""OS-backed exclusive data directory lease. Never delete the lock inode.

The kernel releases the handle when a process dies. This is a local-filesystem
contract; network shares and older programs that ignore the lease are unsupported.
"""
from __future__ import annotations
import os
from pathlib import Path

class LeaseBusy(RuntimeError): pass

class DataLease:
    def __init__(self, directory):
        from rk_core.safe_paths import checked_chain
        checked_chain(directory,missing=True)
        self.directory=Path(directory).resolve(); self.handle=None
    def acquire(self):
        self.directory.mkdir(parents=True,exist_ok=True)
        from rk_core.safe_paths import checked_chain
        lock=self.directory/'.rk_data_lease';checked_chain(lock,missing=True)
        f=lock.open('a+b')
        try:
            if os.name=='nt':
                import msvcrt
                # Windows supports locking beyond EOF; ensure a stable byte.
                f.seek(0,2)
                if f.tell()==0: f.write(b'\0'); f.flush()
                f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            f.close(); raise LeaseBusy(f'Katalog danych jest zajęty: {self.directory}') from exc
        self.handle=f; return self
    def release(self):
        if self.handle is not None:
            self.handle.close(); self.handle=None
    def __enter__(self): return self.acquire()
    def __exit__(self,*args): self.release()
