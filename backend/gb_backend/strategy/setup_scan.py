"""Read-only saved-strategy entry-condition research on archived minute data.

Never substitutes a daily scan for intraday rules, changes a strategy, infers
a dynamic contract, or treats a condition as an executable setup.
"""
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sys

from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.scan_receipts import seal_page
from .setup_sources import source_plan, session_sources
from .setup_evidence import slot_supported, slot_definition, known_slots, sample_conditions
from .setup_contracts import exact_contracts, leg_evidence, selected_key, selected_keys, attach_sample_closes
from .setup_paired_index import validate_secondary, aligned_secondary, REFERENCE_IDS

EPOCH = date(1970, 1, 1)
MAX_DAYS = 7
MAX_SAMPLES = 10


def date_window(start, end, today):
    if not isinstance(start, str) or not isinstance(end, str):
        raise ValueError("invalid setup research dates")
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    if a.isoformat() != start or b.isoformat() != end or not 0 <= (b-a).days < MAX_DAYS or b >= today:
        raise ValueError("choose one to seven closed calendar days")
    return a, b


def engine_module():
    builder = str(Path(__file__).resolve().parents[3] / "builder")
    if builder not in sys.path:
        sys.path.insert(0, builder)
    import algo_builder as engine
    return engine


def normalized(engine, settings):
    from gb_backend.execution.pg_order_lifecycle import _normalized_review_settings
    result, _ = _normalized_review_settings(engine, settings)
    return result


def case_capability(case, general, available, *, contract_data=False):
    if not case["on"]:
        return "disabled"
    if general["chart"] != "spot":
        if not contract_data:
            return "premium_chart_requires_contract_history"
        if len(case["legs"]) != 1 or selected_key(case["legs"][0]) is None:
            return "premium_chart_requires_single_fixed_selected_contract"
        if case["trigger"] == "time":
            return "premium_time_only_not_supported"
    if case["trigger"] == "time":
        return None
    active = [slot for slot in case["entry"] if slot["on"]]
    if not active:
        return "no_enabled_entry_conditions"
    if any(not slot_supported(slot,available) for slot in active):
        return "condition_source_or_operator_unavailable"
    return None


def complete_data(engine, rows, day):
    """Only complete nominal sessions; archive calendar/provider are unverified."""
    np = engine.np
    minute0 = (day-EPOCH).days * 1440
    if [r["minute"] for r in rows] != list(range(minute0+555, minute0+930)):
        return None
    a = np.asarray([[float(r[k]) for k in ("open","high","low","close")] for r in rows], dtype=float)
    if (not np.isfinite(a).all() or np.any(a <= 0)
            or np.any(a[:,2] > np.minimum(a[:,0],a[:,3]))
            or np.any(a[:,1] < np.maximum(a[:,0],a[:,3]))):
        raise ValueError("invalid archived OHLC")
    data = engine.Data()
    data.t = np.asarray([r["minute"] for r in rows], dtype="int64")
    data.o, data.h, data.l, data.c = (a[:,i].copy() for i in range(4))
    # Only an explicitly missing count is unknown. Never convert corrupt or
    # fractional values to missing data, or round large exact counts in float.
    volumes=[]
    for r in rows:
        raw=r["volume"]
        if raw is None:
            volumes.append(np.nan);continue
        if type(raw) not in (int,str,Decimal) or len(str(raw))>40:
            raise ValueError("invalid archived volume")
        try:v=Decimal(raw)
        except InvalidOperation:raise ValueError("invalid archived volume") from None
        if not v.is_finite() or v<0 or v!=v.to_integral_value() or v>2**63-1:
            raise ValueError("invalid archived volume")
        # Builder math is float64; disclose unavailable volume rather than
        # falsely matching a large count that cannot be represented exactly.
        volumes.append(float(v) if v<=2**53-1 else np.nan)
    data.v=np.asarray(volumes,dtype=float)
    data.day, data.mod = data.t // 1440, data.t % 1440
    data.du = np.unique(data.day)
    data.dO, data.dH, data.dL, data.dC = (np.asarray([v]) for v in (data.o[0],data.h.max(),data.l.min(),data.c[-1]))
    data._bars, data._cache = {}, {}
    data.opt, data.expiries = {}, []
    data.base=1
    return data


def signal_evidence(engine, case, general, sources, bars, day, *, premium=False,source_interval=1):
    np = engine.np
    delay=general["delay"]*source_interval
    conditions = None if case["trigger"] == "time" else engine.eval_cond(sources, case["entry"], bars.n)
    signals = engine.case_entry_signals(general, case, bars, conditions, delay=delay,premium=premium)
    effective = dict(case,trigger="cond") if premium and not (case.get("entry_start") or case.get("entry_end")) else case
    start, end = engine.case_entry_bounds(general, effective)
    window = (bars.e % 1440 >= start) & (bars.e % 1440 <= end)
    window &= bars.e % 1440 + delay < engine.hm(general["sqoff"])
    if case.get("entry_end"):
        window &= bars.e % 1440 + delay <= end
    if conditions is None:
        known=np.ones(bars.n,dtype=bool);values=[]
    else:
        known,values=known_slots(engine,sources,case["entry"],bars.n)
        if general["fresh"]:
            prior=np.r_[True,known[:-1]]
            # Canonical fresh-entry logic resets the previous condition at
            # the first chart bar of each complete retained session.
            prior[np.r_[True,bars.day[1:]!=bars.day[:-1]]]=True
            known=known&prior
    target=bars.day==(day-EPOCH).days
    window &= target
    indices = np.flatnonzero(signals & known & target)
    def label(m):
        return day.isoformat() + "T%02d:%02d:00+05:30" % ((int(m)%1440)//60, int(m)%60)
    samples = [dict(closed_at=label(bars.e[i]), open=str(float(bars.o[i])), high=str(float(bars.h[i])),
                    low=str(float(bars.l[i])), close=str(float(bars.c[i])),
                    condition_state="time_trigger" if conditions is None else "premium_condition_true" if premium else "spot_condition_true",
                    conditions=sample_conditions(engine,sources,values,i,bars.n))
               for i in indices[:MAX_SAMPLES]]
    if "ref_close" in sources:
        for item,i in zip(samples,indices[:MAX_SAMPLES]):
            item["secondary_bar"]={key:(str(float(sources[key][i])) if np.isfinite(sources[key][i]) else None)
                                   for key in sorted(REFERENCE_IDS)}
    return dict(state=("premium_condition_matches" if premium else "spot_condition_matches") if len(indices) else "unknown" if np.any(window & ~known) else ("no_observed_premium_match" if premium else "no_observed_spot_match"),
                matches=int(len(indices)), unknown_bars=int(np.count_nonzero(window & ~known)),
                window_bars=int(np.count_nonzero(window)), samples=samples,
                samples_truncated=len(indices)>MAX_SAMPLES)


def case_metadata(settings,available,*,contract_data=False):
    cases=[];definitions=[]
    for i,case in enumerate(settings["cases"]):
        reason=case_capability(case,settings["general"],available,contract_data=contract_data)
        cases.append((i,case,reason))
        definitions.append(dict(case_index=i,name=str(case["name"])[:100],trigger=case["trigger"],
            enabled=bool(case["on"]),entry_conditions=[slot_definition(slot) for slot in case["entry"]],
            legs=[dict(action=leg["action"],option_type=leg["opt"],role=leg["role"],expiry=leg["exp"],
                       lots=str(leg["lots"]),strike_mode=leg["strike"]["mode"]) for leg in case["legs"]]))
    return cases,definitions


def scan(saved, rows, start, end, *, engine=None, contract_data=None,secondary_data=None,spot_source="legacy_gb_spot"):
    if spot_source not in ("legacy_gb_spot","upstox_spot") or secondary_data is not None and spot_source!="legacy_gb_spot":
        raise ValueError("invalid exact setup spot source")
    engine = engine or engine_module()
    settings = normalized(engine, saved["settings"])
    if not 0<=(end-start).days<MAX_DAYS:raise ValueError("invalid setup scan window")
    if sum(len(c["entry"]) for c in settings["cases"])>128 or any(len(c["entry"])>16 for c in settings["cases"]):
        raise ValueError("setup research condition budget exceeded")
    if not settings["cases"]:raise ValueError("no saved cases")
    general = settings["general"]
    tf = general["tf"]
    if type(tf) is not int or not 1 <= tf <= 75 or 375 % tf:
        raise ValueError("setup research requires an exact complete-session timeframe divisor")
    grouped = {}
    prev = None
    for row in rows:
        minute = row["minute"]
        if type(minute) is not int:raise ValueError("invalid archived minute")
        d = EPOCH + timedelta(days=minute//1440)
        if not start <= d <= end or (prev is not None and minute <= prev):
            raise ValueError("invalid archived minute sequence")
        grouped.setdefault(d, []).append(row)
        prev = minute
    for key in ("from","to"):
        value=general[key]
        if value and (not isinstance(value,str) or date.fromisoformat(value).isoformat()!=value):
            raise ValueError("invalid saved date scope")
    params,available=source_plan(engine,settings)
    paired=validate_secondary(saved,settings,start,end,secondary_data)
    condition_available=available|REFERENCE_IDS if secondary_data is not None else available
    if contract_data is not None and (rows != contract_data["spot"] or contract_data["scope"].get("spot_source","legacy_gb_spot")!=spot_source):
        raise ValueError("setup spot data differs from retained contract snapshot")
    contracts = exact_contracts(saved["instrument"], contract_data,start,end,selected_keys(settings))
    cases,definitions=case_metadata(settings,condition_available,contract_data=contract_data is not None)
    from .setup_eligibility import gap_evidence,attach_gate_evidence
    days = []
    for offset in range((end-start).days+1):
        day = start + timedelta(days=offset)
        observed = grouped.get(day, [])
        data = complete_data(engine, observed, day)
        sources,bars=session_sources(engine,data,tf,params,available) if data is not None else ({},None)
        secondary_evidence={}
        if secondary_data is not None:
            references,secondary_evidence=aligned_secondary(engine,bars,paired.get(day,[]),day)
            sources.update(references)
        daily = []
        for i, case, reason in cases:
            base = dict(case_index=i, full_setup_state="unknown_contract_and_execution_evidence")
            outside = ((general["from"] and day.isoformat() < general["from"]) or
                       (general["to"] and day.isoformat() > general["to"]) or day.weekday() not in general["dows"])
            cbars, csources = bars, sources
            premium = general["chart"] == "prem"
            if contract_data is not None and case["on"]:
                evidence = [leg_evidence(engine,leg,contracts,day) for leg in case["legs"]]
                base["contract_evidence"] = [e for e,_ in evidence]
                if premium and reason is None and not outside:
                    e, cdata = evidence[0]
                    if cdata is None:
                        reason_for_day = e["state"]
                        cbars = None
                    else:
                        csources, cbars = session_sources(engine,cdata,tf,params,available)
                        reason_for_day = None
                else:
                    reason_for_day = None
            else:
                reason_for_day = None
            if reason or reason_for_day or outside or cbars is None:
                state = reason or reason_for_day or ("outside_saved_date_or_weekday_scope" if outside else "missing_or_incomplete_nominal_session")
                daily.append(dict(base,state=state,matches=0,unknown_bars=None,window_bars=None,samples=[],samples_truncated=False))
            else:
                observed_signals=signal_evidence(engine,case,general,csources,cbars,day,premium=premium)
                if contract_data is not None and case["on"]:
                    attach_sample_closes(evidence,observed_signals["samples"])
                daily.append(dict(base,**observed_signals))
        attach_gate_evidence(daily,cases,general,day,gap_evidence(engine,general,grouped,day,source=spot_source))
        days.append(dict(day=day.isoformat(),minute_count=len(observed),nominal_grid_complete=bars is not None,
                         observation_sha256=canonical(observed)[1],cases=daily,
                         **({"secondary_evidence":secondary_evidence} if secondary_data is not None else {})))
    return seal_page(dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                instrument=saved["instrument"],timeframe_minutes=tf,start=start.isoformat(),end=end.isoformat(),
                source=spot_source,scope=("paired_index_entry_condition_research" if secondary_data is not None else
                     "spot_entry_condition_only" if contract_data is None else "saved_entry_condition_research"),cases=definitions,days=days,
                **({} if contract_data is None else {"option_archive":"upstox_option","contract_dataset_sha256":canonical(contract_data)[1]}),
                **({} if secondary_data is None else {"secondary_source":secondary_data["scope"],
                     "secondary_dataset_sha256":canonical(secondary_data)[1],
                     "paired_input_sha256":canonical({"primary_instrument":saved["instrument"],"primary":rows,
                                                        "secondary":secondary_data})[1]}),
                supported_sources=sorted(condition_available),method=("builder_session_local_paired_index_v1" if secondary_data is not None else
                            "builder_session_local_v2" if contract_data is None else "builder_session_local_exact_option_v1"),
                contract_mapping_verified=False,calendar_verified=False,provider_verified=False,
                acquisition_cutoff_verified=False,live=False,execution_eligible=False,
                limitations=["Stored nominal minutes; no historical acquisition cutoff or exchange-session certification.",
                    "Raw OHLC, session-local candle/structure, ORB, finite-window MA/Bollinger/Donchian and observed volume sources only; preceding-session dependencies and recursive indicators remain unknown.",
                    "Missing or non-representable volume counts remain unknown for dependent bars/windows; incomplete cumulative volume invalidates subsequent session VWAP.",
                    "Known selected-expiry maximum DTE/expiry-day and exact observed spot gap filters are reported separately; raw condition matches are unchanged. Base expiry selection, IV percentile, leg mapping, liquidity, position and risk remain unknown.",
                    "Condition occurrences are not complete strategy setups, backtest trades, orders or fill evidence."] +
                    ([] if contract_data is None else ["Exact retained selected-expiry/fixed-strike option evidence only. Premium conditions require one complete single-contract minute session; no dynamic mapping or complete setup authority."]) +
                    ([] if secondary_data is None else ["Pinned secondary index from the same historical spot source snapshot. Every chart bucket requires all its exact minutes; missing buckets are unknown, never filled. Secondary execution/Backtest/Paper/Live not supported."])))
