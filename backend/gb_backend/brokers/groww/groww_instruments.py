"""Bounded public Groww CSV catalog diagnostic, not an execution instrument registry."""
import argparse
import csv
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import re
import sys
import time
from pathlib import Path
from kotak_readonly import NeoError

URL="https://growwapi-assets.groww.in/instruments/instrument.csv"
MAX_BYTES=64*1024*1024
MAX_ROWS=500000
KEYS=("exchange","segment","exchange_token","trading_symbol","groww_symbol","instrument_type")
META=("isin","series","underlying_symbol","underlying_exchange_token","expiry_date",
      "strike_price","lot_size","tick_size","freeze_quantity","is_reserved","buy_allowed","sell_allowed")

def parse(raw):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:raise NeoError("invalid_master_input")
    try:
        reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
        header=[x.strip() for x in next(reader)]
        if not set(KEYS)<=set(header) or len(set(header))!=len(header):raise NeoError("invalid_master_headers")
        result={};tokens=set();skipped=0
        for n,values in enumerate(reader,1):
            if n>MAX_ROWS:raise NeoError("master_row_limit")
            if not values:continue
            if len(values)!=len(header):raise NeoError("invalid_master_row")
            r={k:v.strip() for k,v in zip(header,values)}
            ex,seg,tok,sym,gs,kind=(r[k] for k in KEYS)
            if ex not in ("NSE","BSE") or seg not in ("CASH","FNO"):
                skipped+=1;continue
            if not re.fullmatch(r"[0-9]{1,20}",tok) or any(not 1<=len(v)<=128 or any(ord(c)<32 for c in v) for v in (sym,gs,kind)):
                raise NeoError("invalid_master_identity")
            token=(ex,seg,tok)
            if token in tokens or gs in result:raise NeoError("duplicate_master_identity")
            tokens.add(token)
            result[gs]={k:r[k] for k in KEYS}
            result[gs].update({k+"_raw":r[k] for k in META if k in r})
        if not result:raise NeoError("empty_master")
        return result,skipped
    except (UnicodeError,csv.Error,StopIteration):
        raise NeoError("invalid_master_csv") from None

def lookup(rows,exchange,segment,symbol):
    matches=[r for r in rows.values() if (r["exchange"],r["segment"],r["trading_symbol"])==(exchange,segment,symbol)]
    if len(matches)!=1:raise NeoError("missing_or_ambiguous_symbol")
    return dict(matches[0])


def contract_evidence(rows,*,exchange,exchange_token,groww_symbol,trading_symbol,underlying_symbol,
                      underlying_token,expiry,strike,option_type,as_of):
    """Exact option identity and contract metadata from a parsed public catalog.

    This is catalog evidence only. No catalog date, account entitlement, market
    depth or execution permission can be established from the CSV alone.
    """
    if (exchange not in ("NSE","BSE") or option_type not in ("CE","PE")
            or type(as_of) is not dt.date or not isinstance(expiry,str)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",expiry)
            or any(not isinstance(x,str) or not re.fullmatch(r"[0-9]{1,20}",x)
                   for x in (exchange_token,underlying_token))
            or any(not isinstance(x,str) or not 1<=len(x)<=128
                   for x in (groww_symbol,trading_symbol,underlying_symbol))):
        raise NeoError("invalid_contract_identity")
    try:expiration=dt.date.fromisoformat(expiry)
    except ValueError:raise NeoError("invalid_contract_identity") from None
    if expiration<as_of:raise NeoError("expired_contract")
    def number(value):
        if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?",value):
            raise NeoError("contract_metadata_unavailable")
        try:n=Decimal(value)
        except InvalidOperation:raise NeoError("contract_metadata_unavailable") from None
        if n<=0:raise NeoError("contract_metadata_unavailable")
        return n
    desired=number(strike)
    if not isinstance(rows,dict):raise NeoError("catalog_unavailable")
    row=rows.get(groww_symbol)
    expected={"exchange":exchange,"segment":"FNO","exchange_token":exchange_token,
              "groww_symbol":groww_symbol,"trading_symbol":trading_symbol,
              "instrument_type":option_type,"underlying_symbol_raw":underlying_symbol,
              "underlying_exchange_token_raw":underlying_token,"expiry_date_raw":expiry}
    if not isinstance(row,dict) or any(row.get(k)!=v for k,v in expected.items()):
        raise NeoError("contract_identity_mismatch")
    if number(row.get("strike_price_raw"))!=desired:raise NeoError("contract_identity_mismatch")
    spot=[r for r in rows.values() if isinstance(r,dict) and
          (r.get("exchange"),r.get("segment"),r.get("exchange_token"))==(exchange,"CASH",underlying_token)]
    if len(spot)!=1 or spot[0].get("trading_symbol")!=underlying_symbol:
        raise NeoError("underlying_identity_unverified")
    lot=number(row.get("lot_size_raw"));tick=number(row.get("tick_size_raw"))
    freeze=number(row.get("freeze_quantity_raw"))
    if lot!=lot.to_integral_value() or freeze!=freeze.to_integral_value() or freeze<lot or freeze>10**9:
        raise NeoError("contract_metadata_unavailable")
    def flag(key):
        value=row.get(key+"_raw")
        if isinstance(value,str) and value.lower() in ("true","false"):
            return value.lower()=="true"
        return None
    return dict(source="groww_public_csv",exchange=exchange,segment="FNO",
        exchange_token=exchange_token,groww_symbol=groww_symbol,trading_symbol=trading_symbol,
        expiry=expiry,strike=format(desired,"f"),option_type=option_type,
        lot_size=int(lot),tick_size=format(tick,"f"),freeze_quantity=int(freeze),
        buy_allowed=flag("buy_allowed"),sell_allowed=flag("sell_allowed"),is_reserved=flag("is_reserved"),
        master_date_verified=False,account_entitlement_verified=False,execution_eligible=False,
        live_orders_enabled=False)

def resolve_live_option_identity(catalog,exchange,underlying,trading_symbol):
    """Translate a parsed Groww contract into identity and raw GB terms.

    This adapter validates the broker's catalog linkage only. The common
    engine still owns session, expiry, lot and price-grid policy.
    """
    spot=lookup(catalog,exchange,"CASH",underlying)
    row=lookup(catalog,exchange,"FNO",trading_symbol)
    if (spot["instrument_type"]!="INDEX" or row["instrument_type"] not in ("CE","PE")
            or row.get("underlying_symbol_raw")!=underlying
            or row.get("underlying_exchange_token_raw")!=spot["exchange_token"]
            or not re.fullmatch(r"[0-9]{1,20}",row["exchange_token"])):
        raise ValueError("run contract underlying mismatch")
    return dict(trading_symbol=row["trading_symbol"],groww_symbol=row["groww_symbol"],
                exchange_token=row["exchange_token"],underlying_token=spot["exchange_token"],
                option_type=row["instrument_type"],
                expiry_raw=row["expiry_date_raw"],lot_size_raw=row["lot_size_raw"],
                tick_size_raw=row["tick_size_raw"],strike_price_raw=row["strike_price_raw"])


def download(session):
    try:
        with session.request("GET",URL,headers={"Accept":"text/csv"},timeout=(5,20),
                             stream=True,allow_redirects=False) as r:
            if r.status_code==429:raise NeoError("rate_limited")
            if r.status_code!=200:raise NeoError("master_download_failed")
            raw=bytearray();deadline=time.monotonic()+120
            for chunk in r.iter_content(65536):
                if time.monotonic()>deadline:raise NeoError("master_download_timeout")
                if len(raw)+len(chunk)>MAX_BYTES:raise NeoError("master_too_large")
                raw.extend(chunk)
            return bytes(raw)
    except NeoError:raise
    except Exception:raise NeoError("master_download_failed") from None

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--confirm-read-only",action="store_true")
    p.add_argument("--csv",type=Path)
    p.add_argument("--exchange",choices=("NSE","BSE"),default="NSE")
    p.add_argument("--segment",choices=("CASH","FNO"),default="CASH")
    p.add_argument("--symbol")
    a=p.parse_args(argv)
    if not a.confirm_read_only:p.error("--confirm-read-only required")
    try:
        if a.csv:
            with a.csv.open("rb") as f:raw=f.read(MAX_BYTES+1)
        else:
            import requests
            with requests.Session() as s:
                s.trust_env=False;raw=download(s)
        rows,skipped=parse(raw)
        result={"source":"offline_unverified" if a.csv else "groww_public_csv",
                "observed_at":dt.datetime.now(dt.timezone.utc).isoformat(),
                "sha256":hashlib.sha256(raw).hexdigest(),"rows":len(rows),"unsupported_rows":skipped,
                "master_date_verified":False,"execution_eligible":False}
        if a.symbol:result["match"]=lookup(rows,a.exchange,a.segment,a.symbol)
        print(json.dumps(result,sort_keys=True));return 0
    except NeoError as e:print(json.dumps({"error":str(e),"execution_eligible":False}),file=sys.stderr)
    except Exception:print(json.dumps({"error":"master_check_failed","execution_eligible":False}),file=sys.stderr)
    return 1

if __name__=="__main__":raise SystemExit(main())
