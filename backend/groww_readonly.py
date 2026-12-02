"""Groww read-only account probe, with redacted output and bounded pagination."""
import argparse
import datetime as dt
import getpass
import hmac
import json
import re
import sys
from kotak_readonly import request,NeoError,number,text_field,secret

BASE="https://api.groww.in/v1"
SEGMENTS=("CASH","FNO")
MAX_ROWS=10000
ORDER_PAGES=3
ORDER_PAGE_SIZE=100
TRADE_PAGE_SIZE=50
TRADE_ORDER_LIMIT=10
FATAL={"authentication_denied","rate_limited","transport_or_response_failure",
       "response_timeout","broker_http_failure"}

def client_code(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9]{1,64}",value):
        raise NeoError("invalid_ucc_format")
    return value

def payload(session,headers,path,params=None):
    # Only internal fixed paths or strictly validated broker order IDs.
    data=request(session,"GET",BASE+path,headers,params=params)
    if data.get("status")!="SUCCESS":
        error=data.get("error")
        if isinstance(error,dict) and error.get("code")=="GA005":
            raise NeoError("authentication_denied")
        raise NeoError("groww_report_unavailable")
    body=data.get("payload")
    if not isinstance(body,dict):raise NeoError("invalid_groww_payload")
    return body

def records(body,key,max_rows=MAX_ROWS):
    rows=body.get(key)
    if not isinstance(rows,list) or len(rows)>max_rows or any(not isinstance(r,dict) for r in rows):
        raise NeoError("invalid_report_rows")
    return rows

def holdings(body):
    out=[]
    seen=set()
    for r in records(body,"holdings"):
        isin=text_field(r.get("isin"))
        if isin in seen:raise NeoError("duplicate_holding")
        seen.add(isin)
        item={"isin":isin,"symbol":text_field(r.get("trading_symbol")),
              "quantity":number(r.get("quantity"),True,True),
              "average_price":number(r.get("average_price"),nonnegative=True)}
        for k in ("pledge_quantity","t1_quantity","demat_free_quantity","demat_locked_quantity"):
            if r.get(k) is not None:item[k]=number(r[k],nonnegative=True)
        out.append(item)
    return out

def positions(body,segment):
    out=[]
    for r in records(body,"positions"):
        if r.get("segment",segment)!=segment or r.get("exchange") not in ("NSE","BSE"):
            raise NeoError("unexpected_position_scope")
        item={"symbol":text_field(r.get("trading_symbol")),"segment":segment,
              "exchange":r["exchange"],"product":text_field(r.get("product")),
              "quantity":number(r.get("quantity"),True)}
        for k in ("net_price","realised_pnl"):
            if r.get(k) is not None:item[k]=number(r[k])
        out.append(item)
    return out

def margin(body):
    fields=("clear_cash","net_margin_used","brokerage_and_charges","collateral_used",
            "collateral_available","adhoc_margin")
    if "clear_cash" not in body:raise NeoError("missing_clear_cash")
    out={k:number(body[k]) for k in fields if body.get(k) is not None}
    for section,keys in (
        ("fno_margin_details",("net_fno_margin_used","span_margin_used","exposure_margin_used","future_balance_available","option_buy_balance_available","option_sell_balance_available")),
        ("equity_margin_details",("net_equity_margin_used","cnc_margin_used","mis_margin_used","cnc_balance_available","mis_balance_available"))):
        detail=body.get(section)
        if detail is not None:
            if not isinstance(detail,dict):raise NeoError("invalid_margin_details")
            out[section]={k:number(detail[k]) for k in keys if detail.get(k) is not None}
    return out

def orders(session,headers,segment):
    out=[];seen=set()
    for page in range(ORDER_PAGES):
        data=payload(session,headers,"/order/list",{"segment":segment,"page":page,"page_size":ORDER_PAGE_SIZE})
        rows=records(data,"order_list",ORDER_PAGE_SIZE)
        for r in rows:
            oid=r.get("groww_order_id")
            if not isinstance(oid,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",oid):
                raise NeoError("invalid_order_id")
            if oid in seen:raise NeoError("duplicate_order_id")
            if r.get("segment")!=segment:raise NeoError("unexpected_order_scope")
            seen.add(oid)
            out.append({"order_id":oid,"symbol":text_field(r.get("trading_symbol")),"segment":segment,
                        "status":text_field(r.get("order_status")),
                        "quantity":number(r.get("quantity"),True,True),
                        "filled_quantity":number(r.get("filled_quantity"),True,True)})
        if len(rows)<ORDER_PAGE_SIZE:return out,True
    return out,False

def trades(session,headers,order_rows,orders_complete):
    # First page for at most ten known orders; never imply full history.
    out=[];seen=set();complete=orders_complete and len(order_rows)<=TRADE_ORDER_LIMIT
    for order in order_rows[:TRADE_ORDER_LIMIT]:
        oid=order["order_id"];segment=order["segment"]
        data=payload(session,headers,"/order/trades/"+oid,{"segment":segment,"page":0,"page_size":TRADE_PAGE_SIZE})
        rows=records(data,"trade_list",TRADE_PAGE_SIZE)
        if len(rows)==TRADE_PAGE_SIZE:complete=False
        for r in rows:
            if r.get("groww_order_id")!=oid or r.get("segment")!=segment:
                raise NeoError("unexpected_trade_scope")
            tid=text_field(r.get("groww_trade_id"))
            if tid in seen:raise NeoError("duplicate_trade_id")
            seen.add(tid)
            out.append({"order_id":oid,"trade_id":tid,"segment":segment,
                        "symbol":text_field(r.get("trading_symbol")),
                        "quantity":number(r.get("quantity"),True,True),
                        "price":number(r.get("price"),nonnegative=True)})
    return out,complete

def fetch_reports(session,token,expected_ucc):
    expected_ucc=client_code(expected_ucc)
    token=secret(token)
    headers={"Authorization":"Bearer "+token,"Accept":"application/json","X-API-VERSION":"1.0"}
    profile=payload(session,headers,"/user/detail")
    actual=client_code(profile.get("ucc"))
    if not hmac.compare_digest(actual,expected_ucc):raise NeoError("account_mismatch")
    active=profile.get("active_segments")
    if not isinstance(active,list) or len(active)>16 or any(not isinstance(x,str) for x in active):
        raise NeoError("invalid_profile_segments")
    reports={};stopped=False
    def capture(kind,fn):
        nonlocal stopped
        if stopped:
            reports[kind]={"ok":False,"error":"skipped_after_broker_failure"}
            return
        try:
            data,complete=fn()
            reports[kind]={"ok":True,"complete":complete,"data":data}
        except NeoError as exc:
            reports[kind]={"ok":False,"error":str(exc)}
            stopped=str(exc) in FATAL
    capture("holdings",lambda:(holdings(payload(session,headers,"/holdings/user")),True))
    capture("margin",lambda:(margin(payload(session,headers,"/margins/detail/user")),True))
    for segment in SEGMENTS:
        name=segment.lower()
        if segment not in active:
            for k in ("positions","orders","trades"):
                reports[k+"_"+name]={"ok":False,"error":"segment_not_active","applicable":False}
            continue
        capture("positions_"+name,lambda:(positions(payload(session,headers,"/positions/user",{"segment":segment}),segment),True))
        capture("orders_"+name,lambda:orders(session,headers,segment))
        book=reports["orders_"+name]
        if book["ok"]:
            capture("trades_"+name,lambda:trades(session,headers,book["data"],book["complete"]))
        else:reports["trades_"+name]={"ok":False,"error":"order_book_unavailable"}
    complete=all(r.get("applicable") is False or (r["ok"] and r["complete"]) for r in reports.values())
    return {"provider":"groww","account_ucc_matched":True,"complete":complete,
            "observed_at":dt.datetime.now(dt.timezone.utc).isoformat(),"atomic_snapshot":False,
            "execution_eligible":False,"live_orders_enabled":False,"reports":reports}

def redact(report):
    for key,item in report["reports"].items():
        if item["ok"]:
            data=item.pop("data")
            item["fields_received" if key=="margin" else "count"]=len(data)
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--confirm-read-only",action="store_true")
    p.add_argument("--auth",choices=("access-token","approval","totp","totp-secret"),default="access-token",
                   help="Manual token, approval key/secret, TOTP code, or TOTP key/secret seed")
    p.add_argument("--show-private-data",action="store_true",help="Only on a private local terminal")
    a=p.parse_args(argv)
    if not a.confirm_read_only:p.error("--confirm-read-only required")
    stage="input"
    try:
        import requests
        from groww_auth import exchange
        ucc=client_code(getpass.getpass("Groww UCC: ").strip()) if a.auth!="access-token" else None
        with requests.Session() as session:
            session.trust_env=False
            if a.auth=="access-token":
                token=getpass.getpass("Groww Access Token: ").strip()
                ucc=getpass.getpass("Groww UCC: ").strip()
            else:
                key=getpass.getpass("Groww "+("TOTP token / API key" if a.auth in ("totp","totp-secret") else "API key")+": ").strip()
                proof=getpass.getpass({"totp":"Current authenticator TOTP: ","totp-secret":"Groww TOTP secret: ","approval":"Groww API secret: "}[a.auth]).strip()
                stage="token_exchange"
                try:token=exchange(session,key,a.auth,proof)
                finally:key=proof=None
            stage="account_probe"
            report=fetch_reports(session,token,ucc)
            report["authentication_mode"]=a.auth
        print(json.dumps(report if a.show_private_data else redact(report),sort_keys=True))
        return 0 if report["complete"] else 1
    except NeoError as exc:
        diagnostic={"provider":"groww","error":str(exc),"stage":stage,"live_orders_enabled":False}
        for field in ("http_status","broker_code"):
            value=getattr(exc,field,None)
            if value is not None:diagnostic[field]=value
        print(json.dumps(diagnostic,sort_keys=True),file=sys.stderr)
    except Exception:
        print(json.dumps({"provider":"groww","error":"groww_check_failed","live_orders_enabled":False}),file=sys.stderr)
    return 1

if __name__=="__main__":raise SystemExit(main())
