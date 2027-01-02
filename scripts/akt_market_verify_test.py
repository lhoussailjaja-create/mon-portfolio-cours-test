#!/usr/bin/env python3
"""AKDITAL TEST: independent dual-publication verification for daily market bars.
No manual values, no other issuers, no database credentials or writes.
A candidate reaches the server gate only after exact issuer/session/market/price/quantity/amount checks.
"""
from __future__ import annotations
import datetime as dt, hashlib, re, ssl
from decimal import Decimal
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit,unquote
from urllib.request import Request,HTTPRedirectHandler,HTTPSHandler,build_opener
import collecter_finances_j37 as j37

BVC='https://www.casablanca-bourse.com'
SUMMARY_INDEX=BVC+'/market-data/editions-statistiques'
AMOUNT=r'\d+(?: \d{3})*(?:,\d{1,2})?'
MONTHS='janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre'.split()
class Invalid(ValueError):pass
def require(ok,reason):
    if not ok:raise Invalid(reason)
def num(s):
    require(re.fullmatch(AMOUNT,s) is not None,'NUMBER_FORMAT')
    return Decimal(s.replace(' ','').replace(',','.'))
def cols(line):return re.split(r'[ \t]{2,}|\t',line.replace('\xa0',' ').replace('\u202f',' ').strip())
def norm(s):return re.sub(r'[^A-Z0-9]+',' ',j37.norm(s).upper()).strip()
def exact_date(text,date,summary=False):
    n=j37.norm(text)
    if summary:
        variants=(date.strftime('%d/%m/%Y'),f'{date.day} {MONTHS[date.month-1]} {date.year}',f'{date.day:02d} {MONTHS[date.month-1]} {date.year}')
        return 'bourse de casablanca' in n and re.search(r'resume\s+(?:de\s+)?seance',n) and any(re.search(r'(?<!\d)'+re.escape(v)+r'(?!\d)',n) for v in variants)
    return re.search(r'seance\s+du\s+'+re.escape(date.strftime('%d/%m/%Y')),n) is not None
def source_url(url,date,kind):
    try:
        x=urlsplit(url)
        if x.scheme!='https' or x.hostname not in ('www.casablanca-bourse.com','casablanca-bourse.com') or x.username or x.password or x.port not in (None,443) or x.query or x.fragment:return False
        path=unquote(x.path)
        if kind=='bulletin':return re.fullmatch(r'/sites/default/files/(?:bulletins/\d{4}-\d{2}/fr/|bulletins_de_la_cote/\d{4}-\d{2}/)bcfr_'+date.strftime('%Y%m%d')+r'\.pdf',path,re.I) is not None
        return re.fullmatch(r'/sites/default/files/editionstatistique/\d{4}-\d{2}/(?:fr/|en/)?resume_seance_'+date.strftime('%Y%m%d')+r'\.pdf',path,re.I) is not None
    except (ValueError,TypeError):return False
def parse_bulletin(pages,date):
    require(any(exact_date(p,date) for p in pages[:3]),'BULLETIN_SESSION_DATE')
    aks=[];indices={'MASI':[],'MASI SANTE':[]}
    for i,p in enumerate(pages,1):
        in_equities='MARCHE PRINCIPAL ACTIONS' in norm(p)
        for line in p.splitlines():
            m=re.search(r'\bMA0000012585[ \t]+(\S.*)',line)
            if m and in_equities:
                cs=cols(m[1])
                if len(cs)>=6 and cs[0].upper()=='AKDITAL' and cs[5]=='T' and all(re.fullmatch(AMOUNT,x) for x in cs[1:5]):
                    require(re.search(r'\bSAN\s+[CF]\b',line[:m.start()]) is not None,'SECTOR_SAN_REQUIRED')
                    o,c,h,l=map(num,cs[1:5]);require(l>0 and l<=min(o,c)<=max(o,c)<=h,'OHLC_INCONSISTENT')
                    aks.append((i,o,h,l,c))
            cs=cols(line)
            if len(cs)>=4 and norm(cs[0]) in indices and re.fullmatch(AMOUNT,cs[1]) and '%' in cs[2] and '%' in cs[3]:
                indices[norm(cs[0])].append((i,num(cs[1])))
    require(len(aks)==1 and all(len(v)==1 for v in indices.values()),'UNIQUE_AKT_MASI_SAN_ROWS')
    rowpage,o,h,l,c=aks[0]
    masipage,masi=indices['MASI'][0];sectorpage,sector=indices['MASI SANTE'][0]
    require(masi>0 and sector>0,'INDEX_NONPOSITIVE')
    # As in J132, read exclusively the central cash equity transaction section.
    central=False;actions=False;seen_header=False;trades=[];pages_used=set()
    stops={'TRANSFERTS','TOTAL GENERAL','OFFRES PUBLIQUES','INTRODUCTIONS','OPERATIONS SUR TITRES','APPORTS','AUGMENTATION DE CAPITAL EN NUMERAIRE'}
    noncash={'OBLIGATIONS','DROITS','DROITS DE SOUSCRIPTION','DROITS D ATTRIBUTION','OPCVM','ETF','CERTIFICATS','BONS'}
    for i,p in enumerate(pages,1):
        if 'PHYSIONOMIE DES TRANSACTIONS' not in norm(p):continue
        for line in p.splitlines():
            cs=cols(line)
            if not cs:continue
            label=norm(cs[0])
            if label=='MARCHE CENTRAL':central=True;actions=False;seen_header=True;continue
            if (label.startswith('MARCHE') and label!='MARCHE CENTRAL') or label in stops:central=actions=False;continue
            if central and label=='ACTIONS' and len(cs)>=4:actions=True;continue
            if label in noncash:actions=False;continue
            if not actions or label!='AKDITAL':continue
            require(len(cs)==5 and all(re.fullmatch(AMOUNT,x) for x in cs[1:]),'AKT_TRADE_ROW_FORMAT')
            pr,qty,amount,contracts=map(num,cs[1:])
            require(pr>0 and qty>0 and qty==qty.to_integral_value() and contracts>0 and contracts==contracts.to_integral_value() and pr*qty==amount,'AKT_TRADE_ROW_ARITHMETIC')
            trades.append((pr,qty,amount));pages_used.add(i)
    require(seen_header and trades and len({p for p,_,_ in trades})==len(trades),'UNIQUE_CENTRAL_AKT_TRADES')
    prices={p for p,_,_ in trades}
    require(min(prices)==l and max(prices)==h and o in prices and c in prices,'OHLC_TRADE_EXTREMA_OR_OPEN_CLOSE')
    qty=sum(q for _,q,_ in trades);amount=sum(v for _,_,v in trades)
    return {'symbol':'AKT','isin':'MA0000012585','session_date':date.isoformat(),'open':str(o),'high':str(h),'low':str(l),'close':str(c),
            'volume':int(qty),'amount_mad':str(amount),'masi':str(masi),'sector_close':str(sector),'source_page':rowpage,'masi_page':masipage,
            'sector_page':sectorpage,'trade_pages':sorted(pages_used)}
def parse_summary(pages,date):
    require(any(exact_date(p,date,True) for p in pages[:2]),'SUMMARY_SESSION_DATE')
    rows=[];masis=[]
    for i,p in enumerate(pages,1):
        n=norm(p)
        # Explicit central equity variation table, not block market or derivative contracts.
        central=('LISTE DES VARIATIONS' in n and 'MARCHE CENTRAL' in n and 'ACTIONS' in n and 'COURS DE CLOTURE' in n and 'QUANTITE' in n)
        for line in p.splitlines():
            cs=cols(line)
            if central and len(cs)==6 and norm(cs[0])=='AKDITAL':
                require(all(re.fullmatch(AMOUNT,cs[j]) for j in (1,2,4,5)) and '%' in cs[3],'SUMMARY_ROW_FORMAT')
                c,amount,qty=map(num,(cs[2],cs[4],cs[5]));require(qty>0 and qty==qty.to_integral_value(),'SUMMARY_QTY')
                rows.append((i,c,amount,qty))
            if 'INDICES MASI' in n and len(cs)>=2 and norm(cs[0])=='VALEUR' and re.fullmatch(AMOUNT,cs[1]):
                masis.append((i,num(cs[1])))
    require(len(rows)==len(masis)==1,'SUMMARY_UNIQUE_AKT_MASI_ROWS')
    i,c,amount,qty=rows[0];mi,masi=masis[0]
    return {'summary_page':i,'summary_masi_page':mi,'summary_close':str(c),'summary_volume':int(qty),'summary_amount_mad':str(amount),'summary_masi':str(masi)}
def reconcile(primary,secondary):
    require(Decimal(primary['close'])==Decimal(secondary['summary_close']) and primary['volume']==secondary['summary_volume']
        and Decimal(primary['amount_mad'])==Decimal(secondary['summary_amount_mad']) and Decimal(primary['masi'])==Decimal(secondary['summary_masi']),'INDEPENDENT_SUMMARY_MISMATCH')
    return {**primary,**secondary,'status':'DUAL_SOURCE_VERIFIED_PENDING_SERVER'}
class Links(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':self.links.append(dict(attrs).get('href',''))
def catalogue_links(url,body):
    p=Links();p.feed(body);out={}
    for href in p.links:
        try:
            link=urljoin(url,href);base=urlsplit(link).path.rsplit('/',1)[-1]
            m=re.fullmatch(r'resume_seance_(\d{8})\.pdf',unquote(base),re.I)
            if not m:continue
            date=dt.datetime.strptime(m[1],'%Y%m%d').date()
            if source_url(link,date,'summary'):out.setdefault(date,[]).append(link)
        except (ValueError,TypeError):continue
    return {d:sorted(set(v)) for d,v in out.items()}
def valid_index(u):
    try:
        p=urlsplit(u)
        return p.scheme=='https' and p.hostname in ('www.casablanca-bourse.com','casablanca-bourse.com') and not p.username and not p.password and not p.fragment and p.port in (None,443) and p.path=='/market-data/editions-statistiques' and re.fullmatch(r'page=(?:0|[1-9]\d{0,2})',p.query) is not None
    except ValueError:return False
class Redirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        require(valid_index(newurl),'SUMMARY_INDEX_REDIRECT_SCOPE')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def fetch_summary_index(u):
    require(valid_index(u),'SUMMARY_INDEX_SCOPE')
    ctx=ssl.create_default_context()
    der=ssl.PEM_cert_to_DER_cert(j37.BOURSE_INTERMEDIATE_PEM.strip())
    require(hashlib.sha256(der).hexdigest()==j37.BOURSE_INTERMEDIATE_SHA256,'TLS_PIN')
    if hasattr(ssl,'VERIFY_X509_PARTIAL_CHAIN'):ctx.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    ctx.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(der))
    with build_opener(Redirect(),HTTPSHandler(context=ctx)).open(Request(u,headers={'User-Agent':'Mon-Portfolio-AKT-TEST/1.0','Accept':'text/html'}),timeout=20) as r:
        require(valid_index(r.geturl()) and r.headers.get_content_type()=='text/html','SUMMARY_INDEX_RESPONSE')
        b=r.read(3_000_001)
    require(len(b)<=3_000_000,'SUMMARY_INDEX_LIMIT')
    return b.decode('utf-8','replace')
def locate_summary(date,fetcher=fetch_summary_index):
    # Catalogue page numbers are navigation hints, not synthesized PDF locators.
    pg=max(0,min(250,(dt.date.today()-date).days//14));visited=set()
    for _ in range(3):
        if pg in visited:break
        visited.add(pg);u=SUMMARY_INDEX+'?page='+str(pg)
        links=catalogue_links(u,fetcher(u))
        if date in links:return links[date][0]
        if not links:break
        lo,hi=min(links),max(links)
        if lo>date:pg=min(250,pg+max(1,min(8,(lo-date).days//14)))
        elif hi<date:pg=max(0,pg-max(1,min(8,(date-hi).days//14)))
        else:break
    raise Invalid('SUMMARY_OFFICIAL_LINK_NOT_FOUND')
def verify_pair(primary,url,date,summary_locator=locate_summary,getter=j37.get):
    require(source_url(url,date,'bulletin'),'BULLETIN_URL_SCOPE')
    a=primary;pa=parse_bulletin(j37.pdf_pages(a),date)
    su=summary_locator(date)
    require(source_url(su,date,'summary') and su!=url,'SUMMARY_URL_SCOPE')
    b=getter(su,10_000_000,True);sb=parse_summary(j37.pdf_pages(b),date)
    ah=hashlib.sha256(a).hexdigest();bh=hashlib.sha256(b).hexdigest()
    require(ah!=bh,'SAME_DOCUMENT')
    return {**reconcile(pa,sb),'source_url':url,'source_sha256':ah,'summary_url':su,'summary_sha256':bh}

def test():
    # Fixture normalized from official published table rows of 23 July 2026.
    # It tests the layout parser and independent arithmetic; it is NOT an uploaded receipt.
    date=dt.date(2026,7,23)
    trades=[(1106,80),(1107,4),(1108,12),(1110,14),(1111,36),(1112,228),(1116,10),(1117,19),(1118,1),(1120,322),(1121,80),(1122,56),(1123,3),(1125,72),(1126,50),(1127,18),(1128,52),(1130,126),(1132,3728),(1135,16),(1136,19),(1138,129),(1139,6),(1140,174),(1142,2),(1143,3),(1144,7),(1145,5),(1146,4),(1147,73),(1148,10)]
    fmt=lambda n:f'{n:,}'.replace(',',' ')
    bp=['Séance du 23/07/2026\nMARCHE PRINCIPAL - ACTIONS\n14 159 207  SAN C  MA0000012585  AKDITAL  1 138,00  1 132,00  1 148,00  1 106,00  T',
        'PHYSIONOMIE DES TRANSACTIONS\nMARCHE CENTRAL  553 139  174 123 312,55  2 989\nACTIONS  553 139  174 123 312,55  2 989\n'+'\n'.join(f'AKDITAL  {fmt(p)},00  {fmt(q)}  {fmt(p*q)},00  1' for p,q in trades),
        'MASI  17 667,1  -0,29 %  -6,26 %\nMASI SANTE  3 971,3  0,08 %  -7,35 %']
    sp=['Bourse de Casablanca\nRésumé Séance n°137\njeudi 23 juillet 2026\nIndices  MASI  MASI 20\nValeur  17 667,10  1 305,77',
        'Liste des variations - Marché central - Actions\nActions  Cours de référence  Cours de clôture  Variation  Volume MAD  Quantité\nAKDITAL  1 136,00  1 132,00  -0,35 %  6 054 997,00  5 359']
    pa=parse_bulletin(bp,date);sb=parse_summary(sp,date);v=reconcile(pa,sb);assert v['volume']==5359 and Decimal(v['amount_mad'])==6054997 and v['status']=='DUAL_SOURCE_VERIFIED_PENDING_SERVER'
    for bad in [sp[1].replace('5 359','5 358'),sp[1].replace('1 132,00','1 131,00'),sp[1].replace('6 054 997,00','6 054 996,00')]:
        try:reconcile(pa,parse_summary([sp[0],bad],date));raise AssertionError('Mismatch accepted')
        except Invalid:pass
    for bad in [bp[0].replace('SAN C','BAN C'),bp[0].replace('1 148,00','1 147,00'),bp[0].replace('23/07/2026','22/07/2026')]:
        try:parse_bulletin([bad,*bp[1:]],date);raise AssertionError('Bad bulletin accepted')
        except Invalid:pass
    u='https://casablanca-bourse.com/sites/default/files/editionstatistique/2026-07/en/resume_seance_20260723.pdf'
    assert source_url(u,date,'summary') and not source_url(u,date-dt.timedelta(days=1),'summary')
    h=f'<a href="{u}">Résumé</a><a href="https://evil.invalid/sites/default/files/editionstatistique/2026-07/en/resume_seance_20260723.pdf">Fake</a>'
    assert catalogue_links(SUMMARY_INDEX,h)=={date:[u]}
    assert locate_summary(date,lambda x:h)==u
    print('PASS official-row fixture: AKT quantity, amount, close, MASI, range, date, sector and source-scope mismatch rejection; no writes')
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');args=p.parse_args()
    require(args.test,'TEST_ONLY_CLI');test()
