"""Synthetic fault injection; never reads an existing office database."""
from __future__ import annotations
import ast
import base64
import contextlib
import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from rk_core.memory_backup import sqlite_snapshot_bytes
from rk_core.database import db_connection
from rk_other_audit import executable_hit
ROOT=Path(__file__).resolve().parent

class MemoryBackupTests(unittest.TestCase):
    def test_wal_and_rollback_journal(self):
        for mode in ('WAL','DELETE'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                root=Path(td);p=root/'source.sqlite3'
                with contextlib.closing(sqlite3.connect(p)) as c:
                    if mode=='WAL':c.execute('PRAGMA journal_mode=WAL')
                    c.execute('CREATE TABLE t(id INTEGER PRIMARY KEY, value TEXT)')
                    c.execute('INSERT INTO t(value) VALUES(?)',('synthetic',));c.commit()
                    before={x.name for x in root.iterdir()}
                    raw=sqlite_snapshot_bytes(p)
                    self.assertEqual({x.name for x in root.iterdir()},before)
                    self.assertEqual(raw[:16],b'SQLite format 3\x00')
                    # No disk destination is used to validate the image either.
                    with contextlib.closing(sqlite3.connect(':memory:')) as restored:
                        restored.deserialize(raw)
                        self.assertEqual(restored.execute('SELECT value FROM t').fetchall(),[('synthetic',)])
                        self.assertEqual(restored.execute('PRAGMA integrity_check').fetchall(),[('ok',)])
    def test_absent_database_is_not_created(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'missing.sqlite3'
            with self.assertRaises(FileNotFoundError):sqlite_snapshot_bytes(p)
            self.assertFalse(p.exists())

class DatabaseFailureTests(unittest.TestCase):
    def test_rollback_and_close_keep_original(self):
        con=Mock();con.rollback.side_effect=OSError('synthetic');con.close.side_effect=OSError('synthetic')
        with tempfile.TemporaryDirectory() as td, patch('rk_core.database.sqlite3.connect',return_value=con),patch('rk_core.database.report_failure') as report:
            original=ValueError('primary')
            with self.assertRaises(ValueError) as err:
                with db_connection(Path(td)/'x',Path(td)):raise original
            self.assertIs(err.exception,original);self.assertEqual(report.call_count,2);con.rollback.assert_called_once();con.close.assert_called_once()
    def test_close_after_commit_reports_committed_state(self):
        con=Mock();con.close.side_effect=OSError('synthetic')
        with tempfile.TemporaryDirectory() as td,patch('rk_core.database.sqlite3.connect',return_value=con),patch('rk_core.database.report_failure'):
            with self.assertRaisesRegex(RuntimeError,'zatwierdzona'):
                with db_connection(Path(td)/'x',Path(td)) as db:self.assertIs(db,con)
            con.commit.assert_called_once();con.rollback.assert_not_called()

class BackupKeyTests(unittest.TestCase):
    def setUp(self):
        import app
        self.app=app;self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name)/'key.dpapi'
        self.con=sqlite3.connect(':memory:');self.addCleanup(self.con.close);self.con.row_factory=sqlite3.Row
        self.con.execute('CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT,updated_at TEXT)')
        self.mock_os=SimpleNamespace(name='nt',getenv=lambda k,d='': d)
        for key,value in {'os':self.mock_os,'BACKUP_KEY_FILE':self.p,'_dpapi_protect':lambda b:b'protected:'+b,'_dpapi_unprotect':lambda b:b.removeprefix(b'protected:') if b.startswith(b'protected:') else b'', 'report_failure':Mock(),'log_event':Mock()}.items():
            patcher=patch.object(app,key,value);patcher.start();self.addCleanup(patcher.stop)
    def test_success_and_stale_sidecar_repair(self):
        self.assertTrue(self.app.save_backup_secret(self.con,'synthetic-password'))
        self.assertEqual(self.p.read_bytes(),b'protected:synthetic-password')
        self.p.write_bytes(b'protected:old-password')
        self.assertEqual(self.app.backup_secret(self.con),'synthetic-password')
        self.assertEqual(self.p.read_bytes(),b'protected:synthetic-password')
    def test_denied_sidecar_write_leaves_settings_unchanged(self):
        self.assertTrue(self.app.save_backup_secret(self.con,'synthetic-original'))
        before=self.con.execute('SELECT * FROM app_settings ORDER BY key').fetchall()
        write=self.app.atomic_write_bytes
        def denied(path,data):
            if path==self.p:raise PermissionError('synthetic')
            return write(path,data)
        with patch.object(self.app,'atomic_write_bytes',side_effect=denied):
            with self.assertRaises(PermissionError):self.app.save_backup_secret(self.con,'synthetic-replacement')
        self.assertEqual(self.con.execute('SELECT * FROM app_settings ORDER BY key').fetchall(),before)
        self.assertEqual(self.p.read_bytes(),b'protected:synthetic-original')
    def test_no_fallback_to_stale_sidecar(self):
        self.assertTrue(self.app.save_backup_secret(self.con,'synthetic-password'))
        self.p.write_bytes(b'protected:stale')
        with patch.object(self.app,'atomic_write_bytes',side_effect=PermissionError('synthetic')):
            self.assertEqual(self.app.backup_secret(self.con),'')
        self.app.report_failure.assert_called()
    def test_env_mismatch_not_reported_as_success(self):
        self.mock_os.getenv=lambda k,d='':'environment-key' if k=='RK_BACKUP_KEY' else d
        self.assertFalse(self.app.save_backup_secret(self.con,'different-secret'))
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM app_settings').fetchone()[0],0)

class OCRRecoveryTests(unittest.TestCase):
    def test_recover_before_claim_after_repeated_failure(self):
        from rk_domains.ocr import worker
        stop=Mock();stop.is_set.return_value=False;stop.wait.return_value=False
        recover=Mock(side_effect=[OSError('synthetic'),None,OSError('synthetic'),None]);trace=[]
        def recovery(con):
            trace.append('recover');return recover(con)
        def job(app):
            trace.append('job')
            if trace.count('job')==1:raise sqlite3.OperationalError('synthetic')
            stop.is_set.return_value=True;return False
        app=SimpleNamespace(db=lambda:contextlib.nullcontext(object()),log_app_exception=Mock())
        with patch.multiple(worker,_STOP=stop,_WAKE=Mock(),_WORKER=None,data_guard=contextlib.nullcontext,recover_jobs=recovery,one_job=job,report_failure=Mock()):
            worker._loop(app)
        self.assertEqual(trace,['recover','recover','job','recover','recover','job'])

class RealWindowsKeyTests(unittest.TestCase):
    @unittest.skipUnless(os.name=='nt','Real DPAPI only on Windows')
    def test_actual_dpapi_file_rotation(self):
        import app
        with tempfile.TemporaryDirectory() as td,contextlib.closing(sqlite3.connect(':memory:')) as con:
            con.row_factory=sqlite3.Row;con.execute('CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT,updated_at TEXT)')
            path=Path(td)/'backup-key.dpapi'
            with patch.object(app,'BACKUP_KEY_FILE',path),patch.dict(os.environ,{'RK_BACKUP_KEY':''}):
                self.assertTrue(app.save_backup_secret(con,'synthetic-old-password'))
                self.assertTrue(app.save_backup_secret(con,'synthetic-new-password'))
                self.assertEqual(app.backup_secret(con),'synthetic-new-password')
                previous=path.with_name(path.name+'.previous').read_bytes()
                self.assertEqual(app._dpapi_unprotect(previous),b'synthetic-old-password')
                self.assertNotIn(b'synthetic-new-password',path.read_bytes())

class BackupAuditTests(unittest.TestCase):
    def test_completed_backup_reports_failed_audit(self):
        from rk_domains.http_backups import BackupsHTTPMixin
        class Dummy(BackupsHTTPMixin):
            def require_admin(self):return True
            def current_author(self,*args):return 'Tester'
            def recovery_page(self,msg):return msg
        @contextlib.contextmanager
        def broken_db():
            raise sqlite3.OperationalError('synthetic')
            yield None
        h=Dummy();h.rk_runtime=SimpleNamespace(create_shutdown_backup=lambda **kw:('time','copy.sqlite3'),db=broken_db,immutable_audit=Mock())
        with patch('rk_domains.http_backups.report_failure') as report:
            msg=h.manual_backup_now({})
        self.assertIn('Backup wykonany',msg);self.assertIn('zapis audytu nie powiódł się',msg);report.assert_called_once()

class AutosaveTests(unittest.TestCase):
    def test_ack_only_for_committed_mutation(self):
        import app
        h=SimpleNamespace(_autosave_mode=True,_rk_autosave_committed=False,send_response=Mock(),send_header=Mock(),end_headers=Mock())
        app.Handler.redirect(h,'/login');h.send_response.assert_called_once_with(303)
        h.send_response.reset_mock();h.send_header.reset_mock();h._rk_autosave_committed=True
        app.Handler.redirect(h,'/case/1');h.send_response.assert_called_once_with(204);h.send_header.assert_any_call('X-RK-Autosave-Ack','1');self.assertFalse(h._rk_autosave_committed)
    def test_javascript_revision_and_close(self):
        subprocess.run(['node',str(ROOT/'TEST_DEV33_AUTOSAVE.cjs')],cwd=ROOT,check=True,timeout=30)

class ScannerTests(unittest.TestCase):
    def test_literal_not_code(self):
        self.assertFalse(executable_hit(ast.parse('x="eval(x)"'),'EVAL_OR_EXEC',1))
        self.assertFalse(executable_hit(ast.parse('x="except Exception: pass"'),'BROAD_EXCEPT_PASS',1))
    def test_actual_code_still_warns(self):
        self.assertTrue(executable_hit(ast.parse('eval(untrusted)'),'EVAL_OR_EXEC',1))
        self.assertTrue(executable_hit(ast.parse('try: x=1\nexcept Exception: pass'),'BROAD_EXCEPT_PASS',2))
    def test_new_javascript_dependency_reopens(self):
        from rk_sql_audit import dependency_inventory
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);a=dependency_inventory(p);(p/'app.js').write_text('x=1',encoding='utf-8');self.assertNotEqual(dependency_inventory(p),a)

if __name__=='__main__':unittest.main(verbosity=2)
