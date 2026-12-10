from datetime import date,timedelta
import calendar, html
from urllib.parse import urlencode

CATEGORIES={'monit':('Monit','#8a6200'),'rozprawa':('Rozprawa','#9d2b37'),'pismo':('Pismo / termin','#235a9f'),'mediacja':('Mediacja','#486c3d'),'inne':('Inne','#545e6b')}

def category(kind):
    k=str(kind).casefold()
    if 'mediac' in k: return 'mediacja'
    if 'rozpraw' in k or 'posiedzen' in k: return 'rozprawa'
    if 'monit' in k or 'alert' in k: return 'monit'
    if any(w in k for w in ('pism','termin','odwoł','apelac','zażalen')): return 'pismo'
    return 'inne'

def date_range(anchor,span):
    if span=='day': return anchor,anchor,anchor-timedelta(days=1),anchor+timedelta(days=1)
    if span=='week':
        start=anchor-timedelta(days=anchor.weekday()); return start,start+timedelta(days=6),anchor-timedelta(days=7),anchor+timedelta(days=7)
    first=anchor.replace(day=1); last=first.replace(day=calendar.monthrange(first.year,first.month)[1]); nxt=(last+timedelta(days=1)); prev=(first-timedelta(days=1)).replace(day=1)
    return first-timedelta(days=first.weekday()),last+timedelta(days=6-last.weekday()),prev,nxt

def parse_view(qs, fallback):
    span=(qs.get('span') or ['month'])[0]; span=span if span in {'month','week','day'} else 'month'
    try: anchor=date.fromisoformat((qs.get('anchor') or [fallback.isoformat()])[0]); assert 1901<=anchor.year<=9998
    except (ValueError,TypeError,AssertionError): anchor=fallback
    cat=(qs.get('category') or [''])[0]; cat=cat if cat in CATEGORIES else ''
    return anchor,span,cat

def filter_items(items,cat): return [x for x in items if not cat or category(x[0])==cat]

def view_url(anchor,span,cat,case_id=0):
    return '/calendar?'+urlencode({'month':anchor.strftime('%Y-%m'),'anchor':anchor.isoformat(),'span':span,'category':cat,'case_id':case_id or ''})

def controls(anchor,span,cat,case_id):
    esc=html.escape
    links=' '.join(f"<a class='btn {'primary' if span==key else ''}' href='{esc(view_url(anchor,key,cat,case_id),quote=True)}'>{label}</a>" for key,label in [('day','Dzień'),('week','Tydzień'),('month','Miesiąc')])
    legend=' '.join(f"<a class='btn small' style='border-left:5px solid {color};font-weight:{'bold' if cat==key else 'normal'}' href='{esc(view_url(anchor,span,key,case_id),quote=True)}'>{esc(label)}</a>" for key,(label,color) in CATEGORIES.items())
    return f"<div class='card'><div>{links} <a class='btn' href='{esc(view_url(date.today(),span,cat,case_id),quote=True)}'>Dzisiaj</a></div><div style='margin-top:8px'>{legend} <a class='btn small' href='{esc(view_url(anchor,span,'',case_id),quote=True)}'>Wszystkie typy</a></div></div>"

def day_groups(items):
    """Godziny wyłącznie z wpisów wizyt, dla których dotychczasowy adapter dodaje rzeczywistą godzinę.
    Pozostałe źródła grupujemy jako bez godziny, nie zgadujemy czasu.
    """
    import re
    groups={}
    for item in items:
        kind,title,cid,priority,url=item
        match=re.search(r' · ((?:[01]\d|2[0-3]):[0-5]\d)$',str(title)) if str(url).startswith('/appointment/') else None
        key=match.group(1) if match else ''
        groups.setdefault(key,[]).append(item)
    return [(key or 'Bez godziny',groups[key]) for key in sorted(groups,key=lambda k:(not k,k))]

def color_for(kind): return CATEGORIES[category(kind)][1]
