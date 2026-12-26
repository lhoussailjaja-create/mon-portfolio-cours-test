#!/usr/bin/env python3
"""J37 TEST: official publication discovery, PDF extraction and independent audit.
Never publishes unverified candidates as financial accounts. No private data or credentials."""
import argparse, datetime as dt, hashlib, json, re, ssl, subprocess, tempfile, unicodedata
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlsplit, unquote
from concurrent.futures import ThreadPoolExecutor

ROOT=Path(__file__).resolve().parent.parent
FEED='https://raw.githubusercontent.com/lhoussailjaja-create/mon-portfolio-/main/apercu-portfolio.json'
OUTPUT=ROOT/'finance-pdf-j37-test.json'
ALIASES={'AKT':r'\bakdital\b','BCP':r'\bbcp\b|banque centrale populaire','CIH':r'\bcih\b','IAM':r'maroc telecom|itissalat al maghrib','LPH':r'laprophan','MSA':r'marsa maroc|societe d exploitation des ports','TMA':r'totalenergies|total energies|total maroc','VCN':r'vicenne','WTC':r'watec'}
FIELDS={'revenue':r'chiffre d.affaires(?: consolide)?|revenu(?:s)?(?: consolide)?|revenue','banking_income':r'produit net bancaire(?: consolide)?|pnb(?: consolide)?','net_income':r'resultat net(?: consolide)?(?: de l.exercice| de la periode)?|consolidated net income(?: for the period)?','net_income_group':r'resultat net (?:part du groupe|part groupe|attribuable au groupe)|rnpg|net income attributable to the group','ebitda':r'ebitda','gross_operating_surplus':r'ebe|excedent brut d.exploitation|gross operating surplus','operating_income':r'resultat d.exploitation|resultat operationnel(?: courant)?|operating income','equity':r'capitaux propres(?: consolides)?|total equity','net_debt':r'endettement net(?: consolide)?|dette nette(?: consolidee)?|net debt','operating_cash_flow':r'flux (?:net )?de tresorerie (?:lies|lie) aux activites operationnelles|flux de tresorerie d.exploitation','capex':r'investissements (?:corporels et incorporels|industriels)|capex','cost_of_risk':r'cout du risque(?: consolide)?','solvency':r'ratio (?:global )?de solvabilite','tier1':r'ratio tier 1'}
def norm(s):
 return ''.join(c for c in unicodedata.normalize('NFD',s.lower()) if unicodedata.category(c)!='Mn').replace('’',"'")
def official(u):
 try:
  x=urlsplit(u);return x.scheme=='https' and x.netloc in ('www.ammc.ma','www.casablanca-bourse.com','ammc.ma','casablanca-bourse.com') and x.path.startswith('/sites/default/files/') and unquote(x.path).lower().endswith('.pdf') and not x.query
 except ValueError:return False
from urllib.request import HTTPRedirectHandler, HTTPSHandler, build_opener
BOURSE_INTERMEDIATE_SHA256 = "8c54c334b66ba4e426772af4a3f9136c19a1aec729fdb28c535c07a5a4ef22e0"
BOURSE_INTERMEDIATE_PEM = """-----BEGIN CERTIFICATE-----
MIIGTDCCBDSgAwIBAgIQOXpmzCdWNi4NqofKbqvjsTANBgkqhkiG9w0BAQwFADBf
MQswCQYDVQQGEwJHQjEYMBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTYwNAYDVQQD
Ey1TZWN0aWdvIFB1YmxpYyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gUm9vdCBSNDYw
HhcNMjEwMzIyMDAwMDAwWhcNMzYwMzIxMjM1OTU5WjBgMQswCQYDVQQGEwJHQjEY
MBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTcwNQYDVQQDEy5TZWN0aWdvIFB1Ymxp
YyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gQ0EgRFYgUjM2MIIBojANBgkqhkiG9w0B
AQEFAAOCAY8AMIIBigKCAYEAljZf2HIz7+SPUPQCQObZYcrxLTHYdf1ZtMRe7Yeq
RPSwygz16qJ9cAWtWNTcuICc++p8Dct7zNGxCpqmEtqifO7NvuB5dEVexXn9RFFH
12Hm+NtPRQgXIFjx6MSJcNWuVO3XGE57L1mHlcQYj+g4hny90aFh2SCZCDEVkAja
EMMfYPKuCjHuuF+bzHFb/9gV8P9+ekcHENF2nR1efGWSKwnfG5RawlkaQDpRtZTm
M64TIsv/r7cyFO4nSjs1jLdXYdz5q3a4L0NoabZfbdxVb+CUEHfB0bpulZQtH1Rv
38e/lIdP7OTTIlZh6OYL6NhxP8So0/sht/4J9mqIGxRFc0/pC8suja+wcIUna0HB
pXKfXTKpzgis+zmXDL06ASJf5E4A2/m+Hp6b84sfPAwQ766rI65mh50S0Di9E3Pn
2WcaJc+PILsBmYpgtmgWTR9eV9otfKRUBfzHUHcVgarub/XluEpRlTtZudU5xbFN
xx/DgMrXLUAPaI60fZ6wA+PTAgMBAAGjggGBMIIBfTAfBgNVHSMEGDAWgBRWc1hk
lfmSGrASKgRieaFAFYghSTAdBgNVHQ4EFgQUaMASFhgOr872h6YyV6NGUV3LBycw
DgYDVR0PAQH/BAQDAgGGMBIGA1UdEwEB/wQIMAYBAf8CAQAwHQYDVR0lBBYwFAYI
KwYBBQUHAwEGCCsGAQUFBwMCMBsGA1UdIAQUMBIwBgYEVR0gADAIBgZngQwBAgEw
VAYDVR0fBE0wSzBJoEegRYZDaHR0cDovL2NybC5zZWN0aWdvLmNvbS9TZWN0aWdv
UHVibGljU2VydmVyQXV0aGVudGljYXRpb25Sb290UjQ2LmNybDCBhAYIKwYBBQUH
AQEEeDB2ME8GCCsGAQUFBzAChkNodHRwOi8vY3J0LnNlY3RpZ28uY29tL1NlY3Rp
Z29QdWJsaWNTZXJ2ZXJBdXRoZW50aWNhdGlvblJvb3RSNDYucDdjMCMGCCsGAQUF
BzABhhdodHRwOi8vb2NzcC5zZWN0aWdvLmNvbTANBgkqhkiG9w0BAQwFAAOCAgEA
YtOC9Fy+TqECFw40IospI92kLGgoSZGPOSQXMBqmsGWZUQ7rux7cj1du6d9rD6C8
ze1B2eQjkrGkIL/OF1s7vSmgYVafsRoZd/IHUrkoQvX8FZwUsmPu7amgBfaY3g+d
q1x0jNGKb6I6Bzdl6LgMD9qxp+3i7GQOnd9J8LFSietY6Z4jUBzVoOoz8iAU84OF
h2HhAuiPw1ai0VnY38RTI+8kepGWVfGxfBWzwH9uIjeooIeaosVFvE8cmYUB4TSH
5dUyD0jHct2+8ceKEtIoFU/FfHq/mDaVnvcDCZXtIgitdMFQdMZaVehmObyhRdDD
4NQCs0gaI9AAgFj4L9QtkARzhQLNyRf87Kln+YU0lgCGr9HLg3rGO8q+Y4ppLsOd
unQZ6ZxPNGIfOApbPVf5hCe58EZwiWdHIMn9lPP6+F404y8NNugbQixBber+x536
WrZhFZLjEkhp7fFXf9r32rNPfb74X/U90Bdy4lzp3+X1ukh1BuMxA/EEhDoTOS3l
7ABvc7BYSQubQ2490OcdkIzUh3ZwDrakMVrbaTxUM2p24N6dB+ns2zptWCva6jzW
r8IWKIMxzxLPv5Kt3ePKcUdvkBU/smqujSczTzzSjIoR5QqQA6lN1ZRSnuHIWCvh
JEltkYnTAH41QJ6SAWO66GrrUESwN/cgZzL4JLEqz1Y=
-----END CERTIFICATE-----
"""
BOURSE_INTERMEDIATE_SHA256="8c54c334b66ba4e426772af4a3f9136c19a1aec729fdb28c535c07a5a4ef22e0"
class OfficialRedirect(HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  if not official(newurl):raise ValueError("redirection hors source officielle")
  return super().redirect_request(req,fp,code,msg,headers,newurl)
def official_opener(u):
 ctx=ssl.create_default_context()
 if hasattr(ssl,"VERIFY_X509_PARTIAL_CHAIN"):ctx.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
 if urlsplit(u).hostname in ("www.casablanca-bourse.com","casablanca-bourse.com"):
  der=ssl.PEM_cert_to_DER_cert(BOURSE_INTERMEDIATE_PEM.strip())
  if hashlib.sha256(der).hexdigest()!=BOURSE_INTERMEDIATE_SHA256:raise ValueError("empreinte intermédiaire invalide")
  ctx.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(der))
 return build_opener(OfficialRedirect(),HTTPSHandler(context=ctx))

def get(u,limit,official_only=False):
 req=Request(u,headers={'User-Agent':'Mon-Portfolio-TEST/1.0','Accept':'*/*'})
 opened=official_opener(u).open(req,timeout=25) if official_only else urlopen(req,timeout=25,context=ssl.create_default_context())
 with opened as r:
  if official_only and not official(r.geturl()):raise ValueError('redirection hors source officielle')
  b=r.read(limit+1)
 if len(b)>limit:raise ValueError('document trop volumineux')
 return b
def symbol(s):
 n=norm(s)
 found=[k for k,v in ALIASES.items() if re.search(v,n)]
 return found[0] if len(found)==1 else None
def number(s):
 s=s.strip().replace('\u202f',' ').replace('\xa0',' ')
 if not re.fullmatch(r'[-+−]?(?:\d{1,3}(?: \d{3})+|\d+)(?:[,.]\d+)?',s):return None
 return float(s.replace(' ','').replace('−','-').replace(',','.'))
def page_unit(page):
 u=norm(page)
 # Deliberately refuse mixed units; equity ratios are separate.
 tokens=set()
 if re.search(r'\b(?:en\s+)?(?:kmad|k\s*mad|kdh|milliers de dirhams|milliers de dh)\b',u):tokens.add('KMAD')
 if re.search(r'\b(?:en\s+)?(?:mmad|m\s*mad|mdh|m\s*dh|millions de dirhams|millions de dh|mad million)\b',u):tokens.add('MDH')
 if re.search(r'\ben\s+(?:mad|dh|dirhams)\b',u):tokens.add('MAD')
 return next(iter(tokens)) if len(tokens)==1 else None
def rows(page):
 unit=page_unit(page)
 out=[]
 for line in page.splitlines():
  if len(line)>400:continue
  parts=re.split(r'\s{2,}',line.strip())
  if len(parts)<2:continue
  lab=norm(parts[0]).strip(' :*')
  k=next((k for k,v in FIELDS.items() if re.fullmatch(v,lab)),None)
  if not k:continue
  vals=[]
  for x in parts[1:]:
   n=number(x)
   if n is not None:vals.append(n)
   elif re.fullmatch(r'[-–—]|[-+]?\d+(?:[,.]\d+)?\s*%',x.strip()):continue
   else:break
  if not vals or len(vals)>6:continue
  if k in ('solvency','tier1'):continue # unambiguous % rows require a specific banking parser
  out.append({'field':k,'values':vals,'unit':unit,'scope_hint':'consolidated' if re.search(r'\b(?:consolide|consolides|consolidated)\b',norm(page)) else 'unknown','line':line.strip()[:300]})
 return out
def pdf_pages(b):
 if not b.startswith(b'%PDF-'):raise ValueError('réponse non PDF')
 with tempfile.TemporaryDirectory() as t:
  p=Path(t)/'source.pdf';p.write_bytes(b)
  v=subprocess.run(['pdftotext','-layout','-enc','UTF-8',str(p),'-'],capture_output=True,check=True,timeout=45).stdout.decode('utf-8')
  return v.split('\f')

def verified_quarter(d,pages):
 """Strict approved issuer layout, not a generic inference.
 VCN interim releases repeat stock of net debt in quarterly and YTD columns.
 The period and column order must be present in the same table heading.
 """
 if d['symbol']!='VCN':return []
 title=norm(d['title'])
 q=next((q for q in [1,2,3,4] if re.search(r'\b'+str(q)+r'(?:er|eme|e)\s+trimestre\s+20\d\d\b',title)),None)
 yr=re.search(r'trimestre\s+(20\d\d)',title)
 if not q or not yr:return []
 year=int(yr[1]);prior=year-1
 md={1:'31/03',2:'30/06',3:'30/09',4:'31/12'}[q]
 for i,page in enumerate(pages,1):
  n=norm(page)
  if not re.search(r'\bconsolide(?:s)?\b',n) or page_unit(page)!='MDH':continue
  # Require explicit current/prior YTD dates and matching quarter headers on one header line.
  pairs=[]
  for line in n.splitlines():
   a=re.search(r'\bt'+str(q)+r'\s*'+str(year)[2:]+r'\b',line)
   b=re.search(r'\bt'+str(q)+r'\s*'+str(prior)[2:]+r'\b',line)
   c=re.search(re.escape(md)+r'/(?:'+str(year)+r'|'+str(year)[2:]+r')\b',line)
   e=re.search(re.escape(md)+r'/(?:'+str(prior)+r'|'+str(prior)[2:]+r')\b',line)
   if a and b and c and e and a.start()<b.start()<c.start()<e.start():pairs.append(line)
  if len(pairs)!=1:continue
  accepted=[]
  for line in page.splitlines():
   parts=re.split(r'\s{2,}',line.strip())
   labels={'dette nette':'net_debt','dette nette consolidee':'net_debt','chiffres d affaires':'revenue','chiffre d affaires':'revenue','capex':'capex'}
   label=norm(parts[0]).replace("'",' ') if parts else ''
   k=labels.get(label)
   if not k:continue
   vals=[number(x) for x in parts[1:] if number(x) is not None]
   if len(vals)!=4 or k=='net_debt' and vals[:2]!=vals[2:]:continue
   period=f'{year}-{md[3:]}-{md[:2]}';pp=f'{prior}-{md[3:]}-{md[:2]}'
   accepted.append({'field':k,'period_end':period,'prior_period':pp,'value_mdh':vals[2],'prior_mdh':vals[3],'page':i,'unit':'MDH','scope':'consolidated','status':'documentary_verified','rule':'VCN_QUARTER_TABLE_V1'})
  if accepted and len({x['field'] for x in accepted})==len(accepted):return accepted

 return []

def pdf_ocr(b):
 # OCR is exclusively a readability fallback. OCR figures are not admitted.
 with tempfile.TemporaryDirectory() as t:
  p=Path(t)/'source.pdf';p.write_bytes(b)
  subprocess.run(['pdftoppm','-f','1','-l','2','-r','145','-png',str(p),str(Path(t)/'page')],check=True,capture_output=True,timeout=35)
  texts=[]
  for img in sorted(Path(t).glob('page-*.png')):
   v=subprocess.run(['tesseract',str(img),'stdout','-l','fra+eng'],capture_output=True,check=True,timeout=40)
   texts.append(v.stdout.decode('utf-8',errors='replace'))
  return [p for p in texts if len(re.findall(r'[A-Za-zÀ-ÿ]{3,}',p))>=15]

def audit(d,central):
 u=d['url'];result={**d,'status':'unread','candidates':[],'matched':[],'verified_facts':[],'parser_revision':38}
 try:
  b=get(u,30_000_000,True);result['sha256']=hashlib.sha256(b).hexdigest()
  pages=pdf_pages(b);result['page_count']=len(pages)
  # Only exact row labels, no assumptions about order of periods. Candidate values
  # remain unverified until matched to an already accepted central record.
  for i,page in enumerate(pages,1):
   for r in rows(page):
    rec={**r,'page':i}
    if len(result['candidates'])<60:result['candidates'].append(rec)
    if r['unit'] is None or r['scope_hint']!='consolidated':continue
    factor={'KMAD':.001,'MDH':1,'MAD':.000001}[r['unit']]
    for c in central:
     if c.get('scope')!='consolidated' or c.get('unit')!='M DH' or c.get('url','').split('#')[0]!=u.split('#')[0]:continue
     x=c.get(r['field'])
     if not isinstance(x,(float,int)) or isinstance(x,bool):continue
     if sum(abs(v*factor-x)<=max(.000001,abs(x)*1e-7) for v in r['values'])==1:
      a={'field':r['field'],'value_mdh':x,'period_end':c['period_end'],'page':i,'unit':r['unit'],'status':'central_value_found_in_pdf'}
      if a not in result['matched']:result['matched'].append(a)
  result['status']='read' if any(p.strip() for p in pages) else 'unreadable'
  if result['status']=='read':result['verified_facts']=verified_quarter(d,pages)
  else:
   ocr=pdf_ocr(b)
   if ocr:result['status']='read';result['ocr_only']=True;result['ocr_pages']=len(ocr)
 except Exception as e:result['status']='error';result['error']=str(e)[:160]
 return result
def discover(feed):
 selected={}
 for x in feed.get('publications',[]):
  u=x.get('url','');title=x.get('title','');s=symbol(title)
  if s and official(u) and re.search(r'resultat|indicateur|rapport financier|prospectus|document de reference',norm(title)) and not re.search(r'resultats techniques|resultats de l.introduction',norm(title)):
   selected[u]={'symbol':s,'url':u,'title':title,'published_on':x.get('published_on','')}
 for issuer,rr in feed.get('corporate_reports',{}).items():
  s=symbol(issuer)
  if not s:continue
  for r in rr:
   u=r.get('url','').split('#')[0];p=r.get('period_end','')
   if official(u) and u not in selected:selected[u]={'symbol':s,'url':u,'title':issuer+' - comptes consolidés','published_on':'','period_hint':p}
 # Explicit public prospectuses not yet represented by the main feed.
 for s,u,t in [('WTC','https://www.ammc.ma/sites/default/files/DR_WATEC%20S.A_038_2026_0.pdf','Watec – document de référence 2025/S1 2026'),('LPH','https://www.ammc.ma/sites/default/files/R%C3%A9sum%C3%A9_IPO_LPH_EN.pdf','Laprophan – résumé prospectus')]:
  selected.setdefault(u,{'symbol':s,'url':u,'title':t,'published_on':'2026-12-01' if s=='LPH' else '2026-12-01','seed':True})
  # The source date for seeds is not inferred.
  if selected[u].get('seed'):selected[u]['published_on']=''
 for u in ['https://www.ammc.ma/sites/default/files/CP_Vicenne_T3_26.pdf','https://www.ammc.ma/sites/default/files/CP_Vicenne_T2_26.pdf']:
  q=3 if 'T3' in u else 2
  selected.setdefault(u,{'symbol':'VCN','url':u,'title':f'Vicenne - indicateurs du {q}ème trimestre 2026','published_on':'','seed':True})
 return list(selected.values())
def run():
 feed=json.loads(get(FEED,8_000_000))
 if not isinstance(feed.get('publications'),list) or not isinstance(feed.get('corporate_reports'),dict):raise ValueError('source principale invalide')
 prior=json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
 old={d['url']:d for d in prior.get('documents',[])}
 targets=discover(feed)
 active_urls={x['url'] for x in targets}
 # Retain only documents in the financial scope of the discovery register.
 old={u:d for u,d in old.items() if u in active_urls}
 central={}
 for issuer,rs in feed['corporate_reports'].items():
  s=symbol(issuer)
  if s:central.setdefault(s,[]).extend(rs)
 # Ensure fresh discovery and cover all nine issuers; retry errors on future runs.
 active=sorted(targets,key=lambda d:(d['url'] not in old,old.get(d['url'],{}).get('status')!='read', bool(d.get('seed') or 'comptes consolidés' in d['title']), 'ammc.ma' in urlsplit(d['url']).netloc,d.get('published_on','') or d.get('period_hint','')),reverse=True)
 pending=[]
 for sym in ALIASES:
  ds=[d for d in active if d['symbol']==sym and (d['url'] not in old or old[d['url']].get('status')!='read' or (sym=='VCN' and 'trimestre' in norm(d['title']) and old[d['url']].get('parser_revision')!=38))]
  ds.sort(key=lambda d:(sym=='VCN' and ('T3' in d['url'] or 't2_26' in d['url'].lower()), old.get(d['url'],{}).get('status') in ['error','unreadable'],d['url'] not in old),reverse=True)
  pending.extend(ds[:3] if sym=='VCN' else ds[:2])
 if not pending:
  pending=active[:9]
 with ThreadPoolExecutor(max_workers=4) as pool:
  fresh=list(pool.map(lambda d:audit(d,central.get(d['symbol'],[])),pending))
 for d in fresh:
  prev=old.get(d['url'])
  if d['status']=='read' or not prev or prev.get('status')!='read':old[d['url']]=d
 # Keep successful prior records, not unbounded private or full text.
 docs=sorted(old.values(),key=lambda d:(d['symbol'],d.get('published_on',''),d['url']),reverse=True)[:180]
 now=dt.datetime.now(dt.timezone.utc).isoformat()
 obj={'schema':1,'checked_at':now,'source_checked_at':feed.get('checked_at'),'scope':'TEST_PUBLIC_PDF_AUDIT','documents':docs,'run':{'discovered':len(targets),'attempted':len(fresh),'read':sum(d['status']=='read' for d in fresh),'errors':sum(d['status']!='read' for d in fresh),'matched':sum(len(d['matched']) for d in fresh),'verified_facts':sum(len(d.get('verified_facts',[])) for d in docs), 'ocr_only':sum(bool(d.get('ocr_only')) for d in docs),'by_symbol':{s:sum(d['symbol']==s and d['status']=='read' for d in docs) for s in ALIASES}}}
 OUTPUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps(obj['run'],ensure_ascii=False))
def test():
 assert number('1 354,313')==1354.313
 assert number('—') is None
 assert not official('https://www.ammc.ma.evil.invalid/sites/default/files/a.pdf')
 assert page_unit('En KMAD\nChiffre d’affaires  244 911  272 404')=='KMAD'
 x=rows('Comptes consolidés en KMAD\nChiffre d’affaires  244 911  272 404\nEBE  64 388  83 411')
 assert x[0]['field']=='revenue' and x[0]['values']==[244911,272404] and x[1]['field']=='gross_operating_surplus'
 assert page_unit('En KMAD et MDH') is None
 assert symbol('Marsa Maroc - résultats')=='MSA'
 official_opener('https://www.casablanca-bourse.com/sites/default/files/a.pdf')
 d={'symbol':'VCN','title':'Vicenne - indicateurs du 2ème trimestre 2026'}
 p='Comptes consolidés en MDH\nT2 26  T2 25  30/06/2026  30/06/2025\nDette nette  -211  275  NS  -211  275  NS'
 assert verified_quarter(d,[p])[0]['value_mdh']==-211
 assert not verified_quarter(d,[p.replace('30/06/2025','31/12/2025')])
 assert not verified_quarter(d,[p.replace('-211  275  NS  -211','-211  275  NS  -210')])
 print('J38 tests: preuves financières, unités, dates et périmètre OK')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');a=p.parse_args();test() if a.test else run()
