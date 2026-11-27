"""DEV2 failure injection. All data is generated in temporary directories."""
import contextlib, hashlib, os, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path
from rk_core.database import migration_connection
from rk_core.data_lease import DataLease, LeaseBusy
from rk_core.file_transactions import document_transaction, FileTransaction, recover_file_transactions
from rk_core.snapshot_consistency import verify_data_tree
from rk_core.sync_atomic import commit_staged, SyncRecoveryRequired

class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.files=self.root/'dokumenty';self.folder=self.files/'sprawa_1';self.folder.mkdir(parents=True)
        self.drafts=self.root/'projekty_pism';self.drafts.mkdir();self.dbpath=self.root/'sprawnik.sqlite3'
        self.old=self.folder/'old.txt';self.old.write_bytes(b'old')
        with self.db() as c:
            c.executescript('''CREATE TABLE cases(id INTEGER PRIMARY KEY,title TEXT,signature TEXT); CREATE TABLE tasks(id INTEGER PRIMARY KEY,case_id INT,title TEXT); CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT,password_hash TEXT,password_salt TEXT); CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE documents(id INTEGER PRIMARY KEY,case_id INT,stored_name TEXT,file_hash TEXT,title TEXT,original_name TEXT); CREATE TABLE document_versions(id INTEGER PRIMARY KEY,document_id INT,stored_name TEXT,file_hash TEXT); CREATE TABLE recycle_bin(entity_type TEXT,case_id INT,payload_json TEXT);''')
            c.execute('INSERT INTO documents(id,case_id,stored_name,file_hash) VALUES(1,1,?,?)',(self.old.name,hashlib.sha256(b'old').hexdigest()))
    def tearDown(self): self.tmp.cleanup()
    @contextlib.contextmanager
    def db(self):
        with contextlib.closing(sqlite3.connect(self.dbpath)) as c:
            with c:yield c
    def test_file_rollback(self):
        new=self.folder/'new.txt'
        with self.assertRaisesRegex(RuntimeError,'injected'):
            with document_transaction(self.db,self.files) as (c,tx):
                tx.write(new,b'new');tx.retire(self.old)
                c.execute("UPDATE documents SET stored_name='new.txt'")
                raise RuntimeError('injected')
        self.assertEqual(self.old.read_bytes(),b'old');self.assertFalse(new.exists())
        with self.db() as c:self.assertEqual(c.execute('SELECT stored_name FROM documents').fetchone()[0],'old.txt')
    def test_commit_and_retire(self):
        new=self.folder/'new.txt'
        with document_transaction(self.db,self.files) as (c,tx):
            tx.write(new,b'new');tx.retire(self.old)
            c.execute("UPDATE documents SET stored_name='new.txt',file_hash=?",(hashlib.sha256(b'new').hexdigest(),))
        self.assertFalse(self.old.exists());self.assertEqual(new.read_bytes(),b'new')
    def test_interrupted_before_commit(self):
        tx=FileTransaction(self.files);new=self.folder/'new.txt';tx.write(new,b'new');tx.retire(self.old)
        recover_file_transactions(self.db,self.files)
        self.assertTrue(self.old.exists());self.assertFalse(new.exists())
    def test_interrupted_after_commit(self):
        tx=FileTransaction(self.files);new=self.folder/'new.txt';tx.write(new,b'new');tx.retire(self.old)
        with self.db() as c:c.execute("UPDATE documents SET stored_name='new.txt'")
        recover_file_transactions(self.db,self.files)
        self.assertFalse(self.old.exists());self.assertTrue(new.exists())
    def test_retire_shared_file(self):
        with self.db() as c:c.execute("INSERT INTO documents(id,case_id,stored_name,file_hash) VALUES(2,1,'old.txt','')")
        with document_transaction(self.db,self.files) as (c,tx):
            tx.retire(self.old);c.execute('DELETE FROM documents WHERE id=1')
        self.assertTrue(self.old.exists())
    def test_hash_mismatch(self):
        self.old.write_bytes(b'tampered')
        with self.assertRaisesRegex(RuntimeError,'Niezgodna suma'):
            verify_data_tree(self.dbpath,self.files,self.drafts,max_schema=333)
    def test_stage_manifest_changed(self):
        hashes=verify_data_tree(self.dbpath,self.files,self.drafts,max_schema=333)
        self.old.unlink()
        with self.assertRaisesRegex(RuntimeError,'zmienił się'):
            verify_data_tree(self.dbpath,self.files,self.drafts,max_schema=333,expected=hashes)
    def test_legacy_db_restore_missing_document(self):
        self.old.unlink()
        with self.assertRaisesRegex(RuntimeError,'Niekompletny'):
            verify_data_tree(self.dbpath,self.files,self.drafts,max_schema=333)
    def test_future_schema_rejected(self):
        with self.db() as c:c.execute('PRAGMA user_version=999')
        with self.assertRaisesRegex(RuntimeError,'Nowszy schemat'):
            with migration_connection(self.dbpath,self.root,333): pass
        with self.db() as c:self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],999)
    def test_migration_rollback_across_scripts(self):
        with self.db() as c:c.execute('PRAGMA user_version=331')
        with self.assertRaisesRegex(RuntimeError,'injected'):
            with migration_connection(self.dbpath,self.root,333) as c:
                c.executescript('CREATE TABLE new_table(id INT); INSERT INTO new_table VALUES(1);')
                c.executescript('CREATE TABLE other_table(id INT);')
                c.execute('PRAGMA user_version=333');raise RuntimeError('injected')
        with self.db() as c:
            self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],331)
            self.assertIsNone(c.execute("SELECT 1 FROM sqlite_master WHERE name='new_table'").fetchone())
    def test_exclusive_lease_other_process(self):
        code='from rk_core.data_lease import DataLease, LeaseBusy; import sys\ntry:\n with DataLease(sys.argv[1]): pass\nexcept LeaseBusy: sys.exit(7)'
        with DataLease(self.root):
            with self.assertRaises(LeaseBusy):
                with DataLease(self.root): pass
            p=subprocess.run([sys.executable,'-c',code,str(self.root)],cwd=Path(__file__).parent,timeout=10)
            self.assertEqual(p.returncode,7)
        p=subprocess.run([sys.executable,'-c',code,str(self.root)],cwd=Path(__file__).parent,timeout=10)
        self.assertEqual(p.returncode,0)
    def test_lease_released_after_process_exit(self):
        code='from rk_core.data_lease import DataLease; import sys,os\nlease=DataLease(sys.argv[1]);lease.acquire();os._exit(23)'
        p=subprocess.run([sys.executable,'-c',code,str(self.root)],cwd=Path(__file__).parent,timeout=10)
        self.assertEqual(p.returncode,23)
        with DataLease(self.root): pass
    def test_wal_replacement(self):
        stage=self.root/'stage';stage.mkdir();dbnew=stage/'sprawnik.sqlite3'
        with contextlib.closing(sqlite3.connect(dbnew)) as c:
            with self.db() as source: source.backup(c)
            c.execute('CREATE TABLE state(value TEXT)');c.execute("INSERT INTO state VALUES('new')");c.commit()
        with contextlib.closing(sqlite3.connect(self.dbpath)) as c:
            c.execute('PRAGMA journal_mode=WAL');c.execute('CREATE TABLE state(value TEXT)');c.execute("INSERT INTO state VALUES('old')");c.commit()
        backup=self.root/'backup_synchronizacji'/'backup';backup.mkdir(parents=True)
        with contextlib.closing(sqlite3.connect(self.dbpath)) as a, contextlib.closing(sqlite3.connect(backup/'sprawnik.sqlite3')) as b:a.backup(b)
        import shutil
        from rk_core.sync_atomic import seal_backup
        shutil.copytree(self.files,backup/'dokumenty');shutil.copytree(self.drafts,backup/'projekty_pism')
        seal_backup(backup)
        def verify(path):
            with contextlib.closing(sqlite3.connect(path)) as c: return c.execute('PRAGMA integrity_check').fetchone()==('ok',), 'integrity_check'
        commit_staged(self.root,backup,dbnew,stage,(),lambda a,b:None,verify)
        with self.db() as c:self.assertEqual(c.execute('SELECT value FROM state').fetchone()[0],'new')

class RuntimeFaults(unittest.TestCase):
    def test_real_document_update_and_staged_restore(self):
        with tempfile.TemporaryDirectory() as td:
            env=dict(os.environ,SPRAWNIK_DATA_DIR=str(Path(td)/'data'),SPRAWNIK_HOST='127.0.0.1',SPRAWNIK_AUTO_SHUTDOWN='0',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
            p=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--runtime-child'],env=env,cwd=Path(__file__).parent,capture_output=True,text=True,encoding='utf-8',timeout=50)
            self.assertEqual(p.returncode,0,p.stdout+'\n'+p.stderr)


def runtime_child():
    import app
    from types import SimpleNamespace
    from unittest.mock import patch
    assert app.APP_MODE=='custom' and not app.DATA_DIR.exists()
    app.prepare_runtime();app.init_db();assert app.stop_worker(15)
    folder=app.FILES_DIR/'sprawa_1';folder.mkdir(parents=True,exist_ok=True)
    old=folder/'old.txt';old.write_bytes(b'old document')
    with app.db() as c:
        c.execute("INSERT INTO cases(id,title) VALUES(1,'Synthetic')")
        c.execute("INSERT INTO documents(id,case_id,title,stored_name,original_name,file_hash) VALUES(1,1,'Old','old.txt','old.txt',?)",(hashlib.sha256(b'old document').hexdigest(),))
    handler=SimpleNamespace(rk_runtime=app.Handler.rk_runtime,current_author=lambda f:'Tester',redirect=lambda *a:None)
    with patch.object(app,'audit',side_effect=RuntimeError('injected audit failure')):
        try: app.Handler.document_update(handler,1,{'title':'New'},{'file':('new.txt',b'new data')})
        except RuntimeError as exc: assert 'injected' in str(exc),exc
        else: raise AssertionError('Fault not reached')
    assert old.read_bytes()==b'old document'
    with app.db() as c:
        assert c.execute('SELECT stored_name FROM documents WHERE id=1').fetchone()[0]=='old.txt'
        assert c.execute('SELECT count(*) FROM document_versions').fetchone()[0]==0
    assert [p for p in folder.rglob('*') if p.is_file()]==[old]
    raw,_=app.create_data_snapshot_zip()
    ok,msg=app.schedule_data_snapshot_restore(raw,'fault-injection');assert ok,msg
    (app.PENDING_IMPORT_DOCS/'sprawa_1'/'old.txt').unlink()
    try: app.apply_pending_restore_if_any()
    except RuntimeError as exc: assert 'zmienił się' in str(exc),exc
    else: raise AssertionError('Incomplete stage accepted')
    assert old.read_bytes()==b'old document'
    assert app.PENDING_RESTORE_MARKER.exists()
    with app.db() as c:assert c.execute('SELECT stored_name FROM documents WHERE id=1').fetchone()[0]=='old.txt'
    print('Real document failure and tampered pending restore: OK')

if __name__=='__main__':
    if sys.argv[1:]==['--runtime-child']:runtime_child()
    else:unittest.main(verbosity=2)
