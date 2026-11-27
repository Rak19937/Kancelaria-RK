"""Full HTTP integration, synthetic files only; subprocess uses isolated data."""
from __future__ import annotations
import os, subprocess, sys, tempfile, unittest, shutil
from pathlib import Path

ROOT=Path(__file__).resolve().parent

class HTTPIntegration(unittest.TestCase):
    def test_http_and_restore(self):
        with tempfile.TemporaryDirectory() as td:
            env=dict(os.environ,SPRAWNIK_DATA_DIR=str(Path(td)/'data'),SPRAWNIK_HOST='127.0.0.1',SPRAWNIK_OPEN_BROWSER='0',SPRAWNIK_AUTO_SHUTDOWN='0',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',RK_BACKUP_KEY='Test-only-password-123')
            cp=subprocess.run([sys.executable,str(ROOT/'TEST_REFACTOR_HTTP.py'),'--isolated-child'],cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8',timeout=120)
            self.assertEqual(cp.returncode,0,cp.stdout+'\n'+cp.stderr)


    @unittest.skipUnless(shutil.which('tesseract'), 'Tesseract not installed in PATH')
    def test_real_tesseract_both_sources(self):
        with tempfile.TemporaryDirectory() as td:
            env=dict(os.environ,SPRAWNIK_DATA_DIR=str(Path(td)/'data'),SPRAWNIK_HOST='127.0.0.1',SPRAWNIK_OPEN_BROWSER='0',SPRAWNIK_AUTO_SHUTDOWN='0',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',RK_OCR_LANG='eng')
            cp=subprocess.run([sys.executable,str(ROOT/'TEST_REFACTOR_HTTP.py'),'--ocr-child'],cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8',timeout=120)
            self.assertEqual(cp.returncode,0,cp.stdout+'\n'+cp.stderr)


def run_real_ocr():
    import app, fitz, time
    from rk_domains.inbox.service import stage_inbox_upload
    assert app.APP_MODE=='custom' and not app.DATA_DIR.exists()
    app.prepare_runtime(); app.init_db(); app.stop_worker()
    doc=fitz.open(); page=doc.new_page(width=650,height=230)
    page.insert_text((35,90),'SYNTHETIC OCR TEST 2027',fontsize=30)
    page.insert_text((35,150),'Wezwanie w terminie 14 dni',fontsize=25)
    raw=page.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False).tobytes('png');doc.close()
    try:
        folder=app.FILES_DIR/'sprawa_1'; folder.mkdir(parents=True,exist_ok=True)
        (folder/'ocr.png').write_bytes(raw)
        with app.db() as con:
            con.execute("INSERT INTO cases(id,title,subject) VALUES(1,'OCR test','Synthetic')")
            con.execute("INSERT INTO documents(case_id,title,stored_name,original_name,ocr_status) VALUES(1,'OCR test','ocr.png','ocr.png','kolejka')")
        inbox_id=stage_inbox_upload(app.Handler.rk_runtime,('inbox.png',raw),'Tester',allowed_suffixes={'.png'},max_bytes=20000000)
        app.start_worker(app.Handler.rk_runtime)
        end=time.monotonic()+45
        while time.monotonic()<end:
            with app.db() as con:
                rows=[tuple(r) for r in con.execute('SELECT kind,state FROM rk_ocr_jobs ORDER BY kind')]
            if rows==[('document','ready'),('inbox','ready')]:break
            time.sleep(.2)
        assert rows==[('document','ready'),('inbox','ready')],rows
        with app.db() as con:
            for table,ident in [('documents',1),('inbox_items',inbox_id)]:
                row=con.execute(f'SELECT extracted_text,ocr_status,ocr_used FROM {table} WHERE id=?',(ident,)).fetchone()
                assert row['ocr_used']==1 and row['ocr_status']=='ocr_ok' and 'SYNTHETIC OCR TEST 2027' in row['extracted_text'],dict(row)
    finally:app.stop_worker()
    print('Real Tesseract OCR: documents and inbox OK')


def run_flow():
    import app, http.client, threading, time, io, zipfile, re
    from urllib.parse import urlencode
    from http.cookies import SimpleCookie
    from rk_core.request_security import csrf_for_session
    # Never run against an existing DB, or any non-explicit directory.
    assert app.APP_MODE=='custom' and not app.DATA_DIR.exists()
    app.prepare_runtime(); app.init_db()
    server=app.AppServer(('127.0.0.1',0),app.Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    port=server.server_address[1]; token=''
    def request(method,path,fields=None,files=None,csrf=True,expected=200):
        nonlocal token
        h={}; body=None
        if token:
            h['Cookie']=f'{app.SESSION_COOKIE}={token}'
            if csrf:h['X-RK-CSRF']=csrf_for_session(token)
        if method=='POST':
            if files:
                boundary='rk-test-boundary-20261127'; b=bytearray()
                for name,val in (fields or {}).items():
                    b.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{val}\r\n'.encode())
                for name,(filename,data) in files.items():
                    b.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()+data+b'\r\n')
                b.extend(f'--{boundary}--\r\n'.encode());body=bytes(b)
                h['Content-Type']='multipart/form-data; boundary='+boundary
            else:
                body=urlencode(fields or {}).encode();h['Content-Type']='application/x-www-form-urlencoded'
        c=http.client.HTTPConnection('127.0.0.1',port,timeout=25)
        try:
            c.request(method,path,body,h);r=c.getresponse();data=r.read();loc=r.getheader('Location');cookie=r.getheader('Set-Cookie')
            if cookie:
                ck=SimpleCookie();ck.load(cookie)
                if app.SESSION_COOKIE in ck:token=ck[app.SESSION_COOKIE].value
            if r.status!=expected:
                print(data.decode('utf-8','replace')[-3500:]);raise AssertionError((method,path,r.status,expected))
            return data,loc
        finally:c.close()
    try:
        request('GET','/setup')
        request('POST','/setup',{'username':'testadmin','author_name':'Tester','password':'Test-password-123','password2':'Test-password-123'},expected=303)
        assert token
        request('POST','/case/create',{'title':'Synthetic case','subject':'Test','status':'active'},csrf=False,expected=403)
        _,loc=request('POST','/case/create',{'title':'Synthetic case','subject':'Test','status':'active'},expected=303)
        cid=int(loc.rsplit('/',1)[1]); request('GET',loc)
        request('POST',f'/case/{cid}/task',{'title':'Synthetic task','due_date':'2027-01-08'},expected=303)
        request('POST','/deadline/create',{'case_id':str(cid),'title':'Synthetic deadline','base_date':'2027-01-04','days':'7','rule':'calendar'},expected=303)
        request('POST',f'/case/{cid}/document',{'title':'Synthetic document'}, {'file':('test.txt',b'Synthetic document content for OCR indexing.')},expected=303)
        _,draftloc=request('POST','/draft/create',{'case_id':str(cid),'title':'Synthetic draft','content':'Draft contents'}, {'file':('draft.txt',b'Synthetic draft content.')},expected=303)
        request('GET',draftloc)
        _,inboxloc=request('POST','/inbox/upload',{}, {'file':('inbox.txt',b'Wezwanie w terminie 14 dni. Synthetic inbox.')},expected=303)
        request('GET',inboxloc)
        end=time.monotonic()+15
        while time.monotonic()<end:
            with app.db() as con:
                states=[tuple(r) for r in con.execute('SELECT kind,state FROM rk_ocr_jobs ORDER BY kind')]
            if states==[('document','ready'),('inbox','ready')]:break
            time.sleep(.15)
        assert states==[('document','ready'),('inbox','ready')],states
        with app.db() as con:
            doc=con.execute('SELECT * FROM documents WHERE case_id=?',(cid,)).fetchone();did=doc['id']
            assert 'Synthetic document content' in doc['extracted_text'],dict(doc)
            assert con.execute('SELECT COUNT(*) FROM tasks WHERE case_id=?',(cid,)).fetchone()[0]==2
            assert con.execute('SELECT COUNT(*) FROM alerts WHERE case_id=?',(cid,)).fetchone()[0]==2
            assert con.execute('SELECT COUNT(*) FROM inbox_items WHERE status="pending"').fetchone()[0]==1
        for path in ('/','/today','/calendar','/my-calendar','/cases','/case/new','/tasks','/documents','/drafts','/inbox','/workflow','/correspondence','/search','/law','/entities','/checklists','/security','/backups','/recovery','/history','/tags','/trash','/views','/audit',f'/case/{cid}',f'/case/{cid}/edit',f'/document/{did}/open',f'/document/{did}/edit'):
            request('GET',path)
        request('GET',f'/document/{did}/file')
        form,_=request('GET','/backup/snapshot'); assert b'passphrase' in form
        request('POST','/backup/snapshot/download',{'passphrase':'short','passphrase_confirm':'short'},expected=400)
        password='Test-only-password-123'
        encrypted,_=request('POST','/backup/snapshot/download',{'passphrase':password,'passphrase_confirm':password})
        raw=app.decrypt_vault(encrypted,password)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            assert any(n.endswith('test.txt') for n in z.namelist()); assert any(n.endswith('draft.txt') for n in z.namelist())
        status,path=app.ensure_full_daily_backup(refresh=True);assert status=='OK',(status,path)
        assert Path(path).read_bytes().startswith(app.VAULT_MAGIC)
        request('POST',f'/case/{cid}/update',{'title':'Synthetic case','subject':'Test','status':'closed'},expected=303)
        request('POST',f'/case/{cid}/delete',{'confirmation':'USUŃ','acknowledge':'1'},expected=303)
        with app.db() as con:assert not con.execute('SELECT 1 FROM cases WHERE id=?',(cid,)).fetchone()
        ok,msg=app.schedule_data_snapshot_restore(raw,'synthetic-http-test');assert ok,msg
    finally:
        server.shutdown();server.server_close();thread.join(5);app.stop_worker()
    result=app.apply_pending_restore_if_any();assert 'Przywrócono pełny snapshot' in result,result
    app.init_db();app.stop_worker()
    with app.db() as con:
        assert con.execute('SELECT title FROM cases WHERE id=?',(cid,)).fetchone()[0]=='Synthetic case'
        d=con.execute('SELECT * FROM documents WHERE id=?',(did,)).fetchone();assert d and (app.FILES_DIR/f'sprawa_{cid}'/d['stored_name']).read_bytes().startswith(b'Synthetic document')
        assert con.execute('PRAGMA foreign_key_check').fetchone() is None
    print('HTTP, OCR text, deletion, encrypted backup, full restore: OK')

if __name__=='__main__':
    if sys.argv[1:]==['--isolated-child']:run_flow()
    elif sys.argv[1:]==['--ocr-child']:run_real_ocr()
    else:unittest.main(verbosity=2)
