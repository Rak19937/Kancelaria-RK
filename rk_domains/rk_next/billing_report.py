"""Agregacja raportu z już autoryzowanych, kanonicznych pozycji rozliczeniowych.
Nie zapisuje do DB ani nie oblicza ponownie cen/stawek istniejącego RK BILLING.
"""
from dataclasses import dataclass
from collections import defaultdict
from datetime import date
import csv, io

@dataclass(frozen=True)
class BillingRow:
    entry_id:str
    case_id:int
    client_id:int|None
    user_id:int|None
    day:date
    minutes:int
    net_cents:int
    cost_cents:int=0
    void:bool=False

def aggregate(rows, *, start, end, group='case'):
    if start>end: raise ValueError('Nieprawidłowy okres')
    key={'case':'case_id','client':'client_id','lawyer':'user_id','office':None}[group]
    result=defaultdict(lambda:{'entries':0,'minutes':0,'net_cents':0,'cost_cents':0}); seen=set()
    for r in rows:
        if r.void or not start<=r.day<=end: continue
        if r.entry_id in seen: raise ValueError('Powielony identyfikator pozycji: sprawdź źródło rozliczeń')
        seen.add(r.entry_id)
        if r.minutes<0: raise ValueError('Ujemny czas')
        k=getattr(r,key) if key else 'office'; bucket=result[k]; bucket['entries']+=1; bucket['minutes']+=r.minutes; bucket['net_cents']+=r.net_cents; bucket['cost_cents']+=r.cost_cents
    return dict(result)

def csv_report(groups):
    out=io.StringIO(newline=''); writer=csv.writer(out,delimiter=';'); writer.writerow(['grupa','pozycje','minuty','netto_gr','koszty_gr'])
    for key,stats in sorted(groups.items(),key=lambda x:str(x[0])):
        writer.writerow(['nieprzypisane' if key is None else key,stats['entries'],stats['minutes'],stats['net_cents'],stats['cost_cents']])
    return out.getvalue().encode('utf-8-sig')

def period_csv(period):
    """CSV z zatwierdzonego snapshotu klienta; kwoty jako liczby całkowite w groszach."""
    import json
    d=json.loads(period['payload']); out=io.StringIO(newline=''); w=csv.writer(out,delimiter=';')
    def safe(v):
        s=str(v or ''); return "'"+s if s.lstrip().startswith(('=','+','-','@')) or s.startswith(('\t','\r','\n')) else s
    w.writerow(['Data','Sprawa','Opis dla klienta','Minuty','Stawka netto gr/h','Netto gr','VAT gr','Brutto gr'])
    for r in d['rows']:
        w.writerow([safe(r['activity_date']),safe(r['signature'] or ('Sprawa #'+str(r['case_id']))),safe(r['client_label']),int(r['minutes']),int(r['rate_grosze']),int(r['net']),int(r['tax']),int(r['net'])+int(r['tax'])])
    w.writerow(['RAZEM','','',int(d['minutes']),'',int(d['net']),int(d['vat']),int(d['net'])+int(d['vat'])])
    return out.getvalue().encode('utf-8-sig')
