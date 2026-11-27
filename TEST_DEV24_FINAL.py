"""DEV2.4 recovery state transitions and verified preview regression.
All tests use temporary synthetic data; no real user Data.
"""
import contextlib
import hashlib
import io
import json
import shutil
import subprocess
import sys
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from TEST_DEV21_RECOVERY import make_rk_db, check_db
from rk_core import sync_atomic as s
from rk_core.data_lease import DataLease
from rk_core.recovery23 import marker_hash, verified_draft_bytes


class StateTransitions(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.live=self.root/'Data';self.live.mkdir()
        self.stage=self.root/'stage';self.stage.mkdir()
        self.backup=self.live/'backup_synchronizacji'/'test';self.backup.mkdir(parents=True)
        for root,value in ((self.live,'old'),(self.backup,'old'),(self.stage,'new')):
            make_rk_db(root/'sprawnik.sqlite3',value)
            for name in s.ALL_DIRS:
                (root/name).mkdir();(root/name/'file.txt').write_text(value)
        s.seal_backup(self.backup)
    def tearDown(self):self.tmp.cleanup()
    def marker(self):
        p=self.live/'pending_restore'/'restore.json';p.parent.mkdir(exist_ok=True)
        p.write_text('{"synthetic":true}')
        return p
    def value(self):
        with contextlib.closing(sqlite3.connect(self.live/'sprawnik.sqlite3')) as c:return c.execute('SELECT value FROM content').fetchone()[0]
    def replace(self,src,dst):
        shutil.rmtree(dst);s.durable_replace(src,dst)
    def resume(self):
        with DataLease(self.live):return s._recover_interrupted_locked(self.live)
    def commit(self,**kw):
        with DataLease(self.live):s.commit_staged(self.live,self.backup,self.stage/'sprawnik.sqlite3',self.stage,s.ALL_DIRS,self.replace,check_db,**kw)
    def rescue(self,**kw):
        with DataLease(self.live):return s.rescue_full_state(self.live,self.stage,**kw)
    def journal(self):return json.loads((self.live/s.JOURNAL).read_text())
    def test_rescue_commit_then_cleanup_failure_no_replay(self):
        p=self.marker()
        with patch.object(s,'finish_pending',side_effect=OSError('injected')):
            with self.assertRaises(OSError):self.rescue(pending_marker=marker_hash(p))
        self.assertIn('committed',self.journal());self.assertEqual(self.value(),'new')
        with patch.object(s,'restore_from_backup',side_effect=AssertionError('replayed committed state')):self.resume()
        self.assertFalse(p.exists());self.assertFalse((self.live/s.JOURNAL).exists())
    def test_rescue_before_commit_changed_marker_blocks_without_writes(self):
        p=self.marker()
        with patch.object(s,'restore_from_backup',side_effect=OSError('interrupted before replacement')):
            with self.assertRaises(OSError):self.rescue(pending_marker=marker_hash(p))
        self.assertNotIn('committed',self.journal())
        p.write_text('other request');doc=self.live/'dokumenty'/'file.txt';doc.write_text('new external bytes')
        with self.assertRaisesRegex(RuntimeError,'zmienił'):self.resume()
        self.assertEqual(doc.read_text(),'new external bytes');self.assertEqual(self.value(),'old')
    def test_rescue_committed_changed_data_never_overwritten(self):
        p=self.marker()
        with patch.object(s,'finish_pending',side_effect=OSError('injected')):
            with self.assertRaises(OSError):self.rescue(pending_marker=marker_hash(p))
        doc=self.live/'dokumenty'/'file.txt';doc.write_text('changed')
        with self.assertRaisesRegex(RuntimeError,'Zatwierdzony stan'):self.resume()
        self.assertEqual(doc.read_text(),'changed');self.assertTrue(p.exists())
    def test_rescue_marker_absent_before_commit_blocks(self):
        p=self.marker()
        with patch.object(s,'restore_from_backup',side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):self.rescue(pending_marker=marker_hash(p))
        p.unlink()
        with self.assertRaisesRegex(RuntimeError,'zmienił'):self.resume()
        self.assertEqual(self.value(),'old')
    def test_rescue_marker_consumed_after_commit_restarts_without_replay(self):
        p=self.marker();real=s.finish_pending
        def fail_after(*args):real(*args);raise OSError('after unlink')
        with patch.object(s,'finish_pending',side_effect=fail_after):
            with self.assertRaises(OSError):self.rescue(pending_marker=marker_hash(p))
        self.assertFalse(p.exists());self.assertIn('committed',self.journal())
        with patch.object(s,'restore_from_backup',side_effect=AssertionError('replay')):self.resume()
        self.assertEqual(self.value(),'new')
    def test_supersede_changed_pending_directory_before_replay_blocks(self):
        p=self.marker();(self.live/s.JOURNAL).write_text('broken')
        with patch.object(s,'restore_from_backup',side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):self.rescue(supersede=True)
        p.write_text('new request')
        with self.assertRaisesRegex(RuntimeError,'Katalog recovery zmienił'):self.resume()
        self.assertEqual(self.value(),'old');self.assertEqual(p.read_text(),'new request')
    def test_supersede_partial_retirement_restarts_without_replay(self):
        p=self.marker();(self.live/s.JOURNAL).write_text('broken')
        for name in s.RAW_DIRS[2:]:
            d=self.live/name;d.mkdir();(d/'test.json').write_text('intent')
        real=s.durable_replace
        def fail(src,dst):
            real(src,dst)
            if Path(dst).parent.name=='retired' and Path(src).name==s.RAW_DIRS[2]:raise OSError('after first retirement')
        with patch.object(s,'durable_replace',side_effect=fail):
            with self.assertRaises(OSError):self.rescue(supersede=True)
        self.assertIn('committed',self.journal());self.assertEqual(self.value(),'new')
        with patch.object(s,'restore_from_backup',side_effect=AssertionError('replay')):self.resume()
        self.assertFalse(p.exists());self.assertFalse((self.live/s.JOURNAL).exists())
        for name in s.RAW_DIRS[2:]:self.assertFalse((self.live/name).exists())
    def test_normal_commit_mismatched_marker_blocks_before_write(self):
        p=self.marker();digest=marker_hash(p);p.write_text('new request')
        with self.assertRaisesRegex(RuntimeError,'zmienił'):self.commit(pending_marker=digest)
        self.assertEqual(self.value(),'old');self.assertFalse((self.live/s.JOURNAL).exists())
    def test_normal_rollback_mismatched_marker_blocks_before_write(self):
        p=self.marker();digest=marker_hash(p)
        with patch.object(s,'durable_replace',side_effect=OSError('fault before replacement and rollback')):
            with self.assertRaises(s.SyncRecoveryRequired):self.commit(pending_marker=digest)
        p.write_text('new request');doc=self.live/'dokumenty'/'file.txt';doc.write_text('external change')
        with self.assertRaisesRegex(RuntimeError,'zmienił'):self.resume()
        self.assertEqual(doc.read_text(),'external change');self.assertEqual(self.value(),'old')
    def test_normal_committed_marker_mismatch_blocks_without_replay(self):
        p=self.marker()
        with patch.object(s,'finish_pending',side_effect=OSError('fault')):
            with self.assertRaises(OSError):self.commit(pending_marker=marker_hash(p))
        p.write_text('different request')
        with self.assertRaisesRegex(RuntimeError,'zmienił'):self.resume()
        self.assertEqual(self.value(),'new');self.assertEqual(p.read_text(),'different request')

    def test_normal_sync_rejects_pending_file_intent(self):
        d=self.live/'.rk_file_transactions';d.mkdir();(d/'op.json').write_text('{}')
        with self.assertRaisesRegex(RuntimeError,'Niedokończona transakcja'):self.commit()
        self.assertEqual(self.value(),'old');self.assertFalse((self.live/s.JOURNAL).exists())
    def test_real_process_exit_after_rescue_commit(self):
        p=self.marker()
        code="""import os,sys
from pathlib import Path
from unittest.mock import patch
from rk_core import sync_atomic as s
from rk_core.data_lease import DataLease
from rk_core.recovery23 import marker_hash
live,stage=map(Path,sys.argv[1:]);real=s._journal_write
def stop(path,meta):
    real(path,meta)
    if 'committed' in meta:os._exit(79)
with DataLease(live),patch.object(s,'_journal_write',side_effect=stop):
    s.rescue_full_state(live,stage,pending_marker=marker_hash(live/'pending_restore'/'restore.json'))
"""
        result=subprocess.run([sys.executable,'-c',code,str(self.live),str(self.stage)],cwd=Path(__file__).parent,timeout=40)
        self.assertEqual(result.returncode,79);self.assertEqual(self.value(),'new');self.assertIn('committed',self.journal())
        with patch.object(s,'restore_from_backup',side_effect=AssertionError('replayed committed state')):self.resume()
        self.assertFalse(p.exists());self.assertFalse((self.live/s.JOURNAL).exists())
    def test_sync_first_install_preserves_local_backup_key(self):
        import rk_sync
        dest=self.root/'empty_install';dest.mkdir()
        for name in s.ALL_DIRS:(dest/name).mkdir()
        with contextlib.closing(sqlite3.connect(self.stage/'sprawnik.sqlite3')) as c:
            c.execute("INSERT INTO app_settings(key,value) VALUES('backup_key_dpapi','synthetic-key')");c.commit()
        with DataLease(self.stage),DataLease(dest):
            rk_sync._copy_full_state_locked(self.stage,dest,'legacy_test',local_from_source=True)
        with contextlib.closing(sqlite3.connect(dest/'sprawnik.sqlite3')) as c:
            self.assertEqual(c.execute("SELECT value FROM app_settings WHERE key='backup_key_dpapi'").fetchone()[0],'synthetic-key')



class PreviewVerified(unittest.TestCase):
    def test_text_preview_reads_verified_buffer_not_changed_path(self):
        from rk_unified_preview import render_preview
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'draft.txt';p.write_bytes(b'correct original')
            data=verified_draft_bytes(p.parent,p.name,hashlib.sha256(b'correct original').hexdigest())
            p.write_bytes(b'changed content')
            html=render_preview(p,p.name,'/draft/1/file',verified_data=data)
            self.assertIn('correct original',html);self.assertNotIn('changed content',html)
    def test_pdf_and_tiff_render_verified_buffer(self):
        from rk_unified_preview import serve_pdf_page,serve_tiff_as_png
        import fitz
        from PIL import Image
        class H:
            path='/preview/draft/1/page/1';headers={}
            def __init__(self):self.wfile=io.BytesIO();self.status=None
            def send_response(self,status):self.status=status
            def send_header(self,*args):pass
            def end_headers(self):pass
            def send_error(self,status,*args):self.status=status
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'draft.pdf'
            with fitz.open() as pdf:pdf.new_page();raw=pdf.tobytes()
            p.write_bytes(b'bad PDF');h=H();serve_pdf_page(h,p,1,verified_data=raw)
            self.assertEqual(h.status,200);self.assertTrue(h.wfile.getvalue().startswith(b'\x89PNG'))
            p=root/'draft.tiff';p.write_bytes(b'bad TIFF');out=io.BytesIO();Image.new('RGB',(20,20),'white').save(out,format='TIFF')
            h=H();serve_tiff_as_png(h,p,verified_data=out.getvalue());self.assertEqual(h.status,200);self.assertTrue(h.wfile.getvalue().startswith(b'\x89PNG'))
    def test_draft_asset_handler_rejects_modified_pdf_and_tiff(self):
        from rk_domains.http_documents import DocumentsHTTPMixin
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            @contextlib.contextmanager
            def db():
                with contextlib.closing(sqlite3.connect(':memory:')) as c:
                    c.row_factory=sqlite3.Row;c.execute('CREATE TABLE writing_projects(id,stored_name,original_name,file_hash)')
                    c.execute('INSERT INTO writing_projects VALUES(1,?,?,?)',(name,name,digest));yield c
            def unexpected(*args,**kw):raise AssertionError('unverified bytes were rendered')
            for name,part,page in [('draft.pdf','page',1),('draft.tiff','image',None)]:
                digest=hashlib.sha256(b'original').hexdigest();(root/name).write_bytes(b'tampered')
                h=SimpleNamespace(rk_runtime=SimpleNamespace(DRAFTS_DIR=root,FILES_DIR=root,db=db,document_state=unexpected,serve_pdf_page=unexpected,serve_tiff_as_png=unexpected))
                with self.assertRaisesRegex(RuntimeError,'Niezgodna'):DocumentsHTTPMixin.unified_preview_asset(h,'draft',1,part,page)


if __name__=='__main__':unittest.main(verbosity=2)
