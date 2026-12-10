"""Client finance (admin) and case-scoped team time (own entries only)."""
from datetime import date, timedelta
import hashlib
import json
import re
import sqlite3
import secrets
from rk_core.helpers import esc, find_pdf_font
from rk_dev5_acl import can_access_case
from rk_dev3_core import add_manual_time
from rk_domains import case_billing as b, client_billing as cb


def opt(name, choices, selected=''):
    return '<select name="'+name+'">'+''.join(f'<option value="{esc(k)}"{" selected" if str(k)==str(selected) else ""}>{esc(v)}</option>' for k,v in choices.items())+'</select>'

def field(name,label,value='',kind='text',extra=''):
    return f'<label>{esc(label)}<input name="{name}" type="{kind}" value="{esc(value)}" {extra}></label>'

def form(url,body,label='Zapisz'):
    return f'<form method="post" action="{url}">{body}<p><button class="btn primary">{esc(label)}</button></p></form>'

def hidden(name,value): return f'<input type="hidden" name="{name}" value="{esc(value)}">'

def period_dates(cycle,today=None):
    today=today or date.today()
    if cycle=='week':
        start=today-timedelta(days=today.weekday()); end=start+timedelta(days=6)
    elif cycle=='fortnight':
        # rolling last 14 complete calendar days including today
        start=today-timedelta(days=13);end=today
    elif cycle=='quarter':
        start=date(today.year,1+3*((today.month-1)//3),1); end=(date(start.year+1,1,1) if start.month==10 else date(start.year,start.month+3,1))-timedelta(days=1)
    elif cycle=='year': start=date(today.year,1,1);end=date(today.year,12,31)
    else:
        start=today.replace(day=1);end=(date(today.year+1,1,1) if today.month==12 else date(today.year,today.month+1,1))-timedelta(days=1)
    return start.isoformat(),end.isoformat()

class ClientBillingHTTPMixin:
    rk_required_services=('db','current_request_user','case_read_only','layout','immutable_audit')

    def cb_case_links(self,cid):
        self.cb_admin()
        with self.rk_runtime.db() as con: links=cb.linked_clients(con,cid)
        body=f'<p><a class="btn" href="/my-cases/{cid}/time">Zespół / ewidencja</a> <a class="btn" href="/case/{cid}/access">Uprawnienia zespołu</a> <a class="btn" href="/billing/clients">Kartoteki rozliczeń</a></p>'
        for r in links: body+=f'<a class="btn" href="/billing/clients/{r["id"]}">{esc(r["display_name"])}</a> '
        return body

    def cb_admin(self):
        u=self.rk_runtime.current_request_user()
        if not u or u['role']!='admin': raise PermissionError('Brak dostępu do finansów klienta.')
        return u

    def cb_send(self,title,body,status=200,team=False):
        if team and self.rk_runtime.current_request_user()['role']!='admin': return self._rk5_send(title,body,status)
        return self.send_html(self.rk_runtime.layout(title,body,'client-billing' if not team else 'cases'),status)

    def cb_error(self,exc,team=False):
        if isinstance(exc,PermissionError): return self.send_error(403)
        if isinstance(exc,LookupError): return self.send_error(404)
        msg='Nie zapisano: wpis jest zablokowany lub naruszono powiązanie.' if isinstance(exc,sqlite3.IntegrityError) else str(exc)
        return self.cb_send('Nie wykonano operacji',f'<div class="card">{esc(msg)}</div>',400,team)

    def cb_get(self,path,qs):
        m=re.fullmatch(r'/billing/clients(?:/(\d+)(?:/period/(\d+)/(pdf|docx|xlsx|csv))?)?',path)
        team=re.fullmatch(r'/my-cases/(\d+)/time',path)
        if not m and not team: return False
        try:
            if team: self.cb_team_page(int(team[1])); return True
            self.cb_admin()
            if not m[1]: self.cb_client_list(qs)
            elif m[2]: self.cb_export(int(m[1]),int(m[2]),m[3])
            else: self.cb_client_page(int(m[1]),qs)
        except (PermissionError,LookupError,ValueError,sqlite3.IntegrityError) as exc: self.cb_error(exc,bool(team))
        return True

    def cb_post(self,path,f):
        m=re.fullmatch(r'/billing/clients/(\d+)/(settings|link|assign|approve|status)',path)
        team=re.fullmatch(r'/my-cases/(\d+)/time/add',path)
        if not m and not team: return False
        try:
            if team: self.cb_team_add(int(team[1]),f); return True
            u=self.cb_admin();eid=int(m[1]);action=m[2];actor=u['author_name']
            with self.rk_runtime.db() as con:
                con.execute('BEGIN IMMEDIATE');cb.client(con,eid)
                if action=='settings': cb.settings(con,eid,f.get('cycle'),b.amount(f.get('rate')),b.integer(f.get('revision'),0,100000000))
                elif action=='link': cb.link_case(con,eid,b.integer(f.get('case_id'),1,2**63-1))
                elif action=='assign': cb.assign(con,eid,b.integer(f.get('case_id'),1,2**63-1),b.integer(f.get('entry'),1,2**63-1),f.get('client_label'),b.amount(f.get('vat')))
                elif action=='approve':
                    ids=self.cb_case_ids(f.get('case_ids',''))
                    cb.approve(con,eid,f.get('start'),f.get('end'),ids,f.get('digest'),actor)
                elif action=='status': cb.change_status(con,eid,b.integer(f.get('period_id'),1,2**63-1),f.get('status'),f.get('invoice',''),f.get('reason',''))
                self.rk_runtime.immutable_audit(con,None,'client_billing',eid,action,'Zmiana rozliczeń klienta',actor)
            self.redirect(f'/billing/clients/{eid}')
        except (PermissionError,LookupError,ValueError,sqlite3.IntegrityError) as exc: self.cb_error(exc,bool(team))
        return True

    def cb_case_ids(self,value):
        if not value: return None
        if len(value)>10000: raise ValueError('Za dużo identyfikatorów spraw.')
        return {b.integer(x,1,2**63-1) for x in value.split(',')}

    def cb_client_list(self,qs):
        query=b.text((qs.get('q') or [''])[0],100)
        status=(qs.get('status') or [''])[0]
        status=status if status in ('active','inactive') else ''
        with self.rk_runtime.db() as con:
            rows=con.execute('''SELECT e.id,e.display_name,bc.cycle,COUNT(l.case_id) AS n FROM entities e
              LEFT JOIN billing_clients bc ON bc.entity_id=e.id LEFT JOIN billing_client_cases l ON l.entity_id=e.id
              WHERE e.display_name LIKE ? AND (?='' OR (?='active' AND bc.entity_id IS NOT NULL) OR (?='inactive' AND bc.entity_id IS NULL)) GROUP BY e.id ORDER BY bc.entity_id IS NULL,e.display_name,e.id LIMIT 201''',('%'+query+'%',status,status,status)).fetchall()
        body='<div class="card"><a class="btn" href="/entities">Kartoteki osób i podmiotów</a><p>Wybierz kartotekę klienta (maks. 200 wyników). Aktywuj rozliczenia i przypisz sprawy jawnie.</p><form method="get" action="/billing/clients">'+field('q','Szukaj',query)+'<button>Szukaj</button></form></div>'
        from urllib.parse import urlencode
        filters=' '.join(f'<a class="btn small" href="/billing/clients?{esc(urlencode(dict(q=query,status=key)))}">{esc(label)}</a>' for key,label in (('', 'Wszystkie'),('active','Rozliczani'),('inactive','Bez rozliczeń')))
        body+=f'<div class="card"><h2>Ewidencja klientów i kartotek</h2>{filters}<p>Wyniki: {min(len(rows),200)}{"+" if len(rows)>200 else ""}</p></div>'
        for r in rows[:200]: body+=f'<div class="card"><a href="/billing/clients/{r["id"]}"><b>{esc(r["display_name"])}</b> · #{r["id"]}</a> — {r["n"]} spraw · {esc(cb.CYCLES.get(r["cycle"],"Nieaktywne"))}</div>'
        self.cb_send('Rozliczenia klientów',body)

    def cb_client_page(self,eid,qs):
        url=f'/billing/clients/{eid}'
        with self.rk_runtime.db() as con:
            c=cb.client(con,eid);links=cb.linked_cases(con,eid)
            cycle=c['cycle'] or 'month'; default_start,default_end=period_dates(cycle)
            start=(qs.get('start') or [default_start])[0];end=(qs.get('end') or [default_end])[0]
            selected=(qs.get('case_ids') or [''])[0]
            if qs.get('filtered'):
                selected=','.join(qs.get('case',[]))
                if not selected: raise ValueError('Wybierz przynajmniej jedną sprawę.')
            ids=self.cb_case_ids(selected)
            if ids is not None and not ids <= {r['id'] for r in links}: raise ValueError('Wybrano sprawę spoza kartoteki klienta.')
            choices=con.execute('SELECT id,title,signature FROM cases ORDER BY title,id LIMIT 1000').fetchall()
            reports=con.execute('SELECT id,date_from,date_to,status,invoice,payload FROM billing_periods WHERE entity_id=? ORDER BY id DESC LIMIT 100',(eid,)).fetchall()
            summary=[]; unassigned=[]
            for case in links:
                for r in con.execute('''SELECT t.id,t.activity_date,t.minutes,t.description,t.rate_grosze,t.billable,t.user_id,
                    COALESCE(u.author_name,'') AS lawyer,s.stage,s.court_label,e.entity_id,e.client_label,e.vat
                    FROM dev3_time_entries t JOIN case_billing_time s ON s.entry_id=t.id LEFT JOIN users u ON u.id=t.user_id
                    LEFT JOIN billing_client_entries e ON e.entry_id=t.id WHERE t.case_id=? AND t.billable=1
                    AND NOT EXISTS(SELECT 1 FROM dev4_time_voids v WHERE v.entry_id=t.id)
                    AND NOT EXISTS(SELECT 1 FROM billing_period_locks k WHERE k.entry_id=t.id)
                    ORDER BY t.activity_date DESC,t.id DESC LIMIT 500''',(case['id'],)).fetchall():
                    if r['entity_id'] not in (None,eid): continue
                    t,rev=b.load_terms(con,case['id'],r['stage'])
                    if rev and t['mode'] in ('hourly','mixed'): unassigned.append((case,r,t))
                # Case totals cannot be safely allocated among multiple clients.
                people=cb.linked_clients(con,case['id'])
                if len(people)==1:
                    ts=[]
                    for stage in b.STAGES:
                        t,rev=b.load_terms(con,case['id'],stage)
                        if rev: ts.append(b.totals(t,b.rows_for(con,case['id'],stage),b.items_for(con,case['id'],stage)))
                    summary.append((case,ts))
                else: summary.append((case,None))
            preview_error=''; data=None
            if c['revision'] and qs.get('preview'):
                try: data=cb.snapshot(con,eid,start,end,ids)
                except ValueError as exc: preview_error=str(exc)
        body=f'<div class="card"><nav><a href="/billing/clients">← Klienci</a> · <a href="/entity/{eid}">Kartoteka</a> · <a href="#period">Rozliczenie okresowe</a> · <a href="#entries">Przypisanie godzin</a> · <a href="#history">Historia</a></nav></div>'
        body+='<div class="card"><h2>Ustawienia klienta</h2>'+form(url+'/settings',hidden('revision',c['revision'] or 0)+'<label>Cykl '+opt('cycle',cb.CYCLES,cycle)+'</label>'+field('rate','Domyślna stawka klienta (PLN/h)',b.inp(c['rate'] or 0),'number','min="0" step="0.01" required'))+'<p class="small">Stawka klienta jest propozycją przy nowym wpisie. Zapisane stawki pozostają historyczne; ustaw warunki etapu w sprawie.</p></div>'
        if not c['revision']: return self.cb_send('Rozliczenia: '+c['display_name'],body)
        body+='<div class="card"><h2>Sprawy klienta</h2>'+form(url+'/link','<label>Przypisz sprawę '+opt('case_id',{x['id']:f"#{x['id']} {x['signature']} {x['title']}" for x in choices})+'</label>','Przypisz')+'<p class="small">Jawne przypisanie finansowe, niezależne od podobieństwa nazw. Wielu klientów w sprawie: każda czynność ma jednego płatnika; podział ryczałtu i wpłat nie jest jeszcze obsługiwany.</p>'
        for case,ts in summary:
            cid=case['id']; body+=f'<p><a href="/case/{cid}?tab=billing">{esc(case["signature"])} · {esc(case["title"])}</a> · <a href="/my-cases/{cid}/time">Zespół / czas</a>'
            if ts is not None: body+=f' — należności {b.money(sum(x["due"] for x in ts))}, wpłaty {b.money(sum(x["paid"] for x in ts))}, saldo {b.money(sum(x["balance"] for x in ts))}'
            else: body+=' — wielu klientów: saldo sprawy nie jest sumowane automatycznie'
            body+='</p>'
        eligible=[x for _,ts in summary if ts is not None for x in ts]
        body+=f'<p><b>Saldo spraw z jednym klientem:</b> {b.money(sum(x["balance"] for x in eligible))} · {sum(x["minutes"] for x in eligible)} min (przypisane do etapów)</p></div>'
        body+='<div class="card" id="entries"><h2>Godziny do zatwierdzenia dla klienta</h2><p>Wybierz jawny opis i VAT. Nie kopiujemy automatycznie opisów wewnętrznych ani sądowych do dokumentu klienta. Poniżej maks. 500 wpisów na sprawę.</p>'
        for case,r,t in unassigned:
            body+=f'<details><summary>{esc(r["activity_date"])} · {esc(case["signature"])} · {esc(r["lawyer"])} · {r["minutes"]} min {"(przypisano)" if r["entity_id"] else "(nieprzypisano)"}</summary><p>Wewnętrzne: {esc(r["description"])}</p>'
            body+=form(url+'/assign',hidden('case_id',case['id'])+hidden('entry',r['id'])+field('client_label','Opis dla klienta',r['client_label'] or '',extra='maxlength="300" required')+field('vat','VAT %',b.inp(r['vat'] if r['vat'] is not None else t['vat']),'number','min="0" max="100" step="0.01" required'),'Zatwierdź przypisanie')+'</details>'
        body+='</div><div class="card" id="period"><h2>Rozliczenie okresowe</h2><p>Wybierz dowolne daty oraz sprawy. Domyślne daty wynikają z cyklu klienta.</p><form method="get" action="'+url+'#period">'+hidden('preview','1')+hidden('filtered','1')+field('start','Od',start,'date','required')+field('end','Do',end,'date','required')
        for x in links:
            checked=' checked' if ids is None or x['id'] in ids else ''
            body+=f'<label><input type="checkbox" name="case" value="{x["id"]}"{checked}> {esc(x["signature"])} · {esc(x["title"])}</label>'
        body+='<p><button class="btn primary">Podgląd okresu</button></p></form>'
        if preview_error: body+=f'<p>{esc(preview_error)}</p>'
        if data is not None:
            body+='<table><tr><th>Data / sprawa</th><th>Prawnik</th><th>Opis dla klienta</th><th>Minuty</th><th>Netto</th></tr>'
            for r in data['rows']: body+=f'<tr><td>{esc(r["activity_date"])} · {esc(r["signature"])}</td><td>{esc(r["lawyer"])}</td><td>{esc(r["client_label"])}</td><td>{r["minutes"]}</td><td>{b.money(r["net"])}</td></tr>'
            body+=f'</table><p><b>{data["minutes"]} min · netto {b.money(data["net"])} · VAT {b.money(data["vat"])} · brutto {b.money(data["net"]+data["vat"])}</b></p>'
            if data['rows']:
                digest=hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
                body+=form(url+'/approve',hidden('start',start)+hidden('end',end)+hidden('case_ids',selected)+hidden('digest',digest),'Zatwierdź i zablokuj pozycje')
        body+='</div><div class="card" id="history"><h2>Historia rozliczeń (ostatnie 100)</h2>'
        for r in reports:
            pid=r['id'];d=json.loads(r['payload']);body+=f'<details><summary>#{pid} · {esc(r["date_from"])} – {esc(r["date_to"])} · {cb.STATUSES[r["status"]]} · {b.money(d["net"]+d["vat"])}</summary><p>Faktura: {esc(r["invoice"])}</p>'
            for ext in ('pdf','docx','xlsx','csv'): body+=f'<a class="btn" href="{url}/period/{pid}/{ext}">{ext.upper()}</a> '
            if r['status']=='approved': body+=form(url+'/status',hidden('period_id',pid)+hidden('status','invoiced')+field('invoice','Nr faktury',extra='required maxlength="120"'),'Zafakturowano')+form(url+'/status',hidden('period_id',pid)+hidden('status','void')+field('reason','Przyczyna anulowania',extra='required maxlength="500"'),'Anuluj zatwierdzenie')
            elif r['status']=='invoiced': body+=form(url+'/status',hidden('period_id',pid)+hidden('status','paid'),'Oznacz jako opłacone (nie księguje wpłaty)')
            body+='</details>'
        self.cb_send('Rozliczenia: '+c['display_name'],body+'</div>')

    def cb_team_access(self,con,cid,write=False):
        u=self.rk_runtime.current_request_user()
        if not u or not can_access_case(con,u['id'],cid,'edit' if write else 'read'): raise PermissionError('Brak dostępu do sprawy.')
        if write and self.rk_runtime.case_read_only(con,cid): raise PermissionError('Sprawa tylko do odczytu.')
        return u

    def cb_team_page(self,cid):
        with self.rk_runtime.db() as con:
            u=self.cb_team_access(con,cid);admin=u['role']=='admin'; writable=can_access_case(con,u['id'],cid,'edit') and not self.rk_runtime.case_read_only(con,cid)
            c=con.execute('SELECT title,signature FROM cases WHERE id=?',(cid,)).fetchone()
            rows=con.execute('''SELECT t.id,t.activity_date,t.minutes,t.description,COALESCE(u.author_name,'') AS lawyer,COALESCE(s.stage,'') AS stage
                FROM dev3_time_entries t LEFT JOIN users u ON u.id=t.user_id LEFT JOIN case_billing_time s ON s.entry_id=t.id
                WHERE t.case_id=? AND (?=1 OR t.user_id=?) AND NOT EXISTS(SELECT 1 FROM dev4_time_voids v WHERE v.entry_id=t.id)
                ORDER BY t.activity_date DESC,t.id DESC LIMIT 300''',(cid,int(admin),u['id'])).fetchall()
            team=con.execute('''SELECT u.author_name FROM users u JOIN cases c ON c.id=? WHERE u.is_active=1 AND
                (u.id=c.lead_user_id OR EXISTS(SELECT 1 FROM dev5_case_grants g WHERE g.case_id=c.id AND g.user_id=u.id)) ORDER BY u.author_name''',(cid,)).fetchall() if admin else []
        back=f'/case/{cid}?tab=billing' if admin else f'/my-cases/{cid}'
        body=f'<div class="card"><a class="btn" href="{back}">← Sprawa</a><p>{esc(c["signature"])} · {esc(c["title"])}</p><p>Zalogowany: {esc(u["author_name"])}</p>'
        if admin: body+=f'<a href="/case/{cid}/access">Zarządzaj zespołem</a><p>Przydzieleni: {esc(", ".join(x[0] for x in team))}</p>'
        body+='</div>'
        if writable: body+='<div class="card"><h2>Dodaj własną czynność</h2>'+form(f'/my-cases/{cid}/time/add',hidden('token',secrets.token_hex(24))+'<label>Etap '+opt('stage',b.STAGES,'first')+'</label>'+field('day','Data',date.today().isoformat(),'date','required')+field('minutes','Minuty','60','number','min="1" max="1440" required')+field('description','Opis wewnętrzny',extra='maxlength="2000" required')+'<label><input type="checkbox" name="billable" value="1" checked> Do rozważenia w rozliczeniu godzinowym</label>','Dodaj czynność')+'<p>Stawki wynikają z warunków sprawy; zatwierdzenie klienta i opisu zewnętrznego wykonuje administrator.</p></div>'
        body+='<div class="card"><h2>'+('Czynności zespołu' if admin else 'Moje czynności')+'</h2>'
        for r in rows: body+=f'<p>{esc(r["activity_date"])} · {esc(r["lawyer"])} · {esc(b.STAGES.get(r["stage"],"Nieprzypisany"))} · {r["minutes"]} min · {esc(r["description"])}</p>'
        self.cb_send('Ewidencja zespołu',body+'</div>',team=True)

    def cb_team_add(self,cid,f):
        stage=b.validate_stage(f.get('stage'));day=b.checked_date(f.get('day'));minutes=b.integer(f.get('minutes'),1,1440);desc=b.text(f.get('description'),2000)
        if not desc: raise ValueError('Podaj opis czynności.')
        token=f.get('token','')
        if not re.fullmatch(r'[0-9a-f]{48}',token): raise ValueError('Odśwież formularz.')
        with self.rk_runtime.db() as con:
            con.execute('BEGIN IMMEDIATE');u=self.cb_team_access(con,cid,True);t,rev=b.load_terms(con,cid,stage)
            prior=con.execute('SELECT r.user_id,t.case_id FROM billing_team_requests r JOIN dev3_time_entries t ON t.id=r.entry_id WHERE r.token=?',(token,)).fetchone()
            if prior:
                if prior['user_id']!=u['id'] or prior['case_id']!=cid: raise ValueError('Nieprawidłowy token wpisu.')
                return self.redirect(f'/my-cases/{cid}/time')
            links=cb.linked_clients(con,cid);rate=t['rate'] if rev or len(links)!=1 else links[0]['rate'] or t['rate']
            entry=add_manual_time(con,cid,u['id'],day,minutes,desc,rate, f.get('billable')=='1' and t['mode'] in ('hourly','mixed'))
            con.execute('INSERT INTO billing_team_requests(token,user_id,entry_id) VALUES(?,?,?)',(token,u['id'],entry))
            b.assign_time(con,cid,entry,stage,'');b.history(con,cid,stage,'Dodano czas zespołu',{'entry':entry,'user_id':u['id']},u['author_name'])
            self.rk_runtime.immutable_audit(con,cid,'case_billing',entry,'Dodano czas zespołu','Etap: '+stage,u['author_name'])
        self.redirect(f'/my-cases/{cid}/time')

    def cb_export(self,eid,pid,ext):
        with self.rk_runtime.db() as con: r=cb.get_period(con,eid,pid)
        value=cb.report_text(r)
        if ext=='pdf': raw=b.pdf_bytes(value,find_pdf_font());mime='application/pdf'
        elif ext=='docx': raw=b.docx_bytes(value);mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        elif ext=='csv':
            # RK_NEXT_RC1: istniejący administrator i zatwierdzony snapshot klienta.
            from rk_domains.rk_next.billing_report import period_csv
            raw=period_csv(r);mime='text/csv; charset=utf-8'
        else: raw=cb.xlsx_bytes(r);mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(raw)));self.send_header('Content-Disposition',f'attachment; filename="rk-client-{eid}-period-{pid}.{ext}"');self.send_header('Cache-Control','private, no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(raw)
