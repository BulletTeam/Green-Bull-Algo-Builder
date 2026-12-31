"""Fixed prior-only empirical blind evaluation; not a trading recommendation.

Freeze a bounded training sample at an explicit historical cutoff. Score the
first subsequently retained observed close once, not arbitrary later horizons.
The source reader's acquisition cutoff does not certify full PIT coverage.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D, localcontext
from zoneinfo import ZoneInfo

from .research_evidence import canonical
from .gb_ai_regime import analyze as regime_analysis

IST=ZoneInfo("Asia/Kolkata")
MODEL="blind_prior_signed_return_frequency_v1"
CLASSES=("lower","unchanged","higher")
TRAIN_LIMIT=60
MIN_RETURNS=30


def _fmt(value):
    return format(value,".8f")


def _sample(rows,through):
    if not isinstance(rows,(list,tuple)) or len(rows)>120 or type(through) is not date:
        raise ValueError("invalid blind observation scope")
    out=[];prior=None
    for row in rows:
        day=date.fromisoformat(row["day"]);acquired=datetime.fromisoformat(row["fetched_at"])
        close=D(str(row["close"]))
        if (day.isoformat()!=row["day"] or day>through or prior is not None and day<=prior
                or acquired.utcoffset() is None or not day<=acquired.astimezone(IST).date()<=through
                or not close.is_finite() or not D("1e-8")<=close<D("1e12")):
            raise ValueError("invalid blind acquisition or chronology")
        split=row.get("stock_splits")
        split_value=None if split is None else D(str(split))
        if split_value is not None and (not split_value.is_finite() or split_value<0):
            raise ValueError("invalid blind corporate action field")
        out.append(dict(day=day.isoformat(),close=format(close,"f"),
                        acquired_at=acquired.astimezone(timezone.utc).isoformat(),
                        price_basis=row.get("price_basis") or "unknown",
                        stock_split=None if split_value is None else format(split_value,"f")))
        prior=day
    return out


def _direction(a,b):
    return "higher" if b>a else "lower" if b<a else "unchanged"


def prepare(rows,cutoff,baseline_digest):
    """The source SHA pins all stored bars; compact exact training input is frozen too."""
    if not isinstance(baseline_digest,str) or len(baseline_digest)!=64:
        raise ValueError("invalid baseline evidence")
    sample=_sample(rows,cutoff)[-TRAIN_LIMIT:]
    counts=dict.fromkeys(CLASSES,0)
    for a,b in zip(sample,sample[1:]):
        counts[_direction(D(a["close"]),D(b["close"]))]+=1
    n=max(0,len(sample)-1)
    reason=None
    if n<MIN_RETURNS:reason="insufficient_training_returns"
    elif any(row["price_basis"]!="auto_adjust_false" for row in sample):reason="price_basis_unavailable"
    elif any(row["stock_split"] is not None and D(row["stock_split"])!=0 for row in sample):reason="observed_stock_split"
    winners=[k for k in CLASSES if counts[k]==max(counts.values())]
    if reason is None and len(winners)!=1:reason="tied_empirical_direction"
    with localcontext() as ctx:
        ctx.prec=40
        probabilities={k:_fmt(D(counts[k]+1)/(n+3)) for k in CLASSES} if reason is None else None
    # The preexisting descriptive regime analysis needs 120 observations.
    # An unavailable regime is not replaced by a fabricated market regime.
    regime=regime_analysis(rows,today=cutoff+timedelta(days=1)) if len(rows)>=120 else {}
    body=dict(version=MODEL,cutoff=cutoff.isoformat(),baseline_sha256=baseline_digest,
              training_observations=sample,training_sha256=canonical(sample)[1],
              training_count=n,training_first=sample[0]["day"] if sample else None,
              training_last=sample[-1]["day"] if sample else None,counts=counts,
              probabilities=probabilities,state="ready" if reason is None else "abstained",
              reason=reason,classification=winners[0] if reason is None else None,
              regime=regime.get("regime") or "unavailable",
              regime_sha256=regime.get("observation_sha256"),point_in_time_verified=False,
              method="Fixed Laplace +1 three-class empirical frequency over last 60 retained observations; no parameter tuning. Test is first retained observed close after cutoff. No trading or forecast certification.")
    return dict(body,model_sha256=canonical(body)[1])


def evaluate(model,rows,through,instrument_id,baseline_digest):
    """Score first new retained observation against frozen exact last training close."""
    if not isinstance(model,dict) or model.get("version")!=MODEL:
        return dict(state="abstained",reason="legacy_lock_no_frozen_model",point_in_time_verified=False)
    body={k:v for k,v in model.items() if k!="model_sha256"}
    if (canonical(body)[1]!=model.get("model_sha256") or model.get("baseline_sha256")!=baseline_digest
            or canonical(model["training_observations"])[1]!=model["training_sha256"]):
        raise ValueError("invalid frozen blind model")
    cutoff=date.fromisoformat(model["cutoff"])
    if through<=cutoff:raise ValueError("blind test must follow training cutoff")
    candidates=[p for p in _sample(rows,through) if p["day"]>model["cutoff"]]
    if not candidates:raise ValueError("no new retained blind observation")
    target=candidates[0]
    sample_key=canonical([instrument_id,model["cutoff"],MODEL])[1]
    common=dict(version=MODEL,sample_key=sample_key,model_sha256=model["model_sha256"],
                baseline_sha256=baseline_digest,training_sha256=model["training_sha256"],
                cutoff=model["cutoff"],test_day=target["day"],test_observation=target,
                test_observation_sha256=canonical(target)[1],regime=model["regime"],
                point_in_time_verified=False,execution_eligible=False,live=False)
    reason=model.get("reason") if model["state"]!="ready" else None
    prior=model["training_observations"][-1] if model["training_observations"] else None
    if reason is None and (not prior or target["price_basis"]!=prior["price_basis"]):
        reason="heldout_price_basis_unavailable_or_changed"
    if reason is None and target["stock_split"] is not None and D(target["stock_split"])!=0:
        reason="heldout_observed_stock_split"
    if reason is not None:
        result=dict(common,state="abstained",reason=reason,actual_direction=None,actual_return_pct=None,
                    correct=None,brier=None,confidence=None)
    else:
        a,b=D(prior["close"]),D(target["close"])
        actual=_direction(a,b)
        with localcontext() as ctx:
            ctx.prec=40
            n=model["training_count"]
            p={k:D(model["counts"][k]+1)/(n+3) for k in CLASSES}
            confidence=p[model["classification"]]
            brier=sum((p[k]-D(k==actual))**2 for k in CLASSES)
            result=dict(common,state="scored",reason=None,actual_direction=actual,classification=model["classification"],
                        actual_return_pct=_fmt(100*(b/a-1)),correct=actual==model["classification"],
                        brier=_fmt(brier),confidence=_fmt(confidence))
    return dict(result,evaluation_sha256=canonical(result)[1])


def validate_evaluation(e,baseline_digest=None):
    if (not isinstance(e,dict) or e.get("version")!=MODEL
            or canonical({k:v for k,v in e.items() if k!="evaluation_sha256"})[1]!=e.get("evaluation_sha256")
            or baseline_digest is not None and e.get("baseline_sha256")!=baseline_digest):
        raise ValueError("invalid stored calibration evaluation")
    return e


def summarize_evaluations(items):
    """Owner-only bounded aggregate; exclude repeated exact heldout sample identities."""
    if not isinstance(items,list) or len(items)>400:raise ValueError("evaluation evidence bound")
    seen=set();duplicates=0;scored=[];abstained=0;regimes={};buckets={}
    with localcontext() as ctx:
        ctx.prec=40
        for item in items:
            e=item.get("evaluation",item)
            if not isinstance(e,dict) or e.get("version")!=MODEL:
                continue
            validate_evaluation(e)
            key=e["sample_key"]
            if key in seen:duplicates+=1;continue
            seen.add(key)
            group=regimes.setdefault(e["regime"],dict(scored=0,errors=0,abstained=0))
            if e["state"]=="abstained":
                abstained+=1;group["abstained"]+=1;continue
            if e["state"]!="scored":raise ValueError("invalid calibration state")
            scored.append(e);group["scored"]+=1;group["errors"]+=int(not e["correct"])
            confidence=D(e["confidence"]);i=min(9,int(confidence*10))
            bucket=buckets.setdefault(i,dict(count=0,confidence=D(0),hits=0))
            bucket["count"]+=1;bucket["confidence"]+=confidence;bucket["hits"]+=int(e["correct"])
        n=len(scored)
        return dict(version=MODEL,unique_samples=len(seen),scored=n,abstained=abstained,
                    repeated_samples_excluded=duplicates,accuracy_pct=_fmt(100*D(sum(e["correct"] for e in scored))/n) if n else None,
                    mean_multiclass_brier=_fmt(sum(D(e["brier"]) for e in scored)/n) if n else None,
                    by_regime=[dict(regime=k,**v) for k,v in sorted(regimes.items())],
                    calibration=[dict(confidence_lower_pct=i*10,confidence_upper_pct=(i+1)*10,count=v["count"],
                                      mean_confidence_pct=_fmt(100*v["confidence"]/v["count"]),
                                      observed_accuracy_pct=_fmt(100*D(v["hits"])/v["count"]))
                                 for i,v in sorted(buckets.items())],
                    point_in_time_verified=False,method="Owner's distinct frozen first-observed-close evaluations; repeated horizons and sample identities excluded. Retrospective empirical baseline only, no prediction or trading certification.")
