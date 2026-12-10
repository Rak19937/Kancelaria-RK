"""Porównanie dokumentów już zindeksowanych. Bez zapisów, nowych usług OCR i automatycznego scalania."""
from dataclasses import dataclass
from collections import Counter
import re, unicodedata, html

MAX_CHARS=120_000
MAX_CANDIDATES=150
MIN_WORDS=25

def normalize(text):
    return ' '.join(unicodedata.normalize('NFKC',text[:MAX_CHARS]).casefold().split())

def words(text): return re.findall(r'\w+', text, flags=re.UNICODE)

def shingles(tokens): return Counter(tuple(tokens[i:i+3]) for i in range(len(tokens)-2))

def sensitive(text):
    # Zachowujemy cyfry, znaki dziesiętne i negacje. Rozbieżność NIE pozwala uznać pism za tożsame.
    return Counter(re.findall(r'\d+(?:[.,:/-]\d+)*|\b(?:nie|bez|oddala|uwzględnia|uchyla)\b',text))

@dataclass(frozen=True)
class Match:
    document_id:int
    title:str
    score:float
    kind:str
    flags:tuple[str,...]

@dataclass(frozen=True)
class Result:
    matches:tuple[Match,...]
    checked:int
    incomplete:bool
    indexed:bool

def field(row,name,default=''):
    try: return row[name] or default
    except (KeyError,IndexError,TypeError): return default

def compare(source, target):
    a=normalize(field(source,'extracted_text')); b=normalize(field(target,'extracted_text'))
    ah=field(source,'file_hash'); bh=field(target,'file_hash')
    flags=[]
    for key,label in [('doc_date','data pisma'),('sender','nadawca'),('doc_type','rodzaj pisma')]:
        x,y=str(field(source,key)),str(field(target,key))
        if x and y and x.casefold()!=y.casefold(): flags.append('Różna: '+label)
    if len(field(source,'extracted_text'))>MAX_CHARS or len(field(target,'extracted_text'))>MAX_CHARS: flags.append('Porównano tylko początek tekstu')
    if ah and bh and ah==bh:
        return Match(int(target['id']),str(field(target,'title')),1.0,'identyczny_plik',tuple(flags))
    at,bt=words(a),words(b)
    if min(len(at),len(bt))<MIN_WORDS: return None
    if sensitive(a)!=sensitive(b): flags.append('Różne liczby lub istotne słowa — sprawdź daty, kwoty i rozstrzygnięcie')
    if abs(len(at)-len(bt))/max(len(at),len(bt))>.10: flags.append('Różna długość tekstu — możliwe brakujące strony lub załączniki')
    if a==b:
        kind='zgodny_tekst_fragment' if any('początek' in f for f in flags) else 'zgodny_tekst'
        return Match(int(target['id']),str(field(target,'title')),1.0,kind,tuple(flags))
    sa,sb=shingles(at),shingles(bt); score=2*sum((sa&sb).values())/(sum(sa.values())+sum(sb.values()))
    if score<.65: return None
    return Match(int(target['id']),str(field(target,'title')),score,'podobny_tekst',tuple(flags))

def check_case(con, source, *, limit=MAX_CANDIDATES):
    """Wyłącznie sprawa źródłowa. Wywołujący MUSI uprzednio sprawdzić dostęp do dokumentu."""
    limit=max(1,min(int(limit),MAX_CANDIDATES)); indexed=bool(field(source,'extracted_text').strip())
    # Hash sprawdzany w pełnym zakresie sprawy, tekst w ograniczonym zbiorze. Brak wyniku nie dowodzi unikalności.
    h=field(source,'file_hash'); exact=[]
    if h:
        exact=con.execute('SELECT id,title,doc_date,sender,doc_type,file_hash FROM documents WHERE case_id=? AND id<>? AND file_hash=? ORDER BY id LIMIT ?', (source['case_id'],source['id'],h,limit+1)).fetchall()
    candidates=con.execute("SELECT id,title,doc_date,sender,doc_type,file_hash,substr(extracted_text,1,?) extracted_text FROM documents WHERE case_id=? AND id<>? AND COALESCE(extracted_text,'')<>'' ORDER BY id DESC LIMIT ?",(MAX_CHARS+1,source['case_id'],source['id'],limit+1)).fetchall() if indexed else []
    pending=con.execute("SELECT 1 FROM documents WHERE case_id=? AND id<>? AND COALESCE(extracted_text,'')='' LIMIT 1",(source['case_id'],source['id'])).fetchone()
    found={}
    for row in [*exact[:limit],*candidates[:limit]]:
        m=compare(source,row)
        if m and (m.document_id not in found or m.kind=='identyczny_plik'): found[m.document_id]=m
    ranked=sorted(found.values(),key=lambda m:(m.kind!='identyczny_plik',-m.score,m.document_id))
    incomplete=not indexed or bool(pending) or len(exact)>limit or len(candidates)>limit or len(field(source,'extracted_text'))>MAX_CHARS or any(len(field(r,'extracted_text'))>MAX_CHARS for r in candidates[:limit]) or len(ranked)>10
    return Result(tuple(ranked[:10]),len(candidates[:limit]),incomplete,indexed)

def panel(result):
    escape=html.escape; labels={'identyczny_plik':'Identyczny plik (SHA-256)','zgodny_tekst':'Zgodny tekst — nie dowód tożsamości','zgodny_tekst_fragment':'Zgodny fragment tekstu','podobny_tekst':'Podobieństwo tekstu'}
    body=[]
    for m in result.matches:
        body.append(f"<li><a href='/document/{m.document_id}/open'>{escape(m.title or 'Dokument')}</a> — {escape(labels[m.kind])}; {m.score:.0%}"+(f"<div class='small muted'>{escape('; '.join(m.flags))}</div>" if m.flags else '')+"</li>")
    info=f'Porównano {result.checked} indeksów tekstowych w tej sprawie. Wynik nie przesądza o tożsamości dokumentów.'
    if result.incomplete: info+=' Zakres niepełny (OCR, limit kandydatów lub długość tekstu).'
    if not result.indexed: info+=' Tekst dokumentu nie jest jeszcze zindeksowany.'
    return "<section class='card'><h2>RK DOCUMENT CHECK</h2><p class='small muted'>"+escape(info)+"</p>"+("<ul>"+''.join(body)+"</ul>" if body else '<p>Brak dopasowań w sprawdzonym zakresie.</p>')+"</section>"
