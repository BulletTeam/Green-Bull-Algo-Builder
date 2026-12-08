"""Fixed-index Kotak REST quote snapshots; never certify trading freshness."""
import datetime as dt
import re
from decimal import Decimal
from urllib.parse import quote
from kotak_readonly import base_url,request,secret,NeoError,number

INDICES=(("nse_cm","Nifty 50"),("nse_cm","Nifty Bank"),("bse_cm","SENSEX"))
RECENT_SECONDS=60

def timestamp(value,now):
    if not isinstance(now,dt.datetime) or now.utcoffset() is None:
        raise NeoError("invalid_quote_clock")
    # Official REST contract: Unix seconds. Unknown date formats fail closed.
    if type(value) not in (str,int) or not re.fullmatch(r"[0-9]{10}",str(value)):
        return None,None,"unknown"
    stamp=int(value)
    elapsed=now.timestamp()-stamp
    if stamp<946684800 or stamp>now.timestamp():
        return None,None,"unknown"
    observed=dt.datetime.fromtimestamp(stamp,dt.timezone.utc).isoformat()
    return observed,int(elapsed),"recent_at_fetch" if elapsed<=RECENT_SECONDS else "stale_at_fetch"

def normalize(rows,now):
    if not isinstance(now,dt.datetime) or now.utcoffset() is None:raise NeoError("invalid_quote_clock")
    if isinstance(rows,dict):
        if rows.get("stCode")==1003:raise NeoError("authentication_denied")
        raise NeoError("quote_report_unavailable")
    if not isinstance(rows,list) or len(rows)>len(INDICES):
        raise NeoError("invalid_quote_rows")
    received={}
    for row in rows:
        if not isinstance(row,dict):raise NeoError("invalid_quote_rows")
        ex,tok=row.get("exchange"),row.get("exchange_token")
        if not isinstance(ex,str) or not isinstance(tok,str) or (ex,tok) not in INDICES or (ex,tok) in received:
            raise NeoError("unexpected_quote_identity")
        px=number(row.get("ltp"),nonnegative=True)
        if Decimal(px)<=0:raise NeoError("invalid_quote_price")
        observed,age,state=timestamp(row.get("lstup_time"),now)
        received[ex,tok]={"segment":ex,"index":tok,"ltp":px,"broker_time":observed,
                          "age_seconds_at_fetch":age,"freshness":state}
    items=[received[k] for k in INDICES if k in received]
    recent=sum(x["freshness"]=="recent_at_fetch" for x in items)
    return {"ok":True,"complete":len(items)==len(INDICES),"items":items,
            "recent_quotes":recent,"all_recent_at_fetch":recent==len(INDICES),
            "missing":[k[1] for k in INDICES if k not in received],
            "received_at":now.isoformat(),"source":"kotak_rest","live":False,
            "execution_eligible":False}

def fetch_index_quotes(session,base,consumer,clock=lambda:dt.datetime.now(dt.timezone.utc)):
    target=base_url(base)+"/script-details/1.0/quotes/neosymbol/"+quote(
        ",".join(ex+"|"+sym for ex,sym in INDICES),safe="|,")+"/all"
    data=request(session,"GET",target,{"Authorization":secret(consumer),"Content-Type":"application/json"},
                 allow_list=True)
    return normalize(data,clock())

def attach_quotes(session,base,consumer,report):
    # Do not continue broker calls after a report's authorization/rate/transport failure.
    blocked=any(not item["ok"] and item.get("error") in
        ("authentication_denied","rate_limited","transport_or_response_failure","broker_http_failure","response_timeout")
        for item in report["reports"].values())
    if blocked:
        report["market_quotes"]={"ok":False,"error":"skipped_after_broker_failure","live":False,"execution_eligible":False}
        return report
    try:report["market_quotes"]=fetch_index_quotes(session,base,consumer)
    except NeoError as exc:
        report["market_quotes"]={"ok":False,"error":str(exc),"live":False,"execution_eligible":False}
    return report
