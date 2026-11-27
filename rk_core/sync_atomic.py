"""Recoverable state replacement for RK Installed <-> Portable sync.

A SQLite DB and two document folders cannot be renamed atomically as one
filesystem operation. We stage all content, record a durable journal, and
restore the original state from a verified backup on any caught error. On a
power loss the journal blocks opening the potentially inconsistent database
until the backup has been restored offline.
"""
from __future__ import annotations

import json
import os
import shutil
import uuid
import sqlite3
from contextlib import closing
from pathlib import Path
from rk_core.files import sync_parent, atomic_write_bytes
from rk_core.snapshot_consistency import verify_data_tree
from rk_core.schema_version import SCHEMA_VERSION

JOURNAL='.rk_sync_incomplete.json'


class SyncRecoveryRequired(RuntimeError):
    pass


def pending_sync_journal(data_dir: Path) -> Path | None:
    p=Path(data_dir)/JOURNAL
    return p if p.exists() else None


def _journal_write(path: Path, data: dict) -> None:
    tmp=path.with_suffix('.tmp')
    try:
        with tmp.open('w',encoding='utf-8') as f:
            json.dump(data,f,ensure_ascii=False,indent=2)
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,path); sync_parent(path)
    finally:
        tmp.unlink(missing_ok=True)


def _sidecars(db):
    return [Path(str(db)+suffix) for suffix in ('-wal','-shm','-journal')]


def _quiesce_sqlite(db):
    """No live database handles are allowed during state replacement."""
    if db.exists():
        with closing(sqlite3.connect(db,timeout=2)) as con:
            row=con.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
            if row and row[0]: raise SyncRecoveryRequired('SQLite jest nadal zajęty (WAL).')
            mode=con.execute('PRAGMA journal_mode=DELETE').fetchone()[0]
            if mode.lower()!='delete': raise SyncRecoveryRequired('Nie udało się zamknąć WAL.')
    if any(p.exists() for p in _sidecars(db)):
        raise SyncRecoveryRequired('Pozostały pliki SQLite WAL/SHM/journal. Wymagane odzyskanie offline.')


def _quarantine_sidecars(db):
    # Used ONLY for recovery of an interrupted replacement under the data lease.
    for p in _sidecars(db):
        if p.exists(): os.replace(p,p.with_name(p.name+'.recovery_'+uuid.uuid4().hex))


MANIFEST = 'rk_backup_manifest.json'
ALL_DIRS = ('dokumenty','projekty_pism')


def _link(path):
    return path.is_symlink() or (hasattr(path,'is_junction') and path.is_junction())


def _state(root):
    root=Path(root)
    if _link(root): raise SyncRecoveryRequired('Dowiązanie katalogu danych.')
    db=root/'sprawnik.sqlite3'
    if _link(db): raise SyncRecoveryRequired('Dowiązanie bazy danych.')
    present={'db':db.is_file(), **{d:(root/d).is_dir() for d in ALL_DIRS}}
    for key,name in [('db','sprawnik.sqlite3'),*((d,d) for d in ALL_DIRS)]:
        if _link(root/name) or ((root/name).exists() and not present[key]): raise SyncRecoveryRequired('Nieprawidłowy element danych: '+name)
    if present['db']:
        if any(p.exists() for p in _sidecars(db)): raise SyncRecoveryRequired('Kopia ma niezamknięty WAL/SHM/journal.')
        hashes=verify_data_tree(db,root/'dokumenty',root/'projekty_pism',max_schema=SCHEMA_VERSION)
    else:
        # Empty installation only. No silent loss of unmanaged files.
        if any(p.is_file() for d in ALL_DIRS for p in (root/d).rglob('*')):
            raise SyncRecoveryRequired('Katalog ma dokumenty, ale nie ma bazy.')
        hashes={}
    return {'present':present,'sha256':hashes}


def seal_backup(backup):
    backup=Path(backup)
    db=backup/'sprawnik.sqlite3'
    if db.exists(): _quiesce_sqlite(db)
    state=_state(backup)
    atomic_write_bytes(backup/MANIFEST,json.dumps({'format':1,**state},sort_keys=True).encode('utf-8'))
    return state


def _verify_backup(backup, expected):
    backup=Path(backup)
    if not backup.is_dir() or _link(backup): raise SyncRecoveryRequired('Brak prawidłowej kopii awaryjnej.')
    path=backup/MANIFEST
    if not path.is_file() or _link(path): raise SyncRecoveryRequired('Brak manifestu kopii awaryjnej; wymagane odzyskanie ręczne z zachowaniem dziennika.')
    manifest=json.loads(path.read_text(encoding='utf-8'))
    if manifest != {'format':1,**expected} or _state(backup)!=expected:
        raise SyncRecoveryRequired('Niezgodny manifest lub uszkodzona kopia awaryjna.')
    return expected


def _copy_durable(src,dst):
    shutil.copy2(src,dst)
    with Path(dst).open('r+b') as f: f.flush();os.fsync(f.fileno())
    sync_parent(dst)


def restore_from_backup(destination, backup, expected, managed_dirs):
    """Validate before the first mutation, stage all bytes, then validate live state."""
    destination=Path(destination);backup=Path(backup)
    _verify_backup(backup,expected)
    if any(_link(destination/name) for name in ('sprawnik.sqlite3',*ALL_DIRS)):
        raise SyncRecoveryRequired('Dowiązanie w miejscu przywracania; dane nietknięte.')
    stage=destination/('.rk_rollback_'+uuid.uuid4().hex)
    stage.mkdir()
    try:
        for name in ('sprawnik.sqlite3',*ALL_DIRS):
            src=backup/name; dst=stage/name
            if src.is_file(): _copy_durable(src,dst)
            elif src.is_dir(): shutil.copytree(src,dst,copy_function=_copy_durable)
        if _state(stage)!=expected: raise SyncRecoveryRequired('Kopia rollback zmieniła się podczas kopiowania.')
        _verify_backup(backup,expected)
        db=destination/'sprawnik.sqlite3'
        _quarantine_sidecars(db)
        if expected['present']['db']:
            os.replace(stage/'sprawnik.sqlite3',db);sync_parent(db)
        else: db.unlink(missing_ok=True);sync_parent(db)
        for dirname in managed_dirs:
            target=destination/dirname
            if _link(target): raise SyncRecoveryRequired('Dowiązanie w miejscu przywracania.')
            if target.exists():shutil.rmtree(target)
            if expected['present'][dirname]:os.replace(stage/dirname,target)
            sync_parent(target)
        if _state(destination)!=expected: raise SyncRecoveryRequired('Odtworzony stan nie odpowiada kopii awaryjnej.')
    finally: shutil.rmtree(stage,ignore_errors=True)


def commit_staged(destination: Path, backup: Path, staged_db: Path,
                  stage_root: Path, managed_dirs, replace_dir, verify_db) -> None:
    destination=Path(destination);backup=Path(backup);stage_root=Path(stage_root)
    managed_dirs=tuple(managed_dirs)
    if managed_dirs not in ((),ALL_DIRS):raise SyncRecoveryRequired('Nieznane katalogi do wymiany.')
    journal=destination/JOURNAL
    if journal.exists():raise SyncRecoveryRequired('Wykryto niedokończoną synchronizację.')
    _quiesce_sqlite(destination/'sprawnik.sqlite3');_quiesce_sqlite(staged_db)
    allowed=(destination/'backup_synchronizacji').resolve()
    if allowed not in backup.resolve().parents:raise SyncRecoveryRequired('Kopia awaryjna poza katalogiem synchronizacji.')
    # The backup must already have been sealed at creation, not after a crash.
    manifest=json.loads((backup/MANIFEST).read_text(encoding='utf-8'))
    original={k:manifest[k] for k in ('present','sha256')}
    _verify_backup(backup,original)
    current=_state(destination)
    if current['present']!=original['present'] or {k:v for k,v in current['sha256'].items() if k!='sprawnik.sqlite3'} != {k:v for k,v in original['sha256'].items() if k!='sprawnik.sqlite3'}:
        raise SyncRecoveryRequired('Stan bieżący różni się od kopii awaryjnej.')
    roots=stage_root if managed_dirs else destination
    expected_hashes=verify_data_tree(staged_db,roots/'dokumenty',roots/'projekty_pism',max_schema=SCHEMA_VERSION)
    if managed_dirs and not all((stage_root/d).is_dir() for d in managed_dirs):raise SyncRecoveryRequired('Brak katalogów staging.')
    _journal_write(journal,{'format':'rk-sync-dev2.1','backup':str(backup.resolve()),'original':original,'managed_dirs':list(managed_dirs)})
    try:
        dbtmp=destination/('.rk_sync_'+uuid.uuid4().hex+'.sqlite3')
        try:
            _copy_durable(staged_db,dbtmp);os.replace(dbtmp,destination/'sprawnik.sqlite3');sync_parent(destination/'sprawnik.sqlite3')
        finally:dbtmp.unlink(missing_ok=True)
        for dirname in managed_dirs:
            replace_dir(stage_root/dirname,destination/dirname);sync_parent(destination/dirname)
        ok,why=verify_db(destination/'sprawnik.sqlite3')
        if not ok:raise SyncRecoveryRequired('Baza po synchronizacji nie przeszła kontroli: '+str(why))
        if _state(destination)['sha256']!=expected_hashes:raise SyncRecoveryRequired('Odtworzony stan nie odpowiada staging.')
    except Exception as exc:
        try:restore_from_backup(destination,backup,original,managed_dirs)
        except Exception as restore_error:
            raise SyncRecoveryRequired('NIE OTWIERAJ RK KANCELARIA. Nie udało się odzyskać stanu; dziennik zachowano: '+str(restore_error)) from exc
        journal.unlink();sync_parent(journal)
        raise SyncRecoveryRequired('Synchronizacja przerwana; automatycznie przywrócono poprzednie dane. Przyczyna: '+str(exc)) from exc
    else:journal.unlink();sync_parent(journal)


def recover_interrupted(data_dir: Path) -> str:
    """Offline recovery from the journal left by a process crash. No network."""
    data_dir=Path(data_dir).resolve()
    from rk_core.data_lease import DataLease
    with DataLease(data_dir): return _recover_interrupted_locked(data_dir)


def _recover_interrupted_locked(data_dir):
    journal=data_dir/JOURNAL
    if not journal.is_file():return 'Brak niedokończonej synchronizacji.'
    meta=json.loads(journal.read_text(encoding='utf-8'))
    if meta.get('format')!='rk-sync-dev2.1':
        raise SyncRecoveryRequired('Nieznana wersja dziennika; odtwórz ręcznie z backupu.')
    backup=Path(meta['backup']).resolve()
    allowed=(data_dir/'backup_synchronizacji').resolve()
    if backup==allowed or allowed not in backup.parents:
        raise SyncRecoveryRequired('Dziennik wskazuje backup poza katalogiem synchronizacji.')
    managed=tuple(meta['managed_dirs'])
    if managed not in ((), ('dokumenty','projekty_pism')):
        raise SyncRecoveryRequired('Nieznane katalogi w dzienniku synchronizacji.')
    restore_from_backup(data_dir,backup,meta['original'],managed)
    journal.unlink(missing_ok=True); sync_parent(journal)
    return 'Przywrócono poprzedni stan bazy i dokumentów z '+str(backup)
