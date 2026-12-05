"""Fail-closed RK identity. Application ID is a format marker, not a signature."""
from __future__ import annotations
from contextlib import closing
from pathlib import Path
import sqlite3

APPLICATION_ID = 0x524B4341  # RKCA
LEGACY_VERSIONS = frozenset({0, 240, *range(322, 335)})
CORE_COLUMNS = {
    'cases': {'id','title','signature'},
    'documents': {'id','case_id','title','stored_name','original_name'},
    'tasks': {'id','case_id','title'},
    'users': {'id','username','password_hash','password_salt'},
    'app_settings': {'key','value'},
}
from rk_core.schema_profiles import PROFILES

def check_identity(con, maximum, *, allow_empty=False):
    version=int(con.execute('PRAGMA user_version').fetchone()[0]); ident=int(con.execute('PRAGMA application_id').fetchone()[0])
    if version>maximum: raise RuntimeError(f'Nowszy schemat {version}; obsługiwany maksymalnie {maximum}.')
    if ident not in (0,APPLICATION_ID): raise RuntimeError('Obca baza SQLite (application_id).')
    objects={r[0]:r[1] for r in con.execute("SELECT name,type FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}
    if allow_empty and not objects and version==0 and ident==0: return version
    if version not in LEGACY_VERSIONS: raise RuntimeError(f'Nieobsługiwany schemat RK: {version}.')
    from rk_core.schema_profiles import is_legacy_332
    legacy_versions = is_legacy_332(con, version, ident)
    required=PROFILES.get(version,CORE_COLUMNS)
    if legacy_versions:
        from rk_core.schema_profiles import LEGACY_COLUMNS
        required={**required, 'document_versions': LEGACY_COLUMNS}
    if version>=334 and ident!=APPLICATION_ID:
        raise RuntimeError('Brak identyfikatora bazy RK')
    for table,cols in required.items():
        if objects.get(table)!='table' or not cols <= {r[1] for r in con.execute(f'PRAGMA table_info({table})')}:
            raise RuntimeError('Nie rozpoznano bazy RK KANCELARIA: brak wymaganej struktury '+table)
    from rk_core.schema_constraints23 import check_constraints
    check_constraints(con,version,legacy_document_versions=legacy_versions)
    return version

def verify_identity(path,maximum,*,allow_empty=False):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as con:
        con.execute('PRAGMA trusted_schema=OFF')
        return check_identity(con,maximum,allow_empty=allow_empty)
