"""Typed projections of the canonical five-engine research report.

No independent indicator, price, broker or trading engine. The projections
preserve the canonical report hash and distinguish missing data from zero.
"""
from decimal import Decimal as D, localcontext
import json
from .research_evidence import canonical
from .workspace_research import selection

ENGINE_TOOLS=("trend_engine","fundamental_engine","participation_engine",
              "cycle_engine","regime_engine","research_fusion")

def engine_scope(value):
    if not isinstance(value,dict) or set(value)!={"timeframe","window"}:
        raise ValueError("invalid engine scope")
    selection(value["timeframe"],value["window"])
    return dict(value)

def project(report):
    """A compact read-only view with the exact source report identity."""
    if not isinstance(report,dict) or report.get("live") is not False or report.get("execution_eligible") is not False:
        raise ValueError("research report must be read-only stored evidence")
    raw,digest=canonical({k:v for k,v in report.items() if k!="evidence_sha256"})
    if digest!=report.get("evidence_sha256"):
        raise ValueError("research source evidence digest mismatch")
    # Detach the projection from the caller/cache before returning nested data.
    report=dict(json.loads(raw),evidence_sha256=digest)
    selection(report["timeframe"],report["window"])
    facts=report["financial"]
    bars=report["bars"]
    if len(bars)>report["window"] or report["as_of"]!=(bars[-1]["day"] if bars else None):
        raise ValueError("research source observation scope mismatch")
    genesis=report.get("trend_genesis")
    # The complete bounded raw history remains in the canonical report, not
    # duplicated into every dock projection. The source hash binds that report.
    if genesis is not None:
        genesis=dict((k,v) for k,v in genesis.items() if k!="source_history")
        genesis["source_history_in_canonical_report"]="source_history" in report["trend_genesis"]
    financial_groups={}
    for f in facts:
        financial_groups.setdefault(f["dataset"],[]).append(f)
    with localcontext() as ctx:
        ctx.prec=40
        known=[b for b in bars if b.get("volume") is not None]
        total=sum((D(b["volume"]) for b in known),D(0))
        turnover=sum((D(b["volume"])*D(b["close"]) for b in known),D(0))
        volumes=sorted((D(b["volume"]) for b in known),reverse=True)
        concentration=100*sum(volumes[:5])/total if total else None
        volume=dict(report["volume"],known_observations=len(known),missing_observations=len(bars)-len(known),
                    volume_coverage_pct=format(100*D(len(known))/len(bars),".4f") if bars else None,
                    observed_volume=str(total) if known else None,
                    close_times_volume_proxy=format(turnover,".4f") if known else None,
                    top5_observation_volume_share_pct=format(concentration,".4f") if concentration is not None else None,
                    latest_relative_volume20=report["advanced_evidence"]["xray"][-1]["relative_volume20"] if bars else None,
                    method="Volume attributed to closing-price bins; close-times-volume is a turnover proxy, not executed value. Top book, trade direction and intrabar volume unavailable in daily source.")
    result=dict(exchange=report["exchange"],symbol=report["symbol"],instrument=report["instrument"],
                source=report["source"],status=report["status"],timeframe=report["timeframe"],window=report["window"],
                as_of=report["as_of"],observations=len(bars),acquired_at=bars[-1]["fetched_at"] if bars else None,
                source_evidence_sha256=report["evidence_sha256"],quality=report["quality"],
                trend=dict(report["technical"],genesis=genesis),financial=dict(groups=financial_groups,
                    analysis=report.get("fundamental_evidence"),
                    ratios=report["advanced_evidence"]["financial_ratios"],
                    coverage={k:len(v) for k,v in financial_groups.items()},
                    method="Reported facts retain independent period, unit, acquisition and publication. Missing filing dates and units are not inferred."),
                volume=volume,cycle=report["time"],regime=report["volatility"],fusion=report["fusion"],
                return_distribution=report["advanced_evidence"]["distribution"],
                live=False,execution_eligible=False)
    return dict(result,evidence_sha256=canonical(result)[1])
