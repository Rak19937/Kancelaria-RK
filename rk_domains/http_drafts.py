"""HTTP adapter for drafts; explicit dependencies, extracted DEV7 method bodies."""
from __future__ import annotations
from rk_core.draft_integrity import verify_attachment
from datetime import date
from datetime import datetime
from pathlib import Path
from rk_core.helpers import esc
from rk_core.helpers import fmt_date
from rk_core.helpers import safe_filename
from rk_core.helpers import sha256_bytes
from urllib.parse import quote
import mimetypes
import shutil
import sqlite3
from rk_core.file_transactions import document_transaction

class DraftsHTTPMixin:
    rk_required_services = ('DRAFTS_DIR', 'FILES_DIR', '_change_value', 'atomic_write_bytes', 'audit', 'case_read_only', 'current_request_user', 'db', 'describe_changes', 'draft_template_context', 'enqueue_document_index', 'fill_draft_template', 'immutable_audit', 'layout', 'linked_records_panel', 'render_preview', 'save_draft_version', 'serve_local_file', 'writing_tabs')

    def draft_case_options(self, selected=None):
        db = self.rk_runtime.db
        with db() as con:
            rows=con.execute("SELECT id,signature,internal_signature,title FROM cases ORDER BY status='closed', title COLLATE NOCASE").fetchall()
        opts=["<option value=''>— bez przypisanej sprawy —</option>"]
        for c in rows:
            label=(c['signature'] or c['internal_signature'] or c['title'])+' — '+c['title']
            opts.append(f"<option value='{c['id']}' {'selected' if selected==c['id'] else ''}>{esc(label)}</option>")
        return ''.join(opts)


    def drafts_page(self,qs):
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        writing_tabs = self.rk_runtime.writing_tabs
        q=(qs.get('q') or [''])[0].strip(); status=(qs.get('status') or [''])[0].strip(); mine=(qs.get('mine') or [''])[0]=='1'; u=current_request_user()
        sql="""SELECT w.*,c.title case_title,c.signature,c.internal_signature FROM writing_projects w LEFT JOIN cases c ON c.id=w.case_id WHERE 1=1"""; params=[]
        if q:
            like=f'%{q}%'; sql+=' AND (w.title LIKE ? OR w.content LIKE ? OR w.notes LIKE ? OR w.original_name LIKE ? OR c.title LIKE ? OR c.signature LIKE ? OR c.internal_signature LIKE ?)'; params += [like]*7
        if status: sql+=' AND w.status=?'; params.append(status)
        if mine and u: sql+=' AND (w.created_by=? OR w.updated_by=?)'; params += [u['author_name'],u['author_name']]
        sql+=' ORDER BY CASE w.status WHEN \'Do podpisu\' THEN 0 WHEN \'Do weryfikacji\' THEN 1 WHEN \'Roboczy\' THEN 2 WHEN \'Gotowy\' THEN 3 ELSE 4 END, COALESCE(NULLIF(w.due_date,\'\'),\'9999-12-31\'), w.updated_at DESC'
        with db() as con: rows=con.execute(sql,params).fetchall()
        cards=[]
        for r in rows:
            case_label=(r['signature'] or r['internal_signature'] or r['case_title'] or 'Bez sprawy')
            file_info=f"<div class='small muted'>Plik: {esc(r['original_name'])}</div>" if r['original_name'] else ''
            due=f"<span class='pill'>Termin: {fmt_date(r['due_date'])}</span>" if r['due_date'] else ''
            cards.append(f"<div class='entity-card'><div class='case-control-bar'><span class='pill'>{esc(r['status'])}</span>{due}</div><h3 style='margin:8px 0 4px'><a class='case-link' href='/draft/{r['id']}'>{esc(r['title'])}</a></h3><div class='small muted'>{esc(case_label)} · {esc(r['doc_type'])}</div>{file_info}<div class='small muted' style='margin-top:7px'>Autor: {esc(r['created_by'])} · zmiana: {esc(str(r['updated_at'])[:16])}</div></div>")
        status_opts="<option value=''>Wszystkie statusy</option>"+''.join(f"<option {'selected' if status==x else ''}>{x}</option>" for x in ['Roboczy','Do weryfikacji','Do podpisu','Gotowy','Złożony','Archiwalny'])
        body=f"""<div class='topbar'><div><h1>Pisma</h1><div class='sub'>Projekty, ich wersje i szablony w jednym module.</div></div><a class='btn primary' href='/draft/new'>+ Nowy projekt</a></div>{writing_tabs('projects')}<div class='card'><form method='get' class='searchbar'><input name='q' value='{esc(q)}' placeholder='Szukaj projektu, treści lub sprawy…'><select name='status'>{status_opts}</select><label style='white-space:nowrap'><input type='checkbox' style='width:auto' name='mine' value='1' {'checked' if mine else ''}> Moje</label><button class='btn'>Filtruj</button></form></div><br><div class='entity-grid'>{''.join(cards) if cards else '<div class="card empty">Brak projektów pism.</div>'}</div>"""
        self.send_html(layout('Pisma',body,'drafts'))


    def draft_new_page(self,qs=None,message=''):
        layout = self.rk_runtime.layout
        case_id=int(((qs or {}).get('case_id') or ['0'])[0] or 0) or None
        msg=f"<div class='notice'>{esc(message)}</div>" if message else ''
        body=f"""<div class='topbar'><div><h1>Nowy projekt pisma</h1><div class='sub'>Projekt może być przypisany do sprawy albo istnieć niezależnie.</div></div><div><a class='btn' href='/drafts?view=templates'>Użyj szablonu</a> <a class='btn' href='/drafts'>Wróć</a></div></div>{msg}<div class='card'><form method='post' enctype='multipart/form-data' action='/draft/create' class='form-grid'><div class='full'><label>Tytuł *</label><input name='title' required></div><div><label>Sprawa</label><select name='case_id'>{self.draft_case_options(case_id)}</select></div><div><label>Rodzaj pisma</label><input name='doc_type' value='Pismo procesowe'></div><div><label>Status</label><select name='status'>{''.join(f'<option>{x}</option>' for x in ['Roboczy','Do weryfikacji','Do podpisu','Gotowy','Złożony','Archiwalny'])}</select></div><div><label>Termin</label><input type='date' name='due_date'></div><div class='full'><label>Treść / roboczy tekst</label><textarea name='content' style='min-height:260px'></textarea></div><div class='full'><label>Notatki</label><textarea name='notes'></textarea></div><div class='full'><label>Plik roboczy (opcjonalnie)</label><input type='file' name='file'></div><div class='full'><button class='btn primary'>Utwórz projekt</button></div></form></div>"""
        self.send_html(layout('Nowy projekt pisma',body,'drafts'))


    def draft_create(self,f,files):
        DRAFTS_DIR = self.rk_runtime.DRAFTS_DIR
        _change_value = self.rk_runtime._change_value
        atomic_write_bytes = self.rk_runtime.atomic_write_bytes
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        save_draft_version = self.rk_runtime.save_draft_version
        title=(f.get('title') or '').strip(); a=self.current_author(f)
        if not title: return self.draft_new_page({},'Podaj tytuł projektu.')
        cid=int(f.get('case_id') or 0) or None; stored=original=''
        with document_transaction(db,DRAFTS_DIR) as (con,tx):
            if files.get('file') and files['file'][1]:
                original=safe_filename(files['file'][0]); data=files['file'][1]; DRAFTS_DIR.mkdir(parents=True,exist_ok=True); stored=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{original}"; tx.write(DRAFTS_DIR/stored,data)
            status=f.get('status','Roboczy') if f.get('status','Roboczy') in {'Roboczy','Do weryfikacji','Do podpisu','Gotowy','Złożony','Archiwalny'} else 'Roboczy'
            cur=con.execute("INSERT INTO writing_projects(case_id,title,doc_type,status,due_date,content,notes,stored_name,original_name,created_by,updated_by,file_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(cid,title,(f.get('doc_type') or 'Pismo procesowe').strip(),status,f.get('due_date',''),f.get('content',''),f.get('notes',''),stored,original,a,a,verify_attachment(DRAFTS_DIR,stored,sha256_bytes(data) if stored else '')))
            audit(con,cid,'writing_project',cur.lastrowid,'Utworzono projekt pisma',f"Tytuł: {_change_value(title)}\nRodzaj: {_change_value((f.get('doc_type') or 'Pismo procesowe').strip())}\nStatus: {_change_value(status)}\nTermin: {_change_value(f.get('due_date',''))}",a)
            save_draft_version(con,cur.lastrowid,a,'Utworzenie projektu',tx=tx)
        self.redirect(f'/draft/{cur.lastrowid}')


    def draft_view(self,did,message=''):
        DRAFTS_DIR = self.rk_runtime.DRAFTS_DIR
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        linked_records_panel = self.rk_runtime.linked_records_panel
        render_preview = self.rk_runtime.render_preview
        with db() as con:
            d=con.execute("SELECT w.*,c.title case_title,c.signature,c.internal_signature FROM writing_projects w LEFT JOIN cases c ON c.id=w.case_id WHERE w.id=?",(did,)).fetchone()
            versions=con.execute("SELECT * FROM draft_versions WHERE project_id=? ORDER BY version_no DESC LIMIT 50",(did,)).fetchall() if d else []
        if not d: return self.send_error(404)
        msg=f"<div class='notice'>{esc(message)}</div>" if message else ''
        case_html=f"<a href='/case/{d['case_id']}'>{esc(d['signature'] or d['internal_signature'] or d['case_title'])}</a>" if d['case_id'] else '—'
        file_buttons=f"<a class='btn' href='/draft/{did}/download'>Pobierz plik</a>" if d['stored_name'] else ''
        center_action=(f"<form method='post' action='/workflow/analyze/draft/{did}' "
                       "style='display:inline'><button class='btn primary'>Zaproponuj czynności</button></form>")
        draft_preview=''
        if d['stored_name']:
            filename=d['stored_name']
            p=(DRAFTS_DIR/filename).resolve()
            if Path(filename).name==filename and p.parent==DRAFTS_DIR.resolve():
                draft_preview=render_preview(p,d['original_name'] or filename,f'/draft/{did}/file',
                    pdf_pages_base=f'/preview/draft/{did}/page',image_url=f'/preview/draft/{did}/image')
            else: draft_preview="<div class='error'>Nieprawidłowa ścieżka pliku projektu.</div>"
        to_doc=f"<form method='post' action='/draft/{did}/to-document' style='display:inline'><button class='btn primary'>Dodaj do dokumentów sprawy</button></form>" if d['case_id'] else ''
        corr_action=(f"<a class='btn' href='/correspondence/new?case_id={d['case_id']}&draft_id={did}'>Zarejestruj wysyłkę</a>" if d['case_id'] else '')
        content=f"<pre class='doc-text-preview' style='white-space:pre-wrap'>{esc(d['content'])}</pre>" if d['content'] else "<div class='empty'>Brak treści roboczej w programie.</div>"
        version_rows=[]
        for v in versions:
            file_label=f" · plik: {esc(v['original_name'])}" if v['original_name'] else ''
            restore=f"<form method='post' action='/draft/{did}/version/{v['id']}/restore' style='display:inline' onsubmit=\"return confirm('Przywrócić tę wersję jako bieżącą? Bieżący stan zostanie zachowany w historii.');\"><button class='btn small'>Przywróć</button></form>"
            version_rows.append(f"<tr><td>v{v['version_no']}</td><td>{esc(str(v['created_at'])[:16])}</td><td>{esc(v['created_by'])}</td><td>{esc(v['change_note'])}{file_label}</td><td>{restore}</td></tr>")
        versions_html=''.join(version_rows) or '<tr><td colspan=5>Brak zapisanych wersji.</td></tr>'
        body=f"""<div class='topbar'><div><h1>{esc(d['title'])}</h1><div class='sub'>{case_html} · {esc(d['doc_type'])} · {esc(d['status'])}</div></div><div><a class='btn' href='/draft/{did}/edit'>Edytuj</a> {file_buttons} {center_action} {corr_action} {to_doc}</div></div>{msg}<div class='grid'><div class='card span8'><h2>Treść projektu</h2>{content}{draft_preview}</div><div class='card span4'><h2>Informacje</h2><p><b>Status:</b> {esc(d['status'])}<br><b>Termin:</b> {fmt_date(d['due_date']) if d['due_date'] else '—'}<br><b>Plik:</b> {esc(d['original_name']) or '—'}<br><b>Autor:</b> {esc(d['created_by'])}<br><b>Ostatnia zmiana:</b> {esc(str(d['updated_at'])[:16])}</p><h3>Notatki</h3><div style='white-space:pre-wrap'>{esc(d['notes']) or '—'}</div><hr><form method='post' action='/draft/{did}/archive'><button class='btn'>Archiwizuj projekt</button></form></div><div class='card span12'><div class='section-head'><div><h2>Historia wersji</h2><div class='small muted'>Każdy zapis tworzy wersję tekstu i kopię pliku roboczego, jeśli plik istnieje.</div></div></div><table><tr><th>Wersja</th><th>Data</th><th>Autor</th><th>Opis</th><th></th></tr>{versions_html}</table></div></div>"""
        with db() as con: body += linked_records_panel(con,'draft',d)
        self.send_html(layout('Projekt pisma',body,'drafts'))


    def draft_edit_page(self,did,message=''):
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        with db() as con: d=con.execute('SELECT * FROM writing_projects WHERE id=?',(did,)).fetchone()
        if not d: return self.send_error(404)
        status_opts=''.join(f"<option {'selected' if d['status']==x else ''}>{x}</option>" for x in ['Roboczy','Do weryfikacji','Do podpisu','Gotowy','Złożony','Archiwalny'])
        msg=f"<div class='notice'>{esc(message)}</div>" if message else ''
        body=f"""<div class='topbar'><div><h1>Edytuj projekt pisma</h1></div><a class='btn' href='/draft/{did}'>Wróć</a></div>{msg}<div class='card'><form method='post' enctype='multipart/form-data' action='/draft/{did}/update' class='form-grid'><div class='full'><label>Tytuł *</label><input name='title' value='{esc(d['title'])}' required></div><div><label>Sprawa</label><select name='case_id'>{self.draft_case_options(d['case_id'])}</select></div><div><label>Rodzaj</label><input name='doc_type' value='{esc(d['doc_type'])}'></div><div><label>Status</label><select name='status'>{status_opts}</select></div><div><label>Termin</label><input type='date' name='due_date' value='{esc(d['due_date'])}'></div><div class='full'><label>Treść / roboczy tekst</label><textarea name='content' style='min-height:300px'>{esc(d['content'])}</textarea></div><div class='full'><label>Notatki</label><textarea name='notes'>{esc(d['notes'])}</textarea></div><div class='full'><label>Podmień / dodaj plik</label><input type='file' name='file'><div class='small muted'>Aktualny: {esc(d['original_name']) or 'brak'}. Poprzedni plik pozostanie w historii wersji.</div></div><div class='full'><button class='btn primary'>Zapisz projekt i utwórz wersję</button></div></form></div>"""
        self.send_html(layout('Edytuj projekt',body,'drafts'))


    def draft_update(self,did,f,files):
        DRAFTS_DIR = self.rk_runtime.DRAFTS_DIR
        _change_value = self.rk_runtime._change_value
        atomic_write_bytes = self.rk_runtime.atomic_write_bytes
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        describe_changes = self.rk_runtime.describe_changes
        save_draft_version = self.rk_runtime.save_draft_version
        a=self.current_author(f); title=(f.get('title') or '').strip()
        if not title: return self.draft_edit_page(did,'Podaj tytuł projektu.')
        with document_transaction(db,DRAFTS_DIR) as (con,tx):
            old=con.execute('SELECT * FROM writing_projects WHERE id=?',(did,)).fetchone()
            if old:
                save_draft_version(con,did,a,'Stan przed zmianą projektu',tx=tx)
            if not old: return self.send_error(404)
            stored,original=old['stored_name'],old['original_name']; replaced_file=False
            if files.get('file') and files['file'][1]:
                original=safe_filename(files['file'][0]); data=files['file'][1]; DRAFTS_DIR.mkdir(parents=True,exist_ok=True); newstored=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{original}"; tx.write(DRAFTS_DIR/newstored,data); tx.retire(DRAFTS_DIR/old['stored_name']) if old['stored_name'] else None
                stored=newstored; replaced_file=True
            cid=int(f.get('case_id') or 0) or None; status=f.get('status','Roboczy')
            if status not in {'Roboczy','Do weryfikacji','Do podpisu','Gotowy','Złożony','Archiwalny'}: status='Roboczy'
            newvals={'title':title,'doc_type':(f.get('doc_type') or 'Pismo procesowe').strip(),'status':status,'due_date':f.get('due_date',''),'content':f.get('content',''),'notes':f.get('notes','')}
            details=describe_changes(old,newvals,{'title':'Tytuł','doc_type':'Rodzaj','status':'Status','due_date':'Termin','content':'Treść projektu','notes':'Notatki'},compact_fields={'content','notes'})
            if old['case_id'] != cid:
                details=(details+'\n'+f"• Przypisana sprawa: {_change_value(old['case_id'] or '—')} → {_change_value(cid or '—')}").strip()
            if replaced_file:
                details=(details+'\n'+f"• Plik: {_change_value(old['original_name'])} → {_change_value(original)}").strip()
            con.execute("UPDATE writing_projects SET case_id=?,title=?,doc_type=?,status=?,due_date=?,content=?,notes=?,stored_name=?,original_name=?,updated_by=?,file_hash=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(cid,title,newvals['doc_type'],status,newvals['due_date'],newvals['content'],newvals['notes'],stored,original,a,verify_attachment(DRAFTS_DIR,stored,sha256_bytes(data) if replaced_file else old['file_hash']),did))
            if details: audit(con,cid,'writing_project',did,'Edytowano projekt pisma',details,a)
            save_draft_version(con,did,a,'Zapis projektu',tx=tx)
        self.redirect(f'/draft/{did}')


    def draft_templates_page(self,message=''):
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        writing_tabs = self.rk_runtime.writing_tabs
        with db() as con:
            rows=con.execute("SELECT * FROM draft_templates ORDER BY name COLLATE NOCASE").fetchall()
            cases=con.execute("SELECT id,signature,internal_signature,title FROM cases WHERE status<>'closed' ORDER BY title COLLATE NOCASE").fetchall()
        msg=f"<div class='notice'>{esc(message)}</div>" if message else ''
        case_opts='<option value="">— wybierz sprawę —</option>'+''.join(f"<option value='{c['id']}'>{esc((c['signature'] or c['internal_signature'] or c['title'])+' — '+c['title'])}</option>" for c in cases)
        cards=[]
        for t in rows:
            create=f"<form method='post' action='/draft/from-template' class='form-grid'><input type='hidden' name='template_id' value='{t['id']}'><div class='full'><label>Sprawa</label><select name='case_id' required>{case_opts}</select></div><div class='full'><button class='btn primary'>Utwórz projekt z szablonu</button></div></form>"
            delete=f"<form method='post' action='/draft/template/{t['id']}/delete' onsubmit=\"return confirm('Usunąć szablon? Istniejące projekty pozostaną.');\"><button class='btn small danger'>Usuń</button></form>"
            preview=esc((t['content'] or '')[:500])
            cards.append(f"<div class='entity-card'><div class='case-control-bar'><span class='pill'>{esc(t['doc_type'])}</span>{delete}</div><h3>{esc(t['name'])}</h3><pre class='template-preview'>{preview}</pre>{create}</div>")
        placeholders='{{SĄD}}, {{SYGNATURA}}, {{SYGNATURA_WEWNĘTRZNA}}, {{KLIENT}}, {{TYTUŁ_SPRAWY}}, {{PRZEDMIOT}}, {{STRONY}}, {{DATA}}, {{PEŁNOMOCNIK}}'
        cards_html=''.join(cards) or '<div class="empty">Brak szablonów.</div>'
        body=f"""<div class='topbar'><div><h1>Pisma</h1><div class='sub'>Projekty, ich wersje i szablony w jednym module.</div></div><button class='btn primary' type='button' data-open-details='new-draft-template'>+ Nowy szablon</button></div>{writing_tabs('templates')}{msg}<div class='card'><h2>Szablony</h2><div class='small muted' style='margin-bottom:12px'>Wybierz szablon, aby od razu utworzyć z niego projekt przypisany do sprawy.</div><div class='entity-grid'>{cards_html}</div></div><div class='module-spacer'></div><details class='card add-panel' id='new-draft-template'><summary><span class='add-panel-plus'>＋</span><span><b>Dodaj szablon pisma</b><small>Zaawansowane pola są widoczne dopiero po otwarciu.</small></span></summary><div class='add-panel-body'><form method='post' action='/draft/template/create'><label>Nazwa *</label><input name='name' required><label>Rodzaj pisma</label><input name='doc_type' value='Pismo procesowe'><label>Treść szablonu</label><textarea name='content' rows='18' placeholder='np. {{SĄD}}&#10;Sygn. {{SYGNATURA}}&#10;&#10;...'></textarea><div class='small muted'>Dostępne pola: {esc(placeholders)}</div><details class='advanced-fields'><summary>Więcej opcji</summary><label>Notatki</label><textarea name='notes'></textarea></details><button class='btn primary'>Zapisz szablon</button></form></div></details>"""
        self.send_html(layout('Pisma · Szablony',body,'drafts'))


    def draft_template_create(self,f):
        db = self.rk_runtime.db
        immutable_audit = self.rk_runtime.immutable_audit
        name=(f.get('name') or '').strip(); a=self.current_author(f)
        if not name: return self.draft_templates_page('Podaj nazwę szablonu.')
        try:
            with db() as con:
                cur=con.execute("INSERT INTO draft_templates(name,doc_type,content,notes,created_by,updated_by) VALUES(?,?,?,?,?,?)",(name,(f.get('doc_type') or 'Pismo procesowe').strip(),f.get('content',''),f.get('notes',''),a,a))
                immutable_audit(con,None,'draft_template',cur.lastrowid,'Dodano szablon pisma',name,a)
        except sqlite3.IntegrityError:
            return self.draft_templates_page('Szablon o tej nazwie już istnieje.')
        self.redirect('/drafts?view=templates')


    def draft_template_delete(self,tid,f):
        db = self.rk_runtime.db
        immutable_audit = self.rk_runtime.immutable_audit
        a=self.current_author(f)
        with db() as con:
            t=con.execute('SELECT * FROM draft_templates WHERE id=?',(tid,)).fetchone()
            if t:
                con.execute('DELETE FROM draft_templates WHERE id=?',(tid,)); immutable_audit(con,None,'draft_template',tid,'Usunięto szablon pisma',t['name'],a)
        self.redirect('/drafts?view=templates')


    def draft_from_template(self,f):
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        draft_template_context = self.rk_runtime.draft_template_context
        fill_draft_template = self.rk_runtime.fill_draft_template
        save_draft_version = self.rk_runtime.save_draft_version
        a=self.current_author(f)
        try: tid=int(f.get('template_id') or 0); cid=int(f.get('case_id') or 0)
        except Exception: return self.draft_templates_page('Nieprawidłowy wybór szablonu lub sprawy.')
        with db() as con:
            t=con.execute('SELECT * FROM draft_templates WHERE id=?',(tid,)).fetchone(); c=con.execute('SELECT * FROM cases WHERE id=?',(cid,)).fetchone()
            if not t or not c: return self.draft_templates_page('Nie znaleziono szablonu lub sprawy.')
            content=fill_draft_template(t['content'],draft_template_context(con,cid,a))
            title=f"{t['name']} — {c['title']}"
            cur=con.execute("INSERT INTO writing_projects(case_id,title,doc_type,status,due_date,content,notes,stored_name,original_name,created_by,updated_by) VALUES(?,?,?,'Roboczy','',?,?, '', '', ?,?)",(cid,title,t['doc_type'],content,t['notes'],a,a))
            save_draft_version(con,cur.lastrowid,a,f"Utworzono z szablonu: {t['name']}")
            audit(con,cid,'writing_project',cur.lastrowid,'Utworzono projekt z szablonu',f"Szablon: {_change_value(t['name'])}\nTytuł: {_change_value(title)}",a)
        self.redirect(f'/draft/{cur.lastrowid}')


    def draft_version_restore(self,did,vid,f):
        DRAFTS_DIR = self.rk_runtime.DRAFTS_DIR
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        save_draft_version = self.rk_runtime.save_draft_version
        a=self.current_author(f)
        with document_transaction(db,DRAFTS_DIR) as (con,tx):
            d=con.execute('SELECT * FROM writing_projects WHERE id=?',(did,)).fetchone(); v=con.execute('SELECT * FROM draft_versions WHERE id=? AND project_id=?',(vid,did)).fetchone()
            if not d or not v: return self.send_error(404)
            save_draft_version(con,did,a,'Stan przed przywróceniem starszej wersji',tx=tx)
            if d['stored_name']: tx.retire(DRAFTS_DIR/d['stored_name'])
            stored=original=''
            verify_attachment(DRAFTS_DIR,v['stored_name'],v['file_hash'])
            if v['stored_name']:
                src=DRAFTS_DIR/v['stored_name']
                if not src.is_file(): raise RuntimeError('Brak pliku przywracanej wersji projektu.')
                newname=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{safe_filename(v['original_name'] or src.name)}"; tx.copy(src,DRAFTS_DIR/newname); stored=newname; original=v['original_name']
            con.execute("UPDATE writing_projects SET title=?,doc_type=?,status=?,due_date=?,content=?,notes=?,stored_name=?,original_name=?,updated_by=?,file_hash=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(v['title'],v['doc_type'],v['status'],v['due_date'],v['content'],v['notes'],stored,original,a,verify_attachment(DRAFTS_DIR,stored,v['file_hash']),did))
            save_draft_version(con,did,a,f"Przywrócono wersję v{v['version_no']}",tx=tx)
            audit(con,d['case_id'],'writing_project',did,'Przywrócono wersję projektu',f"Wersja: v{v['version_no']}",a)
        self.redirect(f'/draft/{did}')


    def draft_inline_file(self,did):
        DRAFTS_DIR = self.rk_runtime.DRAFTS_DIR
        db = self.rk_runtime.db
        serve_local_file = self.rk_runtime.serve_local_file
        with db() as con: d=con.execute('SELECT * FROM writing_projects WHERE id=?',(did,)).fetchone()
        if not d or not d['stored_name']: return self.send_error(404)
        stored=d['stored_name']
        verify_attachment(DRAFTS_DIR,stored,d['file_hash'])
        if Path(stored).name!=stored: return self.send_error(404)
        p=(DRAFTS_DIR/stored).resolve()
        if p.parent!=DRAFTS_DIR.resolve() or not p.is_file(): return self.send_error(404)
        return serve_local_file(self,p,d['original_name'] or p.name)


    def draft_download(self,did):
        DRAFTS_DIR = self.rk_runtime.DRAFTS_DIR
        db = self.rk_runtime.db
        with db() as con: d=con.execute('SELECT * FROM writing_projects WHERE id=?',(did,)).fetchone()
        if not d or not d['stored_name']: return self.send_error(404)
        verify_attachment(DRAFTS_DIR,d['stored_name'],d['file_hash'])
        p=DRAFTS_DIR/d['stored_name']
        if not p.exists(): return self.send_error(404)
        ctype=mimetypes.guess_type(d['original_name'])[0] or 'application/octet-stream'; size=p.stat().st_size
        self.send_response(200); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(size)); self.send_header('Content-Disposition',f"attachment; filename*=UTF-8''{quote(d['original_name'] or p.name)}"); self.end_headers()
        with p.open('rb') as fh:
            while True:
                chunk=fh.read(1024*1024)
                if not chunk: break
                self.wfile.write(chunk)


    def draft_archive(self,did,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        a=self.current_author(f)
        with db() as con:
            d=con.execute('SELECT * FROM writing_projects WHERE id=?',(did,)).fetchone()
            if not d: return self.send_error(404)
            con.execute("UPDATE writing_projects SET status='Archiwalny',updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(a,did)); audit(con,d['case_id'],'writing_project',did,'Zarchiwizowano projekt pisma',d['title'],a)
        self.redirect(f'/draft/{did}')


    def draft_to_document(self,did,f):
        DRAFTS_DIR = self.rk_runtime.DRAFTS_DIR
        FILES_DIR = self.rk_runtime.FILES_DIR
        _change_value = self.rk_runtime._change_value
        atomic_write_bytes = self.rk_runtime.atomic_write_bytes
        audit = self.rk_runtime.audit
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        enqueue_document_index = self.rk_runtime.enqueue_document_index
        layout = self.rk_runtime.layout
        a=self.current_author(f)
        with db() as con: d=con.execute('SELECT * FROM writing_projects WHERE id=?',(did,)).fetchone()
        if not d or not d['case_id']: return self.send_error(400)
        cid=d['case_id']
        with db() as con:
            if case_read_only(con,cid):
                return self.send_html(layout('Sprawa tylko do odczytu',f"<div class='readonly-banner'>Nie można dodać projektu jako dokumentu do zablokowanej sprawy zakończonej. <a class='btn' href='/draft/{did}'>Wróć</a></div>",'drafts'),403)
        folder=FILES_DIR/f'sprawa_{cid}'; folder.mkdir(parents=True,exist_ok=True)
        if d['stored_name']:
            if not (DRAFTS_DIR/d['stored_name']).is_file(): raise RuntimeError('Brak pliku projektu.')
            verify_attachment(DRAFTS_DIR,d['stored_name'],d['file_hash'])
            original=d['original_name']; data=(DRAFTS_DIR/d['stored_name']).read_bytes()
            if sha256_bytes(data)!=d['file_hash']:raise RuntimeError('Niezgodna suma projektu pisma')
        else:
            original=safe_filename((d['title'] or 'projekt')+'.txt'); data=(d['content'] or '').encode('utf-8')
        stored=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{original}"
        with document_transaction(db,FILES_DIR) as (con,tx):
            tx.write(folder/stored,data)
            cur=con.execute("INSERT INTO documents(case_id,doc_date,received_date,doc_type,doc_status,title,description,stored_name,original_name,created_by,updated_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)",(cid,date.today().isoformat(),'',d['doc_type'] or 'Pismo procesowe','Do podpisu',d['title'],d['notes'] or '',stored,original,a,a)); doc_id=cur.lastrowid; con.execute("UPDATE documents SET file_hash=?,ocr_status='kolejka' WHERE id=?",(sha256_bytes(data),doc_id)); audit(con,cid,'document',doc_id,'Dodano pismo z projektu',f"Tytuł: {_change_value(d['title'])}\nProjekt źródłowy: #{did}\nPlik: {_change_value(original)}\nStatus: {_change_value('Do podpisu')}",a)
            con.execute("UPDATE writing_projects SET status='Do podpisu',updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(a,did))
        enqueue_document_index(doc_id)
        self.redirect(f'/document/{doc_id}/open')

