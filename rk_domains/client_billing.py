"""Client/period service; existing time ledger is the sole source of minutes.
All writes are called inside BEGIN IMMEDIATE by the HTTP adapter.
"""
from datetime import date
import json
from io import BytesIO
from rk_domains import case_billing as b

CYCLES={'week':'Tydzień','fortnight':'Dwa tygodnie','month':'Miesiąc','quarter':'Kwartał','year':'Rok','custom':'Indywidualny'}
STATUSES={'approved':'Zatwierdzone','invoiced':'Zafakturowane','paid':'Opłacone','void':'Anulowane'}
TABLE_COLUMNS={
 'billing_clients':'entity_id cycle rate revision',
 'billing_client_cases':'entity_id case_id',
 'billing_client_entries':'entry_id entity_id client_label vat',
 'billing_periods':'id entity_id date_from date_to status invoice payload actor created_at void_reason',
 'billing_period_locks':'entry_id period_id',
 'billing_team_requests':'token user_id entry_id',
}

def ensure_client_billing_schema(con):
    con.executescript('''
    CREATE TABLE IF NOT EXISTS billing_clients(
      entity_id INTEGER PRIMARY KEY REFERENCES entities(id) ON DELETE RESTRICT,
      cycle TEXT NOT NULL DEFAULT 'month', rate INTEGER NOT NULL DEFAULT 0 CHECK(rate>=0), revision INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS billing_client_cases(
      entity_id INTEGER NOT NULL REFERENCES billing_clients(entity_id) ON DELETE RESTRICT,
      case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
      PRIMARY KEY(entity_id,case_id));
    CREATE INDEX IF NOT EXISTS idx_billing_client_case ON billing_client_cases(case_id,entity_id);
    CREATE TABLE IF NOT EXISTS billing_client_entries(
      entry_id INTEGER PRIMARY KEY REFERENCES dev3_time_entries(id) ON DELETE CASCADE,
      entity_id INTEGER NOT NULL REFERENCES billing_clients(entity_id) ON DELETE RESTRICT,
      client_label TEXT NOT NULL CHECK(length(client_label)>0), vat INTEGER NOT NULL CHECK(vat BETWEEN 0 AND 10000));
    CREATE TABLE IF NOT EXISTS billing_periods(
      id INTEGER PRIMARY KEY AUTOINCREMENT, entity_id INTEGER NOT NULL REFERENCES billing_clients(entity_id) ON DELETE RESTRICT,
      date_from TEXT NOT NULL,date_to TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN ('approved','invoiced','paid','void')),
      invoice TEXT NOT NULL DEFAULT '',payload TEXT NOT NULL,actor TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      void_reason TEXT NOT NULL DEFAULT '');
    CREATE INDEX IF NOT EXISTS idx_billing_period_client ON billing_periods(entity_id,id);
    CREATE TABLE IF NOT EXISTS billing_period_locks(
      entry_id INTEGER PRIMARY KEY REFERENCES dev3_time_entries(id) ON DELETE RESTRICT,
      period_id INTEGER NOT NULL REFERENCES billing_periods(id) ON DELETE RESTRICT);
    CREATE INDEX IF NOT EXISTS idx_billing_period_locks_period ON billing_period_locks(period_id);
    CREATE TABLE IF NOT EXISTS billing_team_requests(
      token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      entry_id INTEGER NOT NULL REFERENCES dev3_time_entries(id) ON DELETE CASCADE);
    CREATE TRIGGER IF NOT EXISTS billing_locked_time_update BEFORE UPDATE ON dev3_time_entries
      WHEN EXISTS(SELECT 1 FROM billing_period_locks WHERE entry_id=OLD.id)
      BEGIN SELECT RAISE(ABORT,'Czas w zatwierdzonym rozliczeniu; wymagana korekta rozliczenia'); END;
    CREATE TRIGGER IF NOT EXISTS billing_locked_time_void BEFORE INSERT ON dev4_time_voids
      WHEN EXISTS(SELECT 1 FROM billing_period_locks WHERE entry_id=NEW.entry_id)
      BEGIN SELECT RAISE(ABORT,'Czas w zatwierdzonym rozliczeniu; wymagana korekta rozliczenia'); END;
    CREATE TRIGGER IF NOT EXISTS billing_locked_stage_update BEFORE UPDATE ON case_billing_time
      WHEN EXISTS(SELECT 1 FROM billing_period_locks WHERE entry_id=OLD.entry_id)
      BEGIN SELECT RAISE(ABORT,'Zatwierdzony wpis czasu'); END;
    ''')

def client(con,eid):
    r=con.execute('SELECT e.id,e.display_name,b.cycle,b.rate,b.revision FROM entities e LEFT JOIN billing_clients b ON b.entity_id=e.id WHERE e.id=?',(eid,)).fetchone()
    if not r: raise LookupError('Brak klienta.')
    return r

def settings(con,eid,cycle,rate,revision):
    r=client(con,eid)
    if cycle not in CYCLES or revision!=(r['revision'] or 0): raise ValueError('Nieprawidłowy cykl lub nieaktualny formularz.')
    b.integer(rate,0,100000000)
    con.execute('''INSERT INTO billing_clients(entity_id,cycle,rate,revision) VALUES(?,?,?,?)
      ON CONFLICT(entity_id) DO UPDATE SET cycle=excluded.cycle,rate=excluded.rate,revision=excluded.revision''',(eid,cycle,rate,revision+1))

def link_case(con,eid,cid):
    if not con.execute('SELECT 1 FROM billing_clients WHERE entity_id=?',(eid,)).fetchone(): raise ValueError('Najpierw zapisz ustawienia klienta.')
    if not con.execute('SELECT 1 FROM cases WHERE id=?',(cid,)).fetchone(): raise LookupError('Brak sprawy.')
    con.execute('INSERT OR IGNORE INTO billing_client_cases(entity_id,case_id) VALUES(?,?)',(eid,cid))

def linked_cases(con,eid):
    return con.execute('''SELECT c.id,c.title,c.signature FROM billing_client_cases l JOIN cases c ON c.id=l.case_id
      WHERE l.entity_id=? ORDER BY c.title,c.id''',(eid,)).fetchall()

def linked_clients(con,cid):
    return con.execute('''SELECT e.id,e.display_name,b.rate FROM billing_client_cases l JOIN entities e ON e.id=l.entity_id
      JOIN billing_clients b ON b.entity_id=e.id WHERE l.case_id=? ORDER BY e.display_name,e.id''',(cid,)).fetchall()

def assign(con,eid,cid,entry,label,vat):
    label=b.text(label,300); b.integer(vat,0,10000)
    if not label: raise ValueError('Wymagany jawny opis dla klienta.')
    if not con.execute('SELECT 1 FROM billing_client_cases WHERE entity_id=? AND case_id=?',(eid,cid)).fetchone(): raise ValueError('Klient nie jest przypisany do sprawy.')
    r=con.execute('''SELECT t.billable,s.stage FROM dev3_time_entries t JOIN case_billing_time s ON s.entry_id=t.id
      WHERE t.id=? AND t.case_id=? AND NOT EXISTS(SELECT 1 FROM dev4_time_voids v WHERE v.entry_id=t.id)
      AND NOT EXISTS(SELECT 1 FROM billing_period_locks l WHERE l.entry_id=t.id)''',(entry,cid)).fetchone()
    if not r or not r['billable']: raise ValueError('Wpis nie jest dostępny do rozliczenia godzinowego.')
    terms,rev=b.load_terms(con,cid,r['stage'])
    if not rev or terms['mode'] not in ('hourly','mixed'): raise ValueError('Etap musi mieć zapisany model godzinowy lub mieszany.')
    con.execute('''INSERT INTO billing_client_entries(entry_id,entity_id,client_label,vat) VALUES(?,?,?,?)
      ON CONFLICT(entry_id) DO UPDATE SET entity_id=excluded.entity_id,client_label=excluded.client_label,vat=excluded.vat''',(entry,eid,label,vat))

def candidates(con,eid,start,end,case_ids=None):
    b.checked_date(start); b.checked_date(end)
    if start>end: raise ValueError('Nieprawidłowy okres.')
    rows=con.execute('''SELECT t.id,t.case_id,t.activity_date,t.minutes,t.rate_grosze,t.billable,e.client_label,e.vat,
      c.title,c.signature,COALESCE(u.author_name,'') AS lawyer,s.stage
      FROM billing_client_entries e JOIN dev3_time_entries t ON t.id=e.entry_id JOIN cases c ON c.id=t.case_id
      JOIN case_billing_time s ON s.entry_id=t.id LEFT JOIN users u ON u.id=t.user_id
      JOIN billing_client_cases l ON l.case_id=t.case_id AND l.entity_id=e.entity_id
      WHERE e.entity_id=? AND t.activity_date BETWEEN ? AND ? AND t.billable=1
      AND NOT EXISTS(SELECT 1 FROM billing_period_locks k WHERE k.entry_id=t.id)
      AND NOT EXISTS(SELECT 1 FROM dev4_time_voids v WHERE v.entry_id=t.id)
      ORDER BY t.activity_date,t.id LIMIT 10001''',(eid,start,end)).fetchall()
    if len(rows)>10000: raise ValueError('Za dużo pozycji; wybierz krótszy okres.')
    result=[]
    for r in rows:
        if case_ids is not None and r['case_id'] not in case_ids: continue
        terms,rev=b.load_terms(con,r['case_id'],r['stage'])
        if not rev or terms['mode'] not in ('hourly','mixed'): continue
        if terms['discount'] or terms['discount_bp']:
            raise ValueError('Etap ma rabat: wymaga odrębnego rozliczenia (RC1 nie rozdziela rabatów między okresy).')
        net=b.ratio(r['minutes']*r['rate_grosze'],60)
        result.append(dict(r,net=net,tax=b.ratio(net*r['vat'],10000)))
    return result

def snapshot(con,eid,start,end,case_ids=None):
    c=client(con,eid)
    if c['revision'] is None: raise ValueError('Najpierw zapisz ustawienia klienta.')
    rows=candidates(con,eid,start,end,case_ids)
    return dict(client=c['display_name'],start=start,end=end,rows=rows,minutes=sum(r['minutes'] for r in rows),net=sum(r['net'] for r in rows),vat=sum(r['tax'] for r in rows))

def approve(con,eid,start,end,case_ids,expected,actor):
    import hashlib
    data=snapshot(con,eid,start,end,case_ids)
    if not data['rows']: raise ValueError('Brak nierozliczonych pozycji.')
    raw=json.dumps(data,ensure_ascii=False,sort_keys=True)
    if hashlib.sha256(raw.encode()).hexdigest()!=expected: raise ValueError('Zestawienie zmieniło się. Wygeneruj ponownie podgląd.')
    pid=con.execute('INSERT INTO billing_periods(entity_id,date_from,date_to,status,payload,actor) VALUES(?,?,?,\'approved\',?,?)',(eid,start,end,raw,actor)).lastrowid
    con.executemany('INSERT INTO billing_period_locks(entry_id,period_id) VALUES(?,?)',[(r['id'],pid) for r in data['rows']])
    return pid

def get_period(con,eid,pid):
    r=con.execute('SELECT * FROM billing_periods WHERE entity_id=? AND id=?',(eid,pid)).fetchone()
    if not r: raise LookupError('Brak rozliczenia.')
    return r

def change_status(con,eid,pid,action,invoice='',reason=''):
    r=get_period(con,eid,pid)
    if action=='invoiced' and r['status']=='approved':
        invoice=b.text(invoice,120)
        if not invoice: raise ValueError('Podaj numer faktury.')
        con.execute("UPDATE billing_periods SET status='invoiced',invoice=? WHERE id=?",(invoice,pid))
    elif action=='paid' and r['status']=='invoiced':
        con.execute("UPDATE billing_periods SET status='paid' WHERE id=?",(pid,))
    elif action=='void' and r['status']=='approved':
        reason=b.text(reason,500)
        if not reason: raise ValueError('Podaj przyczynę anulowania.')
        con.execute("UPDATE billing_periods SET status='void',void_reason=? WHERE id=?",(reason,pid))
        con.execute('DELETE FROM billing_period_locks WHERE period_id=?',(pid,))
    else: raise ValueError('Niedozwolona zmiana statusu; korekta wystawionej faktury wymaga odrębnego procesu.')

def report_text(period):
    d=json.loads(period['payload']); lines=['ZESTAWIENIE CZYNNOŚCI – ZAŁĄCZNIK DO FAKTURY',f"Klient: {d['client']}",f"Okres: {d['start']} – {d['end']}",f"Nr zestawienia: {period['id']} | {STATUSES[period['status']]}",f"Faktura: {period['invoice'] or 'do uzupełnienia'}"]
    for r in d['rows']:
        lines.append(f"{r['activity_date']} | {r['signature'] or ('Sprawa #'+str(r['case_id']))} | {r['client_label']} | {r['minutes']} min | {b.money(r['rate_grosze'])}/h | {b.money(r['net'])} netto")
    lines.extend([f"Czas: {d['minutes']} min",f"Netto: {b.money(d['net'])}",f"VAT: {b.money(d['vat'])}",f"Brutto: {b.money(d['net']+d['vat'])}",'Tylko rozliczone czynności godzinowe; nie jest fakturą.'])
    return '\n'.join(lines)

def xlsx_bytes(period):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    d=json.loads(period['payload']); w=Workbook(); s=w.active; s.title='Czynności'
    # Excel interprets leading = as a formula; force all text values to strings.
    s.append(['Data','Sprawa','Opis dla klienta','Minuty','Stawka netto PLN/h','Netto PLN','VAT PLN','Brutto PLN'])
    for cell in s[1]: cell.font=Font(bold=True)
    for r in d['rows']:
        s.append([r['activity_date'],r['signature'] or ('Sprawa #'+str(r['case_id'])),r['client_label'],r['minutes'],r['rate_grosze']/100,r['net']/100,r['tax']/100,(r['net']+r['tax'])/100])
        for cell in s[s.max_row][:3]: cell.data_type='s'
    s.append(['Razem','','',d['minutes'],None,d['net']/100,d['vat']/100,(d['net']+d['vat'])/100]); s.freeze_panes='A2'
    for col,width in zip('ABCDEFGH',[15,24,55,12,23,15,15,15]): s.column_dimensions[col].width=width
    m=w.create_sheet('Zestawienie'); m.append(['Klient',d['client']]); m.append(['Okres od',d['start']]); m.append(['Okres do',d['end']]); m.append(['Faktura',period['invoice']]); m.append(['Status',STATUSES[period['status']]])
    for row in m.iter_rows():
        for cell in row: cell.data_type='s'
    m.column_dimensions['A'].width=24;m.column_dimensions['B'].width=45
    out=BytesIO();w.save(out);return out.getvalue()
