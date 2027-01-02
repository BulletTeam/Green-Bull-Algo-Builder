"""Private active index-derivative historical evidence (no provider transport).

Upstox BOD documentation distinguishes instrument_key from reusable exchange_token.
This namespace is independent of the expired contract archives. Only trusted,
already acquired provider artifacts may be supplied to the pure normalizer;
there is deliberately no CLI, scheduled job, network client, or broker call.
Future acquisition must first bootstrap the persistent shared request budget.
"""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import gzip
import json
import re
import zlib
from urllib.parse import quote
from uuid import UUID

from sqlalchemy import text
from config import INSTR
from .derivative_identity import INDICES, SAFE_SYMBOL, integer, decimal_number, count
from .derivative_plans import IST, epoch_bounds, ohlc, completed_range
from .reference_plans import canonical, digest, hash_text, session_row, calendar_source_review
from .market_inspector import calendar_rows
from .private_upstox_archive import selected_account, _binding, _scope
from gb_backend.market_data.chart_sessions import reviewed_calendar_day

SOURCE = "private_upstox_active_v3"
BOD = {"NSE_FNO":"https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz",
       "BSE_FNO":"https://assets.upstox.com/market-quote/instruments/exchange/BSE.json.gz"}
MAX_GZIP=16*1024*1024
MAX_BOD=128*1024*1024
MAX_RESPONSE=1024*1024
MIN_DAY=date(2024,10,1)

def _stamp(s,now):
    if not isinstance(s,str):raise ValueError("invalid acquisition timestamp")
    v=datetime.fromisoformat(s)
    if v.utcoffset() is None or v>now:raise ValueError("invalid acquisition timestamp")
    return v

def _now(now):
    value=now or datetime.now(timezone.utc)
    if not isinstance(value,datetime) or value.utcoffset() is None:raise ValueError("aware clock required")
    return value

def _pairs(items):
    value={}
    for key,field in items:
        if key in value:raise ValueError("duplicate JSON key")
        value[key]=field
    return value

def _bad_constant(_):
    raise ValueError("invalid JSON constant")

def _decode(raw):
    return json.loads(raw,object_pairs_hook=_pairs,parse_constant=_bad_constant)

def _sha(raw,expected,limit):
    hash_text(expected)
    if type(raw) is not bytes or not 1<=len(raw)<=limit or sha256(raw).hexdigest()!=expected:
        raise ValueError("source digest or size mismatch")
    return expected

def contract_identity(code,row):
    """Exact BOD metadata. Exchange token alone is never an identity."""
    if code not in INDICES or not isinstance(row,dict) or len(canonical(row).encode())>8192:
        raise ValueError("invalid active contract record")
    segment=INDICES[code]
    prefix=segment.replace("_FNO","_FO")
    key=row.get("instrument_key")
    token=row.get("exchange_token")
    side=row.get("instrument_type")
    expiry_ms=integer(row.get("expiry"),946684800000,4102444799999)
    expiry=(datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(milliseconds=expiry_ms)).astimezone(IST).date().isoformat()
    if (not isinstance(token,str) or not re.fullmatch(r"[0-9]{1,20}",token) or key!=prefix+"|"+token
            or row.get("segment")!=prefix or row.get("exchange")!=prefix.split("_")[0]
            or row.get("underlying_key")!=INSTR[code]["key"] or row.get("underlying_type")!="INDEX"
            or side not in ("FUT","CE","PE") or type(row.get("weekly")) is not bool):
        raise ValueError("active contract metadata mismatch")
    symbol=row.get("trading_symbol");underlying_symbol=row.get("underlying_symbol")
    if not all(isinstance(v,str) and SAFE_SYMBOL.fullmatch(v) for v in (symbol,underlying_symbol)):
        raise ValueError("invalid active contract symbol")
    lot=integer(row.get("lot_size"),1,1000000)
    strike=None
    if side=="FUT":
        if "strike_price" in row and decimal_number(row["strike_price"])!="0.00000000":
            raise ValueError("unexpected futures strike")
    else:strike=decimal_number(row.get("strike_price"),positive=True)
    identity=dict(source=SOURCE,instrument=code,kind="active_future" if side=="FUT" else "active_option",
        series_key=digest([SOURCE,key,expiry]),source_key=key,exchange_token=token,segment=segment,
        underlying_key=INSTR[code]["key"],underlying_symbol=underlying_symbol,instrument_type=side,
        expiry=expiry,expiry_epoch_ms=expiry_ms,lot_size=lot,strike=strike,weekly=row["weekly"],
        trading_symbol=symbol,price_unit="inr",interval_minutes=1)
    return identity

def _catalog_proof(code,row,url,file_sha256,last_modified_at,acquired_at,*,now=None):
    now=_now(now)
    if code not in INDICES or url!=BOD[INDICES[code]]:raise ValueError("unsupported BOD source")
    hash_text(file_sha256)
    acquired=_stamp(acquired_at,now);modified=_stamp(last_modified_at,now)
    if modified>acquired or acquired-modified>timedelta(hours=48):
        raise ValueError("stale or future BOD evidence")
    identity=contract_identity(code,row)
    if date.fromisoformat(identity["expiry"])<acquired.astimezone(IST).date():
        raise ValueError("BOD contract expired at acquisition")
    value=dict(source_url=url,file_sha256=file_sha256,last_modified_at=modified.astimezone(timezone.utc).isoformat(),
        acquired_at=acquired.astimezone(timezone.utc).isoformat(),row=row,row_sha256=digest(row),identity=identity)
    return dict(value,proof_sha256=digest(value))

def contract_from_bod(code,key,raw,expected_sha256,*,url,last_modified_at,acquired_at,now=None):
    """Verify a retained exact gzip byte digest and select one matching BOD row.

    The caller is a trusted artifact boundary, not a public request; this
    verifies content consistency, not authenticity of an arbitrary caller URL.
    """
    _sha(raw,expected_sha256,MAX_GZIP)
    if not isinstance(key,str):raise ValueError("invalid active contract key")
    try:
        with gzip.GzipFile(fileobj=BytesIO(raw)) as source:
            data=source.read(MAX_BOD+1)
    except (OSError,EOFError,zlib.error) as exc:raise ValueError("invalid BOD gzip") from exc
    if len(data)>MAX_BOD:raise ValueError("BOD expansion limit")
    rows=_decode(data)
    if not isinstance(rows,list) or len(rows)>500000 or any(not isinstance(r,dict) for r in rows):
        raise ValueError("invalid BOD catalogue")
    matches=[row for row in rows if row.get("instrument_key")==key]
    if len(matches)!=1:raise ValueError("ambiguous or absent BOD key")
    return _catalog_proof(code,matches[0],url,expected_sha256,last_modified_at,acquired_at,now=now)

def verify_contract(proof,*,now=None):
    if not isinstance(proof,dict):raise ValueError("invalid catalogue proof")
    try:checked=_catalog_proof(proof["identity"]["instrument"],proof["row"],proof["source_url"],
        proof["file_sha256"],proof["last_modified_at"],proof["acquired_at"],now=now)
    except (KeyError,TypeError) as exc:raise ValueError("invalid catalogue proof") from exc
    if canonical(checked)!=canonical(proof):raise ValueError("catalogue proof mismatch")
    return checked

def history_url(identity,day):
    return "https://api.upstox.com/v3/historical-candle/"+quote(identity["source_key"],safe="")+"/minutes/1/"+day+"/"+day

def _scope_day(identity,day,proof,captured,now):
    target,_=completed_range(day,day,now.astimezone(IST).date())
    expiry=date.fromisoformat(identity["expiry"])
    catalog=_stamp(proof["acquired_at"],now)
    if (target<MIN_DAY or target>=captured.astimezone(IST).date() or captured<catalog
            or captured-catalog>timedelta(hours=48) or captured.astimezone(IST).date()>expiry
            or target>=expiry):
        # Do not infer expiry-day derivative clocks; all accepted history here
        # predates both the completed response day and the exact expiry.
        raise ValueError("invalid active historical scope")
    return target

def _calendar(code,day,review):
    if not isinstance(review,dict) or review.get("segment")!=INDICES[code] or review.get("trade_day")!=day or review.get("status")!="open":
        raise ValueError("reviewed derivative session unavailable")
    url=review.get("source_url");spans=review.get("spans")
    if not isinstance(spans,list) or not 1<=len(spans)<=12:raise ValueError("invalid session spans")
    if any(not isinstance(s,list) or len(s)!=2 or any(type(x) is not int for x in s) or not 0<=s[0]<s[1]<1440 for s in spans):
        raise ValueError("invalid session spans")
    normal=session_row(INDICES[code],day,"open",url,[(f"{a//60:02d}:{a%60:02d}",f"{b//60:02d}:{b%60:02d}",url) for a,b in spans])
    if normal["evidence_digest"]!=review.get("evidence_digest") or normal["spans"]!=spans:
        raise ValueError("calendar digest mismatch")
    normal["batch_digest"]=hash_text(review.get("batch_digest"))
    normal["source_review"]=calendar_source_review(day,review.get("source_review"))
    return normal

def _normalize_rows(target,calendar,rows):
    lo,hi=epoch_bounds(target,target)
    expected={lo+m*60 for a,b in calendar["spans"] for m in range(a,b)}
    if not isinstance(rows,list) or len(rows)!=len(expected):raise ValueError("incomplete derivative minute grid")
    result=[]
    for row in rows:
        if not isinstance(row,list) or len(row)!=7:raise ValueError("invalid historical candle")
        t,o,h,l,c,v,oi=row
        if type(t) is not int or not lo<=t<hi or t not in expected:raise ValueError("unexpected candle minute")
        volume,interest=count(v),count(oi)
        if volume is None or interest is None:raise ValueError("volume or OI unavailable")
        result.append([t,*ohlc((o,h,l,c)),volume,interest])
    result.sort(key=lambda r:r[0])
    if len({r[0] for r in result})!=len(expected):raise ValueError("duplicate or missing candle minute")
    return result

def _base(proof,day,review,rows,response_url,response_sha256,received_at,*,now=None):
    now=_now(now);proof=verify_contract(proof,now=now);identity=proof["identity"]
    captured=_stamp(received_at,now)
    target=_scope_day(identity,day,proof,captured,now)
    if response_url!=history_url(identity,day):raise ValueError("provider request scope mismatch")
    hash_text(response_sha256);calendar=_calendar(identity["instrument"],day,review)
    normalized=_normalize_rows(target,calendar,rows)
    content=dict(source=SOURCE,identity=identity,trade_day=day,calendar=calendar,rows=normalized,
        live=False,execution_eligible=False,listing_date_verified=False,historical_terms_verified=False,whole_history_complete=False)
    packet=dict(content,content_sha256=digest(content),catalogue=proof,request_url=response_url,
                response_sha256=response_sha256,received_at=captured.astimezone(timezone.utc).isoformat())
    return dict(packet,evidence_sha256=digest(packet))

def batch_from_response(proof,day,review,raw,expected_sha256,*,request_url,received_at,now=None):
    """Pure V3 history normalization; only exact completed full-grid data."""
    _sha(raw,expected_sha256,MAX_RESPONSE)
    body=_decode(raw)
    data=body.get("data") if isinstance(body,dict) and body.get("status")=="success" else None
    if not isinstance(data,dict) or not isinstance(data.get("candles"),list) or len(data["candles"])>1440:
        raise ValueError("invalid history response")
    rows=[]
    for item in data["candles"]:
        if not isinstance(item,list) or len(item)!=7 or not isinstance(item[0],str):
            raise ValueError("invalid history candle")
        stamp=datetime.fromisoformat(item[0])
        if stamp.utcoffset() is None or stamp.second or stamp.microsecond:
            raise ValueError("invalid provider minute clock")
        rows.append([int(stamp.timestamp()),*item[1:]])
    return _base(proof,day,review,rows,request_url,expected_sha256,received_at,now=now)

def verify_batch(batch,review,*,now=None):
    try:checked=_base(batch["catalogue"],batch["trade_day"],review,batch["rows"],
        batch["request_url"],batch["response_sha256"],batch["received_at"],now=now)
    except (KeyError,TypeError) as exc:raise ValueError("invalid active historical batch") from exc
    if canonical(checked)!=canonical(batch):raise ValueError("active historical batch mismatch")
    return checked

def reviewed_day(reader,code,day):
    if reader.service!="reader" or code not in INDICES:raise ValueError("trusted market reader required")
    with reader.transaction() as c:
        return reviewed_calendar_day(calendar_rows(c,day,day),INDICES[code],day)

def publish(pool,reader,owner,account,binding,batch,*,now=None):
    """Internal immutable store, owner-selected route and actual calendar rechecked.

    No producer is installed; any future network acquisition must use a trusted
    shared persistent budget and authenticated provider profile before this call.
    """
    scope=_scope(pool,owner,account);_binding(binding)
    identity=batch["identity"];review=reviewed_day(reader,identity["instrument"],batch["trade_day"])
    verify_batch(batch,review,now=now)
    keys=dict(scope,instrument=identity["instrument"],kind=identity["kind"],
        series=batch["identity"]["series_key"],day=batch["trade_day"])
    with pool.workspace(owner) as c:
        if selected_account(c,owner,account)!=binding:return "account_unavailable"
        result=c.execute(text("""INSERT INTO gb_private.upstox_active_minute_batches
            (owner_id,account_id,instrument,kind,series_key,trade_day,content_digest,evidence_digest,payload)
            VALUES(:owner,:account,:instrument,:kind,:series,CAST(:day AS date),:content,:evidence,CAST(:payload AS jsonb))
            ON CONFLICT DO NOTHING RETURNING content_digest"""),
            dict(keys,content=batch["content_sha256"],evidence=batch["evidence_sha256"],payload=canonical(batch))).scalar_one_or_none()
        if result is not None:return "stored"
        retained=c.execute(text("""SELECT content_digest,evidence_digest,payload FROM gb_private.upstox_active_minute_batches
            WHERE owner_id=:owner AND account_id=:account
            AND series_key=:series AND trade_day=CAST(:day AS date)"""),keys).mappings().one()
        if retained["content_digest"]!=batch["content_sha256"]:return "archive_conflict"
        old=verify_batch(retained["payload"],review,now=now)
        if old["evidence_sha256"]!=retained["evidence_digest"]:raise ValueError("retained evidence mismatch")
        return "already_stored"

def read_batch(pool,reader,owner,account,code,day,kind,series_key,*,now=None):
    """Internal-only archive read. No share/export or trading authority."""
    scope=_scope(pool,owner,account);hash_text(series_key)
    if kind not in ("active_future","active_option") or code not in INDICES:raise ValueError("invalid active archive scope")
    review=reviewed_day(reader,code,day)
    if review.get("status")!="open" or not review.get("source_review"):return None
    with pool.workspace(owner) as c:
        if selected_account(c,owner,account) is None:return None
        row=c.execute(text("""SELECT content_digest,evidence_digest,payload FROM gb_private.upstox_active_minute_batches
            WHERE owner_id=:owner AND account_id=:account AND instrument=:instrument AND kind=:kind
            AND series_key=:series AND trade_day=CAST(:day AS date)"""),
            dict(scope,instrument=code,kind=kind,series=series_key,day=day)).mappings().first()
        if row is None:return None
        if row["payload"]["calendar"]!=_calendar(code,day,review):return None
        batch=verify_batch(row["payload"],review,now=now)
        if (batch["content_sha256"]!=row["content_digest"] or batch["evidence_sha256"]!=row["evidence_digest"]
            or batch["identity"]["series_key"]!=series_key or batch["identity"]["instrument"]!=code
            or batch["identity"]["kind"]!=kind or batch["trade_day"]!=day):
            raise ValueError("retained active archive identity mismatch")
        return batch
