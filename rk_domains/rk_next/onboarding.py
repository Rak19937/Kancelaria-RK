"""RK ONBOARDING RC2: fixed training catalogue; existing app_settings storage.
No case grants, no employee surveillance, no changes to case/task schema.
"""
import html
import json

CATALOG = (
    ('access', 'Dzień 1 — dostęp i bezpieczeństwo', 'Poznaj zasady tajemnicy zawodowej, dostęp do przydzielonych spraw, blokadę ekranu i zgłaszanie incydentów.'),
    ('inbox', 'Dzień 2 — korespondencja', 'Zarejestruj przykładowy wpływ; sprawdź adresata, sygnaturę, datę wpływu i kompletność załączników.'),
    ('documents', 'Dzień 3 — akta i dokumenty', 'Przećwicz katalogowanie, OCR, kontrolę duplikatów i wersji. Nie usuwaj dokumentów na podstawie samego podobieństwa.'),
    ('deadlines', 'Dzień 4 — zadania i terminy', 'Przećwicz zadania, priorytety, monity i kalendarz. Termin procesowy wymaga weryfikacji merytorycznej.'),
    ('approval', 'Dzień 5 — akceptacja i eskalacja', 'Przedstaw projekt do akceptacji. Nie wysyłaj pisma ani nie podejmuj zobowiązań bez wymaganego upoważnienia.'),
    ('weekly', 'Samodzielna praca — przegląd tygodnia', 'Przygotuj listę blokad, decyzji, zaległości i planu kolejnego tygodnia na spotkanie z właścicielem.'),
)
KEYS = frozenset(x[0] for x in CATALOG)

def esc(value): return html.escape(str(value), quote=True)
def key(uid):
    uid=int(uid)
    if uid<1: raise ValueError('Nieprawidłowe konto')
    return f'rk_onboarding_v1_user_{uid}'

def load(raw):
    if not raw: return {}
    value=json.loads(raw)
    if not isinstance(value,dict) or any(k not in KEYS or v not in ('submitted','approved') for k,v in value.items()):
        raise ValueError('Nieprawidłowy zapis checklisty; nie nadpisano danych')
    return value

def transition(state, item, action, actor, target):
    """Only employee submits their own work; admin reviews active employees.
    Approval is informational, never grants case permissions.
    """
    if item not in KEYS or action not in ('submit','withdraw','approve','return'):
        raise ValueError('Nieznana czynność szkoleniowa')
    if not actor or not target or not actor['is_active'] or not target['is_active'] or target['role']!='user':
        raise PermissionError('Brak aktywnego konta pracownika')
    out=dict(state); old=out.get(item)
    if action in ('submit','withdraw'):
        if actor['id']!=target['id'] or actor['role']!='user': raise PermissionError('Tylko własna checklista')
        if action=='submit' and old is None: out[item]='submitted'
        elif action=='withdraw' and old=='submitted': out.pop(item)
        else: raise ValueError('Niedozwolona zmiana stanu')
    else:
        if actor['role']!='admin': raise PermissionError('Wymagana akceptacja administratora')
        if action=='approve' and old=='submitted': out[item]='approved'
        elif action=='return' and old in ('submitted','approved'): out.pop(item)
        else: raise ValueError('Niedozwolona zmiana stanu')
    return out

def progress(state):
    return sum(v=='approved' for v in state.values()),sum(v=='submitted' for v in state.values()),len(CATALOG)

def form(uid,item,action,label):
    return f'<form method="post" action="/rk-onboarding/change"><input type="hidden" name="target" value="{int(uid)}"><input type="hidden" name="item" value="{esc(item)}"><input type="hidden" name="action" value="{esc(action)}"><button>{esc(label)}</button></form>'

def render_person(uid,name,state,admin=False):
    done,pending,total=progress(state)
    body=f'<div class="card"><h2>{esc(name)}</h2><p>Zatwierdzono: {done}/{total} · Do akceptacji: {pending}</p></div>'
    for item,title,instruction in CATALOG:
        status=state.get(item); label={'submitted':'Do akceptacji','approved':'Zatwierdzono',None:'Do wykonania'}[status]
        if admin:
            controls=(form(uid,item,'approve','Zatwierdź') if status=='submitted' else '')+(form(uid,item,'return','Do poprawy') if status else '')
        else:
            controls=form(uid,item,'submit','Zgłoś wykonanie') if not status else form(uid,item,'withdraw','Wycofaj zgłoszenie') if status=='submitted' else ''
        body+=f'<div class="card"><h2>{esc(title)}</h2><p>{esc(instruction)}</p><p><strong>{label}</strong></p>{controls}</div>'
    return body

def get_page(handler, qs):
    app=handler._rk5(); session=handler._rk5_user()
    with app.db() as con:
        actor=con.execute('SELECT id,role,is_active,author_name FROM users WHERE id=?',(session['id'],)).fetchone()
        if not actor or not actor['is_active']: return handler._rk5_forbidden()
        admin=actor['role']=='admin'
        if admin:
            raw=(qs.get('employee') or [''])[0]
            if not raw:
                rows=con.execute("SELECT id,author_name FROM users WHERE role='user' AND is_active=1 ORDER BY author_name,id").fetchall()
                body='<div class="card"><h2>Przegląd zespołu</h2><p>Postęp szkolenia i zgłoszenia wymagające decyzji. Akceptacja nie nadaje uprawnień do spraw.</p>'
                for r in rows:
                    done,pending,total=progress(load(app.settings_get(con,key(r['id']))))
                    body+=f'<div class="item"><a href="/rk-onboarding?employee={r["id"]}">{esc(r["author_name"])}</a> · {done}/{total} · do akceptacji: {pending}</div>'
                return handler._rk5_send('RK ONBOARDING',body+'</div><a href="/">Pulpit</a>')
            try: uid=int(raw)
            except (TypeError,ValueError): return handler._rk5_send('Błędne konto','Nieprawidłowy identyfikator.',400)
            target=con.execute("SELECT id,author_name FROM users WHERE id=? AND role='user' AND is_active=1",(uid,)).fetchone()
            if not target:return handler._rk5_send('Brak konta','Nie znaleziono aktywnego pracownika.',404)
        elif actor['role']=='user':
            # Never use user-supplied employee ID for an employee.
            target=actor
        else: return handler._rk5_forbidden()
        state=load(app.settings_get(con,key(target['id'])))
        body=render_person(target['id'],target['author_name'],state,admin)
    body+='<div class="card"><b>Przegląd tygodniowy:</b> omów zgłoszenia, blokady, zaległości i plan pracy. Instrukcje są szablonem do zatwierdzenia przez właściciela.</div>'
    body+='<a href="/rk-onboarding">Zespół</a>' if admin else '<a href="/my-cases">Moje sprawy</a>'
    return handler._rk5_send('RK ONBOARDING',body)

def post_change(handler, fields):
    app=handler._rk5(); session=handler._rk5_user()
    try:
        uid=int(fields.get('target',''))
        item=fields.get('item',''); action=fields.get('action','')
        with app.db() as con:
            # A write lock precedes the read-modify-write to prevent lost updates.
            con.execute('BEGIN IMMEDIATE')
            actor=con.execute('SELECT id,role,is_active FROM users WHERE id=?',(session['id'],)).fetchone()
            target=con.execute('SELECT id,role,is_active FROM users WHERE id=?',(uid,)).fetchone()
            if not actor or not actor['is_active'] or (actor['role']!='admin' and actor['id']!=uid):
                raise PermissionError('Brak dostępu do checklisty')
            state=load(app.settings_get(con,key(uid)))
            new=transition(state,item,action,actor,target)
            app.settings_set(con,key(uid),json.dumps(new,sort_keys=True))
        return handler.redirect('/rk-onboarding?employee='+str(uid) if actor['role']=='admin' else '/rk-onboarding')
    except PermissionError:
        return handler._rk5_forbidden()
    except (ValueError,TypeError):
        return handler._rk5_send('Nie można zapisać','Odśwież checklistę i sprawdź wybraną czynność.',400)
