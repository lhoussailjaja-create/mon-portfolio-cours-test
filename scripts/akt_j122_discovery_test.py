#!/usr/bin/env python3
"""AKT TEST only: search two official issuer indexes for new PDF candidates.
Never launch J37's general scanner, never admit evidence, never write Supabase.
The shared archive is updated only for genuinely new, readable, AKT candidate documents.
"""
import datetime as dt
import hashlib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, unquote
from urllib.request import Request, HTTPRedirectHandler, HTTPSHandler, build_opener
import ssl

# Pin the original extraction code; do not run its general multi-issuer job.
HERE=Path(__file__).resolve().parent
J37=HERE/'collecter_finances_j37.py'
if hashlib.sha256(J37.read_bytes()).hexdigest()!='dbe27cc3addf1741f87420ab607797d1c8f22fa282fb33a2ba8fafbd26fec2ec':raise RuntimeError('J37_CODE_MISMATCH')
import collecter_finances_j37 as j37
ROOT=HERE.parent
ARCHIVE=ROOT/'finance-pdf-j37-test.json'
STATUS=ROOT/'akt-j122-j37-status-test.json'
INDEXES=(
 'https://www.ammc.ma/fr/espace-emetteurs/liste-des-emetteurs/46446?page=0&qt-qt_emetteurs=caracteristiques',
 'https://www.casablanca-bourse.com/fr/live-market/emetteurs/AKT',
)
# The preceding manual research already exhausted these PDFs; do not repeat it.
EXHAUSTED={
 'https://www.ammc.ma/sites/default/files/Akdital_RFA_2025.pdf',
 'https://www.ammc.ma/sites/default/files/CP_Akdital_2025_0.pdf',
}
MAX_PDFS=2
MAX_INDEX=3_000_000
MAX_ATTEMPTS=60
TARGET_FIELDS={'annual_eps':{'eps'},'liquidity_general':{'current_assets','current_liabilities'}}
def utc():return dt.datetime.now(dt.timezone.utc).isoformat()
def allowed_index(u):
 x=urlsplit(u)
 return (x.scheme=='https' and not x.username and not x.password and not x.fragment and (x.netloc,x.path) in {(urlsplit(i).netloc,urlsplit(i).path) for i in INDEXES})
class IndexRedirect(HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  if not allowed_index(newurl):raise ValueError('INDEX_REDIRECT_REJECTED')
  return super().redirect_request(req,fp,code,msg,headers,newurl)
def fetch_index(url):
 if not allowed_index(url):raise ValueError('INDEX_NOT_ALLOWED')
 # No cookies, no tokens, no cross-domain redirects.
 opener=build_opener(IndexRedirect(),HTTPSHandler(context=ssl.create_default_context()))
 with opener.open(Request(url,headers={'User-Agent':'Mon-Portfolio-AKT-TEST/1.0','Accept':'text/html'}),timeout=20) as r:
  if not allowed_index(r.geturl()) or r.headers.get_content_type()!='text/html':raise ValueError('INVALID_INDEX_RESPONSE')
  b=r.read(MAX_INDEX+1)
  if len(b)>MAX_INDEX:raise ValueError('INDEX_TOO_LARGE')
  return b.decode('utf-8','replace')
class Links(HTMLParser):
 def __init__(self):super().__init__(convert_charrefs=True);self.current=None;self.links=[]
 def handle_starttag(self,tag,attrs):
  if tag=='a':self.current=[dict(attrs).get('href',''),'']
 def handle_data(self,data):
  if self.current and len(self.current[1])<400:self.current[1]+=data[:400]
 def handle_endtag(self,tag):
  if tag=='a' and self.current:self.links.append(self.current);self.current=None
def discover(url,body):
 p=Links();p.feed(body);out={};issuer_links=0
 for href,caption in p.links:
  if not href:continue
  try:
   link=urljoin(url,href);x=urlsplit(link)
   if x.fragment or x.query or x.username or x.password or not j37.official(link):continue
   name=unquote(x.path.rsplit('/',1)[-1]);n=j37.norm(name+' '+caption)
   # Refuse peer titles, unrelated links, and documents not explicitly identified as AKDITAL.
   if not re.search(r'\bakdital\b',j37.norm(name).replace('_',' ').replace('-',' ')):continue
   issuer_links+=1
   if re.search(r'\b(cp|avis|ago|trimestre|dividende)\b',n.replace('_',' ').replace('-',' ')):continue
   if not re.search(r'\b(rfa|rfs|rfs s1|rfa annuel|rapport|comptes|etats financiers|[ssta]1 26|20(?:24|25|26))\b',n.replace('_',' ').replace('-',' ')):continue
   if not re.search(r'(rfa|rfs|rapport|comptes|etats|2024|2025|2026|s1[_ -]?26)',j37.norm(name+' '+caption)):continue
   # Title is a discovery hint, no claim that the file is consolidated or annual.
   out[link]={'symbol':'AKT','url':link,'title':'AKDITAL - rapport financier (candidat découvert)','published_on':''}
  except ValueError:continue
 return list(out.values()),issuer_links
def target_priority(d,indicator):
 n=j37.norm(unquote(d['url'])).replace('_',' ').replace('-',' ')
 if indicator=='annual_eps':return 0 if re.search(r'\b(?:rfa|annuel)\b',n) and re.search(r'\b2025\b',n) else 1
 return 0 if re.search(r'\b(?:rfs|semestriel|s1)\b',n) and re.search(r'\b(?:2026|26)\b',n) else 1

def publication_hint(first_page):
 # A date inferred from the filename, period end, or download time is NOT publication evidence.
 n=j37.norm(first_page)
 months='janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre'.split()
 ds=set()
 for m in re.finditer(r'(?:publie le|date de publication)\s*[:\-]?\s*(\d{1,2})\s*(?:[/-]\s*(\d{1,2})\s*[/-]\s*|\s+('+'|'.join(months)+r')\s+)(20\d{2})(?!\d)',n):
  try:
   d=dt.date(int(m[4]),int(m[2]) if m[2] else months.index(m[3])+1,int(m[1]))
   if d<=dt.date.today():ds.add(d.isoformat())
  except ValueError:continue
 return next(iter(ds)) if len(ds)==1 else ''

def scan_pdf(d,known_hashes,indicator):
 if d.get('symbol')!='AKT' or not j37.official(d['url']):raise ValueError('NON_AKT_TARGET')
 b=j37.get(d['url'],30_000_000,True);sha=hashlib.sha256(b).hexdigest()
 if sha in known_hashes:return None,{'outcome':'DUPLICATE_DOCUMENT','sha256':sha}
 pages=j37.pdf_pages(b)
 if not pages or not any(p.strip() for p in pages):return None,{'outcome':'NO_READABLE_TEXT','sha256':sha}
 candidates=j37.akt_j93_pages(d,pages)
 # Functional/social tracks cannot make a receipt. Don't republish those checks.
 relevant=[x for x in candidates if x.get('field') in TARGET_FIELDS[indicator] and x.get('scope_hint')=='consolidated' and x.get('status')=='candidate_only']
 if not relevant:return None,{'outcome':'NO_NEW_ELIGIBLE_HINT','sha256':sha}
 doc={**d,'published_on':publication_hint(pages[0]),'sha256':sha,'status':'read','page_count':len(pages),'candidates':[],'matched':[],'verified_facts':[],'parser_revision':40,'akt_j93_scan_revision':1,'akt_j93_documentary':candidates}
 return doc,{'outcome':'CANDIDATES_ONLY','sha256':sha,'hints':len(relevant)}
def execute(archive,previous,fetcher=fetch_index,scanner=scan_pdf,indicator='liquidity_general'):
 if indicator not in TARGET_FIELDS:raise ValueError('UNKNOWN_INDICATOR')
 if archive.get('schema')!=1 or archive.get('scope')!='TEST_PUBLIC_PDF_AUDIT' or not isinstance(archive.get('documents'),list) or not archive.get('run'):raise ValueError('ARCHIVE_INVALID')
 original=list(archive['documents'])
 existing={d['url'] for d in original}
 known_hashes={d.get('sha256') for d in original if d.get('symbol')=='AKT' and d.get('sha256')}
 prev=previous.get('attempts',[]) if previous.get('scope')=='AKT_TEST_ONLY' else []
 if not isinstance(prev,list) or len(prev)>MAX_ATTEMPTS:raise ValueError('ATTEMPT_HISTORY_INVALID')
 # A URL is attempted once for this bounded test; no exhausted replays.
 attempted={a['url'] for a in prev if isinstance(a,dict) and a.get('url') and a.get('indicator') in (None,indicator)}
 known_hashes.update(a.get('sha256') for a in prev if isinstance(a,dict) and a.get('sha256') and a.get('indicator') in (None,indicator))
 sources=[];targets={}
 for src in INDEXES:
  try:
   found,count=discover(src,fetcher(src));sources.append({'url':src,'outcome':'INDEX_READ' if count else 'NO_AKT_PDF_LINKS','akt_links':count,'eligible_urls':len(found)})
   for d in found:
    if d['url'] not in existing|attempted|EXHAUSTED:targets[d['url']]=d
  except HTTPError as e:sources.append({'url':src,'outcome':'INDEX_HTTP_ERROR','http':e.code})
  except Exception as e:sources.append({'url':src,'outcome':'INDEX_UNAVAILABLE','error':type(e).__name__})
 additions=[];new_attempts=[]
 n=min(MAX_PDFS,MAX_ATTEMPTS-len(prev),180-len(original))
 for d in sorted(targets.values(),key=lambda x:target_priority(x,indicator))[:max(0,n)]:
  try:doc,info=scanner(d,known_hashes,indicator)
  except Exception as e:doc,info=None,{'outcome':'PDF_UNAVAILABLE','error':type(e).__name__}
  info={**info,'url':d['url'],'indicator':indicator,'attempted_at':utc()};new_attempts.append(info)
  if info.get('sha256'):known_hashes.add(info['sha256'])
  if doc:
   if doc['symbol']!='AKT' or doc['url']!=d['url'] or doc['verified_facts'] or doc['matched']:raise ValueError('SCOPE_BREACH')
   additions.append(doc)
 checked=utc()
 if additions:
  updated={**archive,'checked_at':checked,'documents':original+additions,'akt_j122_targeted_audit':{'checked_at':checked,'scope':'AKT_TEST_ONLY','candidate_documents':len(additions),'broad_run_preserved':True}}
  assert [d for d in updated['documents'] if d['symbol']!='AKT']==[d for d in original if d['symbol']!='AKT']
 else:updated=archive
 status={'schema':1,'scope':'AKT_TEST_ONLY','indicator':indicator,'checked_at':checked,'sources':sources,'new_urls':len(targets),'attempted_today':len(new_attempts),'candidate_documents':len(additions),'archive_updated':bool(additions),'attempts':prev+new_attempts,'proof_admissions':0,'outcome':'CANDIDATES_PUBLISHED_FOR_REVIEW' if additions else 'NO_NEW_CANDIDATE' if any(x['outcome']=='INDEX_READ' for x in sources) else 'DISCOVERY_UNAVAILABLE'}
 return updated,status
def main():
 import argparse
 parser=argparse.ArgumentParser();parser.add_argument('--indicator',required=True,choices=sorted(TARGET_FIELDS));args=parser.parse_args()
 archive=json.loads(ARCHIVE.read_text());previous=json.loads(STATUS.read_text()) if STATUS.exists() else {}
 updated,status=execute(archive,previous,indicator=args.indicator)
 if status['archive_updated']:ARCHIVE.write_text(json.dumps(updated,ensure_ascii=False,indent=2)+'\n')
 STATUS.write_text(json.dumps(status,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps({k:v for k,v in status.items() if k!='attempts'},ensure_ascii=False))
def test():
 source=INDEXES[0]
 assert publication_hint('Publié le 02/01/2026')=='2026-01-02'
 assert publication_hint('Date de publication : 2 janvier 2026')=='2026-01-02'
 assert publication_hint('Clôture 31/12/2025')==''
 assert publication_hint('Publié le 01/01/2026\nPublié le 02/01/2026'.replace('\n','\\n'))==''
 p='/sites/default/files/Akdital_RFS_S1_26_0.pdf'
 b=f'<a href="{p}">Rapport financier</a><a href="/sites/default/files/BCP_RFA_2025.pdf">BCP</a><a href="https://evil.invalid/sites/default/files/Akdital_RFA_2026.pdf">Fake</a><a href="/sites/default/files/CP_Akdital_T3_26.pdf">Indicateurs</a>'
 docs,count=discover(source,b);assert len(docs)==1 and count==2
 old={'schema':1,'scope':'TEST_PUBLIC_PDF_AUDIT','checked_at':'2027-01-01T23:43:27+00:00','run':{'read':1},'documents':[{'symbol':'BCP','url':'https://www.ammc.ma/sites/default/files/BCP.pdf','sha256':'x'}]}
 calls=[]
 def scan(d,h,indicator):
  assert indicator=='liquidity_general'
  calls.append(d['url']);return {**d,'candidates':[],'status':'read','matched':[],'verified_facts':[],'sha256':'a'*64,'page_count':2,'akt_j93_documentary':[]},{'outcome':'CANDIDATES_ONLY','sha256':'a'*64}
 up,st=execute(old,{},lambda u:b if u==source else '<html></html>',scan)
 assert len(calls)==1 and up['documents'][0]==old['documents'][0] and up['run']==old['run'] and up['documents'][1]['symbol']=='AKT' and st['proof_admissions']==0
 up2,st2=execute(up,st,lambda u:b if u==source else '<html></html>',scan);assert up2==up and len(calls)==1 and not st2['archive_updated']
 same,st3=execute(old,{},lambda u:b if u==source else '<html></html>',lambda d,h,indicator:(None,{'outcome':'DUPLICATE_DOCUMENT'}));assert same==old and not st3['archive_updated']
 def fail(u):raise TimeoutError()
 same,st4=execute(old,{},fail,scan);assert same==old and st4['outcome']=='DISCOVERY_UNAVAILABLE'
 # One indicator per cycle. A URL already examined for liquidity is not a replay
 # if the separate BPA request needs it; a prior same-target failure stays excluded.
 def no_hint(d,h,target):return None,{'outcome':'NO_NEW_ELIGIBLE_HINT','sha256':'c'*64}
 _,one=execute(old,{},lambda u:b if u==source else '<html></html>',no_hint,'liquidity_general')
 assert one['indicator']=='liquidity_general' and one['attempted_today']==1
 _,two=execute(old,one,lambda u:b if u==source else '<html></html>',no_hint,'annual_eps')
 assert two['indicator']=='annual_eps' and two['attempted_today']==1
 _,three=execute(old,two,lambda u:b if u==source else '<html></html>',no_hint,'liquidity_general')
 assert three['attempted_today']==0
 print('PASS J122 one target per cycle, target-scoped history, scope, URL filtering, idempotence, no false refresh, no admissions')
if __name__=='__main__':test() if sys.argv[1:]==['--test'] else main()
