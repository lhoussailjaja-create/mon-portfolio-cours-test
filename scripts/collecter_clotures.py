"""Archive dated market closes from the Casablanca Stock Exchange bulletin."""
import json
import re
import ssl
import subprocess
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

MASI_FILE = Path("clotures-masi.json")
STOCKS_FILE = Path("clotures-actions.json")
AMOUNT = r"\d+(?: \d{3})*(?:,\d{1,2})?"


def number(value):
    return float(value.replace(" ", "").replace(",", "."))


def parse_bulletin(document, day):
    document = document.replace("\xa0", " ").replace("\u202f", " ")
    if not re.search(r"Séance\s+du\s+" + re.escape(day.strftime("%d/%m/%Y")), document, re.I):
        raise ValueError("Date de séance introuvable")
    # The initial index summary contains the headline MASI, before the equity tables.
    masi = re.search(rf"^[ \t]*MASI[ \t]+({AMOUNT})(?=[ \t]|$)", document, re.M)
    if not masi or number(masi[1]) <= 0:
        lines = [line.strip() for line in document.splitlines() if "MASI" in line][:4]
        raise ValueError(f"Clôture MASI introuvable le {day} : {lines}")

    # The cash equity table puts the issuer, opening price, and closing price
    # immediately after the ISIN. Separate the fixed-width PDF columns first.
    stocks = {}
    for line in document.splitlines():
        row = re.search(r"\bMA[A-Z0-9]{10}[ \t]+(\S.*)", line)
        if not row:
            continue
        columns = re.split(r"[ \t]{2,}|\t", row[1].strip())
        if len(columns) < 4 or not re.fullmatch(AMOUNT, columns[2]):
            continue
        if columns[1] not in ("-", "–", "—") and not re.fullmatch(AMOUNT, columns[1]):
            continue
        close = number(columns[2])
        if close > 0:
            stocks[columns[0]] = close
    if len(stocks) < 20:
        raise ValueError(f"Tableau des actions incomplet le {day} ({len(stocks)} cours)")
    return number(masi[1]), stocks


def verified_bourse_context():
    """Build a trusted chain if the bulletin server omits its issuer."""
    context = ssl.create_default_context()
    url = "https://www.casablanca-bourse.com/"
    try:
        with urlopen(url, context=context, timeout=15):
            return context
    except HTTPError:
        return context  # The TLS handshake succeeded.
    except URLError as error:
        if not isinstance(error.reason, ssl.SSLCertVerificationError):
            raise

    host = urlsplit(url).hostname
    handshake = subprocess.run(
        ["openssl", "s_client", "-connect", f"{host}:443", "-servername", host, "-showcerts"],
        input=b"", capture_output=True, timeout=15,
    )
    certificate = re.search(rb"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",
                            handshake.stdout, re.S)
    if not certificate:
        raise ValueError("Certificat public de la Bourse introuvable")
    metadata = subprocess.run(
        ["openssl", "x509", "-noout", "-issuer", "-ext", "authorityInfoAccess"],
        input=certificate[0], capture_output=True, check=True,
    ).stdout.decode()
    match = re.search(r"CA Issuers - URI:(\S+)", metadata)
    if not match:
        raise ValueError(f"Certificat émetteur introuvable : {metadata.splitlines()[0]}")
    issuer_url = match[1]
    issuer = urlsplit(issuer_url)
    trusted_domains = ("digicert.com", "sectigo.com", "globalsign.com",
                       "entrust.net", "usertrust.com", "comodoca.com", "letsencrypt.org",
                       "godaddy.com", "starfieldtech.com", "geotrust.com", "amazontrust.com")
    if not issuer.hostname or issuer.scheme not in ("http", "https") or not any(
        issuer.hostname == domain or issuer.hostname.endswith("." + domain)
        for domain in trusted_domains
    ):
        raise ValueError(f"Hôte du certificat émetteur non reconnu : {issuer.hostname}")

    raw_issuer = subprocess.run(
        ["curl", "--fail", "--silent", "--show-error", "--max-time", "15",
         "--max-filesize", "1048576", issuer_url], capture_output=True, check=True,
    ).stdout
    encoding = "PEM" if raw_issuer.startswith(b"-----BEGIN CERTIFICATE-----") else "DER"
    pem = subprocess.run(["openssl", "x509", "-inform", encoding, "-outform", "PEM"],
                         input=raw_issuer, capture_output=True, check=True).stdout
    with tempfile.TemporaryDirectory() as directory:
        intermediate = Path(directory) / "issuer.pem"
        intermediate.write_bytes(pem)
        subprocess.run(["openssl", "verify", str(intermediate)], check=True)
    context.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    context.load_verify_locations(cadata=pem.decode("ascii"))
    return context


def read_archive(path):
    return json.loads(path.read_text()) if path.exists() else {}



# J32 TEST: source bulletin, same certificate validation and pdftotext pipeline.
SECTOR_LABELS = {
    "AGR":"AGROALIMENTAIRE / PRODUCTION","ASS":"ASSURANCES",
    "BAN":"BANQUES","BMC":"BATIMENT ET MATERIAUX DE CONSTRUCTION",
    "BOI":"BOISSONS","CHI":"CHIMIE","DIS":"DISTRIBUTEURS","ELC":"ELECTRICITE",
    "IAG":"INDUSTRIE AGRICOLE","IBE":"INGENIERIES ET BIENS D EQUIPEMENT INDUSTRIELS",
    "IMM":"PARTICIPATION ET PROMOTION IMMOBILIERES","LH":"LOISIRS ET HOTELS",
    "LSI":"MATERIELS LOGICIELS ET SERVICES INFORMATIQUES","MIN":"MINES",
    "PEG":"PETROLE ET GAZ","PHA":"INDUSTRIE PHARMACEUTIQUE","SAN":"SANTE",
    "SDT":"SERVICES DE TRANSPORT","SFA":"SOCIETE DE FINANCEMENT ET AUTRES ACTIVITES FINA",
    "SP":"SYLVICULTURE ET PAPIER","SPH":"SOCIETES DE PORTEFEUILLES HOLDINGS",
    "SPI":"SOCIETES DE PLACEMENT IMMOBILIER","TCO":"TELECOMMUNICATIONS","TRP":"TRANSPORT"
}
STUDIES_DIR = Path("bulletins-test")
MANIFEST = Path("bulletins-test-index.json")

def normalized(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s).upper()
    return re.sub(r"[^A-Z0-9]+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()

def columns(s):
    return re.split(r"[ \t]{2,}|\t", s.strip())

def parse_studies(document, day):
    document = document.replace("\xa0", " ").replace("\u202f", " ")
    masi, closes = parse_bulletin(document, day)
    stocks = {}
    for line in document.splitlines():
        m = re.search(r"\b(MA[A-Z0-9]{10})[ \t]+(\S.*)", line)
        if not m:
            continue
        cs = columns(m[2])
        if len(cs) < 6 or cs[0] not in closes or cs[5] not in ("T","NT","S"):
            continue
        sector = re.search(r"\b(" + "|".join(SECTOR_LABELS) + r")\s+[CF]\b", line[:m.start()])
        if not sector:
            continue
        val = [number(x) if re.fullmatch(AMOUNT,x) else None for x in cs[1:5]]
        o,c,h,l = val
        if c is None or c <= 0 or abs(c-closes[cs[0]])>0.00001:
            continue
        status = cs[5]
        if status == "T":
            if any(x is None or x <= 0 for x in (o,h,l)) or not l <= min(o,c) <= max(o,c) <= h:
                raise ValueError(f"OHLC incohérent {day}: {cs[0]} {val}")
        else:
            o=h=l=None
        record = {"name":cs[0],"sector":sector[1],"open":o,"high":h,"low":l,"close":c,
                  "status":status,"volume":None}
        if m[1] in stocks and stocks[m[1]] != record:
            raise ValueError(f"ISIN discordant: {m[1]}")
        stocks[m[1]] = record
    if len(stocks) < max(60, int(len(closes)*.90)):
        raise ValueError(f"Actions incomplètes: {len(stocks)} / {len(closes)}")
    # The official sector table is labeled MASI + sector names. Do not infer an index from peers.
    sectors = {}
    label_to_code = {normalized("MASI "+v):k for k,v in SECTOR_LABELS.items()}
    for line in document.splitlines():
        cs = columns(line)
        if len(cs)<4:
            continue
        code = label_to_code.get(normalized(cs[0]))
        if not code or not re.fullmatch(AMOUNT,cs[1]):
            continue
        value = number(cs[1])
        if value <= 0 or "%" not in cs[2] or "%" not in cs[3]:
            continue
        if code in sectors and abs(sectors[code]-value)>0.00001:
            raise ValueError(f"Indice discordant: {code}")
        sectors[code]=value
    if len(sectors) < 20:
        raise ValueError(f"Indices sectoriels incomplets {day}: {len(sectors)} / 24")
    # Central cash-market transactions by price; reconcile totals against the official ACTIONS header.
    names = {normalized(x["name"]):isin for isin,x in stocks.items()}
    quantities = {}
    in_central = False
    in_actions = False
    official_total = None
    market_header = False
    transaction_pages = [page for page in document.split('\f') if 'PHYSIONOMIE DES TRANSACTIONS' in normalized(page)]
    for line in '\n'.join(transaction_pages).splitlines():
        cs = columns(line)
        if not cs:
            continue
        label=normalized(cs[0])
        if label == "MARCHE CENTRAL":
            market_header = True
            in_central = True
            in_actions = False
            continue
        if (label.startswith("MARCHE") and label != "MARCHE CENTRAL") or label in ("TRANSFERTS","TOTAL GENERAL","OFFRES PUBLIQUES","INTRODUCTIONS","OPERATIONS SUR TITRES","APPORTS","AUGMENTATION DE CAPITAL EN NUMERAIRE"):
            in_central = in_actions = False
            continue
        if in_central and label == "ACTIONS" and len(cs)>=4:
            if re.fullmatch(AMOUNT,cs[1]):
                total=number(cs[1])
                if official_total is None: official_total=total
                elif total != official_total: raise ValueError("Total ACTIONS discordant")
                in_actions=True
            continue
        if label in ("OBLIGATIONS","DROITS","DROITS DE SOUSCRIPTION","DROITS D ATTRIBUTION","OPCVM","ETF","CERTIFICATS","BONS"):
            in_actions = False
            continue
        if not in_actions or len(cs)!=5:
            continue
        isin=names.get(label)
        if not isin or not all(re.fullmatch(AMOUNT,x) for x in cs[1:]):
            continue
        price,qty,amount,contracts=map(number,cs[1:])
        if qty <= 0 or int(qty)!=qty or abs(price*qty-amount)>.06 or contracts<=0:
            raise ValueError(f"Transaction incohérente: {cs}")
        quantities[isin]=quantities.get(isin,0)+int(qty)
    # Only publish quantities if all detail lines reconcile with the official total.
    total=sum(quantities.values())
    volumes_ok = market_header and official_total is not None and total == official_total
    if not volumes_ok:
        raise ValueError(f"Volumes non rapprochés {day}: {total} / {official_total}")
    for isin,x in stocks.items():
        qty=quantities.get(isin,0)
        if x["status"] == "T" and qty<=0:
            raise ValueError(f"Volume absent pour {x['name']}")
        x["volume"]=qty
    return {"schema":1,"session_date":day.isoformat(),"masi":masi,"stocks":stocks,"sectors":sectors,
            "central_volume_total":total,"source":f"https://www.casablanca-bourse.com/sites/default/files/bulletins/{day:%Y-%m}/fr/BCFR_{day:%Y%m%d}.pdf"}

def validate_example(data):
    if data["session_date"] != "2026-12-25":
        return
    m=data["stocks"]["MA0000012312"]
    assert [m["open"],m["high"],m["low"],m["close"],m["volume"]]==[760,765,758,762.3,61301], m
    assert data["sectors"]["SDT"]==11727.69, data["sectors"]
    assert data["sectors"]["BAN"]==16994.2
    assert len(data["sectors"])==24
    assert data["central_volume_total"]==2730619


def backfill_dates(today, manifest, attempts):
    """Bounded rolling backfill; failed dates never block unexplored history."""
    fresh, retry = [], []
    for offset in range(10, 731):
        day = today - timedelta(days=offset)
        key = day.isoformat()
        if day.weekday() >= 5 or key in manifest:
            continue
        last = attempts.get(key, {})
        if not last:
            fresh.append(day)
            continue
        try:
            checked = datetime.strptime(last.get("checked", ""), "%Y-%m-%d").date()
        except ValueError:
            checked = day
        cooldown = 30 if last.get("status") == "absent" else min(14, 2 ** min(4, max(1, int(last.get("failures", 1)))))
        if (today - checked).days >= cooldown:
            retry.append(day)
    # J93 AKT: prioritize the PER anniversary window without adding requests.
    # Keep the normal rolling history and existing cooldowns; this is not a
    # claim that a weekday has an official bulletin.
    latest = max((k for k in manifest if isinstance(k, str) and
                  re.fullmatch(r"\d{4}-\d{2}-\d{2}", k)), default="")
    if latest:
        try:
            ref = datetime.strptime(latest, "%Y-%m-%d").date()
            if ref <= today:
                try:
                    anchor = ref.replace(year=ref.year-1)
                except ValueError:  # leap day
                    anchor = ref.replace(year=ref.year-1, day=28)
                window = [(anchor-timedelta(days=i)).isoformat() for i in range(8)]
                if not any(k in manifest for k in window):
                    # At most two of the six fresh slots target this window;
                    # retain the rolling-history capacity. Retry slots stay bounded.
                    priority = [d for d in fresh if d.isoformat() in window][:2]
                    regular = [d for d in fresh if d.isoformat() not in window]
                    fresh = priority + regular + [d for d in fresh if d.isoformat() in window and d not in priority]
                    retry.sort(key=lambda d: (d.isoformat() not in window, -d.toordinal()))
        except ValueError:
            pass
    # Reserve two of eight attempts for old errors; use all capacity if no retry.
    selected = fresh[:6] + retry[:2]
    selected += [d for d in fresh[6:] + retry[2:] if d not in selected][:8-len(selected)]
    return selected


def test_backfill():
    today = datetime.strptime("2026-12-27", "%Y-%m-%d").date()
    errors = {(today-timedelta(days=i)).isoformat(): {"status":"error","checked":today.isoformat()} for i in range(10, 30)}
    days = backfill_dates(today, {}, errors)
    assert len(days) == 8 and all(d.weekday()<5 and (today-d).days>=30 for d in days)
    stale = {k: {**v, "checked":"2026-12-01"} for k,v in errors.items()}
    stale[next(iter(stale))]["status"] = "absent"
    days = backfill_dates(today, {}, stale)
    assert len(days)==8 and sum(d.isoformat() in stale for d in days)==2
    first=backfill_dates(today, {}, {})[0]
    assert first not in backfill_dates(today, {first.isoformat(): {}}, {})
    anchor = datetime.strptime("2025-12-26", "%Y-%m-%d").date()
    j93 = backfill_dates(today, {"2026-12-26":{}}, {})
    assert len(j93) == 8 and j93[0] == anchor
    assert sum(0 <= (anchor-d).days <= 7 for d in j93) == 2
    assert all(x.weekday()<5 for x in j93)
    cooled = {anchor.isoformat():{"status":"absent","checked":today.isoformat()}}
    assert anchor not in backfill_dates(today, {"2026-12-26":{}}, cooled)
    assert backfill_dates(today, {"2026-12-26":{}, anchor.isoformat():{}}, {})[0] != anchor
    print("J93: priorité anniversaire, cooldown et budget inchangé OK")
    print("J55: backfill, rotation, absence and preservation OK")


def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--date")
    parser.add_argument("--days",type=int,default=10)
    parser.add_argument("--test",action="store_true")
    args=parser.parse_args()
    if args.test:
        test_backfill()
        return
    today=datetime.now(ZoneInfo("Africa/Casablanca")).date()
    if args.date:
        dates=[datetime.strptime(args.date,"%Y-%m-%d").date()]
    else:
        dates=[today-timedelta(days=i) for i in reversed(range(min(30,max(1,args.days))))]
    context=verified_bourse_context()
    STUDIES_DIR.mkdir(exist_ok=True)
    manifest=read_archive(MANIFEST)
    attempts_path = Path("bulletins-test-attempts.json")
    attempts = read_archive(attempts_path)
    if not args.date:
        dates=dates+backfill_dates(today, manifest, attempts)
    for day in dates:
        key=day.isoformat()
        path=STUDIES_DIR/f"{key}.json"
        if day.weekday()>=5 or (path.exists() and key in manifest and not args.date):
            continue
        url=f"https://www.casablanca-bourse.com/sites/default/files/bulletins/{day:%Y-%m}/fr/BCFR_{day:%Y%m%d}.pdf"
        try:
            with urlopen(Request(url,headers={"User-Agent":"Mon-Portfolio-MASI/1.0"}),timeout=20,context=context) as response:
                pdf=response.read(12_000_000)
            if not pdf.startswith(b"%PDF-"):
                raise ValueError("PDF attendu")
            document=subprocess.run(["pdftotext","-layout","-","-"],input=pdf,capture_output=True,check=True).stdout.decode()
            data=parse_studies(document,day)
            validate_example(data)
            path.write_text(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n")
            manifest[key]={"stocks":len(data["stocks"]),"traded":sum(r["status"]=="T" for r in data["stocks"].values()),"sectors":len(data["sectors"])}
            attempts.pop(key,None)
            print(f"{key}: {manifest[key]}, volume {data['central_volume_total']}")
        except HTTPError as error:
            if args.date: raise
            attempts[key]={"status":"absent" if error.code in (404,410) else "error","checked":today.isoformat(),"revision":4,"failures":int(attempts.get(key,{}).get("failures",0))+1,"detail":str(error)[:160]}
            print(f"{key}: {attempts[key]}")
        except Exception as error:
            if args.date: raise
            attempts[key]={"status":"error","checked":today.isoformat(),"revision":4,"failures":int(attempts.get(key,{}).get("failures",0))+1,"detail":str(error)[:250]}
            print(f"{key}: {attempts[key]}")
    attempts_path.write_text(json.dumps(attempts,indent=2,sort_keys=True)+"\n")
    MANIFEST.write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n")

if __name__=="__main__":
    main()
