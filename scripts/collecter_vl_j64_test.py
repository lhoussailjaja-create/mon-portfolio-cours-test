"""J64 TEST only: compact dated, sourced ASFIM NAVs."""
import argparse
import io
import json
import math
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
from openpyxl import load_workbook

BASE = 'https://asfim.ma/api/fundshare.php?endpoint=performances%2Fexport&date='
ARCHIVE = Path('vl-opcvm-j64-test.json')

def read_xlsx(data, today, expected=None):
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        rows = iter(wb.active.values)
        title = str(next(rows)[0])
        match = re.fullmatch(r'Tableau des performances (quotidiennes|hebdomadaires) au (\d{2}-\d{2}-\d{4})', title.strip(), re.I)
        if not match:
            raise ValueError('Titre ASFIM non reconnu')
        day = datetime.strptime(match[2], '%d-%m-%Y').date()
        if day > today or (expected is not None and day != expected):
            raise ValueError('Date XLSX incoherente')
        headers = [str(x).strip().upper() for x in next(rows)]
        cols = [headers.index(k) for k in ('CODE ISIN','OPCVM','PÉRIODICITÉ VL','VL')]
        records = {}; rejected = 0
        for row in rows:
            isin, name, period, value = (row[i] for i in cols)
            if not isin and not name: continue
            isin, name, period = (str(x or '').strip().upper() for x in (isin,name,period))
            if not re.fullmatch(r'MA[A-Z0-9]{10}',isin) or not name or period not in ('QUOTIDIENNE','HEBDOMADAIRE') or type(value) not in (int,float) or not math.isfinite(value) or value <= 0:
                rejected += 1; continue
            if match[1].lower() == 'quotidiennes' and period != 'QUOTIDIENNE':
                raise ValueError('Periodicite incoherente')
            record = (name, period, value)
            if isin in records and records[isin] != record:
                raise ValueError('ISIN contradictoire: '+isin)
            records[isin] = record
        if not records: raise ValueError('Aucune VL exploitable')
        if len({r[0] for r in records.values()}) != len(records):
            raise ValueError('Noms ambigus: archive non modifiee')
        print(f'{day}: {len(records)} OPCVM; {rejected} lignes rejetees; {match[1]}')
        return day, match[1].lower(), records
    finally:
        wb.close()

def download(day):
    url = BASE + day.isoformat()
    req = Request(url, headers={'User-Agent':'MonPortfolio/3.0','Accept':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','Referer':'https://asfim.ma/publications/tableaux-des-performances/'})
    with urlopen(req, timeout=15) as response:
        if not response.geturl().startswith('https://asfim.ma/'):
            raise ValueError('Redirection non autorisee')
        data = response.read(8_000_001)
        if len(data)>8_000_000 or not data.startswith(b'PK\x03\x04'):
            raise ValueError('Reponse non XLSX')
        return data

def collect(today):
    batches=[]; kinds=set()
    # Recheck every business date, including holes in the archive.
    # Scheduled runs retry missing/empty files without inventing NAVs.
    for n in range(10):
        day=today-timedelta(days=n)
        if day.weekday()>=5: continue
        try:
            batch=read_xlsx(download(day),today,day)
        except Exception as exc:
            print(f'::warning::ASFIM {day}: {exc}'); continue
        batches.append(batch); kinds.add(batch[1])
    if not batches: print('::warning::ASFIM indisponible: anciennes VL conservees')
    if len(kinds)!=2: print('::warning::Une periodicite de publication manque')
    return batches

def update_snapshot(old,batches,today,checked_at):
    rows={r['isin']:dict(r) for r in old['rows']}
    conflicts=0
    for day,kind,records in sorted(batches,key=lambda b:b[0]):
        d=day.isoformat()
        for isin,(name,period,value) in records.items():
            prior=rows.get(isin)
            if prior and d<prior['date']: continue
            if prior and d==prior['date'] and not math.isclose(prior['vl'],value,rel_tol=0,abs_tol=0.000001):
                prior['conflict']=True
                conflicts+=1
                continue
            if prior and d==prior['date'] and prior.get('conflict'): continue
            rows[isin]={'isin':isin,'name':name,'periodicity':period,'date':d,'vl':value,'source':BASE+d}
    if not rows: raise ValueError('Aucun fonds valide')
    return {'schema':1,'scope':'TEST_PUBLIC_ASFIM_NAV','checked_at':checked_at,
            'status':'partial' if conflicts or len({b[1] for b in batches})<2 else 'read',
            'batches':[{'date':d.isoformat(),'type':k,'rows':len(r)} for d,k,r in batches],
            'conflicts':conflicts,'rows':sorted(rows.values(),key=lambda r:r['isin'])}

def main():
    old=json.loads(ARCHIVE.read_text(encoding='utf-8'))
    if old.get('schema')!=1 or old.get('scope')!='TEST_PUBLIC_ASFIM_NAV': raise ValueError('Archive invalide')
    now=datetime.now(ZoneInfo('Africa/Casablanca'))
    result=update_snapshot(old,collect(now.date()),now.date(),now.isoformat())
    temp=ARCHIVE.with_suffix('.tmp')
    temp.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
    temp.replace(ARCHIVE)
    print('J64',len(result['rows']),result['status'],len(result['batches']),'lots')

if __name__=='__main__': main()
