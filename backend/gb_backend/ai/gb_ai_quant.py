"""Validated historical ports of GB-QAI v4 quantitative features.

Observation-based, never annualized or used as an execution signal.
"""
from decimal import Decimal as D, DecimalException, localcontext
from .instrument_research import summarize


def _mean(x):
    return sum(x, D(0))/len(x)


def _variance(x):
    m = _mean(x)
    return sum((v-m)**2 for v in x)/(len(x)-1)


def _fmt(x):
    return None if x is None else format(x.quantize(D('0.0001')), 'f')


def features(rows):
    if not isinstance(rows,(list,tuple)):
        raise ValueError('invalid quantitative history')
    try:
        summarize(rows)
        c,h,l=([D(str(row[field])) for row in rows] for field in ('close','high','low'))
    except (KeyError,TypeError,DecimalException) as exc:
        raise ValueError('invalid quantitative evidence') from exc
    if any(x<D('1e-8') for series in (c,h,l) for x in series):
        raise ValueError('quantitative price outside precision bounds')
    result = dict(variance_ratio5_60=None, trend90_r2=None,
                  trend90_log_slope_pct=None, true_range_ratio10_50=None,
                  contracting_ranges30=None, downside_deviation60_pct=None)
    with localcontext() as ctx:
        ctx.prec = 40
        n = len(c)
        if n >= 61:
            # v4 variance_ratio: overlapping q-step log returns / q * 1-step variance.
            log = [v.ln() for v in c[-61:]]
            r1 = [b-a for a,b in zip(log,log[1:])]
            rq = [b-a for a,b in zip(log,log[5:])]
            v1 = _variance(r1)
            if v1 > D('1e-18'):
                result['variance_ratio5_60'] = _fmt(_variance(rq)/(5*v1))
            # v4 downside_semidev, MAR=0, no annualization, full window required.
            returns = [b/a-1 for a,b in zip(c[-61:],c[-60:])]
            result['downside_deviation60_pct'] = _fmt(_mean([min(r,D(0))**2 for r in returns]).sqrt()*100)
        if n >= 90:
            # v4 trend_smoothness: OLS log price vs observation index, no 252-day assumption.
            y = [v.ln() for v in c[-90:]]
            x = [D(i)-D('44.5') for i in range(90)]
            ym = _mean(y)
            sxx = sum(v*v for v in x)
            syy = sum((v-ym)**2 for v in y)
            sxy = sum(a*(b-ym) for a,b in zip(x,y))
            if syy > D('1e-18'):
                result['trend90_r2'] = _fmt(min(D(1),max(D(0),sxy*sxy/(sxx*syy))))
                result['trend90_log_slope_pct'] = _fmt(100*sxy/sxx)
        if n >= 60:
            # v4 vcp_squeeze: simple average true ranges and three ten-observation ranges.
            tr = [max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,n)]
            baseline = _mean(tr[-50:])
            if baseline > 0:
                result['true_range_ratio10_50'] = _fmt(_mean(tr[-10:])/baseline)
            ranges = [max(h[i:i+10])-min(l[i:i+10]) for i in range(n-30,n,10)]
            result['contracting_ranges30'] = ranges[0]>ranges[1]>ranges[2]
    return result


def cost_sensitivity(periods):
    """Same frozen signals and open prices, alternate illustrative round-trip costs."""
    if not isinstance(periods,(list,tuple)) or len(periods)>1000:
        raise ValueError('invalid sensitivity period bound')
    normalized=[]
    for period in periods:
        if not isinstance(period,(list,tuple)) or len(period)!=3 or type(period[0]) is not bool:
            raise ValueError('invalid sensitivity period')
        active,entry,exit_=period
        try:
            entry,exit_=(D(str(v)) for v in (entry,exit_))
        except (DecimalException,ValueError,TypeError) as exc:
            raise ValueError('invalid sensitivity price') from exc
        if not all(v.is_finite() and D('1e-8')<=v<D('1e12') for v in (entry,exit_)):
            raise ValueError('invalid sensitivity price')
        normalized.append((active,entry,exit_))
    out = []
    with localcontext() as ctx:
        ctx.prec = 40
        for bps in (0,10,25,50):
            cost = D(bps)/10000
            rule = benchmark = D(1)
            for active,entry,exit_ in normalized:
                factor = exit_*(1-cost)/(entry*(1+cost))
                benchmark *= factor
                if active:
                    rule *= factor
                if max(rule,benchmark)>D('1e18'):
                    raise ValueError('sensitivity magnitude outside display bounds')
            out.append(dict(cost_bps_per_side=bps,rule_return_pct=_fmt(100*(rule-1)),
                            benchmark_return_pct=_fmt(100*(benchmark-1))))
    return out
