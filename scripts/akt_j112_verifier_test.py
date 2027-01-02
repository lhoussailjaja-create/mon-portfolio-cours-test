#!/usr/bin/env python3
"""AKT TEST independent PDF verifier, phase 2: general liquidity and annual basic EPS.

Consumes j109_akt_test.review_queue() JSON. A new official PDF is opened only
for an eligible exact pair. No database credentials or writes. The verified
result is NOT a J109 receipt until a trusted server-side identity registers it.
Annual EPS requires a compatible official BVC capital bulletin, verified independently.
The actual server queue must supply its locator and the official closing date. Never infers values from OCR.
"""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, re, subprocess, tempfile, unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

HOSTS = {"ammc.ma", "www.ammc.ma", "casablanca-bourse.com", "www.casablanca-bourse.com"}
MAX_BYTES = 15 * 1024 * 1024
PERIOD = dt.date(2026, 6, 30)
TARGETS = {"current_assets", "current_liabilities"}
class Unverified(Exception): pass

def require(condition, reason):
    if not condition: raise Unverified(reason)

def normalize(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s.lower()).strip()

def valid_url(url):
    try:
        p = urlsplit(url)
        return p.scheme == "https" and p.hostname in HOSTS and p.port in (None,443) and not p.username and not p.password and not p.fragment and bool(p.path) and not any(c.isspace() for c in url)
    except (ValueError, TypeError):
        return False

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Unverified("REDIRECT_NOT_ALLOWED")

def fetch_pdf(url, sha):
    require(valid_url(url), "NON_OFFICIAL_URL")
    require(re.fullmatch(r"[0-9a-f]{64}", sha or ""), "INVALID_EXPECTED_SHA")
    request = Request(url, headers={"User-Agent": "AKT-TEST/1.0 (documentary verification)", "Accept": "application/pdf"})
    with build_opener(NoRedirect()).open(request, timeout=20) as r:
        require(r.status == 200 and valid_url(r.geturl()), "HTTP_OR_ORIGIN")
        data = r.read(MAX_BYTES + 1)
    require(0 < len(data) <= MAX_BYTES, "PDF_SIZE_LIMIT")
    require(data.startswith(b"%PDF-"), "NOT_PDF")
    require(hashlib.sha256(data).hexdigest() == sha, "PDF_SHA_CHANGED")
    return data

def page_text(pdf, page):
    require(isinstance(page, int) and 1<=page<=5000, "INVALID_PAGE")
    with tempfile.TemporaryDirectory() as tmp:
        file=Path(tmp)/"source.pdf"; file.write_bytes(pdf)
        proc=subprocess.run(["pdftotext","-f",str(page),"-l",str(page),"-layout",str(file),"-"],capture_output=True,timeout=15,check=False)
        require(proc.returncode==0, "PDF_TEXT_EXTRACTION_FAILED")
        text=proc.stdout.decode("utf-8",errors="replace")
    require(len(text.strip())>=100 and "\ufffd" not in text,"PDF_TEXT_UNREADABLE_NO_OCR")
    return text

# Strictly distinguish date columns and reject ambiguous typography.
DATE_2026 = re.compile(r"(?i)(?:30\s+juin\s+2026|30[./-]06[./-]2026)")
DATE_PREV = re.compile(r"(?i)(?:31\s+d[eé]cembre\s+2025|31[./-]12[./-]2025|30\s+juin\s+2025|30[./-]06[./-]2025)")
# Numeric cell must have an unambiguous French or integer representation.
NUM = re.compile(r"(?<![\w,.])[-+−]?(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:,\d+)?(?![\w,.])")
ROW_PATTERNS = {"current_assets":re.compile(r"(?i)^\s*(?:total\s+)?actifs?\s+courants?\s{2,}"),
                "current_liabilities":re.compile(r"(?i)^\s*(?:total\s+)?passifs?\s+courants?\s{2,}")}

def publication_in_pdf(first_page, hint, period=PERIOD):
    try: date=dt.date.fromisoformat(hint)
    except (ValueError,TypeError): raise Unverified("MISSING_PUBLICATION_DATE")
    require(period<=date<=dt.date.today(),"PUBLICATION_DATE_RANGE")
    # Require an explicit publication label, not an inferred date from a financial statement.
    normalized=normalize(first_page)
    mois=("janvier","fevrier","mars","avril","mai","juin","juillet","aout","septembre","octobre","novembre","decembre")
    forms=[date.strftime("%d/%m/%Y"),date.strftime("%d-%m-%Y"),f"{date.day} {mois[date.month-1]} {date.year}",f"{date.day:02d} {mois[date.month-1]} {date.year}"]
    require(any(re.search(r"(?:publie le|date de publication)\s*[:\-]?\s*"+re.escape(form)+r"(?!\d)", normalized) for form in forms),"PUBLICATION_NOT_EXPLICIT_IN_PDF")
    return date

def liquidity_extract(first_page, text, publication_hint):
    n=normalize(text)
    require("akdital" in normalize(first_page) and "akdital" in n,"ISSUER_NOT_EXPLICIT")
    require(re.search(r"(?:etat de la situation financiere|etat de situation financiere|bilan)\s+consolide",n),"CONSOLIDATED_STATEMENT_HEADING_MISSING")
    require(not re.search(r"bilan fonctionnel|comptes sociaux|bilan social|actif circulant|passif circulant",n),"FUNCTIONAL_OR_SOCIAL_AMBIGUITY")
    # Must be stated once, unambiguously; normalize to MDH exactly.
    candidates=[]
    if re.search(r"\ben millions? de (?:dirhams|mad)\b|\b(?:mdh|m mad)\b",n): candidates.append(Decimal(1))
    if re.search(r"\ben milliers? de (?:dirhams|mad)\b|\bkdh\b",n): candidates.append(Decimal("0.001"))
    if re.search(r"\ben (?:dirhams|mad)\b",n): candidates.append(Decimal("0.000001"))
    require(len(candidates)==1,"UNIT_MISSING_OR_AMBIGUOUS")
    multiplier=candidates[0]
    headers=[]
    lines=text.splitlines()
    for i,line in enumerate(lines):
        a=list(DATE_2026.finditer(line)); b=list(DATE_PREV.finditer(line))
        if len(a)==len(b)==1: headers.append((i,a[0],b[0]))
    require(len(headers)==1,"PERIOD_COLUMN_AMBIGUOUS")
    header_index,a,b=headers[0]
    require(a.start()<b.start(),"UNSUPPORTED_PERIOD_COLUMN_ORDER")
    # Right-aligned numeric columns: split at midpoint of the date right edges.
    boundary=(a.end()+b.end())/2
    rows={}
    excerpts=[]
    for field,pattern in ROW_PATTERNS.items():
        matches=[(i,l,pattern.match(l)) for i,l in enumerate(lines) if i>header_index and pattern.match(l)]
        require(len(matches)==1,"MISSING_OR_DUPLICATE_"+field.upper())
        _,line,m=matches[0]
        require("(" not in line[m.end():] and ")" not in line[m.end():],"UNSUPPORTED_NEGATIVE_FORMAT")
        cells=list(NUM.finditer(line,m.end()))
        require(len(cells)==2,"AMBIGUOUS_NUMERIC_CELLS_"+field.upper())
        require(not any(v.strip() for v in (line[m.end():cells[0].start()],line[cells[0].end():cells[1].start()],line[cells[1].end():])),"AMBIGUOUS_NUMERIC_CELLS_"+field.upper())
        require(cells[0].end()<boundary<cells[1].end(),"DATE_VALUE_ALIGNMENT_"+field.upper())
        require(abs(cells[0].end()-a.end())<=7 and abs(cells[1].end()-b.end())<=7,"DATE_VALUE_ALIGNMENT_"+field.upper())
        token=cells[0].group()
        try: value=Decimal(re.sub(r"\s","",token).replace(",", ".").replace("−","-"))*multiplier
        except InvalidOperation: raise Unverified("INVALID_NUMBER")
        require(value.is_finite() and Decimal(0)<=value<=Decimal("1000000000000"),"VALUE_RANGE")
        rows[field]=value; excerpts.append(line.strip())
    require(rows["current_liabilities"]>0,"NONPOSITIVE_LIABILITIES")
    date=publication_in_pdf(first_page,publication_hint)
    return rows,date,"\n".join([lines[header_index].strip(),*excerpts])


# Annual basic EPS: independently open annual consolidated financial statement
# and official BVC bulletin. No earnings/share-count inference.
BVC_HOSTS={"casablanca-bourse.com","www.casablanca-bourse.com"}
ANNUAL_DATE=re.compile(r"(?i)(?:31[./-]12[./-]((?:19|20)\d{2})|31\s+d[eé]cembre\s+((?:19|20)\d{2}))")
BASIC_EPS=re.compile(r"(?i)^\s*(?:r[eé]sultat|b[eé]n[eé]fice)(?:\s+net)?\s+(?:de\s+base\s+par\s+action|par\s+action\s+de\s+base)(?:\s*\((?:DH|MAD|dirhams?)(?:\s*/\s*action)?\))?\s{2,}")
CAPITAL_ROW=re.compile(r"(?i)^\s*(?:nombre\s+d['’]actions?\s+composant\s+le\s+capital(?:\s+social)?|nombre\s+de\s+titres?\s+composant\s+le\s+capital(?:\s+social)?)\s{2,}")
def date_field(value, reason):
    try: return dt.date.fromisoformat(value)
    except (TypeError,ValueError): raise Unverified(reason)
def page_number(v):
    require(isinstance(v,(str,int)) and not isinstance(v,bool) and re.fullmatch(r"[1-9]\d{0,3}",str(v)),"INVALID_PAGE")
    n=int(v);require(n<=5000,"INVALID_PAGE");return n

def eps_extract(first_page, text, publication_hint):
    n=normalize(text)
    require("akdital" in normalize(first_page) and "akdital" in n,"ISSUER_NOT_EXPLICIT")
    require(re.search(r"(?:comptes|resultats|etat du resultat) consolide",n),"EPS_CONSOLIDATED_HEADING_MISSING")
    require(not re.search(r"comptes sociaux|resultat social|etats sociaux|semestriel|trimestriel",n),"EPS_SCOPE_OR_PERIOD_AMBIGUOUS")
    require(re.search(r"(?:dh|mad|dirhams?)\s*(?:/|par)\s*action",n),"EPS_UNIT_NOT_EXPLICIT")
    lines=text.splitlines(); headers=[]
    for i,line in enumerate(lines):
        dates=list(ANNUAL_DATE.finditer(line))
        if len(dates)==2:
            years=[int(m.group(1) or m.group(2)) for m in dates]
            if years[0]==years[1]+1: headers.append((i,dates,years[0]))
    require(len(headers)==1,"EPS_ANNUAL_PERIOD_AMBIGUOUS")
    i,dates,year=headers[0]; period=dt.date(year,12,31)
    require(period<=dt.date.today(),"EPS_PERIOD_FUTURE")
    # Explicit basic EPS label only; an unqualified or diluted EPS is rejected.
    matches=[(l,BASIC_EPS.match(l)) for l in lines[i+1:] if BASIC_EPS.match(l)]
    require(len(matches)==1,"EPS_BASIC_ROW_MISSING_OR_DUPLICATE")
    line,m=matches[0];require("(" not in line[m.end():] and ")" not in line[m.end():],"EPS_NEGATIVE_FORMAT_AMBIGUOUS")
    cells=list(NUM.finditer(line,m.end()))
    require(len(cells)==2,"EPS_AMBIGUOUS_NUMERIC_CELLS")
    boundary=(dates[0].end()+dates[1].end())/2
    require(cells[0].end()<boundary<cells[1].end() and all(abs(c.end()-d.end())<=7 for c,d in zip(cells,dates)),"EPS_DATE_VALUE_ALIGNMENT")
    require(not any(v.strip() for v in (line[m.end():cells[0].start()],line[cells[0].end():cells[1].start()],line[cells[1].end():])),"EPS_UNSUPPORTED_CELL_FORMAT")
    val=Decimal(re.sub(r"\s","",cells[0].group()).replace(",",".").replace("−","-"))
    require(val.is_finite() and abs(val)<=Decimal("1000000000"),"EPS_VALUE_RANGE")
    pub=publication_in_pdf(first_page,publication_hint,period)
    return val,period,pub,"\n".join([lines[i].strip(),line.strip()])

def capital_extract(first_page,text,date,period,close):
    require(period<=date<=close and (close-date).days<=7,"CAPITAL_DATE_INCOMPATIBLE")
    n=normalize(first_page); t=normalize(text)
    # J115: the BVC official equity table uses a "Capital en titres" column.
    # Keep the original isolated-company validation intact for other valid layouts.
    if re.search(r"marche principal\s*[-–—]?\s*actions",t):
        from akt_j115_capital_test import parse_capital_table, Blocked
        try: return parse_capital_table(first_page,text,date,period,close)
        except Blocked as exc: raise Unverified(str(exc)) from exc
    require("bourse de casablanca" in n and ("bulletin" in n or "cote officielle" in n),"BVC_BULLETIN_HEADING_MISSING")
    require("akdital" in t,"CAPITAL_ISSUER_NOT_EXPLICIT")
    # Avoid linking an AKT heading to another issuer's figures on a shared page:
    # only accept a clearly isolated AKDITAL section with exactly one explicit share-count row.
    lines=text.splitlines()
    headings=[i for i,l in enumerate(lines) if normalize(l)=="akdital"]
    require(len(headings)==1,"CAPITAL_ISSUER_SECTION_AMBIGUOUS")
    idx=headings[0]
    matches=[(i,l,CAPITAL_ROW.match(l)) for i,l in enumerate(lines) if i>idx and i<=idx+4 and CAPITAL_ROW.match(l)]
    require(len(matches)==1,"CAPITAL_SHARE_COUNT_ROW_MISSING")
    _,line,m=matches[0]
    require(re.fullmatch(r"\s*\d+(?:[ \u00a0\u202f]\d{3})*\s*",line[m.end():]),"CAPITAL_COUNT_FORMAT_AMBIGUOUS")
    count=int(re.sub(r"\s","",line[m.end():]));require(0<count<=10**12,"CAPITAL_COUNT_RANGE")
    # Same bulletin date must be labelled explicitly on the independently opened first page.
    months=("janvier","fevrier","mars","avril","mai","juin","juillet","aout","septembre","octobre","novembre","decembre")
    forms=(date.strftime("%d/%m/%Y"),date.strftime("%d-%m-%Y"),f"{date.day} {months[date.month-1]} {date.year}")
    require(any(re.search(r"(?:seance du|bulletin (?:de la cote )?du|date de seance)\s*[:\-]?\s*"+re.escape(v)+r"(?!\d)",n) for v in forms),"CAPITAL_BULLETIN_DATE_NOT_EXPLICIT")
    return count,"\n".join([lines[idx].strip(),line.strip()])

def verify_eps_request(q,capital,close_date,fetcher=fetch_pdf):
    require(q.get("scope_hint")=="consolidated","SCOPE_NOT_CONSOLIDATED")
    require(isinstance(capital,dict) and capital.get("symbol")=="AKT","CAPITAL_SOURCE_NOT_SUPPLIED")
    close=date_field(close_date,"MISSING_OFFICIAL_CLOSE_DATE")
    cap_date=date_field(capital.get("session_date"),"MISSING_CAPITAL_BULLETIN_DATE")
    require(cap_date<=close and (close-cap_date).days<=7,"CAPITAL_DATE_INCOMPATIBLE")
    cap_url=capital.get("source_url"); require(valid_url(cap_url) and urlsplit(cap_url).hostname in BVC_HOSTS,"CAPITAL_NOT_OFFICIAL_BVC")
    cap_page=page_number(capital.get("source_page"))
    url=q.get("source_url");page=page_number(q.get("page_hint"))
    pdf=fetcher(url,q.get("sha"))
    first=page_text(pdf,1);target=first if page==1 else page_text(pdf,page)
    value,period,pub,excerpt=eps_extract(first,target,q.get("publication_hint"))
    require(period<=cap_date,"CAPITAL_DATE_BEFORE_EXERCISE")
    cap_pdf=fetcher(cap_url,capital.get("source_sha256"))
    cap_first=page_text(cap_pdf,1);cap_target=cap_first if cap_page==1 else page_text(cap_pdf,cap_page)
    shares,cap_excerpt=capital_extract(cap_first,cap_target,cap_date,period,close)
    return {"status":"INDEPENDENT_EPS_CHECK_PASSED_PENDING_TRUSTED_RECEIPT","symbol":"AKT","target":"annual_eps","period_end":period.isoformat(),"scope":"consolidated","unit":"DH_PER_SHARE","source_url":url,"source_sha256":q["sha"],"source_page":page,"published_on":pub.isoformat(),"source_excerpt":excerpt,"eps":str(value),"share_count":shares,"share_count_verified_on":cap_date.isoformat(),"share_count_source_url":cap_url,"share_count_source_sha256":capital["source_sha256"],"share_count_source_page":cap_page,"share_count_source_excerpt":cap_excerpt,"close_date":close.isoformat(),"verification_method":"official_pdf_independent_page_check"}

def review(queue):
    require(queue.get("symbol")=="AKT","WRONG_SYMBOL")
    require(queue.get("status") in {"NO_NEW_ELIGIBLE_CANDIDATE","REQUESTS_READY","REVIEW_NEW_DOCUMENT_REQUIRED","BLOCKED_SOURCE"},"UNKNOWN_QUEUE_STATUS")
    requests=queue.get("requests",[])
    require(isinstance(requests,list),"INVALID_QUEUE")
    if queue["status"]!="REQUESTS_READY":
        return {"symbol":"AKT","status":queue["status"],"attempted":0,"opened":0,"validated":0,"database_writes":0,"results":[]}
    groups={}
    results=[]; opened=0; attempted=0; eps_attempted=False
    def fetch_recorded(url,sha):
        nonlocal attempted,opened
        attempted+=1
        pdf=fetch_pdf(url,sha)
        opened+=1
        return pdf
    for q in requests:
        if not isinstance(q,dict) or q.get("routing")!="INDEPENDENT_OFFICIAL_VERIFICATION_REQUIRED": continue
        field=q.get("field")
        if field=="eps":
            if eps_attempted: continue
            eps_attempted=True
            capital=queue.get("capital_source")
            if not capital or not queue.get("official_close_date"):
                results.append({"status":"BLOCKED_NO_COMPATIBLE_CAPITAL_BULLETIN","key":q.get("k")}); continue
            try:
                result=verify_eps_request(q,capital,queue["official_close_date"],fetch_recorded)
                results.append(result)
            except (Unverified,OSError,ValueError,subprocess.SubprocessError,InvalidOperation) as e:
                results.append({"status":"BLOCKED_EPS_DOCUMENTARY_VALIDATION","reason":str(e)[:250]})
            continue
        if field not in TARGETS: continue
        key=(q.get("source_url"),q.get("sha"),q.get("page_hint"),q.get("publication_hint"))
        groups.setdefault(key,[]).append(q)
    # Do not repeatedly fetch several files; at most one exact pair per cycle.
    for (url,sha,page,published),items in list(groups.items())[:1]:
        try:
            require(len(items)==2 and {x["field"] for x in items}==TARGETS,"EXACT_PAIR_NOT_PRESENT")
            require(all(x.get("scope_hint")=="consolidated" for x in items),"SCOPE_NOT_CONSOLIDATED")
            require(isinstance(page,(str,int)) and re.fullmatch(r"[1-9]\d{0,3}",str(page)),"INVALID_PAGE")
            page=int(page); require(page<=5000,"INVALID_PAGE")
            require(valid_url(url),"NON_OFFICIAL_URL")
            pdf=fetch_recorded(url,sha)
            first=page_text(pdf,1); target=first if page==1 else page_text(pdf,page)
            values,date,excerpt=liquidity_extract(first,target,published)
            result={"status":"INDEPENDENT_LIQUIDITY_CHECK_PASSED_PENDING_TRUSTED_RECEIPT","symbol":"AKT","target":"general_liquidity","period_end":PERIOD.isoformat(),"scope":"consolidated","unit":"MDH","source_url":url,"source_sha256":sha,"source_page":page,"published_on":date.isoformat(),"source_excerpt":excerpt,"current_assets":str(values["current_assets"]),"current_liabilities":str(values["current_liabilities"]),"verification_method":"official_pdf_independent_page_check"}
            results.append(result)
        except (Unverified,OSError,ValueError,subprocess.SubprocessError) as e:
            results.append({"status":"BLOCKED_DOCUMENTARY_VALIDATION","reason":str(e)[:250]})
    return {"symbol":"AKT","status":"REVIEWED_NO_DB_WRITE","attempted":attempted,"opened":opened,"validated":sum(r["status"] in {"INDEPENDENT_LIQUIDITY_CHECK_PASSED_PENDING_TRUSTED_RECEIPT","INDEPENDENT_EPS_CHECK_PASSED_PENDING_TRUSTED_RECEIPT"} for r in results),"database_writes":0,"results":results}

def self_test():
    # Synthetic text tests ONLY. Never exported as monetary evidence or written to a database.
    head="AKDITAL\nDate de publication : 30 septembre 2026"
    page=("AKDITAL\nEtat de la situation financière consolidé\nEn millions de dirhams\n"
          +" "*30+"30/06/2026"+" "*12+"31/12/2025\n"
          +f'{"Total actifs courants":<30}{"123,45":>10}{"100,00":>22}\n'
          +f'{"Total passifs courants":<30}{"70,00":>10}{"60,00":>22}\n')
    values,_,_=liquidity_extract(head,page,"2026-09-30")
    assert values=={"current_assets":Decimal("123.45"),"current_liabilities":Decimal("70.00")}
    for bad,reason in [(page.replace("actifs courants","actif circulant"),"FUNCTIONAL"),(page.replace("consolidé","social"),"CONSOLIDATED"),(page.replace("30/06/2026","30/06/2025"),"PERIOD"),(page.replace("En millions de dirhams","Unité non indiquée"),"UNIT"),(page.replace("123,45","123.45"),"AMBIGUOUS")]:
        try: liquidity_extract(head,bad,"2026-09-30")
        except Unverified as e: assert reason in str(e),(reason,str(e))
        else: raise AssertionError("unexpected synthetic acceptance")
    try: liquidity_extract("AKDITAL",page,"2026-09-30")
    except Unverified: pass
    else: raise AssertionError("publication not rejected")
    assert not valid_url("https://www.ammc.ma.attacker.test/f.pdf")
    assert review({"symbol":"AKT","status":"NO_NEW_ELIGIBLE_CANDIDATE","requests":[]})["opened"]==0
    eps_head="AKDITAL\nDate de publication : 30 avril 2026"
    eps_page=("AKDITAL\nComptes consolidés\nEn DH par action\n"+" "*38+"31/12/2025"+" "*12+"31/12/2024\n"+f'{"Résultat de base par action":<38}{"-12,50":>10}{"9,75":>22}\n')
    v,period,pub,_=eps_extract(eps_head,eps_page,"2026-04-30")
    assert v==Decimal("-12.50") and period==dt.date(2025,12,31)
    for bad,reason in [(eps_page.replace("de base","dilué"),"BASIC_ROW"),(eps_page.replace("31/12/2025","30/06/2025"),"PERIOD"),(eps_page.replace("consolidés","sociaux"),"CONSOLIDATED"),(eps_page.replace("DH par action","MDH"),"UNIT")]:
        try: eps_extract(eps_head,bad,"2026-04-30")
        except Unverified as e: assert reason in str(e),(reason,str(e))
        else: raise AssertionError("unexpected EPS acceptance")
    cap_head="Bourse de Casablanca\nBulletin du 31/12/2026"
    cap_text="AKDITAL\nNombre d’actions composant le capital     14 123 456"
    cap_date=dt.date(2026,12,31)
    count,_=capital_extract(cap_head,cap_text,cap_date,period,cap_date)
    assert count==14123456
    for bad_date in [dt.date(2026,12,20),dt.date(2027,1,1)]:
        try: capital_extract(cap_head,cap_text,bad_date,period,cap_date)
        except Unverified as e: assert "CAPITAL_DATE_INCOMPATIBLE" in str(e)
        else: raise AssertionError("stale/future capital accepted")
    try: capital_extract(cap_head,cap_text.replace("actions composant le capital","actions échangées"),cap_date,period,cap_date)
    except Unverified: pass
    else: raise AssertionError("volume interpreted as share count")
    assert review({"symbol":"AKT","status":"REQUESTS_READY","requests":[{"field":"eps","routing":"INDEPENDENT_OFFICIAL_VERIFICATION_REQUIRED","k":"test"}]})["results"][0]["status"]=="BLOCKED_NO_COMPATIBLE_CAPITAL_BULLETIN"
    return {"self_test":"PASS","synthetic_tests":19,"database_writes":0}

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--queue",type=Path)
    args=parser.parse_args()
    if args.self_test: out=self_test()
    elif args.queue: out=review(json.loads(args.queue.read_text(encoding="utf-8")))
    else: parser.error("use --self-test or --queue")
    print(json.dumps(out,ensure_ascii=False,indent=2))
