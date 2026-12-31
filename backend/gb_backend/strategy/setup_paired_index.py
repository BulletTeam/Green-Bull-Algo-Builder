"""Exact closed secondary-index minute evidence for saved historical setup rules.

A stored minute gap invalidates its own grouped chart bucket only. No nearest
bar, forward fill, source substitution, acquisition/PIT or execution authority.
"""
from datetime import date,timedelta
from decimal import Decimal,InvalidOperation
import math
from gb_backend.ai.research_evidence import canonical
from gb_backend.database.pg_index_minutes import INSTRUMENTS,SOURCE,EPOCH

REFERENCE_FIELDS=("open","high","low","close","volume")
REFERENCE_IDS=frozenset("ref_"+k for k in REFERENCE_FIELDS)


def validate_secondary(saved,settings,start,end,data):
    secondary=settings["general"].get("secondary_index")
    if secondary is None:
        if data is not None:raise ValueError("Unexpected secondary index history")
        return {}
    if (secondary not in INSTRUMENTS or saved["instrument"] not in INSTRUMENTS or secondary==saved["instrument"] or
            settings["general"]["chart"]!="spot" or not isinstance(data,dict) or set(data)!={"scope","rows"}):
        raise ValueError("Exact secondary index historical binding required")
    expected=dict(instrument=secondary,spot_source=SOURCE,first=start.isoformat(),last=end.isoformat(),option_archive=None)
    if data["scope"]!=expected:raise ValueError("Secondary index source/date scope differs")
    if not isinstance(data["rows"],list) or len(data["rows"])>((end-start).days+1)*375:
        raise ValueError("Invalid secondary index minute budget")
    grouped={};prev=None
    for r in data["rows"]:
        if not isinstance(r,dict) or set(r)!={"minute",*REFERENCE_FIELDS}:
            raise ValueError("Invalid secondary index row")
        minute=r["minute"]
        if type(minute) is not int or (prev is not None and minute<=prev):
            raise ValueError("Duplicate or unordered secondary index minute")
        day=EPOCH+timedelta(days=minute//1440)
        if not start<=day<=end or not 555<=minute%1440<930:
            raise ValueError("Secondary index minute outside nominal scope")
        try:
            o,h,l,c=(float(r[k]) for k in REFERENCE_FIELDS[:4])
        except (ValueError,TypeError,OverflowError):
            raise ValueError("Invalid secondary index OHLC") from None
        if (any(type(r[k]) not in (int,float,str,Decimal) for k in REFERENCE_FIELDS[:4]) or
                not all(math.isfinite(x) and x>0 for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h):
            raise ValueError("Invalid secondary index OHLC")
        volume=r["volume"]
        if volume is not None:
            if type(volume) not in (int,str,Decimal) or len(str(volume))>40:
                raise ValueError("Invalid secondary index volume")
            try:v=Decimal(volume)
            except InvalidOperation:raise ValueError("Invalid secondary index volume") from None
            if not v.is_finite() or v!=v.to_integral_value() or not 0<=v<=2**63-1:
                raise ValueError("Invalid secondary index volume")
        grouped.setdefault(day,[]).append(r)
        prev=minute
    return grouped


def aligned_secondary(engine,bars,rows,day):
    """Map exact closed chart buckets to their complete secondary minute rows."""
    np=engine.np
    evidence=dict(observation_sha256=canonical(rows)[1],minute_count=len(rows),
                  missing_minutes=375-len(rows),nominal_grid_complete=len(rows)==375,
                  complete_chart_buckets=None,aligned_chart_buckets=None,volume_known_buckets=None)
    if bars is None:
        return {},evidence
    arrays={name:np.full(bars.n,np.nan) for name in REFERENCE_IDS}
    by_minute={r["minute"]:r for r in rows}
    complete=volume_known=0
    for i,(start,end) in enumerate(zip(bars.anchor_t,bars.anchor_end)):
        start,end=int(start),int(end)
        if (start//1440!=(day-EPOCH).days or end-start!=bars.tf or not bars.coverage_complete[i]):
            continue
        if any(m not in by_minute for m in range(start,end)):
            continue
        bucket=[by_minute[m] for m in range(start,end)]
        complete+=1
        arrays["ref_open"][i]=float(bucket[0]["open"])
        arrays["ref_high"][i]=max(float(r["high"]) for r in bucket)
        arrays["ref_low"][i]=min(float(r["low"]) for r in bucket)
        arrays["ref_close"][i]=float(bucket[-1]["close"])
        if all(r["volume"] is not None for r in bucket):
            total=sum(int(Decimal(r["volume"])) for r in bucket)
            if total<=2**53-1:
                arrays["ref_volume"][i]=float(total);volume_known+=1
    return arrays,dict(evidence,complete_chart_buckets=complete,aligned_chart_buckets=bars.n,
                       volume_known_buckets=volume_known)
