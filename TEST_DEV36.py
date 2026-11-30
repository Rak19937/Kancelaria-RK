"""DEV3.6 regression with isolated synthetic files, SQLite and mock HTTP."""
from __future__ import annotations
import contextlib
import hashlib
import os
import subprocess
import sys
import io
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock
import urllib.error
import urllib.request

from rk_core.transfer_policy import (read_limited, TransferLimitError, CLOUD_JSON_BYTES,
    CLOUD_ERROR_BYTES, CLOUD_SNAPSHOT_BYTES)
from rk_domains.ocr import worker as w
import rk_cloud

ROOT=Path(__file__).resolve().parent

class Response(io.BytesIO):
    def __init__(self,data,headers=None):
        super().__init__(data); self.headers=headers or {}; self.status=200; self.calls=[]
    def read(self,n=-1):
        if n<0:raise AssertionError('unbounded read')
        self.calls.append(n);return super().read(n)

class TransferTests(unittest.TestCase):
    def test_exact_limit_and_empty(self):
        self.assertEqual(read_limited(Response(b'abc',{'Content-Length':'3'}),3),b'abc')
        self.assertEqual(read_limited(Response(b'',{'Content-Length':'0'}),0),b'')
    def test_header_rejects_before_read(self):
        for length in ('5','-1','1, 2','abc','١'):
            with self.subTest(length=length):
                r=Response(b'abcd',{'Content-Length':length})
                with self.assertRaises(TransferLimitError):read_limited(r,4)
                self.assertEqual(r.calls,[])
    def test_no_header_oversize(self):
        r=Response(b'abcde')
        with self.assertRaises(TransferLimitError):read_limited(r,4)
        self.assertEqual(r.calls,[5])
    def test_short_and_inconsistent_body(self):
        for data,n in ((b'a','2'),(b'abc','2')):
            with self.subTest(data=data,n=n), self.assertRaises(TransferLimitError):
                read_limited(Response(data,{'Content-Length':n}),4)
    def test_chunked_reads(self):
        data=b'x'*(1024*1024+10)
        r=Response(data)
        self.assertEqual(read_limited(r,len(data)),data)
        self.assertTrue(all(0<n<=1024*1024 for n in r.calls))
    def test_metadata_limit(self):
        r=Response(b'',{'Content-Length':str(CLOUD_JSON_BYTES+1)})
        with patch.object(rk_cloud.urllib.request,'build_opener',return_value=SimpleNamespace(open=lambda *a,**k:r)):
            with self.assertRaises(rk_cloud.CloudError):rk_cloud.health('https://example.invalid')
        self.assertEqual(r.calls,[]);self.assertTrue(r.closed)
    def test_error_limit_and_close(self):
        body=Response(b'')
        exc=urllib.error.HTTPError('https://example.invalid',500,'error',{'Content-Length':str(CLOUD_ERROR_BYTES+1)},body)
        with patch.object(rk_cloud.urllib.request,'build_opener',return_value=SimpleNamespace(open=Mock(side_effect=exc))):
            with self.assertRaises(rk_cloud.CloudError):rk_cloud.health('https://example.invalid')
        self.assertEqual(body.calls,[]);self.assertTrue(body.closed)
    def test_normal_404_still_means_missing(self):
        raw=b'{"error":"missing"}';body=Response(raw)
        exc=urllib.error.HTTPError('https://example.invalid',404,'missing',{'Content-Length':str(len(raw))},body)
        with patch.object(rk_cloud.urllib.request,'build_opener',return_value=SimpleNamespace(open=Mock(side_effect=exc))):
            self.assertFalse(rk_cloud.get_meta('https://example.invalid','test','').exists)
        self.assertTrue(body.closed)
    def test_pull_uses_snapshot_budget_only(self):
        with patch.object(rk_cloud,'_request',return_value=(b'abc',{'X-RK-Version':'2'},200)) as req:
            raw,meta=rk_cloud.pull_snapshot('https://example.invalid','test','')
            self.assertEqual((raw,meta.version),(b'abc',2))
            self.assertEqual(req.call_args.kwargs,{'max_bytes':CLOUD_SNAPSHOT_BYTES})
        self.assertEqual(CLOUD_SNAPSHOT_BYTES,512*1024*1024+50)
    def test_oversize_snapshot_rejected_before_body(self):
        r=Response(b'',{'Content-Length':str(CLOUD_SNAPSHOT_BYTES+1)})
        with patch.object(rk_cloud.urllib.request,'build_opener',return_value=SimpleNamespace(open=lambda *a,**k:r)):
            with self.assertRaises(rk_cloud.CloudError):rk_cloud.pull_snapshot('https://example.invalid','test','')
        self.assertEqual(r.calls,[])


class OCRTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.files=self.root/'dokumenty';self.dbpath=self.root/'test.sqlite3'
        (self.files/'sprawa_1').mkdir(parents=True);(self.files/'_inbox').mkdir()
        (self.files/'sprawa_1'/'pismo.txt').write_bytes(b'synthetic document')
        (self.files/'_inbox'/'wplyw.txt').write_bytes(b'synthetic inbox')
        with self.db() as con:
            con.executescript('''
CREATE TABLE documents(id INTEGER PRIMARY KEY,case_id INTEGER NOT NULL,title TEXT,original_name TEXT,stored_name TEXT,file_hash TEXT DEFAULT '',extracted_text TEXT DEFAULT '',indexed_at TEXT DEFAULT '',ocr_used INTEGER DEFAULT 0,ocr_status TEXT DEFAULT '',ocr_language TEXT DEFAULT '');
CREATE TABLE inbox_items(id INTEGER PRIMARY KEY,status TEXT DEFAULT 'pending',original_name TEXT,stored_name TEXT,extracted_text TEXT DEFAULT '',ocr_used INTEGER DEFAULT 0,ocr_status TEXT DEFAULT '',ocr_language TEXT DEFAULT '',suggestions_json TEXT DEFAULT '');
CREATE TABLE document_fts(document_id INTEGER,case_id INTEGER,title TEXT,filename TEXT,body TEXT);
''')
            con.execute("INSERT INTO documents(id,case_id,title,original_name,stored_name,file_hash,extracted_text,ocr_status) VALUES(1,1,'Test','pismo.txt','pismo.txt','old-hash','old text','tekst')")
            con.execute("INSERT INTO inbox_items(id,original_name,stored_name) VALUES(1,'wplyw.txt','wplyw.txt')")
            con.execute("INSERT INTO document_fts VALUES(1,1,'Test','pismo.txt','old text')")
            w.ensure_async_schema(con)
        w._STOP.clear();self.addCleanup(w.stop_worker)
        self.app=SimpleNamespace(db=self.db,FILES_DIR=self.files,extract_document_text=lambda *a,**kw:('',0,'blad_indeksowania',''),log_app_exception=lambda *args:None)
    @contextlib.contextmanager
    def db(self):
        with contextlib.closing(sqlite3.connect(self.dbpath,timeout=2)) as con:
            con.row_factory=sqlite3.Row;con.execute('PRAGMA foreign_keys=ON')
            with con:yield con
    def queue_both(self):
        with self.db() as con:w.queue_document(con,1);w.queue_job(con,1)
    def run_both(self):
        self.assertTrue(w.one_job(self.app));self.assertTrue(w.one_job(self.app));self.assertFalse(w.one_job(self.app))
    def test_returned_failure_preserves_document_and_enables_inbox_retry(self):
        self.queue_both();self.run_both()
        with self.db() as con:
            self.assertEqual([tuple(r) for r in con.execute('SELECT kind,state FROM rk_ocr_jobs ORDER BY kind')],[('document','error'),('inbox','error')])
            self.assertEqual(w.job_state(con,1)['state'],'error')
            self.assertEqual(con.execute('SELECT ocr_status FROM inbox_items').fetchone()[0],'blad_indeksowania')
            self.assertEqual(tuple(con.execute('SELECT extracted_text,file_hash,ocr_status FROM documents').fetchone()),('old text','old-hash','blad_indeksowania'))
            self.assertEqual(con.execute('SELECT body FROM document_fts').fetchone()[0],'old text')
        with patch.object(w,'start_worker'):
            self.assertTrue(w.retry_job(self.app,1))
        self.app.extract_document_text=lambda *a,**kw:('readable text',0,'tekst','')
        self.assertTrue(w.one_job(self.app))
        with self.db() as con:self.assertEqual(w.job_state(con,1)['state'],'ready')
    def test_xlsx_failure_and_retry_success(self):
        self.queue_both();self.app.extract_document_text=lambda *a,**kw:('',0,'blad_podgladu_xlsx','');self.run_both()
        with self.db() as con:
            self.assertEqual(con.execute('SELECT ocr_status FROM documents').fetchone()[0],'blad_podgladu_xlsx')
            self.assertEqual(con.execute('SELECT ocr_status FROM inbox_items').fetchone()[0],'blad_podgladu_xlsx')
            w.queue_document(con,1)
        self.app.extract_document_text=lambda *a,**kw:('new text',0,'tekst','')
        self.assertTrue(w.one_job(self.app))
        with self.db() as con:self.assertEqual(con.execute('SELECT extracted_text FROM documents').fetchone()[0],'new text')
    def test_unsupported_format_still_can_be_reviewed_manually(self):
        self.queue_both();self.app.extract_document_text=lambda *a,**kw:('',0,'bez_odczytu_formatu','');self.run_both()
        with self.db() as con:self.assertEqual(w.job_state(con,1)['state'],'ready')
    def test_missing_engine_still_allows_manual_review(self):
        self.queue_both();self.app.extract_document_text=lambda *a,**kw:('',0,'ocr_brak_silnika','');self.run_both()
        with self.db() as con:self.assertEqual(w.job_state(con,1)['state'],'ready')
    def test_old_false_ready_corrected_on_recovery(self):
        self.queue_both()
        with self.db() as con:
            con.execute("UPDATE rk_ocr_jobs SET state='ready'")
            con.execute("UPDATE inbox_analysis_jobs SET state='ready'")
            con.execute("UPDATE inbox_items SET ocr_status='blad_podgladu_xlsx'")
            con.execute("UPDATE documents SET ocr_status='blad_indeksowania'")
            w.recover_jobs(con);w.recover_jobs(con)
            self.assertEqual(con.execute("SELECT count(*) FROM rk_ocr_jobs WHERE state='error'").fetchone()[0],2)
            self.assertEqual(w.job_state(con,1)['state'],'error')
    def test_queued_retry_not_overridden(self):
        self.queue_both()
        with self.db() as con:
            con.execute("UPDATE inbox_items SET ocr_status='blad_indeksowania'")
            w.recover_jobs(con)
            self.assertEqual(w.job_state(con,1)['state'],'queued')
    def test_stale_failure_does_not_override_new_job(self):
        self.queue_both();j=w._claim(self.app)
        self.assertEqual(j['kind'],'document')
        with self.db() as con:w.queue_document(con,1,True)
        w._finish(self.app,j,('',0,'blad_indeksowania','','hash',None))
        with self.db() as con:self.assertEqual(con.execute("SELECT state FROM rk_ocr_jobs WHERE kind='document'").fetchone()[0],'queued')
    def test_fts_failure_rolls_back_document_update(self):
        with self.db() as con:
            w.queue_document(con,1)
            con.execute("CREATE TRIGGER reject_fts BEFORE INSERT ON document_fts BEGIN SELECT RAISE(ABORT,'synthetic index failure'); END")
        self.app.extract_document_text=lambda *a,**kw:('new text',0,'tekst','')
        self.assertTrue(w.one_job(self.app))
        with self.db() as con:
            self.assertEqual(con.execute("SELECT state FROM rk_ocr_jobs WHERE kind='document'").fetchone()[0],'error')
            self.assertEqual(con.execute('SELECT extracted_text FROM documents').fetchone()[0],'old text')
            self.assertEqual(con.execute('SELECT body FROM document_fts').fetchone()[0],'old text')
    def test_no_fts_table_is_supported(self):
        with self.db() as con:
            con.execute('DROP TABLE document_fts');w.queue_document(con,1)
        self.app.extract_document_text=lambda *a,**kw:('new text',0,'tekst','')
        self.assertTrue(w.one_job(self.app))
        with self.db() as con:
            self.assertEqual(con.execute("SELECT state FROM rk_ocr_jobs WHERE kind='document'").fetchone()[0],'ready')
    def test_oversize_source_rejected_without_extraction(self):
        with self.db() as con:w.queue_document(con,1)
        self.app.extract_document_text=Mock(side_effect=AssertionError('extractor must not run'))
        with patch('rk_core.snapshot_consistency.MAX_MEMBER',3):self.assertTrue(w.one_job(self.app))
        self.app.extract_document_text.assert_not_called()
        with self.db() as con:self.assertEqual(con.execute("SELECT state FROM rk_ocr_jobs WHERE kind='document'").fetchone()[0],'error')
    def test_linked_source_rejected(self):
        # Hard links are available on supported local Linux/Windows filesystems.
        original=self.files/'sprawa_1'/'pismo.txt'
        external=self.root/'outside.txt';external.write_bytes(b'outside')
        original.unlink()
        try:os.link(external,original)
        except OSError as exc:self.skipTest('Filesystem does not support hard links: '+str(exc))
        with self.db() as con:w.queue_document(con,1)
        self.app.extract_document_text=Mock(side_effect=AssertionError('linked source must not be read'))
        self.assertTrue(w.one_job(self.app));self.app.extract_document_text.assert_not_called()
        with self.db() as con:self.assertEqual(con.execute("SELECT state FROM rk_ocr_jobs WHERE kind='document'").fetchone()[0],'error')
    def test_raised_exception_projects_inbox_error(self):
        with self.db() as con:w.queue_job(con,1)
        def fail(*a,**kw):raise RuntimeError('synthetic extraction failure')
        self.app.extract_document_text=fail
        self.assertTrue(w.one_job(self.app))
        with self.db() as con:
            self.assertEqual(w.job_state(con,1)['state'],'error')
            self.assertEqual(con.execute('SELECT ocr_status FROM inbox_items').fetchone()[0],'blad_indeksowania')

class RecoveryContractTests(unittest.TestCase):
    def test_large_import_route_explained_on_export_and_import(self):
        s=(ROOT/'rk_domains/http_backups.py').read_text('utf-8')
        self.assertIn('Import w przeglądarce: całe żądanie maks. 64 MiB',s)
        self.assertIn('Kopie od 63 MiB przywracaj offline',s)
        a=(ROOT/'app.py').read_text('utf-8')
        self.assertIn("if path=='/recovery/snapshot-import' else ''",a)
        self.assertIn('MAX_POST_BYTES = 64 * 1024 * 1024',a)
        self.assertIn('--recover-snapshot',(ROOT/'ODZYSKAJ_DANE.bat').read_text('utf-8'))
    def test_no_payload_on_metadata_request(self):
        s=(ROOT/'rk_cloud_server.py').read_text('utf-8')
        self.assertIn("if kind=='meta':\n                row=con.execute('SELECT office_id,version,sha256,size_bytes,updated_at FROM",s)

class LargeSnapshotTests(unittest.TestCase):
    def test_large_encrypted_snapshot_offline_roundtrip(self):
        # Separate process prevents app imports from inheriting real data paths.
        with tempfile.TemporaryDirectory() as td:
            env=dict(os.environ,SPRAWNIK_DATA_DIR=str(Path(td)/'data'),SPRAWNIK_HOST='127.0.0.1',
                SPRAWNIK_OPEN_BROWSER='0',SPRAWNIK_AUTO_SHUTDOWN='0',RK_BACKUP_KEY='Test-only-password-123',
                PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
            env.pop('RK_DESKTOP_EXIT_FLAG',None)
            cp=subprocess.run([sys.executable,str(ROOT/'TEST_DEV36.py'),'--large-child'],cwd=ROOT,
                env=env,capture_output=True,text=True,encoding='utf-8',timeout=300)
            self.assertEqual(cp.returncode,0,cp.stdout+'\n'+cp.stderr)

def large_child():
    import app
    assert app.APP_MODE=='custom' and not app.DATA_DIR.exists()
    app.prepare_runtime();app.init_db();assert app.stop_worker(15)
    folder=app.FILES_DIR/'sprawa_1';folder.mkdir(parents=True,exist_ok=True)
    path=folder/'large.bin';h=hashlib.sha256()
    with path.open('wb') as out:
        for _ in range(65):
            data=os.urandom(1024*1024);out.write(data);h.update(data)
    digest=h.hexdigest()
    with app.db() as con:
        con.execute("INSERT INTO cases(id,title,subject) VALUES(1,'Synthetic large recovery','Test')")
        con.execute("INSERT INTO documents(case_id,title,stored_name,original_name,file_hash,ocr_status,indexed_at) VALUES(1,'Large','large.bin','large.bin',?,'bez_odczytu_formatu',CURRENT_TIMESTAMP)",(digest,))
    raw,_=app.create_data_snapshot_zip()
    assert len(raw)>app.MAX_POST_BYTES and len(raw)<=256*1024*1024
    secret='Test-only-password-123'
    backup=app.DATA_DIR.parent/'large-snapshot.rkenc';backup.write_bytes(app.encrypt_vault(raw,secret));del raw
    with app.db() as con:con.execute("UPDATE cases SET title='Changed after snapshot' WHERE id=1")
    result=app.offline_restore_snapshot(backup,secret)
    assert 'Przywrócono pełny snapshot' in result,result
    with app.db() as con:
        assert con.execute('SELECT title FROM cases WHERE id=1').fetchone()[0]=='Synthetic large recovery'
        assert con.execute('PRAGMA foreign_key_check').fetchone() is None
    with path.open('rb') as src:assert hashlib.file_digest(src,'sha256').hexdigest()==digest
    print('Encrypted >64 MiB offline roundtrip PASS')

if __name__=='__main__':
    if sys.argv[1:]==['--large-child']:large_child()
    else:unittest.main(verbosity=2)
