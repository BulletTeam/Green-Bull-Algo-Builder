"""Groww fixed index REST quotes. Trade timestamps are not execution proof."""
import datetime as dt
from decimal import Decimal,localcontext
import time
from groww_instruments import download,parse
from kotak_portfolio_report import reported_amount
import re
from groww_readonly import payload,FATAL
from kotak_readonly import NeoError,number,secret

INDICES=(("NSE","NIFTY"),("NSE","BANKNIFTY"),("BSE","SENSEX"))

def normalize(body,exchange,symbol,now):
    px=number(body.get("last_price"),nonnegative=True)
    if Decimal(px)<=0:raise NeoError("invalid_quote_price")
    stamp=body.get("last_trade_time")
    observed=None;age=None;state="unknown"
    if type(stamp) in (str,int) and re.fullmatch(r"[0-9]{13}",str(stamp)):
        ms=int(stamp)
        if 946684800000<=ms<=now.timestamp()*1000:
            observed=dt.datetime.fromtimestamp(ms/1000,dt.timezone.utc).isoformat()
            age=int(now.timestamp()-ms/1000)
            state="recent_at_fetch" if age<=60 else "stale_at_fetch"
    return {"exchange":exchange,"symbol":symbol,"ltp":px,"broker_time":observed,
            "age_seconds_at_fetch":age,"freshness":state}

def attach(session,token,report,clock=lambda:dt.datetime.now(dt.timezone.utc)):
    items=[];errors={};blocked=any(not r["ok"] and r.get("error") in FATAL for r in report["reports"].values())
    headers={"Authorization":"Bearer "+secret(token),"Accept":"application/json","X-API-VERSION":"1.0"}
    for exchange,symbol in INDICES:
        if blocked:
            errors[symbol]="skipped_after_broker_failure";continue
        try:
            body=payload(session,headers,"/live-data/quote",{"exchange":exchange,"segment":"CASH","trading_symbol":symbol})
            items.append(normalize(body,exchange,symbol,clock()))
        except NeoError as e:
            errors[symbol]=str(e);blocked=str(e) in FATAL
    report["market_quotes"]={"items":items,"errors":errors,"complete":not errors,
        "received_at":clock().isoformat(),"source":"groww_rest","live":False,"execution_eligible":False}
    return report


MAX_HOLDING_QUOTES=20
HOLDING_QUOTE_SECONDS=60

def attach_holding_quotes(session,token,report,exchange,*,clock=lambda:dt.datetime.now(dt.timezone.utc),
                          pause=time.sleep,monotonic=time.monotonic):
    """Explicitly requested, bounded read-only marks on the chosen exchange.
    Exact ISIN + symbol + exchange, no fallback or invented current valuation.
    """
    if exchange not in ("NSE","BSE"):raise ValueError("invalid valuation exchange")
    result={"exchange":exchange,"source":"groww_rest_quote","state":"unavailable",
            "live":False,"execution_eligible":False,"atomic_snapshot":False,
            "total":None,"covered":0,"items":[],"market_value":None,
            "holding_cost":None,"unrealized_difference":None,"observed_at":None,
            "broker_failure":False}
    report["holdings_valuation"]=result
    if report.get("account_ucc_matched") is not True:return report
    item=report.get("reports",{}).get("holdings",{})
    rows=item.get("data")
    cost=reported_amount(item,("quantity","average_price"),("isin",),nonnegative=True)
    if cost["state"]!="reported":return report
    result.update(total=len(rows),holding_cost=cost["value"])
    if not rows:
        result["state"]="empty"
        return report
    if (any(not r.get("ok") and r.get("error") in FATAL for r in report["reports"].values())
            or any(e in FATAL for e in report.get("market_quotes",{}).get("errors",{}).values())):
        result.update(state="broker_failure",broker_failure=True)
        return report
    try:
        catalog,_=parse(download(session))
    except NeoError as exc:
        result.update(state="catalog_unavailable",broker_failure=str(exc) in FATAL)
        return report
    # Index only requested identities and the selected exchange in one catalog pass.
    wanted={(r["isin"],r.get("symbol")) for r in rows[:MAX_HOLDING_QUOTES]}
    matches={}
    for entry in catalog.values():
        key=(entry.get("isin_raw"),entry["trading_symbol"])
        if key in wanted and entry["exchange"]==exchange and entry["segment"]=="CASH":
            matches.setdefault(key,[]).append(entry)
    headers={"Authorization":"Bearer "+secret(token),"Accept":"application/json","X-API-VERSION":"1.0"}
    deadline=monotonic()+HOLDING_QUOTE_SECONDS
    for row in rows[:MAX_HOLDING_QUOTES]:
        evidence={"isin":row["isin"],"symbol":row.get("symbol"),"state":"unavailable",
                  "ltp":None,"broker_time":None,"market_value":None}
        result["items"].append(evidence)
        key=(row["isin"],row.get("symbol"))
        mapped=matches.get(key,[])
        if len(mapped)!=1:
            evidence["state"]="missing_or_ambiguous_catalog";continue
        if result["broker_failure"]:
            evidence["state"]="skipped_after_broker_failure";continue
        if monotonic()>=deadline:
            evidence["state"]="quote_budget_exhausted";continue
        try:
            pause(.35)
            if monotonic()>=deadline:
                evidence["state"]="quote_budget_exhausted";continue
            body=payload(session,headers,"/live-data/quote",{"exchange":exchange,
                "segment":"CASH","trading_symbol":mapped[0]["trading_symbol"]})
            quote=normalize(body,exchange,mapped[0]["trading_symbol"],clock())
            evidence.update(ltp=quote["ltp"],broker_time=quote["broker_time"],state=quote["freshness"])
        except NeoError as exc:
            evidence["state"]=str(exc)
            result["broker_failure"]=str(exc) in FATAL
    # Recheck all timestamps at the end; a slow sequence cannot look fresh just
    # because each individual response was fresh when it arrived.
    end=clock()
    result["observed_at"]=end.isoformat()
    marks=[]
    for row,evidence in zip(rows,result["items"]):
        if evidence["state"]!="recent_at_fetch":continue
        stamp=dt.datetime.fromisoformat(evidence["broker_time"])
        age=(end-stamp).total_seconds()
        if not 0<=age<=60:
            evidence["state"]="stale_at_snapshot";continue
        mark={"isin":row["isin"],"quantity":row["quantity"],"ltp":evidence["ltp"]}
        value=reported_amount({"ok":True,"data":[mark]},("quantity","ltp"),("isin",),nonnegative=True)
        if value["state"]!="reported":
            evidence["state"]="invalid_mark";continue
        evidence.update(state="recent_at_snapshot",market_value=value["value"])
        marks.append(mark)
    result["covered"]=len(marks)
    result["state"]="partial_or_stale"
    if len(marks)==len(rows) and not result["broker_failure"]:
        total=reported_amount({"ok":True,"data":marks},("quantity","ltp"),("isin",),nonnegative=True)
        if total["state"]=="reported":
            with localcontext() as ctx:
                ctx.prec=80
                result.update(state="complete_recent_quotes",market_value=total["value"],
                    unrealized_difference=format(Decimal(total["value"])-Decimal(cost["value"]),"f"))
    return report


def option_execution_quote(body,contract,side,quantity,now):
    """Normalize exact requested FNO quote; REST has no certified book timestamp.

    Strictly require top-of-book quantity for the whole order. Never use LTP
    or a historical model premium as a marketable order limit. The documented
    last_trade_time is NOT the depth timestamp.
    """
    if (not isinstance(body,dict) or side not in ("buy","sell") or type(quantity) is not int
            or quantity<=0 or type(contract.get("lot_size")) is not int
            or contract["lot_size"]<=0 or quantity%contract["lot_size"]):
        raise NeoError("invalid_execution_quote_scope")
    if not isinstance(now,dt.datetime) or now.utcoffset() is None:
        raise NeoError("invalid_quote_clock")
    def price(value):
        x=Decimal(number(value,nonnegative=True))
        if x<=0:raise NeoError("invalid_quote_price")
        return x
    def units(value):
        return int(number(value,integer=True,nonnegative=True))
    tick=price(contract["tick_size"])
    bid=price(body.get("bid_price"));ask=price(body.get("offer_price"))
    bq=units(body.get("bid_quantity"));aq=units(body.get("offer_quantity"))
    book=body.get("depth")
    if not isinstance(book,dict) or set(book)!={"buy","sell"}:
        raise NeoError("execution_depth_unavailable")
    for name,p,q in (("buy",bid,bq),("sell",ask,aq)):
        levels=book[name]
        if not isinstance(levels,list) or not 1<=len(levels)<=20 or not isinstance(levels[0],dict):
            raise NeoError("execution_depth_unavailable")
        if price(levels[0].get("price"))!=p or units(levels[0].get("quantity"))!=q:
            raise NeoError("execution_depth_inconsistent")
    if not bid<ask or bid%tick or ask%tick:
        raise NeoError("execution_book_invalid")
    if (aq if side=="buy" else bq)<quantity:
        raise NeoError("execution_top_depth_insufficient")
    trade=normalize(body,contract["exchange"],contract["trading_symbol"],now)
    if trade["broker_time"] is None or not 0<=(now-dt.datetime.fromisoformat(trade["broker_time"])).total_seconds()<=5:
        raise NeoError("execution_trade_timestamp_stale")
    limit=ask if side=="buy" else bid
    return dict(limit_price=format(limit,"f"),bid=format(bid,"f"),ask=format(ask,"f"),
        bid_quantity=bq,ask_quantity=aq,spread=format(ask-bid,"f"),
        last_trade_time=trade["broker_time"],observed_at=now.isoformat(),
        depth_timestamp_verified=False,execution_eligible=False)


def read_option_execution_preflight(session,token,ucc,contract,side,quantity,*,clock):
    """Authenticated quote + available/required margin, no order mutation.

    Required-margin POST is a calculation endpoint, not order creation.
    Documentation: https://groww.in/trade-api/docs/curl/live-data
    https://groww.in/trade-api/docs/curl/margin
    """
    import json
    from groww_readonly import _matched_profile,BASE
    from kotak_readonly import request
    if (contract.get("segment")!="FNO" or contract.get("option_type") not in ("CE","PE")
            or contract.get("exchange") not in ("NSE","BSE")
            or not isinstance(contract.get("trading_symbol"),str)
            or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",contract["trading_symbol"])):
        raise NeoError("invalid_execution_quote_scope")
    headers={"Authorization":"Bearer "+secret(token),"Accept":"application/json",
        "Content-Type":"application/json","X-API-VERSION":"1.0"}
    started=clock()
    _matched_profile(session,headers,ucc,segment="FNO")
    params=dict(exchange=contract["exchange"],segment="FNO",trading_symbol=contract["trading_symbol"])
    raw=payload(session,headers,"/live-data/quote",params)
    quote=option_execution_quote(raw,contract,side,quantity,clock())
    available=payload(session,headers,"/margins/detail/user")
    fno=available.get("fno_margin_details")
    if not isinstance(fno,dict):raise NeoError("execution_margin_unavailable")
    balance=Decimal(number(fno.get("option_buy_balance_available" if side=="buy" else
        "option_sell_balance_available")))
    order=dict(trading_symbol=contract["trading_symbol"],transaction_type=side.upper(),
        quantity=quantity,order_type="LIMIT",product="MIS",exchange=contract["exchange"])
    # Use exact decimal JSON number, not a float round-trip.
    encoded=json.dumps(order,separators=(",",":"))[:-1]+',"price":'+quote["limit_price"]+'}]'
    response=request(session,"POST",BASE+"/margins/detail/orders",headers,
        params={"segment":"FNO"},data="["+encoded)
    if not isinstance(response,dict) or response.get("status")!="SUCCESS" or not isinstance(response.get("payload"),dict):
        raise NeoError("execution_margin_unavailable")
    required=Decimal(number(response["payload"].get("total_requirement"),nonnegative=True))
    if balance<required:raise NeoError("execution_margin_insufficient")
    # Confirm the same executable side and limit after the margin calculation.
    # This is deliberately a non-atomic diagnostic, never a fill guarantee.
    raw=payload(session,headers,"/live-data/quote",params)
    latest=option_execution_quote(raw,contract,side,quantity,clock())
    ended=clock()
    if (latest["limit_price"]!=quote["limit_price"] or not 0<=(ended-started).total_seconds()<=5
            or not 0<=(ended-dt.datetime.fromisoformat(latest["last_trade_time"])).total_seconds()<=5):
        raise NeoError("execution_preflight_changed")
    _matched_profile(session,headers,ucc,segment="FNO")
    if not 0<=(clock()-started).total_seconds()<=5:
        raise NeoError("execution_preflight_stale")
    return dict(latest,available_margin=format(balance,"f"),required_margin=format(required,"f"),
        margin_pass=True,atomic_snapshot=False,account_identity_matched=True,live_orders_enabled=False)
