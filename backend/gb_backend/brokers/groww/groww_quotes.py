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
    ended=clock()
    if not isinstance(ended,dt.datetime) or ended.utcoffset() is None:
        raise NeoError("invalid_quote_clock")
    # A sequence of successful REST responses is not an atomic observation.
    # Recheck exact ages at publication, rather than retaining a stale label.
    for item in items:
        stamp=item["broker_time"]
        elapsed=(ended-dt.datetime.fromisoformat(stamp)).total_seconds() if stamp else None
        item["age_seconds_at_snapshot"]=int(elapsed) if elapsed is not None and elapsed>=0 else None
        item["snapshot_freshness"]=("unknown" if elapsed is None or elapsed<0 else
                                   "recent_at_snapshot" if elapsed<=60 else "stale_at_snapshot")
    recent=sum(x["snapshot_freshness"]=="recent_at_snapshot" for x in items)
    report["market_quotes"]={"items":items,"errors":errors,"complete":not errors,
        "recent_quotes":recent,"all_recent_at_snapshot":recent==len(INDICES),
        "atomic_snapshot":False,"received_at":ended.isoformat(),"source":"groww_rest","live":False,"execution_eligible":False}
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
    deadline=monotonic()+HOLDING_QUOTE_SECONDS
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
    exhausted=monotonic()>deadline
    result["quote_budget_exhausted"]=exhausted
    marks=[]
    for row,evidence in zip(rows,result["items"]):
        if evidence["state"]!="recent_at_fetch":continue
        if exhausted:
            evidence["state"]="quote_budget_exhausted";continue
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


def read_intraday_account_risk(session,token,ucc,observations,catalog,*,clock):
    """Dedicated MIS account only. Compare complete broker day reports with
    the immutable actual-fill ledger; no assumptions about other segments.
    REST quote timestamps remain trade times, not certified book timestamps.
    """
    from groww_readonly import _matched_profile,orders,records
    from groww_instruments import lookup
    from gb_backend.execution.execution_safety import account_risk_basis
    headers={"Authorization":"Bearer "+secret(token),"Accept":"application/json","X-API-VERSION":"1.0"}
    started=clock()
    if started.utcoffset() is None:raise NeoError("invalid_account_risk_clock")
    profile=_matched_profile(session,headers,ucc,segment="FNO")
    segments=profile.get("active_segments")
    if not isinstance(segments,list) or any(s not in ("FNO","CASH") for s in segments):
        raise NeoError("unsupported_account_segments")
    def books():
        if "CASH" in segments:
            cash_orders,complete=orders(session,headers,"CASH")
            cash_pos=records(payload(session,headers,"/positions/user",{"segment":"CASH"}),"positions")
            if not complete or cash_orders or any(Decimal(number(p.get("quantity"),integer=True))!=0 for p in cash_pos):
                raise NeoError("outside_dedicated_intraday_account_scope")
        book,complete=orders(session,headers,"FNO")
        pos=records(payload(session,headers,"/positions/user",{"segment":"FNO"}),"positions")
        if not complete:raise NeoError("account_order_book_incomplete")
        return book,pos
    book,pos=books()
    try:basis=account_risk_basis(observations,book,pos)
    except (KeyError,TypeError,ValueError):raise NeoError("account_risk_reconciliation_failed") from None
    marks={}
    if len(basis[0])>24:raise NeoError("account_mark_capacity")
    for (exchange,symbol),qty in basis[0].items():
        row=lookup(catalog,exchange,"FNO",symbol)
        if row.get("instrument_type") not in ("CE","PE"):raise NeoError("unsupported_account_contract")
        # Partial actual fills can have odd quantities. Quote marks are not
        # orders: use unit lot only for marking; actual order lot is separate.
        contract=dict(exchange=exchange,trading_symbol=symbol,lot_size=1,tick_size=row["tick_size_raw"])
        raw=payload(session,headers,"/live-data/quote",dict(exchange=exchange,segment="FNO",trading_symbol=symbol))
        marks[(exchange,symbol)]=option_execution_quote(raw,contract,"sell" if qty>0 else "buy",abs(qty),clock())
    if books()!=(book,pos):raise NeoError("account_risk_evidence_changed")
    if _matched_profile(session,headers,ucc,segment="FNO").get("active_segments")!=segments:
        raise NeoError("account_risk_evidence_changed")
    ended=clock()
    if not 0<=(ended-started).total_seconds()<=5:raise NeoError("account_risk_evidence_stale")
    return dict(basis=basis,marks=marks,started_at=started,observed_at=ended)


def validate_sdk_depth(depth,contract,now):
    """Check the authenticated child projection against its original scope."""
    if not isinstance(now,dt.datetime) or now.utcoffset() is None or not isinstance(depth,dict):
        raise NeoError("execution_depth_invalid")
    required={"source","exchange","segment","exchange_token","broker_time_ms","received_time_ms",
        "bid","ask","bid_quantity","ask_quantity"}
    if (set(depth)!=required or depth["source"]!="groww_sdk_market_depth"
            or any(depth[k]!=contract[k] for k in ("exchange","segment","exchange_token"))):
        raise NeoError("execution_depth_scope_mismatch")
    now_ms=int(now.timestamp()*1000);stamp=depth["broker_time_ms"];received=depth["received_time_ms"]
    if (type(stamp) is not int or type(received) is not int
            or not 0<=received-stamp<=2000 or not 0<=now_ms-received<=2000 or not 0<=now_ms-stamp<=2000):
        raise NeoError("execution_depth_stale")
    bid=Decimal(number(depth["bid"],nonnegative=True));ask=Decimal(number(depth["ask"],nonnegative=True))
    tick=Decimal(number(contract["tick_size"],nonnegative=True))
    if not 0<bid<ask or tick<=0 or bid%tick or ask%tick:
        raise NeoError("execution_depth_invalid")
    if any(type(depth[k]) is not int or not 0<depth[k]<=999999999 for k in ("bid_quantity","ask_quantity")):
        raise NeoError("execution_depth_invalid")
    return dict(depth)


def attach_execution_depth(report,depth,contract,side,quantity,now):
    """REST margin/quote and separately timestamped SDK book must agree.
    An SDK snapshot is not proof of fill; the immutable DAY limit bounds price.
    """
    book=validate_sdk_depth(depth,contract,now)
    if side not in ("buy","sell") or type(quantity) is not int or quantity<=0:
        raise NeoError("execution_depth_invalid")
    if any(Decimal(book[k])!=Decimal(report[k]) for k in ("bid","ask")):
        raise NeoError("execution_depth_quote_changed")
    if book["ask_quantity" if side=="buy" else "bid_quantity"]<quantity:
        raise NeoError("execution_top_depth_insufficient")
    if Decimal(report["limit_price"])!=Decimal(book["ask" if side=="buy" else "bid"]):
        raise NeoError("execution_depth_quote_changed")
    return dict(report,depth_timestamp_verified=True,depth_source=book["source"],
        depth_broker_time_ms=book["broker_time_ms"],depth_received_time_ms=book["received_time_ms"])
