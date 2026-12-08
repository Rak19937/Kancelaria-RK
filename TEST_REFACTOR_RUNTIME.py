"""Integration checks against the complete generated source tree, in a fresh process."""
from __future__ import annotations
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parent

class RuntimeIntegration(unittest.TestCase):
    def check(self,code):
        with tempfile.TemporaryDirectory() as td:
            data=Path(td)/'isolated-data'
            env=dict(os.environ,SPRAWNIK_DATA_DIR=str(data),SPRAWNIK_HOST='127.0.0.1',SPRAWNIK_OPEN_BROWSER='0',SPRAWNIK_AUTO_SHUTDOWN='0',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
            env.pop('RK_BACKUP_KEY',None)
            cp=subprocess.run([sys.executable,'-X','utf8','-c',code],cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8',timeout=90)
            self.assertEqual(cp.returncode,0,cp.stdout+'\n'+cp.stderr)
    def test_import_has_no_data_side_effects(self):
        self.check("import os; from pathlib import Path; p=Path(os.environ['SPRAWNIK_DATA_DIR']); assert not p.exists(); import app; assert not p.exists(), 'import created data'")
    def test_fresh_database_and_snapshot(self):
        self.check('''import app,io,zipfile
app.prepare_runtime()
try:
    app.init_db()
    app.stop_worker()
    with app.db() as con:
        assert con.execute("SELECT name FROM sqlite_master WHERE name='rk_ocr_jobs'").fetchone()
        assert con.execute('PRAGMA user_version').fetchone()[0] == app.SCHEMA_VERSION
        assert con.execute("SELECT name FROM sqlite_master WHERE name='case_billing_terms'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE name='case_billing_items'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE name='case_billing_time'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE name='case_billing_history'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE name='billing_clients'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE name='billing_client_cases'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE name='billing_client_entries'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE name='billing_periods'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE name='billing_period_locks'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE name='billing_team_requests'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name='billing_locked_time_update'").fetchone()
    raw,name=app.create_data_snapshot_zip()
    with zipfile.ZipFile(io.BytesIO(raw)) as z: assert 'sprawnik.sqlite3' in z.namelist()
finally:
    app.stop_worker()
''')
    def test_domain_registry_and_http_contract(self):
        self.check('''import app
from rk_domains.http_registry import DOMAIN_MIXINS
from rk_core.runtime import validate_mixins
validate_mixins(DOMAIN_MIXINS, app.Handler.rk_runtime)
for name in ('case_create','case_delete','document_add','calendar_page','draft_create','backups_page','task_add','law_page'):
    assert callable(getattr(app.Handler,name))
assert len(DOMAIN_MIXINS)>=8
''')

if __name__=='__main__':unittest.main(verbosity=2)
