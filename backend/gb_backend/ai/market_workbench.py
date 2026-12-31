"""Read-only algebra and comparative market research over authorized observations.

All series are explicitly observed, derived, or modeled. No interpolation,
execution, arbitrary code evaluation, or implicit units/contract assumptions.
"""
from datetime import date, datetime
from decimal import Decimal as D, DecimalException, localcontext
from statistics import median
from zoneinfo import ZoneInfo
from .research_evidence import canonical

IST = ZoneInfo('Asia/Kolkata')

def decimal(value, low, high):
    if type(value) not in (str, int, float) or len(str(value)) > 32:
        raise ValueError('invalid numeric input')
    try:
        n = D(str(value))
    except DecimalException:
        raise ValueError('invalid numeric input') from None
    if not n.is_finite() or not D(str(low)) <= n <= D(str(high)):
        raise ValueError('numeric input outside bounds')
    return n


def fmt(value):
    return None if value is None else format(value, '.8f')


def key(row):
    return row['exchange'] + ':' + row['symbol']


def iso_day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError('invalid observation date')
    return value


def seal(result):
    result.update(live=False, execution_eligible=False)
    return dict(result, evidence_sha256=canonical(result)[1])


def price_equation(results, assumptions):
    """Exact common-day comparison, signed linear combination, or two-price ratio.

    Price units of the source are not inferred. A signed combination is a price
    expression, not an actual holding or a cash P&L. Return comparisons are
    dimensionless. A target is algebraically inverted, never forecast.
    """
    if not isinstance(assumptions, dict) or set(assumptions) != {'mode','coefficients','offset','solve_for','target'}:
        raise ValueError('invalid equation')
    mode = assumptions['mode']
    if mode not in ('linear','ratio','rebased') or not 1 <= len(results) <= 8:
        raise ValueError('select supported equation and members')
    keys = [key(r) for r in results]
    if len(set(keys)) != len(keys):
        raise ValueError('ambiguous selected instrument')
    cs = assumptions['coefficients']
    if not isinstance(cs,dict) or set(cs) != set(keys):
        raise ValueError('coefficients must match exact selected members')
    weights = {k:decimal(v,-1000000,1000000) for k,v in cs.items()}
    offset = decimal(assumptions['offset'],-1000000000000,1000000000000)
    solve_for = assumptions['solve_for']; target = assumptions['target']
    if (solve_for is None) != (target is None) or (solve_for is not None and (mode!='linear' or solve_for not in keys or not weights[solve_for])):
        raise ValueError('target inversion requires nonzero linear coefficient')
    if target is not None: target = decimal(target,-1000000000000,1000000000000)
    if mode=='ratio' and (len(keys)!=2 or offset or any(v<=0 for v in weights.values())):
        raise ValueError('ratio requires two positive coefficients and zero offset')
    if mode=='rebased' and (offset or any(v!=1 for v in weights.values())):
        raise ValueError('rebased comparison uses unit weights and zero offset')
    by = []
    for r in results:
        bars = r.get('bars',[])
        if len(bars)>120:raise ValueError('observation bound exceeded')
        dates = [iso_day(b['day']) for b in bars]
        if dates!=sorted(set(dates)):raise ValueError('ambiguous observation dates')
        by.append(dict(zip(dates,bars)))
    days=sorted(set.intersection(*(set(b) for b in by)))
    rows=[];inversion=None
    with localcontext() as ctx:
        ctx.prec=48
        base=[D(b[days[0]]['close']) for b in by] if days else []
        for day in days:
            observed=[b[day] for b in by]
            prices=[D(b['close']) for b in observed]
            if any(not p.is_finite() or p<=0 for p in prices):raise ValueError('invalid stored close')
            terms={k:weights[k]*p for k,p in zip(keys,prices)}
            value=(sum(terms.values())+offset if mode=='linear' else terms[keys[0]]/terms[keys[1]] if mode=='ratio' else None)
            rows.append(dict(day=day,value=fmt(value),rebased={k:fmt(100*p/b) for k,p,b in zip(keys,prices,base)},
                terms={k:fmt(v) for k,v in terms.items()},
                evidence=[dict(instrument=k,close=b['close'],fetched_at=b['fetched_at'],source=r['source']) for k,b,r in zip(keys,observed,results)]))
        if days and solve_for is not None:
            other=sum(weights[k]*D(b[days[-1]]['close']) for k,b in zip(keys,by) if k!=solve_for)
            required=(target-offset-other)/weights[solve_for]
            inversion=dict(instrument=solve_for,target=fmt(target),observation_day=days[-1],required_price=fmt(required) if required>0 else None,
                reason=None if required>0 else 'nonpositive algebraic price',method='Other selected closes held fixed; algebraic identity, not forecast.')
    return seal(dict(mode=mode,assumptions=dict(mode=mode,coefficients={k:str(v) for k,v in weights.items()},offset=str(offset),solve_for=solve_for,target=None if target is None else str(target)),
        instruments=keys,rows=rows,inversion=inversion,coverage=[dict(instrument=k,observations=len(b),common=len(days)) for k,b in zip(keys,by)],
        common_days=len(days),state='derived' if days else 'unavailable',
        method='Exact common stored close dates only; no forward fill. Rebased values start at 100. Linear expressions use quoted price units; no inferred FX, contract multipliers, cash P&L, or portfolio holdings. Latest stored revisions; no point-in-time or execution guarantee.'))


def financial_history(rows, facts):
    """Reported valuation observations and exact filing/acquisition event evidence.

    A period end is not an announcement date. Missing publish dates remain
    unknown; acquisition events are explicitly not earnings-release events.
    """
    with localcontext() as ctx:
        ctx.prec=48
        vals=[];events={};earnings={}
        for f in facts:
            stamp=datetime.fromisoformat(f['observed_at'])
            if stamp.utcoffset() is None:raise ValueError('missing acquisition timezone')
            acquired=stamp.astimezone(IST).date().isoformat()
            if f['dataset']=='info' and f['metric'] in ('pe','pb','eps'):
                vals.append(dict(metric=f['metric'],value=f['value'],day=acquired,source=f['source'],observed_at=f['observed_at'],version=f['version'],unit=f['unit']))
            if f['dataset'] in ('income_stmt','quarterly_income_stmt') and f['metric'] in ('Basic EPS','Net Income','Total Revenue','Operating Income'):
                earnings.setdefault((f['dataset'],f['period']),[]).append(f)
            pub=f['published_day']
            for kind,day in [('acquisition',acquired)]+([('reported_publication',pub)] if pub else []):
                k=(kind,day,f['dataset'],f['period'])
                events.setdefault(k,[]).append(f)
        bands=[]
        for metric in ('pe','pb'):
            observations=[v for v in vals if v['metric']==metric]
            sources={(v['source'],v['unit']) for v in observations}
            comparable=len(sources)==1 and all(source and unit=='ratio' for source,unit in sources)
            # Normalized aware datetimes compare by instant, even when the
            # inputs retain different UTC-offset spellings for provenance.
            grouped={}
            for v in observations:
                grouped.setdefault(datetime.fromisoformat(v['observed_at']),[]).append(v)
            sample=[]
            if comparable:
                for group in grouped.values():
                    if len(group)!=1:continue
                    try:value=D(str(group[0]['value']))
                    except DecimalException:continue
                    if value.is_finite():sample.append(value)
            positive=sorted(value for value in sample if value>0)
            def quantile(p):
                if not positive:return None
                pos=D(len(positive)-1)*D(p);i=int(pos);w=pos-i
                return positive[i]*(1-w)+positive[min(i+1,len(positive)-1)]*w
            enough=len(positive)>=4
            reason=(None if enough else 'incompatible or unknown ratio units/source' if observations and not comparable
                    else 'at least four positive unambiguous reported ratio observations required')
            bands.append(dict(metric=metric,observations=len(observations),comparable_observations=len(sample),
                positive_observations=len(positive),low=fmt(quantile('.25')) if enough else None,
                median=fmt(median(positive)) if enough else None,high=fmt(quantile('.75')) if enough else None,reason=reason))
        observed={r['day']:r for r in rows};days=sorted(observed)
        timeline=[]
        for (kind,day,dataset,period),refs in sorted(events.items()):
            # Same-day bar may precede an intraday release; strict after day only.
            before=[d for d in days if d<day];after=[d for d in days if d>day]
            previous=observed[before[-1]] if before else None
            future=[observed[d] for d in after[:20]]
            path=[dict(day=b['day'],close=b['close'],fetched_at=b['fetched_at'],relative_pct=fmt(100*(D(b['close'])/D(previous['close'])-1)) if previous else None) for b in future]
            timeline.append(dict(kind=kind,event_day=day,dataset=dataset,period=period,references=refs,
                pre_event=previous,same_day=observed.get(day),after=path,observations_after=len(path),
                status='retrospective' if previous and path else 'insufficient_observations'))
        return seal(dict(valuations=sorted(vals,key=lambda v:(v['day'],v['observed_at'],v['metric'])),bands=bands,
            earnings=[dict(dataset=d,period=p,facts=v) for (d,p),v in sorted(earnings.items())],events=timeline,
            method='Reported P/E and P/B valuation ratio bands (positive sample quartiles, at least four observations); not price targets. EPS/financial units may be unknown. Events distinguish acquisition and reported publication; strictly prior/after dates, same-day direction unknown. Retrospective latest price revisions, calendar/corporate actions unverified; no causal or point-in-time claim.'))


def transaction_cost(assumptions):
    """Explicit hypothetical charges, not current broker statutory tariff."""
    keys={'side','quantity','reference_price','fill_price','brokerage','charges_pct','extra_cost'}
    if not isinstance(assumptions,dict) or set(assumptions)!=keys or assumptions['side'] not in ('BUY','SELL'):
        raise ValueError('invalid cost assumptions')
    qty=assumptions['quantity']
    if type(qty) is not int or not 1<=qty<=1000000:raise ValueError('invalid quantity')
    ref=decimal(assumptions['reference_price'],'.0001',10000000);fill=decimal(assumptions['fill_price'],'.0001',10000000)
    fee=decimal(assumptions['brokerage'],0,1000000000);pct=decimal(assumptions['charges_pct'],0,100);extra=decimal(assumptions['extra_cost'],0,1000000000)
    from gb_backend.execution.transaction_cost import fill_cost, slippage_bps
    schedule={'source':'User-authored hypothetical scenario; not a tariff',
              'effective_from':'not_applicable_hypothetical',
              'rules':{'brokerage':{'flat':fee},'other':{'pct':pct,'sides':['SELL']}}}
    costs=fill_cost(schedule,assumptions['side'],qty,fill)
    bps=slippage_bps(assumptions['side'],ref,fill)
    sign=D(1) if assumptions['side']=='BUY' else D(-1)
    slippage=sign*(fill-ref)*qty
    return seal(dict(assumptions=assumptions,turnover=fmt(costs['turnover']),signed_slippage=fmt(slippage),slippage_bps=fmt(bps),
        brokerage=fmt(costs['components']['brokerage']),assumed_charges=fmt(costs['components']['other']),extra_cost=fmt(extra),
        total_cost=fmt(slippage+costs['total']+extra),unknown_components=costs['unknown']+['gst'],
        schedule_source=costs['source'],actual_fees=None,actual_fill=None,
        method='User-supplied hypothetical fill. Canonical schedule math computes brokerage and generic sell charge; other statutory charges are unknown, not zero. Total includes signed adverse slippage and explicit additional cost only. Not a verified fill, current statutory tariff, or broker invoice.'))


def execution_quality(chart, reference_prices, *, timing_receipt=None):
    """Selected run evidence only; no external broker lookup or fabricated fees.

    Benchmarks are explicitly user-authored prices for each exact fill ID.
    A missing side or benchmark stays unavailable, and gross turnover is not P&L.
    """
    mode=chart['execution_mode'];source=chart['marker_source']
    if mode not in ('paper','live') or not isinstance(reference_prices,dict) or len(reference_prices)>40:
        raise ValueError('invalid run benchmark scope')
    from gb_backend.execution.retained_run_evidence import retained_marker_source,PROVIDERS
    evidence=chart.get("execution_evidence")
    qualified=retained_marker_source(evidence,chart["run_id"]) if mode=="live" else None
    named_sources={provider+"_order_trade_observation" for provider in PROVIDERS}
    actual=mode=="live" and source in named_sources
    synthetic=mode=="paper" and source=="paper_model_ledger"
    markers=chart.get("markers",[]) if actual or synthetic else []
    if not isinstance(markers,list) or len(markers)>400:raise ValueError("fill projection bound")
    observed={}
    if actual:
        # The legacy chart envelope may label all broker markers Groww.
        # Do not trust that label for this report; only the exact run route
        # and the validated individual retained broker markers qualify it.
        route=chart.get("route_binding")
        providers=route.get("providers") if isinstance(route,dict) else None
        if (qualified is None or source not in (qualified,"groww_order_trade_observation")
                or not isinstance(providers,dict) or providers.get("execution_account_id")!=evidence["execution_provider"]
                or not isinstance(evidence.get("account_id"),str) or route.get("execution_account_id")!=evidence["account_id"]):
            raise ValueError("invalid retained execution source")
        raw=evidence.get("markers")
        if not isinstance(raw,list):raise ValueError("invalid retained fill evidence")
        for fill in raw:
            if not isinstance(fill,dict) or fill.get("source")!=qualified:
                raise ValueError("retained fill source mismatch")
            ident=fill["binding_id"]+":"+fill["fill_id"]
            if ident in observed:raise ValueError("duplicate retained fill")
            observed[ident]=fill
        if (len(markers)!=min(len(raw),400) or chart.get("markers_truncated") is not (len(raw)>400)):
            raise ValueError("retained marker coverage mismatch")
        expected=raw[-400:]
        for marker,fill in zip(markers,expected):
            stamp=datetime.fromisoformat(fill["timestamp"])
            if (not isinstance(marker,dict) or stamp.utcoffset() is None
                    or marker.get("id")!=fill["binding_id"]+":"+fill["fill_id"] or marker.get("source")!=qualified
                    or type(marker.get("quantity")) is not int or marker["quantity"]!=fill["quantity"]
                    or marker.get("time_ms")!=int(stamp.timestamp()*1000)
                    or decimal(marker.get("premium"),".0001",10000000)!=decimal(fill["premium"],".0001",10000000)):
                raise ValueError("retained marker identity mismatch")
        source=qualified
    ids={m['id'] for m in markers}
    if set(reference_prices)-ids:raise ValueError('benchmark outside selected run fills')
    benchmarks={k:decimal(v,'.0001',10000000) for k,v in reference_prices.items()}
    rows=[];total=D(0);covered_notional=D(0);cost=D(0)
    for marker in markers:
        quantity=marker['quantity'];premium=decimal(marker['premium'],'.0001',10000000)
        if type(quantity) is not int or quantity<=0:raise ValueError('invalid fill quantity')
        notional=premium*quantity;total+=notional
        side=observed.get(marker['id'],{}).get('side')
        ref=benchmarks.get(marker['id']);slippage=bps=None
        if ref is not None and side in ('buy','sell'):
            sign=D(1) if side=='buy' else D(-1)
            from gb_backend.execution.transaction_cost import slippage_bps
            slippage=sign*(premium-ref)*quantity;bps=slippage_bps(side.upper(),ref,premium)
            covered_notional+=ref*quantity;cost+=slippage
        rows.append(dict(id=marker['id'],contract=marker['contract_label'],time_ms=marker['time_ms'],source=marker['source'],
            quantity=quantity,premium=fmt(premium),notional=fmt(notional),side=side,reference_price=fmt(ref),
            reference_source='user_authored' if ref is not None else None,slippage=fmt(slippage),slippage_bps=fmt(bps),actual_fees=None))
    return seal(dict(run_id=chart['run_id'],execution_mode=mode,version=chart['version'],source=source,
        state='actual_selected_fills' if actual else 'simulated_selected_fills' if synthetic else 'unavailable',rows=rows,
        gross_turnover=fmt(total) if rows else None,benchmarked_fills=sum(r['slippage'] is not None for r in rows),
        benchmarked_reference_notional=fmt(covered_notional) if covered_notional else None,
        signed_slippage=fmt(cost) if covered_notional else None,weighted_slippage_bps=fmt(cost/covered_notional*10000) if covered_notional else None,
        actual_fees=None,markers_truncated=chart['markers_truncated'],
        **({'timing_receipt':timing_receipt} if actual and timing_receipt is not None else {}),
        method='Exact selected owner run fill projection. Actual and simulated evidence never mixed. Benchmarks are user-authored, not verified arrival prices. Actual fees and net execution cost unavailable; notional is not P&L. Truncated fills are not whole-run totals.'))
