#!/usr/bin/env python3
"""Return research candidates to the AKT TEST journal; only the server can admit them."""
import argparse,json,os,re,tempfile
from pathlib import Path
from urllib.parse import urlsplit,urlencode
from urllib.request import Request,build_opener,HTTPRedirectHandler

TARGETS=('liquidity_general','annual_eps','ohlc_long','mm200','historical_per','sector_per')
DOC=TARGETS[:2]
URL='https://dadgzckexeiqcwlhkjqt.supabase.co/functions/v1/akt-j122-j37-dispatch-test'
AUD='urn:mon-portfolio-test:akt-j122:research-report'
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def require(ok,reason):
    if not ok:raise ValueError(reason)
def read(path):return json.loads(path.read_text())
def build_report(root,indicator):
    require(indicator in TARGETS,'TARGET')
    if indicator=='annual_eps':
        s=read(root/'akt-calculated-per-test.json')
        require(s.get('scope')=='AKT_TEST_ONLY' and s.get('indicator')==indicator,'CALCULATED_PER_SCOPE')
        v=s['calculated_per'];n=v['attempted'];status='CANDIDATE_ONLY' if v.get('status')=='CALCULATED_PER_PENDING_SERVER' else 'SOURCE_UNAVAILABLE'
        if status=='CANDIDATE_ONLY':
            w=v.get('witness',{});require(w.get('symbol')=='AKT' and w.get('indicator')==indicator and w.get('published_eps') is False,'CALCULATED_PER_WITNESS')
        else:require(v.get('status')=='CALCULATION_SOURCE_UNAVAILABLE','CALCULATION_STATUS')
        details={'calculated_per':v}
    elif indicator in DOC:
        s=read(root/'akt-j122-j37-status-test.json')
        require(s.get('scope')=='AKT_TEST_ONLY' and s.get('indicator')==indicator and s.get('proof_admissions')==0,'DOCUMENT_SCOPE')
        n=s['attempted_today'];status=s['outcome']
        details={'sources':s['sources'],'new_urls':s['new_urls'],'candidate_documents':s['candidate_documents'],
                 'archive_updated':s['archive_updated'],'attempts':s['attempts'][-n:] if n else []}
    else:
        s=read(root/'akt-other-research-test.json')
        require(s.get('scope')=='AKT_TEST_ONLY' and s.get('indicator')==indicator and s.get('proof_admissions')==s.get('database_writes')==0,'MARKET_SCOPE')
        details=s['reports'][indicator];n=details['attempted'];status=details['status']
        require(details.get('indicator')==indicator and all(x.get('symbol')=='AKT' and x.get('status')=='CANDIDATE_ONLY' for x in details['candidates']),'CANDIDATE_SCOPE')
    require(type(n) is int and 0<=n<=2 and status in ('CANDIDATE_ONLY','NO_NEW_CANDIDATE','SOURCE_UNAVAILABLE','CANDIDATES_PUBLISHED_FOR_REVIEW','DISCOVERY_UNAVAILABLE'),'REPORT_STATUS')
    return {'symbol':'AKT','scope':'AKT_TEST_ONLY','indicator':indicator,'status':status,'attempted':n,'proof_admissions':0,'database_writes':0,'details':details}
def send(report):
    opener=build_opener(NoRedirect())
    def get_json(request,limit):
        with opener.open(request,timeout=20) as r:
            require(r.status==200,'HTTP')
            b=r.read(limit+1)
        require(len(b)<=limit,'LIMIT');return json.loads(b)
    base=os.environ['ACTIONS_ID_TOKEN_REQUEST_URL'];identity=urlsplit(base)
    require(identity.scheme=='https' and identity.hostname and identity.hostname.endswith('.actions.githubusercontent.com') and not identity.username and not identity.password and not identity.fragment and identity.port in (None,443),'OIDC_URL')
    url=base+('&' if identity.query else '?')+urlencode({'audience':AUD})
    token=get_json(Request(url,headers={'Authorization':'Bearer '+os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']}),32768)['value']
    require(isinstance(token,str) and 0<len(token)<=16384,'OIDC_TOKEN')
    body=json.dumps({'operation':'research_report','indicator':report['indicator'],'report':report},separators=(',',':'),ensure_ascii=False).encode()
    require(len(body)<=60000,'REPORT_LIMIT')
    result=get_json(Request(URL,method='POST',data=body,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'}),8192)
    del token
    require(result.get('status')=='RESEARCH_RECORDED' and result.get('indicator')==report['indicator'],'REPORT_NOT_CONFIRMED')
    count=result.get('market_rows_added');require(type(count) is int and 0<=count<=1,'MARKET_ADMISSION_COUNT')
    valuations=result.get('valuation_rows_added');require(type(valuations) is int and 0<=valuations<=1,'VALUATION_ADMISSION_COUNT')
    print('AKT_RESEARCH_REPORT_RECORDED='+report['indicator'])
    print('AKT_MARKET_SESSIONS_ADMITTED='+str(count))
    print('AKT_CALCULATED_PER_ADMITTED='+str(valuations))
def test():
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);d={'scope':'AKT_TEST_ONLY','indicator':'liquidity_general','proof_admissions':0,'attempted_today':0,'outcome':'NO_NEW_CANDIDATE','sources':[],'new_urls':0,'candidate_documents':0,'archive_updated':False,'attempts':[{'url':'old'}]}
        (root/'akt-j122-j37-status-test.json').write_text(json.dumps(d))
        a=build_report(root,'liquidity_general');assert a['attempted']==0 and a['details']['attempts']==[] and a['proof_admissions']==0
        v={'scope':'AKT_TEST_ONLY','indicator':'annual_eps','calculated_per':{'status':'CALCULATED_PER_PENDING_SERVER','attempted':2,'witness':{'symbol':'AKT','indicator':'annual_eps','published_eps':False}}}
        (root/'akt-calculated-per-test.json').write_text(json.dumps(v))
        assert build_report(root,'annual_eps')['details']['calculated_per']['witness']['published_eps'] is False
        v['calculated_per']['witness']['published_eps']=True;(root/'akt-calculated-per-test.json').write_text(json.dumps(v))
        try:build_report(root,'annual_eps');raise AssertionError('fake official BPA accepted')
        except ValueError:pass
        b={'scope':'AKT_TEST_ONLY','indicator':'ohlc_long','proof_admissions':0,'database_writes':0,'reports':{'ohlc_long':{'indicator':'ohlc_long','attempted':1,'status':'CANDIDATE_ONLY','candidates':[{'symbol':'AKT','status':'CANDIDATE_ONLY'}]}}}
        (root/'akt-other-research-test.json').write_text(json.dumps(b))
        assert build_report(root,'ohlc_long')['status']=='CANDIDATE_ONLY'
        b['reports']['ohlc_long']['candidates'][0]['symbol']='BCP'
        (root/'akt-other-research-test.json').write_text(json.dumps(b))
        try:build_report(root,'ohlc_long');raise AssertionError('scope accepted')
        except ValueError:pass
    print('PASS AKT journal envelope: single target, candidate only, no replay, no external call')
def main():
    p=argparse.ArgumentParser();p.add_argument('--indicator',choices=TARGETS);p.add_argument('--test',action='store_true');a=p.parse_args()
    if a.test:return test()
    try:send(build_report(Path.cwd(),a.indicator))
    except Exception as e:
        print('AKT_RESEARCH_RETURN_FAILED='+type(e).__name__);raise SystemExit(1)
if __name__=='__main__':main()
