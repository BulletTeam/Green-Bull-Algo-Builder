"""Historical entry-condition research on one exact saved Dhan equity/future binding."""
from datetime import datetime,timedelta,date
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.scan_receipts import seal_page
from .mapped_session import validate_binding,session_row_state,session_view,IST
from .setup_scan import engine_module,case_metadata,signal_evidence
from .setup_sources import source_plan,session_sources,ORB
from .setup_eligibility import attach_gate_evidence


def evaluate_mapped(saved,archive,start,end,*,engine=None):
    engine=engine or engine_module()
    if not 0<=(end-start).days<7 or saved["instrument"]!="MAPPED":raise ValueError("invalid mapped research scope")
    raw=saved["settings"];binding=raw["general"]["mapped_series"];validate_binding(binding)
    if binding!=archive["binding"]:raise ValueError("mapped saved revision binding mismatch")
    if binding["instrument"] not in ("EQUITY","FUTIDX","FUTSTK"):raise ValueError("mapped research supports exact equity/future only")
    from gb_backend.database.reference_plans import digest
    expected=dict(series_id=digest(["dhan",binding["series_id"]]),first=start.isoformat(),last=end.isoformat(),as_of=None)
    if archive["scope"]!=expected:raise ValueError("mapped archive scope differs")
    interval=binding["interval"]
    settings=engine.norm_settings(raw,mapped_binding=binding,source_interval=interval);g=settings["general"]
    if g["chart"]!="spot" or g.get("secondary_index") is not None:raise ValueError("mapped price research requires single series spot-chart setting")
    if not settings["cases"] or len(settings["cases"])>32 or sum(len(c["entry"]) for c in settings["cases"])>128 or any(len(c["entry"])>16 for c in settings["cases"]):
        raise ValueError("mapped setup research condition budget exceeded")
    tf=g["tf"]
    if type(tf) is not int or not interval<=tf<=75 or tf%interval or 375%tf:raise ValueError("mapped setup requires exact complete chart buckets")
    for key in ("from","to"):
        value=g[key]
        if value and (not isinstance(value,str) or date.fromisoformat(value).isoformat()!=value):raise ValueError("invalid saved date scope")
    params,available=source_plan(engine,settings)
    if params["orb"]["mins"]%interval:available=available-ORB
    cases,definitions=case_metadata(settings,available)
    identity=archive["identity"]
    if identity is not None:
        from gb_backend.database.derivative_identity import verify_identity
        verify_identity(identity)
        if (identity["series_id"]!=expected["series_id"] or identity["archive"]!="dhan" or identity["source_key"]!=binding["series_id"] or
            identity["identity_kind"]!="provider_security" or identity["instrument_kind"]!=binding["instrument"] or identity["segment"]!=binding["segment"] or
            identity["interval_minutes"]!=interval or identity["metadata"]["endpoint"]!="intraday" or identity["metadata"]["security_id"]!=binding["security_id"]):
            raise ValueError("mapped retained identity differs from binding")
    if identity is None and archive["rows"]:raise ValueError("mapped observations without retained identity")
    grouped={};previous=None
    for row in archive["rows"]:
        stamp=row["ts"]
        if type(stamp) is not int or previous is not None and stamp<=previous:raise ValueError("invalid mapped source order")
        when=datetime.fromtimestamp(stamp,IST);day=when.date()
        if not start<=day<=end or row["trade_day"]!=day.isoformat() or when.second or when.microsecond:
            raise ValueError("invalid mapped source minute")
        grouped.setdefault(day,[]).append(row);previous=stamp
    days=[]
    for i in range((end-start).days+1):
        day=start+timedelta(days=i);label=day.isoformat();raw_rows=grouped.get(day,[])
        review=archive["calendar"][label]
        if review["trade_day"]!=label or review["segment"]!=binding["segment"]:raise ValueError("mapped reviewed calendar identity mismatch")
        if identity is None:state="exact_mapped_archive_unavailable"
        elif review["status"]=="closed" and not raw_rows:state="reviewed_closed"
        elif review["status"]!="open" or review["spans"]!=[[555,930]]:state="reviewed_regular_session_unavailable"
        else:
            rows=[]
            for row in raw_rows:
                # Exact source count strings; never round a bigint before the
                # canonical mapped session volume precision guard.
                v=None if row["volume_zero_ambiguous"] or row["volume"] is None else int(row["volume"])
                prices=[float(row[k]) if row[k] is not None else None for k in ("open","high","low","close")]
                rows.append((row["ts"],*prices,v))
            opening=int(datetime.fromisoformat(label+"T09:15:00+05:30").timestamp())
            state=session_row_state(rows,opening,interval)
        sources,bars={},None
        if not state:
            data=session_view(engine,rows,interval)
            sources,bars=session_sources(engine,data,tf,params,available)
        daily=[]
        for idx,case,reason in cases:
            outside=(g["from"] and label<g["from"]) or (g["to"] and label>g["to"]) or day.weekday() not in g["dows"]
            base=dict(case_index=idx,full_setup_state="unknown_contract_and_execution_evidence")
            if reason or outside or state or bars is None:
                daily.append(dict(base,state=reason or ("outside_saved_date_or_weekday_scope" if outside else state),
                    matches=0,unknown_bars=None,window_bars=None,samples=[],samples_truncated=False))
            else:
                evidence=signal_evidence(engine,case,g,sources,bars,day,source_interval=interval)
                close_by_ts={row["ts"]+interval*60:row for row in raw_rows}
                for sample in evidence["samples"]:
                    source_row=close_by_ts[int(datetime.fromisoformat(sample["closed_at"]).timestamp())]
                    sample["retained_mapped_close"]=dict(series_id=identity["series_id"],source_key=identity["source_key"],
                        close=source_row["close"],batch_digest=source_row["batch_digest"],source_acquired_at=source_row["observed_at"])
                daily.append(dict(base,**evidence))
        gap=dict(state="unknown" if g["gap_max"] else "not_requested",max_abs_gap_pct=str(g["gap_max"]),
                 source="dhan_intraday",reason="separate_underlying_spot_gap_unverified")
        attach_gate_evidence(daily,cases,g,day,gap)
        days.append(dict(day=label,minute_count=len(raw_rows) if interval==1 else None,source_candle_count=len(raw_rows),nominal_grid_complete=not state,
            calendar_status=review["status"],calendar_evidence_sha256=review["evidence_digest"],calendar_batch_sha256=review["batch_digest"],
            observation_sha256=canonical(raw_rows)[1],cases=daily))
    return seal_page(dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],instrument="MAPPED",
        source="dhan_intraday",scope="mapped_saved_entry_conditions",mapped_binding=binding,mapped_identity=identity,
        mapped_dataset_sha256=canonical(archive)[1],method="builder_exact_mapped_retained_conditions_v1",start=start.isoformat(),
        end=end.isoformat(),timeframe_minutes=tf,source_interval_minutes=interval,days=days,cases=definitions,
        supported_sources=sorted(available),contract_mapping_verified=False,calendar_verified=False,provider_verified=False,
        acquisition_cutoff_verified=False,live=False,execution_eligible=False,
        limitations=["Owner-only central retained Dhan exact saved provider security identity; no alternate symbol, local archive, rolling series or provider request.",
            "Reviewed regular session with every exact source candle required; incomplete/absent/unknown calendar is unavailable, never filled.",
            "Latest retained source revision per observation; acquisition timestamps shown where present, not point-in-time certification.",
            "Canonical session-local entry condition occurrences only; cross-session/recursive sources, underlying spot gap, relative/complete expiry, risk and execution eligibility remain unknown."]))
