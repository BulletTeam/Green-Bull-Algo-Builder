"""Explicit finite-seed canonical Builder spot setup research.

Only a complete retained chronological nominal prefix is evaluated. A missing
or partial prior day blocks subsequent context unless a reviewed closed day
is explicitly known. No unbounded warmup, premium substitution, execution,
acquisition-cutoff or exchange/provider certification.
"""
from datetime import date,timedelta
import math
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.scan_receipts import seal_page
from .setup_scan import (EPOCH,MAX_DAYS,normalized,engine_module,complete_data,
                          case_metadata,signal_evidence)
from .setup_sources import source_plan,price_params,integer,session_sources,MA

MAX_CONTEXT_DAYS=30
PRIOR_LEVELS=frozenset(("pdh","pdl","pdc","gap","pivp","r1","r2","r3","s1","s2","s3","cprt","cprb","cprw"))


def context_window(value,start,end,today):
    if not isinstance(value,str):raise ValueError("explicit context start required")
    first=date.fromisoformat(value)
    if first.isoformat()!=value or first>start or end>=today or not 0<=(end-first).days<MAX_CONTEXT_DAYS:
        raise ValueError("context requires one to thirty closed calendar days through evaluation end")
    return first


def context_plan(engine,settings):
    params,base=source_plan(engine,settings);available=set(base)|set(PRIOR_LEVELS)
    tf=settings["general"]["tf"];saved=settings["ind"]
    def tf_ok(p):
        if not isinstance(p,dict) or type(p.get("tf")) is not int:return False
        v=p["tf"]
        return v in (0,tf) or (tf<v<=375 and v%tf==0 and 375%v==0)
    def len_ok(p):return tf_ok(p) and integer(p.get("len"),1,375)
    def add(key,fields,names):
        params[key]={k:saved[key][k] for k in fields};available.update(names)
    for key in MA:
        p=saved[key]
        if price_params(p,tf) and p.get("type") in ("ema","rma","sma","wma","hma"):
            add(key,("type","len","tf","src"),(key,))
    p=saved["rsi"]
    if price_params(p,tf):add("rsi",("len","tf","src"),("rsi",))
    p=saved["adx"]
    if len_ok(p) and integer(p.get("smooth"),1,375):add("adx",("len","smooth","tf"),("adx","dip","dim"))
    p=saved["atr"]
    if len_ok(p):add("atr",("len","tf"),("atr","bodyatr"))
    for key in ("st1","st2"):
        p=saved[key]
        if len_ok(p) and type(p.get("mult")) in (int,float) and math.isfinite(p["mult"]) and 0<p["mult"]<=20:
            add(key,("len","tf","mult"),(key,key+"dir"))
    p=saved["macd"]
    if tf_ok(p) and all(integer(p.get(k),1,375) for k in ("fast","slow","sig")):
        add("macd",("fast","slow","sig","tf"),("macd_l","macd_s","macd_h"))
    return params,frozenset(available)


def combined_data(engine,sessions):
    if not sessions:return None
    np=engine.np;data=engine.Data()
    for key in ("t","o","h","l","c","v","day","mod","du","dO","dH","dL","dC"):
        setattr(data,key,np.concatenate([getattr(x,key) for x in sessions]))
    data._bars={};data._cache={};data.opt={};data.expiries=[];data.base=1
    return data


def scan_context(saved,archive,first,start,end,*,engine=None,spot_source="legacy_gb_spot",premium_contract=None):
    if spot_source not in ("legacy_gb_spot","upstox_spot"):raise ValueError("invalid exact setup spot source")
    engine=engine or engine_module();settings=normalized(engine,saved["settings"]);general=settings["general"]
    premium=premium_contract is not None
    if (general["chart"]=="prem")!=premium:raise ValueError("retained context requires a saved spot-chart revision or exact premium contract")
    if general.get("secondary_index") is not None:raise ValueError("retained context requires a single saved spot index")
    if not first<=start<=end or not 0<=(end-first).days<MAX_CONTEXT_DAYS or not 0<=(end-start).days<MAX_DAYS:
        raise ValueError("invalid retained setup context")
    if sum(len(c["entry"]) for c in settings["cases"])>128 or any(len(c["entry"])>16 for c in settings["cases"]) or not settings["cases"]:
        raise ValueError("setup research condition budget exceeded")
    tf=general["tf"]
    if type(tf) is not int or not 1<=tf<=75 or 375%tf:raise ValueError("setup research requires an exact complete-session timeframe divisor")
    for key in ("from","to"):
        value=general[key]
        if value and (not isinstance(value,str) or date.fromisoformat(value).isoformat()!=value):raise ValueError("invalid saved date scope")
    if archive["scope"]!=dict(instrument=saved["instrument"],first=first.isoformat(),last=end.isoformat(),source=spot_source):
        raise ValueError("retained setup archive scope mismatch")
    grouped={};previous=None
    for row in archive["rows"]:
        m=row["minute"]
        if type(m) is not int or previous is not None and m<=previous:raise ValueError("invalid archived minute sequence")
        d=EPOCH+timedelta(days=m//1440)
        if not first<=d<=end:raise ValueError("wrong retained context minute")
        grouped.setdefault(d,[]).append(row);previous=m
    calendar=archive["calendar"];sessions=[];context=[];blocked=False;seed=None
    for i in range((end-first).days+1):
        d=first+timedelta(days=i);day=d.isoformat();rows=grouped.get(d,[]);review=calendar[day]
        if review["trade_day"]!=day or review["status"] not in ("open","closed","unknown"):raise ValueError("invalid reviewed context day")
        data=complete_data(engine,rows,d);complete=data is not None
        if blocked:state="prior_context_gap"
        elif review["status"]=="closed" and not rows:state="reviewed_closed"
        elif premium and review["status"]=="unknown":state="reviewed_derivative_session_unavailable";blocked=True
        elif review["status"]=="closed" or review["status"]=="open" and review["spans"]!=[[555,930]]:
            state="reviewed_calendar_conflict_or_nonregular_session";blocked=True
        elif not complete:state="missing_or_incomplete_prior_context";blocked=True
        else:
            state="complete_retained_nominal_session"
            seed=seed or day;sessions.append(data)
        context.append(dict(day=day,minute_count=len(rows),nominal_grid_complete=complete,state=state,
            calendar_status=review["status"],calendar_evidence_sha256=review["evidence_digest"],calendar_batch_sha256=review["batch_digest"],
            observation_sha256=canonical(rows)[1],**({"calendar_segment":review["segment"]} if premium else {})))
    params,available=context_plan(engine,settings);cases,definitions=case_metadata(settings,available,contract_data=premium)
    data=combined_data(engine,sessions)
    sources,bars=session_sources(engine,data,tf,params,available) if data is not None else ({},None)
    from .setup_eligibility import gap_evidence,attach_gate_evidence
    previous_complete={}
    prior=None
    for day_evidence in context:
        day=date.fromisoformat(day_evidence["day"])
        if day_evidence["state"]=="complete_retained_nominal_session":
            previous_complete[day]=prior;prior=day
    days=[]
    for x in context:
        d=date.fromisoformat(x["day"])
        if d<start:continue
        daily=[]
        for idx,case,reason in cases:
            outside=((general["from"] and x["day"]<general["from"]) or (general["to"] and x["day"]>general["to"]) or d.weekday() not in general["dows"])
            base=dict(case_index=idx,full_setup_state="unknown_contract_and_execution_evidence")
            if reason or outside or x["state"]!="complete_retained_nominal_session" or bars is None:
                state=reason or ("outside_saved_date_or_weekday_scope" if outside else x["state"])
                daily.append(dict(base,state=state,matches=0,unknown_bars=None,window_bars=None,samples=[],samples_truncated=False))
            else:
                evidence=signal_evidence(engine,case,general,sources,bars,d,premium=premium)
                if premium:
                    close_rows={r["minute"]+1:r for r in grouped[d]}
                    from datetime import datetime
                    samples=[]
                    for sample in evidence["samples"]:
                        when=datetime.fromisoformat(sample["closed_at"])
                        minute=(when.date()-EPOCH).days*1440+when.hour*60+when.minute
                        row=close_rows[minute]
                        samples.append(dict(sample,retained_contract_close=dict(series_id=premium_contract["series_id"],
                            close=row["close"],batch_digest=row["batch_digest"])))
                    evidence["samples"]=samples
                daily.append(dict(base,**evidence))
        # Premium conditions may never derive the spot gap from premium OHLC.
        # The premium wrapper evaluates independently from the associated spot rows.
        gap=gap_evidence(engine,general,{} if premium or d not in previous_complete else grouped,d,source=spot_source,
                         prior_day=None if premium else previous_complete.get(d))
        attach_gate_evidence(daily,cases,general,d,gap)
        days.append(dict(day=x["day"],minute_count=x["minute_count"],nominal_grid_complete=x["nominal_grid_complete"],
            observation_sha256=x["observation_sha256"],context_state=x["state"],cases=daily))
    return seal_page(dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],instrument=saved["instrument"],
        timeframe_minutes=tf,start=start.isoformat(),end=end.isoformat(),source=spot_source,scope="premium_retained_context_entry_conditions" if premium else "spot_retained_context_entry_conditions",
        **({"option_archive":"upstox_option","price_source":"upstox_option","premium_contract":premium_contract} if premium else {}),
        context_start=first.isoformat(),context_seed_day=seed,context_days=context,context_archive_sha256=canonical(archive)[1],
        days=days,cases=definitions,supported_sources=sorted(available),method="builder_retained_complete_prefix_v1",
        contract_mapping_verified=False,calendar_verified=False,provider_verified=False,acquisition_cutoff_verified=False,live=False,execution_eligible=False,
        limitations=["Canonical Builder indicator calculation on explicitly retained finite seed window only, not equivalence to a longer/unbounded history. No inferred prior history.",
        "Only complete nominal sessions; reviewed closed dates may be skipped, unknown missing/partial or conflicting days block subsequent context. Reviewed calendar evidence shown separately." if not premium else
        "Exact reviewed regular derivative session and all 375 option minutes required; unknown calendar, partial/missing or conflicting session blocks subsequent context.",
        "One exact retained premium contract only; no dynamic strike or expiry, no spot substitution, risk eligibility, order or fill evidence." if premium else
        "Saved spot-chart entry conditions only, including supported recursive and prior-session levels; no premium/contract mapping, risk eligibility, order or fill evidence.",
        "Selected expiry date and exact observed spot gap filters are separate evidence; raw matches are unchanged, base expiry/IVP/risk remain unknown.",
        "Missing dependent volume remains unknown; per-session VWAP resets only at observed session boundaries. No historical source acquisition timestamp or point-in-time certification."]))
