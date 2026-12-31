"""Bounded owner-pinned synchronized historical risk and hypothetical turnover.

Returns are exact observed adjacent endpoint intervals common to every selected
member. No interpolation, annualization, inferred liquidity or actual holdings.
"""
from datetime import date
from decimal import Decimal as D, localcontext
from statistics import mean
import re

from .lab_layout import ident
from .lab_analytics import number
from .research_evidence import canonical,_close_history

MIN_PAIRS=10
MAX_SOURCE_ROWS=61
MAX_EVIDENCE_BYTES=262144

def validate_risk_scope(value):
    if (not isinstance(value,dict) or set(value)!={"start","end","reports","correlation_stress_pct"}
            or not isinstance(value["reports"],list) or not 2<=len(value["reports"])<=8):
        raise ValueError("invalid pinned portfolio risk scope")
    start,end=value["start"],value["end"]
    if not all(isinstance(x,str) and date.fromisoformat(x).isoformat()==x for x in (start,end)) or start>end:
        raise ValueError("invalid portfolio risk interval")
    reports=[];ids=set();symbols=set()
    for r in value["reports"]:
        if (not isinstance(r,dict) or set(r)!={"report_id","report_sha256","exchange","symbol"}
                or r["exchange"] not in ("NSE","BSE") or not isinstance(r["symbol"],str)
                or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",r["symbol"])
                or not isinstance(r["report_sha256"],str) or not re.fullmatch("[a-f0-9]{64}",r["report_sha256"])):
            raise ValueError("invalid exact risk source")
        rid=ident(r["report_id"]);key=(r["exchange"],r["symbol"])
        if rid in ids or key in symbols:raise ValueError("duplicate portfolio risk source")
        ids.add(rid);symbols.add(key);reports.append(dict(r))
    return dict(start=start,end=end,reports=reports,correlation_stress_pct=number(value["correlation_stress_pct"],0,100))

def _key(member):return member["exchange"]+":"+member["symbol"]
def _fmt(v):return None if v is None else format(v,".8f")
def _weights(members,inputs):
    keys=[_key(m) for m in members]
    old=[D(m["weight"]) for m in members];old_total=sum(old)
    if old_total<=0:raise ValueError("invalid baseline allocation")
    cash=D(str(inputs.get("cash_weight_pct",0)))/100
    target=[D(str(inputs.get("member_weights",{}).get(k,m["weight"]))) for k,m in zip(keys,members)]
    total=sum(target)
    if total==0 and cash!=1:raise ValueError("invalid noncash target weight")
    base={k:w/old_total for k,w in zip(keys,old)};base["CASH"]=D(0)
    after={k:w/total*(1-cash) if total else D(0) for k,w in zip(keys,target)};after["CASH"]=cash
    return keys,base,after

def modeled_turnover(members,inputs,price_shock,cost_bps):
    """Explicit hypothetical pre-shock rebalance with one-way turnover cost."""
    with localcontext() as ctx:
        ctx.prec=48
        keys,base,after=_weights(members,inputs);keys=keys+["CASH"]
        shocks={k:D(str(inputs.get("member_shocks",{}).get(k,price_shock))) for k in keys[:-1]}
        shocks["CASH"]=D(str(inputs.get("cash_shock_pct",0)))
        turnover=sum(abs(after[k]-base[k]) for k in keys)/2
        bps=D(str(cost_bps));cost_pp=turnover*bps/100
        baseline_return=sum(base[k]*shocks[k] for k in keys)
        target_return=sum(after[k]*shocks[k] for k in keys)
        net=target_return-cost_pp
        r=dict(mode="hypothetical_rebalance_before_shock",baseline_weights_pct={k:_fmt(base[k]*100) for k in keys},
            target_weights_pct={k:_fmt(after[k]*100) for k in keys},one_way_turnover_pct=_fmt(turnover*100),
            assumed_one_way_cost_bps=_fmt(bps),assumed_cost_return_pp=_fmt(cost_pp),
            baseline_same_shock_return_pct=_fmt(baseline_return),target_gross_shock_return_pct=_fmt(target_return),
            target_net_shock_return_pct=_fmt(net),difference_vs_baseline_pp=_fmt(net-baseline_return),
            method="Research allocation only; cost = 0.5 sum absolute weight changes including cash × user basis points. No fills, liquidity or executable rebalancing.",
            live=False,execution_eligible=False)
        return dict(r,evidence_sha256=canonical(r)[1]),net

def pinned_portfolio_risk(members,inputs,scope,load_receipt):
    """Sample covariance on one exact common adjacent interval cohort."""
    from .dataset_correlation import _source
    scope=validate_risk_scope(scope)
    keys=[_key(m) for m in members]
    refs={_key(r):r for r in scope["reports"]}
    if list(sorted(refs))!=sorted(keys):raise ValueError("risk pins must match every selected portfolio member")
    sources=[];histories={};intervals={};identities=set();isins=set()
    with localcontext() as ctx:
        ctx.prec=48
        for key in keys:
            ref=refs[key];info,rows=_source(load_receipt(ref["report_id"]),ref,scope["start"],scope["end"])
            if len(rows)>MAX_SOURCE_ROWS:raise ValueError("portfolio risk range exceeds 61 retained rows per member; select a narrower interval")
            identity=info["instrument"]["id"];isin=info["instrument"]["isin"]
            if identity in identities or isin in isins:raise ValueError("duplicate exact portfolio identity")
            identities.add(identity);isins.add(isin);sources.append(info)
            history=_close_history(rows);histories[key]={r["day"]:r for r in rows}
            intervals[key]={(a[0],b[0]):100*(b[1]/a[1]-1) for a,b in zip(history,history[1:])}
        common=sorted(set.intersection(*(set(x) for x in intervals.values())))
        _,base,target=_weights(members,inputs)
        vector=[dict(start=a,end=b,returns_pct={k:_fmt(intervals[k][a,b]) for k in keys},
                     exact_endpoint_rows={k:[dict(day=d,close=str(histories[k][d]["close"]),fetched_at=histories[k][d]["fetched_at"],
                         source_row_sha256=canonical(histories[k][d])[1]) for d in (a,b)] for k in keys}) for a,b in common]
        stress=D(str(scope["correlation_stress_pct"]))/100
        receipt=dict(state="insufficient_pairs",sources=sources,requested_range=dict(start=scope["start"],end=scope["end"]),
            common_intervals=len(common),source_interval_counts={k:len(intervals[k]) for k in keys},intervals=vector,
            correlation_stress_pct=_fmt(stress*100),baseline_weights_pct={k:_fmt(v*100) for k,v in base.items()},
            target_weights_pct={k:_fmt(v*100) for k,v in target.items()},matrix=[],baseline_interval_std_pct=None,
            target_interval_std_pct=None,stressed_target_interval_std_pct=None,calendar_verified=False,point_in_time_verified=False,
            method="Sample covariance and Pearson on exact common adjacent stored observation endpoints across all members. Cash variance explicitly assumed zero; no annualization. Optional stress is convex mixture of observed covariance and perfectly positively correlated covariance at unchanged marginal variance, not forecast.",
            live=False,execution_eligible=False)
        if len(common)>=MIN_PAIRS:
            values={k:[intervals[k][i] for i in common] for k in keys}
            averages={k:mean(v) for k,v in values.items()}
            covariance={(a,b):sum((x-averages[a])*(y-averages[b]) for x,y in zip(values[a],values[b]))/D(len(common)-1)
                        for a in keys for b in keys}
            std={k:covariance[k,k].sqrt() for k in keys}
            stressed={(a,b):(1-stress)*covariance[a,b]+stress*std[a]*std[b] for a in keys for b in keys}
            def pstd(weights,matrix):
                # Numerically tiny negative Decimal residual from cancelling
                # covariances is bounded; real negative variance fails closed.
                variance=sum(weights[a]*weights[b]*matrix[a,b] for a in keys for b in keys)
                if variance<0:
                    if variance>=D("-1e-32"):variance=D(0)
                    else:raise ValueError("invalid portfolio variance")
                return _fmt(variance.sqrt())
            receipt.update(state="observed_common_intervals",matrix=[
                dict(left=a,right=b,covariance_pct_squared=_fmt(covariance[a,b]),
                    correlation=_fmt(covariance[a,b]/(std[a]*std[b])) if std[a] and std[b] else None,
                    stressed_covariance_pct_squared=_fmt(stressed[a,b]),
                    stressed_correlation=_fmt(stressed[a,b]/(std[a]*std[b])) if std[a] and std[b] else None)
                for a in keys for b in keys],
                baseline_interval_std_pct=pstd(base,covariance),target_interval_std_pct=pstd(target,covariance),
                stressed_target_interval_std_pct=pstd(target,stressed))
    raw,digest=canonical(receipt)
    if len(raw.encode("utf-8"))>MAX_EVIDENCE_BYTES:raise ValueError("portfolio risk evidence exceeds 256 KiB; select a narrower interval")
    return dict(receipt,evidence_sha256=digest)
