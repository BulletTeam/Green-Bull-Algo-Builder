"""Exact bounded raw central Upstox option archive snapshot.

Uses only the existing repeatable-read exact archive reader. Legacy source
acquisition timestamps are unavailable; completed close-time replay is
retrospective and never execution, provider or point-in-time certification.
"""
from datetime import date,datetime,time,timedelta
from decimal import Decimal,DecimalException
from zoneinfo import ZoneInfo
import re
from .research_evidence import canonical

KIND="option_archive_snapshot_v1"
IST=ZoneInfo("Asia/Kolkata")
EPOCH=date(1970,1,1)
MAX_MINUTES=480
MAX_BYTES=524288


def _hash(value):
    if not isinstance(value,str) or not re.fullmatch("[0-9a-f]{64}",value):
        raise ValueError("invalid archived source digest")
    return value


def _count(value):
    if value is None:return None
    if type(value) is not int or not 0<=value<=2**63-1:
        raise ValueError("invalid archived count")
    return str(value)


def _rows(sample,day,option,batches):
    base=(day-EPOCH).days*1440
    items=sample.get("rows")
    if not isinstance(items,list) or len(items)>1440:raise ValueError("invalid archive session rows")
    evidence=sample.get("source_evidence") if option else None
    if option and (not isinstance(evidence,dict) or len(evidence)!=len(items)):
        raise ValueError("exact contract row source evidence required")
    previous=None;out=[]
    for row in items:
        if (not isinstance(row,(tuple,list)) or len(row)!=(7 if option else 6) or
                type(row[0]) is not int or not base<=row[0]<base+1440 or previous is not None and row[0]<=previous):
            raise ValueError("invalid archived minute chronology")
        m=row[0];previous=m
        try:o,h,l,c=(Decimal(str(v)) for v in row[1:5])
        except (ValueError,DecimalException):raise ValueError("invalid archive price") from None
        if not all(x.is_finite() and 0<=x<Decimal("1e12") and (option or x>0) for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:
            raise ValueError("invalid archive OHLC")
        stamp=datetime.combine(day,time.min,tzinfo=IST)+timedelta(minutes=m-base+1)
        r=dict(minute=m,close_ms=int(stamp.timestamp())*1000,close_time=stamp.isoformat(),
               open=str(o),high=str(h),low=str(l),close=str(c),volume=_count(row[5]))
        if option:
            source=evidence.get(str(m))
            if (not isinstance(source,dict) or set(source)!={"batch_digest","observed_at","revision_epoch"} or
                source["observed_at"] is not None or type(source["revision_epoch"]) is not int or source["revision_epoch"]!=0 or
                _hash(source["batch_digest"]) not in batches):
                raise ValueError("invalid legacy option source revision evidence")
            r.update(oi=_count(row[6]),source_batch_sha256=source["batch_digest"],source_acquired_at=None)
        out.append(r)
    return out


def _coverage(sample,total,retained):
    expected=sample.get("expected_minutes")
    missing=sample.get("missing_minutes")
    if expected is None:
        if missing is not None:raise ValueError("unknown coverage cannot assert missing minutes")
    elif type(expected) is not int or expected<total or expected>1440 or missing!=expected-total:
        raise ValueError("invalid exact archive coverage")
    return dict(archive_observations=total,retained_observations=retained,expected_minutes=expected,
                missing_minutes=missing,calendar=sample.get("calendar"),excluded_outside_reviewed_grid=sample.get("excluded_outside_reviewed_grid",[]))


def prepare(bundle,*,_retained_limit=MAX_MINUTES):
    if (not isinstance(bundle,dict) or bundle.get("archive_session") is not True or
            bundle.get("source")!="central_upstox_option_archive" or bundle.get("contract_source")!="upstox_option" or
            bundle.get("spot_source")!="legacy_gb_spot" or bundle.get("source_acquisition_available") is not False or
            bundle.get("calendar_verified") is not False or bundle.get("underlying") not in ("NIFTY","BANKNIFTY","FINNIFTY","SENSEX")):
        raise ValueError("central legacy exact option archive required")
    day,expiry=(date.fromisoformat(bundle[k]) for k in ("day","expiry"))
    if day.isoformat()!=bundle["day"] or expiry.isoformat()!=bundle["expiry"] or day>expiry:
        raise ValueError("invalid archived option date")
    batches=bundle.get("batch_digests")
    if not isinstance(batches,list) or len(batches)>5760 or len(set(batches))!=len(batches):
        raise ValueError("invalid archived batch scope")
    batches=set(_hash(x) for x in batches)
    items=bundle.get("items")
    if not isinstance(items,list) or not 1<=len(items)<=4:
        raise ValueError("invalid archived option series bound")
    spot=_rows(bundle["spot"],day,False,batches)
    series=[];ids=set();strikes=set()
    for item in items:
        contract=item["contract"];sid=_hash(contract["series_id"])
        key=(Decimal(contract["strike"]),contract["option_type"])
        if (sid!=contract.get("symbol") or sid in ids or key in strikes or contract["expiry"]!=bundle["expiry"] or
                key[1] not in ("CE","PE") or not key[0].is_finite() or not Decimal(0)<key[0]<Decimal("1e7") or
                contract.get("identity_certified") is not False):
            raise ValueError("invalid exact archived contract scope")
        _hash(contract["metadata_digest"]);ids.add(sid);strikes.add(key)
        series.append((contract,item["sample"],_rows(item["sample"],day,True,batches)))
    timeline=sorted({r["close_ms"] for r in spot}|{r["close_ms"] for _,_,rows in series for r in rows})
    retained=set(timeline[-_retained_limit:])
    if not any(r["close_ms"] in retained for _,_,rows in series for r in rows):
        raise ValueError("no retained option observations in selected replay range")
    retained_spot=[r for r in spot if r["close_ms"] in retained]
    spot_by={r["minute"]:r["close"] for r in retained_spot}
    result_series=[];paired={}
    for contract,sample,rows in series:
        prefix=[dict(r) for r in rows if r["close_ms"] in retained]
        prev=None
        for row in prefix:
            row["spot_close"]=spot_by.get(row["minute"])
            row["oi_delta"]=str(int(row["oi"])-int(prev["oi"])) if prev is not None and row["minute"]-prev["minute"]==1 and row["oi"] is not None and prev["oi"] is not None else None
            prev=row
        result_series.append(dict(contract=contract,coverage=_coverage(sample,len(rows),len(prefix)),points=prefix))
        paired[(Decimal(contract["strike"]),contract["option_type"])]= {r["minute"]:r for r in prefix}
    pairs=[]
    for strike,side in sorted(paired):
        if side!="CE" or (strike,"PE") not in paired:continue
        ce,pe=paired[(strike,"CE")],paired[(strike,"PE")]
        points=[]
        for m in sorted(ce.keys()&pe.keys()):
            a,b=ce[m],pe[m]
            call,put=Decimal(a["close"]),Decimal(b["close"])
            points.append(dict(minute=m,close_ms=a["close_ms"],close_time=a["close_time"],spot_close=spot_by.get(m),
                call_close=a["close"],put_close=b["close"],observed_straddle=format(call+put,"f"),observed_difference=format(call-put,"f"),
                call_oi=a["oi"],put_oi=b["oi"]))
        pairs.append(dict(strike=str(strike),points=points))
    scope=dict(underlying=bundle["underlying"],day=bundle["day"],expiry=bundle["expiry"],
               contract_ids=[c["series_id"] for c,_,_ in series],source=bundle["source"],spot_source=bundle["spot_source"],
               interval_seconds=60,source_acquisition_available=False,observation_basis="completed_minute_close_retrospective",
               archive_union_observations=len(timeline),retained_union_observations=len(retained),
               first_retained_close_ms=min(retained),last_retained_close_ms=max(retained),
               retention_policy="latest_shared_observed_union_suffix",
               retention_reason="library_byte_bound" if _retained_limit<min(MAX_MINUTES,len(timeline)) else "minute_bound" if len(timeline)>MAX_MINUTES else "all_observed_minutes",
               spot_coverage=_coverage(bundle["spot"],len(spot),len(retained_spot)))
    source=dict(scope=scope,spot=retained_spot,series=result_series,pairs=pairs)
    payload=dict(snapshot_kind=KIND,exchange="OPTION_ARCHIVE",symbol=bundle["underlying"],timeframe="intraday",
                 as_of=datetime.fromtimestamp(timeline[-1]/1000,IST).isoformat(),bars=retained_spot,
                 source_snapshot_sha256=canonical(source)[1],source_scope=scope,series=result_series,pairs=pairs,
                 timeline=timeline[-_retained_limit:],source=bundle["source"],live=False,execution_eligible=False,point_in_time_verified=False,
                 method="Retained completed minute closes of exact archived source keys. Matched spot and CE/PE only at identical minute; unknown volume/OI remain unknown. No interpolation, provider certification, source acquisition chronology, model quote or executable fill.")
    size=len(canonical(payload)[0].encode("utf-8"))
    if size>MAX_BYTES:
        # Retain a smaller common suffix of the same selected exact series.
        # The result always discloses original/retained counts and boundaries.
        # Never drop a contract identity or silently imply a complete session.
        count=len(retained)
        if count<=1:raise ValueError("retained option snapshot metadata exceeds library bound")
        reduced=max(1,min(count-1,int(count*MAX_BYTES/size*.95)))
        return prepare(bundle,_retained_limit=reduced)
    return payload
