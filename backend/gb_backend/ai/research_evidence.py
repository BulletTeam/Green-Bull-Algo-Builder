"""Descriptive evidence from the existing Workspace observations, never signals.

No interpolation, fabricated trades, future predictions or parameter optimizer.
All returns are observation-to-observation, not verified exchange-session returns.
"""
from decimal import Decimal as D, localcontext, InvalidOperation
from hashlib import sha256
import json
from statistics import mean

METHOD_VERSION="workspace_evidence_v1"
LIMITATIONS=["Latest stored revisions, not verified point-in-time history.",
             "Corporate actions, provider and exchange calendar completeness are unverified.",
             "Observed returns and matching patterns are descriptive, not calibrated predictions.",
             "No strategy execution, broker fill or liquidity guarantee."]

def fmt(v):
    return None if v is None else format(v,".4f")

def _returns(rows):
    return [100*(D(b["close"])/D(a["close"])-1) for a,b in zip(rows,rows[1:])]

def movement(rows):
    """Exact simple-return attribution in percentage points on previous close."""
    if len(rows)<2:return None
    a,b=rows[-2:]
    p,o,c=map(D,(a["close"],b["open"],b["close"]))
    gap=100*(o-p)/p;session=100*(c-o)/p;total=100*(c-p)/p
    # Published residual accounts for rounding, not a causal attribution.
    rounded=[D(fmt(v)) for v in (gap,session,total)]
    return dict(previous_day=a["day"],day=b["day"],previous_close=str(p),open=str(o),close=str(c),
                total_pct=fmt(total),components=[
                    dict(name="Open gap",contribution_pp=fmt(gap),formula="100 * (open - previous close) / previous close"),
                    dict(name="Within observation",contribution_pp=fmt(session),formula="100 * (close - open) / previous close")],
                rounding_residual_pp=fmt(rounded[2]-rounded[0]-rounded[1]),
                method="Arithmetic price movement, not causal attribution",
                fetched_at=b.get("fetched_at"))

def horizons(rows):
    out=[]
    for n in (1,5,20,60):
        if len(rows)<=n:
            out.append(dict(observations=n,return_pct=None,start=None,end=None));continue
        a,b=rows[-n-1],rows[-1]
        out.append(dict(observations=n,return_pct=fmt(100*(D(b["close"])/D(a["close"])-1)),
                        start=a["day"],end=b["day"]))
    return out

def microscope(rows):
    if not rows:return None
    b=rows[-1];o,h,l,c=map(D,(b["open"],b["high"],b["low"],b["close"]))
    return dict(day=b["day"],open=str(o),high=str(h),low=str(l),close=str(c),
                range_pct=fmt(100*(h-l)/o),body_pct=fmt(100*(c-o)/o),
                close_location_pct=fmt(100*(c-l)/(h-l)) if h!=l else None,
                volume=b.get("volume"),fetched_at=b.get("fetched_at"))

def distribution(rows):
    values=_returns(rows)
    edges=[D("-5"),D("-2"),D("-1"),D("0"),D("1"),D("2"),D("5")]
    counts=[0]*8
    for v in values:counts[sum(v>=e for e in edges)]+=1
    bins=[dict(lower=str(edges[i-1]) if i else None,upper=str(edges[i]) if i<len(edges) else None,count=n,
               frequency_pct=fmt(100*D(n)/len(values)) if values else None) for i,n in enumerate(counts)]
    return dict(samples=len(values),bins=bins,mean_pct=fmt(mean(values)) if values else None,
                positive=sum(v>0 for v in values),zero=sum(v==0 for v in values),negative=sum(v<0 for v in values),
                calibrated=False,method="Historical empirical frequencies; lower-inclusive and upper-exclusive bins")

def dna(rows):
    """Compare five observed returns with disjoint older windows; no future outcome."""
    returns=_returns(rows);n=5
    if len(returns)<2*n:return dict(window=n,candidates=0,matches=[])
    target=returns[-n:]
    # Disjoint historical windows, anchored backwards before target's start.
    # Exclude the immediately adjoining window because it shares the target's first close.
    candidates=[]
    for end in range(len(returns)-n-1,n-1,-n):
        start=end-n
        sample=returns[start:end]
        distance=(sum((a-b)**2 for a,b in zip(sample,target))/n).sqrt()
        candidates.append((distance,start,end))
    candidates.sort(key=lambda t:(t[0],t[1]))
    return dict(window=n,candidates=len(candidates),matches=[
        dict(start=rows[a]["day"],end=rows[b]["day"],distance_pp=fmt(d),
             returns_pct=[fmt(x) for x in returns[a:b]]) for d,a,b in candidates[:5]],
        method="RMS distance of unscaled five-observation return vectors; no outcome forecast")

def relationships(left,right):
    """Match exact adjacent observation endpoints; do not forward-fill gaps."""
    def pairs(rows):
        return {(a["day"],b["day"]):100*(D(b["close"])/D(a["close"])-1)
                for a,b in zip(rows,rows[1:])}
    with localcontext() as ctx:
        ctx.prec=48
        a,b=pairs(left),pairs(right);keys=sorted(a.keys()&b.keys())
        xs=[a[k] for k in keys];ys=[b[k] for k in keys]
        corr=None
        if len(keys)>=10:
            x,y=mean(xs),mean(ys)
            xx=sum((v-x)**2 for v in xs);yy=sum((v-y)**2 for v in ys)
            if xx and yy:corr=sum((i-x)*(j-y) for i,j in zip(xs,ys))/(xx*yy).sqrt()
        return dict(pairs=len(keys),left_returns=len(a),right_returns=len(b),correlation=fmt(corr),
                    observations=[dict(start=k[0],end=k[1],left_pct=fmt(a[k]),right_pct=fmt(b[k])) for k in keys],
                    method="Pearson correlation of exact matched observed return intervals; minimum 10 nonconstant pairs",
                    live=False,execution_eligible=False)

def financial_ratios(facts):
    """Only divide matching reporting period/source/known monetary units."""
    out=[]
    definitions=[("Net margin","income_stmt","Net Income","Total Revenue",100),
                 ("Operating margin","income_stmt","Operating Income","Total Revenue",100),
                 ("Debt / equity","balance_sheet","Total Debt","Stockholders Equity",1),
                 ("Free cash flow / operating cash flow","cashflow","Free Cash Flow","Operating Cash Flow",100)]
    by={(f.get("dataset"),f.get("metric")):f for f in facts}
    for prefix in ("","quarterly_"):
        for label,dataset,num,den,scale in definitions:
            a,b=by.get((prefix+dataset,num)),by.get((prefix+dataset,den))
            row=dict(metric=label,frequency="quarterly" if prefix else "annual",value=None,unit="%" if scale==100 else "ratio",
                     reason="missing_or_incompatible_facts",evidence=[])
            if a and b:
                row["evidence"]=[a,b]
                if (a.get("unit") and a["unit"]==b.get("unit") and a.get("period") and
                    a["period"]==b.get("period") and a.get("source") and a["source"]==b.get("source")):
                    try:
                        x,y=D(a["value"]),D(b["value"])
                        if x.is_finite() and y.is_finite() and y>0:
                            row.update(value=fmt(scale*x/y),reason=None,period=a["period"])
                    except (InvalidOperation,TypeError,ValueError):pass
            out.append(row)
    return out

def evidence(rows,facts):
    with localcontext() as ctx:
        ctx.prec=48
        return dict(version=METHOD_VERSION,limitations=LIMITATIONS,
                    microscope=microscope(rows),telescope=horizons(rows),movement=movement(rows),
                    distribution=distribution(rows),dna=dna(rows),financial_ratios=financial_ratios(facts),
                    timeline=[dict(day=r["day"],close=r["close"],volume=r.get("volume"),fetched_at=r.get("fetched_at")) for r in rows])

def canonical(report):
    raw=json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
    return raw,sha256(raw.encode("utf-8")).hexdigest()
