"""Groww fixed index REST quotes. Trade timestamps are not execution proof."""
import datetime as dt
from decimal import Decimal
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
