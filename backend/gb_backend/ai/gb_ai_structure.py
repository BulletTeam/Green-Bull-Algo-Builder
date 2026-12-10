"""Historical liquidity and mean-reversion features adapted from GB-QAI v4."""
from decimal import Decimal as D, localcontext
from .gb_ai_regime import analyze, CALC_CONTEXT

MAX_BARS = 120


def structure(rows, today=None, *, regime=None):
    if not isinstance(rows,(list,tuple)) or len(rows)>MAX_BARS:
        raise ValueError('too many observations')
    # A caller-supplied regime is a cache hint, never authority to skip raw
    # history validation or attach quality from a different observation set.
    quality=analyze(rows,today)['quality']
    if regime is not None and (
            not isinstance(regime,dict) or regime.get('quality')!=quality or
            regime.get('live') is not False or regime.get('execution_eligible') is not False):
        raise ValueError('mismatched regime evidence')
    result=dict(version='v5_structure_v1',execution_eligible=False,live=False,
                observations=len(rows),quality=quality,annotations=[],metrics=dict(
                    amihud60_scaled=None,mean_turnover_proxy60=None,volume_ratio5_50=None,
                    ou_beta60=None,ou_half_life_observations=None,ema50_log_deviation=None,
                    ema50_deviation_z=None),limitations=[
                        'Close times volume is a turnover proxy, not actual traded value or market depth.',
                        'Amihud needs 60 positive-volume returns; no missing values imputed.',
                        'EMA starts at first stored close; OU half-life is a fitted observation-based heuristic, not a stationarity test.',
                        'Swings require two stored observations on either side; confirmation is after the pivot day.',
                        'No verified corporate actions, session coverage, live quotes or trading recommendation.'])
    m=result['metrics'];n=len(rows)
    with localcontext(CALC_CONTEXT):
        c=[D(str(r['close'])) for r in rows]
        v=[None if r.get('volume') is None else D(str(r['volume'])) for r in rows]
        def mean(a):return sum(a,D(0))/len(a)
        def fmt(x):return format(x.quantize(D('0.0001')),'f')
        highs=[D(str(r['high'])) for r in rows]
        lows=[D(str(r['low'])) for r in rows]
        annotations=[]
        for i in range(2,n-2):
            neighbors=(i-2,i-1,i+1,i+2)
            for kind,series,test in (
                    ('swing_high',highs,lambda a,b:a>b),('swing_low',lows,lambda a,b:a<b)):
                if all(test(series[i],series[j]) for j in neighbors):
                    annotations.append(dict(kind=kind,day=rows[i]['day'],confirmed_by=rows[i+2]['day'],
                                            price=fmt(series[i]),basis='historical_ohlc'))
        result['annotations']=annotations[-12:]
        if n>=61 and all(x is not None and x>0 for x in v[-60:]):
            turnover=[p*q for p,q in zip(c[-60:],v[-60:])]
            ret=[abs(b/a-1) for a,b in zip(c[-61:],c[-60:])]
            m['amihud60_scaled']=fmt(mean([a/b for a,b in zip(ret,turnover)])*D('1e9'))
            m['mean_turnover_proxy60']=fmt(mean(turnover))
        if n>=50 and all(x is not None for x in v[-50:]):
            base=mean(v[-50:])
            if base>0:m['volume_ratio5_50']=fmt(mean(v[-5:])/base)
        if n>=110:
            logs=[p.ln() for p in c]
            ema=logs[0];alpha=D(2)/51;dev=[]
            for x in logs:
                ema+=alpha*(x-ema);dev.append(x-ema)
            w=dev[-61:];x=w[:-1];y=[b-a for a,b in zip(w,w[1:])]
            xm,ym=mean(x),mean(y)
            sxx=sum((a-xm)**2 for a in x)
            m['ema50_log_deviation']=fmt(w[-1])
            if sxx>D('1e-18'):
                beta=sum((a-xm)*(b-ym) for a,b in zip(x,y))/sxx
                m['ou_beta60']=fmt(beta)
                # Near-zero slope is numerically uninformative.
                if -1<beta<-D('1e-8'):
                    m['ou_half_life_observations']=fmt(-D(2).ln()/(1+beta).ln())
            wm=mean(w);var=sum((a-wm)**2 for a in w)/60
            if var>D('1e-18'):
                m['ema50_deviation_z']=fmt((w[-1]-wm)/var.sqrt())
    return result
