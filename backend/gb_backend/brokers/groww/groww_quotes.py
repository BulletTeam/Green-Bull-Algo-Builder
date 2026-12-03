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
