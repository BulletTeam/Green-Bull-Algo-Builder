"""Validated read-only Kotak instrument master for exact symbol/token lookup."""
import csv
import datetime as dt
import hashlib
import io
import json
import re
import time
from decimal import Decimal
from urllib.parse import urlsplit
from kotak_readonly import base_url,request,secret,NeoError
from gb_backend.execution.execution_safety import valid_contract_price

SEGMENTS=("nse_cm","bse_cm","nse_fo","bse_fo")
MAX_BYTES=64*1024*1024
MAX_ROWS=500000
REQUIRED={"pSymbol","pExchSeg","pTrdSymbol"}

def master_link(value,segment,today):
    if segment not in SEGMENTS or not isinstance(value,str) or type(today) is not dt.date:
        raise NeoError("invalid_master_link")
    try:p=urlsplit(value)
    except ValueError:raise NeoError("invalid_master_link") from None
    if p.scheme!="https" or p.netloc!="lapi.kotaksecurities.com" or p.query or p.fragment:
        raise NeoError("invalid_master_link")
    pattern=r"/wso2-scripmaster/v1/prod/(\d{4}-\d{2}-\d{2})/(transformed(?:-v1)?)/("+segment+r"(?:-v1)?\.csv)"
    match=re.fullmatch(pattern,p.path)
    if not match:raise NeoError("invalid_master_link")
    try:day=dt.date.fromisoformat(match[1])
    except ValueError:raise NeoError("invalid_master_date") from None
    if day>today or (today-day).days>7:raise NeoError("stale_master_date")
    return value,day

def select_link(data,segment,today):
    if segment not in SEGMENTS:raise NeoError("unsupported_segment")
    body=data.get("data") if isinstance(data,dict) else None
    paths=body.get("filesPaths") if isinstance(body,dict) else None
    if not isinstance(paths,list) or len(paths)>32 or any(not isinstance(x,str) for x in paths):
        raise NeoError("invalid_master_list")
    matches=[p for p in paths if p.rsplit("/",1)[-1] in (segment+".csv",segment+"-v1.csv")]
    if len(matches)!=1:raise NeoError("missing_or_ambiguous_master")
    return master_link(matches[0],segment,today)

def parse(raw,segment):
    if segment not in SEGMENTS or not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
        raise NeoError("invalid_master_input")
    try:
        reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
        header=[v.strip() for v in next(reader)]
        if not REQUIRED<=set(header) or len(set(header))!=len(header):
            raise NeoError("invalid_master_headers")
        found={}
        for values in reader:
            if not values:continue
            if len(values)!=len(header) or len(found)>=MAX_ROWS:
                raise NeoError("invalid_master_rows")
            row={k:v.strip() for k,v in zip(header,values)}
            token=row["pSymbol"];symbol=row["pTrdSymbol"]
            if (row["pExchSeg"]!=segment or not re.fullmatch(r"[0-9]{1,20}",token)
                or not 1<=len(symbol)<=128 or any(ord(x)<32 for x in symbol)):
                raise NeoError("invalid_master_identity")
            key=(segment,token)
            if key in found:raise NeoError("duplicate_master_token")
            # Retain the raw expiry and lot fields; do not guess scaling or expiry.
            item={"segment":segment,"token":token,"trading_symbol":symbol}
            for col,out in (("pISIN","isin"),("lLotSize","lot_raw"),("lExpiryDate","expiry_raw"),("pOptionType","option_type"),("dTickSize","tick_raw"),("lFreezeQty","freeze_raw"),("dStrikePrice","strike_raw")):
                if col in row:item[out]=row[col]
            if segment.endswith("_fo"):
                for col,out in (("pSymbolName","underlying_raw"),("pInstType","instrument_type"),
                                ("pExpiryDate","expiry_epoch_raw"),("dStrikePrice;","strike_paise_raw"),
                                ("lFreezeQty","freeze_raw"),("dTickSize","tick_raw"),
                                ("lPrecision","precision_raw")):
                    if col in row:item[out]=row[col]
            found[key]=item
        if not found:raise NeoError("empty_master")
        return found
    except (UnicodeError,csv.Error,StopIteration):
        raise NeoError("invalid_master_csv") from None

def lookup(rows,segment,symbol):
    matches=[item for (ex,_),item in rows.items() if ex==segment and item["trading_symbol"]==symbol]
    if len(matches)!=1:raise NeoError("missing_or_ambiguous_symbol")
    return dict(matches[0])


def _positive_master_decimal(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,8})?",value):
        raise NeoError("invalid_kotak_option_value")
    exact=Decimal(value)
    if exact<=0:raise NeoError("invalid_kotak_option_value")
    return exact


def _positive_master_quantity(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,9}",value) or int(value)<=0:
        raise NeoError("invalid_kotak_option_quantity")
    return int(value)


def resolve_index_option(rows,source,canonical,today):
    """Exact same-day Kotak option identity and quantity evidence, not a send permit.

    The official SDK uses UTC epoch seconds in F&O pExpiryDate and scales
    dStrikePrice; by 100. Keep the broker tick and precision raw until price
    increment units are independently verified. Do not substitute a data token.
    """
    if type(today) is not dt.date or not isinstance(canonical,dict):
        raise NeoError("invalid_kotak_option_scope")
    exchange=canonical.get("exchange")
    underlying=canonical.get("underlying_symbol")
    side=canonical.get("option_type")
    if (exchange not in ("NSE","BSE") or canonical.get("segment")!="FNO" or side not in ("CE","PE")
            or not isinstance(underlying,str) or not re.fullmatch(r"[A-Z][A-Z0-9]{0,31}",underlying)):
        raise NeoError("invalid_kotak_option_scope")
    expiry=canonical.get("expiry")
    try:
        if not isinstance(expiry,str) or dt.date.fromisoformat(expiry).isoformat()!=expiry:
            raise ValueError()
    except ValueError:raise NeoError("invalid_kotak_option_scope") from None
    if expiry<today.isoformat():raise NeoError("expired_kotak_option")
    strike=_positive_master_decimal(canonical.get("strike"))
    lot=canonical.get("lot_size")
    if type(lot) is not int or not 1<=lot<=999999999:raise NeoError("invalid_kotak_option_scope")
    segment=exchange.lower()+"_fo"
    if (not isinstance(rows,dict) or not isinstance(source,dict) or source.get("segment")!=segment
            or source.get("master_day")!=today.isoformat() or source.get("same_day") is not True
            or type(source.get("rows")) is not int or source["rows"]!=len(rows)
            or not isinstance(source.get("sha256"),str) or not re.fullmatch(r"[0-9a-f]{64}",source["sha256"])):
        raise NeoError("unverified_kotak_option_master")
    matches=[]
    for item in rows.values():
        if (item.get("segment")!=segment or item.get("instrument_type")!="OPTIDX"
                or item.get("underlying_raw")!=underlying or item.get("option_type")!=side):continue
        epoch=item.get("expiry_epoch_raw")
        if not isinstance(epoch,str) or not re.fullmatch(r"[0-9]{9,10}",epoch):
            raise NeoError("unverified_kotak_option_expiry")
        if dt.datetime.fromtimestamp(int(epoch),dt.timezone.utc).date().isoformat()!=expiry:
            continue
        raw_strike=_positive_master_decimal(item.get("strike_paise_raw"))
        if raw_strike!=raw_strike.to_integral_value():
            raise NeoError("unverified_kotak_option_strike")
        if raw_strike==strike*100:matches.append(item)
    if len(matches)!=1:raise NeoError("missing_or_ambiguous_kotak_option")
    item=matches[0]
    if _positive_master_quantity(item.get("lot_raw"))!=lot:raise NeoError("kotak_option_lot_mismatch")
    freeze=_positive_master_quantity(item.get("freeze_raw"))
    if freeze<lot:raise NeoError("invalid_kotak_option_quantity")
    _positive_master_decimal(item.get("tick_raw"))
    precision=item.get("precision_raw")
    if not isinstance(precision,str) or not re.fullmatch(r"[0-8]",precision):
        raise NeoError("unverified_kotak_option_tick")
    return dict(provider="kotak",exchange=exchange,segment="FNO",underlying_symbol=underlying,
                expiry=expiry,strike=format(strike,"f"),option_type=side,lot_size=lot,freeze_quantity=freeze,
                instrument_key=item["token"],trading_symbol=item["trading_symbol"],
                broker_tick_raw=item["tick_raw"],broker_price_precision=int(precision),
                master_day=source["master_day"],master_sha256=source["sha256"],
                execution_eligible=False,live_orders_enabled=False)


# Reviewed against the exchange's index-option Price Steps sections. The
# local review window is not an NSE effective-date or expiry assertion.
_NSE_TICK_REVIEWS=(dt.date(2026,12,8),dt.date(2026,12,14),dt.date(2027,1,2))
_NSE_INDEX_OPTION_TICK_SOURCES={
    "NIFTY":"https://betanseapi.nseindia.com/static/products-services/equity-derivatives-nifty50",
    "BANKNIFTY":"https://betanseapi.nseindia.com/static/products-services/equity-derivatives-banknifty",
}


def _nse_tick_review_on(today):
    """Use only an already reviewed exchange specification within its original window."""
    if type(today) is not dt.date:
        raise NeoError("nse_option_tick_review_stale")
    for reviewed in reversed(_NSE_TICK_REVIEWS):
        if 0<=(today-reviewed).days<=3:
            return reviewed
    raise NeoError("nse_option_tick_review_stale")


def verify_nse_index_option_tick(mapping,today,*,limit_price=None):
    """Verify an exact same-day NSE NIFTY/BANKNIFTY option grid, never round a price."""
    reviewed=_nse_tick_review_on(today)
    if (not isinstance(mapping,dict) or mapping.get("provider")!="kotak"
            or mapping.get("exchange")!="NSE" or mapping.get("segment")!="FNO"
            or mapping.get("option_type") not in ("CE","PE")
            or mapping.get("underlying_symbol") not in _NSE_INDEX_OPTION_TICK_SOURCES
            or mapping.get("master_day")!=today.isoformat()
            or mapping.get("execution_eligible") is not False):
        raise NeoError("nse_option_tick_scope_unverified")
    try:
        expiry=dt.date.fromisoformat(mapping["expiry"])
        if expiry.isoformat()!=mapping["expiry"] or expiry<today:raise ValueError()
    except (KeyError,TypeError,ValueError):
        raise NeoError("nse_option_tick_scope_unverified") from None
    exchange_tick=Decimal("0.05")
    # Compare, don't infer: only the two-decimal raw broker representation
    # agreeing exactly with the independent exchange price step is accepted.
    if (type(mapping.get("broker_price_precision")) is not int or mapping["broker_price_precision"]!=2
            or _positive_master_decimal(mapping.get("broker_tick_raw"))!=exchange_tick*100):
        raise NeoError("kotak_tick_broker_exchange_mismatch")
    if limit_price is not None and not valid_contract_price(_positive_master_decimal(limit_price),exchange_tick):
        raise NeoError("kotak_limit_off_tick")
    return dict(mapping,tick_size="0.05",tick_size_verified=True,
                tick_source=_NSE_INDEX_OPTION_TICK_SOURCES[mapping["underlying_symbol"]],
                tick_reviewed=reviewed.isoformat(),
                execution_eligible=False,live_orders_enabled=False)

def download(session,url):
    # Validate the public file URL even when called directly, not just by fetch.
    if not isinstance(url,str):raise NeoError("invalid_master_link")
    match=re.fullmatch(r"https://lapi\.kotaksecurities\.com/wso2-scripmaster/v1/prod/([0-9]{4}-[0-9]{2}-[0-9]{2})/transformed(?:-v1)?/((?:nse|bse)_(?:cm|fo))(?:-v1)?\.csv",url)
    if not match:raise NeoError("invalid_master_link")
    try:day=dt.date.fromisoformat(match[1])
    except ValueError:raise NeoError("invalid_master_date") from None
    master_link(url,match[2],day)
    # No API token, broker session headers, or redirects to the file host.
    try:
        with session.request("GET",url,headers={"Accept":"text/csv"},timeout=(5,20),
                             stream=True,allow_redirects=False) as response:
            if response.status_code==429:raise NeoError("rate_limited")
            if response.status_code!=200:raise NeoError("master_download_failed")
            raw=bytearray()
            deadline=time.monotonic()+120
            for chunk in response.iter_content(65536):
                if time.monotonic()>deadline:raise NeoError("master_download_timeout")
                if len(raw)+len(chunk)>MAX_BYTES:raise NeoError("master_too_large")
                raw.extend(chunk)
            return bytes(raw)
    except NeoError:raise
    except Exception:raise NeoError("master_download_failed") from None

def fetch(session,base,consumer,segment,today):
    if segment not in SEGMENTS:raise NeoError("unsupported_segment")
    data=request(session,"GET",base_url(base)+"/script-details/1.0/masterscrip/file-paths",
                 {"Authorization":secret(consumer)})
    url,day=select_link(data,segment,today)
    # Use a separate cookie-free session for CSV download in the CLI caller.
    import requests
    with requests.Session() as files:
        files.trust_env=False
        raw=download(files,url)
    rows=parse(raw,segment)
    return rows,{"segment":segment,"master_day":day.isoformat(),"rows":len(rows),
                 "sha256":hashlib.sha256(raw).hexdigest(),"same_day":day==today,
                 "execution_eligible":False}

def read_strategy_contract_mappings(session,base,consumer,canonicals,*,today):
    """Verify every requested same-day canonical identity from one broker master."""
    if type(today) is not dt.date or not isinstance(canonicals,(tuple,list)) or not 1<=len(canonicals)<=8:
        raise NeoError("invalid_kotak_option_scope")
    _nse_tick_review_on(today)
    keys=[]
    for item in canonicals:
        if not isinstance(item,dict):raise NeoError("invalid_kotak_option_scope")
        # Reject unsupported instruments before even a catalog read.
        symbol=item.get("trading_symbol")
        if (item.get("exchange")!="NSE" or item.get("segment")!="FNO"
                or item.get("underlying_symbol") not in _NSE_INDEX_OPTION_TICK_SOURCES
                or item.get("option_type") not in ("CE","PE")
                or not isinstance(symbol,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9&._-]{0,127}",symbol)
                ):
            raise NeoError("kotak_strategy_contract_unverified")
        keys.append(("NSE",symbol))
    if len(set(keys))!=len(keys):raise NeoError("kotak_strategy_contract_ambiguous")
    rows,source=fetch(session,base,consumer,"nse_fo",today)
    mapped={}
    native_tokens=set()
    for key,canonical in zip(keys,canonicals):
        item=verify_nse_index_option_tick(resolve_index_option(rows,source,canonical,today),today)
        if item["instrument_key"] in native_tokens:raise NeoError("kotak_strategy_contract_ambiguous")
        native_tokens.add(item["instrument_key"])
        mapped[key]=item
    return mapped


def read_strategy_contract_mapping(session,base,consumer,canonical,*,today):
    """Translate one option without retaining any order authorization."""
    mapped=read_strategy_contract_mappings(session,base,consumer,[canonical],today=today)
    return next(iter(mapped.values()))


def main(argv=None):
    import argparse
    import getpass
    import sys
    from pathlib import Path
    from zoneinfo import ZoneInfo
    from kotak_readonly import authenticate
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--confirm-read-only",action="store_true")
    p.add_argument("--segment",choices=SEGMENTS,required=True)
    p.add_argument("--symbol",help="Exact broker trading symbol, not a guessed underlying name")
    p.add_argument("--csv",type=Path,help="Offline local master; no authentication or network")
    a=p.parse_args(argv)
    if not a.confirm_read_only:p.error("--confirm-read-only required")
    try:
        if a.csv:
            with a.csv.open("rb") as f:raw=f.read(MAX_BYTES+1)
            rows=parse(raw,a.segment)
            result={"segment":a.segment,"rows":len(rows),"sha256":hashlib.sha256(raw).hexdigest(),
                    "master_day":None,"same_day":False,"execution_eligible":False}
        else:
            import requests
            consumer=getpass.getpass("Kotak Trade API token: ")
            mobile=getpass.getpass("Registered mobile (+91...): ")
            ucc=getpass.getpass("UCC: ")
            mpin=getpass.getpass("MPIN: ")
            totp=getpass.getpass("Current authenticator TOTP: ")
            with requests.Session() as session:
                session.trust_env=False
                base,_=authenticate(session,consumer,mobile,ucc,totp,mpin)
                rows,result=fetch(session,base,consumer.strip(),a.segment,dt.datetime.now(ZoneInfo("Asia/Kolkata")).date())
        if a.symbol:result["match"]=lookup(rows,a.segment,a.symbol)
        print(json.dumps(result,sort_keys=True))
        return 0
    except NeoError as exc:
        print(json.dumps({"error":str(exc),"execution_eligible":False}),file=sys.stderr)
    except Exception:
        print(json.dumps({"error":"master_check_failed","execution_eligible":False}),file=sys.stderr)
    return 1

if __name__=="__main__":raise SystemExit(main())
