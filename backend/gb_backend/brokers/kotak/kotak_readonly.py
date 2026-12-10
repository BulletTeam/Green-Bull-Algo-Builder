"""Interactive, read-only Kotak Neo REST portfolio probe. No order mutation."""
import argparse
import datetime as dt
from decimal import Decimal, InvalidOperation
import getpass
import json
import re
import sys
import time
from urllib.parse import urlsplit

LOGIN = "https://mis.kotaksecurities.com/login/1.0/tradeApiLogin"
VALIDATE = "https://mis.kotaksecurities.com/login/1.0/tradeApiValidate"
PATHS = {"holdings":"/portfolio/v1/holdings", "positions":"/quick/user/positions",
         "orders":"/quick/user/orders", "trades":"/quick/user/trades", "limits":"/quick/user/limits"}
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 10000

class NeoError(Exception):
    pass

def secret(value):
    if not isinstance(value,str) or not 1<=len(value)<=16384 or any(not 33<=ord(c)<=126 for c in value):
        raise NeoError("invalid_credential")
    return value

def base_url(value):
    if not isinstance(value,str):
        raise NeoError("invalid_broker_host")
    try:
        p=urlsplit(value)
        host=p.hostname
        if (p.scheme!="https" or not host or not host.endswith(".kotaksecurities.com")
                or p.netloc!=host or p.path not in ("","/") or p.query or p.fragment
                or not re.fullmatch(r"[a-z0-9.-]+",host)):
            raise NeoError("invalid_broker_host")
        return "https://"+host
    except ValueError:
        raise NeoError("invalid_broker_host") from None

def unique(pairs):
    result={}
    for k,v in pairs:
        if k in result:raise NeoError("invalid_json")
        result[k]=v
    return result

def reject_constant(value):
    raise NeoError("invalid_json")

def request(session,method,url,headers,*,allow_list=False,**kwargs):
    try:
        with session.request(method,url,headers=headers,timeout=(5,15),stream=True,
                             allow_redirects=False,**kwargs) as r:
            if r.status_code in (401,403):raise NeoError("authentication_denied")
            if r.status_code==429:raise NeoError("rate_limited")
            if r.status_code!=200:raise NeoError("broker_http_failure")
            raw=bytearray()
            deadline=time.monotonic()+30
            for chunk in r.iter_content(65536):
                if time.monotonic()>deadline:raise NeoError("response_timeout")
                if len(raw)+len(chunk)>MAX_BYTES:raise NeoError("response_too_large")
                raw.extend(chunk)
            data=json.loads(raw,object_pairs_hook=unique,parse_constant=reject_constant)
            if not isinstance(data,dict) and not (allow_list and isinstance(data,list)):
                raise NeoError("invalid_response")
            return data
    except NeoError:raise
    except Exception:raise NeoError("transport_or_response_failure") from None

def login_data(value,kind):
    data=value.get("data")
    if (not isinstance(data,dict) or data.get("status")!="success" or data.get("kType")!=kind):
        raise NeoError("login_denied")
    return secret(data.get("token")),secret(data.get("sid")),data

def login_inputs(consumer,mobile,ucc,totp,mpin):
    # Trim incidental clipboard whitespace without changing credential content.
    if not isinstance(consumer,str):
        raise NeoError("invalid_api_token_format")
    consumer=consumer.strip()
    try:
        secret(consumer)
    except NeoError:
        raise NeoError("invalid_api_token_format") from None
    if not isinstance(mobile,str):
        raise NeoError("invalid_mobile_format")
    mobile=mobile.strip().replace(" ","").replace("-","")
    # Indian local numbers can be safely normalized to their ISD form.
    if re.fullmatch(r"[0-9]{10}",mobile):
        mobile="+91"+mobile
    elif re.fullmatch(r"91[0-9]{10}",mobile):
        mobile="+"+mobile
    if not re.fullmatch(r"\+[1-9][0-9]{7,14}",mobile) or (mobile.startswith("+91") and len(mobile)!=13):
        raise NeoError("invalid_mobile_format")
    if not isinstance(ucc,str) or not re.fullmatch(r"[A-Za-z0-9]{1,32}",ucc.strip()):
        raise NeoError("invalid_ucc_format")
    if not isinstance(mpin,str) or not re.fullmatch(r"[0-9]{6}",mpin.strip()):
        raise NeoError("invalid_mpin_format")
    if not isinstance(totp,str) or not re.fullmatch(r"[0-9]{6}",totp.strip()):
        raise NeoError("invalid_totp_format")
    return consumer,mobile,ucc.strip(),totp.strip(),mpin.strip()


def _verified_trade_account(expected,reported):
    """Only a full UCC returned by Trade validation proves account identity."""
    if (not isinstance(reported,str) or not re.fullmatch(r"[A-Za-z0-9]{1,32}",reported)
            or reported.upper() in {"NA","NULL","REDACTED"}
            or re.search(r"[Xx]{3,}",reported)):
        return False
    if reported!=expected:
        raise NeoError("kotak_account_identity_mismatch")
    return True


def authenticate(session,consumer,mobile,ucc,totp,mpin,*,feed=False,with_account_proof=False):
    consumer,mobile,ucc,totp,mpin=login_inputs(consumer,mobile,ucc,totp,mpin)
    headers={"Authorization":secret(consumer),"neo-fin-key":"neotradeapi","Content-Type":"application/json"}
    view,sid,_=login_data(request(session,"POST",LOGIN,headers,json={"mobileNumber":mobile,"ucc":ucc,"totp":totp}),"View")
    token,sid,data=login_data(request(session,"POST",VALIDATE,{**headers,"Auth":view,"sid":sid},json={"mpin":mpin}),"Trade")
    base=base_url(data.get("baseUrl"))
    verified=_verified_trade_account(ucc,data.get("ucc"))
    if feed:return data.get("feedUrl"),sid,ucc
    headers={"Auth":token,"Sid":sid,"neo-fin-key":"neotradeapi",
                                         "Accept":"application/json","Content-Type":"application/x-www-form-urlencoded"}
    if with_account_proof:return base,headers,verified
    return base,headers

def text_field(value):
    if not isinstance(value,str) or not 1<=len(value)<=128 or any(ord(c)<32 for c in value):
        raise NeoError("invalid_row")
    return value

def number(value,integer=False,nonnegative=False):
    if type(value) not in (int,float,str) or len(str(value))>48:
        raise NeoError("invalid_number")
    try:n=Decimal(str(value))
    except InvalidOperation:raise NeoError("invalid_number") from None
    if not n.is_finite() or abs(n)>Decimal("1e15") or not -18<=n.as_tuple().exponent<=18 or (integer and n!=n.to_integral_value()) or (nonnegative and n<0):
        raise NeoError("invalid_number")
    return int(n) if integer else str(n)

def documented_empty(value,kind):
    # Kotak's official smoke test treats 5203 as no orders/trades/positions.
    # Do not accept conflicting payloads or apply this to holdings/funds.
    return (kind in ("orders","trades","positions") and
            value.get("stat")=="Not_Ok" and value.get("stCode")==5203 and
            value.get("data") in (None,[]) and not value.get("error") and not value.get("Error"))


def read_rows(value,kind):
    if documented_empty(value,kind):
        return []
    if value.get("stCode")==1003:
        raise NeoError("authentication_denied")
    # A broker error must not be converted into an empty portfolio.
    if value.get("stat") not in (None,"Ok","ok") or value.get("stCode") not in (None,200):
        raise NeoError("broker_report_unavailable")
    if kind!="holdings" and (value.get("stat") not in ("Ok","ok") or value.get("stCode")!=200):
        raise NeoError("broker_report_unavailable")
    data=value.get("data")
    if not isinstance(data,list) or len(data)>MAX_ROWS or any(not isinstance(x,dict) for x in data):
        raise NeoError("invalid_report_rows")
    return data

def normalize(value,kind):
    if not isinstance(value,dict) or kind not in PATHS:raise NeoError("invalid_report")
    if kind=="limits":
        if value.get("stCode")==1003:
            raise NeoError("authentication_denied")
        if value.get("stat") not in ("Ok","ok") or value.get("stCode")!=200:
            raise NeoError("broker_report_unavailable")
        return {k:number(value[k]) for k in ("Net","MarginUsed","CollateralValue") if k in value}
    output=[]
    for r in read_rows(value,kind):
        if kind=="holdings":
            item={"symbol":text_field(r.get("symbol")),"segment":text_field(r.get("exchangeSegment")),
                  "quantity":number(r.get("quantity"),True,True),"average_price":number(r.get("averagePrice"),nonnegative=True),
                  "market_value":number(r.get("mktValue"),nonnegative=True)}
        elif kind=="positions":
            item={"symbol":text_field(r.get("trdSym")),"segment":text_field(r.get("exSeg")),
                  "product":text_field(r.get("prod")),"quantity":number(r.get("qty"),True)}
        else:
            item={"order_id":text_field(r.get("nOrdNo")),"symbol":text_field(r.get("trdSym")),
                  "quantity":number(r.get("qty"),True,True)}
            if kind=="orders":item["status"]=text_field(r.get("ordSt"))
            else:item["filled_quantity"]=number(r.get("fldQty"),True,True)
        # Retain documented optional identifiers/quantities for diagnostics.
        if kind in ("orders","trades"):
            for field,key in (("exSeg","segment"),("prod","product"),("trnsTp","side")):
                if r.get(field) not in (None,""):
                    item[key]=text_field(r[field])
            if kind=="orders" and r.get("fldQty") not in (None,""):
                item["filled_quantity"]=number(r["fldQty"],True,True)
            if kind=="trades" and r.get("flId") not in (None,""):
                item["fill_id"]=text_field(r["flId"])
        if kind=="positions":
            for field,key in (("flBuyQty","day_buy_quantity"),("flSellQty","day_sell_quantity")):
                if r.get(field) not in (None,""):
                    item[key]=number(r[field],True,True)
        output.append(item)
    if kind=="orders" and any(r.get("filled_quantity",0)>r["quantity"] for r in output):
        raise NeoError("invalid_order_fill_quantity")
    if kind in ("holdings","positions"):
        fields=("segment","symbol") if kind=="holdings" else ("segment","symbol","product")
        if len({tuple(r[k] for k in fields) for r in output})!=len(output):raise NeoError("duplicate_report_scope")
    if kind=="orders" and len({r["order_id"] for r in output})!=len(output):
        raise NeoError("duplicate_order_id")
    return output

def fetch_reports(session,base,headers):
    base=base_url(base)
    reports={}
    for kind,path in PATHS.items():
        response=None
        try:
            if kind=="limits":
                response=request(session,"POST",base+path,headers,data={"jData":json.dumps({"seg":"ALL","exch":"ALL","prod":"ALL"})})
            else:response=request(session,"GET",base+path,headers)
            data=normalize(response,kind)
            if kind=="limits" and "Net" not in data:raise NeoError("missing_net_limit")
            reports[kind]={"ok":True,"data":data}
            if documented_empty(response,kind):
                reports[kind]["broker_code"]=5203
                reports[kind]["state"]="no_data"
        except NeoError as e:
            reports[kind]={"ok":False,"error":str(e)}
            if isinstance(response,dict):
                code=response.get("stCode")
                if type(code) is int and 0<=code<=999999999:
                    reports[kind]["broker_code"]=code
            if str(e) in ("authentication_denied","rate_limited","transport_or_response_failure","response_timeout","broker_http_failure"):
                break
    report={"provider":"kotak","observed_at":dt.datetime.now(dt.timezone.utc).isoformat(),
            "complete":len(reports)==len(PATHS) and all(r["ok"] for r in reports.values()),
            "atomic_snapshot":False,"account_independently_verified":False,
            "live_orders_enabled":False,"execution_eligible":False,"reports":reports,
            "source":"kotak_account_observation","coverage":{k:("reported" if reports.get(k,{}).get("ok") is True else "unavailable" if k in reports else "not_fetched") for k in PATHS}}
    from kotak_reconcile import inspect
    report["reconciliation"]=inspect(report)
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--confirm-read-only",action="store_true")
    p.add_argument("--show-private-data",action="store_true",help="Print financial rows on your private local terminal")
    p.add_argument("--private-html",help="New HTML report path in an existing private directory outside the repo")
    a=p.parse_args(argv)
    if not a.confirm_read_only:p.error("Explicit --confirm-read-only required")
    try:
        import requests
        consumer=getpass.getpass("Kotak Trade API token: ")
        mobile=getpass.getpass("Registered mobile (+91...): ")
        ucc=getpass.getpass("UCC: ")
        mpin=getpass.getpass("MPIN: ")
        totp=getpass.getpass("Current authenticator TOTP: ")
        with requests.Session() as session:
            session.trust_env=False
            base,headers=authenticate(session,consumer,mobile,ucc,totp,mpin)
            report=fetch_reports(session,base,headers)
        if a.private_html:
            from kotak_portfolio_report import save
            save(report,a.private_html)
            report["private_html_saved"]=True
        if not a.show_private_data:
            for kind,value in report["reports"].items():
                if value["ok"]:
                    rows=value.pop("data")
                    value["count" if kind!="limits" else "fields_received"]=len(rows)
        print(json.dumps(report,sort_keys=True))
        return 0 if report["complete"] else 1
    except NeoError as e:
        print(json.dumps({"provider":"kotak","error":str(e),"live_orders_enabled":False}),file=sys.stderr)
    except Exception:
        print("KOTAK READ-ONLY CHECK FAILED",file=sys.stderr)
    return 1

if __name__=="__main__":raise SystemExit(main())
