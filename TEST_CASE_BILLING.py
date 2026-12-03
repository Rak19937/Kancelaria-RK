import sqlite3
import unittest
from io import BytesIO
from zipfile import ZipFile
from rk_domains import case_billing as b

class BillingTest(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(':memory:'); self.con.row_factory=sqlite3.Row
        self.con.execute('PRAGMA foreign_keys=ON')
        self.con.executescript('''CREATE TABLE cases(id INTEGER PRIMARY KEY, title TEXT, signature TEXT, client TEXT);
        CREATE TABLE app_settings(key TEXT PRIMARY KEY, value TEXT, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE dev3_time_entries(id INTEGER PRIMARY KEY, case_id INTEGER REFERENCES cases(id) ON DELETE CASCADE, activity_date TEXT, minutes INTEGER, description TEXT, rate_grosze INTEGER, billable INTEGER);
        CREATE TABLE dev4_time_voids(entry_id INTEGER PRIMARY KEY REFERENCES dev3_time_entries(id) ON DELETE CASCADE);
        INSERT INTO cases VALUES(1,'Test','I C 1/26','Klient'),(2,'Druga','I C 2/26','Inny');''')
        b.ensure_billing_schema(self.con); b.ensure_billing_schema(self.con)
    def tearDown(self): self.con.close()
    def test_amount(self):
        self.assertEqual(b.amount('12,345'),1235)
        for value in ('NaN','inf','-2','tekst','99999999999'):
            with self.assertRaises(ValueError): b.amount(value)
    def test_tariffs(self):
        for mode,wp,want in [('value',500,90),('value',501,270),('value',6000,1800),('order',6000,1200),('alimony_value',24000,3600),('alimony_fixed',0,240),('divorce',0,720)]:
            t={**b.DEFAULT,'tariff':mode,'wps':wp*100}; self.assertEqual(b.minimum(t),want*100)
        self.assertEqual(b.estimate_limit({**b.DEFAULT,'tariff':'order','wps':600000}),600000)
        self.assertEqual(b.estimate_limit({**b.DEFAULT,'tariff':'divorce'}),432000)
        self.assertEqual(b.estimate_limit({**b.DEFAULT,'tariff':'value','wps':100}),9000)
    def test_modes(self):
        rows=[dict(minutes=90,rate_grosze=20000,billable=1),dict(minutes=30,rate_grosze=10000,billable=0)]
        base={**b.DEFAULT,'fee':100000,'months':3}
        for mode,expected in [('fixed',100000),('hourly',30000),('mixed',130000),('stage',100000),('subscription',300000),('custom',100000),('free',0)]:
            z=b.totals({**base,'mode':mode},rows,[]); self.assertEqual(z['gross'],expected); self.assertEqual(z['value'],35000)
    def test_discount_vat_and_schedule(self):
        t={**b.DEFAULT,'fee':100000,'vat':2300,'discount_bp':1000,'discount':10000}
        rows=[dict(kind='expense',amount=3000,day='2026-01-01'),dict(kind='payment',amount=50000,day='2026-01-01'),dict(kind='installment',amount=75000,day='2026-01-01'),dict(kind='overhead',amount=1000,day='2026-01-01')]
        z=b.totals(t,[],rows,today='2026-02-01'); self.assertEqual(z['net'],80000); self.assertEqual(z['gross'],98400); self.assertEqual(z['balance'],51400); self.assertEqual(z['overdue'],25000); self.assertEqual(z['margin'],79000)
    def test_case_scope_privacy_and_cascade(self):
        self.con.execute("INSERT INTO dev3_time_entries VALUES(1,1,'2026-01-01',60,'TAJEMNICA',20000,1)")
        with self.assertRaises(ValueError): b.assign_time(self.con,2,1,'first','jawne')
        b.assign_time(self.con,1,1,'first','Analiza akt')
        rows=b.rows_for(self.con,1,'first'); self.assertEqual(len(rows),1); self.assertEqual(len(b.rows_for(self.con,2,'first')),0)
        c=self.con.execute('SELECT * FROM cases WHERE id=1').fetchone(); t={**b.DEFAULT,'claim':72000}; z=b.totals(t,rows,[])
        result=b.court_text(c,'first',t,rows,z); self.assertIn('Analiza akt',result); self.assertNotIn('TAJEMNICA',result); self.assertNotIn('200.00',result)
        self.con.execute('INSERT INTO dev4_time_voids VALUES(1)'); self.assertEqual(b.rows_for(self.con,1,'first'),[])
        self.con.execute('DELETE FROM cases WHERE id=1'); self.assertEqual(self.con.execute('SELECT COUNT(*) FROM case_billing_time').fetchone()[0],0)
        self.assertFalse(self.con.execute('PRAGMA foreign_key_check').fetchall())
    def test_terms_revision(self):
        f={'mode':'fixed','tariff':'manual','fee':'5000','rate':'200','revision':'0'}
        b.save_terms(self.con,1,'first',f,'admin'); t,rev=b.load_terms(self.con,1,'first'); self.assertEqual((t['fee'],t['rate'],rev),(500000,20000,1))
        with self.assertRaises(ValueError): b.save_terms(self.con,1,'first',f,'admin')
        self.assertEqual(b.load_terms(self.con,1,'second')[1],0)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM case_billing_history').fetchone()[0],1)
    def test_export(self):
        from xml.etree import ElementTree as ET
        raw=b.docx_bytes('Zażółć <gęślą> & tekst'); z=ZipFile(BytesIO(raw)); self.assertIsNone(z.testzip()); root=ET.fromstring(z.read('word/document.xml')); self.assertIn('Zażółć <gęślą> & tekst',''.join(root.itertext()))
    def test_probono_bonus(self):
        with self.assertRaises(ValueError): b.parse_terms({'mode':'free','tariff':'manual','bonus':'10'})

if __name__=='__main__': unittest.main(verbosity=2)
