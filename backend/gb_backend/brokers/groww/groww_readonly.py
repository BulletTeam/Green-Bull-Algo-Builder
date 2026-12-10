"""Groww read-only account probe, with redacted output and bounded pagination."""
import argparse
import datetime as dt
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace
from zoneinfo import ZoneInfo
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

def _matched_profile(session,headers,expected_ucc,*,segment=None):
    """One account-identity check for reports, chart reads and execution."""
    expected=client_code(expected_ucc)
    profile=payload(session,headers,"/user/detail")
    if not hmac.compare_digest(client_code(profile.get("ucc")),expected):
        raise NeoError("account_mismatch")
    if segment is not None:
        active=profile.get("active_segments")
        if not isinstance(active,list) or segment not in active:
            raise NeoError("execution_segment_not_active")
    return profile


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
    out=[];seen=set()
    for r in records(body,"positions"):
        if r.get("segment",segment)!=segment or r.get("exchange") not in ("NSE","BSE"):
            raise NeoError("unexpected_position_scope")
        item={"symbol":text_field(r.get("trading_symbol")),"segment":segment,
              "exchange":r["exchange"],"product":text_field(r.get("product")),
              "quantity":number(r.get("quantity"),True)}
        key=(item["exchange"],item["symbol"],item["product"])
        if key in seen:raise NeoError("duplicate_position_scope")
        seen.add(key)
        for k in ("net_price","realised_pnl"):
            if r.get(k) is not None:item[k]=number(r[k])
        out.append(item)
    return out

def margin(body):
    fields=("clear_cash","net_margin_used","brokerage_and_charges","collateral_used",
            "collateral_available","adhoc_margin")
    if body.get("clear_cash") is None:raise NeoError("missing_clear_cash")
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
        if any(r["filled_quantity"]>r["quantity"] for r in out):raise NeoError("invalid_order_fill_quantity")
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
            if r.get("trading_symbol")!=order["symbol"]:raise NeoError("unexpected_trade_scope")
            tid=text_field(r.get("groww_trade_id"))
            if tid in seen:raise NeoError("duplicate_trade_id")
            seen.add(tid)
            out.append({"order_id":oid,"trade_id":tid,"segment":segment,
                        "symbol":text_field(r.get("trading_symbol")),
                        "quantity":number(r.get("quantity"),True,True),
                        "price":number(r.get("price"),nonnegative=True)})
    if any(r["quantity"]<=0 or Decimal(r["price"])<=0 for r in out):raise NeoError("invalid_trade_fill")
    return out,complete


# Exact-order evidence for the existing execution lifecycle. Unlike the
# bounded account overview, this reads every fill of one bound order or fails.
# It is GET-only and never converts an acknowledgement or mark into a fill.
EXACT_TRADE_PAGES=8

def _order_id(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",value):
        raise NeoError("invalid_order_id")
    return value

def _order_reference(value):
    if (not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{6,18}[A-Za-z0-9]",value)
            or value.count("-")>2):
        raise NeoError("invalid_order_reference")
    return value

def _exact_qty(value,*,positive=False):
    if type(value) is int:n=value
    elif isinstance(value,str) and re.fullmatch(r"[0-9]{1,9}",value):n=int(value)
    else:raise NeoError("invalid_execution_quantity")
    if not (int(positive)<=n<=999999999):raise NeoError("invalid_execution_quantity")
    return n

def _exact_price(value):
    if type(value) not in (str,int,float,Decimal):raise NeoError("invalid_execution_price")
    try:n=Decimal(str(value))
    except InvalidOperation:raise NeoError("invalid_execution_price") from None
    if (not n.is_finite() or n<=0 or n>=Decimal("100000000000000")
            or n.as_tuple().exponent < -6):
        raise NeoError("invalid_execution_price")
    return n

def _execution_time(value):
    try:
        if not isinstance(value,str) or len(value)>64:raise ValueError()
        stamp=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
        if stamp.utcoffset() is None:raise ValueError()
        return stamp.astimezone(dt.timezone.utc)
    except (TypeError,ValueError,OverflowError):
        raise NeoError("invalid_execution_timestamp") from None

def execution_binding(expected):
    """Canonical immutable terms for a previously assigned broker order."""
    required={"reference","order_id","symbol","exchange","segment","product",
              "side","quantity","limit_price","session_day"}
    if not isinstance(expected,dict) or set(expected)!=required:
        raise NeoError("invalid_execution_binding")
    ref=_order_reference(expected["reference"]);oid=_order_id(expected["order_id"])
    seg=expected["segment"];ex=expected["exchange"];side=expected["side"];prod=expected["product"]
    symbol=expected["symbol"]
    if (seg not in SEGMENTS or ex not in ("NSE","BSE") or side not in ("buy","sell")
            or prod not in (("CNC","MIS") if seg=="CASH" else ("MIS","NRML"))
            or not isinstance(symbol,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9&._-]{0,127}",symbol)):
        raise NeoError("invalid_execution_binding")
    qty=_exact_qty(expected["quantity"],positive=True)
    limit=_exact_price(expected["limit_price"])
    try:
        day=dt.date.fromisoformat(expected["session_day"])
        if day.isoformat()!=expected["session_day"]:raise ValueError()
    except (ValueError,TypeError):raise NeoError("invalid_execution_day") from None
    return dict(reference=ref,order_id=oid,symbol=symbol,exchange=ex,segment=seg,
                product=prod,side=side,quantity=qty,limit_price=format(limit.normalize(),"f"),
                session_day=day.isoformat())


def read_order_execution(session,token,expected_ucc,expected,*,clock=None):
    """Read a previously bound, immutable limit-order identity.

    The trusted caller supplies the original execution-account credentials and
    order metadata, never browser values or a data-provider symbol guess.
    No POST, retries, fallback account, execution permission or persistence.
    Return only a consistent account/status/detail/full-trade observation;
    all discrepancies require reconciliation rather than another submission.
    """
    expected=execution_binding(expected)
    ref,oid,seg,ex,side,prod,symbol=(expected[k] for k in
        ("reference","order_id","segment","exchange","side","product","symbol"))
    qty=expected["quantity"];limit=Decimal(expected["limit_price"])
    day=dt.date.fromisoformat(expected["session_day"])
    clock=clock or (lambda:dt.datetime.now(dt.timezone.utc))
    started=clock()
    ist=ZoneInfo("Asia/Kolkata")
    if (not isinstance(started,dt.datetime) or started.utcoffset() is None
            or started.astimezone(ist).date()!=day):
        raise NeoError("execution_session_day_mismatch")
    ucc=client_code(expected_ucc)
    headers={"Authorization":"Bearer "+secret(token),"Accept":"application/json","X-API-VERSION":"1.0"}
    def account():
        _matched_profile(session,headers,ucc,segment=seg)
    def status():
        body=payload(session,headers,"/order/status/reference/"+ref,{"segment":seg})
        if body.get("groww_order_id")!=oid or body.get("order_reference_id")!=ref:
            raise NeoError("execution_order_identity_mismatch")
        state=body.get("order_status")
        if not isinstance(state,str) or not re.fullmatch(r"[A-Z_]{1,40}",state):
            raise NeoError("invalid_execution_status")
        return state,_exact_qty(body.get("filled_quantity"))
    def detail():
        body=payload(session,headers,"/order/detail/"+oid,{"segment":seg})
        fields={"groww_order_id":oid,"order_reference_id":ref,"trading_symbol":symbol,
                "exchange":ex,"segment":seg,"product":prod,"transaction_type":side.upper(),
                "order_type":"LIMIT","validity":"DAY"}
        if any(body.get(k)!=v for k,v in fields.items()):
            raise NeoError("execution_order_identity_mismatch")
        if _exact_qty(body.get("quantity"),positive=True)!=qty or _exact_price(body.get("price"))!=limit:
            raise NeoError("execution_order_terms_mismatch")
        return body.get("order_status"),_exact_qty(body.get("filled_quantity"))
    account()
    before=status()
    if before[1]>qty or detail()!=before:raise NeoError("execution_order_changed")
    fills=[];seen=set();exchange_seen=set()
    for page in range(EXACT_TRADE_PAGES):
        body=payload(session,headers,"/order/trades/"+oid,{"segment":seg,"page":page,"page_size":TRADE_PAGE_SIZE})
        rows=records(body,"trade_list",TRADE_PAGE_SIZE)
        for row in rows:
            identity={"groww_order_id":oid,"trading_symbol":symbol,"exchange":ex,
                      "segment":seg,"product":prod,"transaction_type":side.upper(),"trade_status":"COMPLETED"}
            if any(row.get(k)!=v for k,v in identity.items()):
                raise NeoError("execution_fill_identity_mismatch")
            fid=_order_id(row.get("groww_trade_id"))
            xid=_order_id(row.get("exchange_trade_id"))
            if fid in seen or xid in exchange_seen:raise NeoError("duplicate_execution_fill")
            seen.add(fid);exchange_seen.add(xid)
            when=_execution_time(row.get("trade_date_time"))
            if when.astimezone(ist).date()!=day:raise NeoError("execution_fill_day_mismatch")
            fills.append({"fill_id":fid,"exchange_trade_id":xid,"exchange_order_id":_order_id(row.get("exchange_order_id")),
                          "quantity":_exact_qty(row.get("quantity"),positive=True),
                          "price":format(_exact_price(row.get("price")).normalize(),"f"),
                          "timestamp":when.isoformat()})
        if len(rows)<TRADE_PAGE_SIZE:break
    else:raise NeoError("execution_trade_page_limit")
    if detail()!=before or status()!=before:raise NeoError("execution_order_changed")
    account()
    ended=clock()
    if (not isinstance(ended,dt.datetime) or ended.utcoffset() is None
            or ended.astimezone(ist).date()!=day
            or not 0<=(ended-started).total_seconds()<=60
            or any(_execution_time(f["timestamp"])>ended for f in fills)):
        raise NeoError("execution_observation_stale")
    fills.sort(key=lambda f:(f["timestamp"],f["fill_id"]))
    # Reuse the same mode-neutral lifecycle as Paper for exact quantity and
    # notional arithmetic. The broker's status alone cannot supply a fill.
    from gb_backend.execution.order_intents import reduce_execution_transition
    record=dict(intent=SimpleNamespace(quantity=qty,side=side,limit_price=format(limit,"f")),
                state="accepted",version=0,filled_quantity=0,filled_notional=Decimal(0))
    try:
        for fill in fills:
            record=reduce_execution_transition(record,SimpleNamespace(kind="fill",
                        quantity=fill["quantity"],price=fill["price"]))
    except (ValueError,InvalidOperation):raise NeoError("execution_fill_terms_mismatch") from None
    n=record["filled_quantity"]
    if n!=before[1]:raise NeoError("execution_fill_quantity_mismatch")
    broker_state=before[0]
    if broker_state in ("EXECUTED","COMPLETED","DELIVERY_AWAITED"):
        if n!=qty:raise NeoError("execution_terminal_quantity_mismatch")
        state="filled"
    elif broker_state=="CANCELLED":
        if n==qty:raise NeoError("execution_terminal_quantity_mismatch")
        record=reduce_execution_transition(record,SimpleNamespace(kind="cancel"))
        state=record["state"]
    elif broker_state=="REJECTED":
        if n:raise NeoError("execution_terminal_quantity_mismatch")
        record=reduce_execution_transition(record,SimpleNamespace(kind="reject"))
        state=record["state"]
    elif broker_state in ("OPEN","APPROVED") and n<qty:
        state=record["state"]
    else:
        state="unknown"
    return {"source":"groww_order_trade_observation","account_ucc_matched":True,
            "order_id":oid,"reference":ref,"order_binding":expected,"broker_status":broker_state,"state":state,
            "quantity":qty,"filled_quantity":n,"remaining_quantity":qty-n,
            "filled_notional":format(record["filled_notional"],"f"),"fills":fills,
            "observed_at":ended.astimezone(dt.timezone.utc).isoformat(),
            "atomic_snapshot":False,"execution_eligible":False,"live_orders_enabled":False}

def recover_order_execution(session,token,expected_ucc,expected,*,clock=None):
    """Resolve a previously recorded reference without ever resending an order.

    All original terms must have been retained by the trusted caller. An
    absent/ambiguous reference is NOT evidence that a submission failed.
    """
    if not isinstance(expected,dict) or "order_id" in expected:
        raise NeoError("invalid_execution_binding")
    # Validate all terms before network access; placeholder is never sent.
    terms=execution_binding(dict(expected,order_id="UNRESOLVED"))
    clock=clock or (lambda:dt.datetime.now(dt.timezone.utc))
    started=clock()
    if (not isinstance(started,dt.datetime) or started.utcoffset() is None or
            started.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()!=terms["session_day"]):
        raise NeoError("execution_session_day_mismatch")
    headers={"Authorization":"Bearer "+secret(token),"Accept":"application/json","X-API-VERSION":"1.0"}
    ucc=client_code(expected_ucc)
    _matched_profile(session,headers,ucc,segment=terms["segment"])
    body=payload(session,headers,"/order/status/reference/"+terms["reference"],{"segment":terms["segment"]})
    if body.get("order_reference_id")!=terms["reference"]:
        raise NeoError("execution_order_identity_mismatch")
    terms["order_id"]=_order_id(body.get("groww_order_id"))
    evidence=read_order_execution(session,token,ucc,terms,clock=clock)
    ended=clock()
    if not 0<=(ended-started).total_seconds()<=60:
        raise NeoError("execution_observation_stale")
    return evidence


# Development transport. No UI, worker or environment option can enable this
# gate. Changing it requires a separate reviewed certification change.
LIVE_MUTATIONS_CERTIFIED=False

def _mutation_ack(response,terms,*,creation):
    """An acknowledgement is never fill/cancellation evidence."""
    body=response.get("payload") if isinstance(response,dict) else None
    if not isinstance(body,dict) or response.get("status")!="SUCCESS":
        raise NeoError("submission_outcome_unknown")
    try:oid=_order_id(body.get("groww_order_id"))
    except NeoError:raise NeoError("submission_outcome_unknown") from None
    if (creation and body.get("order_reference_id")!=terms["reference"]
            or not creation and oid!=terms["order_id"]
            or not isinstance(body.get("order_status"),str)
            or not re.fullmatch(r"[A-Z_]{1,40}",body["order_status"])):
        raise NeoError("submission_outcome_unknown")
    return dict(reference=terms["reference"],order_id=oid,broker_status=body["order_status"],
                state="awaiting_reconciliation",confirmed_fill=False,execution_eligible=False)


def _post_mutation(session,token,ucc,terms,action,*,clock=None):
    """Single attempt only, never auto-retry. Caller must journal BEFORE send.

    Production is intentionally closed. Even a successful response must be
    reconciled through the existing exact-order trade reader. The currently
    immutable observation ledger does not support modifying order terms.
    """
    if not LIVE_MUTATIONS_CERTIFIED:raise NeoError("live_mutations_disabled")
    clock=clock or (lambda:dt.datetime.now(dt.timezone.utc))
    now=clock()
    if (not isinstance(now,dt.datetime) or now.utcoffset() is None or
            now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()!=terms["session_day"]):
        raise NeoError("execution_session_day_mismatch")
    headers={"Authorization":"Bearer "+secret(token),"Accept":"application/json",
             "Content-Type":"application/json","X-API-VERSION":"1.0"}
    _matched_profile(session,headers,ucc,segment=terms["segment"])
    if action=="create":
        # Use a decimal JSON number rather than a binary float conversion.
        body=dict(trading_symbol=terms["symbol"],quantity=terms["quantity"],
                  validity="DAY",exchange=terms["exchange"],segment=terms["segment"],
                  product=terms["product"],order_type="LIMIT",
                  transaction_type=terms["side"].upper(),order_reference_id=terms["reference"])
        raw=json.dumps(body,separators=(",",":"))[:-1]+',"price":'+terms["limit_price"]+'}'
    elif action=="cancel":
        raw=json.dumps(dict(segment=terms["segment"],groww_order_id=terms["order_id"]),separators=(",",":"))
    else:raise NeoError("unsupported_execution_mutation")
    try:
        response=request(session,"POST",BASE+"/order/"+action,headers,data=raw)
        return _mutation_ack(response,terms,creation=action=="create")
    except NeoError:
        # Even HTTP failures/timeouts may follow acceptance at the broker.
        # Do not invent a rejection, refund, fill or safe-to-retry state.
        raise NeoError("submission_outcome_unknown") from None


def submit_limit_order(session,token,ucc,expected,*,clock=None):
    """Closed production candidate for a previously journaled DAY limit order."""
    if not LIVE_MUTATIONS_CERTIFIED:raise NeoError("live_mutations_disabled")
    if not isinstance(expected,dict) or "order_id" in expected:
        raise NeoError("invalid_execution_binding")
    terms=execution_binding(dict(expected,order_id="UNRESOLVED"))
    return _post_mutation(session,token,ucc,terms,"create",clock=clock)


def cancel_limit_order(session,token,ucc,expected,*,clock=None):
    """Closed production candidate; reconcile exact order before cancel."""
    if not LIVE_MUTATIONS_CERTIFIED:raise NeoError("live_mutations_disabled")
    terms=execution_binding(expected)
    evidence=read_order_execution(session,token,ucc,terms,clock=clock)
    if evidence["state"] not in ("accepted","partially_filled"):
        raise NeoError("execution_cancel_not_open")
    return _post_mutation(session,token,ucc,terms,"cancel",clock=clock)


def fetch_reports(session,token,expected_ucc):
    expected_ucc=client_code(expected_ucc)
    token=secret(token)
    headers={"Authorization":"Bearer "+token,"Accept":"application/json","X-API-VERSION":"1.0"}
    profile=_matched_profile(session,headers,expected_ucc)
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
            "execution_eligible":False,"live_orders_enabled":False,"reports":reports,
            "source":"groww_account_observation","coverage":{k:("not_applicable" if r.get("applicable") is False else
                "complete" if r.get("ok") and r.get("complete") else "partial" if r.get("ok") else "unavailable")
                for k,r in reports.items()}}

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
