import hashlib
import json
import sqlite3
import unittest
from io import BytesIO
from zipfile import ZipFile
from rk_domains import case_billing as b, client_billing as cb

class ClientFixture(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(':memory:');self.con.row_factory=sqlite3.Row
        self.con.execute('PRAGMA foreign_keys=ON')
        self.con.executescript('''CREATE TABLE entities(id INTEGER PRIMARY KEY,display_name TEXT);
        CREATE TABLE users(id INTEGER PRIMARY KEY,author_name TEXT,role TEXT,is_active INTEGER);
        CREATE TABLE cases(id INTEGER PRIMARY KEY,title TEXT,signature TEXT,client TEXT,lead_user_id INTEGER);
        CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE dev3_time_entries(id INTEGER PRIMARY KEY,case_id INTEGER REFERENCES cases(id) ON DELETE CASCADE,
          user_id INTEGER REFERENCES users(id),activity_date TEXT,minutes INTEGER,description TEXT,rate_grosze INTEGER,billable INTEGER,source TEXT DEFAULT 'manual');
        CREATE TABLE dev4_time_voids(entry_id INTEGER PRIMARY KEY REFERENCES dev3_time_entries(id) ON DELETE CASCADE);
        CREATE TABLE dev5_case_grants(case_id INTEGER,user_id INTEGER,permission TEXT,PRIMARY KEY(case_id,user_id));
        INSERT INTO entities VALUES(1,'Klient A'),(2,'Klient A');
        INSERT INTO users VALUES(1,'Administrator','admin',1),(2,'Prawnik A','user',1),(3,'Prawnik B','user',1),(4,'Tylko odczyt','user',1),(5,'Obcy','user',1);
        INSERT INTO cases VALUES(1,'Wewnętrzne A','I C 1/26','',2),(2,'Wewnętrzne B','I C 2/26','',3),(3,'Inna','I C 3/26','',5);
        INSERT INTO dev5_case_grants VALUES(1,3,'edit'),(1,4,'read');
        ''')
        b.ensure_billing_schema(self.con);cb.ensure_client_billing_schema(self.con);cb.ensure_client_billing_schema(self.con)
        for eid in (1,2): cb.settings(self.con,eid,'month',18000,0)
        cb.link_case(self.con,1,1);cb.link_case(self.con,1,2);cb.link_case(self.con,2,1)
        for cid in (1,2): b.save_terms(self.con,cid,'first',{'mode':'hourly','tariff':'manual','rate':'200','vat':'23','revision':'0'},'admin')
        self.con.commit()
    def tearDown(self): self.con.close()
    def entry(self,cid,uid,minutes,rate=20000,day='2026-11-10',billable=1):
        eid=self.con.execute('INSERT INTO dev3_time_entries(case_id,user_id,activity_date,minutes,description,rate_grosze,billable) VALUES(?,?,?,?,?,?,?)',(cid,uid,day,minutes,'TAJEMNICA',rate,billable)).lastrowid
        b.assign_time(self.con,cid,eid,'first','');return eid
    def approve(self,eid=1,case_ids=None):
        d=cb.snapshot(self.con,eid,'2026-11-01','2026-11-30',case_ids)
        digest=hashlib.sha256(json.dumps(d,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
        return cb.approve(self.con,eid,'2026-11-01','2026-11-30',case_ids,digest,'admin')

class PeriodTests(ClientFixture):
    def test_multiple_cases_and_lawyers(self):
        a=self.entry(1,2,60);z=self.entry(1,3,30,30000);c=self.entry(2,3,90)
        for cid,e in ((1,a),(1,z),(2,c)): cb.assign(self.con,1,cid,e,'Analiza akt',2300)
        d=cb.snapshot(self.con,1,'2026-11-01','2026-11-30');self.assertEqual(d['minutes'],180);self.assertEqual(d['net'],65000);self.assertEqual(d['vat'],14950)
        self.assertEqual(len(cb.snapshot(self.con,1,'2026-11-01','2026-11-30',{2})['rows']),1)
        self.assertEqual({r['lawyer'] for r in d['rows']},{'Prawnik A','Prawnik B'})
    def test_same_name_and_scope(self):
        e=self.entry(2,3,60)
        with self.assertRaises(ValueError): cb.assign(self.con,2,2,e,'x',2300)
        with self.assertRaises(ValueError): cb.assign(self.con,2,1,e,'x',2300)
        cb.assign(self.con,1,2,e,'x',2300);self.assertFalse(cb.snapshot(self.con,2,'2026-11-01','2026-11-30')['rows'])
    def test_lock_duplicate_and_void(self):
        e=self.entry(1,2,60);cb.assign(self.con,1,1,e,'x',2300);pid=self.approve()
        self.assertFalse(cb.snapshot(self.con,1,'2026-11-01','2026-11-30')['rows'])
        with self.assertRaises(ValueError):self.approve()
        with self.assertRaises(ValueError):cb.assign(self.con,2,1,e,'other',2300)
        with self.assertRaises(sqlite3.IntegrityError): self.con.execute('UPDATE dev3_time_entries SET minutes=5 WHERE id=?',(e,))
        with self.assertRaises(sqlite3.IntegrityError): self.con.execute('INSERT INTO dev4_time_voids VALUES(?)',(e,))
        with self.assertRaises(sqlite3.IntegrityError): self.con.execute('DELETE FROM dev3_time_entries WHERE id=?',(e,))
        cb.change_status(self.con,1,pid,'void',reason='korekta przed fakturą');self.assertEqual(cb.get_period(self.con,1,pid)['status'],'void')
        self.assertEqual(len(cb.snapshot(self.con,1,'2026-11-01','2026-11-30')['rows']),1)
        self.assertNotEqual(self.approve(),pid)
    def test_approval_stale(self):
        e=self.entry(1,2,60);cb.assign(self.con,1,1,e,'x',2300)
        with self.assertRaises(ValueError):cb.approve(self.con,1,'2026-11-01','2026-11-30',None,'bad','admin')
        self.assertFalse(self.con.execute('SELECT 1 FROM billing_periods').fetchone())
    def test_exports_and_history(self):
        e=self.entry(1,2,60);cb.assign(self.con,1,1,e,'=1+1',2300);pid=self.approve();cb.change_status(self.con,1,pid,'invoiced',invoice='FV/11/26');cb.change_status(self.con,1,pid,'paid')
        with self.assertRaises(ValueError):cb.change_status(self.con,1,pid,'void',reason='x')
        with self.assertRaises(LookupError):cb.get_period(self.con,2,pid)
        r=cb.get_period(self.con,1,pid);txt=cb.report_text(r);self.assertIn('FV/11/26',txt);self.assertNotIn('TAJEMNICA',txt);self.assertNotIn('Wewnętrzne A',txt)
        self.assertIsNone(ZipFile(BytesIO(b.docx_bytes(txt))).testzip())
        from openpyxl import load_workbook
        w=load_workbook(BytesIO(cb.xlsx_bytes(r)));self.assertEqual(w['Czynności']['C2'].data_type,'s');self.assertEqual(w['Czynności']['C2'].value,'=1+1')
    def test_nonbillable_and_discount(self):
        e=self.entry(1,2,60,billable=0)
        with self.assertRaises(ValueError):cb.assign(self.con,1,1,e,'x',2300)
        e=self.entry(1,2,60);cb.assign(self.con,1,1,e,'x',2300)
        b.save_terms(self.con,1,'first',{'mode':'hourly','tariff':'manual','discount':'10','revision':'1'},'admin')
        with self.assertRaises(ValueError):cb.snapshot(self.con,1,'2026-11-01','2026-11-30')
    def test_dates_and_revision(self):
        with self.assertRaises(ValueError):cb.snapshot(self.con,1,'2026-11-30','2026-11-01')
        with self.assertRaises(ValueError):cb.settings(self.con,1,'week',10000,0)
        cb.settings(self.con,1,'week',10000,1);self.assertEqual(cb.client(self.con,1)['rate'],10000)
    def test_schema_idempotent(self):
        e=self.entry(1,2,60);cb.assign(self.con,1,1,e,'x',2300);p=self.approve();self.con.commit();cb.ensure_client_billing_schema(self.con)
        self.assertEqual(cb.get_period(self.con,1,p)['id'],p);self.assertFalse(self.con.execute('PRAGMA foreign_key_check').fetchall())

if __name__=='__main__':unittest.main(verbosity=2)
