"""DEV2.2: fault injection, real process termination and application integration.
All test data is generated in temporary directories, never user Data.
"""
import contextlib, errno, hashlib, json, os, shutil, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from TEST_DEV21_RECOVERY import make_rk_db, check_db
from rk_core.sync_atomic import (seal_backup, commit_staged, rescue_full_state, recover_interrupted,
                                 logical_db_digest, JOURNAL, RESCUE_DIR, SyncRecoveryRequired)
from rk_core.snapshot_consistency import verify_data_tree
from rk_core.schema_version import SCHEMA_VERSION
from rk_core.data_lease import DataLease

ROOT=Path(__file__).resolve().parent


def value(root):
    with contextlib.closing(sqlite3.connect(root/'sprawnik.sqlite3')) as c:return c.execute('SELECT value FROM content').fetchone()[0]


def write_value(root,v):
    with contextlib.closing(sqlite3.connect(root/'sprawnik.sqlite3')) as c:c.execute('UPDATE content SET value=?',(v,));c.commit()


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.live=self.root/'Data';self.live.mkdir()
        self.backup=self.live/'backup_synchronizacji'/'good';self.backup.mkdir(parents=True)
        self.stage=self.root/'candidate';self.stage.mkdir()
        for root,v in ((self.live,'old'),(self.backup,'old'),(self.stage,'new')):
            make_rk_db(root/'sprawnik.sqlite3',v)
            for d in ('dokumenty','projekty_pism'):
                (root/d).mkdir();(root/d/'file.txt').write_text(v)
        seal_backup(self.backup)
    def tearDown(self):self.tmp.cleanup()
    def replace(self,src,dst):
        shutil.rmtree(dst);shutil.copytree(src,dst)
    def commit(self):
        commit_staged(self.live,self.backup,self.stage/'sprawnik.sqlite3',self.stage,('dokumenty','projekty_pism'),self.replace,check_db)
    def test_newer_db_rejected_before_mutation(self):
        write_value(self.live,'newer')
        with self.assertRaisesRegex(SyncRecoveryRequired,'Stan logiczny'):self.commit()
        self.assertEqual(value(self.live),'newer');self.assertFalse((self.live/JOURNAL).exists())
    def test_local_settings_and_sessions_not_ignored(self):
        with contextlib.closing(sqlite3.connect(self.live/'sprawnik.sqlite3')) as c:
            c.execute("INSERT INTO app_settings(key,value) VALUES('backup_key_dpapi','changed')");c.commit()
        with self.assertRaisesRegex(SyncRecoveryRequired,'Stan logiczny'):self.commit()
    def test_backup_pages_and_wal_not_false_mismatch(self):
        import rk_sync
        self.assertEqual(logical_db_digest(self.live/'sprawnik.sqlite3'),logical_db_digest(self.backup/'sprawnik.sqlite3'))
        with contextlib.closing(sqlite3.connect(self.live/'sprawnik.sqlite3')) as c:c.execute('PRAGMA journal_mode=WAL')
        b=rk_sync.backup_destination(self.live,'wal')
        self.assertEqual(logical_db_digest(b/'sprawnik.sqlite3'),logical_db_digest(self.live/'sprawnik.sqlite3'))
        commit_staged(self.live,b,self.stage/'sprawnik.sqlite3',self.stage,('dokumenty','projekty_pism'),self.replace,check_db)
        self.assertEqual(value(self.live),'new')
    def test_incomplete_332_schema_rejected(self):
        p=self.stage/'sprawnik.sqlite3'
        with contextlib.closing(sqlite3.connect(p)) as c:c.execute('DROP TABLE case_notes');c.commit()
        with self.assertRaisesRegex(RuntimeError,'case_notes'):verify_data_tree(p,self.stage/'dokumenty',self.stage/'projekty_pism',max_schema=SCHEMA_VERSION)
    def test_rescue_preserves_raw_corrupt_db_and_journal(self):
        db=self.live/'sprawnik.sqlite3';db.write_bytes(b'broken database')
        (self.live/'sprawnik.sqlite3-wal').write_bytes(b'broken wal')
        oldjournal=self.live/'.rk_file_transactions';oldjournal.mkdir();(oldjournal/'old.json').write_text('old intent')
        with DataLease(self.live):run=rescue_full_state(self.live,self.stage)
        self.assertEqual((run/'quarantine'/'sprawnik.sqlite3').read_bytes(),b'broken database')
        self.assertEqual((run/'quarantine'/'sprawnik.sqlite3-wal').read_bytes(),b'broken wal')
        self.assertEqual((run/'quarantine'/'.rk_file_transactions'/'old.json').read_text(),'old intent')
        self.assertFalse(oldjournal.exists());self.assertEqual(value(self.live),'new');self.assertFalse((self.live/JOURNAL).exists())
    def test_rescue_denied_when_quarantine_copy_fails(self):
        before=(self.live/'sprawnik.sqlite3').read_bytes()
        for err in (OSError(errno.ENOSPC,'injected disk full'),PermissionError(errno.EACCES,'injected denied')):
            with self.subTest(err=err),patch('rk_core.sync_atomic.copy_file',side_effect=err):
                with self.assertRaises(OSError):rescue_full_state(self.live,self.stage)
                self.assertEqual((self.live/'sprawnik.sqlite3').read_bytes(),before)
                self.assertFalse((self.live/JOURNAL).exists())
    def test_crash_and_second_interruption_are_recoverable(self):
        # Child exits abruptly *after replacing the live DB*, before directory replacement.
        code="""import os,sys
from pathlib import Path
from unittest.mock import patch
from rk_core import sync_atomic as s
from rk_core.data_lease import DataLease
live,stage=map(Path,sys.argv[1:]); real=s.durable_replace

def stop(src,dst):
    real(src,dst)
    if Path(dst)==live/'sprawnik.sqlite3':os._exit(73)
with DataLease(live),patch.object(s,'durable_replace',side_effect=stop):s.rescue_full_state(live,stage)
"""
        p=subprocess.run([sys.executable,'-c',code,str(self.live),str(self.stage)],cwd=ROOT,timeout=30)
        self.assertEqual(p.returncode,73);self.assertTrue((self.live/JOURNAL).is_file())
        meta=json.loads((self.live/JOURNAL).read_text());q=self.live/RESCUE_DIR/meta['run']/'quarantine'
        self.assertEqual(value(q),'old');self.assertEqual(value(self.live),'new')
        with patch('rk_core.sync_atomic._copy_durable',side_effect=OSError('injected second interruption')):
            with self.assertRaises(OSError):recover_interrupted(self.live)
        self.assertTrue((self.live/JOURNAL).exists());self.assertEqual(value(q),'old')
        recover_interrupted(self.live)
        self.assertEqual(value(self.live),'new');self.assertEqual((self.live/'dokumenty'/'file.txt').read_text(),'new')
        self.assertFalse((self.live/JOURNAL).exists());self.assertEqual(value(q),'old')
    def test_rescue_rejects_bad_candidate(self):
        before=(self.live/'sprawnik.sqlite3').read_bytes();(self.stage/'sprawnik.sqlite3').write_bytes(b'bad')
        with self.assertRaises(Exception):rescue_full_state(self.live,self.stage)
        self.assertEqual((self.live/'sprawnik.sqlite3').read_bytes(),before)
        self.assertFalse((self.live/JOURNAL).exists())
    def test_sync_refuses_hardlink_before_backup(self):
        import rk_sync
        external=self.root/'outside.txt';external.write_text('confidential test')
        linked=self.stage/'dokumenty'/'linked.txt'
        try:os.link(external,linked)
        except OSError as e:self.fail('Hardlink required: '+str(e))
        before=set((self.live/'backup_synchronizacji').iterdir())
        with self.assertRaisesRegex(RuntimeError,'Dowiązanie'):rk_sync.copy_full_state(self.stage,self.live,'link')
        self.assertEqual(set((self.live/'backup_synchronizacji').iterdir()),before)
        self.assertFalse((self.live/'dokumenty'/'linked.txt').exists());self.assertEqual(value(self.live),'old')
    def test_sync_refuses_symlink_or_windows_junction(self):
        import rk_sync
        external=self.root/'outside';external.mkdir();(external/'secret.txt').write_text('confidential test')
        link=self.stage/'dokumenty'/'external'
        if os.name=='nt':
            p=subprocess.run(['cmd','/c','mklink','/J',str(link),str(external)],capture_output=True,timeout=15)
            if p.returncode:self.fail('Windows junction required')
        else:link.symlink_to(external,target_is_directory=True)
        try:
            with self.assertRaisesRegex(RuntimeError,'Dowiązanie'):rk_sync.copy_full_state(self.stage,self.live,'link')
            self.assertFalse((self.live/'dokumenty'/'external').exists())
            self.assertEqual((external/'secret.txt').read_text(),'confidential test')
        finally:
            if os.name=='nt':os.rmdir(link)
            else:link.unlink()


class RuntimeTest(unittest.TestCase):
    def test_full_application_migration_hashes_rescue(self):
        with tempfile.TemporaryDirectory() as td:
            env=dict(os.environ,SPRAWNIK_DATA_DIR=str(Path(td)/'data'),SPRAWNIK_HOST='127.0.0.1',SPRAWNIK_AUTO_SHUTDOWN='0',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
            p=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--child'],env=env,cwd=ROOT,capture_output=True,text=True,encoding='utf-8',timeout=90)
            self.assertEqual(p.returncode,0,p.stdout+'\n'+p.stderr)


def child():
    import app
    from types import SimpleNamespace
    app.prepare_runtime();app.init_db();assert app.stop_worker(15)
    with app.db() as c:
        c.execute("INSERT INTO cases(id,title) VALUES(1,'Synthetic')")
        c.execute("INSERT INTO documents(id,case_id,title,stored_name,original_name,file_hash) VALUES(1,1,'Doc','file.txt','file.txt',?)",(hashlib.sha256(b'doc').hexdigest(),))
    folder=app.FILES_DIR/'sprawa_1';folder.mkdir();(folder/'file.txt').write_bytes(b'doc')
    h=SimpleNamespace(rk_runtime=app.Handler.rk_runtime,current_author=lambda f:'test',redirect=lambda *a:None)
    app.Handler.draft_create(h,{'title':'Draft','case_id':'1'},{'file':('draft.txt',b'old draft')})
    with app.db() as c:
        stored=c.execute('SELECT stored_name FROM writing_projects').fetchone()[0]
        version=c.execute('SELECT stored_name FROM draft_versions').fetchone()[0]
        assert c.execute('SELECT file_hash FROM writing_projects').fetchone()[0]==hashlib.sha256(b'old draft').hexdigest()
        # Emulate actual v333 schema before the one-time hash migration.
        for table in ('writing_projects','draft_versions'):c.execute(f'ALTER TABLE {table} DROP COLUMN file_hash')
        c.execute('PRAGMA user_version=333')
    # A missing document must prevent migration from committing schema changes.
    (folder/'file.txt').unlink()
    try:app.init_db()
    except RuntimeError as e:assert 'Niekompletny' in str(e),e
    else:raise AssertionError('Migration accepted missing file')
    with app.db() as c:assert c.execute('PRAGMA user_version').fetchone()[0]==333
    (folder/'file.txt').write_bytes(b'doc');app.init_db();assert app.stop_worker(15)
    with app.db() as c:
        assert c.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
        assert c.execute('SELECT file_hash FROM draft_versions').fetchone()[0]==hashlib.sha256(b'old draft').hexdigest()
    for name in (stored,version):
        p=app.DRAFTS_DIR/name;p.write_bytes(b'tampered')
        try:app.create_data_snapshot_zip()
        except RuntimeError as e:assert 'Niezgodna suma' in str(e),e
        else:raise AssertionError('Modified draft accepted')
        p.write_bytes(b'old draft')
    # Versioning must reject changed current draft instead of blessing it.
    p=app.DRAFTS_DIR/stored;p.write_bytes(b'tampered')
    try:app.Handler.draft_update(h,1,{'title':'Change','case_id':'1'}, {})
    except RuntimeError:pass
    else:raise AssertionError('Modified draft accepted by versioning')
    p.write_bytes(b'old draft')
    app.Handler.draft_update(h,1,{'title':'Change','case_id':'1'},{'file':('new.txt',b'new draft')})
    raw,_=app.create_data_snapshot_zip();ok,msg=app.schedule_data_snapshot_restore(raw,'synthetic');assert ok,msg
    (folder/'file.txt').unlink()
    assert app.apply_pending_restore_if_any()
    assert (folder/'file.txt').read_bytes()==b'doc'
    runs=list((app.DATA_DIR/RESCUE_DIR).iterdir());assert len(runs)==1
    assert not (runs[0]/'quarantine'/'dokumenty'/'sprawa_1'/'file.txt').exists()
    assert (runs[0]/'quarantine'/'sprawnik.sqlite3').is_file()
    assert not app.PENDING_RESTORE_MARKER.exists()
    app.init_db();assert app.stop_worker(15)
    verify_data_tree(app.DB_PATH,app.FILES_DIR,app.DRAFTS_DIR,max_schema=SCHEMA_VERSION)
    # Full restore with a healthy active database exercises strict logical digest on actual RK schema.
    raw,_=app.create_data_snapshot_zip();rawpath=app.DATA_DIR/'test.zip';rawpath.write_bytes(raw)
    try:app.offline_restore_snapshot(rawpath,'')
    except RuntimeError as e:assert 'Niezaszyfrowana' in str(e),e
    else:raise AssertionError('Plaintext accepted without consent')
    encpath=app.DATA_DIR/'test.zip.rkenc';encpath.write_bytes(app.encrypted_blob(raw,'synthetic-password'))
    try:app.offline_restore_snapshot(encpath,'wrong')
    except ValueError as exc:
        assert 'Niepoprawne hasło lub naruszona integralność kopii RKENC1' in str(exc),str(exc)
    else:raise AssertionError('Wrong password accepted')
    assert not app.PENDING_RESTORE_MARKER.exists()
    assert app.offline_restore_snapshot(encpath,'synthetic-password')
    assert not app.PENDING_RESTORE_MARKER.exists()
    verify_data_tree(app.DB_PATH,app.FILES_DIR,app.DRAFTS_DIR,max_schema=SCHEMA_VERSION)

if __name__=='__main__':
    if sys.argv[1:]==['--child']:child()
    else:unittest.main(verbosity=2)
