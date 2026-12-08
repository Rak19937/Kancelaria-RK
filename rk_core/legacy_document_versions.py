"""Compatibility for the exact historical upgraded schema 332 variant."""
import json
from pathlib import Path

from rk_core.schema_profiles import is_legacy_332


def migrate_legacy_document_versions(con, docs_root):
    version = int(con.execute('PRAGMA user_version').fetchone()[0])
    ident = int(con.execute('PRAGMA application_id').fetchone()[0])
    if not is_legacy_332(con, version, ident):
        return
    if not con.in_transaction:
        raise RuntimeError('Migracja wersji dokumentów wymaga transakcji')
    from rk_core.draft_integrity import attachment_hash
    from rk_core.schema_constraints23 import check_constraints
    check_constraints(con, version, legacy_document_versions=True)
    if con.execute('SELECT 1 FROM document_versions v LEFT JOIN documents d ON d.id=v.document_id WHERE d.id IS NULL LIMIT 1').fetchone():
        raise RuntimeError('Historyczna wersja bez dokumentu nadrzędnego')
    for column in ('file_hash', 'title', 'description'):
        con.execute(f"ALTER TABLE document_versions ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    for row in con.execute("SELECT v.id,v.stored_name,v.original_name,v.note,d.case_id FROM document_versions v JOIN documents d ON d.id=v.document_id").fetchall():
        vid, stored, original, note, case_id = row
        if not str(case_id).isdigit():
            raise RuntimeError('Nieprawidłowy identyfikator sprawy historycznej wersji')
        digest = attachment_hash(Path(docs_root) / f'sprawa_{case_id}', stored)
        # Original version title was not recorded; use the original file name.
        con.execute('UPDATE document_versions SET file_hash=?,title=?,description=? WHERE id=?',
                    (digest, original or '', note or '', vid))
    con.execute('CREATE UNIQUE INDEX uq_document_versions_document_version ON document_versions(document_id,version_no)')
    _migrate_trash_versions(con, docs_root, attachment_hash)
    check_constraints(con, version)


def _migrate_trash_versions(con, docs_root, attachment_hash):
    fields = {'file_hash', 'title', 'description'}
    for row in con.execute("SELECT id,payload_json FROM recycle_bin WHERE entity_type='document'").fetchall():
        trash_id, raw = row
        payload = json.loads(raw)
        changed = False
        for item in payload.get('_rk_versions', []):
            present = fields.intersection(item)
            if present == fields:
                continue
            if present or not {'stored_name', 'original_name', 'note'} <= item.keys():
                raise RuntimeError('Nierozpoznana historyczna wersja dokumentu w koszu')
            cid = payload.get('case_id')
            if not str(cid).isdigit() or not item['stored_name']:
                raise RuntimeError('Nieprawidłowa ścieżka historycznej wersji w koszu')
            item['file_hash'] = attachment_hash(Path(docs_root) / f'sprawa_{cid}', item['stored_name'])
            item['title'] = item['original_name'] or ''
            item['description'] = item['note'] or ''
            changed = True
        if changed:
            con.execute('UPDATE recycle_bin SET payload_json=? WHERE id=?',
                        (json.dumps(payload, ensure_ascii=False), trash_id))
