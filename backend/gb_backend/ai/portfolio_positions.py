"""Fixed-quantity portfolio research, aligned observed prices and explicit shocks.

All computations use Decimal. This is a static hypothetical position book, not
a reconstructed account ledger: quantities and cash are held constant at each
sampled date. Fees, cash flows, dividends and corporate actions are unavailable.
"""
from decimal import Decimal, localcontext
from .portfolio_book import key,validate_book,validated_close_history,interval_coverage
from .lab_layout import selection,benchmark_selection
from .research_evidence import canonical
from .observed_speed import measure

ZERO=Decimal(0)
HUNDRED=Decimal(100)


def money(value):
    return format(value,".4f") if value is not None else None


def percentage(numerator,denominator):
    return HUNDRED*numerator/denominator if denominator else None


def sample_sd(values):
    if len(values)<2:return None
    mean=sum(values)/len(values)
    return (sum((v-mean)**2 for v in values)/(len(values)-1)).sqrt()


def correlation(a,b):
    if len(a)!=len(b) or len(a)<2:return None
    ma,mb=sum(a)/len(a),sum(b)/len(b)
    av=[v-ma for v in a];bv=[v-mb for v in b]
    denominator=(sum(x*x for x in av)*sum(x*x for x in bv)).sqrt()
    return max(-Decimal(1),min(Decimal(1),sum(x*y for x,y in zip(av,bv))/denominator)) if denominator else None


def _coverage(members,results,book):
    by_key={p["instrument"]:p for p in book["positions"]}
    rows=[]
    for member,result in zip(members,results):
        identity=key(member)
        bars=result["bars"]
        p=by_key.get(identity)
        rows.append(dict(instrument=identity,position_defined=p is not None,
                         quantity=p["quantity"] if p else None,
                         entry_price=p["entry_price"] if p else None,
                         sector=p["sector"] if p else None,
                         sector_source="user_assumption" if p and p["sector"] else "unclassified",
                         instrument_id=(result.get("instrument") or {}).get("id"),
                         source=result.get("source"),status=result.get("status"),
                         observations=len(bars),first_day=bars[0]["day"] if bars else None,
                         last_day=bars[-1]["day"] if bars else None,
                         last_acquired_at=bars[-1].get("fetched_at") if bars else None))
    return rows


def _aligned(members,results,book):
    histories={key(m):validated_close_history(r,m) for m,r in zip(members,results)}
    if not histories or len(book["positions"])!=len(members):
        return histories,[]
    return histories,sorted(set.intersection(*(set(h) for h in histories.values())))


def _valuation(positions,histories,day,cash):
    if day is None:return None
    values=[]
    for p in positions:
        price=histories[p["instrument"]][day]
        qty=Decimal(p["quantity"])
        value=qty*price
        cost=qty*Decimal(p["entry_price"]) if p["entry_price"] is not None else None
        values.append((p,price,value,cost))
    gross=sum(v[2] for v in values)
    total=gross+cash
    known_cost=all(v[3] is not None for v in values)
    cost=sum(v[3] for v in values) if known_cost else None
    rows=[dict(instrument=p["instrument"],quantity=p["quantity"],sector=p["sector"],
               price=money(price),value=money(value),cost_basis=money(basis),
               unrealized_pnl=money(value-basis) if basis is not None else None,
               unrealized_return_pct=money(percentage(value-basis,basis)) if basis is not None else None,
               invested_weight_pct=money(percentage(value,gross)),total_weight_pct=money(percentage(value,total)))
          for p,price,value,basis in values]
    return dict(day=day,cash=money(cash),invested_value=money(gross),total_value=money(total),
                cost_basis=money(cost),unrealized_pnl=money(gross-cost) if cost is not None else None,
                unrealized_return_pct=money(percentage(gross-cost,cost)) if cost is not None else None,
                cash_weight_pct=money(percentage(cash,total)),rows=rows),values,total


def _concentration(values,total,cash):
    gross=sum(x[2] for x in values)
    groups={}
    for p,_,v,_ in values:
        # User labels are assumptions; preserve unclassified separately.
        tag=p["sector"]
        groups[tag]=groups.get(tag,ZERO)+v
    rows=[dict(sector=s,classification="user_assumption" if s is not None else "unclassified",
               value=money(v),invested_weight_pct=money(percentage(v,gross)),
               total_weight_pct=money(percentage(v,total)))
          for s,v in sorted(groups.items(),key=lambda x:(x[0] is None,x[0] or ""))]
    weights=[v/gross for _,_,v,_ in values] if gross else []
    hhi=sum(w*w for w in weights)
    sector_hhi=sum((v/gross)**2 for v in groups.values()) if gross else None
    return dict(sectors=rows,member_hhi=money(hhi),effective_members=money(1/hhi) if hhi else None,
                classified_invested_weight_pct=money(percentage(gross-groups.get(None,ZERO),gross)),
                sector_hhi_including_unclassified=money(sector_hhi),
                cash_weight_pct=money(percentage(cash,total)),
                classification_verified=False)


def _performance(positions,histories,days,cash):
    if len(days)<2:return dict(state="insufficient_common_observations",series=[],intervals=0,
                               interval_coverage=interval_coverage(days),
                               return_pct=None,drawdown_pct=None,volatility_pct=None,
                               contributions=[],risk_contributions=[],pairs=[],observed_speed=measure([]))
    totals=[]
    quantity={p["instrument"]:Decimal(p["quantity"]) for p in positions}
    for d in days:
        totals.append(cash+sum(qty*histories[k][d] for k,qty in quantity.items()))
    first=totals[0]
    peak=first
    drawdown=ZERO
    series=[]
    for d,v in zip(days,totals):
        peak=max(peak,v)
        dd=percentage(v-peak,peak)
        drawdown=min(drawdown,dd)
        series.append(dict(day=d,value=money(v),index=money(HUNDRED*v/first),
                           drawdown_pct=money(dd)))
    returns=[b/a-1 for a,b in zip(totals,totals[1:])]
    components={}
    raw_returns={}
    contributions=[]
    for k,qty in quantity.items():
        prices=[histories[k][d] for d in days]
        components[k]=[qty*(b-a)/v for a,b,v in zip(prices,prices[1:],totals)]
        raw_returns[k]=[b/a-1 for a,b in zip(prices,prices[1:])]
        pnl=qty*(prices[-1]-prices[0])
        contributions.append(dict(instrument=k,pnl=money(pnl),
            return_contribution_pp=money(percentage(pnl,first))))
    volatility=sample_sd(returns)
    risk=[]
    if len(returns)>=2 and volatility and volatility>0:
        mean=sum(returns)/len(returns)
        variance=volatility**2
        for k,values in components.items():
            vm=sum(values)/len(values)
            cov=sum((x-vm)*(y-mean) for x,y in zip(values,returns))/(len(returns)-1)
            risk.append(dict(instrument=k,variance_contribution_pct=money(percentage(cov,variance))))
    else:
        risk=[dict(instrument=k,variance_contribution_pct=None) for k in quantity]
    pairs=[]
    keys=list(quantity)
    for i,k in enumerate(keys):
        for other in keys[i+1:]:
            pairs.append(dict(left=k,right=other,intervals=len(returns),
                              correlation=money(correlation(raw_returns[k],raw_returns[other]))))
    return dict(state="available",series=series,intervals=len(returns),
                interval_coverage=interval_coverage(days),
                return_pct=money(percentage(totals[-1]-first,first)),drawdown_pct=money(drawdown),
                volatility_pct=money(volatility*HUNDRED) if volatility is not None else None,
                contributions=contributions,risk_contributions=risk,pairs=pairs,
                observed_speed=measure(list(zip(days,totals))))


def _benchmark(positions,histories,days,cash,reference,result):
    if reference is None:return None
    bh=validated_close_history(result,reference) if result is not None else {}
    common=[d for d in days if d in bh]
    output=dict(reference=reference,observations=len(bh),common_days=len(common),
                state="unavailable" if result is None else "insufficient_common_observations",series=[],basket_return_pct=None,
                benchmark_return_pct=None,excess_return_pp=None,tracking_error_pct=None,benchmark_drawdown_pct=None,
                active_return_intervals=None,interval_coverage=interval_coverage(common))
    if len(common)<2:return output
    basket=_performance(positions,histories,common,cash)
    first=bh[common[0]]
    benchmark_peak=first;benchmark_drawdown=ZERO
    series=[]
    totals=[]
    for row,d in zip(basket["series"],common):
        # Recompute exact values; never derive risk from rounded display values.
        total=cash+sum(Decimal(p["quantity"])*histories[p["instrument"]][d] for p in positions)
        totals.append(total)
        benchmark_peak=max(benchmark_peak,bh[d])
        benchmark_drawdown=min(benchmark_drawdown,percentage(bh[d]-benchmark_peak,benchmark_peak))
        index=HUNDRED*bh[d]/first
        bindex=HUNDRED*total/totals[0]
        series.append(dict(day=d,basket=money(bindex),benchmark=money(index),
                           difference=money(bindex-index)))
    active=[b/a-bh[d1]/bh[d0] for a,b,d0,d1 in zip(totals,totals[1:],common,common[1:])]
    te=sample_sd(active)
    br=percentage(bh[common[-1]]-first,first)
    pr=percentage(totals[-1]-totals[0],totals[0])
    output.update(state="available",series=series,basket_return_pct=money(pr),
                  benchmark_return_pct=money(br),excess_return_pp=money(pr-br),
                  tracking_error_pct=money(te*HUNDRED) if te is not None else None,
                  benchmark_drawdown_pct=money(benchmark_drawdown),
                  active_return_intervals=dict(above=sum(x>0 for x in active),
                      equal=sum(x==0 for x in active),below=sum(x<0 for x in active)))
    return output


def _scenario(name,shocks,cost,values,total):
    rows=[]
    net=ZERO
    for p,_,value,_ in values:
        shock=Decimal(shocks.get(p["instrument"],"0"))
        pnl=value*shock/HUNDRED
        net+=pnl
        rows.append(dict(instrument=p["instrument"],shock_pct=money(shock),
                         pnl=money(pnl),after_value=money(value+pnl)))
    delta=net-cost
    return dict(name=name,cost=money(cost),gross_change=money(net),
                net_change=money(delta),after_total=money(total+delta),
                return_pct=money(percentage(delta,total)),rows=rows)


def _scenarios(book,values,total):
    keys=[p["instrument"] for p,_,_,_ in values]
    result=[_scenario("Uniform "+str(shock)+"%",{k:str(shock) for k in keys},ZERO,values,total)
            for shock in (-20,-10,-5,5,10,20)]
    custom=[_scenario(s["name"],s["shocks"],Decimal(s["cost"]),values,total)
            for s in book["scenarios"]]
    isolated=[_scenario(k+" -10%",{k:"-10"},ZERO,values,total) for k in keys]
    return dict(uniform=result,custom=custom,isolated=isolated)


def analyze(members,results,book,reference=None,benchmark=None):
    members,_=selection("portfolio",members,None)
    reference=benchmark_selection("portfolio",reference)
    book=validate_book("portfolio",members,book)
    if book is None:raise ValueError("position book required")
    if not isinstance(results,list) or len(members)!=len(results) or (benchmark is not None and reference is None):
        raise ValueError("portfolio evidence mismatch")
    # Validate the benchmark even when the portfolio has no common dates.
    if benchmark is not None:validated_close_history(benchmark,reference)
    with localcontext() as ctx:
        ctx.prec=48
        cash=Decimal(book["cash"])
        histories,days=_aligned(members,results,book)
        result=dict(book=book,coverage=_coverage(members,results,book),common_days=len(days),
                    state="incomplete_positions" if len(book["positions"])!=len(members) or not members
                          else "missing_common_prices" if not days else "available",
                    valuation=None,concentration=None,performance=None,benchmark=None,scenarios=None,
                    live=False,execution_eligible=False,classification_verified=False,
                    calendar_verified=False,corporate_actions_verified=False,snapshot_atomic=False,
                    limitations=["Research quantities and cash are held constant retrospectively; this is not actual holdings history.",
                        "Price-only stored observations on exact common dates; missing dates are not filled.",
                        "Sector labels are user assumptions, not certified industry metadata.",
                        "Risk measures are per observed interval, not annualized; intervals may span unequal durations.",
                        "No trading, rebalancing, fees or cash flow history. Custom scenario cost is a user assumption."])
        if days:
            valuation,values,total=_valuation(book["positions"],histories,days[-1],cash)
            result.update(valuation=valuation,concentration=_concentration(values,total,cash),
                          performance=_performance(book["positions"],histories,days,cash),
                          benchmark=_benchmark(book["positions"],histories,days,cash,reference,benchmark),
                          scenarios=_scenarios(book,values,total))
        result["input_sha256"]=canonical([members,[r["bars"] for r in results],book,reference,
                                           benchmark["bars"] if benchmark is not None else None])[1]
        result["evidence_sha256"]=canonical(result)[1]
        return result
