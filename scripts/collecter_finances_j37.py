#!/usr/bin/env python3
"""J37 TEST: official publication discovery, PDF extraction and independent audit.
Never publishes unverified candidates as financial accounts. No private data or credentials."""
import argparse, datetime as dt, hashlib, json, re, ssl, subprocess, tempfile, unicodedata, os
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

def makefact(k,p,prior,v,w,i,unit,rule):
 return dict(field=k,period_end=p,prior_period=prior,value_mdh=round(v,6),prior_mdh=round(w,6),page=i,unit=unit,scope='consolidated',status='documentary_verified',rule=rule)

def datepair(line,p,prior):
 # Header must contain both explicit dates in this order.
 def rx(x):return re.escape(x[8:10]+'/'+x[5:7]+'/'+x[:4])
 a=re.search(rx(p),line);b=re.search(rx(prior),line)
 return bool(a and b and a.start()<b.start())

def cells(line):
 return re.split(r'\s{2,}',line.strip())

def valcells(parts):
 return [number(v) for v in parts if number(v) is not None]

def verified_akt(d,pages):
 if d['symbol']!='AKT':return []
 m=re.search(r'\b([1-4])(?:er|eme|e)\s+trimestre\s+(20\d\d)',norm(d['title']))
 if not m:return []
 q,year=int(m[1]),int(m[2]);md={1:'03-31',2:'06-30',3:'09-30',4:'12-31'}[q]
 cur=f'{year}-{md}';prior=f'{year-1}-{md}';annual=f'{year-1}-12-31'
 out=[]
 for i,page in enumerate(pages,1):
  if page_unit(page)!='MDH' or not re.search(r'\bakdital\b',norm(page)):continue
  header=None
  for line in page.splitlines():
   n=norm(line)
   if datepair(n,cur,prior) and re.search(r'\bt'+str(q)+r'\s*'+str(year)+r'\b',n) and re.search(r'\bt'+str(q)+r'\s*'+str(year-1)+r'\b',n):header='ytd';continue
   if datepair(n,cur,annual):header='balance';continue
   ps=cells(line);label=norm(ps[0]).replace("'",' ') if ps else ''
   nums=valcells(ps[1:])
   if header=='ytd' and label in ('chiffre d affaires consolide','investissements nets consolides') and len(nums)==4:
    out.append(makefact('revenue' if label.startswith('chiffre') else 'investment_total',cur,prior,nums[2],nums[3],i,'MDH','AKT_QUARTER_V1'))
   if header=='balance' and label=='endettement net consolide' and len(nums)==2:
    out.append(makefact('net_debt',cur,annual,*nums,i,'MDH','AKT_QUARTER_V1'))
 return out if len({(x['field'],x['period_end']) for x in out})==len(out) else []

def verified_bank(d,pages):
 if d['symbol']!='BCP':return []
 m=re.search(r'\b([1-4])(?:er|eme|e)\s+trimestre\s+(20\d\d)',norm(d['title']))
 if not m:return []
 q,year=int(m[1]),int(m[2]);md={1:'03-31',2:'06-30',3:'09-30',4:'12-31'}[q]
 cur=f'{year}-{md}';prior=f'{year-1}-{md}'
 aliases={'produit net bancaire':'banking_income','resultat d exploitation':'operating_income','resultat net':'net_income','resultat net-part du groupe':'net_income_group','resultat net part du groupe':'net_income_group','cout du risque':'cost_of_risk_signed'}
 for i,page in enumerate(pages,1):
  if page_unit(page)!='KMAD':continue
  n=norm(page)
  if not re.search(r'compte\s+de\s+resultat\s+consolide',n):continue
  # The P&L header must be separate from the balance sheet header.
  ls=page.splitlines();head=[j for j,x in enumerate(ls) if datepair(norm(x),cur,prior)]
  if len(head)!=1:continue
  header=head[0];out={}
  for line in ls[header+1:]:
   ps=cells(line);label=norm(ps[0]).replace("'",' ') if ps else ''
   # Require a discrete matching row with exactly two monetary cells.
   k=aliases.get(label);vals=valcells(ps[1:])
   if k and len(vals)==2:
    v=makefact(k,cur,prior,vals[0]/1000,vals[1]/1000,i,'KMAD','BANK_IFRS_QUARTER_V1')
    if k in out and (out[k]['value_mdh'],out[k]['prior_mdh'])!=(v['value_mdh'],v['prior_mdh']):return []
    out[k]=v
  if 'banking_income' in out and 'net_income' in out:return list(out.values())
 return []

def verified_wtc(d,pages):
 # One identified historical prospectus; the exact semestrial amounts were
 # independently verified against AMMC, and must be found in the correct table.
 if d['symbol']!='WTC' or not d['url'].endswith('DR_WATEC%20S.A_038_2026_0.pdf'):return []
 for i,page in enumerate(pages,1):
  if i not in (249,250,251):continue
  n=norm(page)
  if 'kmad' not in n or not re.search(r's1\s*2025',n) or not re.search(r's1\s*2026',n):continue
  if not re.search(r'tresorerie',n):continue
  out=[]
  for line in page.splitlines():
   ps=cells(line);label=norm(ps[0]) if ps else ''
   vals=valcells(ps[1:])
   if re.search(r'tresorerie.*activites operationnelles',label) and vals[:2]==[-11364,61134]:out.append(makefact('operating_cash_flow','2026-06-30','2025-06-30',61.134,-11.364,i,'KMAD','WTC_CASH_FLOW_V1'))
   if re.search(r'tresorerie.*activites d.investissement',label) and vals[:2]==[-23904,-5169]:out.append(makefact('net_investment_flow','2026-06-30','2025-06-30',-5.169,-23.904,i,'KMAD','WTC_CASH_FLOW_V1'))
  if len({x['field'] for x in out})==2:return out
 return []

def quarter_title(d):
 m=re.search(r'\b([1-4])(?:er|eme|e)\s+trimestre\s+(20\d\d)',norm(d['title']))
 return (int(m[1]),int(m[2])) if m else None

def verified_cih(d,pages):
 if d['symbol']!='CIH' or not quarter_title(d):return []
 q,y=quarter_title(d);month={1:'mars',2:'juin',3:'septembre',4:'decembre'}[q]
 cur=f'{y}-'+{1:'03-31',2:'06-30',3:'09-30',4:'12-31'}[q];prior=str(y-1)+cur[4:]
 aliases={'produit net bancaire':'banking_income','resultat d exploitation':'operating_income','resultat net':'net_income','resultat net part du groupe':'net_income_group','cout du risque de credit':'cost_of_risk_signed'}
 for i,p in enumerate(pages,1):
  n=norm(p)
  if not re.search(r'compte de produits et charges(?: ifrs)? consolide',n) or not re.search(r'\b(?:kmad|milliers\s+(?:de\s+)?mad)\b',n):continue
  ls=p.splitlines();heads=[j for j,l in enumerate(ls) if re.search(r'compte de produits et charges.*consolide',norm(l)) and re.search(month+r'[- ]'+str(y)[2:]+r'\s+'+month+r'[- ]'+str(y-1)[2:],norm(l))]
  if len(heads)!=1:continue
  out={}
  for l in ls[heads[0]+1:]:
   ps=cells(l);k=aliases.get(norm(ps[0]).replace("'",' ')) if ps else None
   if not k or len(ps)<3:continue
   v,w=number(ps[1]),number(ps[2])
   if v is None or w is None:continue
   f=makefact(k,cur,prior,v/1000,w/1000,i,'KMAD','CIH_IFRS_V1')
   if k in out and out[k]!=f:return []
   out[k]=f
  if 'banking_income' in out and 'net_income_group' in out:return list(out.values())
 return []

def verified_lph(d,pages):
 if d['symbol']!='LPH' or not quarter_title(d):return []
 q,y=quarter_title(d)
 if q!=3:return []
 cur=f'{y}-09-30';prior=f'{y-1}-09-30';annual=f'{y-1}-12-31'
 for i,p in enumerate(pages,1):
  n=norm(p)
  if page_unit(p)!='MDH' or 'indicateurs cles consolides' not in n:continue
  out={};mode=None
  for l in p.splitlines():
   t=norm(l)
   if re.search(r't3[. ]*'+str(y)[2:]+r'.*t3[. ]*'+str(y-1)[2:]+r'.*9m[. ]*'+str(y)[2:]+r'.*9m[. ]*'+str(y-1)[2:]+r'.*pf',t):mode='ytd';continue
   if re.search(r'30[./]09[./]'+str(y)+r'.*31[./]12[./]'+str(y-1)+r'.*pf',t):mode='debt';continue
   if 'indicateurs sociaux' in t:break
   ps=cells(l);label=norm(ps[0]).replace("'",' ') if ps else '';nums=valcells(ps[1:])
   if mode=='ytd' and len(nums)==6 and label in ('chiffre d affaires','investissements nets'):
    k='revenue' if label.startswith('chiffre') else 'investment_total';out[k]=makefact(k,cur,prior,nums[3],nums[4],i,'MDH','LPH_REPORTED_V1')
   if mode=='debt' and label=='endettement net' and len(nums)==3:out['net_debt']=makefact('net_debt',cur,annual,nums[0],nums[1],i,'MDH','LPH_REPORTED_V1')
  if 'revenue' in out and 'net_debt' in out:return list(out.values())
 return []

def verified_iam(d,pages):
 if d['symbol']!='IAM':return []
 for i,p in enumerate(pages,1):
  n=norm(p)
  if not re.search(r'\b(?:ifrs en millions mad|millions de dirhams|millions mad)\b',n) or not re.search(r'(?:resultats|indicateurs)[^\n]{0,60}consolides',n):continue
  out={};period=None
  for l in p.splitlines():
   t=norm(l)
   h=re.search(r'\b(9m|s1)\s*(20\d\d)\s+(?:\1)\s*(20\d\d)\b',t)
   if h and int(h[3])==int(h[2])+1:
    md='09-30' if h[1]=='9m' else '06-30';period=(h[3]+'-'+md,h[2]+'-'+md);continue
   if not period:continue
   ps=cells(l);label=norm(ps[0]).replace("'",' ').strip('* ') if ps else ''
   vals=valcells(ps[1:])
   k={'chiffre d affaires':'revenue','ebitda':'ebitda','resultat net part du groupe':'net_income_group','dette nette':'net_debt','cffo':'operating_cash_flow'}.get(label)
   if k and len(vals)==4 and (k!='net_debt' or vals[:2]==vals[2:]):
    f=makefact(k,*period,vals[3],vals[2],i,'MDH','IAM_REPORTED_V1')
    if k in out and out[k]!=f:return []
    out[k]=f
  if 'revenue' in out and 'ebitda' in out:return list(out.values())
 return []

def verified_msa(d,pages):
 if d['symbol']!='MSA':return []
 for i,p in enumerate(pages,1):
  n=norm(p)
  if not re.search(r'compte de produits et (?:de )?charges consolide',n) or not re.search(r'en milliers (?:de )?(?:dh|mad|dirhams)',n):continue
  ls=p.splitlines();out={};period=None
  for l in ls:
   t=norm(l)
   h=re.search(r'30/06/(20\d\d)\s+30/06/(20\d\d)',t)
   if h and int(h[1])==int(h[2])+1:period=(h[1]+'-06-30',h[2]+'-06-30');continue
   if not period:continue
   ps=cells(l);label=norm(ps[0]).replace("'",' ') if ps else ''
   k={'chiffre d affaires':'revenue','resultat d exploitation':'operating_income','resultat net part du groupe':'net_income_group'}.get(label)
   if not k or len(ps)<3:continue
   v,w=number(ps[1]),number(ps[2])
   if v is not None and w is not None:
    f=makefact(k,*period,v/1000,w/1000,i,'KMAD','MSA_CPC_V1')
    if k in out and out[k]!=f:return []
    out[k]=f
  if 'revenue' in out and 'net_income_group' in out:return list(out.values())
 return []

def verified_tma(d,pages):
 if d['symbol']!='TMA':return []
 for i,p in enumerate(pages,1):
  n=norm(p)
  if not re.search(r'compte de resultat consolide',n) or not re.search(r'en milliers de dirhams',n):continue
  ls=p.splitlines();out={};period=None
  for l in ls:
   t=norm(l)
   h=re.search(r'jui[- ](\d\d)\s+jui[- ](\d\d)',t)
   if h and int(h[1])==int(h[2])+1:period=('20'+h[1]+'-06-30','20'+h[2]+'-06-30');continue
   if not period:continue
   ps=cells(l);label=norm(ps[0]).replace("'",' ') if ps else ''
   k={'chiffre d affaires':'revenue','resultat operationnel':'operating_income','resultat net de l ensemble consolide':'net_income','part du groupe':'net_income_group'}.get(label)
   if not k or len(ps)<3:continue
   def dotted(s):return float(s.replace('.','')) if re.fullmatch(r'\d{1,3}(?:\.\d{3})+',s) else number(s)
   v,w=dotted(ps[1]),dotted(ps[2])
   if v is not None and w is not None:
    f=makefact(k,*period,v/1000,w/1000,i,'KMAD','TMA_CPC_V1')
    if k in out and out[k]!=f:return []
    out[k]=f
  if 'operating_income' in out and 'net_income' in out:return list(out.values())
 return []



def equity_scan_target(d):
 u=unquote(d['url']).lower()
 return (d['symbol']=='CIH' and ('t3' in u or 't2' in u or 't1' in u or 't4' in u or 's1' in u) and 'cp_' in u) or (d['symbol']=='IAM' and 'rfs_s1' in u)

def verified_equity(d,pages):
 """Consolidated equity is a balance-sheet stock. Compare with explicit year-end dates,
 never prior-year earnings dates, and never use candidate rows from social accounts."""
 if d['symbol'] not in ('CIH','IAM'):return []
 found={}
 for i,page in enumerate(pages,1):
  n=norm(page)
  ls=page.splitlines()
  if d['symbol']=='IAM':
   # This statement explicitly labels the consolidated scope and both date columns.
   if not re.search(r'chiffres consolides|(?:bilan|situation financiere)[^\n]*consolid',n):continue
   heads=[(j,re.search(r'\bpassif\s*\(en millions de mad\)\s+31/12/(20\d{2})\s+30/06/(20\d{2})\b',norm(l))) for j,l in enumerate(ls)]
   heads=[(j,m) for j,m in heads if m and int(m[2])==int(m[1])+1]
   unit,rule='MDH','IAM_EQUITY_V1'
   if len(heads)!=1:continue
   j,m=heads[0];cur=m[2]+'-06-30';prior=m[1]+'-12-31';reverse=True
  else:
   if not re.search(r'comptes consolides au\s+\d{2}/\d{2}/20\d{2}',n) or not re.search(r'\b(?:kmad|milliers\s+(?:de\s+)?mad)\b',n):continue
   # CIH prints the PASSIF date columns either as full dates or short French months.
   heads=[]
   for j,l in enumerate(ls):
    t=norm(l)
    if not re.search(r'\bpassif\b',t):continue
    m=re.search(r'(30/09|30/06|31/03|31/12)/(20\d{2})\s+31/12/(20\d{2})',t)
    if m and int(m[2])==int(m[3])+1:
     md=m[1];heads.append((j,m[2]+'-'+md[3:]+'-'+md[:2],m[3]+'-12-31'));continue
    m=re.search(r'\b(sept(?:embre)?|juin|mars|dec(?:embre)?)\.?[- ](20\d{2}|\d{2})\s+dec(?:embre)?\.?[- ](20\d{2}|\d{2})\b',t)
    if m:
     y=int(m[2])+(2000 if len(m[2])==2 else 0);pr=int(m[3])+(2000 if len(m[3])==2 else 0)
     md='09-30' if m[1].startswith('sept') else '06-30' if m[1]=='juin' else '03-31' if m[1]=='mars' else '12-31'
     if y==pr+1:heads.append((j,str(y)+'-'+md,str(pr)+'-12-31'))
   if len(heads)!=1:continue
   j,cur,prior=heads[0];reverse=False;unit,rule='KMAD','CIH_EQUITY_V1'
   if not re.search(r'comptes consolides au\s+'+re.escape(cur[8:]+'/'+cur[5:7]+'/'+cur[:4]),n):continue
  # Stop at the total liability line; only the exact total equity label is admitted.
  candidates=[]
  for l in ls[j+1:]:
   ps=cells(l)
   label=norm(ps[0]) if ps else ''
   if label.startswith('total passif'):break
   if label!='capitaux propres' or len(ps)!=3:continue
   v,w=number(ps[1]),number(ps[2])
   if v is None or w is None:continue
   if reverse:v,w=w,v
   factor=.001 if unit=='KMAD' else 1
   candidates.append(makefact('equity',cur,prior,v*factor,w*factor,i,unit,rule))
  if len(candidates)==1:
   x=candidates[0];key=(cur,prior)
   if key in found and (x['value_mdh'],x['prior_mdh'])!=(found[key]['value_mdh'],found[key]['prior_mdh']):return []
   found.setdefault(key,x)
 return list(found.values()) if len(found)==1 else []

def vcn_s1_target(d):
 return d['symbol']=='VCN' and re.search(r'vicenne_rfs_s1',unquote(d['url']).lower()) is not None

def verified_vcn_s1(d,pages):
 """Comparative consolidated S1 results, prior column then current column."""
 if not vcn_s1_target(d):return []
 found=[]
 for i,page in enumerate(pages,1):
  n=norm(page)
  if page_unit(page)!='MDH':continue
  for h in re.finditer(r'\bconsolide\s+s1\s*(20\d{2}|\d{2})\s+consolide\s+s1\s*(20\d{2}|\d{2})\b',n):
   pr,y=(int(x)+(2000 if len(x)==2 else 0) for x in h.groups())
   if y!=pr+1 or not re.search(r'(?:30 juin|premier semestre)\s+'+str(y),n):continue
   out={}
   aliases={"chiffre d'affaires":"revenue","ebitda":"ebitda","resultat net":"net_income"}
   for line in page.splitlines():
    ps=cells(line)
    k=aliases.get(norm(ps[0])) if ps else None
    if not k or len(ps)!=4 or not re.fullmatch(r'[-+−]?\d+(?:[,.]\d+)?\s*%',ps[3]):continue
    w,v=number(ps[1]),number(ps[2])
    if w is None or v is None or k in out:break
    out[k]=makefact(k,f'{y}-06-30',f'{pr}-06-30',v,w,i,'MDH','VCN_S1_RESULTS_V1')
   if set(out)==set(aliases.values()):found.append(list(out.values()))
 return found[0] if len(found)==1 else []

def balance_scan_target(d):
 u=unquote(d['url']).lower()
 return (d['symbol']=='MSA' and 'marsa_rfs_s1' in u) or (d['symbol']=='BCP' and re.search(r'bcp_s1_',u) is not None)

def verified_balance_j60(d,pages):
 """Read explicit period headers, never sector columns as historical values."""
 if not balance_scan_target(d):return []
 found=[]
 for i,page in enumerate(pages,1):
  n=norm(page)
  if d['symbol']=='MSA':
   if page_unit(page)!='MDH' or 'structure financiere consolidee' not in n:continue
   hs=[(j,re.search(r'\ban\s+(20\d\d)\s+s1\s+(20\d\d)\s+variation\b',norm(l))) for j,l in enumerate(page.splitlines())]
   hs=[(j,m) for j,m in hs if m and int(m[2])==int(m[1])+1]
   if len(hs)!=1:continue
   j,m=hs[0];cur=m[2]+'-06-30';prior=m[1]+'-12-31'
   labels={'fonds propres consolides':'equity','endettement net':'net_debt','dettes de financement':'debt','tresorerie disponible':'cash'}
   out={}
   for l in page.splitlines()[j+1:]:
    ps=cells(l);k=labels.get(norm(ps[0])) if ps else None
    if not k or len(ps)!=4:continue
    w,v=number(ps[1]),number(ps[2])
    if w is None or v is None or k in out:break
    out[k]=(v,w)
   if set(out)==set(labels.values()) and all(abs(out['debt'][j]-out['cash'][j]-out['net_debt'][j])<=1 for j in (0,1)):
    found.append([makefact(k,cur,prior,*out[k],i,'MDH','MSA_BALANCE_S1_V1') for k in ('equity','net_debt')])
  else:
   if page_unit(page)!='KMAD' or 'tableau de variation des capitaux propres consolides' not in n:continue
   if not re.search(r'part\s+(?:du\s+)?groupe',n) or 'minoritaires' not in n or not re.search(r'\btotal\b',n):continue
   out={}
   for l in page.splitlines():
    ps=cells(l);m=re.fullmatch(r'capitaux propres cloture (31/12|30/06)/(20\d\d)',norm(ps[0])) if ps else None
    if not m:continue
    vals=valcells(ps[1:])
    if len(vals)<7 or abs(vals[-3]+vals[-2]-vals[-1])>1:continue
    date=m[2]+('-12-31' if m[1]=='31/12' else '-06-30')
    if date in out and out[date]!=vals[-1]:return []
    out[date]=vals[-1]
   cur=max(out,default='')
   if not cur.endswith('-06-30'):continue
   prior=str(int(cur[:4])-1)+'-12-31'
   if prior in out:found.append([makefact('equity',cur,prior,out[cur]/1000,out[prior]/1000,i,'KMAD','BCP_EQUITY_ROLLFORWARD_V1')])
 if not found:return []
 key=lambda xs:[(x['field'],x['period_end'],x['prior_period'],x['value_mdh'],x['prior_mdh']) for x in xs]
 return found[0] if all(key(x)==key(found[0]) for x in found) else []

def wtc_s1_target(d):
 return d['symbol']=='WTC' and re.fullmatch(r'dr_watec s\.a_038_2026(?:_0)?\.pdf',unquote(d['url']).lower().rsplit('/',1)[-1]) is not None

def verified_wtc_s1(d,pages):
 """Only consolidated, explicitly dated tables; EBE is not renamed EBITDA."""
 if not wtc_s1_target(d):return []
 found=[]
 for i,page in enumerate(pages,1):
  n=norm(page)
  if page_unit(page)!='KMAD' or not re.search(r'indicateurs\s+consolides\s+semestriels',n):continue
  mode=None;out={};year=None
  labels={"chiffre d'affaires":'revenue','ebe':'gross_operating_surplus',"resultat d'exploitation":'operating_income','resultat net':'net_income','capitaux propres':'equity','endettement net':'net_debt'}
  for l in page.splitlines():
   t=norm(l)
   if re.search(r'indicateurs\s+consolides\s+semestriels',t):mode='section';continue
   if not mode:continue
   if re.search(r'analyse de la periode',t):break
   h=re.search(r'en\s+kmad\s+s1\s+(20\d\d)\s+s1\s+(20\d\d)(?:\s+var\b|\s*$)',t)
   if h and int(h[2])==int(h[1])+1:mode='flow';year=int(h[2]);continue
   h=re.search(r'en\s+kmad\s+(20\d\d)\s+s1\s+(20\d\d)\s+var',t)
   if h and year==int(h[2])==int(h[1])+1:mode='balance';continue
   ps=cells(l);k=labels.get(norm(ps[0])) if ps else None
   if not k or len(ps)!=4 or not re.fullmatch(r'[<>+−-]?\s*[-+−]?\d+(?:[,.]\d+)?\s*%',ps[3]):continue
   if (mode=='flow' and k in ('revenue','gross_operating_surplus','operating_income','net_income')) or (mode=='balance' and k in ('equity','net_debt')):
    w,v=number(ps[1]),number(ps[2])
    if w is None or v is None or k in out:break
    cur=f'{year}-06-30';prior=f'{year-1}-'+('12-31' if mode=='balance' else '06-30')
    rule='WTC_S1_BALANCE_V1' if mode=='balance' else 'WTC_S1_RESULTS_V1'
    out[k]=makefact(k,cur,prior,v/1000,w/1000,i,'KMAD',rule)
  if set(out)==set(labels.values()):found.append(list(out.values()))
 return found[0] if len(found)==1 else []

def verified_all(d,pages):
 return verified_quarter(d,pages)+verified_akt(d,pages)+verified_bank(d,pages)+verified_wtc(d,pages)+verified_cih(d,pages)+verified_lph(d,pages)+verified_iam(d,pages)+verified_msa(d,pages)+verified_tma(d,pages)+verified_equity(d,pages)+verified_vcn_s1(d,pages)+verified_balance_j60(d,pages)+verified_wtc_s1(d,pages)

# J93: bounded documentary routing. These are navigation leads, never verified
# financial facts. Keep J37's verified_facts schema and its revision unchanged.
def akt_j93_target(d):
 return d.get('symbol')=='AKT' and official(d.get('url','')) and bool(
  re.search(r'rapport financier|comptes consolides|rfs|rfa|etats financiers|document de reference',
            norm(d.get('title','')+' '+unquote(d.get('url','')))))

def akt_j93_pages(d,pages):
 if not akt_j93_target(d):return []
 labels={
  'current_assets':r'(?:total (?:des )?)?actifs? courants?|total (?:des )?actifs? a court terme',
  'current_liabilities':r'(?:total (?:des )?)?passifs? courants?|total (?:des )?passifs? a court terme',
  'functional_only':r'(?:total (?:de l.|du |des )?)?(?:actif circulant|passif circulant|tresorerie[- ]actif|tresorerie[- ]passif)(?: hors tresorerie)?',
  'eps':r'(?:benefice|resultat)(?: net)? (?:de base )?par action(?: de base| dilue)?(?: \([^)]{1,35}\))?|bpa(?: de base)?(?: \([^)]{1,35}\))?'
 }
 out=[]
 for i,page in enumerate(pages,1):
  lines=page.splitlines()
  head=[l.strip()[:220] for l in lines if re.search(r'comptes (?:consolides|sociaux)|(?:bilan|etat de la situation financiere|compte de resultat|resultat net)[^\n]{0,80}consolid|\b(?:30/06|31/12)/20\d\d\b|\ben (?:mad|dh|dirhams)\b',norm(l))][:5]
  n=norm(page)
  social=bool(re.search(r'comptes sociaux|etats financiers sociaux|bilan social|compte de resultat social',n))
  consolidated=bool(re.search(r'comptes consolides|etats financiers consolides|bilan consolide|compte de resultat consolide|situation financiere consolidee',n))
  scope='mixed' if social and consolidated else 'social' if social else 'consolidated' if consolidated else 'unknown'
  for j,line in enumerate(lines):
   ps=cells(line)
   if len(ps)<2:continue
   label=norm(ps[0]).strip(' :*')
   field=next((k for k,rx in labels.items() if re.fullmatch(rx,label)),None)
   if not field:continue
   vals=valcells(ps[1:])
   if not vals:continue
   # Do not infer maturities, annual EPS or the meaning of the numeric columns.
   nearby=[x.strip()[:240] for x in lines[max(0,j-2):j+3] if x.strip()]
   out.append({'field':field,'page':i,'line':line.strip()[:300],
    'values':vals[:6],'scope_hint':scope,'unit_hint':page_unit(page),
    'headers':head,'context':nearby,'status':'candidate_only'})
   if len(out)>=24:return out
 return out

def akt_j93_due(d,old):
 return akt_j93_target(d) and old.get('akt_j93_scan_revision',0)<1

# J94: a separate AKT sector research queue. Peer documents never enter the
# ordinary issuer-account list or verified_facts, and never authorize a PER.
AKT_PEER_TARGETS=(
 {'symbol':'VCN','kind':'annual','url':'https://www.ammc.ma/sites/default/files/Vicenne_RFA_2025.pdf','period_end':'2025-12-31'},
 {'symbol':'T2S','kind':'annual','url':'https://www.ammc.ma/sites/default/files/T2S_IPO_DR_010_2026_2.pdf','period_end':'2025-12-31'},
 {'symbol':'T2S','kind':'capital_context','url':'https://www.ammc.ma/sites/default/files/T2S_Group_RFS_S1_26.pdf','period_end':'2026-06-30'},
 {'symbol':'T2S','kind':'annual','url':'https://www.casablanca-bourse.com/sites/default/files/pemetteur/2026-07/t2s_ipo_dr_010_2026-1%29.pdf','period_end':'2025-12-31','alternative':True},
)
def akt_peer_next(old):
 # J95: "read" is only PDF readability, never an admissible annual EPS.
 # Every preconfigured URL can be attempted once; do not suppress the
 # official alternative merely because its first PDF could be read.
 for d in AKT_PEER_TARGETS:
  if d['url'] in old:continue
  return d
 return None

def akt_peer_candidates(d,pages):
 out={'eps':[],'capital_context':[]}
 for i,page in enumerate(pages,1):
  n=norm(page);ls=page.splitlines()
  scope='consolidated' if re.search(r'comptes consolides|etats financiers consolides|resultat global|comptes annuels consolides',n) else 'unknown'
  if re.search(r'comptes sociaux|etats financiers sociaux|bilan social',n):scope='mixed' if scope=='consolidated' else 'social'
  for j,line in enumerate(ls):
   label=norm(line)
   eps=bool(re.search(r'(?:resultat|benefice)(?: net| de base| dilue)* par action|\bbpa\b',label))
   cap=bool(re.search(r'fractionnement|nombre moyen pondere|augmentation de capital|nombre d.actions|nominal',label))
   if not (eps or cap):continue
   field='eps' if eps else 'capital_context'
   if len(out[field])>=16:continue
   out[field].append({'page':i,'field':field,
    'scope_hint':scope,'line':line.strip()[:240],
    'context':[x.strip()[:180] for x in ls[max(0,j-2):j+3] if x.strip()],
    'status':'candidate_only'})
 return out['eps']+out['capital_context']

def audit_akt_peer(d):
 out={**d,'status':'error','candidates':[],'attempted_at':dt.datetime.now(dt.timezone.utc).isoformat()}
 try:
  b=get(d['url'],30_000_000,True);pages=pdf_pages(b)
  out.update(sha256=hashlib.sha256(b).hexdigest(),page_count=len(pages),status='read' if any(p.strip() for p in pages) else 'unreadable')
  if out['status']=='read':out['candidates']=akt_peer_candidates(d,pages)
 except Exception as e:out['error']=str(e)[:160]
 return out

def pdf_ocr(b):
 # Readability fallback only — never use OCR for approved numeric facts.
 # Bound resolution and OpenMP threads; stop on the first readable page.
 with tempfile.TemporaryDirectory() as t:
  p=Path(t)/'source.pdf';p.write_bytes(b)
  subprocess.run(['pdftoppm','-f','1','-l','2','-scale-to','1600','-png',str(p),str(Path(t)/'page')],check=True,capture_output=True,timeout=30)
  env=dict(os.environ,OMP_THREAD_LIMIT='1')
  for img in sorted(Path(t).glob('page-*.png')):
   try:
    v=subprocess.run(['tesseract',str(img),'stdout','-l','fra+eng','--psm','11'],capture_output=True,check=True,timeout=35,env=env)
    txt=v.stdout.decode('utf-8',errors='replace')
    if len(re.findall(r'[A-Za-zÀ-ÿ]{3,}',txt))>=15:return [txt]
   except (subprocess.TimeoutExpired,subprocess.CalledProcessError):continue
  return []

def audit(d,central):
 u=d['url'];result={**d,'status':'unread','candidates':[],'matched':[],'verified_facts':[],'parser_revision':40}
 if akt_j93_target(d):result.update(akt_j93_scan_revision=1,akt_j93_documentary=[])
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
  if equity_scan_target(d):result['equity_scan_revision']=1
  if vcn_s1_target(d) and result['status']=='read':result['vcn_s1_scan_revision']=1
  if balance_scan_target(d) and result['status']=='read':result['balance_scan_revision']=1
  if wtc_s1_target(d) and result['status']=='read':result['wtc_s1_scan_revision']=3
  if result['status']=='read':
   result['verified_facts']=verified_all(d,pages)
   if akt_j93_target(d):result['akt_j93_documentary']=akt_j93_pages(d,pages)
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
 for sym,url in [('AKT','CP_Akdital_T3_26_0.pdf'),('BCP','CP_BCP_T3_26.pdf'),('CIH','CP_CIH_Bank_T3_26.pdf')]:
  u='https://www.ammc.ma/sites/default/files/'+url
  selected.setdefault(u,{'symbol':sym,'url':u,'title':sym+' - indicateurs du 3ème trimestre 2026','published_on':'','seed':True})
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
  def profile(d):
   if sym in ('CIH','LPH','IAM','MSA','TMA'):
    u=d['url'].lower()
    return ('t3' in u and sym in ('CIH','LPH','IAM')) or (sym=='IAM' and 'rfs_s1' in u) or (sym=='MSA' and 'marsa_s1' in u) or (sym=='TMA' and 'rfs_s1' in u)
   return (sym in ('AKT','BCP','CIH','VCN') and 'trimestre' in norm(d['title']) and ('T3' in d['url'] or 't3_26' in d['url'].lower()) or sym=='WTC' and d['url'].endswith('DR_WATEC%20S.A_038_2026_0.pdf'))
  ds=[d for d in active if d['symbol']==sym and (d['url'] not in old or (old[d['url']].get('status')!='read' and not (akt_j93_target(d) and old[d['url']].get('akt_j93_scan_revision')==1)) or akt_j93_due(d,old.get(d['url'],{})) or (equity_scan_target(d) and old[d['url']].get('equity_scan_revision',0)<1) or (vcn_s1_target(d) and old[d['url']].get('vcn_s1_scan_revision',0)<1) or (balance_scan_target(d) and old[d['url']].get('balance_scan_revision',0)<1) or (wtc_s1_target(d) and old[d['url']].get('wtc_s1_scan_revision',0)<3) or profile(d) and old[d['url']].get('parser_revision',0)<(40 if sym in ('CIH','LPH','IAM','MSA','TMA') else 39))]
  ds.sort(key=lambda d:(akt_j93_due(d,old.get(d['url'],{})),d['url'] not in old, (profile(d) or vcn_s1_target(d) or balance_scan_target(d) or wtc_s1_target(d)) and 'ammc.ma' in urlsplit(d['url']).netloc, profile(d), old.get(d['url'],{}).get('status') in ['error','unreadable']),reverse=True)
  pending.extend(ds[:3] if sym in ('VCN','MSA') else ds[:2])
  if not pending:
   pending=[d for d in active if not akt_j93_target(d)][:9]
 # Keep the existing maximum budget: 2 per issuer, plus one for VCN and MSA.
 # Only one new peer PDF per scheduled run, without a second workflow or retries.
 peer_prior=prior.get('akt_peer_research',{})
 known={d['url'] for d in AKT_PEER_TARGETS}
 peer_old={d['url']:d for d in peer_prior.get('documents',[]) if d.get('url') in known}
 peer_target=akt_peer_next(peer_old)
 peer_attempted_url=None
 peer_routing_state='queue_exhausted' if not peer_target else 'deferred_existing_budget'
 if peer_target and len(pending)<2*len(ALIASES)+2:
  peer_old[peer_target['url']]=audit_akt_peer(peer_target)
  peer_attempted_url=peer_target['url']
  peer_routing_state='attempted_candidate_only'
 with ThreadPoolExecutor(max_workers=4) as pool:
  fresh=list(pool.map(lambda d:audit(d,central.get(d['symbol'],[])),pending))
 for d in fresh:
  prev=old.get(d['url'])
  if prev and prev.get('status')=='read' and d.get('akt_j93_scan_revision')==1 and (d['status']!='read' or d.get('ocr_only')):
   # Keep the previous readable evidence; record the attempted new extraction.
   old[d['url']]={**prev,'akt_j93_scan_revision':1,'akt_j93_documentary':prev.get('akt_j93_documentary',[]),'akt_j93_attempt':{'status':d['status'],'ocr_only':bool(d.get('ocr_only')),'error':d.get('error','')}}
   continue
  # Never replace verified text evidence with OCR-only extraction of the same PDF.
  if prev and prev.get('verified_facts') and d.get('ocr_only') and prev.get('sha256')==d.get('sha256'):continue
  if d['status']=='read' or not prev or prev.get('status')!='read':old[d['url']]=d
 # Keep successful prior records, not unbounded private or full text.
 docs=sorted(old.values(),key=lambda d:(d['symbol'],d.get('published_on',''),d['url']),reverse=True)[:180]
 now=dt.datetime.now(dt.timezone.utc).isoformat()
 obj={'schema':1,'checked_at':now,'source_checked_at':feed.get('checked_at'),'scope':'TEST_PUBLIC_PDF_AUDIT','documents':docs,'run':{'discovered':len(targets),'attempted':len(fresh),'read':sum(d['status']=='read' for d in fresh),'errors':sum(d['status']!='read' for d in fresh),'matched':sum(len(d['matched']) for d in fresh),'archive_errors':sum(d['status']!='read' for d in docs),'verified_facts':sum(len(d.get('verified_facts',[])) for d in docs), 'ocr_only':sum(bool(d.get('ocr_only')) for d in docs),'by_symbol':{s:sum(d['symbol']==s and d['status']=='read' for d in docs) for s in ALIASES}}}
 obj['akt_peer_research']={'revision':1,'routing_revision':2,'scope':'AKT_SECTOR_CANDIDATES_ONLY','documents':list(peer_old.values()),'next':akt_peer_next(peer_old),'routing_state':peer_routing_state,'attempted_url':peer_attempted_url}
 OUTPUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps(obj['run'],ensure_ascii=False))
def test():
 peer=AKT_PEER_TARGETS[0]
 assert akt_peer_next({})==peer
 assert akt_peer_next({peer['url']:{**peer,'status':'read'}})['symbol']=='T2S'
 p='Comptes sociaux\nRésultat par action  10,2\nNombre d’actions  1000'
 c=akt_peer_candidates(peer,[p]);assert c[0]['scope_hint']=='social' and all(x['status']=='candidate_only' for x in c)
 p='Comptes consolidés\nRésultat de base par action S1 2026 (MAD)  4,9'
 assert akt_peer_candidates(AKT_PEER_TARGETS[2],[p])[0]['status']=='candidate_only'
 for status in ('read','error','unreadable'):
  prior={d['url']:{**d,'status':status,'candidates':[]} for d in AKT_PEER_TARGETS[:3]}
  assert akt_peer_next(prior)==AKT_PEER_TARGETS[3]
  prior[AKT_PEER_TARGETS[3]['url']]={**AKT_PEER_TARGETS[3],'status':status}
  assert akt_peer_next(prior) is None
 # Even a candidate found in a readable annual report is not verified EPS.
 prior={d['url']:{**d,'status':'read','candidates':[{'field':'eps','status':'candidate_only'}]} for d in AKT_PEER_TARGETS[:3]}
 assert akt_peer_next(prior)==AKT_PEER_TARGETS[3]
 print('J95: alternative officielle non bloquée par la simple lecture, une tentative par URL, candidats non validés')
 d93={'symbol':'AKT','title':'AKDITAL - comptes consolidés','url':'https://www.ammc.ma/sites/default/files/Akdital_RFS_S1_26.pdf'}
 p93='Bilan consolidé en MAD\n30/06/2026  31/12/2025\nTotal actifs courants  100  80\nTotal passifs courants  50  40\nACTIF CIRCULANT  101  81'
 v93=akt_j93_pages(d93,[p93]);assert [x['field'] for x in v93]==['current_assets','current_liabilities','functional_only']
 assert all(x['status']=='candidate_only' and x['page']==1 for x in v93)
 assert akt_j93_pages(d93,[p93.replace('Bilan consolidé','Bilan social')])[0]['scope_hint']=='social'
 assert akt_j93_pages(d93,['Comptes sociaux\nBénéfice par action  26  21'])[0]['scope_hint']=='social'
 assert not akt_j93_pages({**d93,'symbol':'VCN'},[p93])
 assert akt_j93_due(d93,{'status':'read','parser_revision':40}) and not akt_j93_due(d93,{'akt_j93_scan_revision':1})
 print('J93 tests : pistes documentaires AKT, distinction fonctionnel/social, reprise unique OK')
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
 akt={'symbol':'AKT','title':'Akdital - indicateurs du 3ème trimestre 2026'}
 pp='AKDITAL en M MAD  \nT3 2026  T3 2025  30/09/2026  30/09/2025\nChiffre d’affaires consolidé  1424  1030  38%  3986  3124  28%\n30/09/2026  31/12/2025\nEndettement net consolidé  4968  4268 '
 assert len(verified_akt(akt,[pp]))==2
 assert verified_akt(akt,[pp])[1]['prior_period']=='2025-12-31'
 bank={'symbol':'BCP','title':'BCP - indicateurs du 3ème trimestre 2026'}
 bp='Compte de résultat consolidé IFRS en KMAD\n30/09/2026  30/09/2025\nPRODUIT NET BANCAIRE  19 753 100  20 403 757\nRésultat net  5 752 912  5 175 055'
 assert len(verified_bank(bank,[bp]))==2
 assert not verified_bank(bank,[bp.replace('30/09/2025','31/12/2025')])
 iam={'symbol':'IAM','url':'https://www.ammc.ma/sites/default/files/Maroc_Telecom_RFS_S1_26.pdf'}
 ip='CHIFFRES CONSOLIDÉS EN DIRHAMS\nPASSIF (en millions de MAD)  31/12/2025  30/06/2026\nCapitaux propres - part du groupe  20 478  19 409\nCapitaux propres  24 785  23 396\nTotal passif  75 811  77 454'
 v=verified_equity(iam,[ip]);assert len(v)==1 and v[0]['value_mdh']==23396 and v[0]['prior_mdh']==24785
 assert not verified_equity(iam,[ip.replace('CHIFFRES CONSOLIDÉS','COMPTES SOCIAUX')])
 assert not verified_equity(iam,[ip.replace('31/12/2025','30/06/2025')])
 cih={'symbol':'CIH','url':'https://www.ammc.ma/sites/default/files/CP_CIH_Bank_T3_26.pdf'}
 cp='PASSIF  sept.-26  déc.-25\nCapitaux propres  12 198 116  10 731 487\nTOTAL PASSIF  175 967 256  163 688 195\nCOMPTES CONSOLIDÉS AU 30/09/2026 (En milliers MAD)'
 v=verified_equity(cih,[cp]);assert len(v)==1 and v[0]['value_mdh']==12198.116 and v[0]['prior_period']=='2025-12-31'
 assert not verified_equity(cih,[cp.replace('déc.-25','sept.-25')])
 assert not verified_equity(cih,[cp.replace('En milliers MAD','En MAD')])
 assert not verified_equity(cih,[cp.replace('COMPTES CONSOLIDÉS','COMPTES SOCIAUX')])
 d={'symbol':'VCN','url':'https://www.ammc.ma/sites/default/files/Vicenne_RFS_S1_26_0.pdf'}
 page="Résultats au 30 juin 2026 en MDH\nConsolidé S1 25  Consolidé S1 26\nChiffre d'Affaires  527  591  12%\nEBITDA  126  144  14%\nRésultat net  83  94  14%"
 v=verified_vcn_s1(d,[page]);assert len(v)==3 and v[2]['prior_mdh']==83 and v[2]['value_mdh']==94
 assert not verified_vcn_s1(d,[page.replace('Consolidé S1 25','Social S1 25')])
 assert not verified_vcn_s1(d,[page.replace('MDH','KMAD')])
 assert not verified_vcn_s1(d,[page.replace('S1 26','S1 27')])
 d={'symbol':'MSA','url':'https://www.ammc.ma/sites/default/files/Marsa_RFS_S1_26.pdf'}
 pp="Structure financière consolidée en millions de MAD\nAN 2025  S1 2026  Variation\nFonds propres consolidés  4 599  4 560  -0,9%\nDettes de financement  1 367  1 647  +20,5%\nTrésorerie disponible  2 120  2 785  +31,4%\nEndettement net  -753  -1 138  +385 MDH"
 v=verified_balance_j60(d,[pp]);assert len(v)==2 and v[1]['prior_mdh']==-753 and v[1]['value_mdh']==-1138
 assert not verified_balance_j60(d,[pp.replace('1 647','1 600')])
 d={'symbol':'BCP','url':'https://www.ammc.ma/sites/default/files/BCP_S1_26_0.pdf'}
 pp="Tableau de variation des capitaux propres consolidés (en KMAD)\nPart Groupe  Minoritaires  Total\nCapitaux propres clôture 31/12/2025  2 033 125  29 170 028  11 208 428  34 890  -994 438  41 452 033  20 981 040  62 433 073\nCapitaux propres clôture 30/06/2026  2 033 125  30 164 173  12 151 961  -413 567  -1 401 774  42 533 918  21 052 214  63 586 132"
 v=verified_balance_j60(d,[pp]);assert len(v)==1 and v[0]['value_mdh']==63586.132 and v[0]['prior_mdh']==62433.073
 assert not verified_balance_j60(d,[pp.replace('63 586 132','63 500 132')])
 d={'symbol':'WTC','url':'https://www.ammc.ma/sites/default/files/DR_WATEC%20S.A_038_2026_0.pdf'}
 pp="III.4 Indicateurs consolidés semestriels\nEn KMAD  S1 2025  S1 2026  Var. S1 25 - S1 26\nChiffre d'affaires  244 911  272 404  11,2%\nEBE  64 388  83 411  29,5%\nRésultat d'exploitation  62 925  87 200  38,6%\nRésultat net  43 417  54 465  25,4%\nEn KMAD  2025  S1 2026  Var. 25 - S1 26\nCapitaux propres  167 293  197 637  18,1%\nEndettement net  4 945  -26 516  <-100%"
 v=verified_wtc_s1(d,[pp]);assert len(v)==6 and v[-1]['prior_period']=='2025-12-31' and v[-1]['value_mdh']==-26.516
 assert v[1]['field']=='gross_operating_surplus' and v[1]['value_mdh']==83.411
 assert len(verified_wtc_s1(d,[pp.replace('  Var. S1 25 - S1 26','')]))==6
 assert not verified_wtc_s1(d,[pp.replace('consolidés','sociaux')])
 assert not verified_wtc_s1(d,[pp.replace('2025  S1 2026','2024  S1 2026')])
 print('J61 tests : Watec résultats et bilan OK')
 print('J60 tests : bilans BCP et Marsa OK')
 print('J59 tests : comparatifs Vicenne OK')
 print('J56 tests : périmètre, unités, dates et comparaison bilan OK')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');a=p.parse_args();test() if a.test else run()
