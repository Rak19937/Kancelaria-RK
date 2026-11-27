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
import hashlib
import stat
from rk_core.safe_paths import checked, check_db_path, copy_file, copy_tree, tree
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
    return p if p.exists() or p.is_symlink() else None


def _journal_write(path: Path, data: dict) -> None:
    checked(path,missing=True)
    atomic_write_bytes(path,json.dumps(data,ensure_ascii=False,indent=2).encode('utf-8'))


def _sidecars(db):
    return [Path(str(db)+suffix) for suffix in ('-wal','-shm','-journal')]


def _quiesce_sqlite(db):
    """No live database handles are allowed during state replacement."""
    check_db_path(db)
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
    try: checked(path,missing=True); return False
    except RuntimeError: return True


def _state(root):
    root=Path(root)
    check_db_path(root/'sprawnik.sqlite3')
    for dirname in ALL_DIRS: list(tree(root/dirname))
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
    copy_file(src,dst)


def restore_from_backup(destination, backup, expected, managed_dirs):
    """Validate before the first mutation, stage all bytes, then validate live state."""
    destination=Path(destination);backup=Path(backup)
    _verify_backup(backup,expected)
    checked(destination)
    check_db_path(destination/'sprawnik.sqlite3')
    for name in ALL_DIRS:list(tree(destination/name))
    if any(_link(destination/name) for name in ('sprawnik.sqlite3',*ALL_DIRS)):
        raise SyncRecoveryRequired('Dowiązanie w miejscu przywracania; dane nietknięte.')
    stage=destination/('.rk_rollback_'+uuid.uuid4().hex)
    stage.mkdir()
    try:
        for name in ('sprawnik.sqlite3',*ALL_DIRS):
            src=backup/name; dst=stage/name
            if src.is_file(): _copy_durable(src,dst)
            elif src.is_dir(): copy_tree(src,dst)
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


def logical_db_digest(db):
    """Strict rollback equality, independent of SQLite page headers and WAL mode.
    Include schema, all records (including FTS shadow data, sessions, local settings),
    application ID and version. Do not reuse the lossy two-device fingerprint.
    """
    check_db_path(db)
    if not Path(db).is_file(): return None
    h=hashlib.sha256()
    with closing(sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('PRAGMA trusted_schema=OFF');c.execute('BEGIN')
        for pragma in ('user_version','application_id','encoding'):
            h.update(json.dumps([pragma,c.execute('PRAGMA '+pragma).fetchone()[0]]).encode())
        def add(value):
            b=json.dumps(value,ensure_ascii=True,separators=(',',':'),default=lambda x:{'blob':x.hex()}).encode()
            h.update(len(b).to_bytes(8,'big'));h.update(b)
        for row in c.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name"):
            add(row)
        names=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        for table in names:
            q='"'+table.replace('"','""')+'"';add(table)
            # Include hidden rowid where available; WITHOUT ROWID tables use PK order.
            try: rows=c.execute(f'SELECT rowid,* FROM {q} ORDER BY rowid')
            except sqlite3.OperationalError:
                cols=[r[1] for r in c.execute(f'PRAGMA table_info({q})')]
                order=','.join('"'+v.replace('"','""')+'" COLLATE BINARY' for v in cols)
                rows=c.execute(f'SELECT * FROM {q} ORDER BY {order}')
            for row in rows:add(row)
    return h.hexdigest()


def commit_staged(destination: Path, backup: Path, staged_db: Path,
                  stage_root: Path, managed_dirs, replace_dir, verify_db) -> None:
    destination=Path(destination);backup=Path(backup);stage_root=Path(stage_root)
    managed_dirs=tuple(managed_dirs)
    if managed_dirs not in ((),ALL_DIRS):raise SyncRecoveryRequired('Nieznane katalogi do wymiany.')
    journal=destination/JOURNAL
    if pending_sync_journal(destination):raise SyncRecoveryRequired('Wykryto niedokończoną synchronizację.')
    _quiesce_sqlite(destination/'sprawnik.sqlite3');_quiesce_sqlite(staged_db)
    checked(destination/'backup_synchronizacji')
    checked(backup)
    allowed=(destination/'backup_synchronizacji').resolve()
    if backup.resolve().parent!=allowed:raise SyncRecoveryRequired('Kopia awaryjna poza katalogiem synchronizacji.')
    # The backup must already have been sealed at creation, not after a crash.
    manifest=json.loads((backup/MANIFEST).read_text(encoding='utf-8'))
    original={k:manifest[k] for k in ('present','sha256')}
    _verify_backup(backup,original)
    current=_state(destination)
    if current['present']!=original['present'] or {k:v for k,v in current['sha256'].items() if k!='sprawnik.sqlite3'} != {k:v for k,v in original['sha256'].items() if k!='sprawnik.sqlite3'}:
        raise SyncRecoveryRequired('Stan bieżący różni się od kopii awaryjnej.')
    if logical_db_digest(destination/'sprawnik.sqlite3')!=logical_db_digest(backup/'sprawnik.sqlite3'):
        raise SyncRecoveryRequired('Stan logiczny SQLite różni się od kopii awaryjnej; dane nietknięte.')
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


# Rescue is intentionally roll-forward, never a rollback to a corrupt state.
RESCUE_DIR='recovery_rescue'
RESCUE_FORMAT='rk-rescue-dev2.2'
RAW_DIRS=(*ALL_DIRS,'.rk_file_transactions','.rk_draft_transactions')
RAW_FILES=('sprawnik.sqlite3','sprawnik.sqlite3-wal','sprawnik.sqlite3-shm','sprawnik.sqlite3-journal')


def _raw_inventory(root):
    from rk_core.snapshot_consistency import sha256_file
    root=Path(root);checked(root)
    result={}
    for name in RAW_FILES:
        p=root/name; st=checked(p,missing=True)
        if st is not None:
            if not stat.S_ISREG(st.st_mode):raise SyncRecoveryRequired('Nieprawidłowy plik kwarantanny')
            result[name]=sha256_file(p)
    for name in RAW_DIRS:
        p=root/name
        if checked(p,missing=True) is not None:result[name+'/']=None
        for f,st in tree(p):
            result[f.relative_to(root).as_posix()+('/' if stat.S_ISDIR(st.st_mode) else '')]=None if stat.S_ISDIR(st.st_mode) else sha256_file(f)
    return result


def _rescue_finish(destination,meta):
    base=destination/RESCUE_DIR;checked(base)
    if not isinstance(meta['run'],str) or len(meta['run'])!=32 or any(ch not in '0123456789abcdef' for ch in meta['run']):raise SyncRecoveryRequired('Nieprawidłowy identyfikator recovery')
    run=base/meta['run']
    checked(run);q=run/'quarantine';target=run/'candidate'
    if _raw_inventory(q)!=meta['quarantine']:raise SyncRecoveryRequired('Kwarantanna zmieniła się; zachowano dziennik.')
    restore_from_backup(destination,target,meta['target'],ALL_DIRS)
    # Old file intents refer to the quarantined DB, not the new DB.
    for name in RAW_DIRS[2:]:
        p=destination/name
        if checked(p,missing=True) is not None:
            list(tree(p));shutil.rmtree(p);sync_parent(p)
    if _state(destination)!=meta['target']:raise SyncRecoveryRequired('Kandydat recovery niezgodny po odtworzeniu.')
    return run


def rescue_full_state(destination,stage_root):
    """Explicit full restore under the application lease, preserving raw evidence.
    The candidate must already be a verified, complete local restore point.
    No damaged database is opened/checkpointed before its raw bytes are saved here.
    """
    destination=Path(destination);stage_root=Path(stage_root)
    journal=destination/JOURNAL
    if journal.exists() or journal.is_symlink():raise SyncRecoveryRequired('Najpierw zakończ poprzednie recovery.')
    target_state=seal_backup(stage_root)
    if not all(target_state['present'].values()):raise SyncRecoveryRequired('Recovery wymaga kompletnej kopii.')
    original=_raw_inventory(destination)
    base=destination/RESCUE_DIR
    if checked(base,missing=True) is None:base.mkdir()
    run_id=uuid.uuid4().hex;run=base/run_id;run.mkdir(mode=0o700)
    q=run/'quarantine';q.mkdir(mode=0o700);target=run/'candidate'
    # Preserve the original *before* writing the durable intent; failures leave it untouched.
    for name in RAW_FILES:
        if name in original:copy_file(destination/name,q/name)
    for name in RAW_DIRS:
        if name+'/' in original:copy_tree(destination/name,q/name)
    if _raw_inventory(q)!=original or _raw_inventory(destination)!=original:raise SyncRecoveryRequired('Nie udało się potwierdzić kwarantanny; dane nietknięte.')
    copy_tree(stage_root,target)
    _verify_backup(target,target_state)
    meta={'format':RESCUE_FORMAT,'run':run_id,'quarantine':original,'target':target_state}
    _journal_write(journal,meta)
    # On a crash or error leave the journal and both copies for idempotent retry.
    _rescue_finish(destination,meta)
    journal.unlink();sync_parent(journal)
    return run


def recover_interrupted(data_dir: Path) -> str:
    """Offline recovery from the journal left by a process crash. No network."""
    data_dir=Path(data_dir).resolve()
    from rk_sync import acquire_app_lock, release_app_lock
    acquire_app_lock(data_dir,'recovery')
    try:return _recover_interrupted_locked(data_dir)
    finally:release_app_lock(data_dir)


def _recover_interrupted_locked(data_dir):
    journal=data_dir/JOURNAL
    if not pending_sync_journal(data_dir):return 'Brak niedokończonej synchronizacji.'
    checked(journal)
    if not journal.is_file():raise SyncRecoveryRequired('Nieprawidłowy dziennik recovery')
    meta=json.loads(journal.read_text(encoding='utf-8'))
    if meta.get('format')==RESCUE_FORMAT:
        run=_rescue_finish(data_dir,meta)
        journal.unlink();sync_parent(journal)
        return 'Dokończono pełne recovery; kwarantanna: '+str(run)
    if meta.get('format')!='rk-sync-dev2.1':
        raise SyncRecoveryRequired('Nieznana wersja dziennika; odtwórz ręcznie z backupu.')
    checked(data_dir/'backup_synchronizacji')
    backup=Path(meta['backup']);checked(backup)
    allowed=(data_dir/'backup_synchronizacji').resolve()
    if backup.resolve().parent!=allowed:
        raise SyncRecoveryRequired('Dziennik wskazuje backup poza katalogiem synchronizacji.')
    managed=tuple(meta['managed_dirs'])
    if managed not in ((), ('dokumenty','projekty_pism')):
        raise SyncRecoveryRequired('Nieznane katalogi w dzienniku synchronizacji.')
    restore_from_backup(data_dir,backup,meta['original'],managed)
    journal.unlink(missing_ok=True); sync_parent(journal)
    return 'Przywrócono poprzedni stan bazy i dokumentów z '+str(backup)
