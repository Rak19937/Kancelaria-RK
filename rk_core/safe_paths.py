"""Managed storage rejects links, reparse points, special files and hard links.
Local filesystem under the RK lease; not a sandbox against hostile OS users.
"""
from pathlib import Path
import os, stat, shutil
from contextlib import contextmanager


def checked(path, *, missing=False):
    p=Path(path)
    try: st=p.lstat()
    except FileNotFoundError:
        if missing: return None
        raise
    if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:
        raise RuntimeError('Dowiązanie lub reparse point: '+str(p))
    if not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
        raise RuntimeError('Niedozwolony typ pliku: '+str(p))
    if stat.S_ISREG(st.st_mode) and st.st_nlink!=1:
        raise RuntimeError('Dowiązanie twarde: '+str(p))
    return st


def checked_chain(path, *, missing=False):
    p=Path(path).absolute()
    if '..' in p.parts:raise RuntimeError('Niedozwolony element ścieżki')
    for parent in reversed(p.parents):
        st=checked(parent,missing=missing)
        if st is not None and not stat.S_ISDIR(st.st_mode):raise RuntimeError('Nieprawidłowy katalog nadrzędny')
    return checked(p,missing=missing)


def tree(root):
    root=Path(root); st=checked_chain(root,missing=True)
    if st is None:return
    if not stat.S_ISDIR(st.st_mode):raise RuntimeError('Oczekiwano katalogu: '+str(root))
    for child in sorted(root.iterdir(),key=lambda p:p.name):
        st=checked(child)
        yield child,st
        if stat.S_ISDIR(st.st_mode):yield from tree(child)


@contextmanager
def open_regular(src):
    src=Path(src);before=checked_chain(src)
    if not stat.S_ISREG(before.st_mode):raise RuntimeError('Oczekiwano pliku: '+str(src))
    fd=os.open(src,os.O_RDONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0))
    with os.fdopen(fd,'rb') as f:
        opened=os.fstat(f.fileno())
        if not os.path.samestat(before,opened):raise RuntimeError('Plik zmienił się przed odczytem')
        yield f
        after=checked_chain(src);end=os.fstat(f.fileno())
        sig=lambda st:(st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_nlink)
        if not os.path.samestat(opened,after) or sig(before)!=sig(after) or sig(opened)!=sig(end):raise RuntimeError('Plik zmienił się podczas odczytu')


def copy_file(src,dst):
    dst=Path(dst);checked_chain(dst.parent)
    with open_regular(src) as f, dst.open('xb') as out:
        shutil.copyfileobj(f,out);out.flush();os.fsync(out.fileno())
    from rk_core.files import sync_parent
    sync_parent(dst)
    return dst


def copy_tree(src,dst):
    src,dst=Path(src),Path(dst)
    entries=list(tree(src)) # reject all links before any source bytes copied
    checked_chain(dst,missing=True)
    dst.mkdir(parents=True,exist_ok=False)
    for p,st in entries:
        dest=dst/p.relative_to(src)
        # Recheck ancestors before opening; no hostile concurrent OS-user guarantee.
        for parent in (p,*p.parents):
            checked(parent)
            if parent==src:break
        if stat.S_ISDIR(st.st_mode):dest.mkdir()
        else:copy_file(p,dest)
    from rk_core.files import sync_parent
    for p,st in reversed(entries):
        if stat.S_ISDIR(st.st_mode):sync_parent(dst/p.relative_to(src))
    sync_parent(dst)
    return dst


def check_db_path(path):
    p=Path(path)
    checked_chain(p.parent,missing=True)
    for f in (p,*(Path(str(p)+s) for s in ('-wal','-shm','-journal'))):
        st=checked(f,missing=True)
        if st is not None and not stat.S_ISREG(st.st_mode):raise RuntimeError('Nieprawidłowy plik SQLite: '+str(f))
