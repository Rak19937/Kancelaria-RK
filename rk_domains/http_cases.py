"""HTTP adapter for cases; explicit dependencies, extracted DEV7 method bodies."""
from __future__ import annotations
from datetime import date
from datetime import datetime
from datetime import timedelta
from rk_core.helpers import esc
from rk_core.helpers import fmt_date
from rk_core.helpers import fmt_money
from rk_core.helpers import money_input
from rk_core.helpers import parse_tags
from rk_core.helpers import safe_filename
from rk_core.helpers import sha256_bytes
from urllib.parse import quote
from urllib.parse import urlparse
import io
import json
import re
import shutil
import sqlite3
import zipfile

class CasesHTTPMixin:
    rk_required_services = ('DATA_DIR', 'DOC_STATUSES', 'DOC_TYPES', 'DRAFTS_DIR', 'EVENT_TYPES', 'FILES_DIR', 'RELATION_TYPES', 'SMART_RELATION_TYPES', 'STATUS_LABELS', '_change_value', 'appointments_table', 'archived_appointments_html', 'assert_deleted_case_integrity', 'assignee_html', 'atomic_write_bytes', 'audit', 'audit_description_html', 'audit_target_html', 'auto_create_structural_links', 'badge', 'build_case_pdf', 'build_unified_timeline', 'case_deadline_rows', 'case_document_rows', 'case_read_only', 'category_chips', 'category_form', 'category_map', 'check_case_form', 'conflict_rows', 'create_data_snapshot_zip', 'current_request_user', 'db', 'delete_case_dependencies', 'dependency_blocking_counts', 'derive_case_auto_tags', 'describe_changes', 'display_case_signature', 'display_signature_meta', 'enqueue_document_index', 'entity_display', 'export_case_package', 'generate_case_summary', 'immutable_audit', 'internal_signature_text', 'layout', 'load_external_signature_map', 'log_app_exception', 'move_to_trash', 'preflight_case_delete', 'primary_signature_fast', 'primary_signature_text', 'row_get', 'save_categories', 'set_case_tags', 'task_assignees_map', 'user_display_name', 'vault_file_path', 'verify_backup_snapshot')

    def process_event_add(self,cid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        if not self.ensure_case_editable(cid): return
        title=(f.get('title') or '').strip(); a=self.current_author(f)
        if not title: return self.redirect(f'/case/{cid}/history#process')
        status=f.get('status','done')
        if status not in {'done','planned','waiting'}: status='done'
        try: doc_id=int(f.get('document_id') or 0) or None
        except ValueError: doc_id=None
        with db() as con:
            cur=con.execute("""INSERT INTO process_events(case_id,event_date,event_type,title,description,court,signature,status,document_id,next_date,created_by,updated_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",(cid,f.get('event_date',''),(f.get('event_type') or 'Inna czynność').strip(),title,(f.get('description') or '').strip(),(f.get('court') or '').strip(),(f.get('signature') or '').strip(),status,doc_id,f.get('next_date',''),a,a))
            details=f"{fmt_date(f.get('event_date',''))} · {(f.get('event_type') or 'Inna czynność').strip()} · {title}"
            audit(con,cid,'process_event',cur.lastrowid,'Dodano zdarzenie procesowe',details,a)
        self.redirect(f'/case/{cid}/history#process')


    def process_event_toggle(self,pid,f):
        audit = self.rk_runtime.audit
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        a=self.current_author(f)
        with db() as con:
            r=con.execute("SELECT * FROM process_events WHERE id=?",(pid,)).fetchone()
            if not r: return self.send_error(404)
            cid=r['case_id']
            if case_read_only(con,cid): return self.redirect(f'/case/{cid}/history#process')
            new='planned' if r['status']=='done' else 'done'
            con.execute("UPDATE process_events SET status=?,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(new,a,pid))
            audit(con,cid,'process_event',pid,'Zdarzenie procesowe oznaczono jako wykonane' if new=='done' else 'Cofnięto wykonanie zdarzenia procesowego',r['title'],a)
        self.redirect(f'/case/{cid}/history#process')


    def process_event_delete(self,pid,f):
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        move_to_trash = self.rk_runtime.move_to_trash
        a=self.current_author(f)
        with db() as con:
            r=con.execute("SELECT case_id FROM process_events WHERE id=?",(pid,)).fetchone()
            cid=r['case_id'] if r else 0
            if r and not case_read_only(con,cid): move_to_trash(con,'process_event',pid,a)
        self.redirect(f'/case/{cid}/history#process' if cid else '/cases')


    def process_event_edit(self,pid):
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        with db() as con:
            r=con.execute("SELECT * FROM process_events WHERE id=?",(pid,)).fetchone()
            docs=con.execute("SELECT id,title,doc_date FROM documents WHERE case_id=? ORDER BY doc_date DESC,id DESC",(r['case_id'],)).fetchall() if r else []
        if not r: return self.send_error(404)
        status_opts=''.join(f"<option value='{x}' {'selected' if r['status']==x else ''}>{lbl}</option>" for x,lbl in [('done','Wykonane'),('planned','Planowane'),('waiting','Oczekuje')])
        doc_opts='<option value="">— bez dokumentu —</option>'+''.join(f"<option value='{d['id']}' {'selected' if r['document_id']==d['id'] else ''}>{esc(d['title'])} · {fmt_date(d['doc_date'])}</option>" for d in docs)
        types=['Pozew / wniosek','Pismo strony','Zarządzenie','Postanowienie','Wyrok','Rozprawa / posiedzenie','Przesłuchanie','Opinia biegłego','Mediacja','Doręczenie','Środek zaskarżenia','Inna czynność']
        type_opts=''.join(f"<option {'selected' if r['event_type']==x else ''}>{x}</option>" for x in types)
        body=f"""<div class='topbar'><div><h1>Edytuj zdarzenie procesowe</h1><div class='sub'>Zmieniaj wyłącznie opis przebiegu postępowania.</div></div><a class='btn' href='/case/{r['case_id']}/history#process'>Wróć</a></div><div class='card'><form method='post' action='/process-event/{pid}/update' class='form-grid'><div><label>Data</label><input type='date' name='event_date' value='{esc(r['event_date'])}'></div><div><label>Rodzaj</label><select name='event_type'>{type_opts}</select></div><div class='full'><label>Co wydarzyło się procesowo? *</label><input name='title' value='{esc(r['title'])}' required></div><div class='full'><label>Krótki opis</label><textarea name='description'>{esc(r['description'])}</textarea></div><div><label>Sąd / organ</label><input name='court' value='{esc(r['court'])}'></div><div><label>Sygnatura</label><input name='signature' value='{esc(r['signature'])}'></div><div><label>Status</label><select name='status'>{status_opts}</select></div><div><label>Następny termin</label><input type='date' name='next_date' value='{esc(r['next_date'])}'></div><div class='full'><label>Powiązany dokument</label><select name='document_id'>{doc_opts}</select></div><div class='full'><button class='btn primary'>Zapisz</button></div></form></div>"""
        self.send_html(layout('Zdarzenie procesowe',body,'cases'))


    def process_event_update(self,pid,f):
        audit = self.rk_runtime.audit
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        describe_changes = self.rk_runtime.describe_changes
        a=self.current_author(f); title=(f.get('title') or '').strip()
        if not title: return self.process_event_edit(pid)
        status=f.get('status','done'); status=status if status in {'done','planned','waiting'} else 'done'
        try: doc_id=int(f.get('document_id') or 0) or None
        except ValueError: doc_id=None
        with db() as con:
            old=con.execute("SELECT * FROM process_events WHERE id=?",(pid,)).fetchone()
            if not old: return self.send_error(404)
            cid=old['case_id']
            if case_read_only(con,cid): return self.redirect(f'/case/{cid}/history#process')
            new={'event_date':f.get('event_date',''),'event_type':(f.get('event_type') or 'Inna czynność').strip(),'title':title,'description':(f.get('description') or '').strip(),'court':(f.get('court') or '').strip(),'signature':(f.get('signature') or '').strip(),'status':status,'next_date':f.get('next_date','')}
            details=describe_changes(old,new,{'event_date':'Data','event_type':'Rodzaj','title':'Zdarzenie','description':'Opis','court':'Sąd / organ','signature':'Sygnatura','status':'Status','next_date':'Następny termin'},compact_fields={'description'})
            con.execute("UPDATE process_events SET event_date=?,event_type=?,title=?,description=?,court=?,signature=?,status=?,document_id=?,next_date=?,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(new['event_date'],new['event_type'],title,new['description'],new['court'],new['signature'],status,doc_id,new['next_date'],a,pid))
            if details: audit(con,cid,'process_event',pid,'Zmieniono zdarzenie procesowe',details,a)
        self.redirect(f'/case/{cid}/history#process')


    def case_history_page(self,cid):
        audit_description_html = self.rk_runtime.audit_description_html
        audit_target_html = self.rk_runtime.audit_target_html
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        primary_signature_text = self.rk_runtime.primary_signature_text
        with db() as con:
            c=con.execute("SELECT * FROM cases WHERE id=?",(cid,)).fetchone()
            if not c: return self.send_error(404)
            process=con.execute("SELECT p.*,d.title document_title FROM process_events p LEFT JOIN documents d ON d.id=p.document_id WHERE p.case_id=? ORDER BY CASE WHEN p.event_date='' THEN 1 ELSE 0 END,p.event_date DESC,p.id DESC",(cid,)).fetchall()
            activity=con.execute("SELECT * FROM audit_log WHERE case_id=? ORDER BY id DESC LIMIT 200",(cid,)).fetchall()
            docs=con.execute("SELECT id,title,doc_date FROM documents WHERE case_id=? ORDER BY doc_date DESC,id DESC",(cid,)).fetchall()
            readonly=case_read_only(con,cid)
        sig=primary_signature_text(cid,c['signature'],c['internal_signature'])
        def status_label(st): return {'done':'Wykonane','planned':'Planowane','waiting':'Oczekuje'}.get(st,st)
        process_parts=[]
        for r in process:
            doc=f"<a class='linked-chip' href='/document/{r['document_id']}/open'>▤ {esc(r['document_title'] or 'Dokument')}</a>" if r['document_id'] else ''
            meta=' · '.join(x for x in [esc(r['event_type']),esc(r['court']),esc(r['signature'])] if x)
            next_html=f"<div class='process-next'>Następny termin: <b>{fmt_date(r['next_date'])}</b></div>" if r['next_date'] else ''
            desc_html=f"<p>{esc(r['description'])}</p>" if r['description'] else ''
            if readonly:
                actions=''
            else:
                toggle_label='↩ Cofnij wykonanie' if r['status']=='done' else '✓ Oznacz jako wykonane'
                actions=f"""<div class='process-actions'><form method='post' action='/process-event/{r['id']}/toggle'><button class='btn small'>{toggle_label}</button></form><a class='btn small' href='/process-event/{r['id']}/edit'>Edytuj</a><form method='post' action='/process-event/{r['id']}/delete' onsubmit="return confirm('Przenieść zdarzenie procesowe do Kosza?');"><button class='btn small danger'>Do kosza</button></form></div>"""
            process_parts.append(f"""<article class='process-entry status-{esc(r['status'])}'><div class='process-date'>{fmt_date(r['event_date'])}</div><div class='process-dot'></div><div class='process-content'><div class='process-entry-head'><h3>{esc(r['title'])}</h3><span class='state-chip {esc(r['status'])}'>{status_label(r['status'])}</span></div><div class='small muted'>{meta or 'Czynność procesowa'}</div>{desc_html}{doc}{next_html}<div class='author'>{esc(r['created_by'])} · {esc(str(r['created_at'])[:16])}</div>{actions}</div></article>""")
        process_html=''.join(process_parts) or "<div class='empty'><b>Brak wpisów w historii procesu.</b><div class='small'>Dodaj pierwsze zdarzenie, np. wniesienie pozwu, rozprawę albo postanowienie.</div></div>"
        # Historia sprawy pokazuje zdarzenia użytkowe, a Historia zmian — pełny audyt.
        work_prefixes=('Dodano','Utworzono','Zadanie','Element checklisty','Wykonano','Złożono','Wysłano','Doręczono','Przywrócono','Zarchiwizowano','Zastosowano','Przypisano','Cofnięto wykonanie')
        activity_work=[r for r in activity if any(str(r['action'] or '').startswith(prefix) for prefix in work_prefixes)]
        def feed(rows,empty):
            parts=[]
            for r in rows:
                target=audit_target_html(r)
                parts.append(f"<div class='history-feed-item'><div class='history-feed-dot'></div><div><div class='history-feed-title'>{esc(r['action'])}</div><div class='small muted'>{audit_description_html(r['description'])}</div>{target}<div class='author'>{esc(str(r['created_at'])[:16])} · {esc(r['author']) or '—'}</div></div></div>")
            return ''.join(parts) or f'<div class="empty">{esc(empty)}</div>'
        activity_html=feed(activity_work,'Brak czynności w historii sprawy.')
        changes_html=feed(activity,'Brak zapisanych zmian danych.')
        doc_opts='<option value="">— bez dokumentu —</option>'+''.join(f"<option value='{d['id']}'>{esc(d['title'])} · {fmt_date(d['doc_date'])}</option>" for d in docs)
        types=['Pozew / wniosek','Pismo strony','Zarządzenie','Postanowienie','Wyrok','Rozprawa / posiedzenie','Przesłuchanie','Opinia biegłego','Mediacja','Doręczenie','Środek zaskarżenia','Inna czynność']
        type_opts=''.join(f'<option>{esc(x)}</option>' for x in types)
        add_form='' if readonly else f"""<details class='card add-panel' id='new-process-event'><summary><span class='add-panel-plus'>＋</span><span><b>Dodaj zdarzenie procesowe</b><small>Wpisz wyłącznie to, co wydarzyło się w postępowaniu.</small></span></summary><div class='add-panel-body'><form method='post' action='/case/{cid}/process-event' class='form-grid'><div><label>Data</label><input type='date' name='event_date' value='{date.today().isoformat()}'></div><div><label>Rodzaj</label><select name='event_type'>{type_opts}</select></div><div class='full'><label>Co wydarzyło się procesowo? *</label><input name='title' required placeholder='np. Sąd wydał postanowienie o dopuszczeniu dowodu z opinii biegłego'></div><div><label>Status</label><select name='status'><option value='done'>Wykonane / wydarzyło się</option><option value='planned'>Planowane</option><option value='waiting'>Oczekuje</option></select></div><div><label>Następny termin</label><input type='date' name='next_date'></div><details class='advanced-fields full'><summary>Więcej informacji</summary><div class='form-grid'><div><label>Sąd / organ</label><input name='court' value='{esc(c['court'])}'></div><div><label>Sygnatura</label><input name='signature' value='{esc(c['signature'])}'></div><div class='full'><label>Krótki opis</label><textarea name='description'></textarea></div><div class='full'><label>Powiązany dokument</label><select name='document_id'>{doc_opts}</select></div></div></details><div class='full'><button class='btn primary'>Dodaj do historii procesu</button></div></form></div></details>"""
        body=f"""<div class='topbar'><div><div class='eyebrow'>HISTORIA SPRAWY</div><h1>{esc(sig if sig!='Bez sygnatury' else c['title'])}</h1><div class='sub'><b>{esc(c['subject']) or esc(c['title'])}</b> · {esc(c['client']) or 'bez wskazanego klienta'}</div></div><div><button class='btn primary' type='button' data-open-details='new-process-event'>+ Zdarzenie procesowe</button> <a class='btn' href='/case/{cid}'>Wróć do sprawy</a></div></div><nav class='history-tabs'><a href='#process'>Historia procesu</a><a href='#activity'>Historia sprawy</a><a href='#changes'>Historia zmian</a></nav><section id='process' class='history-section'><div class='section-head'><div><h2>Historia procesu</h2><div class='small muted'>Tylko to, co wydarzyło się procesowo przed sądem lub organem.</div></div></div><div class='process-timeline'>{process_html}</div></section>{add_form}<section id='activity' class='history-section'><div class='section-head'><div><h2>Historia sprawy</h2><div class='small muted'>Praca kancelarii: dokumenty, zadania, notatki, pisma i wykonane czynności.</div></div></div><div class='history-feed'>{activity_html}</div></section><section id='changes' class='history-section'><div class='section-head'><div><h2>Historia zmian danych</h2><div class='small muted'>Pełny dziennik: kto, kiedy i co zmienił.</div></div><a class='btn small' href='/history?case_id={cid}'>Otwórz pełny dziennik</a></div><div class='history-feed'>{changes_html}</div></section>"""
        self.send_html(layout('Historia sprawy',body,'cases'))


    def cases(self, qs, closed_only=False):
        STATUS_LABELS = self.rk_runtime.STATUS_LABELS
        badge = self.rk_runtime.badge
        category_chips = self.rk_runtime.category_chips
        category_map = self.rk_runtime.category_map
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        internal_signature_text = self.rk_runtime.internal_signature_text
        layout = self.rk_runtime.layout
        load_external_signature_map = self.rk_runtime.load_external_signature_map
        primary_signature_fast = self.rk_runtime.primary_signature_fast
        q=(qs.get('q') or [''])[0].strip()
        status=(qs.get('status') or [''])[0]
        tag=(qs.get('tag') or [''])[0].strip()
        try: category_filter=int((qs.get('category_id') or ['0'])[0] or 0)
        except ValueError: category_filter=0
        category_filter=max(category_filter,0)
        mine=(qs.get('mine') or [''])[0]=='1'
        focus=(qs.get('focus') or [''])[0].strip().lower()
        if focus not in {'','waiting','no-next','7d'}: focus=''
        view=(qs.get('view') or ['compact'])[0].strip().lower()
        if view not in ('compact','detailed'): view='compact'
        u=current_request_user(); uid=u['id'] if u else 0
        base_path='/cases/closed' if closed_only else '/cases'
        active_key='closed_cases' if closed_only else ('my_cases' if mine else 'cases')
        sql="""SELECT DISTINCT c.*,u.author_name lead_name,u.function lead_function,
               CASE WHEN p.user_id IS NULL THEN 0 ELSE 1 END pinned
               FROM cases c LEFT JOIN users u ON u.id=c.lead_user_id
               LEFT JOIN user_case_pins p ON p.case_id=c.id AND p.user_id=? WHERE 1=1"""
        params=[uid]
        if closed_only:
            sql += " AND c.status='closed'"; status='closed'
        else:
            sql += " AND c.status<>'closed'"
        if mine:
            sql += " AND c.lead_user_id=?"; params.append(uid)
        if q:
            like=f"%{q}%"
            sql += " AND (c.signature LIKE ? OR c.internal_signature LIKE ? OR c.client LIKE ? OR c.title LIKE ? OR c.subject LIKE ? OR c.court LIKE ? OR c.category LIKE ? OR c.next_step LIKE ? OR c.waiting_for LIKE ? OR u.author_name LIKE ? OR EXISTS (SELECT 1 FROM case_tags ct JOIN tags tg ON tg.id=ct.tag_id WHERE ct.case_id=c.id AND tg.name LIKE ?) OR EXISTS (SELECT 1 FROM case_external_signatures es WHERE es.case_id=c.id AND (es.label LIKE ? OR es.signature LIKE ?)))"
            params += [like]*13
        if status and not closed_only:
            sql += " AND c.status=?"; params.append(status)
        if tag:
            sql += " AND EXISTS (SELECT 1 FROM case_tags ct JOIN tags tg ON tg.id=ct.tag_id WHERE ct.case_id=c.id AND tg.name=? COLLATE NOCASE)"; params.append(tag)
        if category_filter:
            sql += " AND EXISTS (SELECT 1 FROM case_category_assignments cc WHERE cc.case_id=c.id AND cc.category_id=?)"
            params.append(category_filter)
        if focus=='waiting': sql += " AND c.waiting_for<>''"
        elif focus=='no-next': sql += " AND (c.next_step='' OR c.next_date='')"
        elif focus=='7d':
            today=date.today().isoformat(); week_end=(date.today()+timedelta(days=7)).isoformat()
            sql += " AND c.next_date<>'' AND c.next_date BETWEEN ? AND ?"; params.extend([today,week_end])
        sql += " ORDER BY pinned DESC, CASE c.status WHEN 'todo' THEN 0 WHEN 'active' THEN 1 WHEN 'waiting' THEN 2 WHEN 'suspended' THEN 3 ELSE 4 END, c.next_date='' ASC, c.next_date, c.title"
        with db() as con:
            rows=con.execute(sql,params).fetchall()
            category_by_case=category_map(con,[r["id"] for r in rows])
            all_categories=con.execute("SELECT id,name FROM case_category_catalog ORDER BY name COLLATE NOCASE").fetchall()
            sig_map=load_external_signature_map(con,[r['id'] for r in rows if not (r['signature'] or '').strip()])
            tag_map={}
            row_ids={r['id'] for r in rows}
            for r in con.execute("SELECT ct.case_id,t.name FROM case_tags ct JOIN tags t ON t.id=ct.tag_id ORDER BY t.name"):
                if r['case_id'] in row_ids:
                    tag_map.setdefault(r['case_id'],[]).append(r['name'])
        def categories_for(cid):return category_chips(category_by_case.get(cid,[]))
        def tags_for(cid,limit=3):
            tags=tag_map.get(cid,[]); visible=tags[:limit]; rest=tags[limit:]
            extra='&mine=1' if mine else ''
            html_tags=''.join(f"<a class='tag' href='{base_path}?tag={quote(t)}&view={view}{extra}'>{esc(t)}</a>" for t in visible)
            if rest:
                rest_html=''.join(f"<a class='tag' href='{base_path}?tag={quote(t)}&view={view}{extra}'>{esc(t)}</a>" for t in rest)
                html_tags += f"<details class='tag-more'><summary>+{len(rest)}</summary><div class='tag-more-panel'>{rest_html}</div></details>"
            return html_tags
        common=[]
        if q: common.append('q='+quote(q))
        if status and not closed_only: common.append('status='+quote(status))
        if tag: common.append('tag='+quote(tag))
        if category_filter: common.append('category_id='+str(category_filter))
        if mine: common.append('mine=1')
        if focus: common.append('focus='+quote(focus))
        def view_url(which): return base_path+'?'+'&'.join(common+['view='+which])
        clear_url=base_path+'?view='+view+('&mine=1' if mine else '')
        tag_clear=clear_url
        if view=='compact':
            cards=[]
            for r in rows:
                primary=primary_signature_fast(r['id'],r['signature'],sig_map)
                internal=f"<span class='case-internal'>{esc(internal_signature_text(r['internal_signature']))}</span>"
                client=f"<div class='case-client'>Klient: <b>{esc(r['client'])}</b></div>" if r['client'] else ''
                lead=''
                if r['lead_name']:
                    ld=r['lead_name']+((' — '+r['lead_function']) if r['lead_function'] else '')
                    lead=f"<span class='lead-chip'>Prowadzący: {esc(ld)}</span>"
                waiting=f"<span class='waiting-chip'>Czekamy na: {esc(r['waiting_for'])}</span>" if r['waiting_for'] else ''
                nxt=esc(r['next_step']) or '<span class="muted">Brak wskazanej następnej czynności</span>'
                dt=fmt_date(r['next_date']); dt='Bez terminu' if dt=='—' else dt
                pin='★' if r['pinned'] else '☆'; pincls='on' if r['pinned'] else ''
                archive_actions=(f"<div class='case-archive-actions'><a class='btn small' href='/case/{r['id']}/edit'>Edytuj</a><form method='post' action='/case/{r['id']}/reopen' style='display:inline' onsubmit=\"return confirm('Przywrócić tę sprawę do aktywnych?');\"><button class='btn small primary'>Przywróć</button></form><a class='btn small danger' href='/case/{r['id']}/delete'>Usuń</a></div>" if closed_only else '')
                cards.append(f"""<div class='case-compact-card'>
                  <div class='case-card-top'><div><a class='case-signature' href='/case/{r['id']}'>{esc(primary)}</a>{internal}</div><div class='case-control-bar'><form method='post' action='/case/{r['id']}/pin'><button class='pin-btn {pincls}' title='Przypnij / odepnij'>{pin}</button></form>{badge(r['status'])}</div></div>
                  <a class='case-card-title' href='/case/{r['id']}'>{esc(r['title'])}</a>{client}<div>{lead} {waiting}</div>
                  <div class='case-action'><span class='case-date'>{dt}</span><span class='case-arrow'>→</span><span class='case-next clamp-2' title='{esc(r['next_step'])}'>{nxt}</span></div>
                  <div class='case-footer'><div class='case-tags'>{categories_for(r['id'])} {tags_for(r['id'])}</div><a class='btn small open-arrow' href='/case/{r['id']}' title='Otwórz sprawę'>›</a></div>{archive_actions}
                </div>""")
            list_html='<div class="case-list">'+''.join(cards)+'</div>' if cards else '<div class="empty">Brak spraw.</div>'
        else:
            trs=[]
            for r in rows:
                primary=primary_signature_fast(r['id'],r['signature'],sig_map)
                meta=[]
                if r['client']: meta.append('Klient: '+esc(r['client']))
                if r['lead_name']: meta.append('Prowadzący: '+esc(r['lead_name']))
                if r['waiting_for']: meta.append('Czekamy na: '+esc(r['waiting_for']))
                if r['subject']: meta.append(esc(r['subject']))
                pin='★' if r['pinned'] else '☆'; pincls='on' if r['pinned'] else ''
                row_actions=(f"<a class='btn small' href='/case/{r['id']}/edit'>Edytuj</a> <form method='post' action='/case/{r['id']}/reopen' style='display:inline' onsubmit=\"return confirm('Przywrócić tę sprawę do aktywnych?');\"><button class='btn small primary'>Przywróć</button></form> <a class='btn small danger' href='/case/{r['id']}/delete'>Usuń</a>" if closed_only else f"<a class='btn small open-arrow' href='/case/{r['id']}'>›</a>")
                trs.append(f"<tr><td><form method='post' action='/case/{r['id']}/pin' style='display:inline'><button class='pin-btn {pincls}'>{pin}</button></form><a class='case-link' href='/case/{r['id']}'>{esc(primary)}</a><div class='small muted'>{esc(internal_signature_text(r['internal_signature']))}</div></td><td class='case-title-cell'><a class='case-link' href='/case/{r['id']}'>{esc(r['title'])}</a><div class='small muted'>{' · '.join(meta)}</div><div class='case-tags' style='margin-top:5px'>{categories_for(r['id'])} {tags_for(r['id'])}</div></td><td>{badge(r['status'])}</td><td>{fmt_date(r['next_date'])}</td><td class='next-cell'><div class='clamp-2'>{esc(r['next_step']) or '—'}</div></td><td>{row_actions}</td></tr>")
            list_html=f"<div class='card' style='padding:8px 14px'><table class='case-table'><tr><th>Sygnatura</th><th>Sprawa</th><th>Status</th><th>Termin</th><th>Następny krok</th><th></th></tr>{''.join(trs) or '<tr><td colspan=6>Brak spraw.</td></tr>'}</table></div>"
        active_statuses={k:v for k,v in STATUS_LABELS.items() if k!='closed'}
        opts=''.join(f"<option value='{k}' {'selected' if status==k else ''}>{v}</option>" for k,v in active_statuses.items())
        tag_note=f"<div class='notice'>Filtr tagu: <b>{esc(tag)}</b> · <a href='{tag_clear}'>pokaż wszystkie sprawy</a></div>" if tag else ''
        if closed_only: page_title='Sprawy zakończone'; page_sub=f'{len(rows)} zakończonych spraw · archiwum'
        elif mine: page_title='Moje sprawy'; page_sub=f'{len(rows)} spraw prowadzonych przez Ciebie'
        else: page_title='Sprawy'; page_sub=f"{len(rows)} aktywnych spraw · widok {'kompaktowy' if view=='compact' else 'szczegółowy'}"
        status_filter='' if closed_only else f"<div><label>Status</label><select name='status'><option value=''>Wszystkie aktywne</option>{opts}</select></div>"
        mine_hidden="<input type='hidden' name='mine' value='1'>" if mine else ''
        category_filter_control=("<div><label>Kategoria sprawy</label><select name='category_id'>"
            +"<option value=''>Wszystkie kategorie</option>"
            +''.join(f"<option value='{r['id']}' {'selected' if category_filter==r['id'] else ''}>{esc(r['name'])}</option>" for r in all_categories)
            +"</select></div>")
        extra_action=("<a class='btn' href='/cases'>← Aktywne sprawy</a>" if closed_only else ("<a class='btn' href='/cases'>Wszystkie sprawy</a>" if mine else "<a class='btn' href='/cases?mine=1'>Moje sprawy</a> <a class='btn' href='/cases/closed'>Sprawy zakończone</a>"))
        new_button='' if closed_only else '<a class="btn primary" href="/case/new">+ Nowa sprawa</a>'
        extra_action += ' <a class="btn" href="/case-categories">Kategorie spraw</a>'
        save_view=self._save_view_form(self.path)
        focus_bar=''
        if not closed_only:
            suffix='&mine=1' if mine else ''
            def focus_link(key,label):
                active='primary' if focus==key else ''
                return f"<a class='btn small {active}' href='/cases?view={view}{suffix}{('&focus='+key) if key else ''}'>{label}</a>"
            focus_bar="<div class='quick-filter-bar'><span class='small muted'>Szybkie widoki:</span> "+''.join([focus_link('','Wszystkie'),focus_link('7d','Następne 7 dni'),focus_link('waiting','Czekamy na'),focus_link('no-next','Brak następnego ruchu')])+"</div>"
        body=f"""<div class='topbar'><div><h1>{page_title}</h1><div class='sub'>{page_sub}</div></div><div>{extra_action} {new_button}</div></div>{tag_note}{focus_bar}
        <details class='card filter-panel'><summary>Filtry spraw</summary><form class='form-grid' method='get' style='margin-top:12px'>{mine_hidden}<input type='hidden' name='view' value='{view}'>{f"<input type='hidden' name='focus' value='{esc(focus)}'>" if focus else ''}<div><label>Szukaj</label><input name='q' value='{esc(q)}' placeholder='Sygnatura, klient, prowadzący, oczekiwanie, tag…'></div>{status_filter}{category_filter_control}<div class='full'><button class='btn'>Filtruj</button> <a class='btn' href='{clear_url}'>Wyczyść</a> <a class='btn' href='/tags'>Tagi</a></div></form></details><br>
        <div class='cases-toolbar'><div class='small muted'>⭐ oznacza sprawę przypiętą do Twojego konta.</div><div class='view-switch'><a class='view-tab {'active' if view=='compact' else ''}' href='{view_url('compact')}'>Kompaktowy</a><a class='view-tab {'active' if view=='detailed' else ''}' href='{view_url('detailed')}'>Szczegółowy</a></div></div>{save_view}{list_html}"""
        self.send_html(layout(page_title,body,active_key))


    def case_new(self):
        STATUS_LABELS = self.rk_runtime.STATUS_LABELS
        category_form = self.rk_runtime.category_form
        db = self.rk_runtime.db
        entity_display = self.rk_runtime.entity_display
        layout = self.rk_runtime.layout
        user_display_name = self.rk_runtime.user_display_name
        opts=''.join(f"<option value='{k}'>{v}</option>" for k,v in STATUS_LABELS.items())
        with db() as con:
            users=con.execute("SELECT id,author_name,function FROM users WHERE is_active=1 ORDER BY author_name").fetchall()
            entities=con.execute("SELECT id,display_name,pesel,nip,krs FROM entities ORDER BY display_name COLLATE NOCASE").fetchall()
            category_field=category_form(con)
        lead_opts='<option value="">— nie przypisano —</option>'+''.join(f"<option value='{u['id']}'>{esc(user_display_name(u))}</option>" for u in users)
        entity_opts='<option value="">— wybierz z kartoteki —</option>'+''.join(f"<option value='{e['id']}'>{esc(entity_display(e))}{' · PESEL '+esc(e['pesel']) if e['pesel'] else ''}{' · NIP '+esc(e['nip']) if e['nip'] else ''}</option>" for e in entities)
        body=f"""<div class='topbar'><div><h1>Nowa sprawa</h1><div class='sub'>Na początek wystarczą podstawowe informacje. Resztę możesz uzupełnić później.</div></div><div><a class='btn' href='/case/import'>Importuj sprawę</a></div></div>
        <div class='card friendly-form'><form method='post' action='/case/create' class='form-grid'>
        <div class='full'><label>Nazwa sprawy * <span class='help-dot' title='Krótka nazwa robocza, np. sprawa o zapłatę'>?</span></label><input name='title' required autofocus placeholder='np. Spółka A przeciwko Spółce B'></div>
        <div class='full important-field'><label>Czego dotyczy sprawa? / Przedmiot * <span class='help-dot' title='Jedno krótkie zdanie, po którym każdy od razu rozumie sprawę.'>?</span></label><input name='subject' required placeholder='np. zapłata wynikająca z umowy'><div class='small muted'>To zdanie będzie widoczne na liście i w nagłówku sprawy.</div></div>
        <div><label>Klient — kartoteka</label><select name='client_entity_id'>{entity_opts}</select></div><div><label>Klient — wpis tekstowy</label><input name='client' placeholder='np. Klient A'></div>
        <div class='full'><label>Co trzeba zrobić dalej?</label><input name='next_step' placeholder='np. przygotować odpowiedź na pozew'></div><div><label>Termin następnej czynności</label><input type='date' name='next_date'></div><div><label>Status</label><select name='status'>{opts}</select></div>
        {category_field}<details class='advanced-fields full'><summary>Więcej informacji — sygnatury, sąd, prowadzący, druga strona…</summary><div class='form-grid'>
        <div><label>Sygnatura sądowa</label><input name='signature'></div><div><label>Sygnatura wewnętrzna</label><input name='internal_signature' placeholder='np. RK/2026/001'></div>
        <div><label>Przeciwnik / druga strona — kartoteka</label><select name='opponent_entity_id'>{entity_opts}</select></div><div><label>Prowadzący sprawę</label><select name='lead_user_id'>{lead_opts}</select></div>
        <div class='full'><label>Czekamy na / powód oczekiwania</label><input name='waiting_for' placeholder='np. sąd, klient, przeciwnik, urząd'></div>
        <div><label>Sąd / organ</label><input name='court'></div><div><label>Wydział</label><input name='department'></div><input type='hidden' name='category' value=''>
        <div class='full'><label>Tagi</label><input name='tags' placeholder='np. pilne, do analizy, termin'><div class='small muted'>Oddzielaj przecinkiem lub średnikiem.</div></div>
        <div class='full'><label>Notatki</label><textarea name='notes'></textarea></div></div></details>
        <div class='full form-actions'><button class='btn primary'>Utwórz sprawę</button> <a class='btn' href='/cases'>Anuluj</a></div></form></div>"""
        self.send_html(layout('Nowa sprawa',body,'cases'))


    def case_create(self, f):
        STATUS_LABELS = self.rk_runtime.STATUS_LABELS
        audit = self.rk_runtime.audit
        check_case_form = self.rk_runtime.check_case_form
        conflict_rows = self.rk_runtime.conflict_rows
        db = self.rk_runtime.db
        entity_display = self.rk_runtime.entity_display
        layout = self.rk_runtime.layout
        primary_signature_text = self.rk_runtime.primary_signature_text
        save_categories = self.rk_runtime.save_categories
        set_case_tags = self.rk_runtime.set_case_tags
        try:
            check_case_form(f, STATUS_LABELS, new=True)
        except ValueError as exc:
            return self.send_html(layout('Sprawdź dane sprawy',
                f'<div class="card friendly-error"><h1>Nie zapisano sprawy</h1><p>{esc(str(exc))}</p>'
                '<p>Wróć do formularza i popraw dane.</p><a class="btn" href="/case/new">Wróć</a></div>',
                'cases'),400)
        if not f.get('title','').strip() or not f.get('subject','').strip(): return self.redirect('/case/new')
        try: client_eid=int(f.get('client_entity_id','') or 0) or None
        except ValueError: client_eid=None
        try: opponent_eid=int(f.get('opponent_entity_id','') or 0) or None
        except ValueError: opponent_eid=None
        if client_eid and opponent_eid and client_eid==opponent_eid:
            return self.send_html(layout('Konflikt',"<div class='conflict-box'><h1>Ta sama osoba nie może być jednocześnie klientem i przeciwnikiem</h1><a class='btn' href='/case/new'>Wróć</a></div>",'cases'),400)
        conflicts=[]
        with db() as con:
            if client_eid:
                e=con.execute('SELECT * FROM entities WHERE id=?',(client_eid,)).fetchone()
                if e:
                    for x in conflict_rows(con,client_eid,'Klient'): conflicts.append((entity_display(e),'Klient',x))
            if opponent_eid:
                e=con.execute('SELECT * FROM entities WHERE id=?',(opponent_eid,)).fetchone()
                if e:
                    for x in conflict_rows(con,opponent_eid,'Przeciwnik'): conflicts.append((entity_display(e),'Przeciwnik',x))
        if conflicts and not f.get('_confirm_conflict'):
            rows=''.join(f"<li><b>{esc(name)}</b> jako {esc(intended)} — występuje w sprawie <a href='/case/{r['case_id']}'>{esc(primary_signature_text(r['case_id'],r['signature'],r['internal_signature']))}</a> ({esc(r['title'])}) jako <b>{esc(r['role'])}</b></li>" for name,intended,r in conflicts)
            hidden=''.join(f"<input type='hidden' name='{esc(k)}' value='{esc(v)}'>" for k,v in f.items() if k!='_confirm_conflict')+"<input type='hidden' name='_confirm_conflict' value='1'>"
            body=f"""<div class='conflict-box'><h1>⚠ Możliwy konflikt interesów</h1><p>Program znalazł wcześniejsze występowanie podmiotów po przeciwnej stronie:</p><ul>{rows}</ul><p class='small'>To jest ostrzeżenie pomocnicze — ostateczna ocena konfliktu należy do kancelarii.</p><form method='post' action='/case/create'>{hidden}<button class='btn danger'>Potwierdzam — utwórz mimo ostrzeżenia</button> <a class='btn' href='/case/new'>Anuluj</a></form></div>"""
            return self.send_html(layout('Kontrola konfliktu interesów',body,'cases'))
        keys=['signature','internal_signature','client','title','court','department','category','subject','status','waiting_for','next_step','next_date','notes']
        author=self.current_author(f)
        try: lead=int(f.get('lead_user_id','') or 0) or None
        except ValueError: lead=None
        vals=[f.get(k,'').strip() for k in keys]
        with db() as con:
            if client_eid:
                e=con.execute('SELECT * FROM entities WHERE id=?',(client_eid,)).fetchone()
                if e: vals[2]=entity_display(e)
            cur=con.execute("INSERT INTO cases(signature,internal_signature,client,title,court,department,category,subject,status,waiting_for,next_step,next_date,notes,lead_user_id,created_by,updated_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",tuple(vals)+(lead,author,author))
            cid=cur.lastrowid
            set_case_tags(con,cid,f.get('tags',''))
            save_categories(con,cid,f)
            if client_eid: con.execute("INSERT INTO case_entities(case_id,entity_id,role,created_by,updated_by) VALUES(?,?, 'Klient',?,?)",(cid,client_eid,author,author))
            if opponent_eid: con.execute("INSERT INTO case_entities(case_id,entity_id,role,created_by,updated_by) VALUES(?,?, 'Przeciwnik',?,?)",(cid,opponent_eid,author,author))
            # Automatycznie zastosuj pierwszy szablon pasujący dokładnie do kategorii.
            category=f.get('category','').strip()
            if category:
                t=con.execute("SELECT id FROM checklist_templates WHERE category=? COLLATE NOCASE ORDER BY id LIMIT 1",(category,)).fetchone()
                if t:
                    for i,r in enumerate(con.execute('SELECT * FROM checklist_template_items WHERE template_id=? ORDER BY sort_order,id',(t['id'],)).fetchall()):
                        con.execute('INSERT INTO case_checklist_items(case_id,label,sort_order,template_id,created_by,updated_by) VALUES(?,?,?,?,?,?)',(cid,r['label'],i,t['id'],author,author))
            audit(con,cid,'case',cid,'Utworzono sprawę',f.get('title','').strip(),author)
        self.redirect(f'/case/{cid}')


    def _smart_label_map(self, con, cid):
        out = {}
        for r in con.execute("SELECT id,title FROM documents WHERE case_id=? ORDER BY id", (cid,)).fetchall():
            out[("document", r['id'])] = f"Dokument: {r['title']}"
        for r in con.execute("SELECT id,title FROM tasks WHERE case_id=? ORDER BY id", (cid,)).fetchall():
            out[("task", r['id'])] = f"Zadanie: {r['title']}"
        for r in con.execute("SELECT id,title FROM process_events WHERE case_id=? ORDER BY id", (cid,)).fetchall():
            out[("process_event", r['id'])] = f"Proces: {r['title']}"
        for r in con.execute("SELECT id,title FROM events WHERE case_id=? ORDER BY id", (cid,)).fetchall():
            out[("event", r['id'])] = f"Czynność: {r['title']}"
        for r in con.execute("SELECT id,title FROM alerts WHERE case_id=? ORDER BY id", (cid,)).fetchall():
            out[("alert", r['id'])] = f"Alert: {r['title']}"
        return out


    def case_strategy_update(self, cid, f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        describe_changes = self.rk_runtime.describe_changes
        fields = (
            'main_goal','minimum_variant','opponent_position','our_arguments',
            'opponent_arguments','response_arguments','risks','hearing_plan',
            'motions_to_make','witness_questions','settlement_position','watchouts',
        )
        values = [(f.get(name) or '').strip() for name in fields]
        author = self.current_author(f)
        with db() as con:
            if not con.execute('SELECT 1 FROM cases WHERE id=?',(cid,)).fetchone():
                return self.send_error(404)
            old = con.execute('SELECT * FROM case_strategy WHERE case_id=?',(cid,)).fetchone()
            con.execute(
                f"""INSERT INTO case_strategy(case_id,{','.join(fields)},updated_by,updated_at)
                    VALUES(?,{','.join('?' for _ in fields)},?,CURRENT_TIMESTAMP)
                    ON CONFLICT(case_id) DO UPDATE SET
                    {','.join(name+'=excluded.'+name for name in fields)},updated_by=excluded.updated_by,updated_at=CURRENT_TIMESTAMP""",
                (cid,*values,author),
            )
            changed = describe_changes(old,dict(zip(fields,values)),{
                'main_goal':'Cel główny','minimum_variant':'Wariant minimum','opponent_position':'Stanowisko przeciwnika',
                'our_arguments':'Nasze argumenty','opponent_arguments':'Argumenty przeciwnika','response_arguments':'Odpowiedź',
                'risks':'Ryzyka','hearing_plan':'Plan rozprawy','motions_to_make':'Wnioski do zgłoszenia',
                'witness_questions':'Pytania do świadków','settlement_position':'Stanowisko ugodowe','watchouts':'Czego pilnować',
            },compact_fields=set(fields)) if old else 'Utworzono strategię sprawy'
            audit(con,cid,'case_strategy',cid,'Zapisano strategię sprawy',changed,author)
        self._rk_autosave_committed=True
        self.redirect(self._case_tab_url(cid,'strategy'))


    def case_assertion_add(self, cid, f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        statement = (f.get('statement') or '').strip()
        if not statement:
            return self.redirect(self._case_tab_url(cid,'evidence'))
        side = (f.get('side') or 'nasze').strip()
        status = (f.get('status') or 'do udowodnienia').strip()
        author = self.current_author(f)
        with db() as con:
            cur=con.execute("""INSERT INTO case_assertions(case_id,statement,side,status,legal_significance,notes,sort_order,created_by,updated_by)
                               VALUES(?,?,?,?,?,?,?,?,?)""",
                            (cid,statement,side,status,(f.get('legal_significance') or '').strip(),
                             (f.get('notes') or '').strip(),int(f.get('sort_order') or 0),author,author))
            audit(con,cid,'assertion',cur.lastrowid,'Dodano twierdzenie',statement,author)
        self.redirect(self._case_tab_url(cid,'evidence'))


    def case_assertion_update(self, assertion_id, f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        describe_changes = self.rk_runtime.describe_changes
        author=self.current_author(f)
        with db() as con:
            old=con.execute('SELECT * FROM case_assertions WHERE id=?',(assertion_id,)).fetchone()
            if not old: return self.send_error(404)
            new={'statement':(f.get('statement') or '').strip(),'side':(f.get('side') or 'nasze').strip(),
                 'status':(f.get('status') or 'do udowodnienia').strip(),
                 'legal_significance':(f.get('legal_significance') or '').strip(),'notes':(f.get('notes') or '').strip()}
            con.execute("""UPDATE case_assertions SET statement=?,side=?,status=?,legal_significance=?,notes=?,updated_by=?,updated_at=CURRENT_TIMESTAMP
                           WHERE id=?""",(*new.values(),author,assertion_id))
            details=describe_changes(old,new,{'statement':'Twierdzenie','side':'Strona','status':'Status','legal_significance':'Znaczenie prawne','notes':'Notatki'},compact_fields={'statement','legal_significance','notes'})
            if details: audit(con,old['case_id'],'assertion',assertion_id,'Zmieniono twierdzenie',details,author)
            cid=old['case_id']
        self.redirect(self._case_tab_url(cid,'evidence'))


    def case_assertion_delete(self, assertion_id, f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        author=self.current_author(f)
        with db() as con:
            row=con.execute('SELECT * FROM case_assertions WHERE id=?',(assertion_id,)).fetchone()
            if not row: return self.send_error(404)
            con.execute('UPDATE case_assertions SET is_archived=1,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(author,assertion_id))
            audit(con,row['case_id'],'assertion',assertion_id,'Zarchiwizowano twierdzenie',row['statement'],author)
            cid=row['case_id']
        self.redirect(self._case_tab_url(cid,'evidence'))


    def case_evidence_add(self, assertion_id, f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        title=(f.get('title') or '').strip()
        if not title: return self.send_error(400,'Dowód wymaga nazwy.')
        author=self.current_author(f)
        try: document_id=int(f.get('document_id') or 0) or None
        except ValueError: document_id=None
        with db() as con:
            assertion=con.execute('SELECT * FROM case_assertions WHERE id=? AND is_archived=0',(assertion_id,)).fetchone()
            if not assertion: return self.send_error(404)
            if document_id and not con.execute('SELECT 1 FROM documents WHERE id=? AND case_id=?',(document_id,assertion['case_id'])).fetchone():
                document_id=None
            cur=con.execute("""INSERT INTO case_evidence(assertion_id,evidence_type,title,status,document_id,source_reference,notes,created_by)
                               VALUES(?,?,?,?,?,?,?,?)""",
                            (assertion_id,(f.get('evidence_type') or 'Dokument').strip(),title,
                             (f.get('status') or 'do przeprowadzenia').strip(),document_id,
                             (f.get('source_reference') or '').strip(),(f.get('notes') or '').strip(),author))
            audit(con,assertion['case_id'],'evidence',cur.lastrowid,'Dodano dowód',title,author)
            cid=assertion['case_id']
        self.redirect(self._case_tab_url(cid,'evidence'))


    def case_evidence_delete(self, evidence_id, f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        author=self.current_author(f)
        with db() as con:
            row=con.execute("""SELECT e.*,a.case_id FROM case_evidence e JOIN case_assertions a ON a.id=e.assertion_id WHERE e.id=?""",(evidence_id,)).fetchone()
            if not row: return self.send_error(404)
            con.execute('UPDATE case_evidence SET is_archived=1 WHERE id=?',(evidence_id,))
            audit(con,row['case_id'],'evidence',evidence_id,'Zarchiwizowano dowód',row['title'],author)
            cid=row['case_id']
        self.redirect(self._case_tab_url(cid,'evidence'))


    def case_claim_add(self, cid, f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        new=self._claim_values(f)
        if not new['title']: return self.redirect(self._case_tab_url(cid,'finances'))
        author=self.current_author(f)
        with db() as con:
            cols=list(new)
            cur=con.execute(f"INSERT INTO case_claims(case_id,{','.join(cols)},created_by,updated_by) VALUES(?,{','.join('?' for _ in cols)},?,?)",(cid,*[new[x] for x in cols],author,author))
            audit(con,cid,'claim',cur.lastrowid,'Dodano pozycję roszczenia',new['title'],author)
        self.redirect(self._case_tab_url(cid,'finances'))


    def case_claim_update(self, claim_id, f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        new=self._claim_values(f); author=self.current_author(f)
        with db() as con:
            old=con.execute('SELECT * FROM case_claims WHERE id=?',(claim_id,)).fetchone()
            if not old: return self.send_error(404)
            cols=list(new)
            con.execute(f"UPDATE case_claims SET {','.join(x+'=?' for x in cols)},updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(*[new[x] for x in cols],author,claim_id))
            audit(con,old['case_id'],'claim',claim_id,'Zmieniono pozycję roszczenia',new['title'],author)
            cid=old['case_id']
        self.redirect(self._case_tab_url(cid,'finances'))


    def case_claim_delete(self, claim_id, f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        author=self.current_author(f)
        with db() as con:
            row=con.execute('SELECT * FROM case_claims WHERE id=?',(claim_id,)).fetchone()
            if not row: return self.send_error(404)
            con.execute("UPDATE case_claims SET status='archiwalne',updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(author,claim_id))
            audit(con,row['case_id'],'claim',claim_id,'Zarchiwizowano pozycję roszczenia',row['title'],author)
            cid=row['case_id']
        self.redirect(self._case_tab_url(cid,'finances'))


    def case_view(self, cid, qs=None):
        qs = qs or {}
        mode = (qs.get('mode') or ['simple'])[0].strip().lower()
        if mode == 'advanced':
            return self.case_view_advanced(cid)
        if mode == 'legacy':
            return self.case_view_simple(cid, qs)
        return self.case_workspace(cid, qs)


    def case_workspace(self, cid, qs=None):
        """Zakładkowy warsztat sprawy: jeden nagłówek, jeden kontekst pracy naraz."""
        DOC_STATUSES = self.rk_runtime.DOC_STATUSES
        DOC_TYPES = self.rk_runtime.DOC_TYPES
        RELATION_TYPES = self.rk_runtime.RELATION_TYPES
        STATUS_LABELS = self.rk_runtime.STATUS_LABELS
        appointments_table = self.rk_runtime.appointments_table
        archived_appointments_html = self.rk_runtime.archived_appointments_html
        assignee_html = self.rk_runtime.assignee_html
        badge = self.rk_runtime.badge
        build_unified_timeline = self.rk_runtime.build_unified_timeline
        case_deadline_rows = self.rk_runtime.case_deadline_rows
        case_document_rows = self.rk_runtime.case_document_rows
        case_read_only = self.rk_runtime.case_read_only
        category_chips = self.rk_runtime.category_chips
        category_map = self.rk_runtime.category_map
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        dependency_blocking_counts = self.rk_runtime.dependency_blocking_counts
        derive_case_auto_tags = self.rk_runtime.derive_case_auto_tags
        display_case_signature = self.rk_runtime.display_case_signature
        generate_case_summary = self.rk_runtime.generate_case_summary
        layout = self.rk_runtime.layout
        row_get = self.rk_runtime.row_get
        task_assignees_map = self.rk_runtime.task_assignees_map
        user_display_name = self.rk_runtime.user_display_name
        qs = qs or {}
        valid_tabs = ('dashboard','history','documents','tasks','deadlines','evidence','strategy','hearing','finances','billing','people','relations','notes')
        user = current_request_user(); uid = user['id'] if user else None
        requested = (qs.get('tab') or [''])[0].strip().lower()
        with db() as con:
            c=con.execute('SELECT * FROM cases WHERE id=?',(cid,)).fetchone()
            if not c: return self.send_error(404)
            if uid:
                con.execute("""INSERT INTO user_case_recent(user_id,case_id,opened_at) VALUES(?,?,CURRENT_TIMESTAMP)
                               ON CONFLICT(user_id,case_id) DO UPDATE SET opened_at=CURRENT_TIMESTAMP""",(uid,cid))
            if requested in valid_tabs:
                tab=requested
                if uid:
                    con.execute("""INSERT INTO user_case_view_preferences(user_id,case_id,last_tab,updated_at)
                                   VALUES(?,?,?,CURRENT_TIMESTAMP)
                                   ON CONFLICT(user_id,case_id) DO UPDATE SET last_tab=excluded.last_tab,updated_at=CURRENT_TIMESTAMP""",(uid,cid,tab))
            else:
                pref=con.execute('SELECT last_tab FROM user_case_view_preferences WHERE user_id=? AND case_id=?',(uid,cid)).fetchone() if uid else None
                tab=(pref['last_tab'] if pref and pref['last_tab'] in valid_tabs else 'dashboard')
            derive_case_auto_tags(con,cid)
            summary=generate_case_summary(con,cid)
            parties=con.execute('SELECT * FROM parties WHERE case_id=? ORDER BY id',(cid,)).fetchall()
            entities=con.execute("""SELECT ce.*,e.display_name,e.pesel,e.nip,e.krs FROM case_entities ce
                                    JOIN entities e ON e.id=ce.entity_id WHERE ce.case_id=? ORDER BY ce.id""",(cid,)).fetchall()
            all_entities=con.execute('SELECT id,display_name,pesel,nip FROM entities ORDER BY display_name COLLATE NOCASE').fetchall()
            auto_tags=con.execute('SELECT tag,reason FROM case_auto_tags WHERE case_id=? ORDER BY tag',(cid,)).fetchall()
            manual_tags=con.execute("""SELECT t.name FROM case_tags ct JOIN tags t ON t.id=ct.tag_id
                                       WHERE ct.case_id=? ORDER BY t.name""",(cid,)).fetchall()
            timeline=build_unified_timeline(con,cid,250)
            tasks=con.execute("""SELECT t.*,u.author_name assigned_name,u.function assigned_function FROM tasks t
                                 LEFT JOIN users u ON u.id=t.assigned_user_id WHERE t.case_id=?
                                 ORDER BY t.status,CASE WHEN t.due_date='' THEN 1 ELSE 0 END,t.due_date,t.id""",(cid,)).fetchall()
            alerts=con.execute("SELECT * FROM alerts WHERE case_id=? AND status='open' ORDER BY alert_date,id",(cid,)).fetchall()
            docs=case_document_rows(con,cid)
            doc_events=con.execute("""SELECT de.*,d.title document_title FROM document_events de JOIN documents d ON d.id=de.document_id
                                      WHERE de.case_id=? AND de.is_archived=0 ORDER BY de.event_date DESC,de.id DESC""",(cid,)).fetchall()
            strategy=con.execute('SELECT * FROM case_strategy WHERE case_id=?',(cid,)).fetchone()
            assertions=con.execute('SELECT * FROM case_assertions WHERE case_id=? AND is_archived=0 ORDER BY sort_order,id',(cid,)).fetchall()
            evidence=con.execute("""SELECT e.*,d.title document_title FROM case_evidence e LEFT JOIN documents d ON d.id=e.document_id
                                    JOIN case_assertions a ON a.id=e.assertion_id WHERE a.case_id=? AND e.is_archived=0 ORDER BY e.id""",(cid,)).fetchall()
            claims=con.execute("SELECT * FROM case_claims WHERE case_id=? AND status<>'archiwalne' ORDER BY id",(cid,)).fetchall()
            notes=con.execute('SELECT * FROM case_notes WHERE case_id=? ORDER BY created_at DESC,id DESC',(cid,)).fetchall()
            process_events=con.execute("""SELECT * FROM process_events WHERE case_id=?
                                         ORDER BY COALESCE(NULLIF(event_date,''),'0000-00-00') DESC,id DESC""",(cid,)).fetchall()
            law_links=con.execute("""SELECT a.code,COALESCE(la.article_key,lcl.article_key_text) article_key,lcl.note
                                     FROM law_case_links lcl JOIN law_acts a ON a.id=lcl.act_id
                                     LEFT JOIN law_articles la ON la.id=lcl.article_id WHERE lcl.case_id=?
                                     ORDER BY a.code,la.sort_order""",(cid,)).fetchall()
            suggestions=con.execute("""SELECT ds.*,d.title document_title FROM deadline_suggestions ds LEFT JOIN documents d ON d.id=ds.document_id
                                       WHERE ds.case_id=? AND ds.status='open' ORDER BY ds.id DESC""",(cid,)).fetchall()
            users=con.execute('SELECT id,author_name,function FROM users WHERE is_active=1 ORDER BY author_name').fetchall()
            relation_count=int(con.execute('SELECT COUNT(*) FROM case_relations WHERE source_case_id=? OR target_case_id=?',(cid,cid)).fetchone()[0])
            relations=[]; relation_cases=[]
            if tab=='relations':
                relations=con.execute('''SELECT r.*,
                    sc.signature source_signature,sc.internal_signature source_internal,sc.title source_title,sc.status source_status,
                    tc.signature target_signature,tc.internal_signature target_internal,tc.title target_title,tc.status target_status
                    FROM case_relations r JOIN cases sc ON sc.id=r.source_case_id JOIN cases tc ON tc.id=r.target_case_id
                    WHERE r.source_case_id=? OR r.target_case_id=? ORDER BY r.created_at DESC,r.id DESC''',(cid,cid)).fetchall()
                relation_cases=con.execute('''SELECT id,signature,internal_signature,title,status FROM cases
                                              WHERE id<>? ORDER BY status='closed',signature='',signature,title COLLATE NOCASE''',(cid,)).fetchall()
            readonly=case_read_only(con,cid)
            blocked_task_counts=dependency_blocking_counts(con,[t['id'] for t in tasks])
            task_people=task_assignees_map(con,[t['id'] for t in tasks])
            appointments_count=con.execute("SELECT COUNT(*) FROM case_appointments WHERE case_id=? AND status='planned'",(cid,)).fetchone()[0]

        with db() as con:
            assignees_html_task = assignee_html(con,'task')
        with db() as con: selected_category_html=category_chips(category_map(con,[cid]).get(cid,[]))
        shown_sig,sig_kind=display_case_signature(cid,c['signature'],c['internal_signature'])
        primary=shown_sig if shown_sig!='Bez sygnatury' else (c['internal_signature'] or 'Bez sygnatury')
        shown_people=entities or parties
        party_line=' · '.join(f"{x['role']}: {x['display_name'] if 'display_name' in x.keys() else x['name']}" for x in shown_people) or 'Nie dodano stron'
        tags=''.join(f"<span class='smart-tag auto' title='{esc(x['reason'])}'>{esc(x['tag'])}</span>" for x in auto_tags)
        tags+=''.join(f"<span class='smart-tag'>{esc(x['name'])}</span>" for x in manual_tags)
        open_tasks=[x for x in tasks if x['status']!='done']
        next_task=next((x for x in open_tasks if x['due_date']),open_tasks[0] if open_tasks else None)
        last_item=timeline[0] if timeline else None
        next_dates=[]
        for x in open_tasks:
            if x['due_date']: next_dates.append((x['due_date'],row_get(x,'task_type','Zadanie'),x['title']))
        for x in alerts: next_dates.append((x['alert_date'],x['alert_type'],x['title']))
        if c['next_date']: next_dates.append((c['next_date'],'Następna czynność',c['next_step'] or c['title']))
        next_dates=sorted({(d,k,t) for d,k,t in next_dates if d})
        next_date=next_dates[0] if next_dates else None

        tab_meta=[
            ('dashboard','Pulpit',''),('history','Historia',str(len(timeline))),('documents','Dokumenty',str(len(docs))),
            ('tasks','Zadania',str(len(open_tasks))),('deadlines','Terminy',str(len(next_dates)+appointments_count)),
            ('evidence','Dowody',str(len(assertions))),('strategy','Strategia',''),('hearing','Rozprawa',''),
            ('finances','Finanse',str(len(claims))),('billing','Rozliczenia klienta',''),('people','Osoby',str(len(shown_people))),
            ('relations','Powiązania',str(relation_count)),('notes','Notatki',str(len(notes))),
        ]
        tab_nav=''.join(f"<a class='case-tab {'active' if tab==key else ''}' href='/case/{cid}?tab={key}'>{label}{f'<span>{count}</span>' if count else ''}</a>" for key,label,count in tab_meta)
        closed_actions=(f"<form method='post' action='/case/{cid}/reopen' style='display:inline' onsubmit=\"return confirm('Przywrócić tę sprawę do aktywnych?');\"><button class='btn small primary'>Przywróć do aktywnych</button></form>" if c['status']=='closed' else '')
        header=f"""<div class='case-workspace-sticky' id='rkCaseContext'>
          <div class='case-workspace-head'><div class='case-workspace-identity'><div class='case-workspace-sig'>{esc(primary)}</div>
          <div class='case-workspace-parties'>{esc(party_line)}</div><h1>{esc(c['title'])}</h1></div>
          <div class='case-workspace-actions'>{badge(c['status'])}{closed_actions}<a class='btn small' href='/case/{cid}/sidecases'>Sprawy poboczne</a><a class='btn small' href='/case/{cid}/chronology'>Chronologia</a><a class='btn small' href='/evidence?case_id={cid}'>Centrum dowodowe</a><a class='btn small' href='/case/{cid}/edit'>Edytuj</a><a class='btn small' href='/case/{cid}/export'>Eksport</a><a class='btn small danger' href='/case/{cid}/delete'>Usuń</a><a class='btn small' href='/case/{cid}?mode=advanced'>Widok techniczny</a></div></div>
          <div class='case-workspace-meta'><span>{esc(c['court']) or 'Sąd/organ: —'}</span><span>Kategorie: {selected_category_html}</span><div class='smart-tags'>{tags}</div></div>
          <nav class='case-tabs'>{tab_nav}</nav></div>"""
        readonly_html=(f"<div class='readonly-banner'><b>Sprawa zakończona.</b> Nadal możesz poprawiać jej dane i dokumenty albo <form method='post' action='/case/{cid}/reopen' style='display:inline'><button class='btn small'>przywrócić ją do aktywnych</button></form>.</div>" if c['status']=='closed' else '')
        ro_disabled=' disabled' if readonly else ''

        if tab=='dashboard':
            alert_count=len(alerts)+len(suggestions)
            risk=(strategy['risks'] if strategy else '') or 'Nie wpisano ryzyk.'
            content=f"""<section class='case-tab-content'><div class='workspace-kpi-grid'>
              <div class='workspace-kpi'><span>Stan sprawy</span><b>{esc(summary['stage'])}</b><small>{esc(summary['description'])}</small></div>
              <div class='workspace-kpi'><span>Następny termin</span><b>{fmt_date(next_date[0]) if next_date else 'Brak'}</b><small>{esc((next_date[1]+' · '+next_date[2]) if next_date else 'Nie wskazano daty')}</small></div>
              <div class='workspace-kpi'><span>Najbliższe zadanie</span><b>{esc(next_task['title']) if next_task else 'Brak'}</b><small>{fmt_date(next_task['due_date']) if next_task else 'Wszystko wykonane'}</small></div>
              <div class='workspace-kpi'><span>Alerty</span><b>{alert_count}</b><small>{'Wymagają sprawdzenia' if alert_count else 'Brak otwartych alertów'}</small></div>
            </div><div class='grid'>
              <div class='card span7'><div class='section-kicker'>CO TERAZ</div><h2>{esc(c['next_step']) or esc(summary['next'])}</h2><p class='muted'>{('Termin: '+fmt_date(c['next_date'])) if c['next_date'] else 'Bez wskazanej daty.'}</p>
              {'' if readonly else f'''<form method="post" action="/case/{cid}/next-action" class="form-grid"><input type="hidden" name="return_to" value="/case/{cid}?tab=dashboard"><div class="full"><label>Następny ruch</label><input name="next_step" value="{esc(c['next_step'])}"></div><div><label>Termin</label><input type="date" name="next_date" value="{esc(c['next_date'])}"></div><div><label>Czekamy na</label><input name="waiting_for" value="{esc(c['waiting_for'])}"></div><div class="full"><button class="btn primary">Zapisz</button></div></form>'''}</div>
              <div class='card span5'><div class='section-kicker'>RYZYKA</div><h2>Na co uważać</h2><div class='workspace-pre'>{esc(risk)}</div><a class='btn small' href='/case/{cid}?tab=strategy'>Otwórz strategię</a></div>
              <div class='card span12'><div class='section-head'><div><div class='section-kicker'>OSTATNIE</div><h2>{esc(last_item['title']) if last_item else 'Brak historii'}</h2></div><a class='btn small' href='/case/{cid}?tab=history'>Pełna historia</a></div><p class='muted'>{fmt_date(last_item['date']) if last_item else ''} {esc(last_item['description']) if last_item else 'Dodaj pierwszą czynność lub dokument.'}</p></div>
            </div></section>"""

        elif tab=='history':
            grouped={}
            for item in timeline: grouped.setdefault(item.get('date') or '',[]).append(item)
            timeline_parts=[]
            for d in sorted(grouped,reverse=True):
                rows=[]
                for x in grouped[d]:
                    href=(f"/document/{x['source_id']}/open" if x['source_type']=='document' else f"/process-event/{x['source_id']}/edit" if x['source_type']=='process_event' else f"/event/{x['source_id']}/edit" if x['source_type']=='event' else '#')
                    rows.append(f"<a class='timeline-clean-row' href='{href}'><span class='timeline-clean-kind'>{esc(x['kind'])}</span><div><b>{esc(x['title'])}</b><small>{esc(x.get('description',''))}</small></div></a>")
                timeline_parts.append(f"<div class='timeline-day'><div class='timeline-day-date'>{fmt_date(d)}</div><div class='timeline-day-items'>{''.join(rows)}</div></div>")
            doc_opts=''.join(f"<option value='{x['id']}'>{esc(x['title'])}</option>" for x in docs if not row_get(x,'parent_document_id',None))
            add_forms='' if readonly else f"""<div class='grid workspace-add-grid'><details class='card span6 smart-add'><summary>+ Zdarzenie kancelarii</summary><form method='post' action='/case/{cid}/event' class='form-grid'><input type='hidden' name='return_to' value='/case/{cid}?tab=history'><div><label>Data</label><input type='date' name='event_date' value='{date.today().isoformat()}'></div><div><label>Typ</label><input name='event_type' value='Czynność'></div><div class='full'><label>Tytuł</label><input name='title' required></div><div class='full'><label>Opis</label><textarea name='description'></textarea></div><div class='full'><button class='btn primary'>Dodaj</button></div></form></details>
              <details class='card span6 smart-add'><summary>+ Zdarzenie wynikające z dokumentu</summary><form method='post' action='/case/{cid}/document-event' class='form-grid'><div class='full'><label>Dokument</label><select name='document_id' required><option value=''>— wybierz —</option>{doc_opts}</select></div><div><label>Data zdarzenia</label><input type='date' name='event_date'></div><div><label>Rodzaj</label><input name='event_type' placeholder='np. doręczenie, termin, rozprawa'></div><div class='full'><label>Co wynika z dokumentu?</label><input name='title' required></div><div class='full'><label>Opis</label><textarea name='description'></textarea></div><div class='full'><button class='btn primary'>Dodaj</button></div></form></details></div>"""
            content=f"<section class='case-tab-content'><div class='section-head'><div><h2>Historia sprawy</h2><div class='muted'>Wpisy są układane według dat zdarzeń, nie według kolejności ich dodania.</div></div><a class='btn' href='/case/{cid}/chronology'>Wszystkie wydarzenia chronologicznie</a> <a class='btn' href='/case/{cid}/history'>Historia procesu i zmian</a></div>{add_forms}<div class='card'><div class='timeline-clean'>{''.join(timeline_parts) or '<div class="empty">Brak historii.</div>'}</div></div></section>"

        elif tab=='documents':
            rows=[]
            for d in docs:
                parent=' <span class="attachment-label">załącznik</span>' if row_get(d,'parent_document_id',None) else ''
                state=f"<span class='doc-status {'sign' if d['doc_status']=='Do podpisu' else ''}'>{esc(d['doc_status'])}</span>"
                description=esc(d['description']) or '<span class="muted">Brak opisu dokumentu.</span>'
                sender=esc(d['sender']) or '—'
                author=esc(row_get(d,'document_author','')) or '—'
                disclosure=f"""<details class='document-disclosure'><summary><span>{esc(d['title'])}</span>{parent}</summary><div class='document-disclosure-body'><div><b>Rodzaj dokumentu:</b> {esc(d['doc_type']) or '—'}</div><div><b>Opis:</b> {description}</div><div class='small muted'>Nadawca: {sender} · autor: {author}</div><a class='btn small' href='/document/{d['id']}/open'>Otwórz dokument</a></div></details>"""
                doc_actions = (f"<a class='btn small' href='/document/{d['id']}/edit'>Edytuj</a>"
                               if d['case_id'] == cid else "<span class='small muted'>Dokument współdzielony</span>")
                doc_actions += f" <a class='btn small' href='/document/{d['id']}/links'>Powiązania</a>"
                rows.append(f"<tr><td>{fmt_date(d['doc_date'])}<div class='small muted'>wpływ {fmt_date(d['received_date'])} · doręczenie {fmt_date(d['delivered_date'])}</div></td><td>{disclosure}</td><td>{state}</td><td>{doc_actions}</td></tr>")
            add='' if readonly else f"""<details class='card smart-add'><summary>+ Dodaj dokument</summary><form method='post' enctype='multipart/form-data' action='/case/{cid}/document' class='form-grid'><input type='hidden' name='return_to' value='/case/{cid}?tab=documents'><div><label>Data dokumentu</label><input type='date' name='doc_date'></div><div><label>Data wpływu</label><input type='date' name='received_date'></div><div><label>Data doręczenia</label><input type='date' name='delivered_date'></div><div><label>Rodzaj</label><select name='doc_type'>{''.join(f'<option>{esc(x)}</option>' for x in DOC_TYPES)}</select></div><div class='full'><label>Tytuł</label><input name='title' required></div><div><label>Nadawca</label><input name='sender'></div><div><label>Status</label><select name='doc_status'>{''.join(f'<option>{esc(x)}</option>' for x in DOC_STATUSES)}</select></div><div class='full'><label>Opis</label><textarea name='description'></textarea></div><div class='full'><label>Plik</label><input type='file' name='file'></div><div class='full'><label>Załączniki</label><input type='file' name='attachments[]' multiple></div><div class='full'><button class='btn primary'>Dodaj dokument</button></div></form></details>"""
            content=f"<section class='case-tab-content'><div class='section-head'><div><h2>Dokumenty</h2><div class='muted'>Dokumenty sprawy i powiązane dokumenty bez kopiowania plików.</div></div><a class='btn' href='/documents?case_id={cid}'>Teczka dokumentów</a></div>{add}<div class='card table-scroll'><table><tr><th>Daty</th><th>Dokument</th><th>Status</th><th></th></tr>{''.join(rows) or '<tr><td colspan=4>Brak dokumentów.</td></tr>'}</table></div></section>"

        elif tab=='tasks':
            task_rows=[]
            for t in tasks:
                done=t['status']=='done'; assignee=esc(task_people.get(t['id']) or t['assigned_name'] or '—')
                blocked=blocked_task_counts.get(t['id'],0)
                blocked_note=(f" <a class='case-link small' href='/task/{t['id']}/dependencies'>⏳ {blocked} oczekujących warunków</a>" if blocked else '')
                task_rows.append(f"<div class='workspace-task {'done' if done else ''}'><form method='post' action='/task/{t['id']}/toggle'><input type='hidden' name='case_id' value='{cid}'><input type='hidden' name='return_to' value='/case/{cid}?tab=tasks'><button class='task-check'>{'↩' if done else '✓'}</button></form><div><span class='mini-badge'>{esc(row_get(t,'task_type','Zadanie'))}</span> <a class='case-link' href='/task/{t['id']}/edit?return_to=%2Fcase%2F{cid}%3Ftab%3Dtasks'><b>{esc(t['title'])}</b></a><small>{fmt_date(t['due_date'])} · {assignee}{blocked_note}{(' · '+esc(t['depends_on'])) if t['depends_on'] else ''}</small></div><a class='btn small' href='/task/{t['id']}/edit?return_to=%2Fcase%2F{cid}%3Ftab%3Dtasks'>Edytuj</a></div>")
            user_opts='<option value="">— bez przypisania —</option>'+''.join(f"<option value='{x['id']}'>{esc(user_display_name(x))}</option>" for x in users)
            add='' if readonly else f"""<details class='card smart-add'><summary>+ Dodaj zadanie</summary><form method='post' action='/case/{cid}/task' class='form-grid'><input type='hidden' name='return_to' value='/case/{cid}?tab=tasks'><div><label>Rodzaj</label><select name='task_type'>{''.join(f'<option>{x}</option>' for x in ['Zadanie','Monit','Termin procesowy','Płatność'])}</select></div><div><label>Termin</label><input type='date' name='due_date'></div><div class='full'><label>Co trzeba zrobić?</label><input name='title' required></div><div><label>Priorytet</label><select name='priority'><option value='normal'>Normalny</option><option value='high'>Wysoki</option></select></div><div class='full'><label>Zależność</label><input name='depends_on'></div><div class='full'><label>Notatka</label><textarea name='notes'></textarea></div><input type='hidden' name='_multi_assignees' value='1'>{assignees_html_task}<div class='full'><button class='btn primary'>Dodaj</button></div></form></details>"""
            content=f"<section class='case-tab-content'><div class='section-head'><div><h2>Zadania</h2><div class='muted'>Otwarte i wykonane czynności tej sprawy.</div></div></div>{add}<div class='card workspace-task-list'>{''.join(task_rows) or '<div class="empty">Brak zadań.</div>'}</div></section>"

        elif tab=='deadlines':
            deadline_table_html=case_deadline_rows(tasks,alerts,c,fmt_date,is_readonly=readonly)
            suggestions_html=''.join(f"<div class='deadline-suggestion'><b>{esc(x['suggested_title'])}</b><div class='small'>{esc(x['source_text'])}</div><form method='post' action='/deadline-suggestion/{x['id']}/accept'><input type='hidden' name='return_to' value='/case/{cid}?tab=deadlines'><button class='btn primary small'>Zatwierdź</button></form></div>" for x in suggestions) or '<div class="empty">Brak sugestii.</div>'
            doc_scan=''.join(f"<form method='post' action='/document/{d['id']}/suggest-deadlines' class='doc-scan-row'><input type='hidden' name='return_to' value='/case/{cid}?tab=deadlines'><span><b>{esc(d['title'])}</b></span><button class='btn small'>Sprawdź treść</button></form>" for d in docs if not row_get(d,'parent_document_id',None))
            manual='' if readonly else f"""<details class='card smart-add'><summary>+ Wylicz termin procesowy</summary><form method='post' action='/deadline/create' class='form-grid'><input type='hidden' name='case_id' value='{cid}'><input type='hidden' name='return_to' value='/case/{cid}?tab=deadlines'><div class='full'><label>Czynność</label><input name='title' required></div><div><label>Data początkowa</label><input type='date' name='base_date' required></div><div><label>Liczba dni</label><input type='number' name='days' min='0' value='7' required></div><div><label>Sposób liczenia</label><select name='rule'><option value='calendar'>Kalendarzowe / procesowe</option><option value='business'>Robocze</option></select></div><div><label>Priorytet</label><select name='priority'><option value='high'>Wysoki</option><option value='normal'>Normalny</option></select></div><div class='full'><label>Podstawa / źródło</label><input name='source'></div><div class='full'><button class='btn primary'>Wylicz i dodaj</button></div></form></details>"""
            content=f"<section class='case-tab-content'><div class='section-head'><div><h2>Terminy</h2><div class='muted'>Terminy są zawsze zatwierdzane przez użytkownika.</div></div><a class='btn' href='/calendar?case_id={cid}'>Kalendarz sprawy</a></div>{manual}<div class='grid'><div class='card span7 table-scroll'><table><tr><th>Data</th><th>Źródło</th><th>Czynność — otwórz</th><th>Akcje</th></tr>{deadline_table_html or '<tr><td colspan=4>Brak terminów.</td></tr>'}</table></div><div class='card span5'><h2>Sugestie z dokumentów</h2>{suggestions_html}<details><summary>Sprawdź dokumenty</summary>{doc_scan or '<div class="empty">Brak dokumentów.</div>'}</details></div></div></section>"

            with db() as con:
                appointment_lines=appointments_table(con,cid)
                appointment_archive=archived_appointments_html(con,cid)
                appointment_users=assignee_html(con,'appointment')
            new_appointment=f"""<details class='card smart-add'><summary>+ Nowy termin ustalony (data bez wyliczania)</summary>
                <form method='post' action='/appointment/create' class='form-grid'>
                <input type='hidden' name='case_id' value='{cid}'>
                <div class='full'><label>Nazwa *</label><input name='title' required placeholder='np. druga mediacja'></div>
                <div><label>Data *</label><input type='date' name='appointment_date' required></div>
                <div><label>Godzina</label><input type='time' name='appointment_time'></div>
                <div><label>Rodzaj</label><input name='kind' value='Termin ustalony'></div>
                <div><label>Miejsce</label><input name='location'></div>
                <div class='full'><label>Notatka</label><textarea name='notes'></textarea></div>
                {appointment_users}<div class='full'><button class='btn primary'>Dodaj termin</button></div></form></details>"""
            content += (f"<div class='card'><h2>Terminy ustalone — wiele dat dla jednej sprawy</h2>"
                        f"<p class='small muted'>Rozprawa, druga mediacja, posiedzenie i spotkania mogą istnieć równolegle. "
                        f"Nie są automatycznie liczone jako terminy procesowe.</p>"
                        f"{new_appointment}<table><tr><th>Data</th><th>Termin</th><th>Status</th><th></th></tr>"
                        f"{appointment_lines or '<tr><td colspan=4>Brak terminów ustalonych.</td></tr>'}</table>"
                        f"<details><summary>Kosz terminów ustalonych</summary>{appointment_archive or 'Brak usuniętych terminów.'}</details></div>"
                        f"<div class='card'><a class='btn primary' href='/case/{cid}/sidecases'>Sprawy poboczne i wymagane dokumenty</a></div>")

        elif tab=='evidence':
            by_assertion={x['id']:[] for x in assertions}
            for e in evidence: by_assertion.setdefault(e['assertion_id'],[]).append(e)
            cards=[]
            for a in assertions:
                ev=[]
                for e in by_assertion.get(a['id'],[]):
                    link=f"<a href='/document/{e['document_id']}/open'>{esc(e['document_title'])}</a>" if e['document_id'] else esc(e['source_reference'])
                    delete='' if readonly else f"<form method='post' action='/evidence/{e['id']}/delete' onsubmit=\"return confirm('Archiwizować ten dowód?');\"><button class='btn small danger'>Archiwizuj</button></form>"
                    ev.append(f"<div class='evidence-row'><span class='evidence-status status-{esc(e['status']).replace(' ','-')}'>{esc(e['status'])}</span><div><b>{esc(e['title'])}</b><small>{esc(e['evidence_type'])}{(' · '+link) if link else ''}</small></div>{delete}</div>")
                doc_opts='<option value="">— bez dokumentu —</option>'+''.join(f"<option value='{d['id']}'>{esc(d['title'])}</option>" for d in docs)
                add_e='' if readonly else f"""<details class='smart-add'><summary>+ Dodaj dowód</summary><form method='post' action='/assertion/{a['id']}/evidence' class='form-grid'><div><label>Rodzaj</label><select name='evidence_type'><option>Dokument</option><option>Zeznania świadka</option><option>Opinia biegłego</option><option>Przesłuchanie strony</option><option>Inny</option></select></div><div><label>Status</label><select name='status'><option>do przeprowadzenia</option><option>przeprowadzony</option><option>kwestionowany</option><option>pominięty</option></select></div><div class='full'><label>Nazwa dowodu</label><input name='title' required></div><div class='full'><label>Dokument w programie</label><select name='document_id'>{doc_opts}</select></div><div><label>Inne źródło</label><input name='source_reference'></div><div><label>Notatka</label><input name='notes'></div><div class='full'><button class='btn primary'>Dodaj dowód</button></div></form></details>"""
                archive='' if readonly else f"<form method='post' action='/assertion/{a['id']}/delete' onsubmit=\"return confirm('Archiwizować twierdzenie wraz z mapą dowodów?');\"><button class='btn small danger'>Archiwizuj twierdzenie</button></form>"
                cards.append(f"<article class='assertion-card'><div class='assertion-head'><div><span class='mini-badge'>{esc(a['side'])}</span><span class='evidence-status'>{esc(a['status'])}</span><h3>{esc(a['statement'])}</h3><small>{esc(a['legal_significance'])}</small></div>{archive}</div><div class='evidence-list'>{''.join(ev) or '<div class="empty">Brak przypisanych dowodów.</div>'}</div>{add_e}</article>")
            add_a='' if readonly else f"""<details class='card smart-add'><summary>+ Dodaj twierdzenie</summary><form method='post' action='/case/{cid}/assertion' class='form-grid'><div><label>Strona</label><select name='side'><option value='nasze'>Nasze</option><option value='przeciwnika'>Przeciwnika</option><option value='bezsporne'>Bezsporne</option></select></div><div><label>Status</label><select name='status'><option>do udowodnienia</option><option>udowodnione</option><option>sporne</option><option>brak dowodu</option><option>dowód przeciwnika</option></select></div><div class='full'><label>Twierdzenie / fakt</label><textarea name='statement' required></textarea></div><div class='full'><label>Znaczenie prawne</label><input name='legal_significance'></div><div class='full'><button class='btn primary'>Dodaj twierdzenie</button></div></form></details>"""
            content=f"<section class='case-tab-content'><div class='section-head'><div><h2>Mapa twierdzeń i dowodów</h2><div class='muted'>Od faktu do dowodu — od razu widać luki.</div></div></div>{add_a}<div class='assertion-grid'>{''.join(cards) or '<div class="empty">Nie dodano jeszcze twierdzeń.</div>'}</div></section>"

        elif tab=='strategy':
            def sv(name): return esc(strategy[name] if strategy else '')
            form=f"""<form method='post' action='/case/{cid}/strategy' class='strategy-form' data-autosave='1'><div class='strategy-grid'>
              <div class='card'><label>Cel główny</label><textarea name='main_goal'>{sv('main_goal')}</textarea></div><div class='card'><label>Wariant minimum</label><textarea name='minimum_variant'>{sv('minimum_variant')}</textarea></div>
              <div class='card'><label>Stanowisko przeciwnika</label><textarea name='opponent_position'>{sv('opponent_position')}</textarea></div><div class='card'><label>Nasze argumenty</label><textarea name='our_arguments'>{sv('our_arguments')}</textarea></div>
              <div class='card'><label>Argumenty przeciwnika</label><textarea name='opponent_arguments'>{sv('opponent_arguments')}</textarea></div><div class='card'><label>Nasza odpowiedź</label><textarea name='response_arguments'>{sv('response_arguments')}</textarea></div>
              <div class='card risk-card'><label>Ryzyka</label><textarea name='risks'>{sv('risks')}</textarea></div><div class='card'><label>Plan na rozprawę</label><textarea name='hearing_plan'>{sv('hearing_plan')}</textarea></div>
              <div class='card'><label>Wnioski do zgłoszenia</label><textarea name='motions_to_make'>{sv('motions_to_make')}</textarea></div><div class='card'><label>Pytania do świadków / stron</label><textarea name='witness_questions'>{sv('witness_questions')}</textarea></div>
              <div class='card'><label>Stanowisko ugodowe</label><textarea name='settlement_position'>{sv('settlement_position')}</textarea></div><div class='card'><label>Czego pilnować</label><textarea name='watchouts'>{sv('watchouts')}</textarea></div>
              <div class='full'><button class='btn primary'{ro_disabled}>Zapisz strategię</button> <a class='btn' href='/case/{cid}?tab=hearing'>Wygeneruj kartę rozprawy</a></div></div></form>"""
            content=f"<section class='case-tab-content'><div class='section-head'><div><h2>Strategia sprawy</h2><div class='muted'>Plan pracy, nie zwykła notatka.</div></div></div>{form}</section>"

        elif tab=='hearing':
            strat=dict(strategy) if strategy else {}
            hearing_date=''
            hearing_title=''
            for p in sorted(process_events,key=lambda x:x['event_date'] or '9999-99-99'):
                low=(str(p['event_type'])+' '+str(p['title'])).lower()
                if p['event_date'] and p['event_date']>=date.today().isoformat() and ('rozpraw' in low or 'posiedzen' in low or 'mediac' in low):
                    hearing_date=p['event_date']; hearing_title=p['title']; break
            claim_total=sum(int(x['principal_cents'] or 0)+int(x['interest_cents'] or 0)+int(x['costs_cents'] or 0) for x in claims)
            key_evidence=''.join(f"<li><b>{esc(a['statement'])}</b> — {esc(a['status'])}</li>" for a in assertions[:8]) or '<li>Brak mapy dowodów.</li>'
            law=' · '.join(f"{x['code']}{(' art. '+str(x['article_key'])) if x['article_key'] else ''}" for x in law_links) or '—'
            def block(title,name,fallback='—'):
                return f"<section class='hearing-block'><h3>{title}</h3><div class='workspace-pre'>{esc(strat.get(name) or fallback)}</div></section>"
            content=f"""<section class='case-tab-content hearing-sheet'><div class='hearing-toolbar'><div><h2>Karta rozprawy</h2><div class='muted'>Jedna strona robocza generowana z danych sprawy.</div></div><button class='btn primary' type='button' onclick='window.print()'>Drukuj / PDF</button></div>
              <div class='hearing-title'><b>{esc(primary)}</b><h1>{esc(c['title'])}</h1><p>{esc(party_line)}</p><p><b>Termin:</b> {fmt_date(hearing_date)} {esc(hearing_title)}</p></div>
              <div class='hearing-columns'>{block('Cel główny','main_goal')}{block('Wariant minimum','minimum_variant')}{block('Plan na rozprawę','hearing_plan')}{block('Stanowisko ugodowe','settlement_position')}</div>
              <section class='hearing-block'><h3>Żądania / roszczenia</h3><p><b>Łącznie:</b> {fmt_money(claim_total)}</p><ul>{''.join(f'<li>{esc(x["title"])} — {fmt_money(x["principal_cents"],x["currency"])}</li>' for x in claims) or '<li>Brak rejestru roszczeń.</li>'}</ul></section>
              <section class='hearing-block'><h3>Kluczowe twierdzenia i dowody</h3><ul>{key_evidence}</ul></section>
              <div class='hearing-columns'>{block('Wnioski do zgłoszenia','motions_to_make')}{block('Pytania do świadków / stron','witness_questions')}{block('Ryzyka','risks')}{block('Czego pilnować','watchouts')}</div>
              <section class='hearing-block'><h3>Podstawy prawne</h3><p>{esc(law)}</p></section></section>"""

        elif tab=='billing':
            content=self.billing_panel(cid,qs)

        elif tab=='finances':
            totals={k:sum(int(x[k] or 0) for x in claims) for k in ('principal_cents','interest_cents','costs_cents','paid_cents','awarded_cents','settlement_cents')}
            rows=[]
            for x in claims:
                rows.append(f"<details class='claim-row'><summary><span><b>{esc(x['title'])}</b><small>{esc(x['claim_type'])} · {esc(x['status'])}</small></span><strong>{fmt_money(x['principal_cents'],x['currency'])}</strong></summary><form method='post' action='/claim/{x['id']}/update' class='form-grid'><div><label>Tytuł</label><input name='title' value='{esc(x['title'])}'></div><div><label>Rodzaj</label><input name='claim_type' value='{esc(x['claim_type'])}'></div><div><label>Kwota główna</label><input name='principal' value='{money_input(x['principal_cents'])}'></div><div><label>Odsetki</label><input name='interest' value='{money_input(x['interest_cents'])}'></div><div><label>Koszty</label><input name='costs' value='{money_input(x['costs_cents'])}'></div><div><label>Spełniono</label><input name='paid' value='{money_input(x['paid_cents'])}'></div><div><label>Zasądzono</label><input name='awarded' value='{money_input(x['awarded_cents'])}'></div><div><label>Propozycja ugodowa</label><input name='settlement' value='{money_input(x['settlement_cents'])}'></div><div><label>Waluta</label><input name='currency' value='{esc(x['currency'])}'></div><div><label>Status</label><select name='status'>{''.join(f'<option {"selected" if x["status"]==s else ""}>{s}</option>' for s in ['dochodzone','częściowo spełnione','spełnione','zasądzone','oddalone'])}</select></div><div class='full'><label>Notatka</label><textarea name='notes'>{esc(x['notes'])}</textarea></div><div class='full'><button class='btn primary'>Zapisz</button> <button class='btn danger' formaction='/claim/{x['id']}/delete' onclick=\"return confirm('Archiwizować tę pozycję?');\">Archiwizuj</button></div></form></details>")
            add='' if readonly else f"""<details class='card smart-add'><summary>+ Dodaj roszczenie / propozycję</summary><form method='post' action='/case/{cid}/claim' class='form-grid'><div><label>Tytuł</label><input name='title' required></div><div><label>Rodzaj</label><select name='claim_type'><option>Roszczenie główne</option><option>Odsetki</option><option>Koszty</option><option>Propozycja ugodowa</option><option>Częściowe spełnienie</option></select></div><div><label>Kwota główna</label><input name='principal' inputmode='decimal'></div><div><label>Odsetki</label><input name='interest' inputmode='decimal'></div><div><label>Koszty</label><input name='costs' inputmode='decimal'></div><div><label>Spełniono</label><input name='paid' inputmode='decimal'></div><div><label>Zasądzono</label><input name='awarded' inputmode='decimal'></div><div><label>Propozycja ugodowa</label><input name='settlement' inputmode='decimal'></div><div><label>Waluta</label><input name='currency' value='PLN'></div><div><label>Status</label><select name='status'><option>dochodzone</option><option>częściowo spełnione</option><option>spełnione</option><option>zasądzone</option><option>oddalone</option></select></div><div class='full'><label>Notatka</label><textarea name='notes'></textarea></div><div class='full'><button class='btn primary'>Dodaj</button></div></form></details>"""
            content=f"<section class='case-tab-content'><div class='section-head'><div><h2>Roszczenia i finanse sprawy</h2><div class='muted'>Kwoty główne, odsetki, koszty, spełnienia, wyroki i ugody.</div></div></div><div class='workspace-kpi-grid money-grid'><div class='workspace-kpi'><span>Żądanie główne</span><b>{fmt_money(totals['principal_cents'])}</b></div><div class='workspace-kpi'><span>Odsetki i koszty</span><b>{fmt_money(totals['interest_cents']+totals['costs_cents'])}</b></div><div class='workspace-kpi'><span>Spełniono / zasądzono</span><b>{fmt_money(totals['paid_cents']+totals['awarded_cents'])}</b></div><div class='workspace-kpi'><span>Propozycje ugodowe</span><b>{fmt_money(totals['settlement_cents'])}</b></div></div>{add}<div class='claim-list'>{''.join(rows) or '<div class="empty">Brak pozycji finansowych.</div>'}</div></section>"

        elif tab=='people':
            rows=[]
            for x in entities:
                ids=' · '.join(v for v in (('PESEL '+x['pesel']) if x['pesel'] else '',('NIP '+x['nip']) if x['nip'] else '',('KRS '+x['krs']) if x['krs'] else '') if v)
                rows.append(f"<tr><td><a class='case-link' href='/entity/{x['entity_id']}'>{esc(x['display_name'])}</a><div class='small muted'>{esc(ids)}</div></td><td>{esc(x['role'])}</td><td>{esc(x['notes'])}</td></tr>")
            for x in parties:
                rows.append(f"<tr><td><b>{esc(x['name'])}</b><div class='small muted'>wpis tylko w tej sprawie</div></td><td>{esc(x['role'])}</td><td>{esc(x['notes'])}</td></tr>")
            entity_opts='<option value="">— wybierz z kartoteki —</option>'+''.join(f"<option value='{x['id']}'>{esc(x['display_name'])}</option>" for x in all_entities)
            add='' if readonly else f"""<div class='grid workspace-add-grid'><details class='card span6 smart-add'><summary>+ Przypisz z kartoteki</summary><form method='post' action='/case/{cid}/entity' class='form-grid'><div class='full'><label>Osoba / podmiot</label><select name='entity_id' required>{entity_opts}</select></div><div><label>Rola</label><input name='role' value='Uczestnik'></div><div><label>Notatka</label><input name='notes'></div><div class='full'><button class='btn primary'>Przypisz</button></div></form></details><details class='card span6 smart-add'><summary>+ Szybki wpis w sprawie</summary><form method='post' action='/case/{cid}/party' class='form-grid'><div><label>Imię / nazwa</label><input name='name' required></div><div><label>Rola</label><input name='role'></div><div class='full'><label>Notatka</label><input name='notes'></div><div class='full'><button class='btn primary'>Dodaj</button></div></form></details></div>"""
            content=f"<section class='case-tab-content'><div class='section-head'><div><h2>Osoby i podmioty</h2><div class='muted'>Wspólna kartoteka umożliwia kontrolę konfliktu interesów.</div></div><a class='btn' href='/entities'>Kartoteka</a></div>{add}<div class='card table-scroll'><table><tr><th>Osoba / podmiot</th><th>Rola</th><th>Notatka</th></tr>{''.join(rows) or '<tr><td colspan=3>Brak osób.</td></tr>'}</table></div></section>"

        elif tab=='relations':
            relation_rows=[]
            for r in relations:
                labels=RELATION_TYPES.get(r['relation_type'],(r['relation_type'],r['relation_type']))
                outgoing=r['source_case_id']==cid
                other_id=r['target_case_id'] if outgoing else r['source_case_id']
                other_sig=r['target_signature'] if outgoing else r['source_signature']
                other_internal=r['target_internal'] if outgoing else r['source_internal']
                other_title=r['target_title'] if outgoing else r['source_title']
                other_status=r['target_status'] if outgoing else r['source_status']
                label=labels[0] if outgoing else labels[1]
                case_label=other_sig or other_internal or other_title
                actions=''
                if not readonly:
                    actions=(f"<a class='btn small' href='/relation/{r['id']}/edit'>Edytuj</a> "
                             f"<form method='post' action='/relation/{r['id']}/delete' class='inline' onsubmit=\"return confirm('Usunąć to powiązanie?');\">"
                             f"<input type='hidden' name='case_id' value='{cid}'><input type='hidden' name='return_to' value='/case/{cid}?tab=relations'>"
                             f"<button class='btn small danger'>Usuń powiązanie</button></form>")
                relation_rows.append(f"<tr><td><span class='pill'>{esc(label)}</span></td><td><a class='case-link' href='/case/{other_id}'>{esc(case_label)}</a><div class='small muted'>{esc(other_title)} · {esc(STATUS_LABELS.get(other_status,other_status))}</div></td><td>{esc(r['note']) or '—'}</td><td class='nowrap'>{actions}</td></tr>")
            relation_options=[]
            for other in relation_cases:
                label=other['signature'] or other['internal_signature'] or other['title']
                relation_options.append(f"<option value='{other['id']}'>{esc(label)} — {esc(other['title'])} ({esc(STATUS_LABELS.get(other['status'],other['status']))})</option>")
            type_options=''.join(f"<option value='{esc(key)}'>{esc(labels[0])}</option>" for key,labels in RELATION_TYPES.items())
            if readonly:
                add=''
            elif relation_options:
                add=f"""<details class='card smart-add' open><summary>+ Połącz z inną sprawą</summary><form method='post' action='/case/{cid}/relation' class='form-grid'><input type='hidden' name='return_to' value='/case/{cid}?tab=relations'><div><label>Rodzaj powiązania</label><select name='relation_type'>{type_options}</select></div><div><label>Druga sprawa</label><select name='target_case_id' required>{''.join(relation_options)}</select></div><div class='full'><label>Notatka</label><input name='note' placeholder='np. apelacja od wyroku w tej sprawie'></div><div class='full'><button class='btn primary'>Połącz sprawy</button></div></form></details>"""
            else:
                add="<div class='card empty'>Nie ma jeszcze drugiej sprawy, z którą można utworzyć powiązanie.</div>"
            content=f"<section class='case-tab-content'><div class='section-head'><div><h2>Powiązane sprawy</h2><div class='muted'>Połącz instancje, egzekucję albo inne sprawy dotyczące tego samego klienta lub zdarzenia.</div></div></div>{add}<div class='card table-scroll'><table><tr><th>Relacja</th><th>Sprawa</th><th>Notatka</th><th></th></tr>{''.join(relation_rows) or '<tr><td colspan=4>Brak powiązanych spraw.</td></tr>'}</table></div></section>"

        else:  # notes
            note_rows=''.join(f"<article class='note-card'><div class='workspace-pre'>{esc(x['note'])}</div><small>{esc(x['created_at'])} · {esc(x['author'])}</small></article>" for x in notes) or '<div class="empty">Brak notatek.</div>'
            add='' if readonly else f"""<div class='card'><form method='post' action='/case/{cid}/note'><label>Nowa notatka</label><textarea name='note' required></textarea><button class='btn primary'>Dodaj notatkę</button></form></div>"""
            content=f"<section class='case-tab-content'><div class='section-head'><div><h2>Notatki</h2><div class='muted'>Chronologiczne notatki robocze sprawy.</div></div></div>{add}<div class='note-grid'>{note_rows}</div></section>"

        self.send_html(layout(primary,readonly_html+header+content,'cases'))


    def case_view_simple(self, cid, qs=None):
        SMART_RELATION_TYPES = self.rk_runtime.SMART_RELATION_TYPES
        auto_create_structural_links = self.rk_runtime.auto_create_structural_links
        build_unified_timeline = self.rk_runtime.build_unified_timeline
        case_read_only = self.rk_runtime.case_read_only
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        derive_case_auto_tags = self.rk_runtime.derive_case_auto_tags
        display_case_signature = self.rk_runtime.display_case_signature
        generate_case_summary = self.rk_runtime.generate_case_summary
        layout = self.rk_runtime.layout
        row_get = self.rk_runtime.row_get
        user_display_name = self.rk_runtime.user_display_name
        qs = qs or {}
        u = current_request_user()
        uid = u['id'] if u else None
        with db() as con:
            c = con.execute("SELECT * FROM cases WHERE id=?", (cid,)).fetchone()
            if not c:
                return self.send_error(404)
            if uid:
                con.execute("""INSERT INTO user_case_recent(user_id,case_id,opened_at) VALUES(?,?,CURRENT_TIMESTAMP)
                               ON CONFLICT(user_id,case_id) DO UPDATE SET opened_at=CURRENT_TIMESTAMP""", (uid, cid))
            derive_case_auto_tags(con, cid)
            auto_create_structural_links(con, cid)
            summary = generate_case_summary(con, cid)
            parties = con.execute("SELECT role,name FROM parties WHERE case_id=? ORDER BY id", (cid,)).fetchall()
            structured = con.execute("""SELECT ce.role,e.display_name name FROM case_entities ce
                                        JOIN entities e ON e.id=ce.entity_id WHERE ce.case_id=? ORDER BY ce.id""", (cid,)).fetchall()
            shown_parties = structured or parties
            auto_tags = con.execute("SELECT tag,reason FROM case_auto_tags WHERE case_id=? ORDER BY tag COLLATE NOCASE", (cid,)).fetchall()
            manual_tags = con.execute("""SELECT t.name FROM case_tags ct JOIN tags t ON t.id=ct.tag_id
                                         WHERE ct.case_id=? ORDER BY t.name COLLATE NOCASE""", (cid,)).fetchall()
            timeline = build_unified_timeline(con, cid, 60)
            links = con.execute("SELECT * FROM smart_links WHERE case_id=? ORDER BY auto_created,id DESC", (cid,)).fetchall()
            labels = self._smart_label_map(con, cid)
            open_tasks = con.execute("""SELECT t.*,u.author_name assigned_name,u.function assigned_function
                                        FROM tasks t LEFT JOIN users u ON u.id=t.assigned_user_id
                                        WHERE t.case_id=? AND t.status<>'done'
                                        ORDER BY CASE WHEN t.due_date='' THEN 1 ELSE 0 END,t.due_date,t.id""",(cid,)).fetchall()
            alerts = con.execute("""SELECT * FROM alerts WHERE case_id=? AND status='open'
                                    AND NOT (source_type='task' AND source_id IS NOT NULL)
                                    ORDER BY alert_date,id LIMIT 12""", (cid,)).fetchall()
            suggestions = con.execute("""SELECT ds.*,d.title document_title FROM deadline_suggestions ds
                                         LEFT JOIN documents d ON d.id=ds.document_id
                                         WHERE ds.case_id=? AND ds.status='open' ORDER BY ds.id DESC""", (cid,)).fetchall()
            docs = con.execute("""SELECT id,title,doc_type,received_date,delivered_date,extracted_text
                                  FROM documents WHERE case_id=? AND COALESCE(parent_document_id,0)=0
                                  ORDER BY COALESCE(NULLIF(doc_date,''),NULLIF(received_date,''),SUBSTR(created_at,1,10)) DESC,id DESC LIMIT 12""", (cid,)).fetchall()
            law_links = con.execute("""SELECT lcl.id,a.code,a.short_title,COALESCE(la.article_key,lcl.article_key_text) article_key,la.heading,lcl.note
                                       FROM law_case_links lcl JOIN law_acts a ON a.id=lcl.act_id
                                       LEFT JOIN law_articles la ON la.id=lcl.article_id
                                       WHERE lcl.case_id=? ORDER BY a.code,la.sort_order""", (cid,)).fetchall()
            law_acts = con.execute("SELECT id,code,short_title FROM law_acts ORDER BY code").fetchall()
            users = con.execute("SELECT id,author_name,function FROM users WHERE is_active=1 ORDER BY author_name").fetchall()
            readonly = case_read_only(con,cid)

        shown_sig, sig_kind = display_case_signature(cid, c['signature'], c['internal_signature'])
        primary = shown_sig if shown_sig != 'Bez sygnatury' else (c['internal_signature'] or 'Bez sygnatury')
        party_html = ''.join(
            f"<span class='case-party'><b>{esc(r['role'])}</b>{': ' if r['role'] else ''}{esc(r['name'])}</span>"
            for r in shown_parties
        ) or "<span class='muted'>Nie dodano stron</span>"
        tags_html = ''.join(f"<span class='smart-tag auto' title='{esc(r['reason'])}'>{esc(r['tag'])}</span>" for r in auto_tags)
        tags_html += ''.join(f"<span class='smart-tag'>{esc(r['name'])}</span>" for r in manual_tags)
        if not tags_html:
            tags_html = "<span class='muted'>Brak tagów</span>"

        nearest = []
        seen_nearest=set()
        def add_nearest(d, kind, title):
            d=str(d or '').strip(); title=str(title or '').strip(); kind=str(kind or '').strip()
            if not d or not title: return
            key=(d,re.sub(r"\W+","",title.lower()))
            if key in seen_nearest: return
            seen_nearest.add(key); nearest.append((d,kind,title))
        for t in open_tasks:
            if t['due_date']:
                add_nearest(t['due_date'], row_get(t,'task_type','Zadanie') or 'Zadanie', t['title'])
        for a in alerts:
            add_nearest(a['alert_date'], a['alert_type'], a['title'])
        # Ogólna „najbliższa data” jest fallbackiem. Nie pokazujemy jej drugi raz,
        # jeżeli tego samego dnia jest już konkretny termin/zadanie/alert.
        if c['next_date'] and not any(x[0]==c['next_date'] for x in nearest):
            add_nearest(c['next_date'], 'Termin', c['next_step'] or c['title'])
        nearest = sorted(nearest, key=lambda x: x[0])[:5]
        nearest_html = ''.join(
            f"<div class='smart-date-row {'urgent' if d and d <= date.today().isoformat() else ''}'><span>{fmt_date(d)}</span><div><b>{esc(kind)}</b><small>{esc(title)}</small></div></div>"
            for d, kind, title in nearest
        ) or "<div class='empty'>Brak najbliższych terminów.</div>"

        task_rows=[]
        for t in open_tasks:
            assigned=''
            if t['assigned_name']:
                assigned=f"<span class='task-assignee'>{esc(t['assigned_name'])}</span>"
            due=f"<span class='task-due'>{fmt_date(t['due_date'])}</span>" if t['due_date'] else "<span class='task-due muted'>bez terminu</span>"
            task_rows.append(
                f"<div class='simple-task-row'><form method='post' action='/task/{t['id']}/toggle'>"
                f"<input type='hidden' name='case_id' value='{cid}'><input type='hidden' name='return_to' value='/case/{cid}'>"
                f"<button class='task-check' title='Oznacz jako wykonane'>✓</button></form>"
                f"<div class='simple-task-main'><div><span class='mini-badge'>{esc(row_get(t,'task_type','Zadanie') or 'Zadanie')}</span> <a class='case-link' href='/task/{t['id']}/edit'><b>{esc(t['title'])}</b></a></div>"
                f"<div class='simple-task-meta'>{due}{assigned}</div></div>"
                f"<a class='btn small' href='/task/{t['id']}/edit?return_to=%2Fcase%2F{cid}'>Edytuj</a></div>"
            )
        tasks_html=''.join(task_rows) or "<div class='empty'>Brak otwartych zadań.</div>"
        user_opts='<option value="">— bez przypisania —</option>'+''.join(
            f"<option value='{x['id']}'>{esc(user_display_name(x))}</option>" for x in users
        )
        task_type_opts=''.join(f"<option>{esc(x)}</option>" for x in ["Zadanie","Monit","Termin procesowy","Płatność"])
        work_form='' if readonly else f"""<details class='smart-add'><summary>+ Dodaj zadanie / monit</summary>
        <form method='post' action='/case/{cid}/task' class='form-grid'>
          <input type='hidden' name='return_to' value='/case/{cid}'>
          <div><label>Rodzaj</label><select name='task_type'>{task_type_opts}</select></div>
          <div><label>Termin / data</label><input type='date' name='due_date'></div>
          <div class='full'><label>Co trzeba zrobić?</label><input name='title' required></div>
          <div><label>Wykonawca</label><select name='assigned_user_id'>{user_opts}</select></div>
          <div><label>Priorytet</label><select name='priority'><option value='normal'>Normalny</option><option value='high'>Wysoki</option></select></div>
          <div class='full'><label>Notatka</label><input name='notes'></div>
          <div class='full'><button class='btn primary'>Dodaj</button></div>
        </form></details>"""

        # Czytelna historia grupowana według dnia. Zadania i alerty są poza historią.
        grouped={}
        for x in timeline:
            grouped.setdefault(x['date'] or '',[]).append(x)
        day_parts=[]
        for d in sorted(grouped.keys(), reverse=True):
            rows=[]
            for x in grouped[d]:
                desc=(x.get('description') or '').strip()
                if len(desc)>170: desc=desc[:167]+'…'
                desc_html=f"<small>{esc(desc)}</small>" if desc else ''
                att=''
                if int(x.get('attachment_count') or 0):
                    att=f"<span class='attachment-count'>📎 {int(x['attachment_count'])}</span>"
                href=f"/document/{x['source_id']}/open" if x['source_type']=='document' else f"/case/{cid}?mode=advanced"
                rows.append(f"<a class='timeline-clean-row' href='{href}'><span class='timeline-clean-kind'>{esc(x['kind'])}</span><div><b>{esc(x['title'])}</b>{desc_html}</div>{att}</a>")
            day_parts.append(f"<div class='timeline-day'><div class='timeline-day-date'>{fmt_date(d)}</div><div class='timeline-day-items'>{''.join(rows)}</div></div>")
        timeline_html=''.join(day_parts) or "<div class='empty'>Brak historii sprawy.</div>"

        relation_rows=[]
        for r in links:
            sl=labels.get((r['source_type'],r['source_id']),f"{r['source_type']} #{r['source_id']}")
            tl=labels.get((r['target_type'],r['target_id']),f"{r['target_type']} #{r['target_id']}")
            auto="<span class='mini-badge'>AUTO</span>" if r['auto_created'] else ''
            delete='' if readonly else f"<form method='post' action='/smart-link/{r['id']}/delete' class='inline'><input type='hidden' name='return_to' value='/case/{cid}#relations'><button class='btn small danger'>×</button></form>"
            relation_rows.append(f"<div class='smart-relation'><span>{esc(sl)}</span><b>{esc(r['relation_type'])}</b><span>{esc(tl)}</span>{auto}{delete}</div>")
        relations_html=''.join(relation_rows) or "<div class='empty'>Brak zapisanych powiązań.</div>"
        item_opts=''.join(f"<option value='{esc(t)}:{i}'>{esc(label)}</option>" for (t,i),label in sorted(labels.items(),key=lambda z:z[1].lower()))
        relation_type_opts=''.join(f"<option>{esc(x)}</option>" for x in SMART_RELATION_TYPES)
        relation_form='' if readonly else f"""<details class='smart-add'><summary>+ Dodaj powiązanie</summary><form method='post' action='/case/{cid}/smart-link' class='form-grid'><div><label>Z czego</label><select name='source' required><option value=''>— wybierz —</option>{item_opts}</select></div><div><label>Relacja</label><select name='relation_type'>{relation_type_opts}</select></div><div><label>Z czym</label><select name='target' required><option value=''>— wybierz —</option>{item_opts}</select></div><div class='full'><button class='btn primary'>Dodaj</button></div></form></details>"""

        suggestions_html=''.join(
            f"<div class='deadline-suggestion'><b>{esc(sg['suggested_title'])}</b><div class='small'>{esc(sg['source_text'])}</div><form method='post' action='/deadline-suggestion/{sg['id']}/accept'><input type='hidden' name='return_to' value='/case/{cid}#deadlines'><button class='btn primary small'>Zatwierdź</button></form></div>"
            for sg in suggestions
        ) or "<div class='empty'>Brak terminów do zatwierdzenia.</div>"
        doc_scan=''.join(
            f"<form method='post' action='/document/{d['id']}/suggest-deadlines' class='doc-scan-row'><input type='hidden' name='return_to' value='/case/{cid}#deadlines'><span><b>{esc(d['title'])}</b><small>{esc(d['doc_type'])}</small></span><button class='btn small'>Sprawdź</button></form>"
            for d in docs
        )
        law_html=''.join(
            f"<div class='law-link'><a href='/law/{esc(r['code'])}?q={quote(str(r['article_key'] or ''))}'><b>{esc(r['code'])}{(' · art. '+esc(r['article_key'])) if r['article_key'] else ''}</b></a><span>{esc(r['short_title'])}</span></div>"
            for r in law_links
        ) or "<div class='empty'>Brak przypiętych przepisów.</div>"
        law_act_opts=''.join(f"<option value='{esc(r['code'])}'>{esc(r['code'])} — {esc(r['short_title'])}</option>" for r in law_acts)
        law_form='' if readonly else f"""<details class='smart-add'><summary>+ Przypnij przepis</summary><form method='post' action='/case/{cid}/law-link' class='form-grid'><div><label>Akt</label><select name='code'>{law_act_opts}</select></div><div><label>Artykuł</label><input name='article_key' placeholder='np. 317'></div><div class='full'><button class='btn primary'>Przypnij</button></div></form></details>"""

        readonly_note="<div class='readonly-banner'>Sprawa zakończona — widok tylko do odczytu.</div>" if readonly else ''
        body=f"""{readonly_note}<div class='case-mode-switch'><a class='btn primary' href='/case/{cid}?mode=simple'>Widok prosty</a><a class='btn' href='/case/{cid}?mode=advanced'>Widok zaawansowany</a><a class='btn' href='/case/{cid}/edit'>Edytuj</a></div>
        <section class='smart-case-hero'>
          <div class='case-signature-label'>{esc(sig_kind or 'Sygnatura')}</div><h1>{esc(primary)}</h1>
          <div class='case-parties'>{party_html}</div>
          <h2>{esc(c['title'])}</h2><div class='case-subject'>{esc(c['subject']) or 'Brak opisu przedmiotu sprawy'}</div>
          <div class='smart-tags'>{tags_html}</div>
        </section>
        <div class='smart-summary-grid simple-three'>
          <div class='card smart-summary-card'><div class='section-kicker'>O SPRAWIE</div><p>{esc(summary['description'])}</p></div>
          <div class='card smart-summary-card'><div class='section-kicker'>ETAP</div><p>{esc(summary['stage'])}</p></div>
          <div class='card smart-summary-card'><div class='section-kicker'>NAJBLIŻSZE</div>{nearest_html}<a class='smart-more' href='/calendar?case_id={cid}'>Kalendarz →</a></div>
        </div>
        <section class='card simple-tasks-card'><div class='section-head'><div><div class='section-kicker'>DO ZROBIENIA</div><h2>Otwarte zadania</h2></div><a class='btn small' href='/tasks?show=open'>Wszystkie zadania</a></div>{tasks_html}{work_form}</section>
        <div class='smart-case-layout'>
          <section class='card smart-main'><div class='section-head'><div><div class='section-kicker'>HISTORIA SPRAWY</div><h2>Co już się wydarzyło</h2></div><a class='btn small' href='/case/{cid}?mode=advanced'>Pełna historia</a></div><div class='timeline-clean'>{timeline_html}</div></section>
          <aside class='smart-side compact-side'>
            <details class='card smart-collapsible' id='relations'><summary><b>Co z czego wynika</b><span>{len(links)}</span></summary><div class='smart-collapsible-body'>{relations_html}{relation_form}</div></details>
            <details class='card smart-collapsible' id='deadlines'><summary><b>Terminy z dokumentów</b><span>{len(suggestions)}</span></summary><div class='smart-collapsible-body'><div class='notice subtle'>Program tylko podpowiada jawny termin. Niczego nie tworzy bez zatwierdzenia.</div>{suggestions_html}<details><summary>Sprawdź dokumenty</summary>{doc_scan or '<div class="empty">Brak dokumentów.</div>'}</details></div></details>
            <details class='card smart-collapsible' id='law'><summary><b>Podstawy prawne</b><span>{len(law_links)}</span></summary><div class='smart-collapsible-body'><a class='btn small' href='/law?case_id={cid}'>Otwórz bibliotekę</a>{law_html}{law_form}</div></details>
          </aside>
        </div>"""
        self.send_html(layout(primary,body,'cases'))


    def case_view_advanced(self, cid):
        DOC_STATUSES = self.rk_runtime.DOC_STATUSES
        DOC_TYPES = self.rk_runtime.DOC_TYPES
        EVENT_TYPES = self.rk_runtime.EVENT_TYPES
        RELATION_TYPES = self.rk_runtime.RELATION_TYPES
        STATUS_LABELS = self.rk_runtime.STATUS_LABELS
        audit_description_html = self.rk_runtime.audit_description_html
        audit_target_html = self.rk_runtime.audit_target_html
        badge = self.rk_runtime.badge
        case_read_only = self.rk_runtime.case_read_only
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        display_signature_meta = self.rk_runtime.display_signature_meta
        internal_signature_text = self.rk_runtime.internal_signature_text
        layout = self.rk_runtime.layout
        load_external_signature_map = self.rk_runtime.load_external_signature_map
        primary_signature_fast = self.rk_runtime.primary_signature_fast
        row_get = self.rk_runtime.row_get
        user_display_name = self.rk_runtime.user_display_name
        u=current_request_user(); uid=u['id'] if u else None
        with db() as con:
            c=con.execute("SELECT * FROM cases WHERE id=?",(cid,)).fetchone()
            if not c: return self.send_error(404)
            if uid:
                con.execute("INSERT INTO user_case_recent(user_id,case_id,opened_at) VALUES(?,?,CURRENT_TIMESTAMP) ON CONFLICT(user_id,case_id) DO UPDATE SET opened_at=CURRENT_TIMESTAMP",(uid,cid))
                con.execute("DELETE FROM user_case_recent WHERE user_id=? AND case_id NOT IN (SELECT case_id FROM user_case_recent WHERE user_id=? ORDER BY opened_at DESC LIMIT 30)",(uid,uid))
            parties=con.execute("SELECT * FROM parties WHERE case_id=? ORDER BY id",(cid,)).fetchall()
            events=con.execute("SELECT * FROM events WHERE case_id=? ORDER BY event_date DESC,id DESC",(cid,)).fetchall()
            tasks=con.execute("SELECT * FROM tasks WHERE case_id=? ORDER BY status,CASE WHEN due_date='' THEN 1 ELSE 0 END,due_date,id",(cid,)).fetchall()
            docs=con.execute("SELECT * FROM documents WHERE case_id=? ORDER BY CASE WHEN doc_date='' THEN 1 ELSE 0 END,doc_date DESC,id DESC",(cid,)).fetchall()
            notes=con.execute("SELECT * FROM case_notes WHERE case_id=? ORDER BY created_at DESC,id DESC",(cid,)).fetchall()
            drafts=con.execute("SELECT * FROM writing_projects WHERE case_id=? ORDER BY updated_at DESC,id DESC",(cid,)).fetchall()
            relations=con.execute("""SELECT r.*,s.signature source_signature,s.internal_signature source_internal,s.title source_title,t.signature target_signature,t.internal_signature target_internal,t.title target_title FROM case_relations r JOIN cases s ON s.id=r.source_case_id JOIN cases t ON t.id=r.target_case_id WHERE r.source_case_id=? OR r.target_case_id=? ORDER BY r.id""",(cid,cid)).fetchall()
            all_cases=con.execute("SELECT id,signature,internal_signature,title FROM cases WHERE id<>? ORDER BY signature='',signature,title",(cid,)).fetchall()
            case_tags=con.execute("SELECT t.name FROM case_tags ct JOIN tags t ON t.id=ct.tag_id WHERE ct.case_id=? ORDER BY t.name",(cid,)).fetchall()
            external_signatures=con.execute("SELECT * FROM case_external_signatures WHERE case_id=? ORDER BY label COLLATE NOCASE, id",(cid,)).fetchall()
            users=con.execute("SELECT id,author_name,function,is_active FROM users ORDER BY author_name").fetchall()
            history=con.execute("SELECT * FROM audit_log WHERE case_id=? ORDER BY id DESC LIMIT 30",(cid,)).fetchall()
            process_recent=con.execute("SELECT * FROM process_events WHERE case_id=? ORDER BY CASE WHEN event_date='' THEN 1 ELSE 0 END,event_date DESC,id DESC LIMIT 5",(cid,)).fetchall()
            lead_user=con.execute("SELECT * FROM users WHERE id=?",(c['lead_user_id'],)).fetchone() if c['lead_user_id'] else None
            pinned=bool(con.execute("SELECT 1 FROM user_case_pins WHERE user_id=? AND case_id=?",(uid,cid)).fetchone()) if uid else False
            structured_entities=con.execute("""SELECT ce.*,e.entity_type,e.display_name,e.pesel,e.nip,e.krs FROM case_entities ce JOIN entities e ON e.id=ce.entity_id WHERE ce.case_id=? ORDER BY ce.id""",(cid,)).fetchall()
            all_entities=con.execute("SELECT id,display_name,pesel,nip,krs FROM entities ORDER BY display_name COLLATE NOCASE").fetchall()
            checklist=con.execute("SELECT * FROM case_checklist_items WHERE case_id=? ORDER BY sort_order,id",(cid,)).fetchall()
            checklist_templates=con.execute("SELECT * FROM checklist_templates ORDER BY category,name").fetchall()
            readonly=case_read_only(con,cid)
            sig_ids=[cid]+[x['id'] for x in all_cases]
            sig_ids += [x['source_case_id'] for x in relations] + [x['target_case_id'] for x in relations]
            case_sig_map=load_external_signature_map(con,sig_ids)
        user_map={x['id']:x for x in users}
        task_user_opts='<option value="">— nie przypisano —</option>'+''.join(f"<option value='{x['id']}'>{esc(user_display_name(x))}</option>" for x in users if x['is_active'])
        task_type_opts=''.join(f"<option>{esc(x)}</option>" for x in ["Zadanie","Monit","Termin procesowy","Płatność"])
        doc_task_opts='<option value="">— bez powiązanego zadania / terminu —</option>'+''.join(f"<option value='{x['id']}'>{esc(x['title'])}{(' · '+fmt_date(x['due_date'])) if x['due_date'] else ''}</option>" for x in tasks if x['status']!='done')
        doc_parent_opts='<option value="">— nowe pismo / dokument główny —</option>'+''.join(f"<option value='{x['id']}'>{esc(x['title'])}</option>" for x in docs if not row_get(x,'parent_document_id',None))
        entity_opts='<option value="">— wybierz podmiot —</option>'+''.join(f"<option value='{x['id']}'>{esc(x['display_name'])}{' · PESEL '+esc(x['pesel']) if x['pesel'] else ''}{' · NIP '+esc(x['nip']) if x['nip'] else ''}</option>" for x in all_entities)
        structured_parts=[]
        for x in structured_entities:
            ids=[]
            if x['pesel']: ids.append('PESEL '+x['pesel'])
            if x['nip']: ids.append('NIP '+x['nip'])
            if x['krs']: ids.append('KRS '+x['krs'])
            actions='' if readonly else f"<form method='post' action='/case-entity/{x['id']}/delete' style='display:inline' onsubmit=\"return confirm('Usunąć przypisanie podmiotu do tej sprawy?');\"><button class='btn small danger'>Usuń z tej sprawy</button></form>"
            structured_parts.append(f"<tr><td><a href='/entity/{x['entity_id']}'><b>{esc(x['display_name'])}</b></a><div class='small muted'>{esc(' · '.join(ids))}</div></td><td><span class='entity-role'>{esc(x['role'])}</span></td><td>{esc(x['notes']) or '—'}</td><td>{actions}</td></tr>")
        structured_html=''.join(structured_parts) or '<tr><td colspan=4>Brak podmiotów z kartoteki przypisanych do sprawy.</td></tr>'
        check_parts=[]
        for x in checklist:
            cls='done' if x['is_done'] else ''
            controls='' if readonly else f"<form method='post' action='/checklist/item/{x['id']}/toggle'><button class='btn small'>{'↩' if x['is_done'] else '✓'}</button></form><form method='post' action='/checklist/item/{x['id']}/delete' onsubmit=\"return confirm('Usunąć element checklisty?');\"><button class='btn small danger'>×</button></form>"
            check_parts.append(f"<div class='check-item {cls}'>{controls}<span>{esc(x['label'])}</span></div>")
        checklist_html=''.join(check_parts) or '<div class="empty">Brak checklisty dla tej sprawy.</div>'
        checklist_opts='<option value="">— wybierz szablon —</option>'+''.join(f"<option value='{x['id']}'>{esc(x['name'])}{' · '+esc(x['category']) if x['category'] else ''}</option>" for x in checklist_templates)
        readonly_banner=''
        if c['status']=='closed':
            readonly_banner=f"<div class='readonly-banner'><b>Sprawa zakończona.</b> Możesz ją normalnie edytować. <form method='post' action='/case/{cid}/reopen' style='display:inline' onsubmit=\"return confirm('Przywrócić tę sprawę do aktywnych?');\"><button class='btn primary'>Przywróć do aktywnych</button></form> <a class='btn danger' href='/case/{cid}/delete'>Usuń sprawę</a></div>"
        history_html=''.join(f"<div class='audit-row'><div><b>{esc(row_get(x,'action'))}</b></div><div class='small muted' style='margin:4px 0'>{audit_description_html(row_get(x,'description',row_get(x,'details','')))}</div><div style='margin:5px 0'>{audit_target_html(x)}</div><div class='author'>{esc(row_get(x,'created_at'))} · {esc(row_get(x,'author',row_get(x,'actor','')))}</div></div>" for x in history) or '<div class="empty">Brak historii zmian.</div>'
        lead_text=user_display_name(lead_user) if lead_user else '—'
        pin_char='★' if pinned else '☆'; pin_cls='on' if pinned else ''

        def who(r):
            bits=[]
            if 'created_by' in r.keys() and r['created_by']: bits.append('autor: '+esc(r['created_by']))
            if 'updated_by' in r.keys() and r['updated_by'] and r['updated_by']!=r['created_by']: bits.append('zmiana: '+esc(r['updated_by']))
            return ('<div class="author">'+' · '.join(bits)+'</div>') if bits else ''

        party_parts=[]
        for x in parties:
            party_parts.append(
                f"<tr><td><b>{esc(x['name'])}</b>{who(x)}</td><td>{esc(x['role'])}</td><td>{esc(x['notes'])}</td>"
                f"<td class='nowrap'><a class='btn small' href='/party/{x['id']}/edit'>Edytuj</a> "
                f"<form method='post' action='/party/{x['id']}/delete' style='display:inline' onsubmit=\"return confirm('Przenieść tę osobę do Kosza?')\">"
                f"<input type='hidden' name='case_id' value='{cid}'><button class='btn small danger'>Do kosza</button></form></td></tr>"
            )
        parties_html=''.join(party_parts) or '<tr><td colspan=4>Brak stron.</td></tr>'

        # Oś czasu 2.0: jeden chronologiczny strumień zdarzeń, dokumentów, zadań, notatek i projektów.
        timeline_items=[]
        for x in events:
            controls=(f"<div style='margin-top:6px'><a class='btn small' href='/event/{x['id']}/edit'>Edytuj</a> "
                      f"<form method='post' action='/event/{x['id']}/delete' style='display:inline' onsubmit=\"return confirm('Przenieść to zdarzenie do Kosza?')\"><input type='hidden' name='case_id' value='{cid}'><button class='btn small danger'>Do kosza</button></form></div>")
            html=(f"<div class='event timeline-item' data-kind='event'><div class='event-date'>{fmt_date(x['event_date'])} · {esc(x['event_type'])}</div>"
                  f"<div class='event-title'>{esc(x['title'])}</div><div class='event-desc'>{esc(x['description'])}</div>{who(x)}{controls}</div>")
            timeline_items.append(((x['event_date'] or str(row_get(x,'created_at',''))[:10]),str(row_get(x,'created_at','')),x['id'],'event',html))
        for x in docs:
            ddate=row_get(x,'delivered_date','') or x['received_date'] or x['doc_date'] or str(row_get(x,'created_at',''))[:10]
            phase='Doręczono' if row_get(x,'delivered_date','') else ('Wpłynął dokument' if x['received_date'] else 'Dokument')
            meta=[]
            if row_get(x,'sender',''): meta.append('nadawca: '+esc(row_get(x,'sender','')))
            if row_get(x,'tags',''): meta.append('tagi: '+esc(row_get(x,'tags','')))
            html=(f"<div class='event timeline-item timeline-document' data-kind='document'><div class='event-date'>{fmt_date(ddate)} · {phase} · {esc(x['doc_type'])}</div>"
                  f"<div class='event-title'><a href='/document/{x['id']}/open'>{esc(x['title'])}</a></div><div class='event-desc'>{esc(x['description'])}</div>"
                  f"<div class='small muted'>{' · '.join(meta)}{' · ' if meta else ''}status: {esc(x['doc_status'])}</div>{who(x)}</div>")
            timeline_items.append((ddate,str(row_get(x,'created_at','')),x['id'],'document',html))
        for x in tasks:
            tdate=x['due_date'] or str(row_get(x,'created_at',''))[:10]
            state='Wykonane' if x['status']=='done' else 'Zadanie / termin'
            html=(f"<div class='event timeline-item timeline-task' data-kind='task'><div class='event-date'>{fmt_date(tdate)} · {state}</div>"
                  f"<div class='event-title'><a href='/task/{x['id']}/edit'>{esc(x['title'])}</a></div><div class='event-desc'>{esc(x['notes'])}</div>{who(x)}</div>")
            timeline_items.append((tdate,str(row_get(x,'created_at','')),x['id'],'task',html))
        for x in notes:
            ndate=str(x['created_at'] or '')[:10]
            html=(f"<div class='event timeline-item timeline-note' data-kind='note'><div class='event-date'>{fmt_date(ndate)} · Notatka</div>"
                  f"<div class='event-desc' style='white-space:pre-wrap'>{esc(x['note'])}</div><div class='author'>{esc(x['author'])}</div></div>")
            timeline_items.append((ndate,str(x['created_at'] or ''),x['id'],'note',html))
        for x in drafts:
            pdate=str(x['updated_at'] or x['created_at'] or '')[:10]
            html=(f"<div class='event timeline-item timeline-draft' data-kind='draft'><div class='event-date'>{fmt_date(pdate)} · Projekt pisma · {esc(x['status'])}</div>"
                  f"<div class='event-title'><a href='/draft/{x['id']}'>{esc(x['title'])}</a></div><div class='event-desc'>{esc(x['doc_type'])}</div>{who(x)}</div>")
            timeline_items.append((pdate,str(x['updated_at'] or x['created_at'] or ''),x['id'],'draft',html))
        timeline_items.sort(key=lambda z:(z[0] or '',z[1] or '',z[2]),reverse=True)
        events_html=''.join(x[4] for x in timeline_items) or '<div class="empty">Brak wpisów na osi czasu.</div>'
        timeline_filters="""<div class='timeline-filters'><button type='button' class='btn small primary' data-timeline-filter='all'>Wszystko</button><button type='button' class='btn small' data-timeline-filter='event'>Zdarzenia</button><button type='button' class='btn small' data-timeline-filter='document'>Dokumenty</button><button type='button' class='btn small' data-timeline-filter='task'>Zadania</button><button type='button' class='btn small' data-timeline-filter='draft'>Projekty</button><button type='button' class='btn small' data-timeline-filter='note'>Notatki</button></div>"""

        open_task_parts=[]; done_task_parts=[]
        for x in tasks:
            done=x['status']=='done'
            pri='priority-high' if x['priority']=='high' and not done else ''
            dep=(' · zależność: '+esc(x['depends_on'])) if x['depends_on'] else ''
            note_html=f"<div class='small'>{esc(x['notes'])}</div>" if x['notes'] else ''
            au=user_map.get(x['assigned_user_id']) if x['assigned_user_id'] else None
            assigned_html=f"<div class='small lead-chip'>Wykonawca: {esc(user_display_name(au))}</div>" if au else ''
            deadline_html=''
            if row_get(x,'deadline_base_date',''):
                manual=' · ręcznie skorygowany' if int(row_get(x,'deadline_manual',0) or 0) else ''
                deadline_html=f"<div class='small deadline-meta'>Termin pomocniczo wyliczony: {fmt_date(x['deadline_base_date'])} + {esc(str(row_get(x,'deadline_days','')))} {esc(row_get(x,'deadline_rule',''))}{manual}</div>"
            type_badge=f"<span class='mini-badge'>{esc(row_get(x,'task_type','Zadanie') or 'Zadanie')}</span>"
            item=(
                f"<div class='task {'done compact-done' if done else ''}'><form method='post' action='/task/{x['id']}/toggle'><input type='hidden' name='case_id' value='{cid}'><input type='hidden' name='return_to' value='/case/{cid}?mode=advanced#case-tasks'><button class='task-check' title='{'Przywróć zadanie' if done else 'Oznacz jako wykonane'}'>{'↩' if done else '✓'}</button></form>"
                f"<div style='flex:1'><div>{type_badge} <span class='task-title {pri}'>{esc(x['title'])}</span></div><div class='small muted'>{fmt_date(x['due_date'])}{dep}</div>{assigned_html}{deadline_html}{note_html}{who(x)}"
                f"<div style='margin-top:6px'><a class='btn small' href='/task/{x['id']}/edit?return_to=%2Fcase%2F{cid}%3Fmode%3Dadvanced%23case-tasks'>Edytuj</a></div></div>"
                f"<form method='post' action='/task/{x['id']}/delete' onsubmit=\"return confirm('Przenieść zadanie do Kosza?')\"><input type='hidden' name='case_id' value='{cid}'><input type='hidden' name='return_to' value='/case/{cid}?mode=advanced#case-tasks'><button class='btn small danger'>×</button></form></div>"
            )
            (done_task_parts if done else open_task_parts).append(item)
        open_tasks_html=''.join(open_task_parts) or '<div class="empty">Brak otwartych zadań.</div>'
        done_tasks_html=(f"<details class='done-tasks-details'><summary>Wykonane ({len(done_task_parts)})</summary>{''.join(done_task_parts)}</details>" if done_task_parts else '')
        tasks_html=open_tasks_html+done_tasks_html

        def render_doc_row(x, child=False, parent_title=''):
            file_actions='—'
            if x['stored_name']:
                file_actions=f"<a class='btn small' href='/document/{x['id']}/open'>Otwórz</a> <a class='btn small' href='/document/{x['id']}/download'>Pobierz</a>"
            filename=esc(x['original_name']) if x['original_name'] else 'bez pliku'
            linked=''
            if row_get(x,'linked_task_id',None):
                lt=next((t for t in tasks if t['id']==row_get(x,'linked_task_id')),None)
                if lt:
                    linked=f"<div class='small linked-chip'>↳ zadanie/termin: <a href='/task/{lt['id']}/edit'>{esc(lt['title'])}</a></div>"
            metadata=[]
            if row_get(x,'sender',''): metadata.append('nadawca: '+esc(row_get(x,'sender','')))
            if row_get(x,'document_author',''): metadata.append('autor dokumentu: '+esc(row_get(x,'document_author','')))
            if row_get(x,'tags',''): metadata.append('tagi: '+esc(row_get(x,'tags','')))
            meta_html=("<div class='small muted'>"+' · '.join(metadata)+"</div>") if metadata else ''
            child_hint=(f"<div class='attachment-parent-hint'>Załącznik do: {esc(parent_title)}</div>" if child and parent_title else '')
            kind=("<span class='attachment-label'>↳ Załącznik</span>" if child else f"<span class='pill'>{esc(x['doc_type'])}</span>")
            row_cls=" class='attachment-row'" if child else " class='document-family'"
            title_prefix='📎 ' if child else ''
            return (
                f"<tr{row_cls}><td><b>{'załącznik:' if child else 'dokument:'}</b> {fmt_date(x['doc_date'])}<div class='small muted'><b>wpływ:</b> {fmt_date(x['received_date'])}</div><div class='small muted'><b>doręczenie:</b> {fmt_date(row_get(x,'delivered_date',''))}</div></td>"
                f"<td>{kind}<div><span class='doc-status {'sign' if x['doc_status']=='Do podpisu' else ''}'>{esc(x['doc_status'])}</span></div></td><td><b>{title_prefix}{esc(x['title'])}</b>{child_hint}<div class='small muted'>{esc(x['description'])}</div>{meta_html}{linked}<div class='small muted'>{filename}</div>{who(x)}</td>"
                f"<td>{file_actions}</td><td class='nowrap'><a class='btn small' href='/document/{x['id']}/edit'>Edytuj</a> "
                f"<form method='post' action='/document/{x['id']}/delete' style='display:inline' onsubmit=\"return confirm('Przenieść dokument do Kosza? Plik zostanie zachowany do czasu trwałego usunięcia z Kosza.')\"><input type='hidden' name='case_id' value='{cid}'><button class='btn small danger'>Do kosza</button></form></td></tr>"
            )

        children_by_parent={}
        roots=[]
        ids={x['id'] for x in docs}
        for x in docs:
            pid=int(row_get(x,'parent_document_id',0) or 0)
            if pid and pid in ids:
                children_by_parent.setdefault(pid,[]).append(x)
            else:
                roots.append(x)
        for arr in children_by_parent.values():
            arr.sort(key=lambda x:(int(row_get(x,'attachment_order',0) or 0),x['id']))
        doc_parts=[]
        for root in roots:
            doc_parts.append(render_doc_row(root))
            for child in children_by_parent.get(root['id'],[]):
                doc_parts.append(render_doc_row(child,True,root['title']))
        docs_html=''.join(doc_parts) or '<tr><td colspan=5>Brak dokumentów.</td></tr>'

        ext_sig_parts=[]
        for x in external_signatures:
            ext_sig_parts.append(
                f"<tr><td><b>{esc(x['label'])}</b></td><td><span class='case-link'>{esc(x['signature'])}</span>{who(x)}</td>"
                f"<td class='nowrap'><a class='btn small' href='/external-signature/{x['id']}/edit'>Edytuj</a> "
                f"<form method='post' action='/external-signature/{x['id']}/delete' style='display:inline' onsubmit=\"return confirm('Przenieść tę dodatkową sygnaturę do Kosza?')\"><input type='hidden' name='case_id' value='{cid}'><button class='btn small danger'>Do kosza</button></form></td></tr>"
            )
        external_signatures_html=''.join(ext_sig_parts) or '<tr><td colspan=3>Brak dodatkowych sygnatur.</td></tr>'

        rel_parts=[]; quick=[]
        for x in relations:
            labels=RELATION_TYPES.get(x['relation_type'],(x['relation_type'],x['relation_type']))
            if x['source_case_id']==cid:
                oid=x['target_case_id']; otitle=x['target_title']; lab=labels[0]
                shown = primary_signature_fast(oid, x['target_signature'], case_sig_map)
            else:
                oid=x['source_case_id']; otitle=x['source_title']; lab=labels[1]
                shown = primary_signature_fast(oid, x['source_signature'], case_sig_map)
            osig = shown if shown != 'Bez sygnatury' else ''
            shown=osig or otitle
            quick.append(f"<a class='btn small' href='/case/{oid}'>{esc(lab)} → {esc(shown)}</a>")
            subtitle=f"<div class='small muted'>{esc(otitle)}</div>" if osig else ''
            rel_parts.append(
                f"<tr><td><span class='pill'>{esc(lab)}</span></td><td><a class='case-link' href='/case/{oid}'>{esc(shown)}</a>{subtitle}</td><td>{esc(row_get(x,'note',row_get(x,'notes',''))) or '—'}{who(x)}</td>"
                f"<td class='nowrap'><a class='btn small' href='/relation/{x['id']}/edit'>Edytuj</a> <form method='post' action='/relation/{x['id']}/delete' style='display:inline' onsubmit=\"return confirm('Przenieść to powiązanie do Kosza?')\"><input type='hidden' name='case_id' value='{cid}'><button class='btn small danger'>Do kosza</button></form></td></tr>"
            )
        relations_html=''.join(rel_parts) or '<tr><td colspan=4>Brak powiązanych spraw.</td></tr>'
        quick_html=' '.join(quick) if quick else '<span class="muted small">Brak powiązanych spraw.</span>'

        relation_case_opt_parts=[]
        for x in all_cases:
            opt_primary = primary_signature_fast(x['id'], x['signature'], case_sig_map)
            opt_prefix = '' if opt_primary == 'Bez sygnatury' else opt_primary + ' — '
            internal_suffix = ' · ' + internal_signature_text(x['internal_signature'])
            relation_case_opt_parts.append(f"<option value='{x['id']}'>{esc(opt_prefix+x['title']+internal_suffix)}</option>")
        relation_case_opts=''.join(relation_case_opt_parts)
        relation_type_opts=''.join(f"<option value='{esc(k)}'>{esc(v[0])}</option>" for k,v in RELATION_TYPES.items())
        tags_html=''.join(f"<a class='tag' href='/cases?tag={quote(x['name'])}'>{esc(x['name'])}</a>" for x in case_tags) or '<span class="muted">—</span>'
        note_parts=[]
        for x in notes:
            auth=(' · autor: '+esc(x['author'])) if x['author'] else ''
            note_parts.append(f"<div style='padding:10px 0;border-bottom:1px solid #edf0f3'><div style='white-space:pre-wrap'>{esc(x['note'])}</div><div class='author'>{esc(x['created_at'])}{auth}</div><form method='post' action='/note/{x['id']}/delete' style='margin-top:5px' onsubmit=\"return confirm('Przenieść notatkę do Kosza?');\"><input type='hidden' name='case_id' value='{cid}'><button class='btn small danger'>Do kosza</button></form></div>")
        notes_html=''.join(note_parts) or '<div class="empty">Brak notatek chronologicznych.</div>'
        event_opts=''.join(f"<option>{esc(x)}</option>" for x in EVENT_TYPES)
        doc_opts=''.join(f"<option>{esc(x)}</option>" for x in DOC_TYPES)
        doc_status_opts=''.join(f"<option>{esc(x)}</option>" for x in DOC_STATUSES)
        case_auth=[]
        if c['created_by']: case_auth.append('utworzył: '+esc(c['created_by']))
        if c['updated_by']: case_auth.append('ostatnio zmienił: '+esc(c['updated_by']))
        case_auth_html=f"<div class='author'>{' · '.join(case_auth)}</div>" if case_auth else ''
        main_note=f"<div class='notice' style='margin-top:14px;white-space:pre-wrap'>{esc(c['notes'])}</div>" if c['notes'] else ''
        relation_form='<div class="empty">Najpierw dodaj drugą sprawę.</div>'
        if all_cases:
            relation_form=(f"<form method='post' action='/case/{cid}/relation' class='form-grid' style='margin-top:12px'><div><label>Rodzaj relacji</label><select name='relation_type'>{relation_type_opts}</select></div><div><label>Powiązana sprawa</label><select name='target_case_id' required>{relation_case_opts}</select></div><div class='full'><label>Notatka</label><input name='note'></div><div class='full'><button class='btn primary'>Dodaj powiązanie</button></div></form>")

        shown_sig, shown_kind = display_signature_meta(cid, c['signature'], c['internal_signature'])
        primary = primary_signature_fast(cid, c['signature'], case_sig_map)
        next_complete_html=(f"<form method='post' action='/case/{cid}/next-action/complete' class='inline-form'><button class='btn success' type='submit'>✓ Oznacz jako wykonane</button></form>" if (c['next_step'] and not readonly) else '')
        body=f"""
        <div class='case-hero'><div class='case-hero-main'><div class='eyebrow'>KARTA SPRAWY</div><h1>{esc(primary)}</h1><div class='case-subject'>{esc(c['subject']) or esc(c['title'])}</div><div class='case-hero-meta'>{esc(internal_signature_text(c['internal_signature']))} · {esc(c['title'])} · klient: <b>{esc(c['client']) or '—'}</b></div></div><div class='case-control-bar'>
          <form method='post' action='/case/{cid}/pin'><button class='pin-btn {pin_cls}' title='Przypnij / odepnij'>{pin_char}</button></form>{badge(c['status'])}
          <a class='btn' href='/case/{cid}/export'>PDF / wyciąg</a><a class='btn' href='/case/{cid}/export/package'>Eksport pełnej sprawy</a><a class='btn primary-soft' href='/case/{cid}/history'>Historia sprawy</a><a class='btn' href='/case/{cid}/access'>Uprawnienia</a>{'' if readonly else f"<a class='btn' href='/draft/new?case_id={cid}'>+ Projekt pisma</a><a class='btn' href='/case/{cid}/edit'>Edytuj dane</a>"}
          <form method='post' action='/case/{cid}/duplicate' onsubmit="return confirm('Utworzyć nową sprawę na podstawie tej? Sygnatury, dokumenty i historia nie będą kopiowane.');"><button class='btn'>Duplikuj sprawę</button></form>
        </div></div><div class='case-nav-strip'><a href='#case-overview'>Pulpit sprawy</a><a href='/case/{cid}/history#process'>Historia procesu</a><a href='#documents'>Dokumenty</a><a href='#case-tasks'>Zadania</a><a href='#case-people'>Osoby</a><a href='#case-notes'>Notatki</a><a href='/case/{cid}/history#activity'>Historia sprawy</a></div><div id='rkCaseContext' data-case-id='{cid}'></div>{readonly_banner}
        <div class='case-summary-grid'>
          <div class='case-summary-item'><div class='k'>Klient</div><div class='v'>{esc(c['client']) or '—'}</div></div>
          <div class='case-summary-item'><div class='k'>Prowadzący</div><div class='v'>{esc(lead_text)}</div></div>
          <div class='case-summary-item'><div class='k'>Status</div><div class='v'>{esc(STATUS_LABELS.get(c['status'],c['status']))}</div></div>
          <div class='case-summary-item'><div class='k'>Czekamy na</div><div class='v'>{esc(c['waiting_for']) or '—'}</div></div>
          <div class='case-summary-item'><div class='k'>Najbliższa data</div><div class='v'>{fmt_date(c['next_date'])}</div></div>
          <div class='case-summary-item'><div class='k'>Następna czynność</div><div class='v' title='{esc(c['next_step'])}'>{esc(c['next_step']) or '—'}</div></div>
        </div>
        {'' if readonly else f"<div class='card next-action-card'><div class='section-head'><div><div class='section-kicker'>NASTĘPNY RUCH</div><h2>Co dalej w tej sprawie?</h2></div><a class='btn small' href='/deadline'>Kalkulator terminu</a></div><form method='post' action='/case/{cid}/next-action' class='form-grid'><div class='full'><label>Następna czynność</label><input name='next_step' value='{esc(c['next_step'])}' placeholder='np. złożyć odpowiedź na zażalenie'></div><div><label>Data / termin</label><input type='date' name='next_date' value='{esc(c['next_date'])}'></div><div><label>Czekamy na</label><input name='waiting_for' value='{esc(c['waiting_for'])}' placeholder='np. sąd / klient / organ'></div><div class='full'><button class='btn primary'>Zapisz następny ruch</button></div></form>{next_complete_html}</div>"}
        <div class='card' style='margin-bottom:16px'><b>Przejdź do spraw powiązanych:</b> <span style='margin-left:8px'>{quick_html}</span></div>
        <div class='grid' id='case-overview'>
          <div class='card span8'><h2>Najważniejsze informacje</h2><table><tr><th>Sygnatura sądowa</th><td>{esc(c['signature']) or '—'}</td></tr><tr><th>Sygnatura wewnętrzna</th><td>{esc(c['internal_signature']) or '—'}</td></tr><tr><th>Klient / zlecający</th><td><b>{esc(c['client']) or '—'}</b></td></tr><tr><th>Prowadzący</th><td>{esc(lead_text)}</td></tr><tr><th>Czekamy na</th><td>{esc(c['waiting_for']) or '—'}</td></tr><tr><th>Tagi</th><td>{tags_html}</td></tr><tr class='important-row'><th>Czego dotyczy sprawa?</th><td><b>{esc(c['subject']) or esc(c['title'])}</b></td></tr><tr><th>Sąd</th><td>{esc(c['court']) or '—'} {('· '+esc(c['department'])) if c['department'] else ''}</td></tr><tr><th>Kategoria</th><td>{esc(c['category']) or '—'}</td></tr><tr><th>Następny krok</th><td><b>{esc(c['next_step']) or '—'}</b></td></tr><tr><th>Najbliższa data</th><td>{fmt_date(c['next_date'])}</td></tr></table>{main_note}{case_auth_html}</div>
          <div class='card span12' id='case-people'><div class='section-head'><div><h2>Osoby i podmioty sprawy</h2><div class='small muted'>Strukturalna kartoteka osób i firm — wykorzystywana także do kontroli konfliktu interesów.</div></div><a class='btn small' href='/entities'>Kartoteka</a></div><table><tr><th>Podmiot</th><th>Rola</th><th>Notatka</th><th></th></tr>{structured_html}</table>{'' if readonly else f"<details><summary>+ Przypisz podmiot z kartoteki</summary><form method='post' action='/case/{cid}/entity' class='form-grid' style='margin-top:12px'><div><label>Podmiot</label><select name='entity_id' required>{entity_opts}</select></div><div><label>Rola</label><input name='role' required placeholder='np. Klient, Przeciwnik, Świadek'></div><div class='full'><label>Notatka</label><input name='notes'></div><div class='full'><button class='btn primary'>Sprawdź konflikt i przypisz</button></div></form></details>"}</div>
          <div class='card span4'><h2>Strony / uczestnicy — wpisy tekstowe</h2><table>{parties_html}</table>{'' if readonly else f"<details><summary>+ Dodaj wpis tekstowy</summary><form method='post' action='/case/{cid}/party' class='form-grid' style='margin-top:12px'><div><label>Imię i nazwisko</label><input name='name' required></div><div><label>Rola</label><input name='role'></div><div class='full'><label>Notatka</label><input name='notes'></div><div class='full'><button class='btn primary'>Dodaj</button></div></form></details>"}</div>
          <div class='card span12'><h2>Sygnatury innych organów</h2><div class='small muted' style='margin-bottom:10px'>Dodaj dowolną liczbę oznaczeń spoza sygnatury sądowej.</div><table><tr><th>Nazwa / organ</th><th>Sygnatura / numer</th><th></th></tr>{external_signatures_html}</table><details><summary>+ Dodaj dodatkową sygnaturę</summary><form method='post' action='/case/{cid}/external-signature' class='form-grid' style='margin-top:12px'><div><label>Nazwa pola *</label><input name='label' required placeholder='np. Sygnatura prokuratury'></div><div><label>Sygnatura / numer *</label><input name='signature' required></div><div class='full'><button class='btn primary'>Dodaj sygnaturę</button></div></form></details></div>
          <div class='card span12'><h2>Powiązane sprawy</h2><table><tr><th>Relacja</th><th>Sprawa</th><th>Notatka / autor</th><th></th></tr>{relations_html}</table><details><summary>+ Połącz z inną sprawą</summary>{relation_form}</details></div>
          <div class='card span12 process-preview-card'><div class='section-head'><div><div class='section-kicker'>PRZEBIEG POSTĘPOWANIA</div><h2>Historia procesu</h2><div class='small muted'>Najważniejsze zdarzenia procesowe — osobno od technicznej historii zmian.</div></div><a class='btn primary-soft' href='/case/{cid}/history#process'>Otwórz pełną historię procesu</a></div><div class='process-preview'>{''.join(f"<div class='process-preview-row'><span>{fmt_date(x['event_date'])}</span><b>{esc(x['title'])}</b><em>{'✓' if x['status']=='done' else '○'}</em></div>" for x in process_recent) or '<div class="empty">Brak wpisów procesowych. Dodaj je w Historii sprawy.</div>'}</div></div>
          <div class='card span7'><div class='section-head'><div><h2>Oś czasu pracy</h2><div class='small muted'>Codzienna praca kancelarii: dokumenty, zadania, notatki i projekty.</div></div></div>{timeline_filters}<div class='timeline'>{events_html}</div><details><summary>+ Dodaj zdarzenie</summary><form method='post' action='/case/{cid}/event' class='form-grid' style='margin-top:12px'><div><label>Data</label><input type='date' name='event_date' value='{date.today().isoformat()}'></div><div><label>Typ</label><select name='event_type'>{event_opts}</select></div><div class='full'><label>Tytuł</label><input name='title' required></div><div class='full'><label>Opis</label><textarea name='description'></textarea></div><div class='full'><button class='btn primary'>Dodaj</button></div></form></details></div>
          <details class='card span5 module-card' id='case-tasks'><summary class='module-summary'><span><b>Zadania</b><small>Domyślnie tylko otwarte; wykonane są schowane niżej</small></span><span class='module-open-label'>Otwórz</span></summary><div class='module-body'>{tasks_html}<details class='add-panel nested'><summary>+ Dodaj zadanie / monit</summary><form method='post' action='/case/{cid}/task' class='form-grid' style='margin-top:12px'><input type='hidden' name='return_to' value='/case/{cid}?mode=advanced#case-tasks'><div><label>Rodzaj</label><select name='task_type'>{task_type_opts}</select></div><div><label>Termin</label><input type='date' name='due_date'></div><div class='full'><label>Co trzeba zrobić?</label><input name='title' required></div><div><label>Priorytet</label><select name='priority'><option value='normal'>Normalny</option><option value='high'>Wysoki</option></select></div><div><label>Wykonawca</label><select name='assigned_user_id'>{task_user_opts}</select></div><div class='full'><label>Zależność / czekamy na</label><input name='depends_on'></div><div class='full'><label>Notatki</label><textarea name='notes'></textarea></div><div class='full'><button class='btn primary'>Dodaj</button></div></form></details></div></details>
          <div class='card span12'><div class='section-head'><div><h2>Kontrola kompletności</h2><div class='small muted'>Checklista sprawy — można zastosować szablon odpowiedni do kategorii albo dodawać własne elementy.</div></div><a class='btn small' href='/checklists'>Szablony</a></div>{checklist_html}{'' if readonly else f"<details class='add-panel nested'><summary>+ Dodaj / zastosuj checklistę</summary><div class='form-grid' style='margin-top:12px'><form method='post' action='/case/{cid}/checklist/apply'><label>Zastosuj szablon</label><select name='template_id' required>{checklist_opts}</select><button class='btn'>Zastosuj</button></form><form method='post' action='/case/{cid}/checklist/add'><label>Dodaj własny element</label><input name='label' required placeholder='np. Potwierdzenie opłaty'><button class='btn'>Dodaj</button></form></div></details>"}</div>
          <details class='card span12 module-card' id='documents'><summary class='module-summary'><span><b>Dokumenty</b><small>Dokumenty, pisma i załączniki tej sprawy</small></span><span class='module-open-label'>Otwórz</span></summary><div class='module-body'><div class='section-head'><div><h2>Dokumenty 2.0</h2><div class='small muted'>Metadane, status, doręczenie, tagi i powiązanie z terminem/zadaniem.</div></div><a class='btn small' href='/documents?q={quote(c['internal_signature'] or c['signature'] or c['title'])}'>Otwórz teczkę dokumentów</a></div><table><tr><th>Daty</th><th>Rodzaj</th><th>Dokument / autor</th><th>Plik</th><th></th></tr>{docs_html}</table>{'' if readonly else f"<details class='add-panel nested'><summary>+ Podepnij dokument</summary><form method='post' enctype='multipart/form-data' action='/case/{cid}/document' class='form-grid' style='margin-top:12px'><div><label>Data dokumentu</label><input type='date' name='doc_date'></div><div><label>Data wpływu</label><input type='date' name='received_date'></div><div><label>Data doręczenia</label><input type='date' name='delivered_date'></div><div><label>Rodzaj</label><select name='doc_type'>{doc_opts}</select></div><div><label>Status dokumentu</label><select name='doc_status'>{doc_status_opts}</select></div><div><label>Nadawca</label><input name='sender'></div><div><label>Autor dokumentu</label><input name='document_author'></div><div><label>Tagi</label><input name='tags' placeholder='np. dowód, odpowiedź, pilne'></div><div class='full'><label>Dodaj jako</label><select name='parent_document_id'>{doc_parent_opts}</select><div class='small muted'>Jeżeli wybierzesz istniejące pismo, nowy dokument stanie się jego załącznikiem.</div></div><div class='full'><label>Powiązane zadanie / termin</label><select name='linked_task_id'>{doc_task_opts}</select></div><div class='full'><label>Tytuł *</label><input id='newDocTitle' name='title' required></div><div class='full'><label>Opis</label><input name='description'></div><div class='full'><label>Pismo / dokument główny (opcjonalnie)</label><input type='file' name='file'><label style='font-weight:500'><input style='width:auto' type='checkbox' name='allow_duplicate' value='1'> Zezwól na identyczny plik, jeśli świadomie chcę duplikat</label></div><div class='full'><label>Załączniki do tego pisma</label><input type='file' name='attachments[]' multiple><div class='small muted'>Możesz wskazać kilka plików naraz. Program zapisze je pod dokumentem głównym.</div></div><div class='full'><button class='btn primary'>Dodaj dokument</button></div></form></details>"}</div></details>
          <details class='card span12 module-card' id='case-notes'><summary class='module-summary'><span><b>Notatki</b><small>Chronologiczne notatki kancelarii</small></span><span class='module-open-label'>Otwórz</span></summary><div class='module-body'>{notes_html}<details><summary>+ Dodaj notatkę</summary><form method='post' action='/case/{cid}/note' style='margin-top:12px'><label>Treść notatki</label><textarea name='note' required></textarea><button class='btn primary'>Dodaj notatkę</button></form></details></div></details>
          <div class='card span12'><div class='section-head'><div><h2>Historia zmian tej sprawy</h2><div class='small muted'>Kto, kiedy i co zmienił. Powtarzające się autosave są scalane.</div></div><a class='btn small' href='/history?case_id={cid}'>Pełna historia</a></div>{history_html}</div>
        </div>"""
        self.send_html(layout(primary if shown_sig != 'Bez sygnatury' else c['title'],body,'cases'))


    def case_edit(self,cid):
        STATUS_LABELS = self.rk_runtime.STATUS_LABELS
        category_form = self.rk_runtime.category_form
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        user_display_name = self.rk_runtime.user_display_name
        with db() as con:
            c=con.execute("SELECT * FROM cases WHERE id=?",(cid,)).fetchone()
            tags=', '.join(r['name'] for r in con.execute("SELECT t.name FROM case_tags ct JOIN tags t ON t.id=ct.tag_id WHERE ct.case_id=? ORDER BY t.name",(cid,)).fetchall()) if c else ''
            users=con.execute("SELECT id,author_name,function FROM users WHERE is_active=1 ORDER BY author_name").fetchall()
            category_field=category_form(con,cid)
        if not c: return self.send_error(404)
        opts=''.join(f"<option value='{k}' {'selected' if c['status']==k else ''}>{v}</option>" for k,v in STATUS_LABELS.items())
        lead_opts='<option value="">— nie przypisano —</option>'+''.join(f"<option value='{u['id']}' {'selected' if c['lead_user_id']==u['id'] else ''}>{esc(user_display_name(u))}</option>" for u in users)
        reopen=(f"<form method='post' action='/case/{cid}/reopen' style='display:inline' onsubmit=\"return confirm('Przywrócić tę sprawę do aktywnych?');\"><button class='btn primary'>Przywróć do aktywnych</button></form>" if c['status']=='closed' else '')
        body=f"""<div class='topbar'><div><h1>Edytuj sprawę</h1><div class='sub'>{esc(c['title'])}</div></div><div>{reopen}</div></div><div class='card'><form method='post' action='/case/{cid}/update' class='form-grid' data-autosave='1'>
        <div><label>Sygnatura sądowa</label><input name='signature' value='{esc(c['signature'])}'></div><div><label>Sygnatura wewnętrzna</label><input name='internal_signature' value='{esc(c['internal_signature'])}'></div>
        <div class='full'><label>Nazwa sprawy * <span class='help-dot' title='Krótka nazwa robocza sprawy'>?</span></label><input name='title' required value='{esc(c['title'])}'></div><div class='full'><label>Klient / zlecający</label><input name='client' value='{esc(c['client'])}'></div>
        <div><label>Prowadzący sprawę</label><select name='lead_user_id'>{lead_opts}</select></div><div><label>Status</label><select name='status'>{opts}</select></div>
        <div class='full'><label>Czekamy na / powód oczekiwania</label><input name='waiting_for' value='{esc(c['waiting_for'])}' placeholder='np. sąd, klient, przeciwnik, urząd'></div>
        <div><label>Sąd</label><input name='court' value='{esc(c['court'])}'></div><div><label>Wydział</label><input name='department' value='{esc(c['department'])}'></div>{category_field}<input type='hidden' name='category' value='{esc(c['category'])}'><div><label>Najbliższa data</label><input type='date' name='next_date' value='{esc(c['next_date'])}'></div>
        <div class='full'><label>Tagi</label><input name='tags' value='{esc(tags)}'></div><div class='full important-field'><label>Czego dotyczy sprawa? / Przedmiot <span class='help-dot' title='Opis widoczny na pulpicie i karcie sprawy'>?</span></label><input name='subject' value='{esc(c['subject'])}' placeholder='np. alimenty, zapłata, rozwód, odszkodowanie'></div><div class='full'><label>Następny krok</label><input name='next_step' value='{esc(c['next_step'])}'></div><div class='full'><label>Notatki</label><textarea name='notes'>{esc(c['notes'])}</textarea></div><div class='full'><button class='btn primary'>Zapisz</button> <a class='btn' href='/case/{cid}'>Wróć</a></div></form></div>
        <br><div class='card danger-zone'><h2>Usuwanie sprawy</h2><p class='muted'>Przed operacją program automatycznie tworzy pełny snapshot danych. Usunięcie wymaga dodatkowego potwierdzenia.</p><a class='btn danger' href='/case/{cid}/delete'>Przejdź do bezpiecznego usuwania</a></div>"""
        body += f'<div class="card"><a class="btn primary" href="/case/{cid}/phases">＋ Etapy równoległe (np. proces + mediacja)</a></div>'
        self.send_html(layout('Edycja',body,'cases'))


    def case_update(self,cid,f):
        STATUS_LABELS = self.rk_runtime.STATUS_LABELS
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        check_case_form = self.rk_runtime.check_case_form
        db = self.rk_runtime.db
        describe_changes = self.rk_runtime.describe_changes
        layout = self.rk_runtime.layout
        save_categories = self.rk_runtime.save_categories
        set_case_tags = self.rk_runtime.set_case_tags
        user_display_name = self.rk_runtime.user_display_name
        try:
            check_case_form(f, STATUS_LABELS, new=False)
        except ValueError as exc:
            return self.send_html(layout('Sprawdź dane sprawy',
                f'<div class="card friendly-error"><h1>Nie zapisano zmian</h1><p>{esc(str(exc))}</p>'
                f'<a class="btn" href="/case/{cid}/edit">Wróć do edycji</a></div>',
                'cases'),400)
        keys=['signature','internal_signature','client','title','court','department','category','subject','status','waiting_for','next_step','next_date','notes']
        vals=[f.get(k,'').strip() for k in keys]; author=self.current_author(f)
        try: lead=int(f.get('lead_user_id','') or 0) or None
        except ValueError: lead=None
        new_values=dict(zip(keys,vals))
        labels={
            'signature':'Sygnatura sądowa','internal_signature':'Sygnatura wewnętrzna','client':'Klient / zlecający',
            'title':'Nazwa sprawy','court':'Sąd','department':'Wydział','category':'Kategoria','subject':'Czego dotyczy sprawa',
            'status':'Status','waiting_for':'Czekamy na','next_step':'Następny krok','next_date':'Najbliższa data','notes':'Notatki'
        }
        with db() as con:
            old=con.execute("SELECT * FROM cases WHERE id=?",(cid,)).fetchone()
            if not old: return self.send_error(404)
            old_tags=[r['name'] for r in con.execute("SELECT t.name FROM case_tags ct JOIN tags t ON t.id=ct.tag_id WHERE ct.case_id=? ORDER BY t.name",(cid,)).fetchall()]
            new_tags=parse_tags(f.get('tags',''))
            details=describe_changes(old,new_values,labels,compact_fields={'notes'})
            if old['lead_user_id'] != lead:
                old_lead=con.execute("SELECT author_name,function FROM users WHERE id=?",(old['lead_user_id'],)).fetchone() if old['lead_user_id'] else None
                new_lead=con.execute("SELECT author_name,function FROM users WHERE id=?",(lead,)).fetchone() if lead else None
                line=f"• Prowadzący: {_change_value(user_display_name(old_lead) if old_lead else '—')} → {_change_value(user_display_name(new_lead) if new_lead else '—')}"
                details=(details+'\n'+line).strip()
            if old_tags != sorted(new_tags, key=str.casefold):
                line=f"• Tagi: {_change_value(', '.join(old_tags))} → {_change_value(', '.join(new_tags))}"
                details=(details+'\n'+line).strip()
            con.execute("UPDATE cases SET signature=?,internal_signature=?,client=?,title=?,court=?,department=?,category=?,subject=?,status=?,waiting_for=?,next_step=?,next_date=?,notes=?,lead_user_id=?,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(*vals,lead,author,cid))
            set_case_tags(con,cid,f.get('tags',''))
            changes=save_categories(con,cid,f)
            if changes and changes[0]!=changes[1]:
                audit(con,cid,'case',cid,'Zmieniono kategorie sprawy',
                      ', '.join(changes[0])+' → '+', '.join(changes[1]),author)
            if details:
                audit(con,cid,'case',cid,'Edytowano dane sprawy',details,author)
        self._rk_autosave_committed=True
        self.redirect(f'/case/{cid}')


    def case_delete_confirm(self,cid,message=''):
        STATUS_LABELS = self.rk_runtime.STATUS_LABELS
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        with db() as con:
            c=con.execute('SELECT * FROM cases WHERE id=?',(cid,)).fetchone()
            if not c: return self.send_error(404)
            counts={
                'Dokumenty':con.execute('SELECT COUNT(*) FROM documents WHERE case_id=?',(cid,)).fetchone()[0],
                'Zadania':con.execute('SELECT COUNT(*) FROM tasks WHERE case_id=?',(cid,)).fetchone()[0],
                'Historia i zdarzenia':con.execute('SELECT (SELECT COUNT(*) FROM events WHERE case_id=?)+(SELECT COUNT(*) FROM process_events WHERE case_id=?)',(cid,cid)).fetchone()[0],
                'Osoby / podmioty':con.execute('SELECT (SELECT COUNT(*) FROM parties WHERE case_id=?)+(SELECT COUNT(*) FROM case_entities WHERE case_id=?)',(cid,cid)).fetchone()[0],
                'Powiązania':con.execute('SELECT COUNT(*) FROM case_relations WHERE source_case_id=? OR target_case_id=?',(cid,cid)).fetchone()[0],
            }
        status=STATUS_LABELS.get(c['status'],c['status'])
        msg=f"<div class='error'>{esc(message)}</div>" if message else ''
        count_rows=''.join(f"<tr><th>{esc(label)}</th><td>{int(value)}</td></tr>" for label,value in counts.items())
        closed_note='' if c['status']=='closed' else "<div class='error'><b>Najpierw oznacz sprawę jako zakończoną.</b> Aktywnej sprawy nie można trwale usunąć.</div>"
        disabled=' disabled' if c['status']!='closed' else ''
        who=current_request_user()
        if not who or who['role']!='admin':
            disabled=' disabled'
            closed_note += '<div class="error">Trwałe usuwanie spraw jest dostępne tylko dla administratora.</div>'
        body=f"""<div class='topbar'><div><h1>Usuń sprawę</h1><div class='sub'>{esc(c['signature'] or c['internal_signature'] or c['title'])}</div></div><a class='btn' href='/case/{cid}'>← Wróć</a></div>{msg}{closed_note}
        <div class='grid'><div class='card span7 danger-zone'><h2>Operacja nieodwracalna</h2><p>Usunięta zostanie sprawa <b>{esc(c['title'])}</b> wraz z danymi przypisanymi wyłącznie do niej. Status: <b>{esc(status)}</b>.</p><p><b>Przed usunięciem program automatycznie zapisze pełny snapshot</b> bazy, dokumentów i projektów pism w katalogu danych programu.</p><form method='post' action='/case/{cid}/delete'><label>Wpisz dokładnie <b>USUŃ</b></label><input name='confirmation' autocomplete='off' required><label style='font-weight:500'><input style='width:auto' type='checkbox' name='acknowledge' value='1' required> Potwierdzam, że chcę trwale usunąć tę sprawę.</label><button class='btn danger'{disabled}>Utwórz snapshot i usuń sprawę</button></form></div><div class='card span5'><h2>Zawartość sprawy</h2><table>{count_rows}</table><p class='small muted'>Powiązania z innymi sprawami zostaną usunięte. Wspólne rekordy osób w Kartotece pozostaną bez zmian.</p></div></div>"""
        self.send_html(layout('Bezpieczne usuwanie sprawy',body,'cases'))


    def case_delete(self,cid,f):
        DATA_DIR = self.rk_runtime.DATA_DIR
        FILES_DIR = self.rk_runtime.FILES_DIR
        assert_deleted_case_integrity = self.rk_runtime.assert_deleted_case_integrity
        atomic_write_bytes = self.rk_runtime.atomic_write_bytes
        create_data_snapshot_zip = self.rk_runtime.create_data_snapshot_zip
        db = self.rk_runtime.db
        delete_case_dependencies = self.rk_runtime.delete_case_dependencies
        immutable_audit = self.rk_runtime.immutable_audit
        layout = self.rk_runtime.layout
        log_app_exception = self.rk_runtime.log_app_exception
        preflight_case_delete = self.rk_runtime.preflight_case_delete
        vault_file_path = self.rk_runtime.vault_file_path
        verify_backup_snapshot = self.rk_runtime.verify_backup_snapshot
        if not self.require_admin(): return
        with db() as con:
            shared=con.execute("SELECT 1 FROM documents d JOIN document_case_links l ON l.document_id=d.id WHERE d.case_id=? LIMIT 1",(cid,)).fetchone()
            if shared:
                return self.send_html(layout("Sprawa z dokumentami współdzielonymi",
                    "<div class='card'><h1>Nie można usunąć sprawy źródłowej</h1>"
                    "<p>Najpierw odłącz dokumenty współdzielone w ich kartach. Nie usunięto żadnych danych.</p></div>",
                    "cases"),409)
        with db() as con:
            c=con.execute('SELECT * FROM cases WHERE id=?',(cid,)).fetchone()
        if not c: return self.send_error(404)
        if c['status']!='closed':
            return self.case_delete_confirm(cid,'Aktywnej sprawy nie można trwale usunąć. Najpierw ustaw status „Zakończona”.')
        if (f.get('confirmation','') or '').strip()!='USUŃ' or f.get('acknowledge')!='1':
            return self.case_delete_confirm(cid,'Nie potwierdzono usunięcia. Wpisz dokładnie „USUŃ” i zaznacz pole potwierdzenia.')
        # Zweryfikuj powiązania w SAVEPOINT — bez trwałych zmian.
        try:
            with db() as con:
                preflight_case_delete(con,cid,delete_case_dependencies)
        except (sqlite3.Error,ValueError) as exc:
            log_app_exception(f'/case/{cid}/preflight',exc)
            return self.case_delete_confirm(cid,
                f'Nie można bezpiecznie usunąć tej sprawy. Dane pozostały bez zmian. {exc}')

        # Usunięcie całej sprawy omija zwykły Kosz, dlatego najpierw powstaje
        # kompletny, przenośny snapshot możliwy do odtworzenia z ekranu Recovery.
        try:
            raw,snapshot_name=create_data_snapshot_zip()
        except (OSError,RuntimeError,sqlite3.Error) as exc:
            log_app_exception(f'/case/{cid}/snapshot',exc)
            return self.case_delete_confirm(cid,f'Nie udało się utworzyć pełnej kopii. Usuwanie przerwano: {exc}')
        backup_dir=DATA_DIR/'backup_przed_usunieciem_sprawy'
        backup_dir.mkdir(parents=True,exist_ok=True)
        backup_path=backup_dir/f"sprawa_{cid}_{snapshot_name}"
        try:
            atomic_write_bytes(backup_path,raw)
            if not backup_path.is_file() or backup_path.stat().st_size!=len(raw):
                raise RuntimeError('Zapis kopii nie jest kompletny.')
            verify_backup_snapshot(backup_path,raw)
        except (OSError,RuntimeError) as exc:
            log_app_exception(f'/case/{cid}/save-snapshot',exc)
            return self.case_delete_confirm(cid,f'Nie zapisano kompletnego snapshotu. Sprawa nie została usunięta: {exc}')

        author=self.current_author(f); folder=FILES_DIR/f"sprawa_{cid}"
        try:
            with db() as con:
                vault_names=[r[0] for r in con.execute(
                    'SELECT stored_name FROM dev3_vault_files WHERE case_id=?',(cid,))]
                immutable_audit(con,None,'case',cid,'Trwale usunięto sprawę po wykonaniu snapshotu',
                                f"{c['title']} · kopia: {backup_path.name}",author)
                delete_case_dependencies(con,cid)
                assert_deleted_case_integrity(con,cid)
        except (sqlite3.Error,ValueError) as exc:
            log_app_exception(f'/case/{cid}/delete-db',exc)
            return self.case_delete_confirm(cid,
                f'Baza zablokowała usunięcie powiązanych danych. Cofnięto zmiany. Snapshot: {backup_path.name}. Szczegóły: {exc}')
        for stored in vault_names:
            try:vault_file_path(FILES_DIR,stored).unlink(missing_ok=True)
            except (OSError,ValueError) as exc:log_app_exception(f'/case/{cid}/delete-vault',exc)
        if folder.exists():
            try: shutil.rmtree(folder)
            except Exception as exc: log_app_exception(f'/case/{cid}/delete-files',exc)
        self.redirect("/cases?deleted=1")


    def case_pin_toggle(self,cid,f):
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        u=current_request_user()
        if not u: return self.redirect(f'/case/{cid}')
        with db() as con:
            if con.execute("SELECT 1 FROM user_case_pins WHERE user_id=? AND case_id=?",(u['id'],cid)).fetchone():
                con.execute("DELETE FROM user_case_pins WHERE user_id=? AND case_id=?",(u['id'],cid))
            else:
                con.execute("INSERT OR IGNORE INTO user_case_pins(user_id,case_id) VALUES(?,?)",(u['id'],cid))
        ref=self.headers.get('Referer','')
        self.redirect(urlparse(ref).path + (('?' + urlparse(ref).query) if urlparse(ref).query else '') if ref else f'/case/{cid}')


    def case_duplicate(self,cid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        a=self.current_author(f)
        with db() as con:
            c=con.execute("SELECT * FROM cases WHERE id=?",(cid,)).fetchone()
            if not c: return self.send_error(404)
            title=(c['title']+' — kopia')[:300]
            cur=con.execute("""INSERT INTO cases(signature,internal_signature,client,title,court,department,category,subject,status,waiting_for,next_step,next_date,notes,lead_user_id,created_by,updated_by)
                VALUES('','',?,?,?,?,?,?, 'active','','','',?, ?,?,?)""",(c['client'],title,c['court'],c['department'],c['category'],c['subject'],c['notes'],c['lead_user_id'],a,a))
            new_id=cur.lastrowid
            for t in con.execute("SELECT tag_id FROM case_tags WHERE case_id=?",(cid,)).fetchall():
                con.execute("INSERT OR IGNORE INTO case_tags(case_id,tag_id) VALUES(?,?)",(new_id,t['tag_id']))
            audit(con,new_id,'case',new_id,'Utworzono przez duplikowanie',f"Na podstawie sprawy #{cid}: {c['title']}",a)
        self.redirect(f'/case/{new_id}/edit')


    def external_signature_add(self,cid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        label=(f.get('label','') or '').strip()[:160]
        signature=(f.get('signature','') or '').strip()[:240]
        if not label or not signature:
            return self.redirect(f"/case/{cid}")
        author=self.current_author(f)
        with db() as con:
            if con.execute("SELECT 1 FROM cases WHERE id=?",(cid,)).fetchone():
                cur=con.execute("INSERT INTO case_external_signatures(case_id,label,signature,created_by,updated_by) VALUES(?,?,?,?,?)",(cid,label,signature,author,author))
                audit(con,cid,'external_signature',cur.lastrowid,'Dodano dodatkową sygnaturę',f"{label}: {signature}",author)
        self.redirect(f"/case/{cid}")


    def external_signature_edit(self,sid):
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        with db() as con:
            x=con.execute("SELECT e.*,c.title case_title,c.signature case_signature,c.internal_signature case_internal FROM case_external_signatures e JOIN cases c ON c.id=e.case_id WHERE e.id=?",(sid,)).fetchone()
        if not x:
            return self.send_error(404)
        case_label=x['case_signature'] or x['case_internal'] or x['case_title']
        body=f'''<div class="topbar"><div><h1>Edytuj dodatkową sygnaturę</h1><div class="sub">{esc(case_label)} · {esc(x['case_title'])}</div></div><a class="btn" href="/case/{x['case_id']}">Wróć</a></div><div class="card"><form method="post" action="/external-signature/{sid}/update" class="form-grid" data-autosave="1"><input type="hidden" name="case_id" value="{x['case_id']}"><div><label>Nazwa pola</label><input name="label" required value="{esc(x['label'])}"></div><div><label>Sygnatura / numer</label><input name="signature" required value="{esc(x['signature'])}"></div><div class="full"><button class="btn primary">Zapisz</button></div></form></div>'''
        self.send_html(layout('Edytuj sygnaturę',body,'cases'))


    def external_signature_update(self,sid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        describe_changes = self.rk_runtime.describe_changes
        try:
            cid=int(f.get('case_id','0') or 0)
        except ValueError:
            cid=0
        label=(f.get('label','') or '').strip()[:160]
        signature=(f.get('signature','') or '').strip()[:240]
        author=self.current_author(f)
        with db() as con:
            row=con.execute("SELECT * FROM case_external_signatures WHERE id=?",(sid,)).fetchone()
            if not row or not label or not signature:
                if getattr(self,'_autosave_mode',False): return self.send_error(400)
                return self.redirect(f"/case/{cid}" if cid else '/cases')
            if row:
                cid=row['case_id']
                if label and signature:
                    details=describe_changes(row,{'label':label,'signature':signature},{'label':'Nazwa pola','signature':'Sygnatura / numer'})
                    con.execute("UPDATE case_external_signatures SET label=?,signature=?,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(label,signature,author,sid))
                    if details: audit(con,cid,'external_signature',sid,'Edytowano dodatkową sygnaturę',details,author)
        self._rk_autosave_committed=True
        self.redirect(f"/case/{cid}" if cid else '/cases')


    def external_signature_delete(self,sid,f):
        db = self.rk_runtime.db
        move_to_trash = self.rk_runtime.move_to_trash
        try: cid=int(f.get('case_id','0') or 0)
        except ValueError: cid=0
        a=self.current_author(f)
        with db() as con:
            row=con.execute("SELECT case_id FROM case_external_signatures WHERE id=?",(sid,)).fetchone(); cid=row['case_id'] if row else cid
            move_to_trash(con,'external_signature',sid,a)
        self.redirect(f"/case/{cid}" if cid else '/cases')


    def relation_add(self,cid,f):
        RELATION_TYPES = self.rk_runtime.RELATION_TYPES
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        try: target=int(f.get('target_case_id','0') or 0)
        except ValueError: target=0
        rtype=f.get('relation_type','related'); rtype=rtype if rtype in RELATION_TYPES else 'related'
        return_to=(f.get('return_to','') or '').strip()
        fallback=f"/case/{cid}?tab=relations"
        if not target or target==cid: return self.redirect(return_to if return_to.startswith('/') else fallback)
        author=self.current_author(f)
        with db() as con:
            if con.execute("SELECT 1 FROM cases WHERE id=?",(target,)).fetchone():
                duplicate=con.execute('''SELECT id FROM case_relations WHERE relation_type=? AND
                    ((source_case_id=? AND target_case_id=?) OR (source_case_id=? AND target_case_id=?)) LIMIT 1''',
                    (rtype,cid,target,target,cid)).fetchone()
                if not duplicate:
                    cur=con.execute("INSERT INTO case_relations(source_case_id,target_case_id,relation_type,note,created_by,updated_by) VALUES(?,?,?,?,?,?)",(cid,target,rtype,f.get('note','').strip(),author,author))
                    audit(con,cid,'relation',cur.lastrowid,'Dodano powiązanie',RELATION_TYPES.get(rtype,(rtype,rtype))[0],author)
        self.redirect(return_to if return_to.startswith('/') else fallback)


    def relation_edit(self,rid):
        RELATION_TYPES = self.rk_runtime.RELATION_TYPES
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        with db() as con:
            r=con.execute("SELECT * FROM case_relations WHERE id=?",(rid,)).fetchone()
            if not r:
                return self.send_error(404)
            cases=con.execute("SELECT id,signature,title FROM cases ORDER BY signature='',signature,title").fetchall()
        source_opts=''.join(
            f"<option value='{c['id']}' {'selected' if c['id']==r['source_case_id'] else ''}>{esc((c['signature']+' — ') if c['signature'] else '')}{esc(c['title'])}</option>"
            for c in cases if c['id']!=r['target_case_id']
        )
        target_opts=''.join(
            f"<option value='{c['id']}' {'selected' if c['id']==r['target_case_id'] else ''}>{esc((c['signature']+' — ') if c['signature'] else '')}{esc(c['title'])}</option>"
            for c in cases if c['id']!=r['source_case_id']
        )
        type_opts=''.join(
            f"<option value='{esc(k)}' {'selected' if k==r['relation_type'] else ''}>{esc(v[0])} → {esc(v[1])}</option>"
            for k,v in RELATION_TYPES.items()
        )
        body=f'''<div class="topbar"><div><h1>Edytuj powiązanie</h1><div class="sub">Relacja między dwiema sprawami</div></div></div>
        <div class="card"><form method="post" action="/relation/{rid}/update" class="form-grid" data-autosave="1">
        <div><label>Sprawa bazowa</label><select name="source_case_id" required>{source_opts}</select></div>
        <div><label>Sprawa powiązana</label><select name="target_case_id" required>{target_opts}</select></div>
        <div class="full"><label>Typ relacji</label><select name="relation_type">{type_opts}</select><div class="small muted">Dla relacji „II instancja” sprawa bazowa jest I instancją, a sprawa powiązana — II instancją.</div></div>
        <div class="full"><label>Notatka</label><textarea name="note">{esc(r['note'])}</textarea></div>
        <input type="hidden" name="return_to" value="/case/{r['source_case_id']}?tab=relations">
        <div class="full"><button class="btn primary">Zapisz zmiany</button> <a class="btn" href="/case/{r['source_case_id']}?tab=relations">Anuluj</a></div>
        </form></div>'''
        self.send_html(layout("Edycja powiązania",body,"cases"))


    def relation_update(self,rid,f):
        RELATION_TYPES = self.rk_runtime.RELATION_TYPES
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        primary_signature_text = self.rk_runtime.primary_signature_text
        try: source=int(f.get('source_case_id','0') or 0); target=int(f.get('target_case_id','0') or 0)
        except ValueError: return self.redirect('/cases')
        rtype=f.get('relation_type','related'); rtype=rtype if rtype in RELATION_TYPES else 'related'; author=self.current_author(f)
        note=f.get('note','').strip()
        updated=False
        if source and target and source!=target:
            with db() as con:
                old=con.execute("SELECT * FROM case_relations WHERE id=?",(rid,)).fetchone()
                duplicate=con.execute('''SELECT id FROM case_relations WHERE id<>? AND relation_type=? AND
                    ((source_case_id=? AND target_case_id=?) OR (source_case_id=? AND target_case_id=?)) LIMIT 1''',
                    (rid,rtype,source,target,target,source)).fetchone()
                if old and not duplicate and con.execute("SELECT COUNT(*) FROM cases WHERE id IN (?,?)",(source,target)).fetchone()[0]==2:
                    def case_name(xid):
                        row=con.execute("SELECT signature,internal_signature,title FROM cases WHERE id=?",(xid,)).fetchone()
                        if not row: return f'#{xid}'
                        return primary_signature_text(xid,row['signature'],row['internal_signature']) if (row['signature'] or row['internal_signature']) else row['title']
                    detail_lines=[]
                    if old['source_case_id']!=source:
                        detail_lines.append(f"• Sprawa bazowa: {_change_value(case_name(old['source_case_id']))} → {_change_value(case_name(source))}")
                    if old['target_case_id']!=target:
                        detail_lines.append(f"• Sprawa powiązana: {_change_value(case_name(old['target_case_id']))} → {_change_value(case_name(target))}")
                    if old['relation_type']!=rtype:
                        old_type=RELATION_TYPES.get(old['relation_type'],(old['relation_type'],old['relation_type']))[0]
                        new_type=RELATION_TYPES.get(rtype,(rtype,rtype))[0]
                        detail_lines.append(f"• Typ relacji: {_change_value(old_type)} → {_change_value(new_type)}")
                    if (old['note'] or '')!=note:
                        detail_lines.append(f"• Notatka: {_change_value(old['note'])} → {_change_value(note)}")
                    con.execute("UPDATE case_relations SET source_case_id=?,target_case_id=?,relation_type=?,note=?,updated_by=? WHERE id=?",(source,target,rtype,note,author,rid))
                    if detail_lines: audit(con,source,'relation',rid,'Edytowano powiązanie','\n'.join(detail_lines),author)
                    updated=True
        if not updated and getattr(self,'_autosave_mode',False): return self.send_error(409)
        target_url=(f.get('return_to','') or '').strip()
        self._rk_autosave_committed=True
        self.redirect(target_url if target_url.startswith('/') else (f"/case/{source}?tab=relations" if source else '/cases'))


    def relation_delete(self,rid,f):
        db = self.rk_runtime.db
        move_to_trash = self.rk_runtime.move_to_trash
        try: cid=int(f.get('case_id','0') or 0)
        except ValueError: cid=0
        a=self.current_author(f)
        with db() as con: move_to_trash(con,'relation',rid,a)
        target=(f.get('return_to','') or '').strip()
        self.redirect(target if target.startswith('/') else (f"/case/{cid}?tab=relations" if cid else '/cases'))


    def party_edit(self,pid):
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        with db() as con:
            p=con.execute("SELECT p.*,c.signature,c.title case_title FROM parties p JOIN cases c ON c.id=p.case_id WHERE p.id=?",(pid,)).fetchone()
        if not p: return self.send_error(404)
        body=f'''<div class="topbar"><div><h1>Edytuj osobę</h1><div class="sub">{esc(p['signature'] or p['case_title'])}</div></div></div><div class="card"><form method="post" action="/party/{pid}/update" class="form-grid" data-autosave="1"><input type="hidden" name="case_id" value="{p['case_id']}"><div><label>Imię i nazwisko</label><input name="name" required value="{esc(p['name'])}"></div><div><label>Rola</label><input name="role" value="{esc(p['role'])}"></div><div class="full"><label>Notatka</label><textarea name="notes">{esc(p['notes'])}</textarea></div><div class="full"><button class="btn primary">Zapisz zmiany</button> <a class="btn" href="/case/{p['case_id']}">Anuluj</a></div></form></div>'''
        self.send_html(layout("Edycja osoby",body,"cases"))


    def party_update(self,pid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        describe_changes = self.rk_runtime.describe_changes
        cid=int(f.get('case_id','0') or 0); a=self.current_author(f)
        new={'name':f.get('name','').strip(),'role':f.get('role','').strip(),'notes':f.get('notes','').strip()}
        with db() as con:
            old=con.execute("SELECT * FROM parties WHERE id=?",(pid,)).fetchone()
            if not old: return self.send_error(404)
            cid=old['case_id']
            details=describe_changes(old,new,{'name':'Imię i nazwisko','role':'Rola','notes':'Notatka'},compact_fields={'notes'})
            con.execute("UPDATE parties SET name=?,role=?,notes=?,updated_by=? WHERE id=?",(new['name'],new['role'],new['notes'],a,pid))
            if details: audit(con,cid,'party',pid,'Edytowano uczestnika',details,a)
        self._rk_autosave_committed=True
        self.redirect(f"/case/{cid}")


    def event_edit(self,eid):
        EVENT_TYPES = self.rk_runtime.EVENT_TYPES
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        with db() as con:
            e=con.execute("SELECT e.*,c.signature,c.title case_title FROM events e JOIN cases c ON c.id=e.case_id WHERE e.id=?",(eid,)).fetchone()
        if not e: return self.send_error(404)
        opts=''.join(f"<option value='{esc(x)}' {'selected' if e['event_type']==x else ''}>{esc(x)}</option>" for x in EVENT_TYPES)
        body=f'''<div class="topbar"><div><h1>Edytuj zdarzenie</h1><div class="sub">{esc(e['signature'] or e['case_title'])}</div></div></div><div class="card"><form method="post" action="/event/{eid}/update" class="form-grid" data-autosave="1"><input type="hidden" name="case_id" value="{e['case_id']}"><div><label>Data</label><input type="date" name="event_date" value="{esc(e['event_date'])}"></div><div><label>Typ</label><select name="event_type">{opts}</select></div><div class="full"><label>Tytuł</label><input name="title" required value="{esc(e['title'])}"></div><div class="full"><label>Opis</label><textarea name="description">{esc(e['description'])}</textarea></div><div class="full"><button class="btn primary">Zapisz zmiany</button> <a class="btn" href="/case/{e['case_id']}">Anuluj</a></div></form></div>'''
        self.send_html(layout("Edycja zdarzenia",body,"cases"))


    def event_update(self,eid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        describe_changes = self.rk_runtime.describe_changes
        cid=int(f.get('case_id','0') or 0); a=self.current_author(f)
        new={'event_date':f.get('event_date',''),'event_type':f.get('event_type','Czynność'),'title':f.get('title','').strip(),'description':f.get('description','').strip()}
        with db() as con:
            old=con.execute("SELECT * FROM events WHERE id=?",(eid,)).fetchone()
            if not old: return self.send_error(404)
            cid=old['case_id']
            details=describe_changes(old,new,{'event_date':'Data','event_type':'Typ','title':'Tytuł','description':'Opis'},compact_fields={'description'})
            con.execute("UPDATE events SET event_date=?,event_type=?,title=?,description=?,updated_by=? WHERE id=?",(new['event_date'],new['event_type'],new['title'],new['description'],a,eid))
            if details: audit(con,cid,'event',eid,'Edytowano zdarzenie',details,a)
        self._rk_autosave_committed=True
        self.redirect(f"/case/{cid}")


    def party_add(self,cid,f):
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        a=self.current_author(f); name=f.get('name','').strip()
        with db() as con:
            cur=con.execute("INSERT INTO parties(case_id,name,role,notes,created_by,updated_by) VALUES(?,?,?,?,?,?)",(cid,name,f.get('role','').strip(),f.get('notes','').strip(),a,a))
            audit(con,cid,'party',cur.lastrowid,'Dodano uczestnika',f"Imię i nazwisko: {_change_value(name)}\nRola: {_change_value(f.get('role','').strip())}",a)
        self.redirect(f'/case/{cid}')


    def event_add(self,cid,f):
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        a=self.current_author(f); title=f.get('title','').strip()
        with db() as con:
            cur=con.execute("INSERT INTO events(case_id,event_date,event_type,title,description,created_by,updated_by) VALUES(?,?,?,?,?,?,?)",(cid,f.get('event_date',''),f.get('event_type','Czynność'),title,f.get('description','').strip(),a,a))
            audit(con,cid,'event',cur.lastrowid,'Dodano zdarzenie',f"Tytuł: {_change_value(title)}\nData: {_change_value(f.get('event_date',''))}\nTyp: {_change_value(f.get('event_type','Czynność'))}",a)
        target=(f.get('return_to','') or '').strip()
        self.redirect(target if target.startswith('/') else f'/case/{cid}')


    def event_delete(self,eid,f):
        db = self.rk_runtime.db
        move_to_trash = self.rk_runtime.move_to_trash
        cid=int(f.get('case_id','0') or 0); a=self.current_author(f)
        with db() as con: move_to_trash(con,'event',eid,a)
        self.redirect(f'/case/{cid}')


    def party_delete(self,pid,f):
        db = self.rk_runtime.db
        move_to_trash = self.rk_runtime.move_to_trash
        cid=int(f.get('case_id','0') or 0); a=self.current_author(f)
        with db() as con: move_to_trash(con,'party',pid,a)
        self.redirect(f'/case/{cid}')


    def note_add(self,cid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        note=f.get('note','').strip(); a=self.current_author(f)
        if note:
            with db() as con:
                cur=con.execute("INSERT INTO case_notes(case_id,note,author) VALUES(?,?,?)",(cid,note,a))
                audit(con,cid,'note',cur.lastrowid,'Dodano notatkę',note[:120],a)
        target=(f.get('return_to','') or '').strip()
        self.redirect(target if target.startswith('/') else f'/case/{cid}')


    def note_delete(self,nid,f):
        db = self.rk_runtime.db
        move_to_trash = self.rk_runtime.move_to_trash
        try: cid=int(f.get('case_id','0') or 0)
        except ValueError: cid=0
        a=self.current_author(f)
        with db() as con: move_to_trash(con,'note',nid,a)
        self.redirect(f'/case/{cid}')


    def case_export_page(self,cid):
        db = self.rk_runtime.db
        display_signature_meta = self.rk_runtime.display_signature_meta
        internal_signature_text = self.rk_runtime.internal_signature_text
        layout = self.rk_runtime.layout
        primary_signature_text = self.rk_runtime.primary_signature_text
        with db() as con: c=con.execute("SELECT * FROM cases WHERE id=?",(cid,)).fetchone()
        if not c: return self.send_error(404)
        shown_sig, shown_kind = display_signature_meta(cid, c['signature'], c['internal_signature'])
        primary = primary_signature_text(cid, c['signature'], c['internal_signature'])
        body=f"""<div class='topbar'><div><h1>Wyciąg PDF</h1><div class='sub'>{esc(primary)} · {esc(internal_signature_text(c['internal_signature']))} · {esc(c['title'])}</div></div><a class='btn' href='/case/{cid}'>Wróć do sprawy</a></div>
        <div class='grid'><div class='card span6'><h2>Pełny wyciąg</h2><p class='muted'>Dane sprawy, strony, powiązania, oś czasu, zadania, dokumenty i notatki.</p><a class='btn primary' href='/case/{cid}/export/pdf?full=1'>Pobierz pełny PDF</a></div>
        <div class='card span6'><h2>Wyciąg fragmentaryczny</h2><form method='post' action='/case/{cid}/export/pdf'><div class='checkgrid'>
        <label><input type='checkbox' name='overview' value='1' checked> Dane sprawy</label><label><input type='checkbox' name='parties' value='1'> Strony / uczestnicy</label><label><input type='checkbox' name='relations' value='1'> Powiązane sprawy</label><label><input type='checkbox' name='events' value='1' checked> Oś czasu</label><label><input type='checkbox' name='tasks' value='1' checked> Zadania</label><label><input type='checkbox' name='documents' value='1' checked> Dokumenty</label><label><input type='checkbox' name='notes' value='1'> Notatki chronologiczne</label></div><button class='btn primary' style='margin-top:15px'>Generuj i pobierz PDF</button></form></div></div>"""
        self.send_html(layout('Eksport PDF',body,'cases'))


    def case_export_pdf(self,cid,qs,fields):
        build_case_pdf = self.rk_runtime.build_case_pdf
        all_sections={'overview','parties','relations','events','tasks','documents','notes'}
        if (qs.get('full') or [''])[0]=='1': sections=all_sections
        else:
            f=fields or {}; sections={x for x in all_sections if f.get(x)}
            if not sections: sections={'overview'}
        data,name=build_case_pdf(cid,sections)
        self.send_response(200); self.send_header('Content-Type','application/pdf'); self.send_header('Content-Length',str(len(data))); self.send_header('Content-Disposition',f"attachment; filename*=UTF-8''{quote(name)}"); self.end_headers(); self.wfile.write(data)


    def checklists_page(self):
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        with db() as con:
            templates=con.execute('SELECT * FROM checklist_templates ORDER BY category,name').fetchall()
            items={}
            for r in con.execute('SELECT * FROM checklist_template_items ORDER BY template_id,sort_order,id'): items.setdefault(r['template_id'],[]).append(r)
        cards=[]
        for t in templates:
            li=''.join(f"<li>{esc(i['label'])}</li>" for i in items.get(t['id'],[]))
            cards.append(f"<div class='entity-card'><div class='small muted'>Kategoria: {esc(t['category']) or 'dowolna'}</div><h3>{esc(t['name'])}</h3><ol>{li}</ol><form method='post' action='/checklist/template/{t['id']}/delete' onsubmit=\"return confirm('Usunąć szablon? Checklisty już zastosowane w sprawach pozostaną.');\"><button class='btn small danger'>Usuń szablon</button></form></div>")
        body=f"""<div class='topbar'><div><h1>Checklisty kompletności</h1><div class='sub'>Najpierw dostępne checklisty. Nowy szablon dodajesz dopiero po kliknięciu.</div></div><button class='btn primary' type='button' data-open-details='new-checklist-template'>+ Nowy szablon</button></div><div class='card'><div class='section-head'><div><h2>Szablony</h2><div class='small muted'>Gotowe zestawy czynności do zastosowania w sprawie.</div></div></div><div class='entity-grid'>{''.join(cards) or '<div class="empty">Nie ma jeszcze szablonów checklist. <button class="btn small" type="button" data-open-details="new-checklist-template">Dodaj pierwszy</button></div>'}</div></div><div class='module-spacer'></div><details class='card add-panel' id='new-checklist-template'><summary><span class='add-panel-plus'>＋</span><span><b>Dodaj szablon checklisty</b><small>Formularz jest schowany, dopóki go nie potrzebujesz.</small></span></summary><div class='add-panel-body'><form method='post' action='/checklist/template/create'><label>Nazwa</label><input name='name' required placeholder='np. Sprawa cywilna — start'><label>Kategoria sprawy</label><input name='category' placeholder='np. cywilna'><label>Elementy — po jednym w wierszu</label><textarea name='items' rows='10' placeholder='Pełnomocnictwo\nOpłata skarbowa\nUmowa z klientem\nDokumenty źródłowe'></textarea><button class='btn primary'>Utwórz szablon</button></form></div></details>"""
        self.send_html(layout('Checklisty',body,'checklists'))


    def checklist_template_create(self,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        name=(f.get('name','') or '').strip(); cat=(f.get('category','') or '').strip(); a=self.current_author(f); lines=[x.strip() for x in (f.get('items','') or '').splitlines() if x.strip()]
        if not name or not lines: return self.redirect('/checklists')
        with db() as con:
            cur=con.execute('INSERT INTO checklist_templates(name,category,created_by) VALUES(?,?,?)',(name,cat,a))
            for i,label in enumerate(lines): con.execute('INSERT INTO checklist_template_items(template_id,label,sort_order) VALUES(?,?,?)',(cur.lastrowid,label[:300],i))
            audit(con,None,'checklist_template',cur.lastrowid,'Utworzono szablon checklisty',name,a)
        self.redirect('/checklists')


    def checklist_template_delete(self,tid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        a=self.current_author(f)
        with db() as con:
            r=con.execute('SELECT name FROM checklist_templates WHERE id=?',(tid,)).fetchone(); con.execute('DELETE FROM checklist_templates WHERE id=?',(tid,))
            if r: audit(con,None,'checklist_template',tid,'Usunięto szablon checklisty',r['name'],a)
        self.redirect('/checklists')


    def case_checklist_apply(self,cid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        if not self.ensure_case_editable(cid): return
        try: tid=int(f.get('template_id','') or 0)
        except ValueError: tid=0
        a=self.current_author(f)
        with db() as con:
            rows=con.execute('SELECT * FROM checklist_template_items WHERE template_id=? ORDER BY sort_order,id',(tid,)).fetchall()
            mx=con.execute('SELECT COALESCE(MAX(sort_order),-1) FROM case_checklist_items WHERE case_id=?',(cid,)).fetchone()[0]
            for j,r in enumerate(rows,1): con.execute('INSERT INTO case_checklist_items(case_id,label,sort_order,template_id,created_by,updated_by) VALUES(?,?,?,?,?,?)',(cid,r['label'],mx+j,tid,a,a))
            if rows: audit(con,cid,'checklist',tid,'Zastosowano szablon checklisty',f'{len(rows)} elementów',a)
        self.redirect(f'/case/{cid}')


    def case_checklist_add(self,cid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        if not self.ensure_case_editable(cid): return
        label=(f.get('label','') or '').strip(); a=self.current_author(f)
        if label:
            with db() as con:
                n=con.execute('SELECT COALESCE(MAX(sort_order),-1)+1 FROM case_checklist_items WHERE case_id=?',(cid,)).fetchone()[0]
                cur=con.execute('INSERT INTO case_checklist_items(case_id,label,sort_order,created_by,updated_by) VALUES(?,?,?,?,?)',(cid,label,n,a,a)); audit(con,cid,'checklist_item',cur.lastrowid,'Dodano element checklisty',label,a)
        self.redirect(f'/case/{cid}')


    def checklist_item_toggle(self,iid,f):
        audit = self.rk_runtime.audit
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        a=self.current_author(f)
        with db() as con:
            r=con.execute('SELECT * FROM case_checklist_items WHERE id=?',(iid,)).fetchone()
            if not r: return self.redirect('/cases')
            cid=r['case_id']
            if case_read_only(con,cid): return self.redirect(f'/case/{cid}')
            new=0 if r['is_done'] else 1; completed_at='' if not new else datetime.now().strftime('%Y-%m-%d %H:%M:%S'); completed_by='' if not new else a; con.execute('UPDATE case_checklist_items SET is_done=?,updated_by=?,updated_at=CURRENT_TIMESTAMP,completed_at=?,completed_by=? WHERE id=?',(new,a,completed_at,completed_by,iid)); audit(con,cid,'checklist_item',iid,'Element checklisty wykonany' if new else 'Cofnięto wykonanie elementu checklisty',r['label'],a)
        self.redirect(f'/case/{cid}')


    def checklist_item_delete(self,iid,f):
        audit = self.rk_runtime.audit
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        a=self.current_author(f)
        with db() as con:
            r=con.execute('SELECT * FROM case_checklist_items WHERE id=?',(iid,)).fetchone()
            if not r: return self.redirect('/cases')
            cid=r['case_id']
            if case_read_only(con,cid): return self.redirect(f'/case/{cid}')
            con.execute('DELETE FROM case_checklist_items WHERE id=?',(iid,)); audit(con,cid,'checklist_item',iid,'Usunięto element checklisty',r['label'],a)
        self.redirect(f'/case/{cid}')


    def case_unlock(self,cid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        if not self.require_admin(): return
        a=self.current_author(f)
        with db() as con: con.execute('UPDATE cases SET closed_edit_unlocked=1 WHERE id=?',(cid,)); audit(con,cid,'case',cid,'Odblokowano zakończoną sprawę do edycji','Tryb tylko do odczytu wyłączony',a)
        self.redirect(f'/case/{cid}')


    def case_lock(self,cid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        if not self.require_admin(): return
        a=self.current_author(f)
        with db() as con: con.execute('UPDATE cases SET closed_edit_unlocked=0 WHERE id=?',(cid,)); audit(con,cid,'case',cid,'Zablokowano zakończoną sprawę','Tryb tylko do odczytu włączony',a)
        self.redirect(f'/case/{cid}')


    def case_reopen(self,cid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        a=self.current_author(f)
        with db() as con:
            c=con.execute('SELECT id,title,status FROM cases WHERE id=?',(cid,)).fetchone()
            if not c: return self.send_error(404)
            if c['status']!='closed':
                return self.redirect(f'/case/{cid}')
            con.execute("UPDATE cases SET status='active',closed_edit_unlocked=0,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(a,cid))
            audit(con,cid,'case',cid,'Przywrócono sprawę do aktywnych',c['title'],a)
        self.redirect(f'/case/{cid}')


    def case_export_package(self,cid):
        db = self.rk_runtime.db
        export_case_package = self.rk_runtime.export_case_package
        immutable_audit = self.rk_runtime.immutable_audit
        data,name=export_case_package(cid)
        with db() as con: immutable_audit(con,cid,'case_package',cid,'Wyeksportowano pakiet sprawy',name,self.current_author())
        self.send_response(200); self.send_header('Content-Type','application/zip'); self.send_header('Content-Disposition',f"attachment; filename*=UTF-8''{quote(name)}"); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)


    def case_import_page(self,message=''):
        layout = self.rk_runtime.layout
        msg=f"<div class='notice'>{esc(message)}</div>" if message else ''
        body=f"""<div class='topbar'><div><h1>Import sprawy</h1><div class='sub'>Import pełnego pakietu .rkcase.zip wyeksportowanego z RK KANCELARIA. Import tworzy nową sprawę i nie nadpisuje istniejącej.</div></div></div>{msg}<div class='card'><form method='post' enctype='multipart/form-data' action='/case/import'><label>Pakiet sprawy</label><input type='file' name='package' accept='.zip,.rkcase.zip' required><button class='btn primary'>Importuj</button></form></div>"""
        self.send_html(layout('Import sprawy',body,'cases'))


    def case_import(self,f,files):
        DRAFTS_DIR = self.rk_runtime.DRAFTS_DIR
        FILES_DIR = self.rk_runtime.FILES_DIR
        atomic_write_bytes = self.rk_runtime.atomic_write_bytes
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        enqueue_document_index = self.rk_runtime.enqueue_document_index
        set_case_tags = self.rk_runtime.set_case_tags
        if 'package' not in files or not files['package'][1]: return self.case_import_page('Wybierz plik pakietu.')
        raw=files['package'][1]; a=self.current_author(f)
        try:
            z=zipfile.ZipFile(io.BytesIO(raw),'r'); manifest=json.loads(z.read('case.json').decode('utf-8'))
            if manifest.get('format')!='RK-KANCELARIA-CASE': raise ValueError('To nie jest pakiet RK KANCELARIA')
            src=manifest['case']; tables=manifest.get('tables',{})
        except Exception as e: return self.case_import_page(f'Błędny pakiet: {e}')
        imported_index_ids=[]
        with db() as con:
            cols={r['name'] for r in con.execute('PRAGMA table_info(cases)')}; skip={'id','created_at','updated_at'}; data={k:v for k,v in src.items() if k in cols and k not in skip}
            data['title']=(data.get('title') or 'Zaimportowana sprawa')+' — import'; data['created_by']=a; data['updated_by']=a; data['closed_edit_unlocked']=0
            # Id użytkownika prowadzącego jest lokalny dla danej instalacji — nie przenosimy go między komputerami.
            if 'lead_user_id' in data: data['lead_user_id']=None
            from rk_core.sql_identifiers import insert_record, table_columns; cur=insert_record(con,'cases',data,allowed_tables={'cases'},allowed_columns=cols); cid=cur.lastrowid
            if tables.get('tags'): set_case_tags(con,cid,','.join(tables['tags']))
            def ins_rows(table,rows,excluded=()):
                allowed_tables={'parties','events','process_events','tasks','case_notes','case_external_signatures','case_checklist_items','case_claims'}; actual=table_columns(con,table,allowed_tables=allowed_tables)
                for rr in rows or []:
                    d={k:v for k,v in rr.items() if k in actual and k not in {'id','case_id','created_at'}|set(excluded)}; d['case_id']=cid
                    if 'created_by' in actual: d['created_by']=a
                    if 'updated_by' in actual: d['updated_by']=a
                    insert_record(con,table,d,allowed_tables=allowed_tables,allowed_columns=actual)
            ins_rows('parties',tables.get('parties',[]),('entity_id',)); ins_rows('events',tables.get('events',[])); ins_rows('process_events',tables.get('process_events',[]),('document_id',)); ins_rows('tasks',tables.get('tasks',[]),('assigned_user_id',)); ins_rows('case_notes',tables.get('notes',[]),('author',)); ins_rows('case_external_signatures',tables.get('external_signatures',[])); ins_rows('case_checklist_items',tables.get('checklist',[]),('template_id',))
            # structured entities: reuse by PESEL/NIP/KRS, otherwise display name
            for ce in tables.get('case_entities',[]):
                ent=None
                for col in ('pesel','nip','krs'):
                    if ce.get(col): ent=con.execute(f'SELECT * FROM entities WHERE {col}=?',(ce[col],)).fetchone();
                    if ent: break
                if not ent and ce.get('display_name'): ent=con.execute('SELECT * FROM entities WHERE display_name=? COLLATE NOCASE',(ce['display_name'],)).fetchone()
                if ent: eid=ent['id']
                else:
                    cur2=con.execute("INSERT INTO entities(entity_type,display_name,first_name,last_name,company_name,pesel,nip,krs,email,phone,address,notes,created_by,updated_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(ce.get('entity_type','person'),ce.get('display_name',''),ce.get('first_name',''),ce.get('last_name',''),ce.get('company_name',''),ce.get('pesel',''),ce.get('nip',''),ce.get('krs',''),ce.get('email',''),ce.get('phone',''),ce.get('address',''),ce.get('entity_notes',''),a,a)); eid=cur2.lastrowid
                con.execute('INSERT INTO case_entities(case_id,entity_id,role,notes,created_by,updated_by) VALUES(?,?,?,?,?,?)',(cid,eid,ce.get('role','Uczestnik'),ce.get('notes',''),a,a))
            # Powiązania z innymi sprawami — odtwórz tylko, gdy druga sprawa jest już w tej bazie.
            for rel in tables.get('relations',[]):
                other=None
                other_internal=(rel.get('other_internal_signature') or '').strip()
                other_signature=(rel.get('other_signature') or '').strip()
                if other_internal:
                    other=con.execute('SELECT id FROM cases WHERE internal_signature=? ORDER BY id LIMIT 1',(other_internal,)).fetchone()
                if not other and other_signature:
                    other=con.execute('SELECT id FROM cases WHERE signature=? ORDER BY id LIMIT 1',(other_signature,)).fetchone()
                if not other: continue
                oid=other['id']
                source,target=(cid,oid) if rel.get('direction')!='in' else (oid,cid)
                exists=con.execute('SELECT 1 FROM case_relations WHERE source_case_id=? AND target_case_id=? AND relation_type=?',(source,target,rel.get('relation_type','powiązana'))).fetchone()
                if not exists:
                    con.execute('INSERT INTO case_relations(source_case_id,target_case_id,relation_type,note,created_by,updated_by) VALUES(?,?,?,?,?,?)',
                                (source,target,rel.get('relation_type','powiązana'),rel.get('note',''),a,a))
            # documents and physical files
            doc_id_map={}
            for d in tables.get('documents',[]):
                oldid=d.get('id'); original=safe_filename(d.get('original_name') or d.get('stored_name') or 'dokument'); filedata=b''
                prefix=f'files/{oldid}/'
                matches=[n for n in z.namelist() if n.startswith(prefix) and not n.endswith('/')]
                if matches: filedata=z.read(matches[0])
                stored=''
                if filedata:
                    folder=FILES_DIR/f'sprawa_{cid}'; folder.mkdir(parents=True,exist_ok=True); stored=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{original}"; atomic_write_bytes(folder/stored,filedata)
                parent_old=int(d.get('parent_document_id') or 0)
                curd=con.execute("""INSERT INTO documents(case_id,doc_date,received_date,delivered_date,doc_type,doc_status,title,description,
                                  sender,document_author,tags,linked_task_id,stored_name,original_name,parent_document_id,attachment_order,
                                  created_by,updated_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                                 (cid,d.get('doc_date',''),d.get('received_date',''),d.get('delivered_date',''),d.get('doc_type','Inne'),
                                  d.get('doc_status','Aktywny'),d.get('title','Dokument'),d.get('description',''),d.get('sender',''),
                                  d.get('document_author',''),d.get('tags',''),None,stored,original if filedata else '',
                                  doc_id_map.get(parent_old),int(d.get('attachment_order') or 0),a,a))
                if oldid is not None: doc_id_map[int(oldid)]=curd.lastrowid
                if filedata:
                    con.execute("UPDATE documents SET file_hash=?,ocr_status='kolejka' WHERE id=?",(sha256_bytes(filedata),curd.lastrowid)); imported_index_ids.append(curd.lastrowid)
            # Warsztat sprawy 0.3.0-dev3. Wszystkie odwołania do lokalnych ID są mapowane.
            if tables.get('strategy'):
                s=tables['strategy'][0]; fields=('main_goal','minimum_variant','opponent_position','our_arguments','opponent_arguments','response_arguments','risks','hearing_plan','motions_to_make','witness_questions','settlement_position','watchouts')
                con.execute(f"INSERT INTO case_strategy(case_id,{','.join(fields)},updated_by) VALUES(?,{','.join('?' for _ in fields)},?)",(cid,*[s.get(x,'') for x in fields],a))
            assertion_id_map={}
            for ar in tables.get('assertions',[]):
                curar=con.execute("""INSERT INTO case_assertions(case_id,statement,side,status,legal_significance,notes,sort_order,is_archived,created_by,updated_by)
                                    VALUES(?,?,?,?,?,?,?,?,?,?)""",(cid,ar.get('statement',''),ar.get('side','nasze'),ar.get('status','do udowodnienia'),ar.get('legal_significance',''),ar.get('notes',''),int(ar.get('sort_order') or 0),int(ar.get('is_archived') or 0),a,a))
                if ar.get('id') is not None: assertion_id_map[int(ar['id'])]=curar.lastrowid
            for ev in tables.get('evidence',[]):
                aid=assertion_id_map.get(int(ev.get('assertion_id') or 0));
                if not aid: continue
                did=doc_id_map.get(int(ev.get('document_id') or 0))
                con.execute("""INSERT INTO case_evidence(assertion_id,evidence_type,title,status,document_id,source_reference,notes,is_archived,created_by)
                               VALUES(?,?,?,?,?,?,?,?,?)""",(aid,ev.get('evidence_type','Dokument'),ev.get('title','Dowód'),ev.get('status','do przeprowadzenia'),did,ev.get('source_reference',''),ev.get('notes',''),int(ev.get('is_archived') or 0),a))
            ins_rows('case_claims',tables.get('claims',[]))
            for de in tables.get('document_events',[]):
                did=doc_id_map.get(int(de.get('document_id') or 0))
                if not did: continue
                con.execute("""INSERT INTO document_events(document_id,case_id,event_date,event_type,title,description,is_archived,created_by)
                               VALUES(?,?,?,?,?,?,?,?)""",(did,cid,de.get('event_date',''),de.get('event_type','Dotyczy'),de.get('title','Zdarzenie'),de.get('description',''),int(de.get('is_archived') or 0),a))
            for dv in tables.get('document_versions',[]):
                olddid=int(dv.get('document_id') or 0); newdid=doc_id_map.get(olddid)
                if not newdid: continue
                oldvid=int(dv.get('id') or 0); original=safe_filename(dv.get('original_name') or 'wersja'); vstored=''
                prefix=f'document_versions/{olddid}/{oldvid}/'; matches=[n for n in z.namelist() if n.startswith(prefix) and not n.endswith('/')]
                if matches:
                    filedata=z.read(matches[0]); vdir=FILES_DIR/f'sprawa_{cid}'/f'wersje_dokumentu_{newdid}'; vdir.mkdir(parents=True,exist_ok=True)
                    vname=f"v{int(dv.get('version_no') or 1):03d}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{original}"; atomic_write_bytes(vdir/vname,filedata); vstored=f'wersje_dokumentu_{newdid}/{vname}'
                con.execute("""INSERT OR IGNORE INTO document_versions(document_id,version_no,stored_name,original_name,file_hash,title,description,created_by,created_at)
                               VALUES(?,?,?,?,?,?,?,?,COALESCE(?,CURRENT_TIMESTAMP))""",(newdid,int(dv.get('version_no') or 1),vstored,original if vstored else '',dv.get('file_hash',''),dv.get('title',''),dv.get('description',''),a,dv.get('created_at')))
            # Projekty pism + historia ich wersji. Stare ID są mapowane na nowe ID w docelowej bazie.
            draft_id_map={}
            for w in tables.get('writing_projects',[]):
                oldid=w.get('id'); original=safe_filename(w.get('original_name') or w.get('stored_name') or 'projekt'); stored=''
                prefix=f'drafts/{oldid}/'; matches=[n for n in z.namelist() if n.startswith(prefix) and not n.endswith('/')]
                if matches:
                    filedata=z.read(matches[0]); DRAFTS_DIR.mkdir(parents=True,exist_ok=True); stored=f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{original}"; atomic_write_bytes(DRAFTS_DIR/stored,filedata)
                curw=con.execute("INSERT INTO writing_projects(case_id,title,doc_type,status,due_date,content,notes,stored_name,original_name,created_by,updated_by,file_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(cid,w.get('title','Projekt pisma'),w.get('doc_type','Pismo procesowe'),w.get('status','Roboczy'),w.get('due_date',''),w.get('content',''),w.get('notes',''),stored,original if stored else '',a,a,sha256_bytes(filedata) if stored else ''))
                if oldid is not None: draft_id_map[int(oldid)]=curw.lastrowid
            for v in tables.get('draft_versions',[]):
                try: oldpid=int(v.get('project_id') or 0); oldvid=int(v.get('id') or 0)
                except Exception: continue
                newpid=draft_id_map.get(oldpid)
                if not newpid: continue
                original=safe_filename(v.get('original_name') or 'wersja'); vstored=''
                prefix=f'draft_versions/{oldpid}/{oldvid}/'; matches=[n for n in z.namelist() if n.startswith(prefix) and not n.endswith('/')]
                if matches:
                    filedata=z.read(matches[0]); vdir=DRAFTS_DIR/f'wersje_{newpid}'; vdir.mkdir(parents=True,exist_ok=True); vname=f"v{int(v.get('version_no') or 0):03d}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{original}"; atomic_write_bytes(vdir/vname,filedata); vstored=f'wersje_{newpid}/{vname}'
                con.execute("INSERT OR IGNORE INTO draft_versions(project_id,version_no,title,doc_type,status,due_date,content,notes,stored_name,original_name,change_note,created_by,created_at,file_hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,COALESCE(?,CURRENT_TIMESTAMP),?)",(newpid,int(v.get('version_no') or 1),v.get('title',''),v.get('doc_type',''),v.get('status','Roboczy'),v.get('due_date',''),v.get('content',''),v.get('notes',''),vstored,original if vstored else '',v.get('change_note',''),a,v.get('created_at'),sha256_bytes(filedata) if vstored else ''))
            audit(con,cid,'case',cid,'Zaimportowano sprawę',files['package'][0],a)
        for doc_id in imported_index_ids:
            enqueue_document_index(doc_id)
        self.redirect(f'/case/{cid}')

