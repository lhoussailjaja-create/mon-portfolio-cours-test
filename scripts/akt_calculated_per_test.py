#!/usr/bin/env python3
"""AKT-only calculated P/E; official RNPG and dated capitalisation, never a published BPA.
Network reads only during an authenticated scheduled job. Inputs are extracted from
official documents; no production values, no database credentials, no writes.
"""
from __future__ import annotations
import argparse,datetime as dt,hashlib,json,re,ssl,unicodedata
from decimal import Decimal,ROUND_HALF_UP
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request,HTTPRedirectHandler,HTTPSHandler,build_opener
import collecter_finances_j37 as j37
from akt_j115_capital_test import parse_capital_table,Blocked
from akt_market_verify_test import source_url,cols

AMMC='https://www.ammc.ma'
BVC='https://www.casablanca-bourse.com'
CONFIG={
 'annual_eps': {'period':'2025-12-31','market_date':'2026-12-31','publication_date':'2026-04-30',
   'publication_url':AMMC+'/en/node/54638','finance_url':AMMC+'/sites/default/files/Akdital_2025.pdf',
   'market_url':BVC+'/sites/default/files/bulletins/2026-12/fr/BCFR_20261231.pdf'},
 'historical_per': {'period':'2024-12-31','market_date':'2025-12-31','publication_date':'2025-04-30',
   'publication_url':AMMC+'/fr/node/52387','finance_url':AMMC+'/sites/default/files/Akdital_2024_CP_RFA_2024.pdf',
   'market_url':BVC+'/sites/default/files/bulletins/2026-06/fr/BCFR_20251231.pdf'},
}
ROOT=Path(__file__).resolve().parent.parent
class Invalid(ValueError):pass
def require(ok,reason):
 if not ok:raise Invalid(reason)
def norm(s):return unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower().replace('’',"'")
def sha(b):return hashlib.sha256(b).hexdigest()
def day(v):return dt.date.fromisoformat(v)
class NoRedirect(HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):raise Invalid('PUBLICATION_REDIRECT')
class Publication(HTMLParser):
 def __init__(self):super().__init__(convert_charrefs=True);self.links=[];self.text=[]
 def handle_starttag(self,tag,attrs):
  if tag=='a':self.links.append(dict(attrs).get('href',''))
 def handle_data(self,data):self.text.append(data)
def publication_html(url):
 require(url in {v['publication_url'] for v in CONFIG.values()},'PUBLICATION_URL_SCOPE')
 with build_opener(NoRedirect(),HTTPSHandler(context=ssl.create_default_context())).open(Request(url,headers={'User-Agent':'Mon-Portfolio-AKT-TEST/1.0','Accept':'text/html'}),timeout=20) as r:
  require(r.status==200 and r.geturl()==url and r.headers.get_content_type()=='text/html','PUBLICATION_RESPONSE')
  b=r.read(1_500_001)
 require(0<len(b)<=1_500_000,'PUBLICATION_SIZE');return b
def check_publication(b,cfg):
 p=Publication();p.feed(b.decode('utf-8','strict'))
 text=' '.join(norm(x).strip() for x in p.text if x.strip());year=day(cfg['period']).year
 require('akdital' in text and re.search(r'resultats financiers\s+'+str(year)+r'\b',text),'PUBLICATION_ISSUER_YEAR')
 date=day(cfg['publication_date']);fmt=date.strftime('%d/%m/%Y')
 require(re.search(r'\bdate\s*:\s*'+re.escape(fmt)+r'\b',text) is not None,'PUBLICATION_DATE')
 require(cfg['finance_url'] in {urljoin(cfg['publication_url'],u) for u in p.links},'PUBLICATION_PDF_LINK')
 require(day(cfg['period'])<date<=day(cfg['market_date']),'PUBLICATION_AFTER_VALUATION')
 return sha(b)

# A consolidated statement uses two full-year columns in DH. Extract only
# numbers aligned to its exact year-end headings, not nearby social/flow tables.
NUM=re.compile(r'(?<![\w.,])(?:-\s*)?(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:,\d{1,2})?(?![\w.,])')
LABELS={
 'total':re.compile(r"resultat net de l'ensemble consolide\b"),
 'rnpg':re.compile(r"resultat net part (?:du )?groupe\b|resultat de l'exercice\b"),
 'minority':re.compile(r'interets minoritaires\b'),
}
def number(s):return Decimal(re.sub(r'\s','',s).replace(',','.'))
def cells_after(original,offset,headers):
 cells=[x for x in NUM.finditer(original,offset) if x.end()<=headers[1].end()+9]
 chosen=[]
 for d in headers:
  near=[x for x in cells if abs(x.end()-d.end())<=9]
  require(len(near)==1,'FINANCIAL_COLUMN_ALIGNMENT');chosen.append(near[0])
 require(chosen[0]!=chosen[1] and chosen[0].end()<chosen[1].start(),'FINANCIAL_COLUMN_ORDER')
 return [number(x.group()) for x in chosen]
def parse_finance(pages,period):
 require(pages and 'akdital' in norm(pages[0]),'ISSUER_NOT_EXPLICIT')
 year=day(period).year;dates=(f'31/12/{year}',f'31/12/{year-1}');results=[]
 for page_no,page in enumerate(pages,1):
  lines=page.replace('\u00a0',' ').replace('\u202f',' ').replace('’',"'").splitlines()
  for i,line in enumerate(lines):
   n=norm(line)
   loc=re.search(r'compte de resultat consolide',n)
   if not loc:continue
   # The published issuer statements explicitly label the consolidated
   # result table in DH, with the two adjacent annual closing dates.
   for j in range(i,min(i+4,len(lines))):
    if not re.search(r'\b(?:en|montants en)\s+dh(?:s)?\b',norm(' '.join(lines[i:j+1]))):continue
    h=list(re.finditer(r'31/12/20\d{2}',lines[j]));pairs=[]
    for a,b in zip(h,h[1:]):
     if (a.group(),b.group())==dates and a.start()>=loc.start():pairs.append([a,b])
    if len(pairs)!=1:continue
    headers=pairs[0];v={};indexes={}
    for k in range(j+1,min(j+75,len(lines))):
     row=lines[k];nn=norm(row)
     if 'tableau de flux de tresorerie consolide' in nn[loc.start():headers[1].end()] and k>j+1:break
     for key,pattern in LABELS.items():
      ms=[m for m in pattern.finditer(nn) if abs(m.start()-loc.start())<=18]
      if len(ms)!=1:continue
      try:vv=cells_after(row,ms[0].end(),headers)
      except Invalid:continue
      require(key not in v,'DUPLICATE_FINANCIAL_ROW');v[key]=vv;indexes[key]=k
    if set(v)!=set(LABELS):continue
    require(indexes['total']<indexes['rnpg']<indexes['minority'] and indexes['minority']-indexes['total']<=5,'RESULT_ROWS_NOT_ADJACENT')
    # The target annual RNPG must reconcile exactly. The comparative
    # column in the published 2024 report rounds to individual dirhams;
    # permit at most one DH there, never in the target amount.
    require(v['total'][0]==v['rnpg'][0]+v['minority'][0] and abs(v['total'][1]-v['rnpg'][1]-v['minority'][1])<=1,'RNPG_RECONCILIATION')
    require(v['rnpg'][0]>0,'NONPOSITIVE_RNPG')
    results.append({'finance_page':page_no,'rnpg_mad':str(v['rnpg'][0]),'consolidated_net_mad':str(v['total'][0]),'minority_mad':str(v['minority'][0]),'prior_rnpg_mad':str(v['rnpg'][1]),'prior_total_mad':str(v['total'][1]),'prior_minority_mad':str(v['minority'][1])})
 require(len(results)==1,'UNIQUE_CONSOLIDATED_RESULT_TABLE');return results[0]

def parse_market(pages,cfg):
 d=day(cfg['market_date']);period=day(cfg['period']);rows=[]
 require(pages,'NO_BULLETIN_PAGES')
 for i,text in enumerate(pages,1):
  if not re.search(r'\bMA0000012585\b',text):continue
  try:shares,_=parse_capital_table(pages[0],text,d,period,d)
  except Blocked:continue
  if not re.search(r'\b(?:ouv(?:erture)?|ouverture)\b',norm(text)) or not re.search(r'\bclot(?:ure)?\b',norm(text)):continue
  matches=[re.search(r'\bMA0000012585\s+(.+)',l) for l in text.splitlines()]
  matches=[m for m in matches if m is not None];require(len(matches)==1,'ISIN_UNIQUE')
  cs=cols(matches[0][1]);require(len(cs)>=6 and cs[0].upper()=='AKDITAL' and cs[5]=='T','WRONG_MARKET_ROW')
  require(all(re.fullmatch(r'\d+(?: \d{3})*(?:,\d{1,2})?',x) for x in cs[1:5]),'MARKET_NUMERIC')
  o,c,h,l=map(number,cs[1:5]);require(l>0 and l<=min(o,c)<=max(o,c)<=h,'MARKET_OHLC')
  rows.append({'share_count':shares,'close_mad':str(c),'market_page':i})
 require(len(rows)==1,'UNIQUE_CAPITAL_AND_CLOSE');return rows[0]
def verify(indicator,market_bytes=None,market_url=None,getter=j37.get,html_getter=publication_html,parser=j37.pdf_pages):
 cfg=CONFIG[indicator];url=market_url or cfg['market_url'];d=day(cfg['market_date'])
 require(url==cfg['market_url'] and source_url(url,d,'bulletin'),'EXACT_MARKET_URL')
 pub=check_publication(html_getter(cfg['publication_url']),cfg)
 fin=getter(cfg['finance_url'],4_000_000,True);market=market_bytes if market_bytes is not None else getter(url,15_000_000,True)
 f=parse_finance(parser(fin),cfg['period']);m=parse_market(parser(market),cfg)
 require(sha(fin)!=sha(market),'DUPLICATE_DOCUMENT')
 cap=Decimal(m['close_mad'])*m['share_count'];per=(cap/Decimal(f['rnpg_mad'])).quantize(Decimal('.000001'),rounding=ROUND_HALF_UP)
 return {'status':'CALCULATED_PER_PENDING_SERVER','symbol':'AKT','indicator':indicator,'basis':'CAPITALISATION_DIVIDED_BY_RNPG','published_eps':False,
         'period_end':cfg['period'],'market_date':cfg['market_date'],'published_on':cfg['publication_date'],'publication_url':cfg['publication_url'],'publication_sha256':pub,
         'finance_url':cfg['finance_url'],'finance_sha256':sha(fin),'market_url':url,'market_sha256':sha(market),**f,**m,'market_cap_mad':str(cap),'per':str(per)}
def collect(indicator):
 attempted=0
 def get(url,*args):
  nonlocal attempted
  attempted+=1;return j37.get(url,*args)
 try:return {'status':'CALCULATED_PER_PENDING_SERVER','witness':verify(indicator,getter=get),'attempted':attempted}
 except Exception as e:return {'status':'CALCULATION_SOURCE_UNAVAILABLE','reason':str(e)[:140] if isinstance(e,Invalid) else type(e).__name__,'attempted':attempted}
def test():
 c=CONFIG['annual_eps'];html=f'<h1>Akdital - Résultats financiers 2025 et CP RFA 2025</h1><div>Date: 30/04/2026</div><a href="{c["finance_url"]}">PDF</a>'.encode()
 assert len(check_publication(html,c))==64
 def sample(year,vals):
  line=lambda label,a,b:f'{label:65s}{a:>18s}{b:>18s}'
  return '\n'.join(['AKDITAL','Rapport financier annuel',line('COMPTE DE RÉSULTAT CONSOLIDÉ (Montants en dhs)',f'31/12/{year}',f'31/12/{year-1}'),line("Résultat net de l’ensemble consolidé",vals[0],vals[1]),line("Résultat de l’exercice",vals[2],vals[3]),line('Intérêts minoritaires',vals[4],vals[5])])
 a=sample(2025,['494 331 591','347 553 992','443 680 156','314 609 432','50 651 435','32 944 560'])
 b=sample(2024,['347 553 992','197 793 116','314 609 432','174 686 517','32 944 560','23 106 598'])
 assert parse_finance([a],c['period'])['rnpg_mad']=='443680156'
 assert parse_finance([b],CONFIG['historical_per']['period'])['rnpg_mad']=='314609432'
 for bad in [a.replace('443 680 156','443 680 155'),a.replace('CONSOLIDÉ','SOCIAL'),a.replace('Montants en dhs','Montants en MDH'),a.replace('31/12/2025','30/06/2025')]:
  try:parse_finance([bad],c['period']);raise AssertionError('BAD_FINANCE_ACCEPTED')
  except Invalid:pass
 for bad in [html.replace(b'30/04/2026',b'30/04/2027'),html.replace(b'Akdital_2025.pdf',b'Other_2025.pdf')]:
  try:check_publication(bad,c);raise AssertionError('BAD_PUBLICATION_ACCEPTED')
  except Invalid:pass
 def market_fixture(date,price,opening,high,low):
  return ('Séance du '+day(date).strftime('%d/%m/%Y')+'\nBulletin de la cote N° 244\nBourse de Casablanca\nMARCHE PRINCIPAL - ACTIONS\n'
     +' Capital en     Val. Nom.   Secteur     Code ISIN     Désignation   Ouverture   Clôture   Haut   Bas\n titres\n'
     +f' 14 159 207     10          SAN        C     MA0000012585  AKDITAL  {opening}  {price}  {high}  {low}  T')
 mc=market_fixture(c['market_date'],'1 000,00','989,00','1 000,00','987,50')
 mh=market_fixture(CONFIG['historical_per']['market_date'],'1 180,00','1 172,00','1 185,00','1 170,00')
 assert parse_market([mc],c)=={'share_count':14159207,'close_mad':'1000.00','market_page':1}
 assert parse_market([mh],CONFIG['historical_per'])['close_mad']=='1180.00'
 for bad in [mc.replace('Capital en','Quantité'),mc.replace('AKDITAL','AUTRE'),mc.replace('31/12/2026','30/12/2026'),mc.replace('SAN','BAN')]:
  try:parse_market([bad],c);raise AssertionError('BAD_MARKET_ACCEPTED')
  except Invalid:pass
 def get_fixture(url,*_):return b'finance-fixture' if url==c['finance_url'] else b'market-fixture'
 result=verify('annual_eps',getter=get_fixture,html_getter=lambda _:html,parser=lambda buf:[a] if buf==b'finance-fixture' else [mc])
 assert result['per']=='31.913095' and result['published_eps'] is False
 print('PASS official statement layout fixture 2024/2025, exact periods, reconciliation, units, publication, no official BPA or writes')
def main():
 p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');p.add_argument('--indicator',choices=list(CONFIG));a=p.parse_args()
 if a.test:return test()
 require(a.indicator=='annual_eps','CLI_ANNUAL_ROUTE_ONLY')
 v=collect(a.indicator);out={'scope':'AKT_TEST_ONLY','indicator':a.indicator,'checked_at':dt.datetime.now(dt.timezone.utc).isoformat(),'calculated_per':v}
 (ROOT/'akt-calculated-per-test.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
 print('AKT_CALCULATED_PER='+v['status'])
if __name__=='__main__':main()
