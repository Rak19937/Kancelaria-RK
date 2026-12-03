"""HTTP adapter for entities; explicit dependencies, extracted DEV7 method bodies."""
from __future__ import annotations
from rk_core.helpers import esc

class EntitiesHTTPMixin:
    rk_required_services = ('audit', 'badge', 'case_read_only', 'conflict_rows', 'db', 'entity_display', 'layout', 'primary_signature_text')

    def entity_form(self,row=None,error=''):
        layout = self.rk_runtime.layout
        r=row or {}; get=lambda k: (r[k] if hasattr(r,'keys') and k in r.keys() else r.get(k,'')) if r else ''
        eid=get('id'); action=f'/entity/{eid}/update' if eid else '/entity/create'; title='Edytuj podmiot' if eid else 'Nowy podmiot'
        typ=get('entity_type') or 'person'; err=f"<div class='error'>{esc(error)}</div>" if error else ''
        body=f"""<div class='topbar'><div><h1>{title}</h1><div class='sub'>Dane identyfikacyjne i kontaktowe wykorzystywane w wielu sprawach.</div></div></div>{err}<div class='card'><form method='post' action='{action}' class='form-grid' {'data-autosave="1"' if eid else ''}><div><label>Typ</label><select name='entity_type'><option value='person' {'selected' if typ=='person' else ''}>Osoba</option><option value='company' {'selected' if typ=='company' else ''}>Firma / podmiot</option></select></div><div><label>Nazwa wyświetlana *</label><input name='display_name' required value='{esc(get('display_name'))}'></div><div><label>Imię</label><input name='first_name' value='{esc(get('first_name'))}'></div><div><label>Nazwisko</label><input name='last_name' value='{esc(get('last_name'))}'></div><div class='full'><label>Nazwa firmy / instytucji</label><input name='company_name' value='{esc(get('company_name'))}'></div><div><label>PESEL</label><input name='pesel' value='{esc(get('pesel'))}'></div><div><label>NIP</label><input name='nip' value='{esc(get('nip'))}'></div><div><label>KRS</label><input name='krs' value='{esc(get('krs'))}'></div><div><label>E-mail</label><input name='email' value='{esc(get('email'))}'></div><div><label>Telefon</label><input name='phone' value='{esc(get('phone'))}'></div><div class='full'><label>Adres</label><input name='address' value='{esc(get('address'))}'></div><div class='full'><label>Notatki</label><textarea name='notes'>{esc(get('notes'))}</textarea></div><div class='full'><button class='btn primary'>{'Zapisz' if eid else 'Utwórz'}</button> <a class='btn' href='/entities'>Wróć</a></div></form></div>"""
        self.send_html(layout(title,body,'entities'))


    def entity_new_page(self): return self.entity_form()


    def entity_create(self,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        name=(f.get('display_name','') or '').strip()
        if not name: return self.entity_form(None,'Nazwa wyświetlana jest wymagana.')
        a=self.current_author(f); vals=[(f.get(k,'') or '').strip() for k in ('entity_type','display_name','first_name','last_name','company_name','pesel','nip','krs','email','phone','address','notes')]
        with db() as con:
            # twarde identyfikatory nie powinny występować dwukrotnie
            for col,val in [('pesel',vals[5]),('nip',vals[6]),('krs',vals[7])]:
                if val and con.execute(f"SELECT 1 FROM entities WHERE {col}=?",(val,)).fetchone(): return self.entity_form(None,f'Podmiot z takim {col.upper()} już istnieje.')
            cur=con.execute("INSERT INTO entities(entity_type,display_name,first_name,last_name,company_name,pesel,nip,krs,email,phone,address,notes,created_by,updated_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",tuple(vals)+(a,a))
            audit(con,None,'entity',cur.lastrowid,'Utworzono podmiot',name,a)
        self.redirect(f'/entity/{cur.lastrowid}')


    def entity_edit_page(self,eid):
        db = self.rk_runtime.db
        with db() as con: r=con.execute('SELECT * FROM entities WHERE id=?',(eid,)).fetchone()
        if not r: return self.send_error(404)
        return self.entity_form(r)


    def entity_update(self,eid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        name=(f.get('display_name','') or '').strip(); a=self.current_author(f)
        if not name: return self.entity_edit_page(eid)
        vals=[(f.get(k,'') or '').strip() for k in ('entity_type','display_name','first_name','last_name','company_name','pesel','nip','krs','email','phone','address','notes')]
        with db() as con:
            con.execute("UPDATE entities SET entity_type=?,display_name=?,first_name=?,last_name=?,company_name=?,pesel=?,nip=?,krs=?,email=?,phone=?,address=?,notes=?,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",tuple(vals)+(a,eid))
            audit(con,None,'entity',eid,'Edytowano podmiot',name,a)
        self.redirect(f'/entity/{eid}')


    def entity_view(self,eid):
        badge = self.rk_runtime.badge
        db = self.rk_runtime.db
        entity_display = self.rk_runtime.entity_display
        layout = self.rk_runtime.layout
        primary_signature_text = self.rk_runtime.primary_signature_text
        with db() as con:
            e=con.execute('SELECT * FROM entities WHERE id=?',(eid,)).fetchone()
            links=con.execute("SELECT ce.*,c.title,c.signature,c.internal_signature,c.status FROM case_entities ce JOIN cases c ON c.id=ce.case_id WHERE ce.entity_id=? ORDER BY c.status='closed',c.id DESC",(eid,)).fetchall()
        if not e: return self.send_error(404)
        rows=''.join(f"<tr><td><a class='case-link' href='/case/{x['case_id']}'>{esc(primary_signature_text(x['case_id'],x['signature'],x['internal_signature']))}</a><div class='small'>{esc(x['title'])}</div></td><td>{esc(x['role'])}</td><td>{badge(x['status'])}</td></tr>" for x in links) or '<tr><td colspan=3>Podmiot nie jest jeszcze przypisany do spraw.</td></tr>'
        body=f"""<div class='topbar'><div><h1>{esc(entity_display(e))}</h1><div class='sub'>{'Osoba' if e['entity_type']=='person' else 'Firma / podmiot'}</div></div><a class='btn primary' href='/entity/{eid}/edit'>Edytuj</a></div><div class='grid'><div class='card span5'><h2>Dane</h2><table><tr><th>PESEL</th><td>{esc(e['pesel']) or '—'}</td></tr><tr><th>NIP</th><td>{esc(e['nip']) or '—'}</td></tr><tr><th>KRS</th><td>{esc(e['krs']) or '—'}</td></tr><tr><th>E-mail</th><td>{esc(e['email']) or '—'}</td></tr><tr><th>Telefon</th><td>{esc(e['phone']) or '—'}</td></tr><tr><th>Adres</th><td>{esc(e['address']) or '—'}</td></tr><tr><th>Notatki</th><td>{esc(e['notes']) or '—'}</td></tr></table></div><div class='card span7'><h2>Występowanie w sprawach</h2><table><tr><th>Sprawa</th><th>Rola</th><th>Status</th></tr>{rows}</table></div></div>"""
        body+=f'<div class="card"><a class="btn primary" href="/billing/clients/{eid}">Rozliczenia klienta / zestawienia okresowe</a></div>'
        self.send_html(layout(entity_display(e),body,'entities'))


    def case_entity_add(self,cid,f):
        audit = self.rk_runtime.audit
        conflict_rows = self.rk_runtime.conflict_rows
        db = self.rk_runtime.db
        entity_display = self.rk_runtime.entity_display
        layout = self.rk_runtime.layout
        primary_signature_text = self.rk_runtime.primary_signature_text
        if not self.ensure_case_editable(cid): return
        try: eid=int(f.get('entity_id','') or 0)
        except ValueError: eid=0
        role=(f.get('role','') or 'Uczestnik').strip()[:120]; a=self.current_author(f)
        if not eid: return self.redirect(f'/case/{cid}')
        with db() as con:
            e=con.execute('SELECT * FROM entities WHERE id=?',(eid,)).fetchone()
            if not e: return self.redirect(f'/case/{cid}')
            conflicts=conflict_rows(con,eid,role,cid)
            if conflicts and not f.get('_confirm_conflict'):
                rows=''.join(f"<li><a href='/case/{x['case_id']}'>{esc(primary_signature_text(x['case_id'],x['signature'],x['internal_signature']))}</a> — {esc(x['title'])} · rola: <b>{esc(x['role'])}</b></li>" for x in conflicts)
                hidden=f"<input type='hidden' name='entity_id' value='{eid}'><input type='hidden' name='role' value='{esc(role)}'><input type='hidden' name='_confirm_conflict' value='1'>"
                body=f"<div class='conflict-box'><h1>Możliwy konflikt interesów</h1><p><b>{esc(entity_display(e))}</b> występuje już po przeciwnej stronie w innych sprawach:</p><ul>{rows}</ul><form method='post' action='/case/{cid}/entity'>{hidden}<button class='btn danger'>Mimo to przypisz</button> <a class='btn' href='/case/{cid}'>Anuluj</a></form></div>"
                return self.send_html(layout('Kontrola konfliktu',body,'cases'))
            cur=con.execute("INSERT INTO case_entities(case_id,entity_id,role,notes,created_by,updated_by) VALUES(?,?,?,?,?,?)",(cid,eid,role,(f.get('notes','') or '').strip(),a,a))
            if 'klient' in role.casefold(): con.execute("UPDATE cases SET client=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(entity_display(e),cid))
            audit(con,cid,'case_entity',cur.lastrowid,'Przypisano podmiot',f"{entity_display(e)} — {role}",a)
        self.redirect(f'/case/{cid}')


    def case_entity_delete(self,link_id,f):
        audit = self.rk_runtime.audit
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        a=self.current_author(f)
        with db() as con:
            r=con.execute("SELECT ce.*,e.display_name FROM case_entities ce JOIN entities e ON e.id=ce.entity_id WHERE ce.id=?",(link_id,)).fetchone()
            if not r: return self.redirect('/cases')
            cid=r['case_id']
            if case_read_only(con,cid): return self.send_html(layout('Tylko do odczytu',f"<div class='card'>Sprawa jest zablokowana. <a href='/case/{cid}'>Wróć</a></div>"),403)
            con.execute('DELETE FROM case_entities WHERE id=?',(link_id,)); audit(con,cid,'case_entity',link_id,'Usunięto przypisanie podmiotu',r['display_name'],a)
        self.redirect(f'/case/{cid}')

