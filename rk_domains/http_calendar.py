"""HTTP adapter for calendar; explicit dependencies, extracted DEV7 method bodies."""
from __future__ import annotations
from datetime import date
from datetime import datetime
from datetime import timedelta
from rk_core.helpers import esc
from rk_core.helpers import fmt_date
import calendar as pycalendar
import re

class CalendarHTTPMixin:
    rk_required_services = ('ALERT_PRIORITIES', 'ALERT_TYPES', 'current_request_user', 'db', 'layout', 'load_external_signature_map', 'primary_signature_fast', 'row_get', 'user_display_name')

    def today_page(self, qs):
        current_request_user = self.rk_runtime.current_request_user
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        load_external_signature_map = self.rk_runtime.load_external_signature_map
        primary_signature_fast = self.rk_runtime.primary_signature_fast
        row_get = self.rk_runtime.row_get
        today = date.today().isoformat()
        week_end = (date.today() + timedelta(days=7)).isoformat()
        u=current_request_user(); uid=u['id'] if u else 0
        with db() as con:
            tasks=con.execute("""SELECT t.*,c.title case_title,c.signature,c.internal_signature,
                                 u.author_name assigned_name,u.function assigned_function
                                 FROM tasks t JOIN cases c ON c.id=t.case_id
                                 LEFT JOIN users u ON u.id=t.assigned_user_id
                                 WHERE t.status='open' AND c.status<>'closed'
                                 AND t.due_date<>'' AND t.due_date<=?
                                 ORDER BY t.due_date,CASE t.priority WHEN 'high' THEN 0 ELSE 1 END,t.id""",(today,)).fetchall()
            next_cases=con.execute("""SELECT * FROM cases WHERE status<>'closed' AND next_date<>'' AND next_date BETWEEN ? AND ?
                                      ORDER BY next_date,title LIMIT 40""",(today,week_end)).fetchall()
            waiting=con.execute("""SELECT * FROM cases WHERE status<>'closed' AND waiting_for<>'' ORDER BY updated_at DESC LIMIT 20""").fetchall()
            sign_docs=con.execute("""SELECT d.*,c.title case_title,c.signature,c.internal_signature FROM documents d
                                     JOIN cases c ON c.id=d.case_id WHERE c.status<>'closed' AND d.doc_status='Do podpisu'
                                     ORDER BY d.created_at DESC LIMIT 20""").fetchall()
            sign_drafts=con.execute("""SELECT w.*,c.title case_title,c.signature,c.internal_signature FROM writing_projects w
                                       JOIN cases c ON c.id=w.case_id WHERE c.status<>'closed' AND w.status='Do podpisu'
                                       ORDER BY w.updated_at DESC LIMIT 20""").fetchall()
            ids=[r['case_id'] for r in tasks]+[r['id'] for r in next_cases]+[r['id'] for r in waiting]+[r['case_id'] for r in sign_docs]+[r['case_id'] for r in sign_drafts]
            sig_map=load_external_signature_map(con,ids)
        task_rows=[]
        for r in tasks:
            label=primary_signature_fast(r['case_id'],r['signature'],sig_map)
            when="dzisiaj" if r['due_date']==today else "PO TERMINIE"
            cls='today' if r['due_date']==today else 'danger'
            assigned=''
            if r['assigned_name']:
                assigned=f"<div class='small muted'>Wykonawca: {esc(r['assigned_name'])}{' — '+esc(r['assigned_function']) if r['assigned_function'] else ''}</div>"
            meta=''
            if row_get(r,'deadline_base_date',''):
                meta=f"<div class='small deadline-meta'>wyliczono od {fmt_date(r['deadline_base_date'])} · {esc(str(row_get(r,'deadline_days','')))} dni · {esc(row_get(r,'deadline_rule',''))}</div>"
            task_rows.append(f"<tr><td><span class='due-chip {cls}'>{when}</span><b>{fmt_date(r['due_date'])}</b></td><td><a class='case-link' href='/case/{r['case_id']}'>{esc(label)}</a><div class='small muted'>{esc(r['case_title'])}</div></td><td><a class='case-link' href='/task/{r['id']}/edit'><b>{esc(r['title'])}</b></a>{assigned}{meta}</td><td><a class='btn small' href='/task/{r['id']}/edit?return_to=%2Ftoday'>Edytuj</a></td></tr>")
        case_rows=[]
        for r in next_cases:
            label=primary_signature_fast(r['id'],r['signature'],sig_map)
            case_rows.append(f"<tr><td>{fmt_date(r['next_date'])}</td><td><a class='case-link' href='/case/{r['id']}'>{esc(label)}</a><div class='small muted'>{esc(r['title'])}</div></td><td>{esc(r['next_step']) or '—'}</td></tr>")
        waiting_html=''.join(f"<div class='work-item'><a class='case-link' href='/case/{r['id']}'>{esc(primary_signature_fast(r['id'],r['signature'],sig_map))}</a><b>{esc(r['waiting_for'])}</b><div class='small muted'>{esc(r['title'])}</div></div>" for r in waiting) or '<div class="empty">Brak spraw oznaczonych „czekamy na”.</div>'
        sign_parts=[]
        for r in sign_docs:
            label=primary_signature_fast(r['case_id'],r['signature'],sig_map)
            sign_parts.append(f"<div class='work-item'><span class='pill'>Dokument</span><a class='case-link' href='/document/{r['id']}/open'>{esc(r['title'])}</a><div class='small muted'>{esc(label)} · {esc(r['case_title'])}</div></div>")
        for r in sign_drafts:
            label=primary_signature_fast(r['case_id'],r['signature'],sig_map)
            sign_parts.append(f"<div class='work-item'><span class='pill'>Projekt pisma</span><a class='case-link' href='/draft/{r['id']}'>{esc(r['title'])}</a><div class='small muted'>{esc(label)} · {esc(r['case_title'])}</div></div>")
        body=f"""<div class='topbar'><div><h1>Dzisiaj</h1><div class='sub'>Jedna kolejka pracy: zaległe i dzisiejsze zadania, najbliższe ruchy oraz rzeczy do podpisu.</div></div><div><a class='btn primary' href='/quick-add'>+ Dodaj czynność</a> <a class='btn' href='/tasks?mine=1'>Moje zadania</a></div></div>
        <div class='grid'>
          <div class='card span12'><div class='section-head'><div><h2>Zadania wymagające działania</h2><div class='small muted'>Po terminie i z terminem na dzisiaj.</div></div><a class='btn small' href='/tasks?filter=overdue'>Wszystkie zaległe</a></div><div class='table-scroll'><table><tr><th>Termin</th><th>Sprawa</th><th>Czynność</th><th></th></tr>{''.join(task_rows) or '<tr><td colspan=4>Na dziś nie ma zaległych ani dzisiejszych zadań.</td></tr>'}</table></div></div>
          <div class='card span7'><div class='section-head'><h2>Następne ruchy — 7 dni</h2><a class='btn small' href='/cases?focus=7d'>Sprawy</a></div><table><tr><th>Data</th><th>Sprawa</th><th>Następny krok</th></tr>{''.join(case_rows) or '<tr><td colspan=3>Brak wskazanych ruchów w najbliższych 7 dniach.</td></tr>'}</table></div>
          <div class='card span5'><h2>Do podpisu</h2>{''.join(sign_parts) or '<div class="empty">Brak dokumentów i projektów do podpisu.</div>'}</div>
          <div class='card span12'><div class='section-head'><div><h2>Czekamy na</h2><div class='small muted'>Sprawy, w których następny ruch zależy od sądu, klienta, organu lub przeciwnika.</div></div><a class='btn small' href='/cases?focus=waiting'>Pokaż sprawy</a></div><div class='work-grid'>{waiting_html}</div></div>
        </div>"""
        self.send_html(layout('Dzisiaj',body,'today'))


    def calendar_page(self, qs):
        ALERT_PRIORITIES = self.rk_runtime.ALERT_PRIORITIES
        ALERT_TYPES = self.rk_runtime.ALERT_TYPES
        db = self.rk_runtime.db
        layout = self.rk_runtime.layout
        user_display_name = self.rk_runtime.user_display_name
        raw = (qs.get('month') or [date.today().strftime('%Y-%m')])[0]
        try:
            first = datetime.strptime(raw, '%Y-%m').date().replace(day=1)
        except ValueError:
            first = date.today().replace(day=1)
        prev = (first - timedelta(days=1)).replace(day=1)
        nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
        days_in = pycalendar.monthrange(first.year, first.month)[1]
        last = first.replace(day=days_in)
        start = first - timedelta(days=first.weekday())
        end = last + timedelta(days=(6 - last.weekday()))
        # RK_NEXT_RC1: jeden kalendarz, zakres i kategorie.
        from rk_domains.rk_next.calendar_view import parse_view, date_range, controls, filter_items, view_url, day_groups, color_for
        anchor, span, category_filter = parse_view(qs, date.today() if first == date.today().replace(day=1) else first)
        first = anchor.replace(day=1)
        start, end, prev, nxt = date_range(anchor, span)
        case_filter = 0
        try:
            case_filter = int((qs.get('case_id') or ['0'])[0] or 0)
        except ValueError:
            pass
        with db() as con:
            params = [start.isoformat(), end.isoformat()] + ([case_filter] if case_filter else [])
            alerts = con.execute(
                f"SELECT a.*,c.title case_title,c.signature,c.internal_signature FROM alerts a LEFT JOIN cases c ON c.id=a.case_id WHERE a.status='open' AND a.alert_date BETWEEN ? AND ?{' AND a.case_id=?' if case_filter else ''}", params
            ).fetchall()
            tasks = con.execute(
                f"""SELECT t.*,c.title case_title,c.signature,c.internal_signature FROM tasks t
                     JOIN cases c ON c.id=t.case_id
                     WHERE t.status<>'done' AND t.due_date BETWEEN ? AND ?
                     AND NOT EXISTS (SELECT 1 FROM alerts ax WHERE ax.source_type='task' AND ax.source_id=t.id AND ax.status='open')
                     {' AND t.case_id=?' if case_filter else ''}""", params
            ).fetchall()
            process = con.execute(
                f"SELECT p.*,c.title case_title,c.signature,c.internal_signature FROM process_events p JOIN cases c ON c.id=p.case_id WHERE (p.event_date BETWEEN ? AND ? OR p.next_date BETWEEN ? AND ?){' AND p.case_id=?' if case_filter else ''}",
                [start.isoformat(),end.isoformat(),start.isoformat(),end.isoformat()] + ([case_filter] if case_filter else [])
            ).fetchall()
            work_events = con.execute(
                f"SELECT e.*,c.title case_title,c.signature,c.internal_signature FROM events e JOIN cases c ON c.id=e.case_id WHERE e.event_date BETWEEN ? AND ?{' AND e.case_id=?' if case_filter else ''}", params
            ).fetchall()
            case_dates = con.execute(
                f"SELECT id,next_date,title,signature,internal_signature,next_step FROM cases WHERE next_date BETWEEN ? AND ?{' AND id=?' if case_filter else ''}", params
            ).fetchall()
            appointments = con.execute(
                f"SELECT * FROM case_appointments WHERE status='planned' AND appointment_date BETWEEN ? AND ?{' AND case_id=?' if case_filter else ''}", params
            ).fetchall()
            cases = con.execute("SELECT id,title,signature,internal_signature FROM cases WHERE status<>'closed' ORDER BY signature='',signature,title").fetchall()
            users = con.execute("SELECT id,author_name,function FROM users WHERE is_active=1 ORDER BY author_name").fetchall()
        bydate = {}; seen_calendar=set()
        def add_item(d, kind, title, cid=0, priority='normal', url=''):
            if not d: return
            norm=re.sub(r'\W+','',str(title or '').lower())
            key=(str(d),int(cid or 0),norm)
            if key in seen_calendar: return
            seen_calendar.add(key)
            bydate.setdefault(d, []).append((kind, title, cid, priority, url))
        for r in alerts:
            alert_target=(f"/task/{r['source_id']}/edit" if r['source_type']=='task' and r['source_id'] else (f"/case/{r['case_id']}?tab=deadlines" if r['case_id'] else '/calendar'))
            add_item(r['alert_date'], r['alert_type'], r['title'], r['case_id'] or 0, r['priority'],alert_target)
        for r in tasks:
            add_item(r['due_date'], 'Zadanie', r['title'], r['case_id'], r['priority'],f"/task/{r['id']}/edit")
        for r in process:
            if r['event_date']:
                add_item(r['event_date'], r['event_type'] or 'Proces', r['title'], r['case_id'], 'normal',f"/process-event/{r['id']}/edit")
            if r['next_date'] and r['next_date'] != r['event_date']:
                add_item(r['next_date'], 'Następny termin', r['title'], r['case_id'], 'high',f"/process-event/{r['id']}/edit")
        for r in work_events:
            add_item(r['event_date'], r['event_type'] or 'Czynność', r['title'], r['case_id'], 'normal',f"/event/{r['id']}/edit")
        for r in appointments:
            add_item(r['appointment_date'],r['kind'],r['title']+((' · '+r['appointment_time']) if r['appointment_time'] else ''),
                     r['case_id'],'high',f"/appointment/{r['id']}")
        for r in case_dates:
            # Pole ogólne w sprawie jest tylko fallbackiem. Jeżeli tego dnia mamy już
            # konkretną rozprawę, zadanie, mediację itp., nie dokładamy drugiego wpisu.
            already=any(int(item[2] or 0)==int(r['id']) for item in bydate.get(r['next_date'],[]))
            if not already:
                add_item(r['next_date'], 'Termin', r['next_step'] or r['title'], r['id'], 'high',f"/case/{r['id']}/edit")
        cells = []
        cur = start
        while cur <= end:
            items = filter_items(bydate.get(cur.isoformat(), []), category_filter)
            event_parts = []
            groups = day_groups(items) if span == 'day' else [('', items[:5])]
            for group_label, group_items in groups:
                if group_label:
                    event_parts.append(f"<div class='small muted' style='margin-top:8px;font-weight:bold'>{esc(group_label)}</div>")
                for kind, title, cid, pr, url in group_items:
                    content = f"<b>{esc(kind)}</b><span>{esc(title)}</span>"
                    target=url or (f'/case/{cid}' if cid else '')
                    color = color_for(kind)
                    style = f" style='border-left:4px solid {color}'"
                    event_parts.append(f"<a class='calendar-event p-{esc(pr)}'{style} href='{esc(target)}'>{content}</a>" if target else f"<div class='calendar-event p-{esc(pr)}'{style}>{content}</div>")
            more = f"<a class='ux6-day-open' href='/calendar/day?date={cur.isoformat()}'>+{len(items)-5} więcej — otwórz dzień</a>" if len(items) > 5 and span != "day" else ''
            cls = ' outside' if cur.month != first.month else ''
            cls += ' today' if cur == date.today() else ''
            day_url=f"/calendar/day?date={cur.isoformat()}"
            cells.append(f"<div class='calendar-day{cls}'><div class='calendar-day-num'>{cur.day}</div>{''.join(event_parts)}{more}<a class='ux6-day-open' href='{day_url}'>✎ Zobacz / edytuj dzień</a></div>")
            cur += timedelta(days=1)
        case_opts = '<option value="">Wszystkie sprawy</option>' + ''.join(
            f"<option value='{r['id']}' {'selected' if case_filter == r['id'] else ''}>{esc((r['signature'] or r['internal_signature'] or 'Bez sygnatury') + ' — ' + r['title'])}</option>" for r in cases
        )
        type_opts = ''.join(f"<option>{esc(x)}</option>" for x in ALERT_TYPES)
        prio_opts = ''.join(f"<option value='{x}'>{esc(x)}</option>" for x in ALERT_PRIORITIES)
        user_opts = '<option value="">— bez przypisania —</option>' + ''.join(
            f"<option value='{u['id']}'>{esc(user_display_name(u))}</option>" for u in users
        )
        prev_url = esc(view_url(prev,span,category_filter,case_filter))
        next_url = esc(view_url(nxt,span,category_filter,case_filter))
        range_label = first.strftime('%m.%Y') if span == 'month' else (anchor.isoformat() if span == 'day' else f'{start.isoformat()} – {end.isoformat()}')
        extra_controls = controls(anchor,span,category_filter,case_filter)
        board_style = " style='grid-template-columns:1fr'" if span == 'day' else ''
        weekday_labels = [anchor.strftime('%d.%m')] if span == 'day' else ['Pon','Wt','Śr','Czw','Pt','Sob','Niedz']
        return_url = esc(view_url(anchor,span,category_filter,case_filter))
        body = f"""<div class='topbar'><div><h1>Kalendarz kancelarii</h1><div class='sub'>Rozprawy, terminy, zadania, monity i alerty w jednym miejscu.</div></div><div><a class='btn' href='{prev_url}'>←</a> <b class='calendar-month-title'>{range_label}</b> <a class='btn' href='{next_url}'>→</a></div></div>
        {extra_controls}
        <div class='card'><form method='get' action='/calendar' class='form-grid compact-form'><input type='hidden' name='month' value='{first.strftime('%Y-%m')}'><input type='hidden' name='anchor' value='{anchor.isoformat()}'><input type='hidden' name='span' value='{span}'><input type='hidden' name='category' value='{esc(category_filter)}'><div class='full'><label>Filtr sprawy</label><select name='case_id' onchange='this.form.submit()'>{case_opts}</select></div></form></div>
        <section class='calendar-board'><div class='calendar-weekdays'{board_style}>{''.join(f'<div>{x}</div>' for x in weekday_labels)}</div><div class='calendar-grid'{board_style}>{''.join(cells)}</div></section>
        <div class='card'><h2>Dodaj wpis</h2><div class='small muted' style='margin-bottom:10px'>Monit, zadanie, termin procesowy i płatność utworzą automatycznie powiązane zadanie. Rozprawa, posiedzenie i mediacja pozostaną wpisem kalendarza.</div><form method='post' action='/alert/create' class='form-grid'><input type='hidden' name='return_to' value='{return_url}'><div><label>Sprawa</label><select name='case_id'>{case_opts}</select></div><div><label>Data *</label><input type='date' name='alert_date' required></div><div><label>Rodzaj</label><select name='alert_type'>{type_opts}</select></div><div><label>Priorytet</label><select name='priority'>{prio_opts}</select></div><div class='full'><label>Nazwa *</label><input name='title' required></div><div><label>Wykonawca</label><select name='assigned_user_id'>{user_opts}</select></div><div class='full'><label>Opis</label><textarea name='description'></textarea></div><div class='full'><button class='btn primary'>Dodaj</button></div></form></div>"""
        self.send_html(layout('Kalendarz', body, 'calendar'))

