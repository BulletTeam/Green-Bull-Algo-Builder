"""Trend Genesis: observed breakout origins and chronological indicator analogs.

Uses the existing Builder indicator primitives, never strategy configurations,
signals, orders or simulated fills. Indicator channels are fixed descriptive
measurements, not optimized parameters. All histories are latest stored
revisions unless the caller independently verifies acquisition-time coverage.
"""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from .instrument_research import MAX_BARS, summarize
from .research_evidence import canonical

MAX_HISTORY = 1000
PRIOR = 20
PHASE = 5
OUTCOME = 20
MIN_CHANNELS = 24
FOLLOW_THROUGH_PCT = 5
MAX_EVENTS = 8
MAX_MATCHES = 8
VERSION = "trend_genesis_v1"

# Price-level channels are expressed relative to the observed close; momentum,
# range and MACD magnitudes are expressed in percentage points. Fixed matching
# scales are explicit, not estimated from future samples.
CHANNELS = (
    *((f"sma{n}", "close_relative_pct", 5) for n in (10,20,50,100)),
    *((f"ema{n}", "close_relative_pct", 5) for n in (10,20,50,100)),
    ("wma20","close_relative_pct",5),("hma20","close_relative_pct",5),
    *((f"rsi{n}","index_0_100",25) for n in (7,14,21)),
    ("adx14","index_0_100",25),("di_plus14","index_0_100",25),("di_minus14","index_0_100",25),
    ("atr14","close_pct",5),
    ("supertrend10_3","close_relative_pct",5),("supertrend10_3_direction","direction",1),
    ("supertrend14_2","close_relative_pct",5),("supertrend14_2_direction","direction",1),
    ("macd12_26","close_pct",5),("macd_signal9","close_pct",5),("macd_histogram","close_pct",5),
    ("bb20_upper","close_relative_pct",5),("bb20_middle","close_relative_pct",5),
    ("bb20_lower","close_relative_pct",5),("bb20_width","middle_pct",5),
    ("relative_volume20_prior","ratio",2),("prior20_range_position","index_unbounded",100),
)
NAMES = tuple(c[0] for c in CHANNELS)
SCALES = np.array([c[2] for c in CHANNELS], dtype=float)


def _engine():
    path = str(Path(__file__).resolve().parents[3] / "builder")
    if path not in sys.path:
        sys.path.insert(0,path)
    import algo_builder
    return algo_builder


def validate(rows):
    if not isinstance(rows,list) or len(rows)>MAX_HISTORY:
        raise ValueError("invalid trend history bound")
    previous = None
    for start in range(0,len(rows),MAX_BARS):
        summarize(rows[start:start+MAX_BARS])
    for row in rows:
        day = date.fromisoformat(row["day"])
        if day.isoformat()!=row["day"] or (previous is not None and day<=previous):
            raise ValueError("invalid trend chronology")
        previous = day
        try:
            stamp = datetime.fromisoformat(row["fetched_at"])
        except (KeyError,TypeError,ValueError) as exc:
            raise ValueError("invalid trend source acquisition") from exc
        if stamp.utcoffset() is None:
            raise ValueError("trend source acquisition timezone required")
        # The shared indicator engine uses binary64. Do not silently turn a
        # positive Decimal price into zero or an unstable relative divisor.
        if any(not np.isfinite(float(row[k])) or float(row[k])<1e-12 for k in ("open","high","low","close")):
            raise ValueError("trend price outside indicator precision bounds")
        if row.get("volume") is not None:
            try:
                v = Decimal(str(row["volume"]))
            except InvalidOperation:
                raise ValueError("invalid trend volume") from None
            if not v.is_finite() or v<0 or v>Decimal("9223372036854775807") or v!=v.to_integral_value():
                raise ValueError("invalid trend volume")


def _series(rows,key):
    return np.asarray([float(r[key]) for r in rows],dtype=float)


def _volume(rows):
    result=[]
    for row in rows:
        value=row.get("volume")
        # Keep the original exact volume in the source evidence; do not
        # silently round an integer at the floating indicator boundary.
        result.append(float(value) if value is not None and Decimal(str(value))<=2**53 else np.nan)
    return np.asarray(result,dtype=float)


def channels(rows,engine=None):
    """One forward-only pass through existing indicator calculations."""
    validate(rows)
    if not rows:
        return np.empty((0,len(CHANNELS))),np.empty(0),np.empty(0)
    engine=engine or _engine()
    c,h,l=(_series(rows,k) for k in ("close","high","low"))
    v=_volume(rows)
    out={}
    def level(a):return 100*(a/c-1)
    def magnitude(a):return 100*a/c
    for typ,periods in (("sma",(10,20,50,100)),("ema",(10,20,50,100)),
                        ("wma",(20,)),("hma",(20,))):
        for n in periods:
            out[f"{typ}{n}"]=level(engine.ma_calc(c,typ,n))
    for n in (7,14,21):
        out[f"rsi{n}"]=engine.rsi_calc(c,n)
    adx,plus,minus=engine.dmi_calc(h,l,c,14,14)
    # Shared DMI implementation seeds DX with zero before warm-up. Do not
    # represent ADX as observed until the full direction/smoothing history.
    adx=np.asarray(adx,dtype=float).copy()
    adx[:27]=np.nan
    out.update(adx14=adx,di_plus14=plus,di_minus14=minus,
               atr14=magnitude(engine.rma_arr(engine.tr_calc(h,l,c),14)))
    for n,m in ((10,3),(14,2)):
        st,direction=engine.supertrend_calc(h,l,c,n,m)
        name=f"supertrend{n}_{m}"
        out[name]=level(st)
        out[name+"_direction"]=direction
    macd,signal,hist=engine.macd_calc(c,12,26,9)
    out.update(macd12_26=magnitude(macd),macd_signal9=magnitude(signal),macd_histogram=magnitude(hist))
    upper,mid,lower=engine.bb_calc(c,20,2)
    out.update(bb20_upper=level(upper),bb20_middle=level(mid),bb20_lower=level(lower))
    mean_v=pd.Series(v).shift(1).rolling(PRIOR,min_periods=PRIOR).mean().to_numpy()
    ph=pd.Series(h).shift(1).rolling(PRIOR,min_periods=PRIOR).max().to_numpy()
    pl=pd.Series(l).shift(1).rolling(PRIOR,min_periods=PRIOR).min().to_numpy()
    with np.errstate(divide="ignore",invalid="ignore",over="ignore"):
        out["bb20_width"]=100*(upper-lower)/mid
        out["relative_volume20_prior"]=v/mean_v
        out["prior20_range_position"]=100*(c-pl)/(ph-pl)
    if any(np.asarray(out[k]).shape!=(len(rows),) for k in NAMES):
        raise ValueError("indicator output does not match observation history")
    matrix=np.column_stack([out[k] for k in NAMES])
    matrix[~np.isfinite(matrix)]=np.nan
    return matrix,ph,pl


def _fmt(v):
    return format(float(v),".6f") if np.isfinite(v) else None


def _phase(rows,matrix,start,end):
    # End is exclusive. Report exactly which channels are available at each
    # observation, and retain the acquisition time of the raw input.
    return [dict(day=rows[i]["day"],fetched_at=rows[i]["fetched_at"],
                 values={key:_fmt(v) for key,v in zip(NAMES,matrix[i])})
            for i in range(start,end)]


def _outcome(c,onset,side):
    end=onset+OUTCOME
    if end>=len(c):
        return dict(state="not_yet_observed",end_index=None,directional_return_pct=None,
                    max_favorable_pct=None,max_adverse_pct=None)
    change=100*side*(c[onset:end+1]/c[onset]-1)
    finish=change[-1]
    state=("follow_through" if finish>=FOLLOW_THROUGH_PCT else
           "reversed" if finish<=-FOLLOW_THROUGH_PCT else "weak_or_failed")
    return dict(state=state,end_index=end,directional_return_pct=_fmt(finish),
                max_favorable_pct=_fmt(max(change)),max_adverse_pct=_fmt(min(change)))


def _events(rows,ph,pl):
    c=_series(rows,"close")
    last=-OUTCOME-1
    previous=0
    events=[]
    for i in range(PRIOR,len(rows)):
        side=1 if c[i]>ph[i] else -1 if c[i]<pl[i] else 0
        if side and side!=previous and i-last>OUTCOME:
            last=i
            events.append(dict(index=i,direction=side,prior_high=_fmt(ph[i]),prior_low=_fmt(pl[i]),
                               outcome=_outcome(c,i,side)))
        previous=side
    return events


def _distance(a,b):
    # Compare only channels with all five observations in both windows.
    # One missing volume channel does not become a neutral zero or a penalty.
    common=np.isfinite(a).all(axis=0)&np.isfinite(b).all(axis=0)
    n=int(common.sum())
    if n<MIN_CHANNELS:
        return None,n
    delta=(a[:,common]-b[:,common])/SCALES[common]
    value=float(np.sqrt(np.mean(delta**2)))
    return (value if np.isfinite(value) else None),n


def _event_view(rows,matrix,event):
    i=event["index"];end=event["outcome"]["end_index"]
    outcome={k:v for k,v in event["outcome"].items() if k!="end_index"}
    outcome["end_day"]=rows[end]["day"] if end is not None else None
    return dict(onset_day=rows[i]["day"],direction="up" if event["direction"]==1 else "down",
                prior_high=event["prior_high"],prior_low=event["prior_low"],
                pre_onset=_phase(rows,matrix,i-PHASE,i),
                early_continuation=_phase(rows,matrix,i,min(i+PHASE,len(rows))),
                early_complete=i+PHASE<=len(rows),outcome=outcome)


def analyze(rows,*,history_capped=False,engine=None):
    matrix,ph,pl=channels(rows,engine)
    n=len(rows)
    events=_events(rows,ph,pl) if n else []
    counts=dict.fromkeys(("follow_through","weak_or_failed","reversed","not_yet_observed"),0)
    for event in events:
        counts[event["outcome"]["state"]]+=1
    target_start=n-PHASE
    candidates=[]
    if target_start>=0:
        for event in events:
            i=event["index"];end=event["outcome"]["end_index"]
            if end is None or end>=target_start:
                continue
            for phase,start in (("pre_onset",i-PHASE),("early_continuation",i)):
                distance,common=_distance(matrix[target_start:n],matrix[start:start+PHASE])
                if distance is not None:
                    candidates.append((distance,i,phase,common,event,start))
    candidates.sort(key=lambda x:(x[0],x[1],x[2]))
    def match(item):
        distance,i,phase,common,event,start=item
        end=event["outcome"]["end_index"]
        return dict(phase=phase,start_day=rows[start]["day"],end_day=rows[start+PHASE-1]["day"],
                    onset_day=rows[i]["day"],direction="up" if event["direction"]==1 else "down",
                    distance=_fmt(distance),common_channels=common,
                    outcome=event["outcome"]["state"],outcome_end_day=rows[end]["day"],
                    directional_return_pct=event["outcome"]["directional_return_pct"],
                    trajectory=_phase(rows,matrix,start,start+PHASE))
    best_by_outcome={}
    for item in candidates:
        state=item[4]["outcome"]["state"]
        if state not in best_by_outcome:best_by_outcome[state]=match(item)
    latest=_phase(rows,matrix,max(0,n-PHASE),n)
    quality=dict(unknown_volume=sum(r.get("volume") is None for r in rows),
                 volume_precision_limited=sum(r.get("volume") is not None and Decimal(str(r["volume"]))>2**53 for r in rows),
                 price_bases=sorted({r.get("price_basis") or "unknown" for r in rows}),
                 point_in_time_verified=False,session_coverage_verified=False)
    return dict(version=VERSION,status="historical_matches" if candidates else "insufficient_comparable_history",
                history_count=n,history_cap=MAX_HISTORY,history_capped=bool(history_capped),
                first_day=rows[0]["day"] if n else None,last_day=rows[-1]["day"] if n else None,
                source_history_sha256=canonical(rows)[1],quality=quality,
                channels=[dict(name=k,unit=u,matching_scale=s) for k,u,s in CHANNELS],
                prior_observations=PRIOR,phase_observations=PHASE,outcome_observations=OUTCOME,
                follow_through_threshold_pct=FOLLOW_THROUGH_PCT,minimum_common_channels=MIN_CHANNELS,
                event_counts=counts,event_count=len(events),
                recent_events=[_event_view(rows,matrix,e) for e in events[-MAX_EVENTS:]],
                current_trajectory=latest,candidate_count=len(candidates),
                matches=[match(x) for x in candidates[:MAX_MATCHES]],best_by_outcome=best_by_outcome,
                method="First close outside prior 20 observed high/low range; 20-observation refractory window. Compare fixed-scale RMS of five-observation indicator trajectories with complete common channels. Outcomes are directional close returns 20 observations after onset, with fixed +/-5% descriptive categories. Older candidate outcomes must end before the current comparison starts.",
                limitations=["Thirty fixed indicator channels include parameter variants, not thirty independent statistical tests.",
                             "Latest retained revisions; no verified historical acquisition-time reconstruction, session coverage or corporate-action adjustment.",
                             "Bounded history and non-overlapping event selection; missing or unobserved outcomes are explicit.",
                             "Nearest historical analogs, including failures, are descriptive; not calibrated probabilities, causal findings or trading signals."],
                live=False,execution_eligible=False)
