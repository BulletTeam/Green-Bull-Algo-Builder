"""Plain data-completeness summary for 'what is the database status today'.

Takes counts supplied by the caller (from inspector/receipts). Unknown expected
counts stay unknown; nothing is rounded up to 100%.
"""
import datetime as dt

ORDER = ("unknown", "missing", "stale", "partial", "complete")  # worst first


def _parse(ts):
    try:
        t = dt.datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else None


def dataset_status(datasets, now_iso, stale_after_hours=36):
    now = _parse(now_iso)
    if (now is None or type(stale_after_hours) not in (int,float)
            or not 0<stale_after_hours<=87600):
        raise ValueError("aware timestamp and bounded positive freshness required")
    if not isinstance(datasets,(list,tuple)) or len(datasets)>10000:
        raise ValueError("invalid dataset inventory")
    items=[];seen=set()
    for d in datasets:
        if not isinstance(d,dict):raise ValueError("invalid dataset row")
        name,exp,act=d.get("name"),d.get("expected"),d.get("actual")
        if not isinstance(name,str) or not name.strip() or len(name)>160 or name in seen:
            raise ValueError("invalid or duplicate dataset identity")
        seen.add(name)
        okint=lambda v:type(v) is int and 0<=v<=2**63-1
        last=_parse(d.get("last_ok_iso"))
        age=(now-last).total_seconds() if last else None
        missing=exp-act if okint(exp) and okint(act) and exp>0 and act<=exp else None
        if not okint(act) or not okint(exp) or exp==0:
            state,pct,reason="unknown",None,"unknown_counts"
        elif act>exp:
            state,pct,reason="unknown",None,"actual_exceeds_expected"
        elif act==0:
            state,pct,reason="missing",0.0,"no_observations"
        else:
            # Integer arithmetic ensures 99.99999% is never shown as 100%.
            pct=(act*10000//exp)/100
            if age is None or age<0:
                state,reason="stale","missing_or_future_acquisition"
            elif age>stale_after_hours*3600:
                state,reason="stale","acquisition_expired"
            else:
                state,reason=("complete",None) if act==exp else ("partial","observations_missing")
        items.append(dict(name=name,state=state,coverage_pct=pct,missing=missing,
                          expected=exp if okint(exp) else None,actual=act if okint(act) else None,
                          reason=reason,last_ok_iso=d.get("last_ok_iso") if last else None))
    overall=min((i["state"] for i in items),key=ORDER.index,default="unknown")
    return dict(overall=overall,datasets=items,as_of=now.isoformat(),stale_after_hours=stale_after_hours)
