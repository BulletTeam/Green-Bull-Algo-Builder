"""Portfolio benchmark comparison on exact shared stored price observations.

No assumed benchmark membership, filled bars, annualization, or trading authority.
"""
from decimal import Decimal, localcontext
from .lab_layout import portfolio,selection,benchmark_selection
from .portfolio_book import validated_close_history,interval_coverage
from .research_evidence import canonical,paired_return_statistics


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
        histories=[validated_close_history(r,m) for m,r in zip(members,results)]
        if benchmark is not None:histories.append(validated_close_history(benchmark,reference))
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
            method="Fixed initial research weights, aligned price-only observations; unequal interval durations may occur. Volatility and tracking error are sample deviations per observed interval, not annualized. Active return counts compare aligned intervals, not win probability. Matched-return fit describes basket on the selected reference, with at least ten pairs.",
            live=False,execution_eligible=False,calendar_verified=False,corporate_actions_verified=False,snapshot_atomic=False)
        report["input_sha256"]=canonical([members,[r["bars"] for r in results],reference,benchmark["bars"] if benchmark is not None else None])[1]
        report["evidence_sha256"]=canonical(report)[1]
        return report
