"""Explicit constant-IV zero-dividend lognormal terminal-price model.

Separate from the observed finite-strike diagnostic: no calibration from
option premiums, no inferred market-implied tails, forecast or order authority.
"""
from datetime import date,datetime
from decimal import Decimal as D
from math import erfc,exp,isfinite,log,sqrt,fsum
from statistics import NormalDist
from zoneinfo import ZoneInfo
import re
from .research_evidence import canonical

_HASH=re.compile(r"[a-f0-9]{64}")
_RETURN_EDGES=(-20,-10,-5,0,5,10,20)
_QUANTILES=(.01,.05,.25,.5,.75,.95,.99)
IST=ZoneInfo("Asia/Kolkata")


def lognormal_scenario(spot,rate_pct,iv_pct,years):
    spot,rate,iv,years=map(float,(spot,rate_pct,iv_pct,years))
    if (not all(map(isfinite,(spot,rate,iv,years))) or not 0<spot<1e12 or not -10<=rate<=30 or
            not .01<=iv<=500 or not 0<years<=5):
        raise ValueError("assumed terminal model inputs unavailable or outside bounded horizon")
    sigma=iv/100;rate=rate/100
    mu=(rate-.5*sigma*sigma)*years
    stdev=sigma*sqrt(years)
    # Stable normal CDF via erfc with explicit return thresholds. Model
    # probabilities are disjoint including the two assumption-based tails.
    def cdf(return_pct):
        z=(log(1+return_pct/100)-mu)/stdev
        return .5*erfc(-z/sqrt(2))
    cumul=[cdf(edge) for edge in _RETURN_EDGES]
    probs=[cumul[0],*(b-a for a,b in zip(cumul,cumul[1:])),1-cumul[-1]]
    if any(not isfinite(p) or not 0<=p<=1 for p in probs):
        raise ValueError("invalid assumed model probability")
    fmt=lambda x:format(x,".8f")
    bins=[dict(lower_return_pct=str(_RETURN_EDGES[i-1]) if i else None,
               upper_return_pct=str(_RETURN_EDGES[i]) if i<len(_RETURN_EDGES) else None,
               probability_pct=fmt(100*p)) for i,p in enumerate(probs)]
    quantiles=[]
    for p in _QUANTILES:
        price=spot*exp(mu+stdev*NormalDist().inv_cdf(p))
        if not isfinite(price) or price<=0:raise ValueError("assumed model quantile unavailable")
        quantiles.append(dict(probability_pct=fmt(p*100),terminal_price=fmt(price)))
    mass=sum(D(row["probability_pct"]) for row in bins)
    return dict(return_bins=bins,terminal_price_quantiles=quantiles,
        model_terminal_mean=fmt(spot*exp(rate*years)),model_terminal_median=fmt(spot*exp(mu)),
        model_probability_above_anchor_pct=fmt(100*(1-cdf(0))),
        unrounded_model_mass_pct=fmt(100*fsum(probs)),displayed_mass_pct=fmt(mass),
        displayed_rounding_residual_pct=fmt(D(100)-mass),
        rounding_note="Displayed probabilities rounded to eight decimal places; zero can be below display precision. No adjustment of rounded bins.")


def _reviewed_spans(review):
    if not isinstance(review,dict) or review.get("status")!="open" or not isinstance(review.get("evidence_digest"),str) or not _HASH.fullmatch(review["evidence_digest"]):
        return None
    spans=review.get("spans")
    if not isinstance(spans,list) or not spans:return None
    if any(not isinstance(x,(tuple,list)) or len(x)!=2 or any(type(v) is not int for v in x) or not 0<=x[0]<x[1]<=1440 for x in spans):
        return None
    if any(a[1]>b[0] for a,b in zip(spans,spans[1:])):return None
    return spans


def retained_assumed_terminal(bundle,series,spot,rate,iv,expiry_cutoff):
    base=dict(underlying=bundle["underlying"],day=bundle["day"],expiry=bundle["expiry"],
        source=bundle["source"],spot_source=bundle.get("spot_source"),rate_pct=str(rate),iv_pct=str(iv),
        method="European zero-dividend constant-volatility lognormal model, risk-neutral drift from the stated rate. Assumed scenario only: no fit to observed premiums, no market-implied distribution, forecast or extrapolation of finite-strike density.",
        calibrated=False,market_implied=False,forecast=False,observed_terminal_distribution_complete=False,
        source_acquisition_available=False,simultaneous_executable_quotes=False,execution_eligible=False,live=False)
    def unavailable(reason):return dict(base,state="unavailable",reason=reason)
    if not (bundle.get("archive_session") is True and bundle.get("source")=="central_upstox_option_archive" and bundle.get("contract_source")=="upstox_option"):
        return unavailable("exact_central_retained_archive_required")
    expiry_cal=bundle.get("expiry_calendar");spot_cal=bundle["spot"].get("calendar")
    expiry_spans,spot_spans=_reviewed_spans(expiry_cal),_reviewed_spans(spot_cal)
    if expiry_spans is None or spot_spans is None:return unavailable("reviewed_spot_or_expiry_session_unavailable")
    if not isinstance(expiry_cutoff,datetime) or expiry_cutoff.utcoffset() is None:return unavailable("reviewed_expiry_cutoff_unavailable")
    expiry=expiry_cutoff.astimezone(IST)
    local_minutes=expiry.hour*60+expiry.minute
    # A 24:00 reviewed session boundary is the following midnight.
    exact_end=expiry.date().isoformat()==bundle["expiry"] and local_minutes==expiry_spans[-1][1]
    if expiry_spans[-1][1]==1440:exact_end=(expiry.date()-date.resolution).isoformat()==bundle["expiry"] and local_minutes==0
    if not exact_end or expiry.second or expiry.microsecond:return unavailable("reviewed_expiry_cutoff_mismatch")
    if not isinstance(series,list) or not 1<=len(series)<=4:return unavailable("exact_selected_contracts_unavailable")
    batches=bundle.get("batch_digests")
    if not isinstance(batches,list) or not batches or any(not isinstance(x,str) or not _HASH.fullmatch(x) for x in batches):
        return unavailable("exact_retained_batch_provenance_unavailable")
    sets=[];lookup={};seen=set()
    for row in series:
        c=row["contract"];sid=c.get("series_id")
        if (not isinstance(sid,str) or not _HASH.fullmatch(sid) or sid in seen or c.get("symbol")!=sid or c.get("expiry")!=bundle["expiry"] or
            not isinstance(c.get("metadata_digest"),str) or not _HASH.fullmatch(c["metadata_digest"]) or _reviewed_spans(row.get("calendar")) is None):
            return unavailable("exact_reviewed_contract_scope_unavailable")
        seen.add(sid);lookup[sid]=row
        points={p["minute"]:p for p in row["points"]}
        if len(points)!=len(row["points"]):return unavailable("duplicate_completed_contract_observation")
        sets.append(set(points))
    common=set.intersection(*sets)&set(spot)
    if not common:return unavailable("no_exact_common_retained_spot_and_option_minute")
    minute=max(common);m=minute%1440
    if not any(a<=m<b for a,b in spot_spans):return unavailable("anchor_outside_reviewed_spot_session")
    anchor=D(str(spot[minute][4]));proof=[]
    raw_sources={item["contract"]["series_id"]:item for item in bundle["items"]}
    if set(raw_sources)!=seen:return unavailable("exact_retained_contract_source_mismatch")
    clocks=set()
    for sid in sorted(seen):
        row=lookup[sid];item=raw_sources[sid]
        matches=[p for p in row["points"] if p["minute"]==minute]
        point=matches[0]
        if item["contract"]!=row["contract"] or point["spot_close"] is None or D(str(point["spot_close"]))!=anchor:
            return unavailable("exact_retained_spot_identity_mismatch")
        if not any(a<=m<b for a,b in _reviewed_spans(row.get("calendar"))):return unavailable("anchor_outside_reviewed_contract_session")
        raw=next((v for v in item["sample"]["rows"] if v[0]==minute),None)
        source=item["sample"].get("source_evidence",{}).get(str(minute))
        if (raw is None or D(str(raw[4]))!=D(str(point["observed_close"])) or not isinstance(source,dict) or
            set(source)!={"batch_digest","observed_at","revision_epoch"} or source["batch_digest"] not in batches or
            source["observed_at"] is not None or type(source["revision_epoch"]) is not int or source["revision_epoch"]!=0):
            return unavailable("exact_retained_row_provenance_unavailable")
        proof.append(dict(series_id=sid,source_batch_sha256=source["batch_digest"],retained_row_sha256=canonical(list(raw))[1],
                          source_acquired_at=None,metadata_sha256=row["contract"]["metadata_digest"]))
        clocks.add(point["close_time"])
    if len(clocks)!=1:return unavailable("mismatched_exact_completed_close")
    stamp=next(iter(clocks));clock=datetime.fromisoformat(stamp)
    if clock.utcoffset() is None:return unavailable("invalid_completed_close_clock")
    local=clock.astimezone(IST)
    expected=(local.date()-date(1970,1,1)).days*1440+local.hour*60+local.minute-1
    if expected!=minute or local.second or local.microsecond or clock>=expiry_cutoff:return unavailable("exact_preexpiry_completed_close_unavailable")
    years=(expiry_cutoff-clock).total_seconds()/(365*86400)
    try:model=lognormal_scenario(anchor,rate,iv,years)
    except (ValueError,OverflowError):return unavailable("assumed_model_horizon_or_parameters_unavailable")
    return dict(base,state="assumed_terminal_price_scenario",reason=None,
        anchor_minute=minute,anchor_close_time=stamp,anchor_spot=str(anchor),expiry_cutoff=expiry_cutoff.isoformat(),
        years_to_expiry=str(years),common_retained_minutes=len(common),spot_retained_row_sha256=canonical(list(spot[minute]))[1],
        spot_calendar_sha256=spot_cal["evidence_digest"],expiry_calendar_sha256=expiry_cal["evidence_digest"],
        exact_selected_option_rows=proof,source_batch_sha256=sorted(set(p["source_batch_sha256"] for p in proof)),
        **model)
