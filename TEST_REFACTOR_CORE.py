"""Tests for the new standalone core; no client data or real OCR subprocesses."""
from __future__ import annotations
import contextlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
import unittest
import zipfile
from rk_core.runtime import RuntimeServices, require_runtime, validate_mixins
from rk_core.data_guard import data_guard
from rk_core.snapshot_consistency import capture_snapshot, verify_restorable_database
from rk_domains.ocr import worker as w

SCHEMA='''
CREATE TABLE cases(id INTEGER PRIMARY KEY,title TEXT,signature TEXT);
CREATE TABLE tasks(id INTEGER PRIMARY KEY,case_id INT,title TEXT);
CREATE TABLE users(id INTEGER PRIMARY KEY,username TEXT,password_hash TEXT,password_salt TEXT);
CREATE TABLE user_sessions(id INTEGER PRIMARY KEY);
CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT);
CREATE TABLE documents(id INTEGER PRIMARY KEY,case_id INTEGER NOT NULL,title TEXT,original_name TEXT,stored_name TEXT,file_hash TEXT DEFAULT '',extracted_text TEXT DEFAULT '',indexed_at TEXT DEFAULT '',ocr_used INTEGER DEFAULT 0,ocr_status TEXT DEFAULT '',ocr_language TEXT DEFAULT '');
CREATE TABLE document_versions(id INTEGER PRIMARY KEY,document_id INTEGER REFERENCES documents(id),stored_name TEXT);
CREATE TABLE writing_projects(id INTEGER PRIMARY KEY,stored_name TEXT);
CREATE TABLE draft_versions(id INTEGER PRIMARY KEY,stored_name TEXT);
CREATE TABLE dev3_vault_files(id INTEGER PRIMARY KEY,stored_name TEXT);
CREATE TABLE inbox_items(id INTEGER PRIMARY KEY,status TEXT DEFAULT 'pending',original_name TEXT,stored_name TEXT,extracted_text TEXT DEFAULT '',ocr_used INTEGER DEFAULT 0,ocr_status TEXT DEFAULT '',ocr_language TEXT DEFAULT '',suggestions_json TEXT DEFAULT '');
CREATE TABLE document_fts(document_id INTEGER,case_id INTEGER,title TEXT,filename TEXT,body TEXT);
'''

class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.files=self.root/'dokumenty';self.drafts=self.root/'projekty_pism';self.dbpath=self.root/'test.sqlite3'
        self.files.mkdir();self.drafts.mkdir();(self.files/'sprawa_1').mkdir();(self.files/'_inbox').mkdir()
        (self.files/'sprawa_1'/'pismo.txt').write_bytes(b'pismo testowe');(self.files/'_inbox'/'wplyw.txt').write_bytes(b'w terminie 14 dni')
        with self.db() as con:
            con.executescript(SCHEMA)
            con.execute("INSERT INTO documents(id,case_id,title,original_name,stored_name,ocr_status) VALUES(1,1,'Pismo','pismo.txt','pismo.txt','kolejka')")
            con.execute("INSERT INTO inbox_items(id,original_name,stored_name) VALUES(1,'wplyw.txt','wplyw.txt')")
            con.execute("INSERT INTO user_sessions VALUES(1)")
            con.execute("INSERT INTO app_settings VALUES('cloud_token','fake-secret')")
            w.ensure_async_schema(con)
        w._STOP.clear()
        self.app=SimpleNamespace(db=self.db,FILES_DIR=self.files,extract_document_text=lambda name,raw,**kw:(raw.decode(),0,'tekst',''),log_app_exception=lambda *args:None)
    def tearDown(self):
        w.stop_worker();self.tmp.cleanup()
    @contextlib.contextmanager
    def db(self):
        with contextlib.closing(sqlite3.connect(self.dbpath,timeout=2)) as con:
            con.row_factory=sqlite3.Row;con.execute('PRAGMA foreign_keys=ON')
            with con:yield con
    def snapshot(self, backup=None):
        def default(src,dst):
            with contextlib.closing(sqlite3.connect(src)) as a, contextlib.closing(sqlite3.connect(dst)) as b:a.backup(b)
        return capture_snapshot(db_path=self.dbpath,data_dir=self.root,files_dir=self.files,drafts_dir=self.drafts,sqlite_backup=backup or default,version='test',schema_version=333,stamp='2026-11-27T12:00:00',temporary_name='.snapshot.sqlite3')

class QueueTests(Fixture):
    def test_both_kinds_same_queue(self):
        with self.db() as con:w.queue_document(con,1);w.queue_job(con,1)
        self.assertTrue(w.one_job(self.app));self.assertTrue(w.one_job(self.app));self.assertFalse(w.one_job(self.app))
        with self.db() as con:
            self.assertEqual(con.execute("SELECT count(*) FROM rk_ocr_jobs WHERE state='ready'").fetchone()[0],2)
            self.assertEqual(con.execute('SELECT extracted_text FROM documents').fetchone()[0],'pismo testowe')
            self.assertIn('14 dni',con.execute('SELECT suggestions_json FROM inbox_items').fetchone()[0])
            self.assertEqual(w.job_state(con,1)['state'],'ready')
    def test_document_upload_atomically_enqueues(self):
        with self.db() as con:
            con.execute("INSERT INTO documents(id,case_id,title,stored_name) VALUES(2,1,'Nowy','new.txt')")
            self.assertEqual(con.execute("SELECT state FROM rk_ocr_jobs WHERE kind='document' AND record_id=2").fetchone()[0],'queued')
    def test_document_replace_atomically_requeues(self):
        with self.db() as con:
            w.queue_document(con,1)
            before=con.execute("SELECT generation FROM rk_ocr_jobs WHERE kind='document' AND record_id=1").fetchone()[0]
            con.execute("UPDATE documents SET stored_name='new.txt' WHERE id=1")
            row=con.execute("SELECT state,generation FROM rk_ocr_jobs WHERE kind='document' AND record_id=1").fetchone()
            self.assertEqual(tuple(row),('queued',before+1))
    def test_interrupted_job_recovers(self):
        with self.db() as con:w.queue_document(con,1,True)
        claimed=w._claim(self.app)
        self.assertEqual(claimed['kind'],'document')
        with self.db() as con:w.recover_jobs(con)
        self.assertTrue(w.one_job(self.app))
        with self.db() as con:
            row=con.execute('SELECT * FROM rk_ocr_jobs').fetchone();self.assertEqual(row['state'],'ready');self.assertEqual(row['attempts'],2);self.assertEqual(row['force_ocr'],1)
    def test_legacy_recovery(self):
        with self.db() as con:
            con.execute("INSERT INTO inbox_analysis_jobs(inbox_id,state) VALUES(1,'processing')")
            w.recover_jobs(con)
            self.assertEqual(con.execute("SELECT count(*) FROM rk_ocr_jobs WHERE state='queued'").fetchone()[0],2)
    def test_stale_generation_cannot_write(self):
        with self.db() as con:w.queue_document(con,1)
        job=w._claim(self.app)
        with self.db() as con:w.queue_document(con,1,True)
        w._finish(self.app,job,('OLD',0,'tekst','','hash',None))
        with self.db() as con:
            self.assertEqual(con.execute('SELECT extracted_text FROM documents').fetchone()[0],'')
            self.assertEqual(con.execute('SELECT state FROM rk_ocr_jobs').fetchone()[0],'queued')
    def test_missing_source_is_error(self):
        (self.files/'sprawa_1'/'pismo.txt').unlink()
        with self.db() as con:w.queue_document(con,1)
        self.assertTrue(w.one_job(self.app))
        with self.db() as con:
            self.assertEqual(con.execute('SELECT state FROM rk_ocr_jobs').fetchone()[0],'error')
            self.assertEqual(con.execute('SELECT ocr_status FROM documents').fetchone()[0],'blad_indeksowania')
    def test_deleted_record_cleans_job(self):
        with self.db() as con:w.queue_document(con,1);con.execute('DELETE FROM documents WHERE id=1')
        self.assertFalse(w.one_job(self.app))
    def test_stop_prevents_late_write(self):
        with self.db() as con:w.queue_document(con,1)
        job=w._claim(self.app);w.stop_worker()
        w._finish(self.app,job,('OLD',0,'tekst','','hash',None))
        with self.db() as con:self.assertEqual(con.execute('SELECT state FROM rk_ocr_jobs').fetchone()[0],'processing')
    def test_ocr_does_not_hold_data_lock(self):
        entered=threading.Event();release=threading.Event()
        def slow(name,raw,**kw):
            entered.set();release.wait(3);return ('text',0,'tekst','')
        self.app.extract_document_text=slow
        with self.db() as con:w.queue_document(con,1)
        t=threading.Thread(target=w.one_job,args=(self.app,));t.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertTrue(data_guard().acquire(timeout=1));data_guard().release()
        finally:release.set();t.join(4)
        self.assertFalse(t.is_alive())

class SnapshotTests(Fixture):
    def test_zip_contains_files_and_no_sessions(self):
        raw=self.snapshot()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            self.assertIn('dokumenty/sprawa_1/pismo.txt',z.namelist());self.assertIn('dokumenty/_inbox/wplyw.txt',z.namelist())
            meta=json.loads(z.read('snapshot.json'));self.assertEqual(len(meta['file_sha256']),3)
            dest=self.root/'copy.sqlite3';dest.write_bytes(z.read('sprawnik.sqlite3'))
            verify_restorable_database(dest,z.namelist())
            with contextlib.closing(sqlite3.connect(dest)) as con:
                self.assertEqual(con.execute('SELECT count(*) FROM user_sessions').fetchone()[0],0)
                self.assertEqual(con.execute('SELECT count(*) FROM app_settings').fetchone()[0],0)
        self.assertFalse((self.root/'.snapshot.sqlite3').exists())
    def test_missing_document_rejects_snapshot(self):
        (self.files/'sprawa_1'/'pismo.txt').unlink()
        with self.assertRaisesRegex(RuntimeError,'Brak'):self.snapshot()
        self.assertFalse((self.root/'.snapshot.sqlite3').exists())
    def test_external_change_during_backup_rejected(self):
        def change(src,dst):
            with contextlib.closing(sqlite3.connect(src)) as a,contextlib.closing(sqlite3.connect(dst)) as b:a.backup(b)
            (self.files/'sprawa_1'/'pismo.txt').write_bytes(b'changed after copying DB')
        with self.assertRaisesRegex(RuntimeError,'zmieniły'):self.snapshot(change)
    def test_restore_missing_files_rejected(self):
        with self.assertRaisesRegex(RuntimeError,'Niekompletny'):verify_restorable_database(self.dbpath,[])

class RuntimeTests(unittest.TestCase):
    def test_runtime_requires_explicit_binding(self):
        with self.assertRaises(RuntimeError):require_runtime(object())
        services={'answer':1};r=RuntimeServices(services);h=SimpleNamespace(rk_runtime=r)
        self.assertEqual(require_runtime(h).answer,1);services['answer']=2;self.assertEqual(r.answer,2)
    def test_duplicate_module_method_rejected(self):
        class A:
            def same(self):pass
        class B:
            def same(self):pass
        with self.assertRaisesRegex(RuntimeError,'Kolizja'):validate_mixins([A,B],RuntimeServices({}))

if __name__=='__main__':unittest.main(verbosity=2)
