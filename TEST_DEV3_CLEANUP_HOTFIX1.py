"""Synthetic regression; no client data."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from rk_core.database import migration_connection
from rk_core.db_identity import APPLICATION_ID, check_identity

FIXTURE = Path(__file__).resolve().parent / 'tests_fixtures' / 'rk_schema_332.sql'


class Historical332Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / 'sprawnik.sqlite3'
        with closing(sqlite3.connect(self.db)) as con:
            con.executescript(FIXTURE.read_text(encoding='utf-8'))
            con.executescript("""
                DROP TABLE document_versions;
                CREATE TABLE document_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    version_no INTEGER NOT NULL,
                    stored_name TEXT NOT NULL,
                    original_name TEXT NOT NULL,
                    note TEXT DEFAULT '',
                    created_by TEXT DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX idx_doc_versions_doc ON document_versions(document_id);
                CREATE INDEX idx_document_versions_document ON document_versions(document_id,version_no DESC);
            """)
            con.commit()

    def migrate(self):
        with migration_connection(self.db, self.root, 334) as con:
            columns = {r[1] for r in con.execute('PRAGMA table_info(document_versions)')}
            self.assertTrue({'file_hash','title','description','note'} <= columns)

    def test_empty_legacy_then_idempotent(self):
        self.migrate()
        self.migrate()
        with closing(sqlite3.connect(self.db)) as con:
            self.assertEqual(check_identity(con,334),332)

    def insert_version(self, *, duplicate=False, missing=False):
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("INSERT INTO cases(id,title) VALUES(1,'Synthetic')")
            con.execute("INSERT INTO documents(id,case_id,title) VALUES(1,1,'Document')")
            con.execute("INSERT INTO document_versions(document_id,version_no,stored_name,original_name,note) VALUES(1,1,'v.pdf','old.pdf','old note')")
            if duplicate:
                con.execute("INSERT INTO document_versions(document_id,version_no,stored_name,original_name) VALUES(1,1,'v.pdf','old.pdf')")
            con.commit()
        if not missing:
            p = self.root / 'dokumenty' / 'sprawa_1' / 'v.pdf'
            p.parent.mkdir(parents=True)
            p.write_bytes(b'old bytes')

    def test_nonempty_preserved_and_hashed(self):
        self.insert_version()
        self.migrate()
        with closing(sqlite3.connect(self.db)) as con:
            self.assertEqual(con.execute('SELECT note,description,title,file_hash FROM document_versions').fetchone(),
                             ('old note','old note','old.pdf',hashlib.sha256(b'old bytes').hexdigest()))
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("INSERT INTO document_versions(document_id,version_no,stored_name,original_name) VALUES(1,1,'other','other')")

    def test_duplicate_rejected(self):
        self.insert_version(duplicate=True)
        with self.assertRaises(RuntimeError):
            self.migrate()

    def test_missing_file_rolls_back(self):
        self.insert_version(missing=True)
        with self.assertRaises((RuntimeError,FileNotFoundError)):
            self.migrate()
        with closing(sqlite3.connect(self.db)) as con:
            self.assertNotIn('file_hash', {r[1] for r in con.execute('PRAGMA table_info(document_versions)')})
            self.assertEqual(con.execute('SELECT note FROM document_versions').fetchone()[0],'old note')

    def insert_trash_version(self, *, missing=False):
        payload = {'case_id': 1, '_rk_versions': [
            {'id': 7, 'document_id': 3, 'version_no': 1,
             'stored_name': 'trash.pdf', 'original_name': 'old trash.pdf',
             'note': 'trash note', 'created_by': '',
             'created_at': '2026-01-01 00:00:00'}]}
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("INSERT INTO recycle_bin(entity_type,payload_json) VALUES('document',?)",
                        (json.dumps(payload),))
            con.commit()
        if not missing:
            path = self.root / 'dokumenty' / 'sprawa_1' / 'trash.pdf'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'trash bytes')
        return payload

    def test_trash_version_preserved(self):
        original = self.insert_trash_version()
        self.migrate()
        self.migrate()
        with closing(sqlite3.connect(self.db)) as con:
            item = json.loads(con.execute('SELECT payload_json FROM recycle_bin').fetchone()[0])['_rk_versions'][0]
            self.assertEqual(item, {**original['_rk_versions'][0],
                'title': 'old trash.pdf', 'description': 'trash note',
                'file_hash': hashlib.sha256(b'trash bytes').hexdigest()})

    def test_missing_trash_file_rolls_back(self):
        original = self.insert_trash_version(missing=True)
        with self.assertRaises((RuntimeError, FileNotFoundError)):
            self.migrate()
        with closing(sqlite3.connect(self.db)) as con:
            self.assertEqual(json.loads(con.execute('SELECT payload_json FROM recycle_bin').fetchone()[0]), original)
            self.assertNotIn('file_hash', {r[1] for r in con.execute('PRAGMA table_info(document_versions)')})

    def test_current_schema_not_relaxed(self):
        with closing(sqlite3.connect(self.db)) as con:
            con.execute(f'PRAGMA application_id={APPLICATION_ID}')
            con.execute('PRAGMA user_version=334')
            with self.assertRaises(RuntimeError):
                check_identity(con,334)

    def test_unrelated_missing_column_rejected(self):
        with closing(sqlite3.connect(self.db)) as con:
            con.execute('ALTER TABLE case_notes RENAME COLUMN note TO bad_note')
            with self.assertRaises(RuntimeError):
                check_identity(con,334)


if __name__ == '__main__':
    unittest.main()
