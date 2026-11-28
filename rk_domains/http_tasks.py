"""HTTP adapter for tasks; explicit dependencies, extracted DEV7 method bodies."""
from __future__ import annotations
from datetime import date
from datetime import datetime
from datetime import timedelta
from rk_core.helpers import calculate_deadline
from rk_core.helpers import esc
from rk_core.helpers import fmt_date
from urllib.parse import quote

class TasksHTTPMixin:
    rk_required_services = ('ACTIONABLE_ALERT_TYPES', 'ALERT_PRIORITIES', 'ALERT_TYPES', 'DOC_STATUSES', 'DOC_TYPES', 'EVENT_TYPES', '_change_value', 'assignee_html', 'audit', 'case_read_only', 'current_request_user', 'db', 'dependency_blocking_counts', 'describe_changes', 'internal_signature_text', 'layout', 'linked_records_panel', 'load_external_signature_map', 'move_to_trash', 'primary_signature_fast', 'row_get', 'safe_back', 'selected_ids', 'set_task_assignees', 'sync_alert_task', 'sync_task_alert', 'task_assignees_map', 'user_display_name', 'ux6_choice_exists')

    def _quick_case_and_user_options(self):
        db = self.rk_runtime.db
        internal_signature_text = self.rk_runtime.internal_signature_text
        load_external_signature_map = self.rk_runtime.load_external_signature_map
        primary_signature_fast = self.rk_runtime.primary_signature_fast
        user_display_name = self.rk_runtime.user_display_name
        with db() as con:
            cases=con.execute("SELECT id,signature,internal_signature,title FROM cases ORDER BY status='closed',signature='',signature,title").fetchall()
            users=con.execute("SELECT id,author_name,function FROM users WHERE is_active=1 ORDER BY author_name").fetchall()
            sig_map=load_external_signature_map(con,[r['id'] for r in cases])
        case_opts=[]
        for c in cases:
            sig=primary_signature_fast(c['id'],c['signature'],sig_map)
            prefix='' if sig=='Bez sygnatury' else sig+' — '
            case_opts.append(f"<option value='{c['id']}'>{esc(prefix+c['title'])} · {esc(internal_signature_text(c['internal_signature']))}</option>")
        user_opts='<option value="">— nie przypisano —</option>'+''.join(f"<option value='{x['id']}'>{esc(user_display_name(x))}</option>" for x in users)
        return ''.join(case_opts),user_opts


    def quick_add_page(self,qs):
        DOC_STATUSES = self.rk_runtime.DOC_STATUSES
        DOC_TYPES = self.rk_runtime.DOC_TYPES
        EVENT_TYPES = self.rk_runtime.EVENT_TYPES
        assignee_html = self.rk_runtime.assignee_html
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        case_opts,user_opts=self._quick_case_and_user_options()
        with db() as con: assignees_html_task=assignee_html(con,'task')
        event_opts=''.join(f"<option>{esc(x)}</option>" for x in EVENT_TYPES)
        doc_opts=''.join(f"<option>{esc(x)}</option>" for x in DOC_TYPES)
        doc_status_opts=''.join(f"<option>{esc(x)}</option>" for x in DOC_STATUSES)
        done=(qs.get('done') or [''])[0]
        notice=f"<div class='notice'>Dodano: <b>{esc(done)}</b>.</div>" if done else ''
        if not case_opts:
            return self.send_html(layout('Dodaj czynność',"<div class='card'><h1>Dodaj czynność</h1><p>Najpierw utwórz aktywną sprawę.</p><a class='btn primary' href='/case/new'>+ Nowa sprawa</a></div>"))
        body=f"""<div class='topbar'><div><h1>+ Dodaj czynność</h1><div class='sub'>Szybkie dodawanie z dowolnego miejsca w programie.</div></div><div><a class='btn' href='/case/new'>+ Sprawa</a> <a class='btn' href='/draft/new'>+ Projekt pisma</a></div></div>{notice}
        <div class='quick-add-grid'>
          <div class='card quick-add-card'><h2>Zadanie / monit</h2><form method='post' action='/task/create' class='form-grid'><input type='hidden' name='return_to' value='/quick-add?done=zadanie'><div class='full'><label>Sprawa *</label><select name='case_id' required><option value=''>— wybierz —</option>{case_opts}</select></div><div><label>Rodzaj</label><select name='task_type'><option>Zadanie</option><option>Monit</option><option>Termin procesowy</option><option>Płatność</option></select></div><div><label>Termin</label><input type='date' name='due_date'></div><div class='full'><label>Co trzeba zrobić? *</label><input name='title' required></div><div><label>Priorytet</label><select name='priority'><option value='normal'>Normalny</option><option value='high'>Wysoki</option></select></div><div class='full'><label>Czekamy na / zależność</label><input name='depends_on'></div><input type='hidden' name='_multi_assignees' value='1'>{assignees_html_task}<div class='full'><button class='btn primary'>Dodaj</button></div></form></div>
          <div class='card quick-add-card' id='deadline'><h2>Termin procesowy</h2><div class='small muted' style='margin-bottom:10px'>Pomocnicze wyliczenie — dzień początkowy nie jest liczony; końcowa sobota/niedziela/święto jest przesuwana. Zawsze zweryfikuj podstawę prawną.</div><form method='post' action='/deadline/create' class='form-grid'><input type='hidden' name='return_to' value='/today'><div class='full'><label>Sprawa *</label><select name='case_id' required><option value=''>— wybierz —</option>{case_opts}</select></div><div class='full'><label>Czynność *</label><input name='title' required placeholder='np. Wnieść odpowiedź na zażalenie'></div><div><label>Data początkowa *</label><input type='date' name='base_date' required></div><div><label>Liczba dni *</label><input type='number' min='0' max='3650' name='days' required value='7'></div><div><label>Sposób liczenia</label><select name='rule'><option value='calendar'>Dni kalendarzowe / procesowe</option><option value='business'>Dni robocze</option></select></div><div><label>Priorytet</label><select name='priority'><option value='high'>Wysoki</option><option value='normal'>Normalny</option></select></div><div class='full'><label>Podstawa / źródło terminu</label><input name='source' placeholder='np. doręczenie 11.09.2026, art. ...'></div><input type='hidden' name='_multi_assignees' value='1'>{assignees_html_task}<div class='full'><button class='btn primary'>Wylicz i dodaj termin</button></div></form></div>
          <div class='card quick-add-card'><h2>Zdarzenie na osi czasu</h2><form method='post' action='/quick/event' class='form-grid'><input type='hidden' name='return_to' value='/quick-add?done=zdarzenie'><div class='full'><label>Sprawa *</label><select name='case_id' required><option value=''>— wybierz —</option>{case_opts}</select></div><div><label>Data</label><input type='date' name='event_date' value='{date.today().isoformat()}'></div><div><label>Typ</label><select name='event_type'>{event_opts}</select></div><div class='full'><label>Tytuł *</label><input name='title' required></div><div class='full'><label>Opis</label><textarea name='description'></textarea></div><div class='full'><button class='btn primary'>Dodaj zdarzenie</button></div></form></div>
          <div class='card quick-add-card'><h2>Notatka</h2><form method='post' action='/quick/note' class='form-grid'><input type='hidden' name='return_to' value='/quick-add?done=notatka'><div class='full'><label>Sprawa *</label><select name='case_id' required><option value=''>— wybierz —</option>{case_opts}</select></div><div class='full'><label>Treść *</label><textarea name='note' required></textarea></div><div class='full'><button class='btn primary'>Dodaj notatkę</button></div></form></div>
          <div class='card quick-add-card'><h2>Dokument / pismo</h2><form method='post' enctype='multipart/form-data' action='/quick/document' class='form-grid'><input type='hidden' name='return_to' value='/quick-add?done=dokument'><div class='full'><label>Sprawa *</label><select name='case_id' required><option value=''>— wybierz —</option>{case_opts}</select></div><div><label>Data dokumentu</label><input type='date' name='doc_date'></div><div><label>Data wpływu</label><input type='date' name='received_date'></div><div><label>Data doręczenia</label><input type='date' name='delivered_date'></div><div><label>Rodzaj</label><select name='doc_type'>{doc_opts}</select></div><div><label>Status</label><select name='doc_status'>{doc_status_opts}</select></div><div><label>Nadawca</label><input name='sender'></div><div><label>Autor dokumentu</label><input name='document_author'></div><div><label>Tagi</label><input name='tags' placeholder='np. pilne, dowód'></div><div class='full'><label>Tytuł *</label><input name='title' required></div><div class='full'><label>Opis</label><input name='description'></div><div class='full'><label>Pismo / dokument główny</label><input type='file' name='file'></div><div class='full'><label>Załączniki do pisma</label><input type='file' name='attachments[]' multiple><div class='small muted'>Możesz zaznaczyć kilka plików. Zostaną zapisane pod pismem jako jego załączniki.</div></div><div class='full'><button class='btn primary'>Dodaj dokument</button></div></form></div>
        </div>"""
        self.send_html(layout('Dodaj czynność',body))


    def deadline_page(self,qs):
        self.redirect('/quick-add#deadline')


    def clear_case_next_date(self,cid,f):
        audit = self.rk_runtime.audit
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        safe_back = self.rk_runtime.safe_back
        author=self.current_author(f)
        with db() as con:
            row=con.execute('SELECT id,title,next_date,next_step FROM cases WHERE id=?',(cid,)).fetchone()
            if not row:return self.send_error(404)
            if case_read_only(con,cid):return self.send_error(403)
            if row['next_date']:
                con.execute("UPDATE cases SET next_date='',next_step='',updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(author,cid))
                audit(con,cid,'case',cid,'Wyczyszczono następny termin sprawy',
                    f"Data: {row['next_date']} · czynność: {row['next_step']}",author)
        return self.redirect(safe_back(f.get('return_to'),f'/case/{cid}?tab=deadlines'))


    def deadline_create(self,f):
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        selected_ids = self.rk_runtime.selected_ids
        set_task_assignees = self.rk_runtime.set_task_assignees
        sync_task_alert = self.rk_runtime.sync_task_alert
        try: cid=int(f.get('case_id','0') or 0)
        except ValueError: cid=0
        title=(f.get('title') or '').strip()
        if not cid or not title: return self.redirect('/quick-add#deadline')
        try: days=int(f.get('days','0') or 0)
        except ValueError: days=-1
        try:
            due_date,rule_label=calculate_deadline(f.get('base_date',''),days,f.get('rule','calendar'))
        except ValueError as exc:
            return self.send_html(layout('Błąd terminu',f"<div class='card'><h1>Nie udało się wyliczyć terminu</h1><p>{esc(exc)}</p><a class='btn' href='/quick-add#deadline'>Wróć</a></div>"),400)
        try: assigned=int(f.get('assigned_user_id','') or 0) or None
        except ValueError: assigned=None
        a=self.current_author(f); source=(f.get('source') or '').strip(); priority=f.get('priority','high')
        with db() as con:
            if not con.execute('SELECT 1 FROM cases WHERE id=?',(cid,)).fetchone(): return self.send_error(404)
            if case_read_only(con,cid): return self.send_error(403,'Sprawa zakończona jest tylko do odczytu.')
            cur=con.execute("""INSERT INTO tasks(case_id,title,due_date,status,priority,assigned_user_id,depends_on,notes,task_type,
                              created_by,updated_by,deadline_base_date,deadline_days,deadline_rule,deadline_source,deadline_manual)
                              VALUES(?,?,?,'open',?,?,?,?,?,?,?,?,?,?,?,0)""",
                            (cid,title,due_date,priority,assigned,'',source,'Termin procesowy',a,a,
                             f.get('base_date',''),days,rule_label,source))
            if f.get('_multi_assignees')=='1':
                set_task_assignees(con,cur.lastrowid,selected_ids(f,con))
            sync_task_alert(con,cur.lastrowid,a)
            details=(f"Czynność: {_change_value(title)}\nData początkowa: {_change_value(f.get('base_date',''))}\n"
                     f"Reguła: {_change_value(str(days)+' '+rule_label)}\nWyliczony termin: {_change_value(due_date)}")
            if source: details += f"\nPodstawa / źródło: {_change_value(source)}"
            audit(con,cid,'task',cur.lastrowid,'Dodano termin procesowy',details,a)
        target=(f.get('return_to','') or '').strip()
        self.redirect(target if target.startswith('/') else '/today')


    def quick_event_add(self,f):
        try: cid=int(f.get('case_id','0') or 0)
        except ValueError: cid=0
        if not cid: return self.redirect('/quick-add')
        return self.event_add(cid,f)


    def quick_note_add(self,f):
        try: cid=int(f.get('case_id','0') or 0)
        except ValueError: cid=0
        if not cid: return self.redirect('/quick-add')
        return self.note_add(cid,f)


    def quick_document_add(self,f,files):
        try: cid=int(f.get('case_id','0') or 0)
        except ValueError: cid=0
        if not cid: return self.redirect('/quick-add')
        return self.document_add(cid,f,files)


    def case_next_action(self,cid,f):
        audit = self.rk_runtime.audit
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        describe_changes = self.rk_runtime.describe_changes
        a=self.current_author(f)
        new={'next_step':(f.get('next_step') or '').strip(),'next_date':(f.get('next_date') or '').strip(),'waiting_for':(f.get('waiting_for') or '').strip()}
        with db() as con:
            old=con.execute('SELECT * FROM cases WHERE id=?',(cid,)).fetchone()
            if not old: return self.send_error(404)
            if case_read_only(con,cid): return self.send_error(403,'Sprawa zakończona jest tylko do odczytu.')
            details=describe_changes(old,new,{'next_step':'Następny krok','next_date':'Data następnego ruchu','waiting_for':'Czekamy na'})
            con.execute("UPDATE cases SET next_step=?,next_date=?,waiting_for=?,updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(new['next_step'],new['next_date'],new['waiting_for'],a,cid))
            if details: audit(con,cid,'case',cid,'Zmieniono następny ruch',details,a)
        self.redirect(f'/case/{cid}')


    def case_next_action_complete(self,cid,f):
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        if not self.ensure_case_editable(cid): return
        a=self.current_author(f)
        with db() as con:
            c=con.execute("SELECT next_step,next_date,waiting_for FROM cases WHERE id=?",(cid,)).fetchone()
            if not c: return self.send_error(404)
            title=(c['next_step'] or '').strip()
            if title:
                desc=[]
                if c['next_date']: desc.append('termin: '+fmt_date(c['next_date']))
                if c['waiting_for']: desc.append('czekaliśmy na: '+c['waiting_for'])
                audit(con,cid,'case',cid,'Wykonano następny ruch',title+((' · '+' · '.join(desc)) if desc else ''),a)
                con.execute("UPDATE cases SET next_step='',next_date='',waiting_for='',updated_by=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(a,cid))
        self.redirect(f'/case/{cid}')


    def alert_create(self, f):
        ALERT_PRIORITIES = self.rk_runtime.ALERT_PRIORITIES
        ALERT_TYPES = self.rk_runtime.ALERT_TYPES
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        sync_alert_task = self.rk_runtime.sync_alert_task
        sync_task_alert = self.rk_runtime.sync_task_alert
        ux6_choice_exists = self.rk_runtime.ux6_choice_exists
        title = (f.get('title') or '').strip()
        d = (f.get('alert_date') or '').strip()
        if not title or not d:
            return self.redirect(f.get('return_to') or '/calendar')
        try: cid = int(f.get('case_id') or 0) or None
        except ValueError: cid = None
        try: assigned = int(f.get('assigned_user_id') or 0) or None
        except ValueError: assigned = None
        a = self.current_author(f)
        typ = (f.get('alert_type') or 'Inne').strip()
        pr = (f.get('priority') or 'normal').strip()
        if typ not in ALERT_TYPES and not ux6_choice_exists(db,'alert_type',typ): typ = 'Inne'
        if pr not in ALERT_PRIORITIES: pr = 'normal'
        with db() as con:
            cur = con.execute("""INSERT INTO alerts(case_id,alert_date,alert_type,title,description,priority,status,
                                 assigned_user_id,created_by) VALUES(?,?,?,?,?,?,'open',?,?)""",
                              (cid,d,typ,title,(f.get('description') or '').strip(),pr,assigned,a))
            task_id = sync_alert_task(con,cur.lastrowid,a)
            if task_id:
                sync_task_alert(con,task_id,a)
            if cid:
                extra = "\nUtworzono powiązane zadanie." if task_id else ""
                audit(con,cid,'alert',cur.lastrowid,'Dodano alert',f"{typ}: {_change_value(title)}\nData: {_change_value(d)}{extra}",a)
        target = (f.get('return_to') or '/calendar').strip()
        self.redirect(target if target.startswith('/') else '/calendar')


    def alert_toggle(self, aid, f):
        db = self.rk_runtime.db
        a=self.current_author(f)
        with db() as con:
            r = con.execute("SELECT * FROM alerts WHERE id=?", (aid,)).fetchone()
            if not r:
                return self.send_error(404)
            status = 'done' if r['status'] == 'open' else 'open'
            con.execute("UPDATE alerts SET status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?", (status, aid))
            if r['source_type']=='task' and r['source_id']:
                completed_at='' if status=='open' else datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                completed_by='' if status=='open' else a
                con.execute("UPDATE tasks SET status=?,completed_at=?,completed_by=?,updated_by=? WHERE id=?",
                            (status,completed_at,completed_by,a,r['source_id']))
        self.redirect(f.get('return_to') or '/calendar')


    def alert_delete(self, aid, f):
        db = self.rk_runtime.db
        move_to_trash = self.rk_runtime.move_to_trash
        a=self.current_author(f)
        with db() as con:
            r=con.execute("SELECT * FROM alerts WHERE id=?", (aid,)).fetchone()
            if r and r['source_type']=='task' and r['source_id']:
                # Zadanie i jego wpis w kalendarzu są jednym elementem roboczym.
                move_to_trash(con,'task',int(r['source_id']),a)
            con.execute("DELETE FROM alerts WHERE id=?", (aid,))
        self.redirect(f.get('return_to') or '/calendar')


    def deadline_suggestion_accept(self, sid, f):
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        sync_task_alert = self.rk_runtime.sync_task_alert
        with db() as con:
            sg = con.execute("SELECT * FROM deadline_suggestions WHERE id=? AND status='open'", (sid,)).fetchone()
            if not sg:
                return self.send_error(404)
            if not sg['base_date'] or sg['days'] is None:
                return self.send_html(layout('Termin wymaga danych', "<div class='card'><h1>Brakuje daty początkowej</h1><p>Uzupełnij datę doręczenia/wpływu dokumentu przed utworzeniem terminu.</p></div>", 'cases'), 400)
            try:
                due, rule_label = calculate_deadline(sg['base_date'], int(sg['days']), sg['rule'])
            except ValueError as exc:
                return self.send_html(layout('Termin', f"<div class='card'><p>{esc(exc)}</p></div>", 'cases'), 400)
            a = self.current_author(f)
            source = f"Jawny termin z dokumentu: {sg['source_text']} — zatwierdzony przez użytkownika"
            cur = con.execute("""INSERT INTO tasks(case_id,title,due_date,status,priority,depends_on,notes,task_type,created_by,updated_by,
                               deadline_base_date,deadline_days,deadline_rule,deadline_source,deadline_manual)
                               VALUES(?,?,?,'open','high','',?,'Termin procesowy',?,?,?,?,?,?,0)""",
                              (sg['case_id'], sg['suggested_title'], due, source, a, a,
                               sg['base_date'], sg['days'], rule_label, source))
            sync_task_alert(con,cur.lastrowid,a)
            con.execute("UPDATE deadline_suggestions SET status='accepted' WHERE id=?", (sid,))
            con.execute("""INSERT OR IGNORE INTO smart_links(case_id,source_type,source_id,target_type,target_id,relation_type,note,auto_created,created_by)
                           VALUES(?,?,?,?,?,'uruchamia termin',?,0,?)""",
                        (sg['case_id'], 'document', sg['document_id'], 'task', cur.lastrowid, 'Termin zatwierdzony przez użytkownika', a))
            audit(con, sg['case_id'], 'task', cur.lastrowid, 'Zatwierdzono sugestię terminu',
                  f"Źródło: {_change_value(sg['source_text'])}\nTermin: {_change_value(due)}", a)
        target = f.get('return_to') or f"/case/{sg['case_id']}#deadlines"
        self.redirect(target if target.startswith('/') else f"/case/{sg['case_id']}#deadlines")


    def task_edit(self,tid,qs=None):
        assignee_html = self.rk_runtime.assignee_html
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        linked_records_panel = self.rk_runtime.linked_records_panel
        row_get = self.rk_runtime.row_get
        safe_back = self.rk_runtime.safe_back
        user_display_name = self.rk_runtime.user_display_name
        qs=qs or {}
        return_to=(qs.get('return_to') or [''])[0].strip()
        with db() as con:
            t=con.execute("SELECT t.*,c.signature,c.title case_title FROM tasks t JOIN cases c ON c.id=t.case_id WHERE t.id=?",(tid,)).fetchone()
            users=con.execute("SELECT id,author_name,function FROM users WHERE is_active=1 ORDER BY author_name").fetchall()
        if not t: return self.send_error(404)
        with db() as con: related_nav=linked_records_panel(con,'task',t)
        prio='<option value="normal" {n}>Normalny</option><option value="high" {h}>Wysoki</option>'.format(n='selected' if t['priority']=='normal' else '',h='selected' if t['priority']=='high' else '')
        stat='<option value="open" {o}>Otwarte</option><option value="done" {d}>Wykonane</option>'.format(o='selected' if t['status']=='open' else '',d='selected' if t['status']=='done' else '')
        user_opts='<option value="">— nie przypisano —</option>'+''.join(f"<option value='{u['id']}' {'selected' if t['assigned_user_id']==u['id'] else ''}>{esc(user_display_name(u))}</option>" for u in users)
        type_opts=''.join(f"<option value='{esc(x)}' {'selected' if row_get(t,'task_type','Zadanie')==x else ''}>{esc(x)}</option>" for x in ["Zadanie","Monit","Termin procesowy","Płatność"])
        back_href=return_to if return_to.startswith('/') else f"/case/{t['case_id']}"
        deadline_info=''
        if row_get(t,'deadline_base_date',''):
            manual=' · <b>termin skorygowany ręcznie</b>' if int(row_get(t,'deadline_manual',0) or 0) else ''
            deadline_info=f"<div class='notice deadline-note'><b>Termin wyliczony pomocniczo:</b> od {fmt_date(t['deadline_base_date'])} + {esc(str(row_get(t,'deadline_days','')))} {esc(row_get(t,'deadline_rule',''))}. {esc(row_get(t,'deadline_source',''))}{manual}</div>"
        body=f'''<div class="topbar"><div><h1>Edytuj zadanie</h1><div class="sub">{esc(t['signature'] or t['case_title'])}</div></div></div>{deadline_info}<div class="card"><form method="post" action="/task/{tid}/update" class="form-grid" data-autosave="1"><input type="hidden" name="case_id" value="{t['case_id']}"><input type="hidden" name="return_to" value="{esc(return_to)}"><div><label>Rodzaj</label><select name="task_type">{type_opts}</select></div><div class="full"><label>Zadanie</label><input name="title" required value="{esc(t['title'])}"></div><div><label>Termin</label><input type="date" name="due_date" value="{esc(t['due_date'])}"><div class="small muted">Możesz ręcznie skorygować termin. Historia zachowa zmianę.</div></div><div><label>Priorytet</label><select name="priority">{prio}</select></div><div><label>Status</label><select name="status">{stat}</select></div><div><label>Wykonawca</label><select name="assigned_user_id">{user_opts}</select></div><div class="full"><label>Zależność / czekamy na</label><input name="depends_on" value="{esc(t['depends_on'])}"></div><div class="full"><label>Notatki</label><textarea name="notes">{esc(t['notes'])}</textarea></div><div class="full"><button class="btn primary">Zapisz zmiany</button> <a class="btn" href="{esc(back_href)}">Anuluj</a></div></form></div>'''
        # Przycisk usunięcia również dla Terminów procesowych; operacja przenosi do Kosza.
        with db() as con:
            assignees_html_task=assignee_html(con,'task',tid)
        body += (f"<div class='card'><h3>Przypisani do zadania / terminu</h3>"
                 f"<form method='post' action='/task/{tid}/assignees' class='form-grid'>"
                 f"{assignees_html_task}<div class='full'><button class='btn primary'>Zapisz osoby</button></div>"
                 "</form></div>")
        body += related_nav + self.caseflow_task_summary(tid)
        body += (f"<div class='card'><h3>Usuń zadanie / termin</h3>"
                 f"<form method='post' action='/task/{tid}/delete' "
                 "onsubmit='return confirm(&quot;Przenieść termin lub zadanie do Kosza?&quot;)'>"
                 f"<input type='hidden' name='case_id' value='{t['case_id']}'>"
                 f"<input type='hidden' name='return_to' value='{esc(safe_back(return_to,back_href))}'>"
                 "<button class='btn danger' type='submit'>Przenieś do Kosza</button></form></div>")
        self.send_html(layout('Edycja zadania',body,'tasks'))


    def task_update(self,tid,f):
        ACTIONABLE_ALERT_TYPES = self.rk_runtime.ACTIONABLE_ALERT_TYPES
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        describe_changes = self.rk_runtime.describe_changes
        row_get = self.rk_runtime.row_get
        set_task_assignees = self.rk_runtime.set_task_assignees
        sync_task_alert = self.rk_runtime.sync_task_alert
        user_display_name = self.rk_runtime.user_display_name
        ux6_choice_exists = self.rk_runtime.ux6_choice_exists
        cid=int(f.get('case_id','0') or 0); a=self.current_author(f)
        try: assigned=int(f.get('assigned_user_id','') or 0) or None
        except ValueError: assigned=None
        task_type=(f.get('task_type') or 'Zadanie').strip()
        if task_type not in ACTIONABLE_ALERT_TYPES and not ux6_choice_exists(db,'task_type',task_type):
            task_type='Zadanie'
        new={
            'title':f.get('title','').strip(),'due_date':f.get('due_date',''),'status':f.get('status','open'),
            'priority':f.get('priority','normal'),'assigned_user_id':assigned,'depends_on':f.get('depends_on','').strip(),
            'notes':f.get('notes','').strip(),'task_type':task_type
        }
        with db() as con:
            old=con.execute("SELECT * FROM tasks WHERE id=?",(tid,)).fetchone()
            if not old: return self.send_error(404)
            if old['status']!='done' and new['status']=='done' and self.caseflow_before_finish(tid,f):return
            cid=old['case_id']
            details=describe_changes(old,new,{
                'title':'Zadanie','task_type':'Rodzaj','due_date':'Termin','status':'Status','priority':'Priorytet',
                'depends_on':'Zależność / czekamy na','notes':'Notatki'
            },compact_fields={'notes'})
            if old['assigned_user_id'] != assigned:
                old_u=con.execute("SELECT author_name,function FROM users WHERE id=?",(old['assigned_user_id'],)).fetchone() if old['assigned_user_id'] else None
                new_u=con.execute("SELECT author_name,function FROM users WHERE id=?",(assigned,)).fetchone() if assigned else None
                line=f"• Wykonawca: {_change_value(user_display_name(old_u) if old_u else '—')} → {_change_value(user_display_name(new_u) if new_u else '—')}"
                details=(details+'\n'+line).strip()
            deadline_manual=int(row_get(old,'deadline_manual',0) or 0)
            if row_get(old,'deadline_base_date','') and old['due_date'] != new['due_date']:
                deadline_manual=1
                details=(details+'\n'+f"• Tryb terminu: {_change_value('wyliczony automatycznie')} → {_change_value('skorygowany ręcznie')}").strip()
            completed_at=row_get(old,'completed_at',''); completed_by=row_get(old,'completed_by','')
            if old['status']!='done' and new['status']=='done':
                completed_at=datetime.now().strftime('%Y-%m-%d %H:%M:%S'); completed_by=a
            elif old['status']=='done' and new['status']!='done':
                completed_at=''; completed_by=''
            con.execute("""UPDATE tasks SET title=?,due_date=?,status=?,priority=?,assigned_user_id=?,depends_on=?,notes=?,
                           task_type=?,updated_by=?,deadline_manual=?,completed_at=?,completed_by=? WHERE id=?""",
                        (new['title'],new['due_date'],new['status'],new['priority'],assigned,new['depends_on'],new['notes'],
                         task_type,a,deadline_manual,completed_at,completed_by,tid))
            if old['assigned_user_id'] != assigned:
                set_task_assignees(con,tid,[assigned] if assigned else [])
            sync_task_alert(con,tid,a)
            if details: audit(con,cid,'task',tid,'Edytowano zadanie',details,a)
        target=(f.get('return_to','') or '').strip()
        self._rk_autosave_committed=True
        self.redirect(target if target.startswith('/') else f'/case/{cid}')


    def task_add(self,cid,f):
        ACTIONABLE_ALERT_TYPES = self.rk_runtime.ACTIONABLE_ALERT_TYPES
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        case_read_only = self.rk_runtime.case_read_only
        db = self.rk_runtime.db
        selected_ids = self.rk_runtime.selected_ids
        set_task_assignees = self.rk_runtime.set_task_assignees
        sync_task_alert = self.rk_runtime.sync_task_alert
        user_display_name = self.rk_runtime.user_display_name
        ux6_choice_exists = self.rk_runtime.ux6_choice_exists
        a=self.current_author(f); title=f.get('title','').strip()
        if not title:
            target=(f.get('return_to','') or '').strip()
            return self.redirect(target if target.startswith('/') else f'/case/{cid}')
        try: assigned=int(f.get('assigned_user_id','') or 0) or None
        except ValueError: assigned=None
        task_type=(f.get('task_type') or 'Zadanie').strip()
        if task_type not in ACTIONABLE_ALERT_TYPES and not ux6_choice_exists(db,'task_type',task_type):
            task_type='Zadanie'
        with db() as con:
            if not con.execute("SELECT 1 FROM cases WHERE id=?",(cid,)).fetchone(): return self.send_error(404)
            if case_read_only(con,cid): return self.send_error(403,'Sprawa zakończona jest tylko do odczytu.')
            cur=con.execute("""INSERT INTO tasks(case_id,title,due_date,status,priority,assigned_user_id,depends_on,notes,task_type,created_by,updated_by)
                               VALUES(?,?,?,'open',?,?,?,?,?,?,?)""",
                            (cid,title,f.get('due_date',''),f.get('priority','normal'),assigned,
                             f.get('depends_on','').strip(),f.get('notes','').strip(),task_type,a,a))
            if f.get('_multi_assignees')=='1':
                ids=selected_ids(f,con)
                set_task_assignees(con,cur.lastrowid,ids)
                assigned=ids[0] if ids else None
            sync_task_alert(con,cur.lastrowid,a)
            assigned_row=con.execute("SELECT author_name,function FROM users WHERE id=?",(assigned,)).fetchone() if assigned else None
            details=(f"Zadanie: {_change_value(title)}\n"
                     f"Rodzaj: {_change_value(task_type)}\n"
                     f"Termin: {_change_value(f.get('due_date',''))}\n"
                     f"Priorytet: {_change_value('Wysoki' if f.get('priority','normal')=='high' else 'Normalny')}\n"
                     f"Wykonawca: {_change_value(user_display_name(assigned_row) if assigned_row else '—')}")
            if f.get('depends_on','').strip(): details += f"\nZależność: {_change_value(f.get('depends_on','').strip())}"
            audit(con,cid,'task',cur.lastrowid,'Dodano zadanie',details,a)
        target=(f.get('return_to','') or '').strip()
        self.redirect(target if target.startswith('/') else f'/case/{cid}')


    def task_add_global(self,f):
        try: cid=int(f.get('case_id','0') or 0)
        except ValueError: cid=0
        if not cid: return self.redirect('/tasks')
        f=dict(f)
        if not (f.get('return_to','') or '').strip(): f['return_to']='/tasks'
        return self.task_add(cid,f)


    def task_toggle(self,tid,f):
        _change_value = self.rk_runtime._change_value
        audit = self.rk_runtime.audit
        db = self.rk_runtime.db
        sync_task_alert = self.rk_runtime.sync_task_alert
        cid=int(f.get('case_id','0') or 0); a=self.current_author(f)
        with db() as con:
            r=con.execute("SELECT status,title,case_id FROM tasks WHERE id=?",(tid,)).fetchone()
            if r:
                cid=r['case_id']; new='done' if r['status']!='done' else 'open'
                if new=='done' and self.caseflow_before_finish(tid,f):return
                completed_at='' if new=='open' else datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                completed_by='' if new=='open' else a
                con.execute("UPDATE tasks SET status=?,updated_by=?,completed_at=?,completed_by=? WHERE id=?",(new,a,completed_at,completed_by,tid))
                sync_task_alert(con,tid,a)
                audit(con,cid,'task',tid,'Zadanie oznaczono jako wykonane' if new=='done' else 'Cofnięto wykonanie zadania',f"Zadanie: {_change_value(r['title'])}",a)
        target=(f.get('return_to','') or '').strip()
        self.redirect(target if target.startswith('/') else (f'/case/{cid}' if cid else '/tasks'))


    def task_delete(self,tid,f):
        db = self.rk_runtime.db
        move_to_trash = self.rk_runtime.move_to_trash
        cid=int(f.get('case_id','0') or 0); a=self.current_author(f)
        with db() as con:
            row=con.execute("SELECT case_id FROM tasks WHERE id=?",(tid,)).fetchone(); cid=row['case_id'] if row else cid
            con.execute("DELETE FROM alerts WHERE source_type='task' AND source_id=?",(tid,))
            move_to_trash(con,'task',tid,a)
        target=(f.get('return_to','') or '').strip()
        self.redirect(target if target.startswith('/') else (f'/case/{cid}' if cid else '/tasks'))


    def tasks_page(self,qs):
        assignee_html = self.rk_runtime.assignee_html
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        dependency_blocking_counts = self.rk_runtime.dependency_blocking_counts
        internal_signature_text = self.rk_runtime.internal_signature_text
        layout = self.rk_runtime.layout
        load_external_signature_map = self.rk_runtime.load_external_signature_map
        primary_signature_fast = self.rk_runtime.primary_signature_fast
        row_get = self.rk_runtime.row_get
        task_assignees_map = self.rk_runtime.task_assignees_map
        user_display_name = self.rk_runtime.user_display_name
        show=(qs.get('show') or ['open'])[0]; mine=(qs.get('mine') or [''])[0]=='1'
        flt=(qs.get('filter') or [''])[0].strip().lower()
        if flt not in {'','overdue','today','7d','high','undated'}: flt=''
        u=current_request_user(); uid=u['id'] if u else 0
        current_return=f"/tasks?show={quote(show)}"+('&mine=1' if mine else '')+(('&filter='+quote(flt)) if flt else '')
        today=date.today().isoformat(); week_end=(date.today()+timedelta(days=7)).isoformat()
        with db() as con:
            sql="""SELECT t.*,c.title case_title,c.signature,c.internal_signature,u.author_name assigned_name,u.function assigned_function
                   FROM tasks t JOIN cases c ON c.id=t.case_id LEFT JOIN users u ON u.id=t.assigned_user_id WHERE 1=1"""; params=[]
            if show!='all': sql += " AND t.status='open'"
            if mine:
                sql += " AND (EXISTS(SELECT 1 FROM task_assignees ta WHERE ta.task_id=t.id AND ta.user_id=?) OR (t.assigned_user_id=? AND NOT EXISTS(SELECT 1 FROM task_assignees ta WHERE ta.task_id=t.id)))"
                params.extend([uid,uid])
            if flt=='overdue': sql += " AND t.status='open' AND t.due_date<>'' AND t.due_date<?"; params.append(today)
            elif flt=='today': sql += " AND t.status='open' AND t.due_date=?"; params.append(today)
            elif flt=='7d': sql += " AND t.status='open' AND t.due_date>? AND t.due_date<=?"; params.extend([today,week_end])
            elif flt=='high': sql += " AND t.status='open' AND t.priority='high'"
            elif flt=='undated': sql += " AND t.status='open' AND t.due_date=''"
            sql += " ORDER BY t.status,CASE WHEN t.due_date='' THEN 1 ELSE 0 END,t.due_date,CASE t.priority WHEN 'high' THEN 0 ELSE 1 END"
            rows=con.execute(sql,params).fetchall()
            block_counts=dependency_blocking_counts(con,[r['id'] for r in rows])
            task_sig_map=load_external_signature_map(con,[r['case_id'] for r in rows])
            cases=con.execute("SELECT id,signature,internal_signature,title,status,closed_edit_unlocked FROM cases ORDER BY status='closed',signature='',signature,title").fetchall()
            case_sig_map=load_external_signature_map(con,[r['id'] for r in cases])
            users=con.execute("SELECT id,author_name,function FROM users WHERE is_active=1 ORDER BY author_name").fetchall()
        with db() as con: task_people=task_assignees_map(con,[r['id'] for r in rows])
        parts=[]
        for r in rows:
            toggle='↩' if r['status']=='done' else '✓'; label=primary_signature_fast(r['case_id'],r['signature'],task_sig_map); cls='muted' if r['status']=='done' else ''
            dep=f"<div class='small muted'>zależność: {esc(r['depends_on'])}</div>" if r['depends_on'] else ''
            assigned='—'
            if r['assigned_name']: assigned=r['assigned_name']+((' — '+r['assigned_function']) if r['assigned_function'] else '')
            assigned=task_people.get(r['id']) or assigned
            auth=[]
            if r['created_by']: auth.append('autor: '+esc(r['created_by']))
            if r['updated_by'] and r['updated_by']!=r['created_by']: auth.append('zmiana: '+esc(r['updated_by']))
            auth_html=f"<div class='author'>{' · '.join(auth)}</div>" if auth else ''
            prio='Wysoki' if r['priority']=='high' else 'Normalny'
            blocked=block_counts.get(r['id'],0)
            blocked_note=(f"<div class='small'><a class='case-link' href='/task/{r['id']}/dependencies'>⏳ {blocked} niespełnionych zależności</a></div>" if blocked else '')
            deadline_meta=''
            if row_get(r,'deadline_base_date',''):
                manual=' · ręcznie skorygowany' if int(row_get(r,'deadline_manual',0) or 0) else ''
                deadline_meta=f"<div class='small deadline-meta'>wyliczono: {fmt_date(r['deadline_base_date'])} + {esc(str(row_get(r,'deadline_days','')))} {esc(row_get(r,'deadline_rule',''))}{manual}</div>"
            edit_return=quote(current_return,safe='')
            parts.append(f"<tr><td><form method='post' action='/task/{r['id']}/toggle'><input type='hidden' name='case_id' value='{r['case_id']}'><input type='hidden' name='return_to' value='{esc(current_return)}'><button class='btn small'>{toggle}</button></form></td><td><a class='case-link' href='/case/{r['case_id']}'>{esc(label)}</a><div class='small muted'>{esc(internal_signature_text(r['internal_signature']))}</div></td><td class='{cls}'><span class='mini-badge'>{esc(row_get(r,'task_type','Zadanie') or 'Zadanie')}</span> <a class='case-link' href='/task/{r['id']}/edit'><b>{esc(r['title'])}</b></a>{dep}{deadline_meta}{blocked_note}{auth_html}</td><td>{fmt_date(r['due_date'])}</td><td>{esc(assigned)}</td><td>{prio}</td><td class='nowrap'><a class='btn small' href='/task/{r['id']}/edit?return_to={edit_return}'>Edytuj</a> <form style='display:inline' method='post' action='/task/{r['id']}/delete' onsubmit=\"return confirm('Przenieść zadanie do Kosza?');\"><input type='hidden' name='case_id' value='{r['case_id']}'><input type='hidden' name='return_to' value='{esc(current_return)}'><button class='btn small danger'>Do kosza</button></form></td></tr>")
        trs=''.join(parts) or '<tr><td colspan=7><div class="empty compact-empty"><b>Brak zadań do pokazania.</b><div class="small">Dodaj nowe zadanie przyciskiem u góry.</div></div></td></tr>'
        qp='&mine=1' if mine else ''; a1='primary' if show=='open' else ''; a2='primary' if show=='all' else ''
        mine_button="<a class='btn primary' href='/tasks?show=open&mine=1'>Moje zadania</a> <a class='btn' href='/tasks?show=open'>Wszystkie zadania</a>" if mine else "<a class='btn' href='/tasks?show=open&mine=1'>Moje zadania</a>"
        def filter_link(key,label):
            active='primary' if flt==key else ''
            q=f"/tasks?show=open"+('&mine=1' if mine else '')+(('&filter='+key) if key else '')
            return f"<a class='btn small {active}' href='{q}'>{label}</a>"
        filter_bar="<div class='quick-filter-bar'><span class='small muted'>Szybkie filtry:</span> "+''.join([filter_link('','Wszystkie otwarte'),filter_link('overdue','Po terminie'),filter_link('today','Dzisiaj'),filter_link('7d','7 dni'),filter_link('high','Wysoki priorytet'),filter_link('undated','Bez terminu')])+"</div>"
        case_opts=[]
        for c in cases:
            sig=primary_signature_fast(c['id'],c['signature'],case_sig_map)
            prefix='' if sig=='Bez sygnatury' else sig+' — '
            case_opts.append(f"<option value='{c['id']}'>{esc(prefix+c['title'])} · {esc(internal_signature_text(c['internal_signature']))}</option>")
        user_opts='<option value="">— nie przypisano —</option>'+''.join(f"<option value='{x['id']}'>{esc(user_display_name(x))}</option>" for x in users)
        with db() as con: assignees_html_task=assignee_html(con,'task')
        create_form=(f"""<details class='card add-panel' id='new-task'><summary><span class='add-panel-plus'>＋</span><span><b>Dodaj zadanie</b><small>Formularz pokaże się dopiero tutaj.</small></span></summary><div class='add-panel-body'>
        <form method='post' action='/task/create' class='form-grid'><input type='hidden' name='return_to' value='/tasks'>
        <div class='full'><label>Sprawa *</label><select name='case_id' required><option value=''>— wybierz sprawę —</option>{''.join(case_opts)}</select></div>
        <div><label>Rodzaj</label><select name='task_type'><option>Zadanie</option><option>Monit</option><option>Termin procesowy</option><option>Płatność</option></select></div><div><label>Termin</label><input type='date' name='due_date'></div>
        <div class='full'><label>Co trzeba zrobić? *</label><input name='title' required placeholder='np. Przygotować odpowiedź na pismo'></div><div><label>Priorytet</label><select name='priority'><option value='normal'>Normalny</option><option value='high'>Wysoki</option></select></div>

        <details class='advanced-fields full'><summary>Więcej opcji</summary><div class='form-grid'><div class='full'><label>Zależność / czekamy na</label><input name='depends_on'></div><div class='full'><label>Notatki</label><textarea name='notes'></textarea></div></div></details>
        <input type='hidden' name='_multi_assignees' value='1'>{assignees_html_task}<div class='full'><button class='btn primary'>Dodaj zadanie</button></div></form></div></details>""" if cases else "<div class='notice'>Najpierw dodaj aktywną sprawę, aby utworzyć zadanie.</div>")
        save_view=self._save_view_form(self.path)
        body=f"""<div class='topbar'><div><h1>{'Moje zadania' if mine else 'Zadania'}</h1><div class='sub'>Najpierw lista zadań. Formularz dodawania otwierasz tylko wtedy, kiedy go potrzebujesz.</div></div><div><button class='btn primary' type='button' data-open-details='new-task'>+ Dodaj zadanie</button> <a class='btn' href='/deadline'>+ Termin procesowy</a> {mine_button}</div></div>{filter_bar}{save_view}<div class='card content-first'><div class='section-head'><div><h2>{'Moje zadania' if mine else 'Lista zadań'}</h2><div class='small muted'>Kliknij ✓, aby oznaczyć jako wykonane. Wykonane zadania pozostają w historii.</div></div><div><a class='btn small {a1}' href='/tasks?show=open{qp}'>Otwarte</a> <a class='btn small {a2}' href='/tasks?show=all{qp}'>Wszystkie</a></div></div><div class='table-scroll'><table><tr><th>Stan</th><th>Sprawa</th><th>Zadanie</th><th>Termin</th><th>Wykonawca</th><th>Priorytet</th><th>Akcje</th></tr>{trs}</table></div></div><div class='module-spacer'></div>{create_form}"""
        self.send_html(layout('Zadania',body,'tasks'))

