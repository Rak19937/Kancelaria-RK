"""Recoverable document writes: durable intent before publish, never remove old bytes before commit.

The SQLite database is the commit authority. An interrupted write is resolved by
checking references, not by guessing whether a Python context manager completed.
Only files explicitly recorded by this transaction may be cleaned up.
"""
from __future__ import annotations
import json, os, uuid, shutil
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from rk_core.files import atomic_write_bytes, sync_parent, durable_replace
from rk_core.data_guard import data_guard
from rk_core.safe_paths import open_regular, checked, checked_chain


def _relative(root, path):
    root=Path(root);path=Path(path)
    # Reject symlinks even when their targets remain inside the managed tree.
    relative=path.relative_to(root)
    checked_chain(root,missing=True)
    probe=root
    for part in relative.parts:
        probe=probe/part;checked(probe,missing=True)
    p = path.resolve().relative_to(root.resolve())
    if Path(root).name=='projekty_pism':
        if not p.parts or len(p.parts)>2 or (len(p.parts)==2 and not (p.parts[0].startswith('wersje_') and p.parts[0][7:].isdigit())): raise ValueError('Niedozwolona ścieżka projektu')
        return p.as_posix()
    if len(p.parts)<2 or not (p.parts[0].startswith('sprawa_') and p.parts[0][7:].isdigit() or p.parts[0]=='_inbox') or any(x in ('.','..') for x in p.parts):
        raise ValueError('Niedozwolona ścieżka transakcji dokumentów')
    return p.as_posix()


def _referenced(con, rel, root):
    if Path(root).name=='projekty_pism':
        return any(con.execute(f"SELECT 1 FROM {table} WHERE stored_name=?",(rel,)).fetchone() for table in ('writing_projects','draft_versions'))
    folder, _, name = rel.partition('/')
    if folder=='_inbox': return bool(con.execute("SELECT 1 FROM inbox_items WHERE status='pending' AND stored_name=?",(name,)).fetchone())
    cid = int(folder.removeprefix('sprawa_'))
    if con.execute('SELECT 1 FROM documents WHERE case_id=? AND stored_name=?', (cid,name)).fetchone(): return True
    if con.execute('SELECT 1 FROM document_versions v JOIN documents d ON d.id=v.document_id WHERE d.case_id=? AND v.stored_name=?',(cid,name)).fetchone(): return True
    # The recycle bin is also an owner of a document file.
    for row in con.execute("SELECT payload_json FROM recycle_bin WHERE entity_type='document' AND case_id=?",(cid,)):
        payload=json.loads(row[0])
        if payload.get('stored_name') == name or any(v.get('stored_name')==name for v in payload.get('_rk_versions',[])): return True
    return False


def _resolve(db, root, journal):
    checked_chain(journal)
    with open_regular(journal) as f:raw=f.read(4*1024*1024+1)
    if len(raw)>4*1024*1024:raise RuntimeError('Dziennik przekracza limit')
    meta=json.loads(raw)
    if meta.get('format') != 1 or not isinstance(meta.get('paths'),list): raise RuntimeError('Uszkodzony dziennik dokumentów')
    with db() as con:
        validated=[]
        for rel in meta['paths']:
            if not isinstance(rel,str) or _relative(root,root/rel)!=rel: raise RuntimeError('Nieprawidłowy dziennik dokumentów')
            path=root/rel
            referenced=_referenced(con,rel,root)
            if referenced and not path.is_file(): raise RuntimeError('Brak zatwierdzonego pliku; zachowano dziennik i stare dane.')
            validated.append((path,referenced))
        for path,referenced in validated:
            path.with_name(path.name+'.rk_stage_'+journal.stem).unlink(missing_ok=True)
            if not referenced: path.unlink(missing_ok=True)
    journal.unlink(); sync_parent(journal)


def recover_file_transactions(db, root):
    root=Path(root); folder=root.parent/('.rk_draft_transactions' if root.name=='projekty_pism' else '.rk_file_transactions')
    with data_guard():
        checked_chain(folder,missing=True)
        if folder.is_dir():
            for journal in sorted(folder.glob('*.json')): _resolve(db,root,journal)


class FileTransaction:
    def __init__(self, root):
        self.root=Path(root); self.journal=self.root.parent/('.rk_draft_transactions' if root.name=='projekty_pism' else '.rk_file_transactions')/f'{uuid.uuid4().hex}.json'; self.paths=[]
    def _record(self,path):
        rel=_relative(self.root,path)
        if rel not in self.paths:
            self.paths.append(rel)
            checked_chain(self.journal,missing=True)
            atomic_write_bytes(self.journal,json.dumps({'format':1,'paths':self.paths}).encode())
    def write(self,path,data):
        path=Path(path)
        if path.exists(): raise FileExistsError(path)
        self._record(path)
        tmp=path.with_name(path.name+'.rk_stage_'+self.journal.stem)
        path.parent.mkdir(parents=True,exist_ok=True)
        try:
            with tmp.open('xb') as f: f.write(data); f.flush(); os.fsync(f.fileno())
            durable_replace(tmp,path); sync_parent(path)
        finally: tmp.unlink(missing_ok=True)
    def copy(self,source,path):
        path=Path(path)
        if path.exists(): raise FileExistsError(path)
        self._record(path)
        # Stream large version files instead of allocating them in RAM.
        tmp=path.with_name(path.name+'.rk_stage_'+self.journal.stem)
        path.parent.mkdir(parents=True,exist_ok=True)
        try:
            with open_regular(source) as src, tmp.open('xb') as dst:
                shutil.copyfileobj(src,dst); dst.flush(); os.fsync(dst.fileno())
            durable_replace(tmp,path); sync_parent(path)
        finally: tmp.unlink(missing_ok=True)
    def retire(self,path): self._record(path)


@contextmanager
def document_transaction(db, root):
    with data_guard():
        tx=FileTransaction(root)
        try:
            with db() as con: yield con,tx
        finally:
            if tx.journal.exists(): _resolve(db,Path(root),tx.journal)
