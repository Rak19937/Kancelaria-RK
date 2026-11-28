"""DEV3.2 SQL regression. Tests use synthetic data only."""
from __future__ import annotations
import ast
import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
import zipfile

from rk_core.sql_identifiers import quote_identifier, insert_record, table_columns
from rk_sql_audit import digest, dynamic_sites, inspect_sql


class IdentifierTests(unittest.TestCase):
    def test_quotes_and_values(self):
        with contextlib.closing(sqlite3.connect(':memory:')) as con:
            con.execute('CREATE TABLE "test table" (id INTEGER PRIMARY KEY, "legacy note" TEXT, "a""b" TEXT, "select" TEXT)')
            allowed={'test table'}
            cols=table_columns(con,'test table',allowed_tables=allowed)
            data={'legacy note':"apostrophe ' and ; text",'a"b':'quote','select':'keyword'}
            row=insert_record(con,'test table',data,allowed_tables=allowed,allowed_columns=cols)
            self.assertEqual(row.lastrowid,1)
            self.assertEqual(con.execute('SELECT "legacy note", "a""b", "select" FROM "test table"').fetchone(),tuple(data.values()))

    def test_reject_outside_policy(self):
        with contextlib.closing(sqlite3.connect(':memory:')) as con:
            con.execute('CREATE TABLE sample (id INTEGER PRIMARY KEY, title TEXT, secret TEXT)')
            for table,values,cols in [('other',{'title':'x'},{'title'}),('sample',{'secret':'x'},{'title'}),('sample',{'missing':'x'},{'missing'}),('sample',{}, {'title'})]:
                with self.subTest(table=table,values=values):
                    with self.assertRaises(ValueError):
                        insert_record(con,table,values,allowed_tables={'sample'},allowed_columns=cols)
            self.assertEqual(con.execute('SELECT COUNT(*) FROM sample').fetchone()[0],0)
        for invalid in ('','bad\x00name',None,1):
            with self.assertRaises(ValueError):quote_identifier(invalid)


class ScannerTests(unittest.TestCase):
    def scan(self,src,reviews=None):
        return inspect_sql(ast.parse(src),src,'sample.py',reviews or {})

    def test_html_routes_static_sql_and_parameters(self):
        src='''html=f"<select>{name}</select>"
route=f"/delete/{ident}"
con.execute("SELECT title FROM cases WHERE id=?", (ident,))
con.execute("SELECT " + "title FROM cases")
con.execute("SELECT title FROM cases" if flag else "SELECT id FROM cases")
con.execute("UPDATE cases SET title=?", (f"{name}",))
'''
        self.assertEqual(self.scan(src),([],[]))

    def test_dynamic_sinks_and_unknown_variables(self):
        src='''con.execute(f"SELECT * FROM {table}")
con.execute("SELECT " + user_input)
con.execute("SELECT {}".format(user_input))
con.execute("SELECT %s" % user_input)
con.execute(query)
con.executemany(query, rows)
con.executescript(script)
con.execute(sql=query)
con.execute(*args)
con.execute(
    f"SELECT * FROM cases WHERE title = {value}"
)
'''
        pending,reviewed=self.scan(src)
        self.assertEqual(len(pending),10)
        self.assertEqual(reviewed,[])
        self.assertEqual((pending[-1]['line'],pending[-1]['sql_start']),(10,11))

    def test_review_is_exact_and_changes_invalidate(self):
        src='table="cases"\ncon.execute(f"SELECT * FROM {table}")\n'
        site=dynamic_sites(ast.parse(src))[0]
        ledger={'sample.py':{'source_sha256':digest(src),'sites':[dict(site,reason='test review',legacy_ids=[25])]}}
        self.assertEqual(len(self.scan(src,ledger)[1]),1)
        for changed in (src.replace('"cases"','user_input'),src+'con.execute(query)\n'):
            pending,reviewed=self.scan(changed,ledger)
            self.assertTrue(pending);self.assertFalse(reviewed)
        wrong=dict(ledger['sample.py'],sites=[dict(site,fingerprint='0'*64,reason='test review')])
        self.assertEqual(len(self.scan(src,{'sample.py':wrong})[0]),1)
        self.assertEqual(len(inspect_sql(ast.parse(src),src,'other.py',ledger)[0]),1)

    def test_scanner_report_keeps_other_rules(self):
        from RK_DEV5_AUDYT_REPO import run
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/'app.py').write_text('html=f"<select>{name}</select>"\ncon.execute(query)\ntry: pass\n' + 'except ' + 'Exception: ' + 'pass\n',encoding='utf-8')
            (root/'RK_KANCELARIA_PORTABLE.spec').write_text('x=1',encoding='utf-8')
            report=run(root)
            self.assertEqual(report['by_code'].get('SQL_DYNAMIC'),1)
            self.assertEqual(report['by_code'].get('BROAD_EXCEPT_PASS'),1)
            self.assertEqual(report['sql_reviewed_count'],0)


class AppTests(unittest.TestCase):
    def test_real_import_and_trash_functions(self):
        with tempfile.TemporaryDirectory() as td:
            env={k:v for k,v in os.environ.items() if not k.startswith(('RK_','SPRAWNIK_'))}
            env.update(SPRAWNIK_DATA_DIR=str(Path(td)/'isolated'),HOME=td,XDG_DATA_HOME=td,
                       LOCALAPPDATA=td,APPDATA=td,PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
            cp=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--isolated-child'],env=env,
                              capture_output=True,text=True,encoding='utf-8',timeout=60)
            self.assertEqual(cp.returncode,0,cp.stdout+'\n'+cp.stderr)


def run_real_functions():
    import app
    from rk_domains.http_cases import CasesHTTPMixin
    from unittest.mock import patch
    assert app.APP_MODE=='custom'
    with contextlib.closing(sqlite3.connect(':memory:')) as con:
        con.row_factory=sqlite3.Row
        con.executescript('''CREATE TABLE cases(id INTEGER PRIMARY KEY,title TEXT,created_by TEXT,updated_by TEXT,closed_edit_unlocked INTEGER,lead_user_id INTEGER,"legacy note" TEXT,"a""b" TEXT);
        CREATE TABLE tasks(id INTEGER PRIMARY KEY,case_id INTEGER,title TEXT,created_by TEXT,updated_by TEXT,"select" TEXT,"a""b" TEXT);
        CREATE TABLE recycle_bin(id INTEGER PRIMARY KEY,entity_type TEXT,case_id INTEGER,payload_json TEXT,label TEXT);
        ''')
        @contextlib.contextmanager
        def db():
            with con:yield con
        events=[]
        runtime=SimpleNamespace(DRAFTS_DIR=app.DRAFTS_DIR,FILES_DIR=app.FILES_DIR,
                                atomic_write_bytes=lambda *a:None,audit=lambda *a:events.append(a),
                                db=db,enqueue_document_index=lambda *a:None,set_case_tags=lambda *a:None)
        h=SimpleNamespace(rk_runtime=runtime,current_author=lambda f:'tester',redirect=lambda url:events.append(url),
                          case_import_page=lambda msg: (_ for _ in ()).throw(AssertionError(msg)))
        manifest={'format':'RK-KANCELARIA-CASE','case':{'id':99,'title':"Synthetic ' case",'legacy note':'preserved','a"b':'quoted','unknown':'ignore','lead_user_id':99},
                  'tables':{'tasks':[{'id':99,'case_id':99,'title':'Task','select':'keyword','a"b':'quoted','unknown':'ignore'}]}}
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,'w') as z:z.writestr('case.json',json.dumps(manifest))
        CasesHTTPMixin.case_import(h,{}, {'package':('synthetic.rkcase.zip',raw.getvalue())})
        row=con.execute('SELECT * FROM cases').fetchone()
        assert row['id']!=99 and row['legacy note']=='preserved' and row['a"b']=='quoted' and row['lead_user_id'] is None
        task=con.execute('SELECT * FROM tasks').fetchone()
        assert task['case_id']==row['id'] and task['select']=='keyword' and task['a"b']=='quoted'
        assert events[-1]==f'/case/{row["id"]}'
        payload={'id':task['id'],'case_id':row['id'],'title':'restored','select':'keyword again','a"b':'quote again','unknown':'ignore'}
        con.execute('INSERT INTO recycle_bin VALUES(1,?,?,?,?)',('task',row['id'],json.dumps(payload),'synthetic'))
        con.commit()
        with patch.object(app,'audit',lambda *a:events.append(a)),con:
            assert app.restore_from_trash(con,1,'tester')==(True,row['id'])
        assert con.execute('SELECT COUNT(*) FROM tasks').fetchone()[0]==2
        restored=con.execute('SELECT * FROM tasks WHERE title=?',('restored',)).fetchone()
        assert restored['select']=='keyword again' and restored['a"b']=='quote again' and restored['id']!=task['id']
        assert con.execute('SELECT COUNT(*) FROM recycle_bin').fetchone()[0]==0
    print('REAL CASE IMPORT AND TRASH SQL PASS')


if __name__=='__main__':
    if '--isolated-child' in sys.argv:run_real_functions()
    else:unittest.main(verbosity=2)
