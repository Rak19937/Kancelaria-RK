"""DEV3.5 regression: synthetic data only; fault injection and actual HTTP drain."""
from __future__ import annotations
import ast
import contextlib
import hashlib
import io
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler
from types import SimpleNamespace
from unittest.mock import Mock, patch

from rk_core.backup_policy import backup_ok, require_backup_result, write_encrypted_database, BoundedBytesIO
from rk_core.http_lifecycle import DrainableHTTPServer
from rk_core.memory_backup import sqlite_snapshot_bytes, snapshot_connection

ROOT=Path(__file__).resolve().parent

class MemoryPolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.db=self.root/'source.sqlite3'
        self.con=sqlite3.connect(self.db);self.addCleanup(self.con.close)
        self.con.execute('PRAGMA journal_mode=WAL')
        self.con.execute('CREATE TABLE data(value TEXT)');self.con.execute('INSERT INTO data VALUES(?)',('synthetic',));self.con.commit()
    def test_limit_before_backup(self):
        before={p.name for p in self.root.iterdir()}
        with self.assertRaisesRegex(RuntimeError,'limit'):sqlite_snapshot_bytes(self.db,max_bytes=4096)
        self.assertEqual({p.name for p in self.root.iterdir()},before)
    def test_wal_valid_standalone(self):
        raw=sqlite_snapshot_bytes(self.db)
        with contextlib.closing(sqlite3.connect(':memory:')) as c:
            c.deserialize(raw);self.assertEqual(c.execute('SELECT value FROM data').fetchall(),[('synthetic',)])
    def test_failed_encryption_has_no_plaintext_output(self):
        before={p.name for p in self.root.iterdir()};dest=self.root/'target.sqlite3.rkenc'
        def fail(*args):raise OSError('synthetic')
        with self.assertRaises(OSError):write_encrypted_database(self.db,dest,'synthetic-password',fail,Mock())
        self.assertEqual({p.name for p in self.root.iterdir()},before)
    def test_wrong_roundtrip_not_published(self):
        dest=self.root/'target.sqlite3.rkenc'
        with self.assertRaises(RuntimeError):write_encrypted_database(self.db,dest,'synthetic-password',lambda *_:b'cipher',lambda *_:b'bad')
        self.assertFalse(dest.exists())
    def test_no_key_no_output(self):
        dest=self.root/'target.sqlite3.rkenc'
        with self.assertRaises(RuntimeError):write_encrypted_database(self.db,dest,'',Mock(),Mock())
        self.assertFalse(dest.exists())
    def test_existing_backup_never_overwritten(self):
        from rk_core.backup_policy import checked_write
        dest=self.root/'target.rkenc';dest.write_bytes(b'old')
        with self.assertRaises(FileExistsError):checked_write(dest,b'new')
        self.assertEqual(dest.read_bytes(),b'old')
    def test_backup_status(self):
        for result in [('błąd','detail'),('—','detail'),('pominięto','detail'),('time',''),None]:
            self.assertFalse(backup_ok(result))
            with self.assertRaises(RuntimeError):require_backup_result(result)
        self.assertTrue(backup_ok(('time','file')))
    def test_bounded_zip_io(self):
        buf=BoundedBytesIO(8);buf.write(b'12345678');buf.seek(0);buf.write(b'12');buf.seek(8)
        with self.assertRaises(RuntimeError):buf.write(b'x')
        self.assertEqual(len(buf.getvalue()),8)


class HTTPDrainTests(unittest.TestCase):
    def test_drain_waits_for_active_handler(self):
        entered=threading.Event();release=threading.Event();finished=threading.Event();closed=threading.Event();errors=[]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                entered.set();release.wait(5);finished.set();self.send_response(204);self.end_headers()
            def log_message(self,*a):return
        server=DrainableHTTPServer(('127.0.0.1',0),Handler)
        runner=threading.Thread(target=server.serve_forever,daemon=True);runner.start()
        sock=socket.create_connection(server.server_address,timeout=3)
        def drain():
            try:server.shutdown();server.server_close();closed.set()
            except Exception as exc:errors.append(exc)
        t=threading.Thread(target=drain,daemon=True)
        try:
            sock.sendall(b'POST / HTTP/1.0\r\nContent-Length: 0\r\n\r\n');self.assertTrue(entered.wait(3))
            t.start();time.sleep(.65);self.assertFalse(closed.is_set());self.assertFalse(server.drain_confirmed)
            release.set();t.join(4);self.assertTrue(closed.is_set());self.assertTrue(finished.is_set());self.assertTrue(server.drain_confirmed);self.assertEqual(errors,[])
        finally:
            release.set();sock.close()
            if runner.is_alive():server.shutdown()
            server.server_close();runner.join(3)
    def test_close_idle_socket_is_bounded(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*a):return
        server=DrainableHTTPServer(('127.0.0.1',0),Handler);server.socket_timeout=.1;server.drain_timeout=.3
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        with socket.create_connection(server.server_address,timeout=2):
            time.sleep(.15);server.shutdown();server.server_close();self.assertTrue(server.drain_confirmed)
        thread.join(2)


class AppBoundaryTests(unittest.TestCase):
    def setUp(self):
        import app
        self.app=app;self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.db=self.root/'sprawnik.sqlite3'
        with contextlib.closing(sqlite3.connect(self.db)) as con:
            con.execute('CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT,updated_at TEXT)');con.commit()
        self.key=self.root/'backup-key.dpapi'
        self.mock_os=SimpleNamespace(name='nt',getenv=lambda k,d='':d)
        self.patches=patch.multiple(app,DB_PATH=self.db,DATA_DIR=self.root,CLOSE_BACKUPS_DIR=self.root/'close',DAILY_BACKUPS_DIR=self.root/'daily',BACKUP_KEY_FILE=self.key,
            os=self.mock_os,_dpapi_protect=lambda b:b'protected:'+b,_dpapi_unprotect=lambda b:b.removeprefix(b'protected:') if b.startswith(b'protected:') else b'',report_failure=Mock(),log_event=Mock())
        self.patches.start();self.addCleanup(self.patches.stop)
    def test_no_key_never_creates_daily_or_shutdown_plaintext(self):
        self.assertFalse(backup_ok(self.app.ensure_daily_backup()));self.assertFalse(backup_ok(self.app.create_shutdown_backup()));self.assertEqual(list(self.root.rglob('*.rkenc')),[]);self.assertEqual(list(self.root.rglob('*.sqlite3')),[self.db])
    def test_configured_broken_sidecar_never_downgrades(self):
        with self.app.db() as con:self.assertTrue(self.app.save_backup_secret(con,'synthetic-password'))
        self.key.unlink()
        with patch.object(self.app,'atomic_write_bytes',side_effect=PermissionError('synthetic')):
            self.assertFalse(backup_ok(self.app.create_shutdown_backup()));self.assertFalse(backup_ok(self.app.ensure_daily_backup()))
        self.assertEqual(list(self.root.rglob('*.rkenc')),[]);self.assertEqual(list(self.root.rglob('*.sqlite3')),[self.db])
    def test_success_and_history_recovery(self):
        with self.app.db() as con:self.assertTrue(self.app.save_backup_secret(con,'synthetic-old-password'))
        result=self.app.create_shutdown_backup();self.assertTrue(backup_ok(result));raw=Path(result[1]).read_bytes()
        self.assertTrue(raw.startswith(b'RKENC1'))
        for secret in ('synthetic-second-password','synthetic-third-password'):
            with self.app.db() as con:self.assertTrue(self.app.save_backup_secret(con,secret))
        with self.app.db() as con:
            recovered=self.app.backup_decrypt_database(raw,con,'synthetic-old-password')
            self.assertTrue(recovered.startswith(b'SQLite format 3\x00'))
            self.assertEqual(self.app.backup_decrypt_database(raw,con),recovered)
        self.assertTrue(list(self.root.glob('backup-key.dpapi.history.*')))
    def test_environment_mismatch_blocks_automatic_copy(self):
        with self.app.db() as con:self.assertTrue(self.app.save_backup_secret(con,'synthetic-old-password'))
        self.mock_os.getenv=lambda k,d='':'different-password' if k=='RK_BACKUP_KEY' else d
        self.assertFalse(backup_ok(self.app.create_shutdown_backup()))
    def test_legacy_verifier_upgrades_without_changing_key(self):
        secret='synthetic-password'
        self.mock_os.getenv=lambda k,d='':secret if k=='RK_BACKUP_KEY' else d
        with self.app.db() as con:
            self.app.settings_set(con,'backup_key_verifier',hashlib.sha256(('RK-KANCELARIA:'+secret).encode()).hexdigest())
            self.assertEqual(self.app.backup_secret_for_write(con),secret)
            self.assertTrue(self.app.settings_get(con,'backup_key_verifier').startswith('pbkdf2-sha256$600000$'))
        with self.app.db() as con:self.assertEqual(self.app.backup_secret_for_write(con),secret)
    def test_manual_failure_not_audited_as_success(self):
        from rk_domains.http_backups import BackupsHTTPMixin
        class Dummy(BackupsHTTPMixin):
            def require_admin(self):return True
            def recovery_page(self,msg):return msg
        h=Dummy();audit=Mock();h.rk_runtime=SimpleNamespace(create_shutdown_backup=lambda **kw:('błąd','synthetic'),db=Mock(),immutable_audit=audit)
        self.assertIn('Nie wykonano',h.manual_backup_now({}));audit.assert_not_called();h.rk_runtime.db.assert_not_called()
    def test_failed_pre_restore_copy_blocks_scheduler(self):
        from rk_domains.http_backups import BackupsHTTPMixin
        class Dummy(BackupsHTTPMixin):
            def require_admin(self):return True
            def backups_page(self,msg):return msg
        h=Dummy();schedule=Mock();h.rk_runtime=SimpleNamespace(_allowed_backup_by_token=lambda x:Path('synthetic.rkenc'),create_shutdown_backup=lambda **kw:('błąd','synthetic'),db=Mock(),immutable_audit=Mock(),schedule_backup_restore=schedule)
        self.assertIn('wstrzymane',h.backup_restore_schedule({'backup':'synthetic.rkenc'}));schedule.assert_not_called()
    def test_redirect_header_and_external_target(self):
        h=SimpleNamespace(_autosave_mode=True,_rk_autosave_committed=True,send_response=Mock(),send_header=Mock(),end_headers=Mock())
        self.app.Handler.redirect(h,'/case/1');h.send_header.assert_any_call('X-RK-Autosave-Location','/case/1')
        for url in ('//external.invalid','/\\external.invalid','/ok\r\nX-Test: bad'):
            h.send_header.reset_mock();h._rk_autosave_committed=True;self.app.Handler.redirect(h,url);h.send_header.assert_any_call('X-RK-Autosave-Location','/')


class ScannerAndJavascriptTests(unittest.TestCase):
    def test_multiline_and_aliases(self):
        from rk_other_audit import ast_risk_hits
        tree=ast.parse('try:\n    x=1\nexcept Exception as err:\n    # comment\n    pass\n')
        self.assertEqual(ast_risk_hits(tree,'BROAD_EXCEPT_PASS'),[3])
        tree=ast.parse('import builtins as b\nfrom builtins import eval as e\nb.exec(value)\ne(value)\n')
        self.assertEqual(ast_risk_hits(tree,'EVAL_OR_EXEC'),[3,4])
        self.assertEqual(ast_risk_hits(ast.parse('x="builtins.eval(x)"'),'EVAL_OR_EXEC'),[])
    def test_manual_save_and_close_javascript(self):
        subprocess.run(['node',str(ROOT/'TEST_DEV35_AUTOSAVE.cjs')],cwd=ROOT,check=True,timeout=30)

if __name__=='__main__':unittest.main(verbosity=2)
