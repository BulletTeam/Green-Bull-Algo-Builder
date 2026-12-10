"""Validated read-only Kotak instrument master for exact symbol/token lookup."""
import csv
import datetime as dt
import hashlib
import io
import json
import re
import time
from urllib.parse import urlsplit
from kotak_readonly import base_url,request,secret,NeoError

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
            found[key]=item
        if not found:raise NeoError("empty_master")
        return found
    except (UnicodeError,csv.Error,StopIteration):
        raise NeoError("invalid_master_csv") from None

def lookup(rows,segment,symbol):
    matches=[item for (ex,_),item in rows.items() if ex==segment and item["trading_symbol"]==symbol]
    if len(matches)!=1:raise NeoError("missing_or_ambiguous_symbol")
    return dict(matches[0])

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
