"""DEV2.3 helpers. No DB writes or GUI on import."""
from __future__ import annotations
import hashlib
import io
import json
import os
import shutil
import uuid
import zipfile
from pathlib import Path


def require_space(root, needed, *, reserve=32*1024*1024):
    if shutil.disk_usage(root).free < needed + reserve:
        raise OSError('Za mało wolnego miejsca na recovery i kwarantannę; dane nietknięte.')


def marker_hash(path):
    from rk_core.safe_paths import checked_chain, open_regular
    path=Path(path)
    if checked_chain(path,missing=True) is None: return None
    with open_regular(path) as f:
        raw=f.read(32*1024*1024+1)
    if len(raw)>32*1024*1024: raise RuntimeError('Znacznik przywracania jest za duży.')
    return hashlib.sha256(raw).hexdigest()


def check_pending(destination, expected, *, allow_consumed=False):
    """Check request identity BEFORE mutation. Missing is allowed only after commit."""
    p=Path(destination)/'pending_restore'/'restore.json'
    actual=marker_hash(p)
    if expected is not None and (not isinstance(expected,str) or len(expected)!=64 or any(c not in '0123456789abcdef' for c in expected)):
        raise RuntimeError('Nieprawidłowa suma znacznika recovery.')
    if actual!=expected and not (allow_consumed and expected is not None and actual is None):
        raise RuntimeError('Znacznik przywracania zmienił się; zachowano dziennik.')
    return p,actual


def finish_pending(destination, expected):
    """Consume only a marker bound to the committed restore. Idempotent."""
    from rk_core.files import sync_parent
    p,actual=check_pending(destination,expected,allow_consumed=True)
    if actual is not None:p.unlink();sync_parent(p)


def stage_snapshot(raw, root, maximum):
    """Prepare a separate candidate without touching the old pending restore."""
    from rk_core.files import durable_replace, sync_parent
    from rk_core.safe_paths import checked
    from rk_core.snapshot_consistency import verify_data_tree
    from rk_dev5_snapshot import validate_snapshot_members, verify_snapshot_manifest
    root=Path(root);checked(root)
    if any(root.iterdir()): raise RuntimeError('Staging musi być pusty.')
    if len(raw)>512*1024**2: raise RuntimeError('Snapshot przekracza limit 512 MB.')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        validate_snapshot_members(z)
        meta=json.loads(z.read('snapshot.json'))
        if meta.get('format')!='RK-KANCELARIA-DATA-SNAPSHOT': raise RuntimeError('Nieprawidłowy format snapshotu.')
        verify_snapshot_manifest(z,meta,allow_legacy=False)
        if int(meta.get('schema_version') or 0)>maximum: raise RuntimeError('Nowszy schemat snapshotu.')
        require_space(root,sum(x.file_size for x in z.infolist()))
        for name in ('dokumenty','projekty_pism'):(root/name).mkdir()
        for info in z.infolist():
            if info.is_dir() or info.filename=='snapshot.json': continue
            dest=root.joinpath(*info.filename.split('/'))
            dest.parent.mkdir(parents=True,exist_ok=True)
            tmp=dest.with_name('.rk_extract_'+uuid.uuid4().hex)
            # ZIP preflight prevents traversal; fresh private staging and exclusive writes.
            with z.open(info) as src,tmp.open('xb') as out:
                shutil.copyfileobj(src,out);out.flush();os.fsync(out.fileno())
            durable_replace(tmp,dest);sync_parent(dest)
    return verify_data_tree(root/'sprawnik.sqlite3',root/'dokumenty',root/'projekty_pism',max_schema=maximum,expected=meta['file_sha256'])


def verified_draft_bytes(root, name, digest):
    """Serve the exact verified bytes; bounded RAM, no plaintext temp file."""
    from rk_core.safe_paths import checked_chain, open_regular
    from rk_core.snapshot_consistency import MAX_MEMBER
    root=Path(root)
    if not name or Path(name).name!=name or any(c in name for c in ('/', '\\', ':')) or name in ('.','..'):
        raise RuntimeError('Nieprawidłowa ścieżka projektu.')
    checked_chain(root)
    with open_regular(root/name) as src:
        if os.fstat(src.fileno()).st_size>MAX_MEMBER: raise RuntimeError('Projekt przekracza limit rozmiaru.')
        data=src.read(MAX_MEMBER+1)
    if len(data)>MAX_MEMBER or hashlib.sha256(data).hexdigest()!=digest:
        raise RuntimeError('Niezgodna suma projektu pisma lub przekroczony limit.')
    return data
