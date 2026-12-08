"""Portfolio benchmark comparison on exact shared stored price observations.

No assumed benchmark membership, filled bars, annualization, or trading authority.
"""
from decimal import Decimal, localcontext
from .lab_layout import portfolio,selection,benchmark_selection
from .portfolio_book import validated_close_history
from .research_evidence import canonical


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
        prior=None;peak=Decimal(100);drawdown=Decimal(0)
        for day in common:
            p=sum(100*w/total*h[day]/h[common[0]] for w,h in zip(weights,histories))
            b=100*histories[-1][day]/histories[-1][common[0]] if benchmark is not None else None
            peak=max(peak,p);drawdown=min(drawdown,100*(p/peak-1))
            if prior:
                ret=p/prior[0]-1;returns.append(ret)
                if b is not None:
                    br=b/prior[1]-1;bench_returns.append(br);active.append(ret-br)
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
        report=dict(reference=reference,benchmark_state=benchmark_state,state="available" if ready else "insufficient_common_observations",
            common_days=len(common),return_pct=base["return_pct"],
            benchmark_return_pct=fmt(prior[1]-100) if ready and benchmark is not None else None,
            excess_return_pp=fmt(prior[0]-prior[1]) if ready and benchmark is not None else None,
            drawdown_pct=base["drawdown_pct"],observed_interval_volatility_pct=sd(returns),
            benchmark_interval_volatility_pct=sd(bench_returns),tracking_error_per_interval_pct=sd(active),
            intervals=len(returns),series=series if ready else [],coverage=coverage,
            method="Fixed initial research weights, aligned price-only observations; unequal interval durations may occur. Volatility and tracking error are sample deviations per observed interval, not annualized.",
            live=False,execution_eligible=False,calendar_verified=False,corporate_actions_verified=False,snapshot_atomic=False)
        report["input_sha256"]=canonical([members,[r["bars"] for r in results],reference,benchmark["bars"] if benchmark is not None else None])[1]
        report["evidence_sha256"]=canonical(report)[1]
        return report
