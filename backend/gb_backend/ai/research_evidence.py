"""Descriptive evidence from the existing Workspace observations, never signals.

No interpolation, fabricated trades, future predictions or parameter optimizer.
All returns are observation-to-observation, not verified exchange-session returns.
"""
from datetime import date
from decimal import Decimal as D, localcontext, InvalidOperation
from .instrument_research import MAX_BARS, _validated_ohlc
from hashlib import sha256
import json
from statistics import mean

METHOD_VERSION="workspace_evidence_v4"
LIMITATIONS=["Latest stored revisions, not verified point-in-time history.",
             "Corporate actions, provider and exchange calendar completeness are unverified.",
             "Observed returns and matching patterns are descriptive, not calibrated predictions.",
             "No strategy execution, broker fill or liquidity guarantee."]

def fmt(v):
    return None if v is None else format(v,".4f")

def _close_history(rows):
    """Bounded ordered date/close evidence, without requiring OHLC from a
    close-only relationship consumer. No silent dedup or price coercion."""
    if not isinstance(rows,(list,tuple)) or len(rows)>MAX_BARS:
        raise ValueError("invalid research observation bound")
    out=[];previous=None
    for row in rows:
        try:
            day=row["day"];parsed=date.fromisoformat(day)
            close=D(str(row["close"]))
        except (KeyError,TypeError,ValueError,InvalidOperation) as exc:
            raise ValueError("invalid research close evidence") from exc
        if (parsed.isoformat()!=day or (previous is not None and day<=previous)
                or not close.is_finite() or not D("1e-8")<=close<D("1e12")):
            raise ValueError("invalid research close evidence")
        previous=day;out.append((day,close))
    return out


def _returns(rows):
    history=_close_history(rows)
    return [100*(b[1]/a[1]-1) for a,b in zip(history,history[1:])]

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

def distribution_validation(values,edges):
    """Expanding prior-only categorical reliability. No target in training."""
    bins=len(edges)+1;counts=[0]*bins;scores=[]
    groups=[dict(n=0,p=D(0),hits=0) for _ in range(10)]
    for i,v in enumerate(values):
        actual=sum(v>=edge for edge in edges)
        if i>=30:
            probs=[D(n+1)/D(i+bins) for n in counts]
            scores.append(sum((p-D(j==actual))**2 for j,p in enumerate(probs)))
            for j,p in enumerate(probs):
                g=groups[min(9,int(p*10))];g["n"]+=1;g["p"]+=p;g["hits"]+=int(j==actual)
        counts[actual]+=1
    return dict(samples=len(scores),brier=fmt(mean(scores)) if scores else None,
                uniform_brier=fmt(D(1)-D(1)/bins) if scores else None,
                reliability=[dict(lower_pct=i*10,upper_pct=(i+1)*10,count=g["n"],mean_probability_pct=fmt(100*g["p"]/g["n"]) if g["n"] else None,observed_frequency_pct=fmt(100*D(g["hits"])/g["n"]) if g["n"] else None) for i,g in enumerate(groups)],
                method="Expanding prior-only counts, Laplace +1 smoothing, minimum 30 training returns; multiclass Brier (lower is better). Reliability pooled by probability bucket.")

def distribution(rows):
    values=_returns(rows)
    edges=[D("-5"),D("-2"),D("-1"),D("0"),D("1"),D("2"),D("5")]
    counts=[0]*8
    for v in values:counts[sum(v>=e for e in edges)]+=1
    bins=[dict(lower=str(edges[i-1]) if i else None,upper=str(edges[i]) if i<len(edges) else None,count=n,
               frequency_pct=fmt(100*D(n)/len(values)) if values else None) for i,n in enumerate(counts)]
    for item in bins:
        n=len(values);k=item["count"]
        if not n:item.update(wilson_low_pct=None,wilson_high_pct=None);continue
        p=D(k)/n;z=D("1.96");den=1+z*z/n;mid=(p+z*z/(2*n))/den
        half=z*(p*(1-p)/n+z*z/(4*n*n)).sqrt()/den
        item.update(wilson_low_pct=fmt(100*max(D(0),mid-half)),wilson_high_pct=fmt(100*min(D(1),mid+half)))
    return dict(samples=len(values),bins=bins,mean_pct=fmt(mean(values)) if values else None,
                calibration=distribution_validation(values,edges),uncertainty="Marginal approximate 95% Wilson intervals assume independent observations; market dependence and multiple bins can invalidate nominal coverage.",
                positive=sum(v>0 for v in values),zero=sum(v==0 for v in values),negative=sum(v<0 for v in values),
                calibrated=False,method="Historical empirical frequencies; lower-inclusive and upper-exclusive bins")

def dna_validation(rows):
    """Fixed chronological holdouts; prior pattern and its outcome end before target starts."""
    returns=_returns(rows);n=5;errors=[];baseline_errors=[];folds=[]
    # Five-observation target and five-observation subsequent outcome, with
    # disjoint holdout blocks. No later data enters any candidate or baseline.
    for end in range(25,len(returns)-n+1,2*n):
        start=end-n;target=returns[start:end]
        prior=[]
        for p in range(n,start-n+1,2*n):
            sample=returns[p-n:p]
            distance=(sum((a-b)**2 for a,b in zip(sample,target))/n).sqrt()
            outcome=100*(D(rows[p+n]["close"])/D(rows[p]["close"])-1)
            prior.append((distance,p,outcome))
        if len(prior)<2:continue
        nearest=sorted(prior,key=lambda x:(x[0],x[1]))[:3]
        estimate=mean(x[2] for x in nearest);baseline=mean(x[2] for x in prior)
        actual=100*(D(rows[end+n]["close"])/D(rows[end]["close"])-1)
        errors.append(abs(actual-estimate));baseline_errors.append(abs(actual-baseline))
        folds.append(dict(target_start=rows[start]["day"],target_end=rows[end]["day"],
            outcome_end=rows[end+n]["day"],training_outcome_cutoff=rows[start]["day"],
            candidates=len(prior),estimated_pct=fmt(estimate),actual_pct=fmt(actual),baseline_pct=fmt(baseline)))
    return dict(samples=len(folds),mae_pp=fmt(mean(errors)) if errors else None,
                baseline_mae_pp=fmt(mean(baseline_errors)) if errors else None,folds=folds,
                method="Fixed retrospective chronological holdouts; nearest prior patterns vs prior mean; latest stored revisions, not verified point-in-time. No calibrated prediction.")

def dna(rows):
    """Compare five observed returns with disjoint older windows; no future outcome."""
    returns=_returns(rows);n=5
    if len(returns)<2*n:return dict(window=n,candidates=0,matches=[],validation=dna_validation(rows))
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
    return dict(window=n,candidates=len(candidates),validation=dna_validation(rows),matches=[
        dict(start=rows[a]["day"],end=rows[b]["day"],distance_pp=fmt(d),
             returns_pct=[fmt(x) for x in returns[a:b]]) for d,a,b in candidates[:5]],
        method="RMS distance of unscaled five-observation return vectors; no outcome forecast")

def _pearson(xs,ys):
    if len(xs)<10 or len(xs)!=len(ys):return None
    x,y=mean(xs),mean(ys)
    xx=sum((v-x)**2 for v in xs);yy=sum((v-y)**2 for v in ys)
    return None if not xx or not yy else max(D(-1),min(D(1),sum((i-x)*(j-y) for i,j in zip(xs,ys))/(xx*yy).sqrt()))

def paired_return_statistics(left_pct,right_pct):
    """OLS left observed return on right observed return, both in percent.

    This is a descriptive fit over matched endpoints, not a forecast,
    causal attribution, market beta or annualized alpha. Constant right
    returns cannot identify a slope. Require ten pairs, as for Pearson.
    """
    if (not isinstance(left_pct,(list,tuple)) or not isinstance(right_pct,(list,tuple))
            or len(left_pct)!=len(right_pct) or len(left_pct)>MAX_BARS):
        raise ValueError("invalid paired return scope")
    if any(not isinstance(x,D) or not x.is_finite() or x<=-100 or x>=D("1e22")
           for series in (left_pct,right_pct) for x in series):
        raise ValueError("invalid paired return evidence")
    n=len(left_pct)
    result=dict(pairs=n,correlation=None,slope_left_on_right=None,
                intercept_pp=None,r_squared=None,residual_std_pp=None,
                same_direction_pairs=None,state="insufficient_pairs")
    if n<10:return result
    with localcontext() as ctx:
        ctx.prec=48
        x,y=left_pct,right_pct
        xm,ym=mean(x),mean(y)
        xx=sum((v-xm)**2 for v in x);yy=sum((v-ym)**2 for v in y)
        cross=sum((a-xm)*(b-ym) for a,b in zip(x,y))
        corr=_pearson(x,y)
        result.update(correlation=fmt(corr),same_direction_pairs=sum(
            (a>0 and b>0) or (a<0 and b<0) for a,b in zip(x,y)),
            state="constant_reference" if not yy else "descriptive_fit")
        if yy:
            slope=cross/yy;intercept=xm-slope*ym
            residuals=[a-intercept-slope*b for a,b in zip(x,y)]
            result.update(slope_left_on_right=fmt(slope),intercept_pp=fmt(intercept),
                r_squared=fmt(corr*corr) if corr is not None else None,
                residual_std_pp=fmt((sum(v*v for v in residuals)/(n-2)).sqrt()))
        return result


def relationships(left,right):
    """Match exact adjacent observation endpoints; do not forward-fill gaps."""
    def pairs(rows):
        history=_close_history(rows)
        return {(a[0],b[0]):100*(b[1]/a[1]-1) for a,b in zip(history,history[1:])}
    with localcontext() as ctx:
        ctx.prec=48
        a,b=pairs(left),pairs(right);keys=sorted(a.keys()&b.keys())
        xs=[a[k] for k in keys];ys=[b[k] for k in keys]
        corr=_pearson(xs,ys)
        # Do not bridge a missing matched interval when shifting.
        lags=[]
        for lag in (-5,-2,-1,0,1,2,5):
            xx=[];yy=[]
            for i,k in enumerate(keys):
                j=i+lag
                if not 0<=j<len(keys):continue
                lo,hi=sorted((i,j))
                if any(keys[t][1]!=keys[t+1][0] for t in range(lo,hi)):continue
                xx.append(xs[i]);yy.append(ys[j])
            lags.append(dict(lag=lag,pairs=len(xx),correlation=fmt(_pearson(xx,yy))))
        relative=[]
        # Latest contiguous matched interval chain only, not forward-filled dates.
        chain=[]
        for k in keys:
            if chain and chain[-1][1]!=k[0]:chain=[]
            chain.append(k)
        for n in (1,5,20,60):
            selected=chain[-n:] if len(chain)>=n else []
            lv=rv=D(1)
            for k in selected:
                lv*=1+a[k]/100;rv*=1+b[k]/100
            relative.append(dict(observations=n,start=selected[0][0] if selected else None,end=selected[-1][1] if selected else None,
                left_pct=fmt(100*(lv-1)) if selected else None,right_pct=fmt(100*(rv-1)) if selected else None,
                relative_pct=fmt(100*(lv/rv-1)) if selected else None,reverse_relative_pct=fmt(100*(rv/lv-1)) if selected else None))
        # Full-sample matched fit and trailing contiguous fits, without bridging
        # an unmatched interval or silently shortening the requested window.
        fits=[]
        for n in (20,60):
            selected=chain[-n:] if len(chain)>=n else []
            fit=paired_return_statistics([a[k] for k in selected],[b[k] for k in selected])
            fits.append(dict(window=n,start=selected[0][0] if selected else None,
                end=selected[-1][1] if selected else None,available_contiguous_pairs=len(chain),**fit))
        return dict(pairs=len(keys),left_returns=len(a),right_returns=len(b),correlation=fmt(corr),lags=lags,relative_strength=relative,
                    matched_fit=paired_return_statistics(xs,ys),trailing_fits=fits,
                    observations=[dict(start=k[0],end=k[1],left_pct=fmt(a[k]),right_pct=fmt(b[k])) for k in keys],
                    method="Pearson correlation of exact matched observed return intervals; minimum 10 nonconstant pairs. Positive lag means left earlier; shifts require contiguous matched endpoints. Trailing fits require 20 or 60 contiguous matched intervals. Slope and intercept describe left return on right return; no annualization, causality or prediction.",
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

def chart_xray(rows):
    """Compact per-observation evidence; calculations use only the selected prefix.

    Source revisions are latest stored, not certified acquisition-time history.
    Missing volume or insufficient prior bars remain unavailable.
    """
    _validated_ohlc(rows)
    _close_history(rows)
    for row in rows:
        value=row.get("volume")
        if value is not None:
            try:v=D(str(value))
            except InvalidOperation as exc:raise ValueError("invalid research volume") from exc
            if not v.is_finite() or v<0 or v!=v.to_integral_value():raise ValueError("invalid research volume")
    result=[]
    with localcontext() as ctx:
        ctx.prec=48
        for i,bar in enumerate(rows):
            prefix=rows[:i+1]
            prior=rows[max(0,i-20):i]
            mean_volume=None
            if len(prior)==20 and all(b.get("volume") is not None for b in prior):
                mean_volume=mean(D(b["volume"]) for b in prior)
            volume_ratio=None if not mean_volume or bar.get("volume") is None else fmt(D(bar["volume"])/mean_volume)
            result.append(dict(day=bar["day"],anatomy=microscope(prefix),movement=movement(prefix),
                               horizons=horizons(prefix),relative_volume20=volume_ratio,
                               prior_volume_samples=len(prior),prior_volume_mean=fmt(mean_volume),
                               prefix_observations=i+1))
    return result


def evidence(rows,facts):
    _validated_ohlc(rows)
    _close_history(rows)
    with localcontext() as ctx:
        ctx.prec=48
        return dict(version=METHOD_VERSION,limitations=list(LIMITATIONS),
                    microscope=microscope(rows),telescope=horizons(rows),movement=movement(rows),
                    distribution=distribution(rows),dna=dna(rows),financial_ratios=financial_ratios(facts),
                    xray=chart_xray(rows),
                    timeline=[dict(day=r["day"],close=r["close"],volume=r.get("volume"),fetched_at=r.get("fetched_at")) for r in rows])

def canonical(report):
    raw=json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
    return raw,sha256(raw.encode("utf-8")).hexdigest()
