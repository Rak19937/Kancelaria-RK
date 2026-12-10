import sys,unittest,sqlite3,contextlib,json
from pathlib import Path
from datetime import datetime
from rk_domains.rk_next import onboarding as o, humor
class FakeApp:
    def __init__(self):
        self.con=sqlite3.connect(':memory:');self.con.row_factory=sqlite3.Row
        self.con.executescript('CREATE TABLE users(id INTEGER PRIMARY KEY, role TEXT, is_active INTEGER,author_name TEXT); CREATE TABLE app_settings(key TEXT PRIMARY KEY,value TEXT); INSERT INTO users VALUES(1,"admin",1,"Owner"),(2,"user",1,"Employee <2>"),(3,"user",1,"Private 3"),(4,"user",0,"Inactive");')
    @contextlib.contextmanager
    def db(self):
        with self.con: yield self.con
    def settings_get(self,c,k):
        r=c.execute('SELECT value FROM app_settings WHERE key=?',(k,)).fetchone();return r[0] if r else ''
    def settings_set(self,c,k,v):c.execute('INSERT INTO app_settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(k,v))
class FakeHandler:
    def __init__(self,app,uid): self.app=app;self.uid=uid
    def _rk5(self):return self.app
    def _rk5_user(self):return {'id':self.uid}
    def _rk5_forbidden(self):return 403
    def _rk5_send(self,title,body,code=200):return code,body
    def redirect(self,path):return 303,path
class TestOnboarding(unittest.TestCase):
    def setUp(self):
        self.app=FakeApp();self.addCleanup(self.app.con.close)
        self.owner=FakeHandler(self.app,1);self.employee=FakeHandler(self.app,2)
    def change(self,h,action,target=2,item='access'):
        return o.post_change(h,{'target':str(target),'item':item,'action':action})
    def state(self,uid=2):return o.load(self.app.settings_get(self.app.con,o.key(uid)))
    def test_submit_approve(self):
        self.assertEqual(self.change(self.employee,'submit')[0],303);self.assertEqual(self.state(),{'access':'submitted'})
        self.assertEqual(self.change(self.owner,'approve')[0],303);self.assertEqual(self.state(),{'access':'approved'})
        self.assertEqual(o.progress(self.state()),(1,0,6))
    def test_return(self):
        self.change(self.employee,'submit');self.change(self.owner,'return');self.assertEqual(self.state(),{})
    def test_employee_cannot_approve(self):
        self.change(self.employee,'submit');self.assertEqual(self.change(self.employee,'approve'),403);self.assertEqual(self.state(),{'access':'submitted'})
    def test_cross_employee_denied(self):
        self.assertEqual(self.change(self.employee,'submit',3),403);self.assertEqual(self.state(3),{})
    def test_inactive_target_denied(self):self.assertEqual(self.change(self.owner,'approve',4),403)
    def test_invalid_key(self):self.assertEqual(self.change(self.employee,'submit',item='other')[0],400);self.assertEqual(self.state(),{})
    def test_employee_get_scope(self):
        code,body=o.get_page(self.employee,{'employee':['3']});self.assertEqual(code,200);self.assertNotIn('Private 3',body);self.assertIn('Employee &lt;2&gt;',body)
    def test_admin_get(self):
        code,body=o.get_page(self.owner,{});self.assertEqual(code,200);self.assertIn('Private 3',body);self.assertNotIn('Inactive',body)
    def test_corrupt_state(self):
        self.app.settings_set(self.app.con,o.key(2),'bad');self.app.con.commit();self.assertEqual(self.change(self.employee,'submit')[0],400);self.assertEqual(self.app.settings_get(self.app.con,o.key(2)),'bad')
    def test_no_direct_approval(self):self.assertEqual(self.change(self.owner,'approve')[0],400)
    def test_humor_hours(self):
        for h,prefix in [(0,'Jeszcze pracujesz'),(5,'Dobrego poranka'),(9,'Dobrego poranka'),(10,'Dzień dobry'),(18,'Dzień dobry'),(19,'Dobry wieczór'),(22,'Dobry wieczór'),(23,'Jeszcze pracujesz')]:self.assertTrue(humor.greeting(1,datetime(2026,12,9,h),'Robert').startswith(prefix+', Robert'))
    def test_humor_daily(self):
        a=humor.greeting(1,datetime(2026,12,9,5));b=humor.greeting(1,datetime(2026,12,9,19));self.assertEqual(a.split('! ',1)[1],b.split('! ',1)[1])
if __name__=='__main__':unittest.main()
