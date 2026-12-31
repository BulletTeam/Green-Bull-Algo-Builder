"""Independent saved entry gate evidence, never strategy-run eligibility.

Exact selected expiry dates support deterministic maximum DTE/expiry-day
exclusions. Gap evidence reuses Builder's exact boundary calculation on
complete retained spot sessions. Relative expiry catalog, base DTE selection,
IVP chronology, contract availability and execution/risk gates remain unknown.
"""
from datetime import date,timedelta
from gb_backend.ai.research_evidence import canonical

EPOCH=date(1970,1,1)


def grouped_spot(rows):
    grouped={}
    previous=None
    for row in rows:
        m=row["minute"]
        if type(m) is not int or previous is not None and m<=previous:
            raise ValueError("invalid ordered spot eligibility minutes")
        grouped.setdefault(EPOCH+timedelta(days=m//1440),[]).append(row)
        previous=m
    return grouped


def gap_evidence(engine,general,grouped,day,*,source,prior_day=None):
    limit=general["gap_max"]
    common=dict(max_abs_gap_pct=str(limit),source=source)
    if not limit:return dict(common,state="not_requested")
    # Default session-local and associated premium spot data cannot prove a
    # gap over an absent calendar date. Explicit retained spot context may
    # pass the exact previous complete day after reviewed closed dates only.
    prior=prior_day if prior_day is not None else day-timedelta(days=1)
    if prior>=day:raise ValueError("invalid earlier gap session")
    from .setup_scan import complete_data
    from .setup_context import combined_data
    prev=grouped.get(prior,[]);current=grouped.get(day,[])
    left=complete_data(engine,prev,prior);right=complete_data(engine,current,day)
    if left is None or right is None:
        return dict(common,state="unknown",reason="exact_adjacent_retained_spot_sessions_unavailable")
    d=combined_data(engine,[left,right])
    value=engine.observed_session_gap(d,(day-EPOCH).days)
    if value is None:return dict(common,state="unknown",reason="exact_session_boundary_unavailable")
    return dict(common,state="known_rejection" if abs(value)>limit else "known_filter_pass",
        observed_gap_pct=str(value),prior_day=prior.isoformat(),day=day.isoformat(),
        prior_close=str(prev[-1]["close"]),open=str(current[0]["open"]),
        prior_observation_sha256=canonical(prev)[1],observation_sha256=canonical(current)[1],
        method="builder_observed_session_gap")


def gate_evidence(case,general,day,gap):
    if not case["on"]:return dict(state="case_disabled",known_filter_rejection=False)
    legs=[]
    for i,leg in enumerate(case["legs"]):
        base=dict(leg_index=i,option_type=leg["opt"],expiry_role=leg["exp"],strike_mode=leg["strike"]["mode"])
        if leg["exp"]!="selected":
            legs.append(dict(base,state="unknown",reason="relative_expiry_catalog_unverified"))
            continue
        expiry=date.fromisoformat(leg["expiry_date"])
        dte=(expiry-day).days
        reason=("selected_expiry_before_day" if dte<0 else "selected_expiry_above_saved_max_dte" if dte>general["max_dte"]
                else "saved_skip_expiry_day" if dte==0 and general.get("skip_expiry_day") else None)
        legs.append(dict(base,state="known_rejection" if reason else "known_date_filters_pass",
            expiry=expiry.isoformat(),dte_calendar_days=dte,max_dte=general["max_dte"],
            skip_expiry_day=bool(general.get("skip_expiry_day")),reason=reason,
            base_expiry_binding_verified=False,contract_coverage_verified=False))
    rejected=gap["state"]=="known_rejection" or any(leg["state"]=="known_rejection" for leg in legs)
    need_iv=general["ivp_min"]>0 or general["ivp_max"]<100
    return dict(state="known_filter_rejection" if rejected else "full_eligibility_unknown",
        known_filter_rejection=rejected,selected_expiry_date_filters=legs,spot_gap_filter=gap,
        iv_percentile_filter=dict(state="unknown" if need_iv else "not_requested",min=str(general["ivp_min"]),max=str(general["ivp_max"]),
            reason="canonical_prior_iv_history_unavailable" if need_iv else None),
        base_expiry_selection=dict(state="unknown",min_dte=general["min_dte"],max_dte=general["max_dte"],
                                  reason="exact_complete_base_expiry_catalog_unverified"),
        full_setup_verified=False,execution_eligible=False)


def attach_gate_evidence(daily,cases,general,day,gap):
    by_index={idx:case for idx,case,_ in cases}
    for result in daily:
        result["eligibility"]=gate_evidence(by_index[result["case_index"]],general,day,gap)
