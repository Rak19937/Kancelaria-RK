"""DEV2.3 acceptance tests: synthetic DBs and temporary directories only."""
import io, zipfile
import contextlib
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from TEST_DEV21_RECOVERY import make_rk_db, check_db
from rk_core import sync_atomic as s
from rk_core.data_lease import DataLease
from rk_core.files import atomic_write_bytes, durable_replace
from rk_core.recovery23 import marker_hash, verified_draft_bytes
from rk_core.safe_paths import checked_chain
from rk_core.schema_constraints23 import check_constraints


class Recovery23(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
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
        shutil.rmtree(dst);durable_replace(src,dst)
    def test_committed_restore_is_not_replayed_or_rolled_back(self):
        marker=self.marker();digest=marker_hash(marker)
        with DataLease(self.live),patch.object(s,'finish_pending',side_effect=OSError('injected after commit')):
            with self.assertRaises(OSError):s.commit_staged(self.live,self.backup,self.stage/'sprawnik.sqlite3',self.stage,s.ALL_DIRS,self.replace,check_db,pending_marker=digest)
        self.assertEqual(self.value(),'new');self.assertTrue(marker.exists())
        journal=json.loads((self.live/s.JOURNAL).read_text());self.assertIn('committed',journal)
        s.recover_interrupted(self.live)
        self.assertEqual(self.value(),'new');self.assertFalse(marker.exists());self.assertFalse((self.live/s.JOURNAL).exists())
    def test_changed_marker_blocks_finalize(self):
        marker=self.marker();digest=marker_hash(marker)
        with DataLease(self.live),patch.object(s,'finish_pending',side_effect=OSError('injected')):
            with self.assertRaises(OSError):s.rescue_full_state(self.live,self.stage,pending_marker=digest)
        marker.write_text('other request')
        with self.assertRaisesRegex(RuntimeError,'zmienił'):s.recover_interrupted(self.live)
        self.assertTrue(marker.exists());self.assertTrue((self.live/s.JOURNAL).exists())
    def test_supersede_preserves_bad_journal_and_pending(self):
        marker=self.marker();journal=self.live/s.JOURNAL;journal.write_bytes(b'broken JSON')
        (marker.parent/'old_candidate.bin').write_bytes(b'old candidate')
        with DataLease(self.live):run=s.rescue_full_state(self.live,self.stage,supersede=True)
        self.assertEqual((run/'quarantine'/s.JOURNAL).read_bytes(),b'broken JSON')
        self.assertEqual((run/'quarantine'/'pending_restore'/'old_candidate.bin').read_bytes(),b'old candidate')
        self.assertEqual(self.value(),'new');self.assertFalse(marker.exists());self.assertFalse(journal.exists())
    def test_supersede_no_space_does_not_replace_old_intent(self):
        journal=self.live/s.JOURNAL;journal.write_bytes(b'bad')
        with DataLease(self.live),patch.object(s,'require_space',side_effect=OSError('no space')):
            with self.assertRaises(OSError):s.rescue_full_state(self.live,self.stage,supersede=True)
        self.assertEqual(self.value(),'old');self.assertEqual(journal.read_bytes(),b'bad')
    def test_constraint_profile_actual_historical_fixture(self):
        with contextlib.closing(sqlite3.connect(self.live/'sprawnik.sqlite3')) as c:
            check_constraints(c,332)
            c.execute('DROP TABLE draft_versions')
            c.execute('CREATE TABLE draft_versions(project_id INTEGER NOT NULL,version_no INTEGER NOT NULL,title TEXT NOT NULL,UNIQUE(project_id,version_no))')
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone(),('ok',))
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
            with self.assertRaisesRegex(RuntimeError,'klucza obcego'):check_constraints(c,332)
    def test_parent_link_rejected(self):
        external=self.root/'external';external.mkdir();(external/'nested').mkdir()
        link=self.root/'alias'
        if os.name=='nt':
            import subprocess
            p=subprocess.run(['cmd','/c','mklink','/J',str(link),str(external)],capture_output=True,timeout=15)
            self.assertEqual(p.returncode,0,p.stderr)
        else:link.symlink_to(external,target_is_directory=True)
        try:
            with self.assertRaisesRegex(RuntimeError,'Dowiązanie|reparse'):checked_chain(link/'nested')
        finally:
            if os.name=='nt':link.rmdir()
            else:link.unlink()
    def test_verified_draft_uses_original_bytes(self):
        root=self.live/'projekty_pism';p=root/'draft.txt';p.write_bytes(b'first')
        data=verified_draft_bytes(root,p.name,hashlib.sha256(b'first').hexdigest())
        p.write_bytes(b'other');self.assertEqual(data,b'first')
        with self.assertRaisesRegex(RuntimeError,'Niezgodna'):verified_draft_bytes(root,p.name,hashlib.sha256(b'first').hexdigest())
    def test_atomic_write_replaces_existing_file(self):
        p=self.root/'test';atomic_write_bytes(p,b'first');atomic_write_bytes(p,b'last');self.assertEqual(p.read_bytes(),b'last')

    def candidate_zip(self, tamper=False):
        from rk_core.snapshot_consistency import inventory_hashes
        hashes=inventory_hashes(self.stage/'sprawnik.sqlite3',self.stage/'dokumenty',self.stage/'projekty_pism')
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as z:
            for name in hashes:
                data=(self.stage/name).read_bytes()
                if tamper and name=='dokumenty/file.txt':data=b'tampered'
                z.writestr(name,data)
            z.writestr('snapshot.json',json.dumps({'format':'RK-KANCELARIA-DATA-SNAPSHOT','schema_version':332,'file_sha256':hashes}))
        return out.getvalue()
    def test_isolated_zip_stage(self):
        from rk_core.recovery23 import stage_snapshot
        dest=self.root/'emergency';dest.mkdir()
        hashes=stage_snapshot(self.candidate_zip(),dest,334)
        self.assertIn('sprawnik.sqlite3',hashes)
        self.assertEqual((dest/'dokumenty'/'file.txt').read_text(),'new')
        self.assertEqual(self.value(),'old')
    def test_tampered_zip_not_extracted(self):
        from rk_core.recovery23 import stage_snapshot
        dest=self.root/'emergency';dest.mkdir()
        with self.assertRaisesRegex(ValueError,'Niezgodna suma'):stage_snapshot(self.candidate_zip(tamper=True),dest,334)
        self.assertEqual(list(dest.iterdir()),[]);self.assertEqual(self.value(),'old')

if __name__=='__main__':unittest.main(verbosity=2)
