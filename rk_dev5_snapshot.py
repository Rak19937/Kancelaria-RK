# -*- coding: utf-8 -*-
"""SHA256 manifest and strict member preflight for RK snapshots."""
from __future__ import annotations
import hashlib
import re
import zipfile
import stat
import unicodedata
from pathlib import Path


def sha256_path(path: Path) -> str:
    digest=hashlib.sha256()
    with Path(path).open('rb') as source:
        for chunk in iter(lambda: source.read(1024*1024),b''):
            digest.update(chunk)
    return digest.hexdigest()


def validate_snapshot_members(z: zipfile.ZipFile) -> None:
    """Reject unsafe or ambiguous names before reading untrusted ZIP members.

    Use a common portable path policy even on Linux, since the archive may be
    restored on case-insensitive Windows filesystems.
    """
    infos=z.infolist()
    if len(infos)>25002: raise ValueError('Zbyt wiele wpisów w snapshot')
    seen={}; spellings={}; total=0
    for info in infos:
        name=info.filename
        if name!=info.orig_filename or '\\' in name or name.startswith('/'):
            raise ValueError('Niedozwolona ścieżka w snapshot')
        parts=name.rstrip('/').split('/')
        if any(not p or p in ('.','..') or p.endswith((' ','.')) or any(ord(c)<32 or c in '<>:"|?*' for c in p) or p.split('.')[0].upper() in {'CON','PRN','AUX','NUL','CONIN$','CONOUT$',*(f'COM{i}' for i in '123456789¹²³'),*(f'LPT{i}' for i in '123456789¹²³')} for p in parts):
            raise ValueError('Niedozwolona ścieżka w snapshot')
        if name not in ('sprawnik.sqlite3','snapshot.json') and (parts[0] not in ('dokumenty','projekty_pism') or (len(parts)==1 and not info.is_dir())):
            raise ValueError('Nieznany element snapshot')
        if info.flag_bits&1 or stat.S_ISLNK(info.external_attr>>16):
            raise ValueError('Niedozwolony typ wpisu snapshot')
        for i in range(1,len(parts)+1):
            original='/'.join(parts[:i]); folded=unicodedata.normalize('NFC',original).casefold()
            if spellings.setdefault(folded,original)!=original:
                raise ValueError('Snapshot zawiera kolidujące nazwy katalogów lub plików')
        canonical=unicodedata.normalize('NFC',name.rstrip('/')).casefold()
        if canonical in seen: raise ValueError('Snapshot zawiera zduplikowane lub kolidujące nazwy plików')
        seen[canonical]=info.is_dir()
        limit=16*1024**2 if name=='snapshot.json' else (1024**3 if name=='sprawnik.sqlite3' else 256*1024**2)
        if info.file_size<0 or info.file_size>limit: raise ValueError('Plik snapshot przekracza limit bezpieczeństwa')
        total+=info.file_size
        if total>2*1024**3: raise ValueError('Snapshot po rozpakowaniu przekracza limit 2 GB')
    for key in seen:
        parts=key.split('/')
        if any(seen.get('/'.join(parts[:i])) is False for i in range(1,len(parts))):
            raise ValueError('Kolizja pliku i katalogu w snapshot')


def verify_snapshot_manifest(z: zipfile.ZipFile, meta: dict, allow_legacy: bool = False) -> int:
    """Verify all archive members, disallow unexpected/omitted manifest entries.

    Prevent excessive decompression work on untrusted input. ZIP CRC alone is not
    an integrity policy. Returns number of checked members (zero for legacy ZIP).
    """
    validate_snapshot_members(z)
    members=[info.filename for info in z.infolist() if not info.is_dir()]
    if len(members)!=len(set(members)):
        raise ValueError('Snapshot zawiera zduplikowane nazwy plików')
    expected=set(members)-{'snapshot.json'}
    manifest=meta.get('file_sha256')
    if manifest is None:
        if allow_legacy:
            return 0
        raise ValueError('Snapshot nie zawiera manifestu sum kontrolnych SHA-256')
    if not isinstance(manifest,dict) or set(manifest)!=expected:
        raise ValueError('Niekompletny manifest SHA-256 w snapshot')
    if len(expected)>25000:
        raise ValueError('Zbyt wiele plików w snapshot')
    total=0
    for info in z.infolist():
        if info.is_dir():continue
        if info.file_size<0 or info.file_size>1024*1024*1024:
            raise ValueError('Plik snapshot przekracza limit 1 GB')
        total+=info.file_size
        if total>2*1024*1024*1024:
            raise ValueError('Snapshot po rozpakowaniu przekracza limit 2 GB')
    for name in sorted(expected):
        expected_hash=manifest[name]
        if not isinstance(expected_hash,str) or not re.fullmatch(r'[0-9a-f]{64}',expected_hash):
            raise ValueError('Niepoprawna suma kontrolna SHA-256 w snapshot')
        digest=hashlib.sha256()
        with z.open(name,'r') as source:
            for chunk in iter(lambda:source.read(1024*1024),b''):
                digest.update(chunk)
        if digest.hexdigest()!=expected_hash:
            raise ValueError('Niezgodna suma kontrolna pliku w snapshot: '+name[:150])
    return len(expected)
