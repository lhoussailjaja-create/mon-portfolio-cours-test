#!/usr/bin/env python3
"""AKT TEST only: bounded research for one missing indicator.
Find official catalogue links, preserve source hashes and candidate rows.
No official proof admissions or database writes. Peers are AKT comparison inputs only.
"""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, re, ssl
from decimal import Decimal
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, unquote
from urllib.request import Request, HTTPRedirectHandler, HTTPSHandler, build_opener
import collecter_finances_j37 as j37
import akt_market_verify_test as market_verify

HERE=Path(__file__).resolve().parent
if hashlib.sha256((HERE/'collecter_finances_j37.py').read_bytes()).hexdigest()!='dbe27cc3addf1741f87420ab607797d1c8f22fa282fb33a2ba8fafbd26fec2ec':
    raise RuntimeError('J37_CODE_MISMATCH')
ROOT=HERE.parent
STATUS=ROOT/'akt-other-research-test.json'
BVC='https://www.casablanca-bourse.com'
CATALOG=BVC+'/market-data/bulletins-de-la-cote'
# Official published locators, indexed by the session date, not by the
# (sometimes much later) directory publication month. No financial values.
HISTORICAL_LOCATORS={
    dt.date(2025,12,31):(
        BVC+'/sites/default/files/bulletins/2026-06/fr/BCFR_20251231.pdf',
        BVC+'/sites/default/files/editionstatistique/2026-07/fr/resume_seance_20251231.pdf',
    ),
}
PEERS={'VCN':'https://www.ammc.ma/fr/espace-emetteurs/liste-des-emetteurs/52826',
       'T2S':'https://www.ammc.ma/fr/espace-emetteurs/liste-des-emetteurs/55122'}
TARGETS=('ohlc_long','mm200','historical_per','sector_per')
MAX_INDEX_PAGES=3
MAX_PDF=2
MAX_HISTORY=150
AMOUNT=r'\d+(?: \d{3})*(?:,\d{1,2})?'

def utc(): return dt.datetime.now(dt.timezone.utc).isoformat()
def require(ok,reason):
    if not ok: raise ValueError(reason)
def day(s): return dt.date.fromisoformat(s)
def decimal(s):
    require(re.fullmatch(AMOUNT,s) is not None,'NUMBER_FORMAT')
    return Decimal(s.replace(' ','').replace(',','.'))
def columns(s): return re.split(r'\s{2,}|\t',s.replace('\xa0',' ').replace('\u202f',' ').strip())
def previous_year(d):
    try:return d.replace(year=d.year-1)
    except ValueError:return d.replace(year=d.year-1,day=28)
class Links(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True);self.links=[];self.current=None
    def handle_starttag(self,tag,attrs):
        if tag=='a':self.current=[dict(attrs).get('href',''),'']
    def handle_data(self,data):
        if self.current and len(self.current[1])<400:self.current[1]+=data[:400]
    def handle_endtag(self,tag):
        if tag=='a' and self.current:self.links.append(self.current);self.current=None
def valid_index(u):
    p=urlsplit(u)
    if p.scheme!='https' or p.username or p.password or p.fragment or p.port not in (None,443):return False
    if p.hostname in ('casablanca-bourse.com','www.casablanca-bourse.com') and p.path=='/market-data/bulletins-de-la-cote':
        return not p.query or re.fullmatch(r'page=(?:0|[1-9]\d{0,2})',p.query) is not None
    return (p.hostname in ('ammc.ma','www.ammc.ma') and not p.query and
            p.path in {urlsplit(x).path for x in PEERS.values()})
class IndexRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        require(valid_index(newurl),'INDEX_REDIRECT_REJECTED')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def fetch_index(u):
    require(valid_index(u),'INDEX_SCOPE')
    ctx=ssl.create_default_context()
    if urlsplit(u).hostname.endswith('casablanca-bourse.com'):
        der=ssl.PEM_cert_to_DER_cert(j37.BOURSE_INTERMEDIATE_PEM.strip())
        require(hashlib.sha256(der).hexdigest()==j37.BOURSE_INTERMEDIATE_SHA256,'TLS_PIN')
        if hasattr(ssl,'VERIFY_X509_PARTIAL_CHAIN'):ctx.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
        ctx.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(der))
    with build_opener(IndexRedirect(),HTTPSHandler(context=ctx)).open(Request(u,headers={'User-Agent':'Mon-Portfolio-AKT-TEST/1.0','Accept':'text/html'}),timeout=20) as r:
        require(valid_index(r.geturl()) and r.headers.get_content_type()=='text/html','INDEX_RESPONSE')
        b=r.read(3_000_001)
    require(len(b)<=3_000_000,'INDEX_LIMIT')
    return b.decode('utf-8','replace')
def market_links(u,html):
    p=Links();p.feed(html);out={}
    for href,caption in p.links:
        try:
            url=urljoin(u,href);x=urlsplit(url)
            if x.fragment or x.query or x.username or x.password or not j37.official(url) or x.hostname not in ('casablanca-bourse.com','www.casablanca-bourse.com'):continue
            # The official directory and filename case are taken from the actual HTML, never synthesized.
            if not x.path.startswith(('/sites/default/files/bulletins/','/sites/default/files/bulletins_de_la_cote/')):continue
            m=re.fullmatch(r'bcfr_(\d{8})\.pdf',unquote(x.path.rsplit('/',1)[-1]),re.I)
            if not m:continue
            date=dt.datetime.strptime(m[1],'%Y%m%d').date()
            if date<=dt.date.today():out.setdefault(date,[]).append(url)
        except (ValueError,TypeError):continue
    return {d:sorted(set(v)) for d,v in out.items()}
def market_window(indicator,manifest):
    dates=sorted(day(k) for k in manifest)
    require(dates,'NO_ARCHIVE')
    latest=dates[-1]
    if indicator=='historical_per':
        # The approved AKT study uses year-end reference dates, not an
        # anniversary that moves when the next market session arrives.
        end=day('2025-12-31');start=end-dt.timedelta(days=7)
    else:
        # Search before the first validated session; exact gaps inside the known interval
        # stay eligible. A weekday is only a hint, never proof of a trading session.
        end=dates[0]-dt.timedelta(days=1);start=end-dt.timedelta(days=240)
    return start,end,latest
def parse_akt(pages,date):
    require(any(re.search(r'S[eé]ance\s+du\s+'+re.escape(date.strftime('%d/%m/%Y')),p,re.I) for p in pages[:3]),'SESSION_DATE_MISSING')
    matches=[]
    for i,page in enumerate(pages,1):
        for line in page.splitlines():
            m=re.search(r'\bMA0000012585[ \t]+(\S.*)',line)
            if not m:continue
            cs=columns(m[1])
            if len(cs)>=6 and cs[0].upper()=='AKDITAL' and cs[5]=='T' and all(re.fullmatch(AMOUNT,v) for v in cs[1:5]):
                o,c,h,l=map(decimal,cs[1:5])
                require(l>0 and l<=min(o,c)<=max(o,c)<=h,'OHLC_INCONSISTENT')
                matches.append((i,o,h,l,c))
    require(len(matches)==1,'AKT_UNIQUE_ISIN_ROW_REQUIRED')
    i,o,h,l,c=matches[0]
    return {'session_date':date.isoformat(),'symbol':'AKT','isin':'MA0000012585','source_page':i,'open':str(o),'high':str(h),'low':str(l),'close':str(c),'status':'CANDIDATE_ONLY'}
def market_pdf(url,date,calculate_historical=False):
    b=j37.get(url,15_000_000,True)
    pages=j37.pdf_pages(b);row=parse_akt(pages,date)
    candidate={**row,'source_url':url,'source_sha256':hashlib.sha256(b).hexdigest()}
    try:
        # Only the exact discovered official date pair is seeded. Both PDFs
        # are opened and the independent verification is unchanged.
        loc=HISTORICAL_LOCATORS.get(date)
        if loc and url==loc[0]:
            require(market_verify.source_url(loc[1],date,'summary'),'HISTORICAL_SUMMARY_SCOPE')
            witness=market_verify.verify_pair(b,url,date,summary_locator=lambda d:loc[1] if d==date else market_verify.locate_summary(d))
        else:
            witness=market_verify.verify_pair(b,url,date)
        require(all(candidate[k]==witness[k] for k in ('symbol','isin','session_date','open','high','low','close','source_url','source_sha256')),'BULLETIN_WITNESS_MISMATCH')
        candidate['verification']=witness
        if calculate_historical:
            # Reuse the very same bulletin bytes already verified above.
            # RNPG is a separate valuation calculation, not a J74 BPA.
            from akt_calculated_per_test import verify,Invalid
            try:
                candidate['calculated_per']={'status':'CALCULATED_PER_PENDING_SERVER','witness':verify('historical_per',market_bytes=b,market_url=url)}
            except Exception as exc:
                candidate['calculated_per']={'status':'CALCULATION_SOURCE_UNAVAILABLE','reason':str(exc)[:140] if isinstance(exc,Invalid) else type(exc).__name__}
    except Exception as exc:
        candidate['verification']={'status':'PENDING_INDEPENDENT_VALIDATION','reason':str(exc)[:180] if isinstance(exc,market_verify.Invalid) else type(exc).__name__}
    return candidate
def prior_attempts(state):
    a=state.get('attempts',[])
    require(isinstance(a,list) and len(a)<=MAX_HISTORY,'HISTORY_LIMIT')
    return a
def market_run(indicator,manifest,state,fetcher=fetch_index,reader=market_pdf):
    start,end,latest=market_window(indicator,manifest)
    prev=prior_attempts(state)
    # OHLC/MM200 share the underlying market archive. Do not re-download any PDF
    # already read or exhausted for these indicators; preserve candidates across runs.
    tried={a.get('url') for a in prev if a.get('indicator') in ('ohlc_long','mm200','historical_per')}
    known={day(k) for k in manifest}
    relevant=lambda d:start<=d<=end and (indicator=='historical_per' or d not in known)
    old=state.get('cursors',{}).get(indicator,{})
    # A page hint is only a starting point. Actual published dates steer the bounded search.
    pg=int(old.get('page',max(0,min(200,(dt.date.today()-end).days//7))))
    pg=max(0,min(250,pg))
    pages=[];candidates=[];attempts=[];found={};visited=set()
    # Prioritize a real, exact anniversary source over jumping across
    # catalogue pages. Never synthesize a URL or replay an attempted file.
    loc=HISTORICAL_LOCATORS.get(end) if indicator=='historical_per' else None
    previous=state.get('candidate_pool',{}).get(loc[0]) if loc else None
    if previous and previous.get('verification',{}).get('status')=='DUAL_SOURCE_VERIFIED_PENDING_SERVER':
        # The market pair was already verified. Resume only the separate
        # financial valuation stage and never download the summary again.
        calc=previous.get('calculated_per',{});retry=previous.get('valuation_retry',0)
        can_retry=not calc or (calc.get('status')=='CALCULATION_SOURCE_UNAVAILABLE' and calc.get('reason') in ('HTTPError','URLError','TimeoutError','OSError'))
        if calc.get('status')=='CALCULATED_PER_PENDING_SERVER':
            candidates=[previous] # signed scheduled callback may have failed; no new PDF requests.
        elif can_retry and retry==0:
            from akt_calculated_per_test import verify,Invalid
            current={**previous,'valuation_retry':1}
            try:
                v=verify('historical_per',market_url=previous['source_url'])
                require(v['market_sha256']==previous['verification']['source_sha256'],'HISTORICAL_MARKET_HASH_CHANGED')
                current['calculated_per']={'status':'CALCULATED_PER_PENDING_SERVER','witness':v}
            except Exception as e:current['calculated_per']={'status':'CALCULATION_SOURCE_UNAVAILABLE','reason':str(e)[:140] if isinstance(e,Invalid) else type(e).__name__}
            candidates=[current]
            pages=[{'status':'VALUATION_STAGE_RESUMED','date':end.isoformat(),'valuation_retry':1}]
        else:
            pages=[{'status':'VALUATION_BLOCKED_NO_EXHAUSTED_REPLAY','date':end.isoformat(),'reason':calc.get('reason','REVIEW_REQUIRED')}]
        return {'indicator':indicator,'scope':'AKT_TEST_ONLY','period_start':start.isoformat(),'period_end':end.isoformat(),'market_date':latest.isoformat(),'sources':pages,'attempted':0,'candidates':candidates,'attempts':[],'next_page':pg,'status':'CANDIDATE_ONLY' if candidates else 'SOURCE_UNAVAILABLE'}
    if loc and loc[0] not in tried and market_verify.source_url(loc[0],end,'bulletin') and j37.official(loc[0]):
        found[end]=[loc[0]]
        pages.append({'status':'OFFICIAL_LOCATOR_SEEDED','date':end.isoformat(),'source_url':loc[0]})
    for _ in range(0 if found else MAX_INDEX_PAGES):
        if pg in visited:break
        visited.add(pg);u=CATALOG+'?page='+str(pg)
        try: links=market_links(u,fetcher(u))
        except Exception as e:pages.append({'page':pg,'status':'INDEX_UNAVAILABLE','reason':type(e).__name__});break
        if not links:pages.append({'page':pg,'status':'NO_OFFICIAL_BULLETIN_LINKS'});break
        lo,hi=min(links),max(links);pages.append({'page':pg,'status':'INDEX_READ','first':lo.isoformat(),'last':hi.isoformat()})
        for d,urls in links.items():
            if relevant(d):found.setdefault(d,[]).extend(v for v in urls if v not in tried)
        if lo>end:pg=min(250,pg+max(1,min(8,(lo-end).days//7)))
        elif hi<start:pg=max(0,pg-max(1,min(8,(start-hi).days//7)))
        else:
            if indicator=='historical_per' and any(found.values()):break
            pg=min(250,pg+1)
        if sum(bool(v) for v in found.values())>=MAX_PDF:break
    targets=[(d,u) for d,urls in sorted(found.items(),reverse=True) for u in sorted(set(urls))]
    for d,u in targets[:max(0,min(1,MAX_HISTORY-len(prev)))]:
        try:
            row=reader(u,d)
            require(row.get('symbol')=='AKT' and row.get('session_date')==d.isoformat() and row.get('source_url')==u and row.get('status')=='CANDIDATE_ONLY','CANDIDATE_SCOPE')
            candidates.append(row);status='DUAL_SOURCE_VERIFIED_PENDING_SERVER' if row.get('verification',{}).get('status')=='DUAL_SOURCE_VERIFIED_PENDING_SERVER' else 'CANDIDATE_PENDING_INDEPENDENT_VALIDATION'
        except Exception as e:status='PDF_REJECTED_'+type(e).__name__
        attempts.append({'indicator':indicator,'url':u,'date':d.isoformat(),'status':status,'at':utc()})
    return {'indicator':indicator,'scope':'AKT_TEST_ONLY','period_start':start.isoformat(),'period_end':end.isoformat(),
            'market_date':latest.isoformat(),'sources':pages,'attempted':len(attempts),'candidates':candidates,'attempts':attempts,'next_page':pg,
            'status':'CANDIDATE_ONLY' if candidates else 'NO_NEW_CANDIDATE' if pages and any(x['status']=='INDEX_READ' for x in pages) else 'SOURCE_UNAVAILABLE'}
def peer_links(src,html,peer):
    p=Links();p.feed(html);out=set()
    for href,caption in p.links:
        try:
            u=urljoin(src,href);x=urlsplit(u);n=j37.norm(unquote(x.path.rsplit('/',1)[-1])+' '+caption).replace('_',' ').replace('-',' ')
            if not j37.official(u) or x.fragment or x.query:continue
            if not re.search(r'\b'+('vicenne' if peer=='VCN' else 't2s')+r'\b',n):continue
            if not re.search(r'\b(?:rfa|rapport financier annuel|document de reference|dr|prospectus|comptes annuels)\b',n):continue
            if re.search(r'\b(?:trimestre|dividende|avis|nomination)\b',n):continue
            out.add(u)
        except (ValueError,TypeError):continue
    return sorted(out)
def peer_pdf(u,peer):
    b=j37.get(u,15_000_000,True);pages=j37.pdf_pages(b)
    require(any(p.strip() for p in pages),'NO_READABLE_TEXT')
    doc={'symbol':peer,'kind':'annual','url':u,'period_end':'2025-12-31'}
    hints=j37.akt_peer_candidates(doc,pages)
    return {'symbol':'AKT','comparison_peer':peer,'source_url':u,'source_sha256':hashlib.sha256(b).hexdigest(),
            'page_count':len(pages),'hints':hints,'status':'CANDIDATE_ONLY'}
def sector_run(archive,state,fetcher=fetch_index,reader=peer_pdf):
    prev=prior_attempts(state)
    known={d['url'] for d in archive.get('akt_peer_research',{}).get('documents',[]) if d.get('url')}
    known.update(d['url'] for d in archive.get('documents',[]) if d.get('symbol') in PEERS and d.get('url'))
    known.update(a.get('url') for a in prev if a.get('indicator')=='sector_per')
    sources=[];targets=[]
    for peer,src in PEERS.items():
        try:
            links=peer_links(src,fetcher(src),peer);fresh=[u for u in links if u not in known]
            sources.append({'peer':peer,'status':'INDEX_READ','new_links':len(fresh),'source_url':src})
            if fresh:targets.append((peer,fresh[0]))
        except Exception as e:sources.append({'peer':peer,'status':'INDEX_UNAVAILABLE','reason':type(e).__name__})
    attempts=[];candidates=[]
    for peer,u in targets[:max(0,min(MAX_PDF,MAX_HISTORY-len(prev)))]:
        try:
            candidate=reader(u,peer)
            require(candidate.get('symbol')=='AKT' and candidate.get('comparison_peer')==peer and candidate.get('source_url')==u and candidate.get('status')=='CANDIDATE_ONLY','PEER_SCOPE')
            candidates.append(candidate);status='CANDIDATE_PENDING_INDEPENDENT_VALIDATION'
        except Exception as e:status='PDF_REJECTED_'+type(e).__name__
        attempts.append({'indicator':'sector_per','peer':peer,'url':u,'status':status,'at':utc()})
    return {'indicator':'sector_per','scope':'AKT_COMPARISON_ONLY','period_end':'2025-12-31','sources':sources,'attempted':len(attempts),
            'candidates':candidates,'attempts':attempts,'status':'CANDIDATE_ONLY' if candidates else 'NO_NEW_CANDIDATE' if any(x['status']=='INDEX_READ' for x in sources) else 'SOURCE_UNAVAILABLE'}
def run(indicator,manifest,archive,state,fetcher=fetch_index,market_reader=market_pdf,peer_reader=peer_pdf):
    require(indicator in TARGETS,'INDICATOR_SCOPE')
    require(not state or state.get('scope')=='AKT_TEST_ONLY','STATE_SCOPE')
    reader=market_reader
    if indicator=='historical_per' and market_reader is market_pdf:
        reader=lambda u,d:market_pdf(u,d,calculate_historical=True)
    report=sector_run(archive,state,fetcher,peer_reader) if indicator=='sector_per' else market_run(indicator,manifest,state,fetcher,reader)
    cursors=dict(state.get('cursors',{}))
    if 'next_page' in report:cursors[indicator]={'page':report['next_page']}
    reports=dict(state.get('reports',{}))
    reports[indicator]={k:v for k,v in report.items() if k!='attempts'}
    # Keep every previously discovered candidate even when a later run has no new result.
    pool=dict(state.get('candidate_pool',{}))
    for candidate in report['candidates']:
        key=candidate['source_url']
        require(candidate['symbol']=='AKT' and candidate['status']=='CANDIDATE_ONLY','POOL_SCOPE')
        if key not in pool:pool[key]=candidate
        elif indicator=='historical_per' and candidate.get('valuation_retry',0)>pool[key].get('valuation_retry',0):pool[key]=candidate
    require(len(pool)<=MAX_HISTORY,'CANDIDATE_POOL_LIMIT')
    return {'schema':1,'scope':'AKT_TEST_ONLY','checked_at':utc(),'indicator':indicator,'status':report['status'],'cursors':cursors,
            'attempts':prior_attempts(state)+report['attempts'],'reports':reports,'candidate_pool':pool,'proof_admissions':0,'database_writes':0}
def test():
    # Official-looking fixture covers both directory variants; only real catalogue hrefs are accepted in live use.
    b='<a href="/sites/default/files/bulletins/2026-07/fr/BCFR_20260723.pdf">Comptant</a><a href="/sites/default/files/bulletins_de_la_cote/2026-09/bcfr_20260703.pdf">Comptant</a><a href="https://evil.invalid/sites/default/files/bulletins/2026-07/fr/BCFR_20260722.pdf">Fake</a><a href="/sites/default/files/bulletins/2026-07/fr/BD_20260723.pdf">Derives</a>'
    dates=market_links(CATALOG,b);assert len(dates)==2 and day('2026-07-23') in dates
    assert valid_index(CATALOG+'?page=18') and not valid_index(CATALOG+'?page=18&other=x')
    pdf=['Séance du 23/07/2026','14 159 207  SAN C  MA0000012585  AKDITAL  1 138,00  1 132,00  1 148,00  1 106,00  T']
    row=parse_akt(pdf,day('2026-07-23'));assert row['close']=='1132.00' and row['source_page']==2
    for bad in [pdf+pdf[1:],['Séance du 22/07/2026',pdf[1]],['Séance du 23/07/2026',pdf[1].replace('1 148,00','1 100,00')]]:
        try:parse_akt(bad,day('2026-07-23'));raise AssertionError('bad row accepted')
        except ValueError:pass
    m={'2026-07-27':{},'2026-12-31':{}}
    calls=[]
    def mr(url,date):
        calls.append(url);return {'symbol':'AKT','session_date':date.isoformat(),'source_url':url,'status':'CANDIDATE_ONLY','source_sha256':'a'*64}
    first=run('ohlc_long',m,{}, {},lambda u:b,mr)
    assert first['proof_admissions']==first['database_writes']==0 and len(calls)==1 and first['reports']['ohlc_long']['attempted']==1
    second=run('mm200',m,{},first,lambda u:b,mr)
    assert len(calls)==2 and second['reports']['mm200']['attempted']==1 and 'ohlc_long' in second['reports'] and len(second['candidate_pool'])==2
    assert market_window('historical_per',m)[1]==day('2025-12-31')
    # No network, no database writes: exact source locator is selected
    # before catalogue search; the production reader still verifies both PDFs.
    def no_catalogue(url):raise AssertionError('exact anniversary should not scan catalogue')
    historic=run('historical_per',m,{},second,no_catalogue,mr)
    assert historic['reports']['historical_per']['attempted']==1 and calls[-1]==HISTORICAL_LOCATORS[day('2025-12-31')][0]
    assert historic['reports']['historical_per']['sources'][0]['status']=='OFFICIAL_LOCATOR_SEEDED'
    # Reusing a verified candidate after callback failure never calls the
    # catalogue or the market reader; exhausted permanent errors stay blocked.
    url=HISTORICAL_LOCATORS[day('2025-12-31')][0]
    verified={**historic['candidate_pool'][url],'verification':{'status':'DUAL_SOURCE_VERIFIED_PENDING_SERVER','source_sha256':'a'*64},'calculated_per':{'status':'CALCULATED_PER_PENDING_SERVER','witness':{'fixture':True}}}
    no_replay=lambda *args: (_ for _ in ()).throw(AssertionError('unexpected network replay'))
    saved={**historic,'candidate_pool':{url:verified}}
    replay=market_run('historical_per',m,saved,no_replay,no_replay)
    assert replay['candidates']==[verified] and replay['attempted']==0
    failed={**verified,'calculated_per':{'status':'CALCULATION_SOURCE_UNAVAILABLE','reason':'LAYOUT_MISMATCH'}}
    blocked=market_run('historical_per',m,{**saved,'candidate_pool':{url:failed}},no_replay,no_replay)
    assert blocked['status']=='SOURCE_UNAVAILABLE' and blocked['attempted']==0 and not blocked['candidates']
    en=day('2025-12-31');bp,sp=HISTORICAL_LOCATORS[en]
    assert market_verify.source_url(bp,en,'bulletin') and market_verify.source_url(sp,en,'summary')
    assert not market_verify.source_url(bp,en-dt.timedelta(days=1),'bulletin')
    assert not market_verify.source_url(sp,en-dt.timedelta(days=1),'summary')
    # 31 December 2025 public table fixture. Values are test inputs only;
    # no embedded production bar is admitted, signed or returned to SQL.
    qtys=[6,371,4215,2782,1225,19,98,65,439,49084,14510,55,724,13,70,465]
    fmt=lambda n:f'{n:,}'.replace(',',' ')
    bpages=['Séance du 31/12/2025\nMARCHE PRINCIPAL - ACTIONS\n14 159 207  SAN C  MA0000012585  AKDITAL  1 172,00  1 180,00  1 185,00  1 170,00  T',
      'PHYSIONOMIE DES TRANSACTIONS\nMARCHE CENTRAL  1\nACTIONS  1  1  1\n'+'\n'.join(f'AKDITAL  {fmt(p)},00  {fmt(q)}  {fmt(p*q)},00  1' for p,q in zip(range(1170,1186),qtys)),
      'MASI  18 846,35  1,03 %  27,57 %\nMASI SANTE  4 286,37  1,41 %  22,23 %']
    spages=['Bourse de Casablanca\nRésumé Séance n°247\nmercredi 31 décembre 2025\nIndices  MASI  MASI 20\nValeur  18 846,35  1 485,65',
      'Liste des variations - Marché central - Actions\nActions  Cours de référence  Cours de clôture  Variation  Volume MAD  Quantité\nAKDITAL  1 160,00  1 180,00  1,72 %  87 375 940,00  74 141']
    witness=market_verify.reconcile(market_verify.parse_bulletin(bpages,en),market_verify.parse_summary(spages,en))
    assert witness['volume']==74141 and Decimal(witness['amount_mad'])==Decimal('87375940') and Decimal(witness['close'])==1180
    try:market_verify.reconcile(witness,market_verify.parse_summary([spages[0],spages[1].replace('74 141','74 429')],en));raise AssertionError('transfers incorrectly accepted')
    except market_verify.Invalid:pass
    print('PASS exact historical locator and dual-source 31 December 2025 table fixture; no writes')
    peerhtml='<a href="/sites/default/files/Vicenne_RFA_2025_new.pdf">Vicenne RFA</a><a href="/sites/default/files/T2S_RFA_2025.pdf">T2S RFA</a><a href="/sites/default/files/BCP_RFA_2025.pdf">BCP RFA</a>'
    pcalls=[]
    def pr(url,peer):
        pcalls.append(peer);return {'symbol':'AKT','comparison_peer':peer,'source_url':url,'status':'CANDIDATE_ONLY'}
    third=run('sector_per',m,{'akt_peer_research':{'documents':[{'url':'https://www.ammc.ma/sites/default/files/Vicenne_RFA_2025_new.pdf'}]}},second,lambda u:peerhtml,peer_reader=pr)
    assert pcalls==['T2S'] and third['database_writes']==0 and third['reports']['sector_per']['scope']=='AKT_COMPARISON_ONLY'
    print('PASS AKT market date/link/exact ISIN, duplicate and bad-OHLC rejection, shared no-repeat history, comparison-only peer scope, no admissions')
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--indicator',choices=TARGETS);parser.add_argument('--test',action='store_true');a=parser.parse_args()
    if a.test:return test()
    require(a.indicator in TARGETS,'INDICATOR_REQUIRED')
    manifest=json.loads((ROOT/'bulletins-test-index.json').read_text())
    archive=json.loads((ROOT/'finance-pdf-j37-test.json').read_text())
    state=json.loads(STATUS.read_text()) if STATUS.exists() else {}
    out=run(a.indicator,manifest,archive,state)
    STATUS.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'indicator':out['indicator'],'status':out['status'],'attempted':out['reports'][a.indicator]['attempted'],'proof_admissions':0,'database_writes':0}))
if __name__=='__main__':main()
