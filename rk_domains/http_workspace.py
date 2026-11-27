"""HTTP adapter for workspace; explicit dependencies, extracted DEV7 method bodies."""
from __future__ import annotations
from datetime import date
from rk_core.helpers import esc
from rk_core.helpers import fmt_date
import json

class WorkspaceHTTPMixin:
    rk_required_services = ('FILES_DIR', 'STATUS_LABELS', 'TRASH_RETENTION_DAYS', 'TRASH_TABLES', 'audit_description_html', 'audit_target_html', 'current_request_user', 'dashboard_snapshot', 'db', 'ensure_daily_backup', 'entity_display', 'internal_signature_text', 'layout', 'load_external_signature_map', 'primary_signature_fast', 'primary_signature_text', 'purge_old_trash', 'restore_from_trash')

    def dashboard(self):
        STATUS_LABELS = self.rk_runtime.STATUS_LABELS
        current_request_user = self.rk_runtime.current_request_user
        dashboard_snapshot = self.rk_runtime.dashboard_snapshot
        db = self.rk_runtime.db
        ensure_daily_backup = self.rk_runtime.ensure_daily_backup
        internal_signature_text = self.rk_runtime.internal_signature_text
        layout = self.rk_runtime.layout
        load_external_signature_map = self.rk_runtime.load_external_signature_map
        primary_signature_fast = self.rk_runtime.primary_signature_fast
        today_obj = date.today()
        today = today_obj.isoformat()
        week_end = date.fromordinal(today_obj.toordinal()+7).isoformat()
        u=current_request_user(); uid=u['id'] if u else None
        backup_when,backup_path=ensure_daily_backup()
        notifications_html=self.dashboard_notifications()
        weekdays=['poniedziałek','wtorek','środa','czwartek','piątek','sobota','niedziela']
        months=['stycznia','lutego','marca','kwietnia','maja','czerwca','lipca','sierpnia','września','października','listopada','grudnia']
        today_label=f"{weekdays[today_obj.weekday()]}, {today_obj.day} {months[today_obj.month-1]} {today_obj.year}"
        display_name=(u['author_name'] or u['username'] or 'Użytkowniku').strip() if u else 'Użytkowniku'
        first_name=display_name.split()[0] if display_name else 'Użytkowniku'
        with db() as con:
            snapshot = dashboard_snapshot(con, today, week_end, uid, load_external_signature_map, STATUS_LABELS)
        counts = snapshot['counts']
        due_today = snapshot['due_today']
        overdue_count = snapshot['overdue_count']
        next7_count = snapshot['next7_count']
        high_count = snapshot['high_count']
        dated = snapshot['dated']
        undated = snapshot['undated']
        upcoming = snapshot['upcoming']
        recent_events = snapshot['recent_events']
        pinned = snapshot['pinned']
        recent_cases = snapshot['recent_cases']
        sig_map = snapshot['sig_map']
        def case_mini(r, extra=''):
            sig=primary_signature_fast(r['id'],r['signature'],sig_map)
            return f"<div class='dash-case'><a href='/case/{r['id']}'>{esc(sig if sig!='Bez sygnatury' else r['title'])}</a><div class='small muted'>{esc(r['title'])}</div>{extra}</div>"
        pinned_html=''.join(case_mini(r, f"<div class='small dash-case-next'>{fmt_date(r['next_date'])} · {esc(r['next_step'])}</div>" if r['next_date'] or r['next_step'] else '') for r in pinned) or '<div class="empty">Brak przypiętych spraw. Otwórz sprawę i kliknij ☆ Przypnij.</div>'
        recent_cases_html=''.join(case_mini(r, f"<div class='small muted'>otwierano: {esc((r['opened_at'] or '')[:16])}</div>") for r in recent_cases) or '<div class="empty">Brak ostatnio otwieranych spraw.</div>'
        dated_parts=[]
        for r in dated:
            dep = f"<div class='small muted'>czekamy na: {esc(r['depends_on'])}</div>" if r['depends_on'] else ''
            cls = 'priority-high' if r['priority']=='high' else ''
            prio = 'Wysoki' if r['priority']=='high' else 'Normalny'
            label = primary_signature_fast(r['case_id'], r['signature'], sig_map)
            if r['due_date'] < today:
                due_chip="<span class='due-chip danger'>po terminie</span>"
            elif r['due_date'] == today:
                due_chip="<span class='due-chip today'>dzisiaj</span>"
            elif r['due_date'] <= week_end:
                due_chip="<span class='due-chip soon'>7 dni</span>"
            else:
                due_chip=''
            dated_parts.append(f"<tr><td class='nowrap'><b>{fmt_date(r['due_date'])}</b>{due_chip}</td><td><a class='case-link' href='/case/{r['case_id']}'>{esc(label)}</a><div class='small muted'>{esc(internal_signature_text(r['internal_signature']))}</div></td><td><a class='case-link' href='/task/{r['id']}/edit'><b class='{cls}'>{esc(r['title'])}</b></a>{dep}</td><td>{prio}</td></tr>")
        dated_rows=''.join(dated_parts) or '<tr><td colspan=4>Brak czynności z przypisaną datą.</td></tr>'
        undated_parts=[]
        for r in undated:
            dep = f"<div class='small muted'>czekamy na: {esc(r['depends_on'])}</div>" if r['depends_on'] else ''
            prio = 'Wysoki' if r['priority']=='high' else 'Normalny'
            label = primary_signature_fast(r['case_id'], r['signature'], sig_map)
            undated_parts.append(f"<tr><td><a class='case-link' href='/case/{r['case_id']}'>{esc(label)}</a><div class='small muted'>{esc(internal_signature_text(r['internal_signature']))}</div></td><td><a class='case-link' href='/task/{r['id']}/edit'><b>{esc(r['title'])}</b></a>{dep}</td><td>{prio}</td></tr>")
        undated_rows=''.join(undated_parts) or '<tr><td colspan=3>Brak czynności bez daty.</td></tr>'
        upcoming_parts=[]
        for r in upcoming:
            shown_sig = primary_signature_fast(r['id'], r['signature'], sig_map)
            upcoming_parts.append(f"<tr><td class='nowrap'>{fmt_date(r['next_date'])}</td><td><a class='case-link' href='/case/{r['id']}'>{esc(shown_sig)}</a><div class='small muted'>{esc(internal_signature_text(r['internal_signature']))}</div></td><td><div class='clamp-2' title='{esc(r['next_step'])}'>{esc(r['next_step'])}</div></td></tr>")
        upcoming_rows=''.join(upcoming_parts) or '<tr><td colspan=3>Brak terminów.</td></tr>'
        recent_parts=[]
        for r in recent_events:
            author = f"<div class='author'>autor: {esc(r['created_by'])}</div>" if r['created_by'] else ''
            recent_parts.append(f"<div class='event'><div class='event-date'>{fmt_date(r['event_date'])} · {esc(r['event_type'])}</div><div class='event-title'><a class='case-link' href='/case/{r['case_id']}'>{esc(r['title'])}</a></div><div class='event-desc'>{esc(r['case_title'])}</div>{author}</div>")
        recent_html=''.join(recent_parts) or '<div class="empty">Brak zdarzeń.</div>'
        body=f"""
        <section class="dashboard-hero">
          <div class="dashboard-hero-copy">
            <div class="dashboard-eyebrow">{esc(today_label)}</div>
            <h1>Dzień dobry, {esc(first_name)}</h1>
            <div class="dashboard-lead">Tu masz najważniejsze sprawy, terminy i czynności wymagające uwagi.</div>
            <div class="status-strip">
              <span><b>{counts['active']}</b> w toku</span><span><b>{counts['waiting']}</b> oczekuje</span><span><b>{counts['todo']}</b> do wykonania</span><span><b>{counts['suspended']}</b> zawieszonych</span>
            </div>
          </div>
          <div class="dashboard-hero-tools">
            <a href="/my-calendar" class="live-clock-card" style="display:block;text-decoration:none;color:inherit" title="Otwórz mój kalendarz" aria-label="Otwórz mój kalendarz"><div class="live-clock-label">AKTUALNY CZAS</div><div id="liveClock" class="live-clock" data-live-clock>--:--:--</div><div id="liveClockDate" class="live-clock-date">{esc(today_label)} · kliknij, by otworzyć kalendarz</div></a>
            <form class="searchbar dashboard-search" action="/search"><input name="q" data-global-search placeholder="Szukaj sprawy, klienta, sygnatury lub dokumentu…"><button class="btn primary">Szukaj</button></form>
            <div class="quick-actions"><a class="btn primary" href="/quick-add">+ Dodaj czynność</a><a class="btn" href="/today">Dzisiaj</a><a class="btn" href="/case/new">+ Nowa sprawa</a><a class="btn" href="/tasks">Zadania</a><a class="btn" href="/documents">Dokumenty</a><a class="btn" href="/draft/new">+ Projekt pisma</a></div>
          </div>
        </section>
        <div class="grid dashboard-metrics">
          <div class="card span3 metric-card metric-today"><div class="metric-kicker">DZISIAJ</div><div class="metric">{due_today}</div><div class="metric-label">czynności z terminem na dziś</div></div>
          <div class="card span3 metric-card metric-week"><div class="metric-kicker">7 DNI</div><div class="metric">{next7_count}</div><div class="metric-label">czynności w najbliższym tygodniu</div></div>
          <div class="card span3 metric-card {'metric-danger' if overdue_count else 'metric-ok'}"><div class="metric-kicker">PO TERMINIE</div><div class="metric">{overdue_count}</div><div class="metric-label">otwartych zaległych czynności</div></div>
          <div class="card span3 metric-card metric-priority"><div class="metric-kicker">PRIORYTET</div><div class="metric">{high_count}</div><div class="metric-label">zadań oznaczonych jako wysokie</div></div>
        </div>
        <div class="card attention-card"><div class="section-head"><div><div class="section-kicker">CENTRUM UWAGI</div><h2>Wymaga uwagi</h2><div class="small muted">Terminy, zaległości, brak aktywności i dokumenty do podpisu.</div></div><a class="btn small" href="/tasks">Przejdź do zadań</a></div><div class="notification-list">{notifications_html}</div></div>
        <div class="grid dashboard-body-grid">
          <div class="card span6"><div class='section-head'><div><div class='section-kicker'>NA WIERZCHU</div><h2>⭐ Przypięte sprawy</h2></div><a class='btn small' href='/cases'>Wszystkie</a></div><div class='dash-cases'>{pinned_html}</div></div>
          <div class="card span6"><div class='section-head'><div><div class='section-kicker'>SZYBKI POWRÓT</div><h2>Ostatnio otwierane</h2></div><a class='btn small' href='/cases'>Lista spraw</a></div><div class='dash-cases'>{recent_cases_html}</div></div>
          <div class="card span12"><div class="section-head"><div><div class='section-kicker'>TERMINARZ</div><h2>Najbliższe czynności</h2></div><a class="btn small" href="/tasks">Wszystkie zadania</a></div><div class='table-scroll'><table><tr><th>Data</th><th>Sprawa</th><th>Czynność</th><th>Priorytet</th></tr>{dated_rows}</table></div></div>
          <div class="card span7"><div class='section-kicker'>DO UŁOŻENIA</div><h2>Do zaplanowania / bez daty</h2><div class='table-scroll'><table><tr><th>Sprawa</th><th>Czynność</th><th>Priorytet</th></tr>{undated_rows}</table></div></div>
          <div class="card span5"><div class='section-kicker'>KALENDARZ SPRAW</div><h2>Najbliższe terminy spraw</h2><div class='table-scroll'><table><tr><th>Data</th><th>Sprawa</th><th>Następny krok</th></tr>{upcoming_rows}</table></div></div>
          <div class="card span12"><div class='section-kicker'>OSTATNIO</div><h2>Co ostatnio wydarzyło się w sprawach</h2><div class="timeline">{recent_html}</div></div>
          <div class="card span12 backup-card"><div class='section-head'><div><div class='section-kicker'>BEZPIECZEŃSTWO DANYCH</div><h2>Kopia bezpieczeństwa</h2><div class='small muted'>Automatyczna kopia SQLite raz dziennie; przechowywanych jest 30 ostatnich kopii.</div></div><a class='btn small' href='/backups'>Kopie</a></div><div class='backup-ok'>✓ Ostatnia kopia: {esc(backup_when)}</div></div>
        </div>"""
        self.send_html(layout("Pulpit", body, "dashboard"))


    def history_page(self,qs):
        audit_description_html = self.rk_runtime.audit_description_html
        audit_target_html = self.rk_runtime.audit_target_html
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        primary_signature_text = self.rk_runtime.primary_signature_text
        try: cid=int((qs.get('case_id') or ['0'])[0] or 0)
        except ValueError: cid=0
        q=(qs.get('q') or [''])[0].strip(); params=[]; sql="SELECT a.*,c.title case_title,c.signature,c.internal_signature FROM audit_log a LEFT JOIN cases c ON c.id=a.case_id WHERE 1=1"
        if cid: sql += " AND a.case_id=?"; params.append(cid)
        if q:
            like=f"%{q}%"; sql += " AND (a.action LIKE ? OR a.description LIKE ? OR a.author LIKE ? OR c.title LIKE ? OR c.signature LIKE ? OR c.internal_signature LIKE ?)"; params += [like]*6
        sql += " ORDER BY a.created_at DESC,a.id DESC LIMIT 500"
        with db() as con: rows=con.execute(sql,params).fetchall()
        items=[]
        for r in rows:
            if r['case_id'] and r['case_title']:
                sig=primary_signature_text(r['case_id'],r['signature'],r['internal_signature']); case=f"<a class='case-link' href='/case/{r['case_id']}'>{esc(sig if sig!='Bez sygnatury' else r['case_title'])}</a>"
            else: case='—'
            target=audit_target_html(r)
            items.append(f"<tr><td class='nowrap'>{esc(r['created_at'])}</td><td>{case}</td><td><b>{esc(r['action'])}</b><div class='small muted' style='margin:4px 0'>{audit_description_html(r['description'])}</div>{target}</td><td>{esc(r['author']) or '—'}</td></tr>")
        body=f"""<div class='topbar'><div><h1>Historia zmian</h1><div class='sub'>Dziennik czynności: dokładnie co zmieniono, przez kogo i kiedy. Przy dokumentach, pismach i zadaniach dostępny jest bezpośredni odnośnik.</div></div></div><div class='card'><form class='searchbar'><input name='q' value='{esc(q)}' placeholder='Autor, czynność, sprawa…'>{f"<input type='hidden' name='case_id' value='{cid}'>" if cid else ''}<button class='btn'>Filtruj</button></form></div><br><div class='card'><table><tr><th>Data</th><th>Sprawa</th><th>Zmiana</th><th>Autor</th></tr>{''.join(items) or '<tr><td colspan=4>Brak wpisów.</td></tr>'}</table></div>"""
        self.send_html(layout('Historia zmian',body,'history'))


    def trash_page(self,qs):
        TRASH_RETENTION_DAYS = self.rk_runtime.TRASH_RETENTION_DAYS
        TRASH_TABLES = self.rk_runtime.TRASH_TABLES
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        primary_signature_text = self.rk_runtime.primary_signature_text
        purge_old_trash = self.rk_runtime.purge_old_trash
        purge_old_trash()
        with db() as con:
            rows=con.execute("SELECT r.*,c.title case_title,c.signature,c.internal_signature FROM recycle_bin r LEFT JOIN cases c ON c.id=r.case_id ORDER BY r.deleted_at DESC LIMIT 1000").fetchall()
        items=[]
        labels={k:v[1] for k,v in TRASH_TABLES.items()}
        for r in rows:
            case='—'
            if r['case_id'] and r['case_title']:
                sig=primary_signature_text(r['case_id'],r['signature'],r['internal_signature']); case=f"<a class='case-link' href='/case/{r['case_id']}'>{esc(sig if sig!='Bez sygnatury' else r['case_title'])}</a>"
            items.append(f"<tr><td><span class='pill'>{esc(labels.get(r['entity_type'],r['entity_type']))}</span></td><td><b>{esc(r['label']) or '—'}</b><div class='trash-age'>usunięto: {esc(r['deleted_at'])} · przez: {esc(r['deleted_by'])}</div></td><td>{case}</td><td class='nowrap'><form method='post' action='/trash/{r['id']}/restore' style='display:inline'><button class='btn small primary'>Przywróć</button></form> <form method='post' action='/trash/{r['id']}/purge' style='display:inline' onsubmit=\"return confirm('Usunąć trwale? Tej operacji nie można cofnąć.');\"><button class='btn small danger'>Usuń trwale</button></form></td></tr>")
        body=f"""<div class='topbar'><div><h1>Kosz</h1><div class='sub'>Usunięte zadania, dokumenty i wpisy można przywrócić. Elementy starsze niż {TRASH_RETENTION_DAYS} dni są automatycznie czyszczone.</div></div></div><div class='card'><table><tr><th>Typ</th><th>Element</th><th>Sprawa</th><th>Akcje</th></tr>{''.join(items) or '<tr><td colspan=4>Kosz jest pusty.</td></tr>'}</table></div>"""
        self.send_html(layout('Kosz',body,'trash'))


    def trash_restore(self,trash_id,f):
        db = self.rk_runtime.db
        restore_from_trash = self.rk_runtime.restore_from_trash
        a=self.current_author(f)
        with db() as con: ok,cid=restore_from_trash(con,trash_id,a)
        self.redirect(f'/case/{cid}' if ok and cid else '/trash')


    def trash_purge(self,trash_id,f):
        from rk_core.file_transactions import document_transaction
        FILES_DIR = self.rk_runtime.FILES_DIR
        db = self.rk_runtime.db
        if not self.require_admin(): return
        with document_transaction(db, FILES_DIR) as (con, tx):
            tr=con.execute("SELECT * FROM recycle_bin WHERE id=?",(trash_id,)).fetchone()
            if tr:
                if tr['entity_type']=='document':
                    try:
                        payload=json.loads(tr['payload_json']); stored=payload.get('stored_name'); cid=payload.get('case_id')
                        if stored and cid: tx.retire(FILES_DIR/f"sprawa_{cid}"/stored)
                        for v in payload.get('_rk_versions',[]):
                            if v.get('stored_name'): tx.retire(FILES_DIR/f"sprawa_{cid}"/v['stored_name'])
                    except (ValueError,TypeError,KeyError): raise RuntimeError("Nieprawidłowy wpis dokumentu w koszu")
                con.execute("DELETE FROM recycle_bin WHERE id=?",(trash_id,))
        self.redirect('/trash')


    def entities_page(self,qs):
        db = self.rk_runtime.db
        entity_display = self.rk_runtime.entity_display
        layout = self.rk_runtime.layout
        q=(qs.get('q') or [''])[0].strip(); params=[]; sql="SELECT * FROM entities WHERE 1=1"
        if q:
            like=f"%{q}%"; sql += " AND (display_name LIKE ? OR first_name LIKE ? OR last_name LIKE ? OR company_name LIKE ? OR pesel LIKE ? OR nip LIKE ? OR krs LIKE ? OR email LIKE ? OR phone LIKE ? OR address LIKE ?)"; params += [like]*10
        sql += " ORDER BY display_name COLLATE NOCASE LIMIT 1000"
        with db() as con:
            rows=con.execute(sql,params).fetchall()
            counts={r['entity_id']:r['cnt'] for r in con.execute("SELECT entity_id,COUNT(*) cnt FROM case_entities GROUP BY entity_id").fetchall()}
        cards=[]
        for r in rows:
            ids=[]
            if r['pesel']: ids.append('PESEL '+r['pesel'])
            if r['nip']: ids.append('NIP '+r['nip'])
            if r['krs']: ids.append('KRS '+r['krs'])
            typ='Osoba' if r['entity_type']=='person' else 'Firma / podmiot'
            cards.append(f"<div class='entity-card'><div class='small muted'>{typ} · {counts.get(r['id'],0)} spraw</div><h3 style='margin:5px 0'><a href='/entity/{r['id']}'>{esc(entity_display(r))}</a></h3><div class='small'>{esc(' · '.join(ids))}</div><div class='small muted'>{esc(r['email'])} {esc(r['phone'])}</div></div>")
        body=f"""<div class='topbar'><div><h1>Kartoteka podmiotów</h1><div class='sub'>Osoby i firmy są zapisane raz, a następnie przypinane do dowolnej liczby spraw z różnymi rolami.</div></div><a class='btn primary' href='/entity/new'>+ Nowy podmiot</a></div><div class='card'><form class='searchbar'><input name='q' value='{esc(q)}' placeholder='nazwisko, nazwa, PESEL, NIP, KRS, e-mail…'><button class='btn'>Szukaj</button></form></div><br><div class='entity-grid'>{''.join(cards) or '<div class="empty">Brak podmiotów.</div>'}</div>"""
        self.send_html(layout('Kartoteka podmiotów',body,'entities'))


    def dashboard_notifications(self):
        db = self.rk_runtime.db
        today=date.today(); soon=(today.fromordinal(today.toordinal()+3)).isoformat(); today_s=today.isoformat()
        notices=[]
        with db() as con:
            overdue=con.execute("SELECT t.*,c.title,c.signature,c.internal_signature FROM tasks t JOIN cases c ON c.id=t.case_id WHERE t.status='open' AND c.status<>'closed' AND t.due_date<>'' AND t.due_date<? ORDER BY t.due_date LIMIT 15",(today_s,)).fetchall()
            due=con.execute("SELECT t.*,c.title,c.signature,c.internal_signature FROM tasks t JOIN cases c ON c.id=t.case_id WHERE t.status='open' AND c.status<>'closed' AND t.due_date BETWEEN ? AND ? ORDER BY t.due_date LIMIT 15",(today_s,soon)).fetchall()
            sign=con.execute("SELECT d.*,c.title,c.signature,c.internal_signature FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.doc_status='Do podpisu' AND c.status<>'closed' ORDER BY d.id DESC LIMIT 15").fetchall()
            draft_sign=con.execute("SELECT w.*,c.title case_title,c.signature,c.internal_signature FROM writing_projects w JOIN cases c ON c.id=w.case_id WHERE w.status='Do podpisu' AND c.status<>'closed' ORDER BY w.updated_at DESC LIMIT 15").fetchall()
            draft_due=con.execute("SELECT w.*,c.title case_title,c.signature,c.internal_signature FROM writing_projects w JOIN cases c ON c.id=w.case_id WHERE w.status NOT IN ('Archiwalny','Złożony') AND c.status<>'closed' AND w.due_date<>'' AND w.due_date BETWEEN ? AND ? ORDER BY w.due_date LIMIT 15",(today_s,soon)).fetchall()
            stale=con.execute("""SELECT c.*,COALESCE(MAX(a.created_at),c.updated_at,c.created_at) last_activity
                FROM cases c LEFT JOIN immutable_audit a ON a.case_id=c.id
                WHERE c.status<>'closed'
                GROUP BY c.id
                HAVING datetime(COALESCE(MAX(a.created_at),c.updated_at,c.created_at)) < datetime('now','-30 days')
                ORDER BY last_activity LIMIT 15""").fetchall()
            smart_alerts=con.execute("SELECT a.*,c.title case_title FROM alerts a LEFT JOIN cases c ON c.id=a.case_id WHERE a.status='open' AND a.alert_date<=? AND NOT (a.source_type='task' AND a.source_id IS NOT NULL) ORDER BY a.alert_date,CASE a.priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 ELSE 2 END LIMIT 20",(soon,)).fetchall()
        for r in overdue: notices.append(('danger',f"Zadanie po terminie: {r['title']}",r['case_id'],f"termin {fmt_date(r['due_date'])}"))
        for r in due: notices.append(('',f"Termin w ciągu 3 dni: {r['title']}",r['case_id'],fmt_date(r['due_date'])))
        for r in sign: notices.append(('',f"Dokument do podpisu: {r['title']}",r['case_id'],r['original_name'] or r['doc_type']))
        for r in draft_sign: notices.append(('',f"Projekt pisma do podpisu: {r['title']}",r['case_id'],r['doc_type'] or 'Projekt pisma'))
        for r in draft_due: notices.append(('',f"Termin projektu pisma: {r['title']}",r['case_id'],fmt_date(r['due_date'])))
        for r in stale: notices.append(('',f"Brak aktywności od ponad 30 dni: {r['title']}",r['id'],str(r['last_activity'])[:10]))
        for r in smart_alerts:
            if r['case_id']:
                cls='danger' if r['priority']=='critical' or r['alert_date']<today_s else ''
                notices.append((cls,f"{r['alert_type']}: {r['title']}",r['case_id'],fmt_date(r['alert_date'])))
        if not notices: return "<div class='notification ok'><b>Brak pilnych powiadomień.</b></div>"
        return ''.join(f"<div class='notification {cls}'><a class='case-link' href='/case/{cid}'><b>{esc(title)}</b></a><div class='small muted'>{esc(desc)}</div></div>" for cls,title,cid,desc in notices[:30])

