"""Admin-only HTTP adapter; uses existing authentication, CSRF, DB and time services."""
from datetime import date
import re
from rk_core.helpers import esc, find_pdf_font
from rk_dev3_core import add_manual_time, start_timer, stop_timer
from rk_domains import case_billing as b

class BillingHTTPMixin:
    rk_required_services=('db','current_request_user','case_read_only','layout','immutable_audit')

    def billing_get(self,path,qs):
        m=re.fullmatch(r'/case/(\d+)/billing/export/(court|agreement)/(pdf|docx)',path)
        if m:
            self.billing_export(int(m[1]),m[2],m[3],(qs.get('stage') or ['first'])[0]); return True
        return False

    def billing_post(self,path,f):
        m=re.fullmatch(r'/case/(\d+)/billing/(terms|default|item|void|time|assign|start|stop)',path)
        if m:
            self.billing_mutate(int(m[1]),m[2],f); return True
        return False

    def billing_access(self,con,cid,write=False):
        u=self.rk_runtime.current_request_user()
        if not u or u['role']!='admin': raise PermissionError('Brak dostępu do rozliczeń.')
        row=con.execute('SELECT id,title,signature,client FROM cases WHERE id=?',(cid,)).fetchone()
        if not row: raise LookupError('Nie znaleziono sprawy.')
        if write and self.rk_runtime.case_read_only(con,cid): raise PermissionError('Sprawa tylko do odczytu.')
        return u,row

    def billing_mutate(self,cid,action,f):
        try:
            stage=b.validate_stage(f.get('stage','first'))
            with self.rk_runtime.db() as con:
                con.execute('BEGIN IMMEDIATE')
                u,_=self.billing_access(con,cid,True); actor=u['author_name']; uid=u['id']
                t,_=b.load_terms(con,cid,stage)
                if action=='terms': b.save_terms(con,cid,stage,f,actor)
                elif action=='default':
                    rate=b.amount(f.get('rate')); b.integer(rate,0,100000000)
                    old=b.default_rate(con)
                    con.execute("INSERT INTO app_settings(key,value) VALUES('billing_default_rate',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=CURRENT_TIMESTAMP",(str(rate),))
                    b.history(con,cid,stage,'Domyślna stawka kancelarii',{'before':old,'after':rate},actor)
                elif action=='item':
                    kind=f.get('kind'); label=b.text(f.get('label'),300); day=b.checked_date(f.get('day')); amount=b.amount(f.get('amount'))
                    if kind not in b.KINDS or not amount or not label: raise ValueError('Podaj rodzaj, opis i dodatnią kwotę.')
                    if kind=='charge' and t['mode']=='free': raise ValueError('W sprawie pro bono nie naliczaj wynagrodzenia.')
                    item=con.execute('INSERT INTO case_billing_items(case_id,stage,kind,day,amount,label) VALUES(?,?,?,?,?,?)',(cid,stage,kind,day,amount,label)).lastrowid
                    b.history(con,cid,stage,'Dodano pozycję',{'id':item,'kind':kind,'amount':amount},actor)
                elif action=='void':
                    item=b.integer(f.get('id'),1,2**63-1)
                    if con.execute('UPDATE case_billing_items SET void=1 WHERE id=? AND case_id=? AND stage=? AND void=0',(item,cid,stage)).rowcount!=1: raise ValueError('Brak pozycji tego etapu.')
                    b.history(con,cid,stage,'Anulowano pozycję',{'id':item},actor)
                elif action=='time':
                    rate=b.amount(f.get('rate')); b.integer(rate,0,100000000)
                    entry=add_manual_time(con,cid,uid,b.checked_date(f.get('day')),b.integer(f.get('minutes'),1,1440),b.text(f.get('description'),2000),rate,f.get('billable')=='1' and t['mode']!='free')
                    b.assign_time(con,cid,entry,stage,f.get('court_label')); b.history(con,cid,stage,'Dodano czas',{'entry':entry},actor)
                elif action=='assign':
                    entry=b.integer(f.get('entry'),1,2**63-1)
                    b.assign_time(con,cid,entry,stage,f.get('court_label')); b.history(con,cid,stage,'Przypisano czas',{'entry':entry},actor)
                elif action=='start':
                    start_timer(con,uid,cid,b.text(f.get('description'),1000))
                    b.history(con,cid,stage,'Uruchomiono stoper',{},actor)
                elif action=='stop':
                    running=con.execute('SELECT case_id FROM dev3_time_running WHERE user_id=?',(uid,)).fetchone()
                    if not running or running[0]!=cid: raise ValueError('Stoper nie dotyczy tej sprawy.')
                    rate=b.amount(f.get('rate')); b.integer(rate,0,100000000)
                    first=stop_timer(con,uid,rate,f.get('billable')=='1' and t['mode']!='free')
                    for entry in con.execute('SELECT id FROM dev3_time_entries WHERE id>=? AND case_id=? AND user_id=?',(first,cid,uid)).fetchall():
                        b.assign_time(con,cid,entry[0],stage,f.get('court_label'))
                    b.history(con,cid,stage,'Zatrzymano stoper',{'entry':first},actor)
                self.rk_runtime.immutable_audit(con,cid,'case_billing',None,action,'Zmiana rozliczeń – '+stage,actor)
            self.redirect(f'/case/{cid}?tab=billing&stage={stage}')
        except PermissionError: self.send_error(403)
        except LookupError: self.send_error(404)
        except ValueError as exc:
            self.send_html(self.rk_runtime.layout('Nie zapisano rozliczenia',f'<div class="card"><p>{esc(str(exc))}</p><a class="btn" href="/case/{cid}?tab=billing">Wróć</a></div>','cases'),400)

    def billing_panel(self,cid,qs):
        stage=(qs.get('stage') or ['first'])[0]
        if stage not in b.STAGES: stage='first'
        with self.rk_runtime.db() as con:
            try: u,_=self.billing_access(con,cid)
            except (PermissionError,LookupError): return '<div class="card">Brak dostępu.</div>'
            t,rev=b.load_terms(con,cid,stage); allrows=b.time_rows(con,cid); rows=[r for r in allrows if r['stage']==stage]; items=b.items_for(con,cid,stage); z=b.totals(t,rows,items); default=b.default_rate(con)
            hist=con.execute('SELECT created_at,actor,action FROM case_billing_history WHERE case_id=? AND stage=? ORDER BY id DESC LIMIT 50',(cid,stage)).fetchall()
            running=con.execute('SELECT case_id,started_at FROM dev3_time_running WHERE user_id=?',(u['id'],)).fetchone(); ro=self.rk_runtime.case_read_only(con,cid)
        url=f'/case/{cid}/billing'; hidden=f'<input type="hidden" name="stage" value="{stage}">'; dis=' disabled' if ro else ''
        def form(action,body,button='Zapisz'):
            return f'<form class="form-grid" method="post" action="{url}/{action}">{hidden}<fieldset class="full"{dis}>{body}<p><button class="btn primary">{button}</button></p></fieldset></form>'
        def select(name,opts,value):
            return f'<select name="{name}">'+''.join(f'<option value="{esc(k)}"'+(' selected' if k==value else '')+f'>{esc(v)}</option>' for k,v in opts.items())+'</select>'
        def field(name,label,value,typ='number',step='0.01',mn='0'):
            return f'<label>{esc(label)}<input name="{name}" type="{typ}" step="{step}" min="{mn}" value="{esc(value)}" required></label>'
        def ta(name,label,value): return f'<label>{esc(label)}<textarea name="{name}" maxlength="4000">{esc(value)}</textarea></label>'
        links=' '.join(f'<a class="btn {"primary" if k==stage else ""}" href="/case/{cid}?tab=billing&amp;stage={k}">{esc(v)}</a>' for k,v in b.STAGES.items())
        out=[f'<section class="case-tab-content"><h2>Wynagrodzenie i rozliczenia</h2><p>{links}</p><p class="muted">Osobne rozliczenie każdego etapu. Dane finansowe są odrębne od roszczeń. Kwoty umowne podawaj netto; wpłaty i raty w kwotach faktycznych (brutto).</p>']
        out.append(self.cb_case_links(cid))
        cards=[('Wynagrodzenie netto',z['net']),('VAT',z['vat']),('Wynagrodzenie brutto',z['gross']),('Wartość pracy',z['value']),('Wpłacono',z['paid']),('Saldo (ujemne = nadpłata)',z['balance']),('Zaległe raty',z['overdue']),('Efektywna stawka netto/h',z['effective']),('Netto minus wpisane koszty własne',z['margin']),('Stawka minimalna – szacunek',b.minimum(t)),('Limit podwyższenia – szacunek',b.estimate_limit(t)),('Niezwrócona część honorarium (jeśli wniosek uwzględniony)',max(0,z['gross']-t['claim']))]
        out.append('<div class="workspace-kpi-grid money-grid">'+''.join(f'<div class="workspace-kpi"><span>{esc(k)}</span><b>{esc(b.money(v))}</b></div>' for k,v in cards)+'</div>')
        if z['overdue']: out.append('<div class="notice"><b>Uwaga: występują przeterminowane raty.</b></div>')
        if t['claim']>b.estimate_limit(t) or t['claim']>z['gross']: out.append('<div class="notice">Kwota żądana przekracza szacowany limit lub honorarium. Sprawdź podstawę i wyjątki przed eksportem.</div>')
        fields=f'<input type="hidden" name="revision" value="{rev}"><label>Model rozliczenia{select("mode",b.MODES,t["mode"])}</label>'
        for k,label in [('rate','Stawka umowna / kalkulacyjna PLN/h'),('fee','Ryczałt / opłata miesięczna netto'),('vat','VAT %'),('discount','Rabat kwotowy netto'),('discount_bp','Rabat %'),('bonus','Premia dodatkowa już należna netto'),('wps','WPS (0 = brak / nie ustalono)'),('minimum','Stawka minimalna ręczna'),('claim','Wnioskowany zwrot kosztów zastępstwa')]: fields+=field(k,label,b.inp(t[k]))
        fields+=field('months','Liczba okresów abonamentu',t['months'],step='1',mn='1')+f'<label>Podstawa stawki (tylko wybrane sprawy I instancji){select("tariff",b.TARIFFS,t["tariff"])}</label>'+ta('terms','Warunki umowy – wewnętrzne',t['terms'])+ta('reason','Uzasadnienie do sądu – tekst jawny, sprawdź tajemnicę',t['reason'])
        out.append('<div class="card"><h3>Warunki rozliczenia</h3><p class="small">Wzorce stawek: Dz.U. 2026 poz. 215. Wybierz ręcznie dla innych rodzajów spraw i instancji. Premię wpisz dopiero gdy jest należna, jako dodatek do podstawowego wynagrodzenia.</p>'+form('terms',fields)+'</div>')
        out.append('<details class="card"><summary>Domyślna stawka kancelarii</summary><p>Zmiana dotyczy tylko nowych, niezapisanych konfiguracji etapów.</p>'+form('default',field('rate','Domyślna stawka PLN/h',b.inp(default)))+'</details>')
        out.append('<div class="card"><h3>Wpłaty, wydatki, raty i koszty własne</h3>'+form('item',f'<label>Rodzaj{select("kind",b.KINDS,"payment")}</label>'+field('day','Data',date.today().isoformat(),'date')+field('amount','Kwota','0.00')+'<label>Opis<input name="label" maxlength="300" required></label>','Dodaj pozycję')+'<table><tr><th>Data</th><th>Rodzaj i opis</th><th>Kwota</th><th></th></tr>')
        for x in items:
            out.append(f'<tr><td>{esc(x["day"])}</td><td>{esc(b.KINDS[x["kind"]])} – {esc(x["label"])}</td><td>{esc(b.money(x["amount"]))}</td><td>'+form('void',f'<input type="hidden" name="id" value="{x["id"]}">','Anuluj')+'</td></tr>')
        out.append('</table><p>Raty nie zwiększają należności. Zaległość obliczana wg kolejności terminów i sumy wpłat na danym etapie.</p></div>')
        timefields=field('rate','Stawka za tę czynność PLN/h',b.inp(t['rate']))+'<label><input type="checkbox" name="billable" value="1" checked> Rozliczalne godzinowo</label><label>Neutralny opis do sądu (puste = nie eksportuj)<input name="court_label" maxlength="300"></label>'
        out.append('<div class="card"><h3>Ewidencja czynności – wspólna z istniejącym Czasem pracy</h3><a class="btn" href="/worktime">Czas pracy i korekty</a>'+form('time',field('day','Data',date.today().isoformat(),'date')+field('minutes','Minuty','60',step='1',mn='1')+'<label>Opis wewnętrzny<input name="description" maxlength="2000" required></label>'+timefields,'Dodaj czas'))
        if running and running['case_id']==cid: out.append(f'<p>Stoper aktywny od {esc(running["started_at"])} UTC. Zapisz w wybranym etapie.</p>'+form('stop',timefields,'Stop / zapisz czas'))
        elif running: out.append('<p>Stoper pracuje dla innej sprawy – zatrzymaj w Czasie pracy.</p>')
        else: out.append(form('start','<label>Opis wewnętrzny<input name="description" maxlength="1000" required></label>','Start stopera'))
        out.append('<p>Przerwa: zatrzymaj i zapisz odcinek, po przerwie rozpocznij następny. Stoper jest wspólny dla obu modułów.</p><table><tr><th>Data / czynność wewnętrzna</th><th>Minuty / stawka</th><th>Etap / jawny opis</th></tr>')
        for r in allrows:
            if r['stage'] not in ('',stage): continue
            out.append(f'<tr><td>{esc(r["activity_date"])} · {esc(r["description"])}</td><td>{r["minutes"]} min · {esc(b.money(r["rate_grosze"]))}/h</td><td>{esc(b.STAGES.get(r["stage"],"Nieprzypisany"))}'+form('assign',f'<input type="hidden" name="entry" value="{r["id"]}"><label>Jawny opis<input name="court_label" maxlength="300" value="{esc(r["court_label"])}"></label>','Przypisz / zatwierdź')+'</td></tr>')
        out.append('</table></div>')
        out.append('<div class="card"><h3>Dokumenty – projekty do sprawdzenia</h3><p>Spis kosztów zawiera tylko ręcznie zatwierdzone opisy czynności. Bez wewnętrznych stawek, opisów, wpłat i notatek. Zweryfikuj kwotę i podstawę prawną.</p>')
        for kind,label in [('court','Spis kosztów'),('agreement','Projekt umowy')]:
            for ext in ('docx','pdf'): out.append(f'<a class="btn" href="{url}/export/{kind}/{ext}?stage={stage}">{label} {ext.upper()}</a> ')
        out.append('</div><details class="card"><summary>Historia ostatnich zmian</summary>')
        for h in hist: out.append(f'<p>{esc(h["created_at"])} – {esc(h["actor"])} – {esc(h["action"])}</p>')
        out.append('</details></section>'); return ''.join(out)

    def billing_export(self,cid,kind,ext,stage):
        try:
            stage=b.validate_stage(stage)
            with self.rk_runtime.db() as con:
                _,c=self.billing_access(con,cid); t,_=b.load_terms(con,cid,stage); rows=b.rows_for(con,cid,stage); z=b.totals(t,rows,b.items_for(con,cid,stage))
            value=b.court_text(c,stage,t,rows,z) if kind=='court' else b.agreement_text(c,stage,t,z)
            raw=b.docx_bytes(value) if ext=='docx' else b.pdf_bytes(value,find_pdf_font())
            mime='application/pdf' if ext=='pdf' else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            self.send_response(200); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(raw))); self.send_header('Content-Disposition',f'attachment; filename="rk-{kind}-{cid}-{stage}.{ext}"'); self.send_header('Cache-Control','private, no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers(); self.wfile.write(raw)
        except PermissionError: self.send_error(403)
        except LookupError: self.send_error(404)
        except ValueError as exc: self.send_html(self.rk_runtime.layout('Eksport',f'<div class="card">{esc(str(exc))}</div>','cases'),400)
