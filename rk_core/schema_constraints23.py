"""Critical relational constraints from RK schema 332–334.
Not a complete schema equivalence check. Legacy <=331 is checked after migration.
"""
FKS={
    'documents':('case_id','cases','id'),
    'tasks':('case_id','cases','id'),
    'document_versions':('document_id','documents','id'),
    'draft_versions':('project_id','writing_projects','id'),
    'user_sessions':('user_id','users','id'),
}
UNIQUE={
    'document_versions':(('document_id','BINARY'),('version_no','BINARY')),
    'draft_versions':(('project_id','BINARY'),('version_no','BINARY')),
    'users':(('username','NOCASE'),),
}
NOT_NULL={
    'documents':('case_id','title'), 'tasks':('case_id','title'),
    'document_versions':('document_id','version_no','file_hash'),
    'draft_versions':('project_id','version_no','title'),
    'users':('username','password_hash','password_salt'),
    'user_sessions':('user_id','expires_at'),
}

def check_constraints(con, version, *, legacy_document_versions=False):
    if version<332:return
    for table,(column,parent,target) in FKS.items():
        rows=list(con.execute(f'PRAGMA foreign_key_list({table})'))
        if not any((r[3],r[2],r[4],r[6].upper())==(column,parent,target,'CASCADE') and sum(x[0]==r[0] for x in rows)==1 for r in rows):
            raise RuntimeError('Brak wymaganego klucza obcego: '+table+'.'+column)
    for table,expected in UNIQUE.items():
        if table=='document_versions' and legacy_document_versions:
            if con.execute('SELECT 1 FROM document_versions GROUP BY document_id,version_no HAVING COUNT(*)>1 LIMIT 1').fetchone():
                raise RuntimeError('Powtarzające się numery historycznych wersji dokumentów')
            continue
        keys=[]
        for r in con.execute(f'PRAGMA index_list({table})'):
            if not r[2] or r[4]:continue
            name='"'+r[1].replace('"','""')+'"'
            keys.append(tuple((x[2],str(x[4]).upper()) for x in con.execute(f'PRAGMA index_xinfo({name})') if x[5]))
        if expected not in keys:raise RuntimeError('Brak wymaganego ograniczenia UNIQUE: '+table)
    for table,columns in NOT_NULL.items():
        info={r[1]:r for r in con.execute(f'PRAGMA table_info({table})')}
        required=columns+('file_hash',) if table=='draft_versions' and version>=334 else columns
        if table=='document_versions' and legacy_document_versions:
            required=tuple(c for c in required if c!='file_hash')
        for column in required:
            if column not in info or not info[column][3]:raise RuntimeError('Brak wymaganego NOT NULL: '+table+'.'+column)
    if version>=334:
        info={r[1]:r for r in con.execute('PRAGMA table_info(writing_projects)')}
        if 'file_hash' not in info or not info['file_hash'][3]:raise RuntimeError('Brak NOT NULL writing_projects.file_hash')
