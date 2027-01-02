#!/usr/bin/env python3
"""AKT-only official BVC capital locator. Every result is a source candidate, never a receipt."""
import argparse, datetime as dt, hashlib, json, re, subprocess, tempfile, unicodedata
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
ISIN='MA0000012585'
MAX_BYTES=15*1024*1024
class Blocked(Exception): pass
def require(ok,reason):
    if not ok: raise Blocked(reason)
def norm(s):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower()).strip()
def normalize_spaces(s): return s.replace('\u00a0',' ').replace('\u202f',' ')
def day_value(s):
    require(isinstance(s,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',s),'INVALID_CLOSE_DATE')
    try: return dt.date.fromisoformat(s)
    except ValueError: raise Blocked('INVALID_CLOSE_DATE')
def check_bulletin(page,date):
    t=norm(page)
    require('bourse de casablanca' in t and 'bulletin de la cote' in t,'BVC_HEADING_MISSING')
    require(re.search(r'\bseance du\s+'+re.escape(date.strftime('%d/%m/%Y'))+r'\b',t),'BULLETIN_DATE_MISMATCH')
def parse_capital_table(first,text,date,period,close):
    require(period<=date<=close and (close-date).days<=7,'CAPITAL_DATE_INCOMPATIBLE')
    check_bulletin(first,date);check_bulletin(text,date)
    t=norm(text)
    require(re.search(r'marche principal\s*[-–—]?\s*actions',t),'NOT_PRINCIPAL_EQUITY_TABLE')
    # The real bulletin's first column is "Capital en titres", not trading volume.
    # Fixed-width text may split that column heading over multiple lines.
    lines=normalize_spaces(text).splitlines()
    header=None
    for i,line in enumerate(lines[:60]):
        m=re.search(r'\bcapital\b',norm(line))
        if not m: continue
        pos=re.search(r'(?i)\bcapital\b',line).start()
        for j in range(i,min(i+4,len(lines))):
            words=list(re.finditer(r'(?i)\btitres\b',lines[j]))
            if any(abs(w.start()-pos)<=14 for w in words):
                neighborhood=norm(' '.join(lines[max(0,i-4):min(len(lines),i+6)]))
                if re.search(r'\bisin\b',neighborhood) and re.search(r'val\.?\s*nom\.?|valeur nominale',neighborhood):
                    require(header is None,'CAPITAL_HEADER_AMBIGUOUS')
                    header=(i,pos)
                break
    require(header is not None,'CAPITAL_COLUMN_NOT_EXPLICIT')
    idx,col=header
    rows=[(i,l) for i,l in enumerate(lines) if re.search(r'\b'+ISIN+r'\b',l)]
    require(len(rows)==1,'ISIN_ROW_MISSING_OR_DUPLICATE')
    i,row=rows[0]
    require(i>idx and re.search(r'\b'+ISIN+r'\s+AKDITAL(?:\s|$)',row,re.I),'AKT_ISSUER_MISMATCH')
    fields=re.split(r' {2,}|\t+',row.strip())
    require(len(fields)>=4,'CAPITAL_ROW_NOT_COLUMNAR')
    require(abs(len(row)-len(row.lstrip())-col)<=14,'CAPITAL_COLUMN_MISALIGNED')
    require(re.fullmatch(r'(?:\d{1,3}(?: \d{3})+|\d+)',fields[0]) and re.fullmatch(r'\d+(?:,\d+)?',fields[1]) and fields[2]=='SAN','CAPITAL_ROW_FORMAT')
    shares=int(fields[0].replace(' ',''))
    require(0<shares<=10**12,'CAPITAL_COUNT_RANGE')
    return shares,'\n'.join([lines[idx].strip(),row.strip()])
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**k): raise Blocked('REDIRECT_NOT_ALLOWED')
def official_url(date): return f'https://www.casablanca-bourse.com/sites/default/files/bulletins/{date:%Y-%m}/fr/BCFR_{date:%Y%m%d}.pdf'
def archive_locator(root,date):
    path=root/'bulletins-test'/f'{date.isoformat()}.json'
    require(path.is_file(),'ARCHIVE_BULLETIN_NOT_PRESENT')
    data=json.loads(path.read_text(encoding='utf-8'))
    require(data.get('session_date')==date.isoformat() and data.get('source')==official_url(date),'ARCHIVE_SOURCE_MISMATCH')
    stock=data.get('stocks',{}).get(ISIN,{})
    require(stock.get('name')=='AKDITAL' and stock.get('sector')=='SAN','ARCHIVE_AKT_MISMATCH')
    return data['source']
def download(url,expected):
    require(url==expected,'NON_OFFICIAL_URL')
    with build_opener(NoRedirect()).open(Request(url,headers={'Accept':'application/pdf','User-Agent':'AKT-TEST/1.0 (capital documentary verification)'}),timeout=20) as response:
        require(response.status==200 and response.geturl()==url,'HTTP_OR_ORIGIN')
        data=response.read(MAX_BYTES+1)
    require(0<len(data)<=MAX_BYTES and data.startswith(b'%PDF-'),'PDF_FORMAT_OR_SIZE_LIMIT')
    return data
def extract_pages(data):
    with tempfile.TemporaryDirectory(prefix='akt-capital-') as tmp:
        path=Path(tmp)/'official.pdf';path.write_bytes(data)
        proc=subprocess.run(['pdftotext','-layout',str(path),'-'],capture_output=True,timeout=25,check=True)
    text=proc.stdout.decode('utf-8',errors='strict')
    pages=text.split('\f')
    require(1<=len(pages)<=500 and '\ufffd' not in text,'PDF_TEXT_INVALID')
    return pages
def locate(queue,root,force=False):
    require(queue.get('symbol')=='AKT' and isinstance(queue.get('requests'),list),'SCOPE_REJECTED')
    request=any(isinstance(q,dict) and q.get('field')=='eps' and q.get('routing')=='INDEPENDENT_OFFICIAL_VERIFICATION_REQUIRED' for q in queue['requests'])
    status={'status':'NOT_REQUIRED_NO_EPS_CANDIDATE','attempted':0,'opened':0,'database_writes':0}
    if not(force or request): return queue,status
    try:
        date=day_value(queue.get('official_close_date'))
        url=archive_locator(root,date)
        status['attempted']=1
        pdf=download(url,official_url(date));status['opened']=1
        pages=extract_pages(pdf);first=pages[0];check_bulletin(first,date)
        matches=[]
        for i,page in enumerate(pages):
            if re.search(r'\b'+ISIN+r'\b',page) and re.search(r'marche principal\s*[-–—]?\s*actions',norm(page)):
                shares,excerpt=parse_capital_table(first,page,date,date,date)
                matches.append((i+1,shares))
        require(len(matches)==1,'CAPITAL_PAGE_MISSING_OR_AMBIGUOUS')
        page,shares=matches[0];sha=hashlib.sha256(pdf).hexdigest()
        source={'symbol':'AKT','session_date':date.isoformat(),'source_url':url,'source_sha256':sha,'source_page':page}
        queue={**queue,'capital_source':source,'capital_source_status':'OFFICIAL_CAPITAL_LOCATOR_READY'}
        status.update(status='OFFICIAL_PDF_CAPITAL_LOCATOR_READY',share_count=shares,source_page=page,source_sha256=sha,session_date=date.isoformat())
    except HTTPError as e:
        status.update(status='BLOCKED_OFFICIAL_CAPITAL_HTTP',http_status=e.code)
    except (Blocked,OSError,ValueError,UnicodeError,subprocess.SubprocessError) as e:
        status.update(status='BLOCKED_CAPITAL_LOCATOR',reason=str(e)[:100] if isinstance(e,Blocked) else type(e).__name__)
    return queue,status
def self_test():
    d=dt.date(2026,12,31)
    page=('Séance du 31/12/2026\nBulletin de la cote N° 244\nBourse de Casablanca\nMARCHE PRINCIPAL - ACTIONS\n'
          +' Capital en     Val. Nom.   Secteur     Code ISIN     Désignation\n'
          +' titres\n'
          +' 12 345 678     10          SAN        C     MA0000012585  AKDITAL    1000\n')
    assert parse_capital_table(page,page,d,d,d)[0]==12345678
    n=1
    for bad in [page.replace('31/12/2026','30/12/2026'),page.replace('MARCHE PRINCIPAL - ACTIONS','MARCHE PRINCIPAL - DROITS'),page.replace('Capital en','Quantité'),page.replace('MA0000012585','MA0000012586'),page.replace(' AKDITAL',' AUTRE'),page+page, page.replace('12 345 678','12,5'),page.replace(' SAN ',' BAN '),page.replace('Bourse de Casablanca','Autre source'),page.replace('Val. Nom.','Volume')]:
        try: parse_capital_table(bad,bad,d,d,d)
        except Blocked: n+=1
        else: raise AssertionError('Unexpected synthetic acceptance')
    q={'symbol':'AKT','requests':[],'official_close_date':d.isoformat()}
    assert locate(q,Path('.'))[1]['status']=='NOT_REQUIRED_NO_EPS_CANDIDATE';n+=1
    return {'status':'PASS','synthetic_tests':n,'database_writes':0}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--self-test',action='store_true');p.add_argument('--queue',type=Path);p.add_argument('--archive',type=Path,default=Path('.'));p.add_argument('--force-probe',action='store_true')
    args=p.parse_args()
    if args.self_test:print(json.dumps(self_test()))
    elif args.queue:
        q,status=locate(json.loads(args.queue.read_text()),args.archive,args.force_probe)
        args.queue.write_text(json.dumps(q),encoding='utf-8')
        print(json.dumps(status))
    else:p.error('use --self-test or --queue')
