"""Finite-strike option-price curvature from authorized retained completed closes.

This is an observation diagnostic under explicit European zero-dividend
assumptions, not a complete or calibrated terminal probability distribution.
No extrapolated tails, smoothing, quote fabrication or execution authority.
"""
from datetime import date,datetime
from zoneinfo import ZoneInfo
from decimal import Decimal as D, localcontext
import re

_HASH=re.compile(r"[a-f0-9]{64}")
_EDGES=[D(x) for x in ("-5","-2","-1","0","1","2","5")]


def _fmt(x):
    return format(x,".8f")


def _close(row):
    p=D(str(row[4]))
    if not p.is_finite() or not 0<p<D("1e12"):raise ValueError("invalid observed spot close")
    return p


def empirical_minute_returns(spot):
    """Empirical same-session consecutive minute returns, no gap bridging."""
    keys=sorted(spot);counts=[0]*8;sample_count=0;gap_pairs=0
    with localcontext() as ctx:
        ctx.prec=40
        for a,b in zip(keys,keys[1:]):
            if b-a!=1:
                gap_pairs+=1;continue
            r=100*(_close(spot[b])/_close(spot[a])-1)
            counts[sum(r>=e for e in _EDGES)]+=1;sample_count+=1
        bins=[dict(lower=str(_EDGES[i-1]) if i else None,
                   upper=str(_EDGES[i]) if i<len(_EDGES) else None,count=n,
                   frequency_pct=_fmt(100*D(n)/sample_count) if sample_count else None)
              for i,n in enumerate(counts)]
    return dict(samples=sample_count,gap_pairs_skipped=gap_pairs,bins=bins,
                measure="completed_one_minute_simple_return_pct",
                calibrated=False,method="Historical empirical frequencies from observed consecutive spot minute closes only; not a terminal expiry distribution.")


def _diagnostic_side(selected,spot,rate,expiry_cutoff,source_lookup,batches):
    keys=[set(p["minute"] for p in row["points"]) for row in selected]
    union=set.union(*keys);common=set.intersection(*keys)&set(spot)
    base=dict(side=selected[0]["contract"]["option_type"],
              selected_contracts=[row["contract"]["symbol"] for row in selected],
              selected_strikes=[row["contract"]["strike"] for row in selected],
              option_observed_minutes=len(union),exact_common_spot_minutes=len(common),
              unmatched_option_minutes=len(union-common),
              latest_option_minute=max(union) if union else None,
              latest_common_minute=max(common) if common else None)
    def unavailable(reason,**fields):
        return dict(base,state="unavailable",reason=reason,points=[],**fields)
    if not common:return unavailable("no_exact_common_option_and_spot_minute")
    minute=max(common)
    matched=[next(p for p in row["points"] if p["minute"]==minute) for row in selected]
    clocks={p["close_time"] for p in matched}
    if len(clocks)!=1:return unavailable("mismatched_completed_close_timestamps")
    stamp=next(iter(clocks));clock=datetime.fromisoformat(stamp)
    if clock.utcoffset() is None or expiry_cutoff.utcoffset() is None or clock>=expiry_cutoff:
        return unavailable("expiry_or_close_clock_unavailable")
    local=clock.astimezone(ZoneInfo("Asia/Kolkata"))
    closed_minute=(local.date()-date(1970,1,1)).days*1440+local.hour*60+local.minute-1
    if local.second or local.microsecond or closed_minute!=minute:
        return unavailable("completed_close_timestamp_not_exact_minute")
    S=_close(spot[minute])
    if any(p["spot_close"] is None or D(str(p["spot_close"]))!=S for p in matched):
        return unavailable("matched_spot_identity_mismatch")
    ks=[D(str(row["contract"]["strike"])) for row in selected]
    premiums=[D(str(p["observed_close"])) for p in matched]
    if any(not p.is_finite() or p<0 or p>=D("1e12") for p in premiums):
        return unavailable("invalid_observed_premium")
    if any(not k.is_finite() or k<=0 for k in ks) or any(a>=b for a,b in zip(ks,ks[1:])):
        return unavailable("invalid_strike_grid")
    # Exact retained option rows, rather than merely an aggregate batch list.
    from .research_evidence import canonical
    source_rows=[]
    for row,premium in zip(selected,premiums):
        sid=row["contract"]["series_id"];source=source_lookup.get(sid)
        if not source or source["contract"]!=row["contract"]:
            return unavailable("exact_retained_row_provenance_unavailable")
        sample=source["sample"]
        raw=next((x for x in sample["rows"] if x[0]==minute),None)
        proof=sample.get("source_evidence",{}).get(str(minute))
        if (raw is None or D(str(raw[4]))!=premium or not isinstance(proof,dict)
                or set(proof)!={"batch_digest","observed_at","revision_epoch"}
                or proof["batch_digest"] not in batches or proof["observed_at"] is not None
                or type(proof["revision_epoch"]) is not int or proof["revision_epoch"]!=0):
            return unavailable("exact_retained_row_provenance_unavailable")
        source_rows.append(dict(series_id=sid,metadata_sha256=row["contract"]["metadata_digest"],
                                minute=minute,observed_close=str(premium),source_batch_sha256=proof["batch_digest"],
                                source_acquired_at=None,retained_row_sha256=canonical(list(raw))[1]))

    with localcontext() as ctx:
        ctx.prec=40
        tau=D(str((expiry_cutoff-clock).total_seconds()))/D(365*86400)
        discount=(-rate/100*tau).exp()
        side=base["side"];call=side=="CE"
        if any(not max(D(0),S-k*discount if call else k*discount-S)<=p<=(S if call else k*discount)
               for k,p in zip(ks,premiums)):
            return unavailable("premium_outside_european_price_bounds",close_time=stamp)
        slopes=[(b-a)/(kb-ka) for a,b,ka,kb in zip(premiums,premiums[1:],ks,ks[1:])]
        if any(not (-discount<=s<=0 if call else 0<=s<=discount) for s in slopes):
            return unavailable("strike_price_monotonicity_or_vertical_spread_bound_failed",close_time=stamp)
        if any(a>b for a,b in zip(slopes,slopes[1:])):
            return unavailable("strike_price_convexity_failed",close_time=stamp)
        points=[]
        for j,(left,right) in enumerate(zip(slopes,slopes[1:])):
            # Divided differences support unequal strikes. Slope difference
            # / discount is a triangular-weighted local diagnostic, not an
            # observed probability mass over an exact disjoint bin.
            curvature=2*(right-left)/(ks[j+2]-ks[j])
            points.append(dict(left_strike=str(ks[j]),strike=str(ks[j+1]),right_strike=str(ks[j+2]),
                               left_premium=str(premiums[j]),premium=str(premiums[j+1]),right_premium=str(premiums[j+2]),
                               left_slope=_fmt(left),right_slope=_fmt(right),
                               discounted_curvature_per_inr=_fmt(curvature),
                               implied_local_density_per_inr=_fmt(curvature/discount),
                               triangular_weighted_mass_diagnostic=_fmt((right-left)/discount)))
        return dict(base,state="finite_strike_diagnostic",reason=None,close_time=stamp,
                    observed_spot=str(S),discount_factor=_fmt(discount),points=points,
                    terminal_mass_normalized=False,unobserved_tails=None,
                    exact_option_rows=source_rows,spot_retained_row_sha256=canonical(list(spot[minute]))[1])


def retained_probability_evidence(bundle,series,spot,rate,expiry_cutoff):
    """Only exact central retained option identities, never model or live premiums."""
    if not (bundle.get("archive_session") is True and bundle.get("source")=="central_upstox_option_archive"
            and bundle.get("contract_source")=="upstox_option"):
        raise ValueError("central retained option scope required")
    empirical=empirical_minute_returns(spot)
    digests=bundle.get("batch_digests")
    if not isinstance(digests,list) or any(not isinstance(x,str) or not _HASH.fullmatch(x) for x in digests):
        raise ValueError("invalid retained batch evidence")
    base=dict(underlying=bundle["underlying"],day=bundle["day"],expiry=bundle["expiry"],
              source=bundle["source"],spot_source=bundle["spot_source"],central_read_at=bundle["read_at"],
              batch_digests=list(digests),source_acquisition_available=False,
              simultaneous_executable_quotes=False,empirical=empirical,rate_pct=str(rate),
              live=False,execution_eligible=False,terminal_distribution_complete=False,
              tail_probability=None,method="Same completed minute closes for exact retained strikes and spot; European zero-dividend bounds, strike monotonicity, vertical-spread bounds and convexity; discounted finite-difference curvature only. Empirical minute returns and finite-strike expiry diagnostic measure different quantities. No smoothing, extrapolation, full normalization or forecast.")
    if not digests:
        return dict(base,state="unavailable",reason="no_retained_batch_provenance",sides=[])
    if (bundle.get("expiry_calendar") or {}).get("status")!="open" or bundle["spot"]["calendar"].get("status")!="open":
        return dict(base,state="unavailable",reason="reviewed_expiry_or_spot_calendar_unavailable",sides=[])
    groups={"CE":[],"PE":[]};seen=set()
    for row in series:
        c=row["contract"]
        if (not isinstance(c.get("series_id"),str) or not _HASH.fullmatch(c["series_id"])
                or c.get("symbol")!=c["series_id"] or not isinstance(c.get("metadata_digest"),str)
                or not _HASH.fullmatch(c["metadata_digest"]) or c.get("expiry")!=bundle["expiry"]
                or c.get("option_type") not in groups or c["series_id"] in seen):
            return dict(base,state="unavailable",reason="exact_archived_contract_provenance_unavailable",sides=[])
        seen.add(c["series_id"])
        groups[c["option_type"]].append(row)
    source_lookup={item["contract"]["series_id"]:item for item in bundle["items"]}
    sides=[]
    for side,rows in groups.items():
        if len(rows)<3:continue
        if any((row.get("calendar") or {}).get("status")!="open" for row in rows):
            sides.append(dict(side=side,state="unavailable",reason="reviewed_contract_calendar_unavailable",points=[]))
            continue
        ordered=sorted(rows,key=lambda row:D(str(row["contract"]["strike"])))
        sides.append(_diagnostic_side(ordered,spot,rate,expiry_cutoff,source_lookup,set(digests)))
    available=any(r["state"]=="finite_strike_diagnostic" for r in sides)
    return dict(base,state="finite_strike_diagnostic" if available else "unavailable",
                reason=None if available else "select_three_or_more_same_side_strikes_or_review_bounds",sides=sides)
