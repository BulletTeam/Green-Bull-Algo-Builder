"""Portfolio benchmark comparison on exact shared stored price observations.

No assumed benchmark membership, filled bars, annualization, or trading authority.
"""
from decimal import Decimal, InvalidOperation, localcontext
from datetime import date
import re
from .instrument_research import MAX_BARS
from .lab_layout import portfolio,selection,benchmark_selection
from .research_evidence import canonical,paired_return_statistics


def validated_close_history(result,member,*,require_stored_status=False):
    """Exact selected identity and strictly ordered stored price observations."""
    if (not isinstance(result,dict) or result.get("exchange")!=member["exchange"]
            or result.get("symbol")!=member["symbol"]
            or any(result.get(k) is not None and result.get(k) is not False
                   for k in ("live","execution_eligible"))):
        raise ValueError("portfolio price evidence scope mismatch")
    bars=result.get("bars")
    if not isinstance(bars,list) or len(bars)>MAX_BARS:
        raise ValueError("invalid portfolio observation bound")
    # The public stored-price paths must not compute from carried-over bars
    # when a provider/evidence receipt says unavailable, or has no status.
    # The internal close-only math adapter still allows status-free inputs;
    # any explicit contradictory status is rejected there as well.
    if bars and (require_stored_status or "status" in result) and result.get("status")!="stored_history":
        raise ValueError("portfolio history status contradicts retained observations")
    out={};last=None
    for bar in bars:
        try:
            day=bar["day"];parsed=date.fromisoformat(day)
            raw=bar["close"]
            if type(raw) not in (str,int,float,Decimal):raise ValueError("invalid price type")
            raw=str(raw)
            if len(raw)>64 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?",raw):
                raise ValueError("invalid price representation")
            value=Decimal(raw)
        except (KeyError,TypeError,ValueError,InvalidOperation) as exc:
            raise ValueError("invalid stored price evidence") from exc
        if (parsed.isoformat()!=day or (last is not None and day<=last)
                or not value.is_finite() or not Decimal("0.00000001")<=value<Decimal("1e12")):
            raise ValueError("invalid stored price evidence")
        out[day]=value;last=day
    return out


def interval_coverage(days):
    """Calendar durations of observed intervals, never inferred trading sessions."""
    parsed=[date.fromisoformat(d) for d in days]
    gaps=[(b-a).days for a,b in zip(parsed,parsed[1:])]
    if any(g<=0 for g in gaps):raise ValueError("invalid observation chronology")
    return dict(first_day=days[0] if days else None,last_day=days[-1] if days else None,
                observed_intervals=len(gaps),elapsed_calendar_days=sum(gaps) if gaps else None,
                shortest_calendar_days=min(gaps) if gaps else None,
                longest_calendar_days=max(gaps) if gaps else None,
                equal_duration=len(set(gaps))==1 if gaps else None)


def comparison(members, results, reference, benchmark):
    members,_=selection("portfolio",members,None)
    reference=benchmark_selection("portfolio",reference)
    if not isinstance(results,list) or len(members)!=len(results) or (benchmark is not None and reference is None):
        raise ValueError("portfolio evidence mismatch")
    def sd(values):
        if len(values)<2:return None
        mean=sum(values)/len(values)
        return fmt((sum((x-mean)**2 for x in values)/(len(values)-1)).sqrt()*100)
    def fmt(x):return format(x,".4f")
    with localcontext() as ctx:
        ctx.prec=40
        histories=[validated_close_history(r,m,require_stored_status=True) for m,r in zip(members,results)]
        if benchmark is not None:histories.append(validated_close_history(benchmark,reference,require_stored_status=True))
        common=sorted(set.intersection(*(set(h) for h in histories))) if members else []
        scope=set(common)
        filtered=[dict(bars=[b for b in r["bars"] if b["day"] in scope]) for r in results]
        base=portfolio(members,filtered)
        series=[]
        returns=[];active=[];bench_returns=[]
        weights=[Decimal(m["weight"]) for m in members]
        total=sum(weights)
        prior=None;benchmark_peak=Decimal(100);benchmark_drawdown=Decimal(0)
        positive_active=zero_active=negative_active=0
        for day in common:
            p=sum(100*w/total*h[day]/h[common[0]] for w,h in zip(weights,histories))
            b=100*histories[-1][day]/histories[-1][common[0]] if benchmark is not None else None
            if b is not None:
                benchmark_peak=max(benchmark_peak,b)
                benchmark_drawdown=min(benchmark_drawdown,100*(b/benchmark_peak-1))
            if prior:
                ret=p/prior[0]-1;returns.append(ret)
                if b is not None:
                    br=b/prior[1]-1;bench_returns.append(br);difference=ret-br;active.append(difference)
                    positive_active+=int(difference>0);zero_active+=int(difference==0);negative_active+=int(difference<0)
            prior=(p,b)
            series.append(dict(day=day,basket=fmt(p),benchmark=fmt(b) if b is not None else None,
                               difference=fmt(p-b) if b is not None else None))
        ready=len(common)>=2
        coverage=[dict(exchange=m["exchange"],symbol=m["symbol"],observations=len(r["bars"]),
                       first_day=r["bars"][0]["day"] if r["bars"] else None,
                       last_day=r["bars"][-1]["day"] if r["bars"] else None,status=r.get("status"))
                  for m,r in zip(members,results)]
        if benchmark is not None:
            coverage.append(dict(exchange=reference["exchange"],symbol=reference["symbol"],role="benchmark",
                observations=len(benchmark["bars"]),first_day=benchmark["bars"][0]["day"] if benchmark["bars"] else None,
                last_day=benchmark["bars"][-1]["day"] if benchmark["bars"] else None,status=benchmark.get("status")))
        if reference is not None and benchmark is None:
            coverage.append(dict(exchange=reference["exchange"],symbol=reference["symbol"],role="benchmark",
                observations=None,first_day=None,last_day=None,status="unavailable"))
        benchmark_state=("not_selected" if reference is None else "unavailable" if benchmark is None
                         else "available" if ready else "insufficient_common_observations")
        fit=paired_return_statistics([100*r for r in returns],[100*r for r in bench_returns]) if benchmark is not None else None
        report=dict(reference=reference,benchmark_state=benchmark_state,state="available" if ready else "insufficient_common_observations",
            common_days=len(common),return_pct=base["return_pct"],
            benchmark_return_pct=fmt(prior[1]-100) if ready and benchmark is not None else None,
            excess_return_pp=fmt(prior[0]-prior[1]) if ready and benchmark is not None else None,
            drawdown_pct=base["drawdown_pct"],observed_interval_volatility_pct=sd(returns),
            benchmark_interval_volatility_pct=sd(bench_returns),tracking_error_per_interval_pct=sd(active),
            benchmark_max_drawdown_pct=fmt(benchmark_drawdown) if ready and benchmark is not None else None,
            matched_return_fit=fit,
            active_return_intervals=dict(above=positive_active,equal=zero_active,below=negative_active) if active else None,
            mean_active_return_pp=fmt(100*sum(active)/len(active)) if active else None,
            intervals=len(returns),interval_coverage=interval_coverage(common),
            series=series if ready else [],coverage=coverage,
            method="Fixed initial research weights, aligned price-only observations; unequal interval durations may occur. Volatility and tracking error are sample deviations per observed interval, not annualized. Active return counts compare aligned intervals, not win probability. Fit describes basket return on the selected reference, with at least ten matched intervals.",
            live=False,execution_eligible=False,calendar_verified=False,corporate_actions_verified=False,snapshot_atomic=False)
        report["input_sha256"]=canonical([members,[r["bars"] for r in results],reference,benchmark["bars"] if benchmark is not None else None])[1]
        report["evidence_sha256"]=canonical(report)[1]
        return report
