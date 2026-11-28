"""DEV3.5 HF1 regression: synthetic fixtures, no real office data."""
from pathlib import Path
import contextlib
import os
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parent


class KeyValidationTests(unittest.TestCase):
    def setUp(self):
        import app
        self.app=app
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.key=Path(self.temp.name)/'backup-key.dpapi'
        self.con=sqlite3.connect(':memory:');self.con.row_factory=sqlite3.Row;self.addCleanup(self.con.close)
        self.con.execute('CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT,updated_at TEXT)')
        self.mock_os=SimpleNamespace(name='nt',getenv=lambda k,d='':d)
        self.protect=Mock(side_effect=lambda b:b'protected:'+b)
        p=patch.multiple(app,BACKUP_KEY_FILE=self.key,os=self.mock_os,_dpapi_protect=self.protect,
                         _dpapi_unprotect=lambda b:b.removeprefix(b'protected:'),report_failure=Mock(),log_event=Mock())
        p.start();self.addCleanup(p.stop)

    def test_short_after_trim_rejected_without_state_change(self):
        self.assertTrue(self.app.save_backup_secret(self.con,'synthetic-original-password'))
        state=self.con.execute('SELECT * FROM app_settings ORDER BY key').fetchall()
        original=self.key.read_bytes();self.protect.reset_mock()
        for secret in (' '*12,' '*11+'x',' 12345678901 ','short','\tshort\n'):
            self.assertFalse(self.app.save_backup_secret(self.con,secret))
        self.protect.assert_not_called()
        self.assertEqual(self.key.read_bytes(),original)
        self.assertEqual(self.con.execute('SELECT * FROM app_settings ORDER BY key').fetchall(),state)
        self.assertEqual(list(self.key.parent.iterdir()),[self.key])

    def test_valid_trimmed_value_keeps_existing_normalization(self):
        self.assertTrue(self.app.save_backup_secret(self.con,'  123456789012  '))
        self.assertEqual(self.key.read_bytes(),b'protected:123456789012')
        self.assertEqual(self.app.backup_secret_for_write(self.con),'123456789012')

    def test_short_matching_env_still_rejected(self):
        self.mock_os.getenv=lambda k,d='':'x' if k=='RK_BACKUP_KEY' else d
        self.assertFalse(self.app.save_backup_secret(self.con,'           x'))
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM app_settings').fetchone()[0],0)
        self.protect.assert_not_called()
        self.assertFalse(self.key.exists())

    def test_http_short_after_trim_and_mismatch_never_enter_db(self):
        h=SimpleNamespace(require_admin=lambda:True,security_page=Mock(side_effect=lambda msg:msg))
        with patch.object(self.app,'db') as db:
            for f in ({'secret':'           x','secret2':'           x'},
                      {'secret':'123456789012','secret2':'123456789013'}):
                self.assertIn('12 znaków',self.app.Handler.security_key_update(h,f))
            db.assert_not_called()
        self.protect.assert_not_called()


class RetentionTests(unittest.TestCase):
    def setUp(self):
        import app
        self.app=app
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name);self.root=root
        self.close=root/'close';self.close.mkdir();self.daily=root/'daily';self.daily.mkdir()
        self.db=root/'source.sqlite3';self.db.write_bytes(b'synthetic')
        self.pending=root/'pending_restore';self.marker=self.pending/'restore.json'
        self.staged=self.pending/'sprawnik_restore.sqlite3'
        self.selected=None
        for i in range(30):
            p=self.close/('rk_kancelaria_close_synthetic_%02d.sqlite3.rkenc'%i)
            p.write_bytes(b'old synthetic copy');os.utime(p,(1700000000+i,1700000000+i))
            if i==0:self.selected=p
        def write(source,dest,*args):
            self.assertEqual(source,self.db);dest.write_bytes(b'new synthetic copy');return ('time',str(dest))
        p=patch.multiple(app,DB_PATH=self.db,DATA_DIR=root,CLOSE_BACKUPS_DIR=self.close,DAILY_BACKUPS_DIR=self.daily,
                         PENDING_RESTORE_DIR=self.pending,PENDING_RESTORE_MARKER=self.marker,PENDING_RESTORE_DB=self.staged,
                         PENDING_IMPORT_DOCS=self.pending/'import_dokumenty',PENDING_IMPORT_DRAFTS=self.pending/'import_projekty_pism',
                         db=lambda:contextlib.nullcontext(Mock()),backup_secret_for_write=lambda con:'synthetic-password',
                         write_encrypted_database=write,report_failure=Mock(),log_event=Mock())
        p.start();self.addCleanup(p.stop)

    def handler(self,schedule):
        from rk_domains.http_backups import BackupsHTTPMixin
        class Dummy(BackupsHTTPMixin):
            def require_admin(self):return True
            def current_author(self,*args):return 'Tester'
            def backups_page(self,msg):return msg
        h=Dummy()
        h.rk_runtime=SimpleNamespace(_allowed_backup_by_token=lambda token:self.selected,
            create_shutdown_backup=self.app.create_shutdown_backup,db=self.app.db,
            immutable_audit=Mock(),schedule_backup_restore=schedule)
        return h

    def test_selected_oldest_survives_safety_copy_and_pending_close(self):
        from rk_core.data_guard import data_guard
        original=self.selected.read_bytes()
        def schedule(path,passphrase):
            self.assertEqual(path,self.selected);self.assertEqual(path.read_bytes(),original)
            self.assertEqual(len(list(self.close.glob('*.rkenc'))),31)
            self.assertEqual(passphrase,'synthetic-old-password')
            acquired=[]
            def try_other():
                got=data_guard().acquire(timeout=.05);acquired.append(got)
                if got:data_guard().release()
            t=threading.Thread(target=try_other);t.start();t.join(2)
            self.assertEqual(acquired,[False])
            self.pending.mkdir();self.marker.write_text('{}',encoding='utf-8')
            return True,'prepared'
        h=self.handler(schedule)
        self.assertEqual(h.backup_restore_schedule({'backup':self.selected.name,'passphrase':'synthetic-old-password'}),'prepared')
        self.assertTrue(self.selected.exists())
        self.assertTrue(self.app.backup_ok(self.app.create_shutdown_backup()))
        self.assertEqual(self.selected.read_bytes(),original)
        self.assertEqual(len(list(self.close.glob('*.rkenc'))),32)
        h.rk_runtime.immutable_audit.assert_called_once()

    def test_failed_restore_does_not_prune_source_or_claim_success(self):
        h=self.handler(Mock(return_value=(False,'bad password')))
        self.assertEqual(h.backup_restore_schedule({'backup':self.selected.name}),'bad password')
        self.assertTrue(self.selected.is_file());self.assertEqual(len(list(self.close.glob('*.rkenc'))),31)
        h.rk_runtime.immutable_audit.assert_not_called()

    def test_uncertain_staging_suspends_retention(self):
        self.pending.mkdir();self.staged.write_bytes(b'evidence')
        self.assertTrue(self.app.backup_ok(self.app.create_shutdown_backup()))
        self.assertTrue(self.selected.is_file());self.assertEqual(self.staged.read_bytes(),b'evidence')
        self.assertEqual(len(list(self.close.glob('*.rkenc'))),31)

    def test_ordinary_retention_still_works(self):
        self.assertTrue(self.app.backup_ok(self.app.create_shutdown_backup()))
        self.assertFalse(self.selected.exists());self.assertEqual(len(list(self.close.glob('*.rkenc'))),30)

    def test_pending_marker_protects_other_backup_groups(self):
        self.pending.mkdir();self.marker.write_text('{}',encoding='utf-8')
        for i in range(3):(self.daily/('day_%d.rkenc'%i)).write_bytes(b'synthetic')
        self.app._prune_encrypted_backups(self.daily,'*.rkenc',1)
        self.assertEqual(len(list(self.daily.glob('*.rkenc'))),3)

    def test_backup_page_does_not_request_pruning(self):
        from rk_domains.http_backups import BackupsHTTPMixin
        service=Mock(side_effect=RuntimeError('stop before rendering'))
        runtime=SimpleNamespace(APP_MODE='portable',BACKUPS_DIR=self.root,CLOSE_BACKUPS_DIR=self.close,
            DAILY_BACKUPS_DIR=self.daily,DB_PATH=self.db,PENDING_RESTORE_MARKER=self.marker,
            _database_summary=Mock(),current_request_user=Mock(),ensure_daily_backup=service,
            installed_import_source=Mock(),layout=Mock(),sqlite_integrity=Mock())
        h=BackupsHTTPMixin();h.rk_runtime=runtime
        with self.assertRaisesRegex(RuntimeError,'stop before rendering'):h.backups_page()
        service.assert_called_once_with(prune=False)


class NativeFormTests(unittest.TestCase):
    def test_native_form_close_and_navigation(self):
        subprocess.run(['node',str(ROOT/'TEST_DEV35_HF1.cjs')],cwd=ROOT,check=True,timeout=30)


if __name__=='__main__':unittest.main(verbosity=2)
