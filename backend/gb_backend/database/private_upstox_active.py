"""Exact dated NSE/BSE BOD identities for private V3 active-derivative candles."""
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
import gzip
from io import BytesIO
import json
import re
from hashlib import sha256

from .derivative_identity import SAFE_SYMBOL, decimal_number, integer
from .derivative_plans import IST
from .reference_plans import canonical, checked_day, digest, hash_text

BOD_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
BSE_BOD_URL = "https://assets.upstox.com/market-quote/instruments/exchange/BSE.json.gz"
INDEX_KEYS = {"BN":"NSE_INDEX|Nifty Bank", "N50":"NSE_INDEX|Nifty 50",
              "FIN":"NSE_INDEX|Nifty Fin Service", "SEN":"BSE_INDEX|SENSEX"}
BOD_URLS = {"NSE":BOD_URL,"BSE":BSE_BOD_URL}
SEGMENTS = {"NSE":"NSE_FNO","BSE":"BSE_FNO"}
MAX_COMPRESSED = 16*1024*1024
MAX_DECOMPRESSED = 128*1024*1024
MAX_CONTRACTS = 16


def iso_timestamp(value):
    t=datetime.fromisoformat(value)
    if t.utcoffset() is None:
        raise ValueError("aware BOD timestamp required")
    return t.astimezone(timezone.utc).isoformat()


def contract_scope(code,key):
    under=INDEX_KEYS.get(code)
    if under is None or not isinstance(key,str):
        raise ValueError("invalid active contract scope")
    exchange=under[:3]
    if not re.fullmatch(exchange+r"_FO\|[0-9]{1,20}",key):
        raise ValueError("invalid exact active contract key")
    return exchange,SEGMENTS[exchange],BOD_URLS[exchange]


def active_identity(code,key,expiry,right,strike,lot,symbol,weekly,bod_day,body_sha,modified,captured):
    day = checked_day(bod_day)
    expiry = checked_day(expiry)
    exchange, segment, source_url = contract_scope(code,key)
    if (not day < expiry or (date.fromisoformat(expiry)-date.fromisoformat(day)).days>366
            or right not in ("FUT","CE","PE") or type(weekly) is not bool
            or not isinstance(symbol,str) or not SAFE_SYMBOL.fullmatch(symbol)):
        raise ValueError("invalid active contract")
    integer(lot,1,1_000_000)
    hash_text(body_sha)
    observed, published = (datetime.fromisoformat(iso_timestamp(v)) for v in (captured,modified))
    if (observed.astimezone(IST).date().isoformat()!=day or published.astimezone(IST).date().isoformat()!=day
            or published>observed):
        raise ValueError("stale or future-dated BOD")
    if right=="FUT":
        if strike is not None:
            raise ValueError("unexpected futures strike")
        kind = "active_future"
    else:
        strike = decimal_number(strike,positive=True)
        kind = "active_option"
    product = dict(archive="private_upstox_v3_active",identity_kind=kind,
        series_id=digest(["private_upstox_v3_active",key,expiry]),source_key=key,
        underlying=code,segment=segment, instrument_kind="FUTIDX" if right=="FUT" else "OPTIDX",
        interval_minutes=1,expiry=expiry,option_type=None if right=="FUT" else right,strike=strike,
        lot_size=lot, trading_symbol=symbol,metadata=dict(price_unit="inr", weekly=weekly,
        selection="private_provider_exact_dated_bod",bod_day=day,bod_sha256=body_sha,
        bod_source_url=source_url,bod_last_modified=iso_timestamp(modified),bod_captured_at=iso_timestamp(captured)))
    return dict(product,metadata_digest=digest(product))


def verify_active(row):
    try:
        m=row["metadata"]
        expected=active_identity(row["underlying"],row["source_key"],row["expiry"],row["option_type"] or "FUT",
            row["strike"],row["lot_size"],row["trading_symbol"],m["weekly"],m["bod_day"],m["bod_sha256"],
            m["bod_last_modified"],m["bod_captured_at"])
    except (TypeError,KeyError):
        raise ValueError("invalid BOD contract evidence") from None
    if canonical(expected)!=canonical(row):
        raise ValueError("BOD contract evidence mismatch")
    return expected


def _edition(fetch,source_url,now):
    if now.utcoffset() is None:
        raise ValueError("invalid BOD capture clock")
    expected_day=now.astimezone(IST).date()
    body, header=fetch(source_url)
    if not isinstance(body,bytes) or not 1 <= len(body) <= MAX_COMPRESSED or not isinstance(header,str):
        raise ValueError("invalid BOD response")
    modified=parsedate_to_datetime(header)
    if modified.utcoffset() is None or modified.astimezone(IST).date()!=expected_day or modified>now:
        raise ValueError("stale or future-dated BOD")
    with gzip.GzipFile(fileobj=BytesIO(body)) as gz:
        plain=gz.read(MAX_DECOMPRESSED+1)
    if len(plain)>MAX_DECOMPRESSED:
        raise ValueError("expanded BOD limit exceeded")
    items=json.loads(plain)
    if not isinstance(items,list) or len(items)>400_000 or any(not isinstance(x,dict) for x in items):
        raise ValueError("invalid BOD catalogue")
    return items,modified,sha256(body).hexdigest()


def _contract_from_edition(code,key,row,modified,body_sha,now):
    exchange,_,_ = contract_scope(code,key)
    if (row.get("segment")!=exchange+"_FO" or row.get("exchange")!=exchange
            or row.get("exchange_token")!=key.split("|")[1] or row.get("underlying_type")!="INDEX"
            or row.get("underlying_key")!=INDEX_KEYS[code]):
        raise ValueError("BOD underlying identity mismatch")
    millis=integer(row.get("expiry"),1,4_102_444_800_000)
    expiry=datetime.fromtimestamp(millis/1000,timezone.utc).astimezone(IST).date().isoformat()
    right=row.get("instrument_type")
    strike=row.get("strike_price")
    if right=="FUT":
        if strike not in (None,0):
            raise ValueError("unexpected futures strike")
        strike=None
    return active_identity(code,key,expiry,right,strike,row.get("lot_size"),row.get("trading_symbol"),
        row.get("weekly"),now.astimezone(IST).date().isoformat(),body_sha,modified.isoformat(),now.isoformat())


def capture_contracts(fetch,approved,now):
    """Resolve explicitly approved keys once per exchange; never ingest the whole catalogue."""
    if not isinstance(approved,(list,tuple)) or not 1<=len(approved)<=MAX_CONTRACTS:
        raise ValueError("invalid active batch scope")
    groups={}
    requested={}
    for entry in approved:
        if not isinstance(entry,(list,tuple)) or len(entry)!=2:
            raise ValueError("invalid approved contract")
        code,key=entry
        _,_,url=contract_scope(code,key)
        if key in requested and requested[key]!=code:
            raise ValueError("conflicting approved identities")
        requested[key]=code
        groups.setdefault(url,{})[key]=code
    proofs=[]
    for url,wanted in sorted(groups.items()):
        rows,modified,body_sha=_edition(fetch,url,now)
        matched={}
        for row in rows:
            key=row.get("instrument_key")
            if isinstance(key,str) and key in wanted:
                if key in matched:
                    raise ValueError("exact BOD key ambiguous")
                matched[key]=row
        if set(matched)!=set(wanted):
            raise ValueError("exact BOD key missing")
        proofs.extend(_contract_from_edition(wanted[key],key,matched[key],modified,body_sha,now)
                      for key in sorted(wanted))
    return proofs


def capture_contract(fetch,code,key,now):
    return capture_contracts(fetch,[(code,key)],now)[0]


def verify_manifest(value):
    if (not isinstance(value,dict) or set(value)!={"version","proofs"} or type(value["version"]) is not int
            or value["version"]!=1 or not isinstance(value["proofs"],list)
            or not 1<=len(value["proofs"])<=MAX_CONTRACTS):
        raise ValueError("invalid active manifest")
    seen=set()
    days=set()
    editions={}
    for row in value["proofs"]:
        proof=verify_active(row)
        key=proof["source_key"]
        m=proof["metadata"]
        edition=(m["bod_sha256"],m["bod_last_modified"],m["bod_captured_at"])
        url=m["bod_source_url"]
        if key in seen or (url in editions and edition!=editions[url]):
            raise ValueError("duplicate key or conflicting BOD edition")
        seen.add(key)
        editions[url]=edition
        days.add(m["bod_day"])
    if len(days)!=1:
        raise ValueError("mixed BOD days")
    return next(iter(days)),value["proofs"]
