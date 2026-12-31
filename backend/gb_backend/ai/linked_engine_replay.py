"""Retrospective research engine views from immutable daily observation prefixes.

All calculations use the existing canonical descriptive math. Financial facts
are retained snapshot evidence only; require known publication and acquisition
strictly before the panel observation date. Never claim historical availability
of bars acquired later, full filing history, live state or point-in-time proof.
"""
from datetime import date, datetime
from decimal import Decimal as D, localcontext
from zoneinfo import ZoneInfo
from . import gb_ai_quant, gb_ai_regime, gb_ai_structure
from .instrument_research import summarize
from .research_risk import risk_metrics
from .workspace_research import technical, volume_profile, participation, time_cycles, fuse
from .research_evidence import canonical

IST=ZoneInfo("Asia/Kolkata")
ENGINES={k:k+"_retained_prefix_v1" for k in ("trend_engine","participation_engine","cycle_engine",
                                           "regime_engine","fundamental_engine","research_fusion")}


def _table(name, columns, rows):
    return dict(name=name,columns=columns,rows=rows)


def _fact_inputs(report):
    """Only bounded retained report fields; do not load contemporaneous/latest providers."""
    latest=report.get("financial") or []
    history=(report.get("fundamental_evidence") or {}).get("history") or {}
    if not isinstance(latest,list) or len(latest)>1600 or any(not isinstance(x,dict) for x in latest):
        raise ValueError("invalid retained financial evidence")
    all_rows=list(latest)
    if history:
        columns,rows,absent=history.get("columns"),history.get("rows"),history.get("absent_columns")
        if (not isinstance(columns,list) or len(columns)>32 or any(not isinstance(x,str) for x in columns) or
                len(set(columns))!=len(columns) or not isinstance(rows,list) or len(rows)>1600 or
                not isinstance(absent,dict)):
            raise ValueError("invalid compact financial evidence")
        for i,row in enumerate(rows):
            missing=absent.get(str(i),[])
            if (not isinstance(row,list) or len(row)!=len(columns) or not isinstance(missing,list) or
                    any(type(j) is not int or j<0 or j>=len(columns) for j in missing)):
                raise ValueError("invalid compact financial row")
            all_rows.append({k:v for j,(k,v) in enumerate(zip(columns,row)) if j not in missing})
    # Dedup exact retained facts. Keep conflicting revisions distinct; no
    # inference of which is correct and no synthetic fill for absent periods.
    return {canonical(row)[1]:row for row in all_rows}


def _financial(inputs, prefix_day):
    eligible=[];unavailable=0
    for digest,row in inputs.items():
        try:
            pub=date.fromisoformat(row["published_day"])
            acquired=datetime.fromisoformat(row["observed_at"].replace("Z","+00:00"))
            if acquired.utcoffset() is None:raise ValueError
            if not all(isinstance(row.get(k),str) and row[k] for k in ("dataset","metric","period","source","unit")):
                raise ValueError
            if not D(str(row["value"])).is_finite():raise ValueError
        except (KeyError,TypeError,ValueError,ArithmeticError):
            unavailable+=1;continue
        # Day-only cutoff is conservative: exclude same-day facts even if one
        # could have been published before the market close. No inferred times.
        if pub>=prefix_day or acquired.astimezone(IST).date()>=prefix_day:
            continue
        eligible.append(dict(row,source_fact_sha256=digest))
    eligible.sort(key=lambda r:(r["published_day"],r["observed_at"],r["source_fact_sha256"]),reverse=True)
    summary=dict(eligible_retained_facts=len(eligible),unknown_chronology_or_units=unavailable,
                 displayed_facts=min(12,len(eligible)),
                 financial_state="retained_prior_day_facts" if eligible else "unavailable")
    table=_table("Retained facts (up to 12 latest eligible)",["Dataset","Metric","Value","Unit","Period","Published","Acquired","Source","Fact digest"],
                  [[r[k] for k in ("dataset","metric","value","unit","period","published_day","observed_at","source","source_fact_sha256")] for r in eligible[:12]])
    return eligible,summary,table


def engine_frames(tool,bars,report,created):
    if tool not in ENGINES:raise ValueError("unsupported retained engine")
    reference=datetime.fromisoformat(created.replace("Z","+00:00")).astimezone(IST).date()
    facts=_fact_inputs(report) if tool in ("fundamental_engine","research_fusion") else {}
    frames=[]
    for i,row in enumerate(bars,1):
        prefix=bars[:i]
        day=date.fromisoformat(row["day"])
        summary={};tables=[]
        with localcontext() as ctx:
            ctx.prec=48
            if tool in ("trend_engine","research_fusion","regime_engine"):
                quant=gb_ai_quant.features(prefix)
            if tool in ("trend_engine","research_fusion"):
                trend=technical(prefix,summarize(prefix),quant)
                if tool=="trend_engine":summary=trend
            if tool in ("participation_engine","research_fusion","regime_engine"):
                # Use immutable report creation date only for retrospective
                # validation; never display reference-based freshness as a
                # historical real-time market status.
                try:
                    regime=gb_ai_regime.analyze(prefix,reference)
                    structure=gb_ai_structure.structure(prefix,reference,regime=regime) if tool!="regime_engine" else None
                except ValueError:
                    regime=None;structure=None
            if tool in ("participation_engine","research_fusion"):
                profile=volume_profile(prefix);dirs=participation(prefix)
                volume={k:structure["metrics"][k] if structure else None for k in ("volume_ratio5_50","amihud60_scaled","mean_turnover_proxy60")}
                volume.update(profile=profile)
                if tool=="participation_engine":
                    summary={k:v for k,v in volume.items() if k!="profile"}
                    summary.update(known_volume=sum(x["known"] for x in dirs),missing_volume=sum(x["missing"] for x in dirs),
                        volume_basis="reported bar volume; no depth, signed flow or actual turnover")
                    tables.append(_table("Close-direction participation",["Direction","Observations","Known","Missing","Volume"],
                        [[x[k] for k in ("direction","observations","known","missing","volume")] for x in dirs]))
            if tool in ("cycle_engine","research_fusion"):
                cycle=time_cycles(prefix,"daily")
                if tool=="cycle_engine":
                    summary=dict(return_observations=cycle["return_observations"],seasonal_buckets=len(cycle["seasonality"]))
                    tables.extend([_table("Observed weekday buckets",["Bucket","Count","Mean %","Std %","Sample"],
                        [[x[k] for k in ("bucket","count","mean_pct","std_pct","sample_state")] for x in cycle["seasonality"]]),
                        _table("Observation-lag correlations",["Lag","Pairs","Correlation","State"],
                        [[x[k] for k in ("lag","pairs","correlation","state")] for x in cycle["periodicity"]])])
            if tool in ("regime_engine","research_fusion"):
                risk=risk_metrics(prefix)
                volatility=dict(realized20_pct=risk["return_volatility20_pct"],regime=regime["regime"] if regime else None,
                    regime_status=regime["status"] if regime else "retained_chronology_unavailable",
                    range_ratio10_50=quant["true_range_ratio10_50"],implied_volatility=None)
                if tool=="regime_engine":summary=dict(volatility,**risk)
            if tool in ("fundamental_engine","research_fusion"):
                eligible,financial,fact_table=_financial(facts,day)
                if tool=="fundamental_engine":
                    summary=financial;tables.append(fact_table)
            if tool=="research_fusion":
                fusion=fuse(trend,eligible,volume,cycle,volatility,financial=dict(status=financial["financial_state"]),bars=prefix,timeframe="daily")
                summary=dict(fusion["evidence"],available=fusion["available"],regime=fusion["regime"],
                    financial_state=financial["financial_state"],technical_state="retained_prefix_metrics",
                    genesis_state="not_recomputed_in_linked_prefix",seasonal_samples=fusion["seasonal_samples"])
        output=dict(day=row["day"],observations=i,summary=summary,tables=tables,
            source_prefix_sha256=canonical(prefix)[1],point_in_time_verified=False)
        frames.append(output)
    if len(canonical(frames)[0].encode("utf-8"))>524288:
        raise ValueError("retained engine prefix response exceeds bound")
    return frames
