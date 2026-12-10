"""Quality and OI summaries over selected archived observations, never signals."""
from collections import Counter
from decimal import Decimal,localcontext
from datetime import datetime
from zoneinfo import ZoneInfo

from .market_inspector import minute_ranges,empty_calendar
from .reference_plans import checked_day
from gap_recovery import compare_grid
from gb_backend.ai.derivative_research import consecutive_oi_delta

IST=ZoneInfo("Asia/Kolkata")


def actual_count(row,field):
    if row[field] is None or row[field+"_zero_ambiguous"]:return None
    return int(row[field])


def dec(v):
    return Decimal(v) if v is not None else None


def fmt(v):
    return format(v,".8f") if v is not None else None


def _quantity(rows,field):
    known=[actual_count(r,field) for r in rows]
    values=[v for v in known if v is not None]
    return dict(known_observations=len(values),unknown_observations=len(rows)-len(values),
                ambiguous_zero_observations=sum(r[field+"_zero_ambiguous"] for r in rows),
                known_zero_observations=sum(v==0 for v in values),
                first_observation=str(known[0]) if known and known[0] is not None else None,
                last_observation=str(known[-1]) if known and known[-1] is not None else None,
                observed_known_sum=str(sum(values)) if field=="volume" and values else None,
                all_observed_sum=str(sum(values)) if field=="volume" and known and len(values)==len(known) else None)


def comparable_oi(identity):
    # A provider-security series retains one source security ID, not a
    # certified exchange contract. No rolling/proxy series can be treated as
    # same-contract OI, even if consecutive observed strikes happen to match.
    return (identity["identity_kind"] in ("expired_option","provider_security")
            and identity["instrument_kind"].startswith(("OPT","FUT")))


def oi_changes(identity,rows):
    interval=identity["interval_minutes"]
    if not comparable_oi(identity) or not interval:
        return dict(state="identity_or_interval_unavailable",pairs=0,missing_pairs=0,
                    increases=None,decreases=None,unchanged=None,net_change_units=None,
                    change_coverage_verified=False,comparison_basis=None,contract_certified=False,events=[])
    basis="archived_option_contract" if identity["identity_kind"]=="expired_option" else "same_provider_security_id"
    changes=[];missing=0
    for left,right in zip(rows,rows[1:]):
        a,b=actual_count(left,"oi"),actual_count(right,"oi")
        delta=consecutive_oi_delta(left["ts"],right["ts"],a,b,interval*60,
                                  comparable=left["trade_day"]==right["trade_day"])
        if delta is None:
            missing+=1;continue
        changes.append(dict(from_ts=left["ts"],to_ts=right["ts"],before=str(a),after=str(b),delta=str(delta)))
    deltas=[int(r["delta"]) for r in changes]
    return dict(state="observed_contiguous_pairs" if changes else "insufficient_comparable_observations",
                pairs=len(changes),missing_pairs=missing,increases=sum(v>0 for v in deltas),
                decreases=sum(v<0 for v in deltas),unchanged=sum(v==0 for v in deltas),
                net_change_units=str(sum(deltas)) if deltas else None,
                change_coverage_verified=False,comparison_basis=basis,contract_certified=False,events=changes)


def _grid(identity,day,rows,calendar):
    segment=identity["segment"]
    if segment not in ("NSE_FNO","BSE_FNO","NSE_EQ","BSE_EQ"):
        return dict(state="segment_mapping_unavailable",calendar=None,expected_minutes=None,
                    observed_grid_minutes=None,missing_ranges=None,extra_ranges=None)
    cal=calendar.get((segment,day),empty_calendar(segment,day))
    if identity["interval_minutes"]!=1:
        return dict(state="one_minute_grid_only",calendar=cal,expected_minutes=None,
                    observed_grid_minutes=None,missing_ranges=None,extra_ranges=None)
    if cal["status"]=="unknown":
        return dict(state="calendar_unknown",calendar=cal,expected_minutes=None,
                    observed_grid_minutes=None,missing_ranges=None,extra_ranges=None)
    observed=set()
    for r in rows:
        local=datetime.fromtimestamp(r["ts"],IST)
        observed.add(local.hour*60+local.minute)
    grid=compare_grid(cal["spans"],observed)
    expected=grid["expected"];missing=grid["missing"];extra=grid["extra"]
    state=("closed_with_observations" if extra else "closed") if cal["status"]=="closed" else (
        "nominal_grid_difference" if missing or extra else "nominal_grid_observed")
    return dict(state=state,calendar=cal,expected_minutes=len(expected),observed_grid_minutes=len(expected&observed),
                missing_ranges=minute_ranges(missing),extra_ranges=minute_ranges(extra))


def _prices(rows):
    valid=[r for r in rows if all(r[k] is not None for k in ("open","high","low","close"))]
    unknown=len(rows)-len(valid)
    if not valid:return dict(open=None,high=None,low=None,close=None,observations=0,unknown_observations=unknown)
    return dict(open=valid[0]["open"],high=fmt(max(dec(r["high"]) for r in valid)),
                low=fmt(min(dec(r["low"]) for r in valid)),close=valid[-1]["close"],
                observations=len(valid),unknown_observations=unknown)


def summarize_day(identity,day,rows,calendar):
    if checked_day(day)!=day:raise ValueError("invalid archive day")
    if any(r["trade_day"]!=day for r in rows):raise ValueError("cross-day observation")
    for row in rows:
        try:
            ts=row["ts"]
            if type(ts) is not int or ts<0 or datetime.fromtimestamp(ts,IST).date().isoformat()!=day:
                raise ValueError("observation timestamp does not match trade day")
        except (OSError,OverflowError):
            raise ValueError("observation timestamp outside archive day bounds") from None
    if any(a["ts"]>=b["ts"] for a,b in zip(rows,rows[1:])):raise ValueError("unordered observed timestamps")
    with localcontext() as ctx:
        ctx.prec=48
        strikes=sorted({dec(r["observed_strike"]) for r in rows if r["observed_strike"] is not None})
        # Preserve raw source IV units; no assumed percent/fraction conversion.
        ivs=[dec(r["iv"]) for r in rows if r["iv"] is not None]
        spots=[dec(r["spot"]) for r in rows if r["spot"] is not None]
        return dict(day=day,observations=len(rows),first_ts=rows[0]["ts"] if rows else None,
                    last_ts=rows[-1]["ts"] if rows else None,prices=_prices(rows),
                    volume=_quantity(rows,"volume"),oi=_quantity(rows,"oi"),
                    oi_changes=oi_changes(identity,rows),
                    grid=_grid(identity,day,rows,calendar),
                    observed_strikes=[fmt(v) for v in strikes],
                    iv_raw_min=fmt(min(ivs)) if ivs else None,iv_raw_max=fmt(max(ivs)) if ivs else None,
                    spot_min=fmt(min(spots)) if spots else None,spot_max=fmt(max(spots)) if spots else None,
                    complete=False)


def summarize(identity,dates,rows,calendar):
    if not isinstance(dates,(list,tuple)) or len(dates)>366:
        raise ValueError("invalid bounded quality date scope")
    if any(checked_day(day)!=day for day in dates) or any(a>=b for a,b in zip(dates,dates[1:])):
        raise ValueError("quality date scope must contain unique ascending dates")
    selected=set(dates)
    groups={}
    for r in rows:
        if r["trade_day"] not in selected:raise ValueError("observation outside requested quality date scope")
        groups.setdefault(r["trade_day"],[]).append(r)
    daily=[summarize_day(identity,day,groups.get(day,[]),calendar) for day in dates]
    return dict(days=daily,observed_days=sum(bool(d["observations"]) for d in daily),
                observations=len(rows),
                grid_states=dict(sorted(Counter(d["grid"]["state"] for d in daily).items())),
                known_volume_observations=sum(d["volume"]["known_observations"] for d in daily),
                known_oi_observations=sum(d["oi"]["known_observations"] for d in daily),
                same_source_oi_pairs=sum(d["oi_changes"]["pairs"] for d in daily),
                coverage_verified=False,provider_certified=False,execution_eligible=False,
                note="Observed bars only; nominal session grid differences do not establish contract inception, trading activity or missing provider data.")
