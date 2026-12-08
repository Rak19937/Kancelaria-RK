"""Experimental case billing: amounts in integer grosz, existing DEV3 time ledger."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape

MODES = {'fixed':'Ryczałt','hourly':'Godzinowy','mixed':'Mieszany','stage':'Etapowy','subscription':'Abonament','free':'Pro bono','custom':'Indywidualny'}
STAGES = {'pre':'Przedsądowy','first':'I instancja','second':'II instancja','cassation':'Kasacja','enforcement':'Egzekucja','other':'Inny'}
TARIFFS = {'manual':'Ręcznie / inna sprawa','value':'§ 2 – według WPS','order':'§ 3 – nakazowe/upominawcze','divorce':'§ 4 – rozwód','alimony_fixed':'§ 4 – alimenty, stawka stała','alimony_value':'§ 4 ust. 4 – alimenty, według WPS'}
KINDS = {'payment':'Wpłata','expense':'Wydatek do zwrotu','installment':'Rata / termin płatności','charge':'Dodatkowe wynagrodzenie netto','overhead':'Koszt własny kancelarii'}
DEFAULT = dict(mode='fixed', rate=0, fee=0, vat=0, discount=0, discount_bp=0, months=1, bonus=0, tariff='manual', wps=0, minimum=0, claim=0, terms='', reason='')
FIELDS = tuple(DEFAULT)

def ensure_billing_schema(con):
    con.executescript('''
    CREATE TABLE IF NOT EXISTS case_billing_terms (
      case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
      stage TEXT NOT NULL, payload TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
      PRIMARY KEY(case_id,stage));
    CREATE TABLE IF NOT EXISTS case_billing_items (
      id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
      stage TEXT NOT NULL, kind TEXT NOT NULL, day TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>=0),
      label TEXT NOT NULL DEFAULT '', void INTEGER NOT NULL DEFAULT 0 CHECK(void IN (0,1)),
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS idx_case_billing_items ON case_billing_items(case_id,stage);
    CREATE TABLE IF NOT EXISTS case_billing_time (
      entry_id INTEGER PRIMARY KEY REFERENCES dev3_time_entries(id) ON DELETE CASCADE,
      stage TEXT NOT NULL, court_label TEXT NOT NULL DEFAULT '');
    CREATE TABLE IF NOT EXISTS case_billing_history (
      id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
      stage TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL,
      actor TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS idx_case_billing_history ON case_billing_history(case_id,stage);
    ''')

import json

def amount(value):
    try:
        d=Decimal(str(value or '0').strip().replace(',','.'))
        if not d.is_finite() or not 0<=d<=1000000000: raise ValueError()
        return int((d*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
    except (ValueError, InvalidOperation): raise ValueError('Nieprawidłowa kwota lub procent.') from None

def integer(value, low, high):
    try: v=int(value)
    except (TypeError,ValueError): raise ValueError('Wymagana liczba całkowita.') from None
    if not low<=v<=high: raise ValueError('Liczba poza zakresem.')
    return v

def text(value, length=2000):
    s=str(value or '').strip()
    if len(s)>length: raise ValueError('Tekst za długi.')
    return s

def checked_date(value):
    try: d=date.fromisoformat(value)
    except (TypeError,ValueError): raise ValueError('Nieprawidłowa data.') from None
    if d.isoformat()!=value: raise ValueError('Nieprawidłowa data.')
    return value

def ratio(n,d): return (n+d//2)//d

def money(c): return f'{Decimal(c)/100:.2f} zł'
def inp(c): return f'{Decimal(c)/100:.2f}'

def validate_stage(stage):
    if stage not in STAGES: raise ValueError('Nieznany etap.')
    return stage

def default_rate(con):
    row=con.execute("SELECT value FROM app_settings WHERE key='billing_default_rate'").fetchone()
    return integer(row[0],0,100000000) if row else 0

def load_terms(con,cid,stage):
    row=con.execute('SELECT payload,revision FROM case_billing_terms WHERE case_id=? AND stage=?',(cid,stage)).fetchone()
    if not row: return {**DEFAULT,'rate':default_rate(con)},0
    return {**DEFAULT,**json.loads(row[0])},row[1]

def parse_terms(f):
    t={**DEFAULT}
    for key in ('mode','tariff'):
        t[key]=f.get(key,'')
    if t['mode'] not in MODES or t['tariff'] not in TARIFFS: raise ValueError('Nieznany model lub podstawa prawna.')
    for key in ('rate','fee','discount','discount_bp','vat','bonus','wps','minimum','claim'): t[key]=amount(f.get(key))
    if t['rate']>100000000 or t['discount_bp']>10000 or t['vat']>10000: raise ValueError('Stawka lub procent poza zakresem.')
    t['months']=integer(f.get('months','1'),1,1200)
    t['terms']=text(f.get('terms'),4000); t['reason']=text(f.get('reason'),4000)
    if t['mode']=='free' and t['bonus']: raise ValueError('Pro bono nie może mieć premii za wynik.')
    if t['bonus'] and not (t['fee'] or t['mode']=='hourly' and t['rate']): raise ValueError('Premia wymaga wynagrodzenia podstawowego.')
    if t['tariff'] in ('value','order','alimony_value') and not t['wps']: raise ValueError('Podaj WPS.')
    return t

def history(con,cid,stage,action,payload,actor):
    con.execute('INSERT INTO case_billing_history(case_id,stage,action,payload,actor) VALUES(?,?,?,?,?)',(cid,stage,action,json.dumps(payload,ensure_ascii=False),actor))

def save_terms(con,cid,stage,f,actor):
    t=parse_terms(f); old,rev=load_terms(con,cid,stage)
    if integer(f.get('revision','0'),0,100000000)!=rev: raise ValueError('Warunki zmieniono w innym oknie. Odśwież stronę.')
    con.execute('''INSERT INTO case_billing_terms(case_id,stage,payload,revision) VALUES(?,?,?,?)
      ON CONFLICT(case_id,stage) DO UPDATE SET payload=excluded.payload,revision=excluded.revision''',(cid,stage,json.dumps(t,ensure_ascii=False),rev+1))
    history(con,cid,stage,'Warunki rozliczenia',{'before':old,'after':t},actor)

def minimum(t):
    kind=t['tariff']; w=t['wps']
    if kind=='manual': return t['minimum']
    if kind=='divorce': return 72000
    if kind=='alimony_fixed': return 24000
    if kind=='order': bands=((500,60),(1500,180),(5000,600),(10000,1200),(50000,2400),(200000,3600),(None,7200))
    else: bands=((500,90),(1500,270),(5000,900),(10000,1800),(50000,3600),(200000,5400),(2000000,10800),(5000000,15000),(None,25000))
    return next(fee*100 for limit,fee in bands if limit is None or w<=limit*100)

def estimate_limit(t):
    m=minimum(t)
    # WPS limits increased fees, not the minimum itself. Manual and special cases require review.
    return max(m,min(6*m,t['wps'])) if t['wps'] else 6*m

def time_rows(con,cid):
    return con.execute('''SELECT t.*, COALESCE(b.stage,'') AS stage, COALESCE(b.court_label,'') AS court_label
      FROM dev3_time_entries t LEFT JOIN case_billing_time b ON b.entry_id=t.id
      WHERE t.case_id=? AND NOT EXISTS(SELECT 1 FROM dev4_time_voids v WHERE v.entry_id=t.id)
      ORDER BY t.activity_date,t.id''',(cid,)).fetchall()

def assign_time(con,cid,entry,stage,label):
    if not con.execute('''SELECT 1 FROM dev3_time_entries t WHERE t.id=? AND t.case_id=?
      AND NOT EXISTS(SELECT 1 FROM dev4_time_voids v WHERE v.entry_id=t.id)''',(entry,cid)).fetchone(): raise ValueError('Brak aktywnego wpisu tej sprawy.')
    con.execute('''INSERT INTO case_billing_time(entry_id,stage,court_label) VALUES(?,?,?)
      ON CONFLICT(entry_id) DO UPDATE SET stage=excluded.stage,court_label=excluded.court_label''',(entry,stage,text(label,300)))

def rows_for(con,cid,stage): return [r for r in time_rows(con,cid) if r['stage']==stage]
def items_for(con,cid,stage): return con.execute('SELECT * FROM case_billing_items WHERE case_id=? AND stage=? AND void=0 ORDER BY day,id',(cid,stage)).fetchall()

def totals(t,rows,items,today=None):
    total_minutes=sum(r['minutes'] for r in rows)
    value=sum(ratio(r['minutes']*r['rate_grosze'],60) for r in rows)
    billable=sum(ratio(r['minutes']*r['rate_grosze'],60) for r in rows if r['billable'])
    sums={k:sum(r['amount'] for r in items if r['kind']==k) for k in KINDS}
    mode=t['mode']; base=0 if mode=='free' else billable if mode=='hourly' else t['fee']+billable if mode=='mixed' else t['fee']*t['months'] if mode=='subscription' else t['fee']
    if mode!='free': base+=sums['charge']+t['bonus']
    net=max(0,base-ratio(base*t['discount_bp'],10000)-t['discount']); vat=ratio(net*t['vat'],10000); gross=net+vat
    due=gross+sums['expense']; paid=sums['payment']; today=today or date.today().isoformat()
    past_due=sum(r['amount'] for r in items if r['kind']=='installment' and r['day']<today)
    # Schedule amounts are gross, FIFO; not a second charge.
    return dict(minutes=total_minutes,value=value,billable=billable,net=net,vat=vat,gross=gross,due=due,paid=paid,balance=due-paid,overdue=min(max(0,due-paid),max(0,past_due-paid)),effective=ratio(net*60,total_minutes) if total_minutes else 0,margin=net-sums['overhead'],**sums)

def court_text(case,stage,t,rows,z):
    # Only individually approved neutral labels, no internal descriptions or rates.
    lines=['SPIS KOSZTÓW ZASTĘPSTWA PROCESOWEGO – PROJEKT',f"Sygnatura: {case['signature']}",f'Etap: {STAGES[stage]}',f"Wnoszę o zasądzenie kosztów zastępstwa procesowego w kwocie {money(t['claim'])}.",f"Oświadczam, że wynagrodzenie obciążające klienta wynosi {money(z['gross'])} (§ 16 rozporządzenia).",'Ewidencja zatwierdzonych czynności:']
    approved=[r for r in rows if r['court_label']]
    lines.extend(f"{r['activity_date']} | {r['court_label']} | {r['minutes']} min" for r in approved)
    lines.append(f"Łącznie: {sum(r['minutes'] for r in approved)} min.")
    lines.extend(['Uzasadnienie wniosku (art. 109 § 2 k.p.c. i § 15 ust. 3 rozporządzenia):',t['reason'] or '[uzupełnić i zweryfikować]', 'Podpis: ____________________'])
    return '\n'.join(lines)

def agreement_text(case,stage,t,z):
    return '\n'.join(['PROJEKT UMOWY O POMOC PRAWNĄ – do uzupełnienia',f"Klient: {case['client']}",f"Sprawa: {case['title']}",f'Zakres: {STAGES[stage]}',f"Model: {MODES[t['mode']]}",f"Kwota podstawowa netto: {money(t['fee'] if t['mode'] not in ('free','hourly') else 0)}",f"Stawka umowna netto za godzinę: {money(t['rate'])}" if t['mode'] in ('hourly','mixed') else 'Stawka godzinowa ma wyłącznie charakter kalkulacji wewnętrznej.',f"VAT: {inp(t['vat'])}%",f"Rabat: {inp(t['discount_bp'])}% + {money(t['discount'])}",f"Premia dodatkowa: {money(t['bonus'])} (warunki wymagalności do ustalenia)",t['terms'],'Wydatki oraz terminy płatności: według odrębnych uzgodnień.','Zwrot kosztów procesu nie jest gwarantowany.','Strony, zakres pełnomocnictwa, terminy i warunki rozwiązania: do uzupełnienia.','Podpisy: ____________________'])

def docx_bytes(value):
    # Minimal valid OOXML, no dependency on python-docx.
    b=BytesIO(); ns='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    def clean(s): return escape(''.join(c for c in s if ord(c)>=32 and ord(c) not in (0xfffe,0xffff)))
    body=''.join('<w:p><w:r><w:t xml:space="preserve">'+clean(line)+'</w:t></w:r></w:p>' for line in value.splitlines())
    with ZipFile(b,'w',ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/document.xml',f'<w:document xmlns:w="{ns}"><w:body>{body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:bottom="1440" w:left="1440" w:right="1440"/></w:sectPr></w:body></w:document>')
    return b.getvalue()

def pdf_bytes(value,font_path):
    if not font_path: raise ValueError('Brak czcionki obsługującej polskie znaki; użyj DOCX.')
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pdfmetrics.registerFont(TTFont('RKBilling',font_path)); b=BytesIO()
    style=ParagraphStyle('billing',fontName='RKBilling',fontSize=10,leading=15)
    SimpleDocTemplate(b).build([Paragraph(escape(line),style) if line else Spacer(1,8) for line in value.splitlines()]); return b.getvalue()
