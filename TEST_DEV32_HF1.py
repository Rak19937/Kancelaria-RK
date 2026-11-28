"""DEV3.2 HF1: dependency-bound SQL approvals, synthetic source fixtures only."""
from __future__ import annotations
import ast
import json
from pathlib import Path
import tempfile
import unittest
from rk_sql_audit import dependency_inventory, digest, dynamic_sites, inspect_sql, load_reviews, LEDGER


class DependencyReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.source='from provider import table\ncon.execute(f"SELECT * FROM {table}")\n'
        self.write('app.py',self.source)
        self.write('provider.py','table="cases"\n')
        self.write('tests_fixtures/schema.sql','CREATE TABLE cases(id INTEGER);\n')
        self.write('RK_KANCELARIA_PORTABLE.spec','x=1\n')
        self.site=dynamic_sites(ast.parse(self.source))[0]
        self.document={'format':2,'dependency_inventory':dependency_inventory(self.root),'files':{
            'app.py':{'source_sha256':digest(self.source),'sites':[dict(self.site,reason='synthetic reviewed dependency')]}}}
        self.write(str(LEDGER),json.dumps(self.document))

    def write(self,name,data):
        p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data,encoding='utf-8')

    def scan(self):
        source=(self.root/'app.py').read_text('utf-8')
        return inspect_sql(ast.parse(source),source,'app.py',load_reviews(self.root))

    def assert_reopened(self):
        pending,accepted=self.scan()
        self.assertEqual(len(pending),1);self.assertEqual(accepted,[])

    def test_exact_inventory_accepted(self):
        pending,accepted=self.scan()
        self.assertEqual(pending,[]);self.assertEqual(len(accepted),1)

    def test_changed_provider_reopens_unchanged_sink(self):
        self.write('provider.py','table=external_value\n')
        self.assert_reopened()

    def test_new_caller_reopens(self):
        self.write('new_caller.py','from provider import table\n')
        self.assert_reopened()

    def test_deleted_provider_reopens(self):
        (self.root/'provider.py').unlink();self.assert_reopened()

    def test_sql_fixture_change_reopens(self):
        self.write('tests_fixtures/schema.sql','CREATE TABLE cases(id INTEGER, note TEXT);\n')
        self.assert_reopened()

    def test_ci_change_reopens(self):
        self.write('.github/workflows/test.yml','name: synthetic\n')
        self.assert_reopened()

    def test_reports_caches_and_line_endings_do_not_reopen(self):
        self.write('RAPORT.json','{}');self.write('README.md','notes')
        self.write('__pycache__/generated.py','x=1')
        self.write('build/generated.py','x=1')
        (self.root/'provider.py').write_bytes(b'table="cases"\r\n')
        self.assertEqual(len(self.scan()[1]),1)

    def test_old_ledger_cannot_approve(self):
        self.document['format']=1;self.write(str(LEDGER),json.dumps(self.document))
        self.assert_reopened()

    def test_unknown_dynamic_call_stays_open(self):
        self.write('app.py',self.source+'con.execute(untrusted_query)\n')
        pending,accepted=self.scan()
        self.assertEqual(len(pending),2);self.assertEqual(accepted,[])

    def test_real_report_reopens_and_keeps_other_findings(self):
        from RK_DEV5_AUDYT_REPO import run
        self.write('app.py',self.source+'try: pass\n'+'except '+'Exception: '+'pass\n')
        report=run(self.root)
        self.assertEqual(report['sql_reviewed_count'],0)
        self.assertEqual(report['sql_unreviewed_count'],1)
        self.assertEqual(report['by_code']['BROAD_EXCEPT_PASS'],1)


if __name__=='__main__':unittest.main(verbosity=2)
