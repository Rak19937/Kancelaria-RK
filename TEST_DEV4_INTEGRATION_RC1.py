"""Synthetic recovery regression for the integration candidate; no customer data."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class TrashBoundaryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.docs=self.root/'dokumenty'; self.docs.mkdir()
        self.folder=self.docs/'sprawa_1'; self.folder.mkdir()
        self.file=self.folder/'old.pdf'; self.file.write_bytes(b'synthetic')
        self.con=sqlite3.connect(':memory:'); self.con.row_factory=sqlite3.Row
        self.addCleanup(self.con.close)
        self.con.executescript('''CREATE TABLE documents(id INTEGER PRIMARY KEY,case_id INTEGER,stored_name TEXT,file_hash TEXT);
        CREATE TABLE recycle_bin(id INTEGER PRIMARY KEY,entity_type TEXT,case_id INTEGER,label TEXT,payload_json TEXT);
        CREATE TABLE document_versions(id INTEGER PRIMARY KEY,document_id INTEGER,version_no INTEGER,stored_name TEXT,original_name TEXT,file_hash TEXT,title TEXT,description TEXT,created_by TEXT,created_at TEXT);''')
        self.addCleanup(patch.stopall)
        patch.object(app,'FILES_DIR',self.docs).start()
        patch.object(app,'audit',lambda *args:None).start()

    def insert(self, **changes):
        payload={'id':1,'case_id':1,'stored_name':'old.pdf','file_hash':hashlib.sha256(b'synthetic').hexdigest()}
        payload.update(changes)
        self.con.execute("INSERT INTO recycle_bin VALUES(1,'document',1,'synthetic',?)",(json.dumps(payload),))

    def rejected(self):
        with self.assertRaises((RuntimeError,FileNotFoundError)):
            app.restore_from_trash(self.con,1,'test')
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM documents').fetchone()[0],0)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM recycle_bin').fetchone()[0],1)

    def test_valid(self):
        self.insert()
        self.assertEqual(app.restore_from_trash(self.con,1,'test'),(True,1))
        self.assertEqual(self.con.execute('SELECT stored_name FROM documents').fetchone()[0],'old.pdf')

    def test_invalid_case_id(self):
        self.insert(case_id='1/../outside'); self.rejected()

    def test_case_mismatch(self):
        self.insert(case_id=2); self.rejected()

    def test_relative_traversal(self):
        self.insert(stored_name='../sprawa_1/old.pdf'); self.rejected()

    def test_absolute_path(self):
        self.insert(stored_name=str(self.file)); self.rejected()

    def version(self, **changes):
        entry={'version_no':1,'stored_name':'v1.pdf','original_name':'v1.pdf',
               'file_hash':hashlib.sha256(b'version').hexdigest(),'title':'v1','description':'',
               'created_by':'test','created_at':'2026-01-01'}
        entry.update(changes)
        return entry

    def test_valid_version(self):
        (self.folder/'v1.pdf').write_bytes(b'version')
        self.insert(_rk_versions=[self.version()])
        self.assertEqual(app.restore_from_trash(self.con,1,'test'),(True,1))
        self.assertEqual(self.con.execute('SELECT stored_name FROM document_versions').fetchone()[0],'v1.pdf')

    def test_invalid_version_path(self):
        self.insert(_rk_versions=[self.version(stored_name='../sprawa_1/old.pdf')]); self.rejected()

    def test_invalid_stored_name_type(self):
        self.insert(stored_name=0); self.rejected()

    def test_hash_mismatch(self):
        self.insert(file_hash='0'*64); self.rejected()

    def test_symlink_case_directory(self):
        outside=self.root/'outside'; self.folder.rename(outside)
        try: self.folder.symlink_to(outside,target_is_directory=True)
        except (OSError,NotImplementedError): self.skipTest('Symlinks unavailable')
        self.insert(); self.rejected()

    def test_symlink_file(self):
        outside=self.root/'outside.pdf'; self.file.rename(outside)
        try: self.file.symlink_to(outside)
        except (OSError,NotImplementedError): self.skipTest('Symlinks unavailable')
        self.insert(); self.rejected()


if __name__=='__main__': unittest.main()
