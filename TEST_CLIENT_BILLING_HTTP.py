"""Adapter integration with real ACL/time services and isolated SQLite fixture."""
from contextlib import contextmanager
from types import SimpleNamespace
import unittest
from TEST_CLIENT_BILLING import ClientFixture
from rk_domains.http_client_billing import ClientBillingHTTPMixin,period_dates
from datetime import date

class Handler(ClientBillingHTTPMixin):
    def __init__(self,con,uid):
        self.con=con;self.uid=uid;self.status=0;self.html='';self.target='';self.events=[]
        self.rk_runtime=SimpleNamespace(db=self.db,current_request_user=self.user,case_read_only=lambda c,i:False,layout=lambda t,b,a:b,immutable_audit=lambda *a:self.events.append(a))
    @contextmanager
    def db(self):
        with self.con: yield self.con
    def user(self):return self.con.execute('SELECT * FROM users WHERE id=?',(self.uid,)).fetchone()
    def send_error(self,status):self.status=status
    def send_html(self,body,status=200):self.html=body;self.status=status
    def _rk5_send(self,title,body,status=200):self.send_html(body,status)
    def redirect(self,url):self.target=url;self.status=303

class TeamTests(ClientFixture):
    def fields(self,token):return {'stage':'first','day':'2026-11-10','minutes':'60','description':'Prywatny opis','billable':'1','token':token,'user_id':'1'}
    def test_two_lawyers_and_replay(self):
        for uid,tok in ((2,'a'*48),(3,'b'*48)):
            h=Handler(self.con,uid);self.assertTrue(h.cb_post('/my-cases/1/time/add',self.fields(tok)));self.assertEqual(h.status,303)
            h.cb_post('/my-cases/1/time/add',self.fields(tok));self.assertEqual(h.status,303)
        rows=self.con.execute('SELECT user_id,minutes,rate_grosze FROM dev3_time_entries ORDER BY id').fetchall()
        self.assertEqual([tuple(r) for r in rows],[(2,60,20000),(3,60,20000)])
        h=Handler(self.con,2);h.cb_get('/my-cases/1/time',{});self.assertEqual(h.status,200);self.assertNotIn('Prawnik B',h.html);self.assertNotIn('200.00',h.html)
        h=Handler(self.con,1);h.cb_get('/my-cases/1/time',{});self.assertIn('Prawnik B',h.html)
    def test_denial(self):
        for uid in (4,5):
            h=Handler(self.con,uid);h.cb_post('/my-cases/1/time/add',self.fields('c'*48));self.assertEqual(h.status,403)
        h=Handler(self.con,2);h.cb_get('/billing/clients/1',{});self.assertEqual(h.status,403)
        h.cb_post('/billing/clients/1/settings',{});self.assertEqual(h.status,403)
        h.cb_get('/my-cases/3/time',{});self.assertEqual(h.status,403)
        self.assertFalse(self.con.execute('SELECT 1 FROM dev3_time_entries').fetchone())
    def test_period_boundaries(self):
        self.assertEqual(period_dates('month',date(2026,12,3)),('2026-12-01','2026-12-31'))
        self.assertEqual(period_dates('week',date(2026,12,3)),('2026-11-30','2026-12-06'))
        self.assertEqual(period_dates('quarter',date(2026,12,3)),('2026-10-01','2026-12-31'))

if __name__=='__main__':unittest.main(verbosity=2)
