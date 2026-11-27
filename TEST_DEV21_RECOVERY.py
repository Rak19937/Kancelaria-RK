"""Adversarial local recovery tests. No user Data, no network."""
import contextlib, hashlib, io, json, os, shutil, sqlite3, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
from rk_core.snapshot_consistency import verify_data_tree
from rk_core.sync_atomic import seal_backup, commit_staged, recover_interrupted, JOURNAL, SyncRecoveryRequired

# Minimal structurally recognised legacy fixture, never a production bypass.
def make_rk_db(path,value):
    with contextlib.closing(sqlite3.connect(path)) as c:
        c.executescript('''CREATE TABLE cases(id INTEGER PRIMARY KEY,title TEXT,signature TEXT);
        CREATE TABLE documents(id INTEGER PRIMARY KEY,case_id INT,title TEXT,stored_name TEXT,original_name TEXT,file_hash TEXT);
        CREATE TABLE tasks(id INTEGER PRIMARY KEY,case_id INT,title TEXT);
        CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT,password_hash TEXT,password_salt TEXT);
        CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE content(value TEXT); PRAGMA user_version=332;''')
        c.execute('INSERT INTO content VALUES(?)',(value,)); c.commit()

def check_db(path):
    with contextlib.closing(sqlite3.connect(path)) as c:return c.execute('PRAGMA integrity_check').fetchone()==('ok',),'integrity_check'

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.live=self.root/'Data';self.live.mkdir()
        self.backup=self.live/'backup_synchronizacji'/'test';self.backup.mkdir(parents=True)
        self.stage=self.live/'stage';self.stage.mkdir()
        for root,value in [(self.live,'old'),(self.backup,'old'),(self.stage,'new')]:
            make_rk_db(root/'sprawnik.sqlite3',value)
            for name in ('dokumenty','projekty_pism'):
                (root/name).mkdir();(root/name/'file.txt').write_text(value)
        self.original=seal_backup(self.backup)
    def tearDown(self):self.tmp.cleanup()
    def mark(self):
        (self.live/JOURNAL).write_text(json.dumps({'format':'rk-sync-dev2.1','backup':str(self.backup),'original':self.original,'managed_dirs':['dokumenty','projekty_pism']}))
    def assert_original(self):
        with contextlib.closing(sqlite3.connect(self.live/'sprawnik.sqlite3')) as c:self.assertEqual(c.execute('SELECT value FROM content').fetchone()[0],'old')
        self.assertEqual((self.live/'dokumenty'/'file.txt').read_text(),'old')
    def test_foreign_db_rejected(self):
        p=self.root/'foreign.sqlite3'
        with contextlib.closing(sqlite3.connect(p)) as c:c.execute('CREATE TABLE alien(id INT)')
        with self.assertRaisesRegex(RuntimeError,'Nie rozpoznano'):verify_data_tree(p,self.live/'dokumenty',self.live/'projekty_pism',max_schema=333)
    def test_foreign_id_rejected(self):
        p=self.stage/'sprawnik.sqlite3'
        with contextlib.closing(sqlite3.connect(p)) as c:c.execute('PRAGMA application_id=123')
        with self.assertRaisesRegex(RuntimeError,'Obca baza'):verify_data_tree(p,self.stage/'dokumenty',self.stage/'projekty_pism',max_schema=333)
    def test_corrupted_backup_refused_before_mutation(self):
        self.mark();(self.backup/'sprawnik.sqlite3').write_bytes(b'corrupt')
        with self.assertRaises(Exception):recover_interrupted(self.live)
        self.assert_original();self.assertTrue((self.live/JOURNAL).exists())
    def test_modified_backup_file_refused(self):
        self.mark();(self.backup/'dokumenty'/'file.txt').write_text('tamper')
        with self.assertRaises(RuntimeError):recover_interrupted(self.live)
        self.assert_original();self.assertTrue((self.live/JOURNAL).exists())
    def test_no_manifest_refused(self):
        self.mark();(self.backup/'rk_backup_manifest.json').unlink()
        with self.assertRaisesRegex(RuntimeError,'manifestu'):recover_interrupted(self.live)
        self.assert_original();self.assertTrue((self.live/JOURNAL).exists())
    def test_recovery_replaces_all_and_verifies(self):
        self.mark();shutil.copy2(self.stage/'sprawnik.sqlite3',self.live/'sprawnik.sqlite3')
        (self.live/'dokumenty'/'file.txt').write_text('new')
        recover_interrupted(self.live);self.assert_original();self.assertFalse((self.live/JOURNAL).exists())
    def test_wrong_post_commit_bytes_triggers_rollback(self):
        def faulty(src,dst):
            shutil.rmtree(dst);shutil.copytree(src,dst);(dst/'file.txt').write_text('bad')
        with self.assertRaisesRegex(SyncRecoveryRequired,'przywrócono'):
            commit_staged(self.live,self.backup,self.stage/'sprawnik.sqlite3',self.stage,('dokumenty','projekty_pism'),faulty,check_db)
        self.assert_original();self.assertFalse((self.live/JOURNAL).exists())
    def test_pending_restore_blocks_sync(self):
        import rk_sync
        pending=self.live/'pending_restore';pending.mkdir();(pending/'restore.json').write_text('{}')
        source=self.root/'source';shutil.copytree(self.stage,source)
        with self.assertRaisesRegex(rk_sync.SyncError,'przywrócenie'):rk_sync.copy_full_state(source,self.live,'test')
        self.assert_original()

class SnapshotPathTests(unittest.TestCase):
    def test_ambiguous_and_unknown_paths_are_rejected(self):
        from rk_dev5_snapshot import validate_snapshot_members
        for names in [('dokumenty/A.txt','dokumenty/a.txt'),('dokumenty/A/x.txt','dokumenty/a/y.txt'),('dokumenty/../evil',),('dokumenty/CON.txt',),('dokumenty/trailing.',),('dokumenty/a:secret',),('unknown.txt',),('dokumenty/dir','dokumenty/dir/file.txt')]:
            with self.subTest(names=names):
                raw=io.BytesIO()
                with zipfile.ZipFile(raw,'w') as z:
                    for n in names:z.writestr(n,b'content')
                with zipfile.ZipFile(raw) as z, self.assertRaises(ValueError):validate_snapshot_members(z)

class RuntimeTests(unittest.TestCase):
    def test_real_application_faults(self):
        with tempfile.TemporaryDirectory() as td:
            env=dict(os.environ,SPRAWNIK_DATA_DIR=str(Path(td)/'data'),SPRAWNIK_HOST='127.0.0.1',SPRAWNIK_AUTO_SHUTDOWN='0',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
            p=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--child'],env=env,cwd=Path(__file__).parent,capture_output=True,text=True,encoding='utf-8',timeout=50)
            self.assertEqual(p.returncode,0,p.stdout+'\n'+p.stderr)

def runtime_child():
    import app
    from types import SimpleNamespace
    from unittest.mock import patch
    from rk_core.file_transactions import FileTransaction
    from rk_core.db_identity import APPLICATION_ID
    app.prepare_runtime();app.init_db();assert app.stop_worker(15)
    with app.db() as c:
        assert c.execute('PRAGMA application_id').fetchone()[0]==APPLICATION_ID
        c.execute("INSERT INTO cases(id,title) VALUES(1,'Synthetic')")
        c.execute("INSERT INTO documents(id,case_id,title,stored_name,original_name,file_hash) VALUES(1,1,'Doc','file.txt','file.txt',?)",(hashlib.sha256(b'doc').hexdigest(),))
    folder=app.FILES_DIR/'sprawa_1';folder.mkdir();(folder/'file.txt').write_bytes(b'doc')
    with app.db() as c:
        app.save_document_file_version(c,1,'test');tid=app.move_to_trash(c,'document',1,'test')
    raw,_=app.create_data_snapshot_zip()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:assert any('wersje_dokumentu_' in n for n in z.namelist())
    with app.db() as c:
        assert app.restore_from_trash(c,tid,'test')[0]
        assert c.execute('SELECT count(*) FROM document_versions').fetchone()[0]==1
    h=SimpleNamespace(rk_runtime=app.Handler.rk_runtime,current_author=lambda f:'test',redirect=lambda *a:None)
    app.Handler.draft_create(h,{'title':'Draft','case_id':'1'},{'file':('draft.txt',b'old draft')})
    with app.db() as c:
        old=c.execute('SELECT stored_name FROM writing_projects WHERE id=1').fetchone()[0];n=c.execute('SELECT count(*) FROM draft_versions').fetchone()[0]
    before={str(p.relative_to(app.DRAFTS_DIR)):p.read_bytes() for p in app.DRAFTS_DIR.rglob('*') if p.is_file()}
    with patch.object(FileTransaction,'copy',side_effect=OSError('injected copy failure')):
        try:app.Handler.draft_update(h,1,{'title':'Modified','case_id':'1'},{'file':('new.txt',b'new draft')})
        except OSError:pass
        else:raise AssertionError('Fault not reached')
    with app.db() as c:
        assert c.execute('SELECT stored_name FROM writing_projects WHERE id=1').fetchone()[0]==old
        assert c.execute('SELECT count(*) FROM draft_versions').fetchone()[0]==n
    assert before=={str(p.relative_to(app.DRAFTS_DIR)):p.read_bytes() for p in app.DRAFTS_DIR.rglob('*') if p.is_file()}
    app.Handler.draft_update(h,1,{'title':'Modified','case_id':'1'},{'file':('new.txt',b'new draft')})
    with app.db() as c: assert c.execute('SELECT count(*) FROM draft_versions').fetchone()[0]>n
    verify_data_tree(app.DB_PATH,app.FILES_DIR,app.DRAFTS_DIR,max_schema=app.SCHEMA_VERSION)
    (folder/'file.txt').unlink()
    try:app.init_db()
    except RuntimeError as e:assert 'Niekompletny' in str(e),e
    else:raise AssertionError('Missing document accepted')

if __name__=='__main__':
    if sys.argv[1:]==['--child']:runtime_child()
    else:unittest.main(verbosity=2)
