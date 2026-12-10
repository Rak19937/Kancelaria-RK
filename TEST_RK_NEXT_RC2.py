import sys,unittest,sqlite3,json
from datetime import datetime,date
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
# Namespace rk_domains available in this package without replacing existing __init__.
from rk_domains.rk_next import humor,document_check as dc,calendar_view as cv,billing_report as br

class TestHumor(unittest.TestCase):
    def test_count(self):
        data=humor.phrases(); self.assertEqual(len(data),10); self.assertEqual(len({x for p in data.values() for x in p}),1000)
    def test_holidays(self):
        self.assertEqual(humor.theme(datetime(2026,12,8,13)), 'christmas'); self.assertEqual(humor.theme(datetime(2027,1,1,12)), 'new_year'); self.assertEqual(humor.theme(datetime(2027,3,28,12)), 'easter')
    def test_stable(self):
        t=datetime(2026,12,8,13); self.assertEqual(humor.greeting(1,t),humor.greeting(1,t))
    def test_monday_friday(self):
        self.assertEqual(humor.theme(datetime(2026,11,30,9)),'monday'); self.assertEqual(humor.theme(datetime(2026,12,4,9)),'friday')

TEXT='Sąd Rejonowy zawiadamia strony o terminie rozprawy wyznaczonej na dzień 15 grudnia 2026 roku. Strony mogą przedstawić swoje stanowiska, złożyć dokumenty i odnieść się do zgłoszonych w toku sprawy wniosków dowodowych.'
def row(i, text=TEXT, hash='',case=1,title='Pismo'):
    return dict(id=i,case_id=case,title=title,doc_date='2026-12-01',sender='Sąd',doc_type='Pismo',file_hash=hash,extracted_text=text)
class TestDocument(unittest.TestCase):
    def test_hash(self): self.assertEqual(dc.compare(row(1,'','x'),row(2,'','x')).kind,'identyczny_plik')
    def test_ocr(self): self.assertEqual(dc.compare(row(1),row(2,TEXT.upper().replace(' ','  '))).kind,'zgodny_tekst')
    def test_date_diff(self): self.assertTrue(dc.compare(row(1),row(2,TEXT.replace('15 grudnia','16 grudnia'))).flags)
    def test_short(self): self.assertIsNone(dc.compare(row(1,'ok'),row(2,'ok')))
    def test_unrelated(self): self.assertIsNone(dc.compare(row(1),row(2,'zupełnie inne zdanie '*30)))
    def test_scope_and_no_write(self):
        con=sqlite3.connect(':memory:'); con.row_factory=sqlite3.Row
        con.execute('CREATE TABLE documents(id INT,case_id INT,title TEXT,doc_date TEXT,sender TEXT,doc_type TEXT,file_hash TEXT,extracted_text TEXT)')
        rows=[row(1,hash='aaa'),row(2,hash='aaa'),row(3,hash='aaa',case=2),row(4,text='')]
        for r in rows: con.execute('INSERT INTO documents VALUES(:id,:case_id,:title,:doc_date,:sender,:doc_type,:file_hash,:extracted_text)',r)
        changes=con.total_changes; result=dc.check_case(con,rows[0]); self.assertEqual([x.document_id for x in result.matches],[2]); self.assertTrue(result.incomplete); self.assertEqual(con.total_changes,changes)
    def test_html_escape(self):
        result=dc.Result((dc.Match(1,'<script>',.9,'podobny_tekst',()),),1,False,True); self.assertNotIn('<script>',dc.panel(result)); self.assertIn('&lt;script&gt;',dc.panel(result))
    def test_truncation(self):
        m=dc.compare(row(1,TEXT*1000),row(2,TEXT*1000+'different')); self.assertEqual(m.kind,'zgodny_tekst_fragment')

class TestCalendar(unittest.TestCase):
    def test_week(self): self.assertEqual(cv.date_range(date(2026,12,8),'week')[:2],(date(2026,12,7),date(2026,12,13)))
    def test_month(self): self.assertEqual(cv.date_range(date(2026,12,8),'month')[:2],(date(2026,11,30),date(2027,1,3)))
    def test_category(self): self.assertEqual(cv.category('Mediacja'),'mediacja'); self.assertEqual(cv.filter_items([('Rozprawa',),('Monit',)],'monit'),[('Monit',)])
    def test_invalid(self): self.assertEqual(cv.parse_view({'anchor':['bad'],'span':['bad'],'category':['bad']},date(2026,12,8)),(date(2026,12,8),'month',''))
    def test_day_groups(self):
        rows=[('Rozprawa','A · 12:00',1,'high','/appointment/3'),('Monit','B · 08:00',1,'normal','/task/4/edit'),('Mediacja','C · 09:00',1,'high','/appointment/5')]
        self.assertEqual([x[0] for x in cv.day_groups(rows)],['09:00','12:00','Bez godziny'])
    def test_navigation(self): self.assertIn('span=week',cv.view_url(date(2026,12,8),'week','monit',2))

class TestBilling(unittest.TestCase):
    def test_total(self):
        d=date(2026,12,1); rows=[br.BillingRow('1',5,4,3,d,60,10000),br.BillingRow('2',5,4,3,d,30,5000),br.BillingRow('3',5,4,3,d,60,99999,void=True)]
        self.assertEqual(br.aggregate(rows,start=d,end=d,group='office')['office']['net_cents'],15000)
        self.assertEqual(br.aggregate(rows,start=d,end=d,group='client')[4]['minutes'],90)
    def test_no_double_count(self):
        d=date(2026,12,1); r=br.BillingRow('1',5,4,3,d,60,10000)
        with self.assertRaises(ValueError): br.aggregate([r,r],start=d,end=d)
    def test_csv_injection(self):
        r={'activity_date':'2026-12-01','signature':'A','client_label':'=1+1','case_id':1,'minutes':60,'rate_grosze':10000,'net':10000,'tax':2300}; p={'payload':json.dumps({'rows':[r],'minutes':60,'net':10000,'vat':2300})}; text=br.period_csv(p).decode('utf-8-sig'); self.assertIn("'=1+1",text); self.assertIn('12300',text)
if __name__=='__main__': unittest.main()
