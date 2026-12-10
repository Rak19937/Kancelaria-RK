from datetime import date, datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import os
import html

@lru_cache(maxsize=1)
def phrases():
    with Path(__file__).with_name('humor_pl.json').open(encoding='utf-8') as f:
        return json.load(f)

def easter(year):
    a=year%19; b,c=divmod(year,100); d,e=divmod(b,4); f=(b+8)//25; g=(b-f+1)//3
    h=(19*a+b-d-g+15)%30; i,k=divmod(c,4); l=(32+2*e+2*i-h-k)%7; m=(a+11*h+22*l)//451
    month,day=divmod(h+l-7*m+114,31)
    return date(year,month,day+1)

def theme(now):
    d=now.date(); md=(d.month,d.day)
    if (12,7)<=md<=(12,30): return 'christmas'
    if md==(12,31) or (1,1)<=md<=(1,6): return 'new_year'
    if easter(d.year)-timedelta(days=2)<=d<=easter(d.year)+timedelta(days=1): return 'easter'
    if d.weekday()==0: return 'monday'
    if d.weekday()==4: return 'friday'
    if d.weekday()>=5: return 'weekend'
    if now.hour<11: return 'morning'
    if now.hour>=17: return 'evening'
    return 'workday' if d.day%2 else 'legal'

def greeting(user_id='', now=None, name=''):
    now=now or datetime.now()
    # Hasło stabilne cały dzień, niezależnie od zmiany powitania.
    t=theme(now.replace(hour=(8,12,19)[now.date().toordinal()%3]))
    pool=phrases()[t]
    offset=int.from_bytes(sha256(f'{user_id}|{t}'.encode()).digest()[:8],'big')
    n=(offset+now.date().toordinal())%len(pool)
    prefix=('Dobrego poranka' if 5<=now.hour<10 else 'Dzień dobry' if 10<=now.hour<19 else 'Dobry wieczór' if 19<=now.hour<23 else 'Jeszcze pracujesz?')
    first=str(name or '').split()
    if first:
        prefix=prefix.rstrip('?')+', '+first[0]+('?' if now.hour>=23 or now.hour<5 else '!')
    elif not prefix.endswith('?'): prefix+='!'
    return f'{prefix} {pool[n]}'

def greeting_html(user_id='', name=''):
    if os.environ.get('RK_LEX_HUMOR','1')=='0': return ''
    return "<div class='card rk-lex-humor' aria-label='Powitanie RK'><div class='small muted'>RK LEX HUMOR</div><div>"+html.escape(greeting(user_id,name=name))+"</div></div>"
