"""Historical liquidity and mean-reversion features adapted from GB-QAI v4."""
from decimal import Decimal as D, localcontext
from .gb_ai_regime import CALC_CONTEXT, validated_observations

MAX_BARS = 120


def swing_annotations(rows,*,intraday=False):
    """Confirmed two-sided swings, with no prediction beyond the supplied snapshot."""
    highs=[D(str(r['high'])) for r in rows]
    lows=[D(str(r['low'])) for r in rows]
    stamp='start_ms' if intraday else 'day'
    annotations=[]
    for i in range(2,len(rows)-2):
        neighbors=(i-2,i-1,i+1,i+2)
        for kind,series,test in (
                ('swing_high',highs,lambda a,b:a>b),('swing_low',lows,lambda a,b:a<b)):
            if all(test(series[i],series[j]) for j in neighbors):
                annotations.append(dict(kind=kind,**{stamp:rows[i][stamp]},confirmed_by=rows[i+2][stamp],
                                        price=format(series[i].quantize(D('0.0001')),'f'),
                                        basis='closed_candle_ohlc' if intraday else 'historical_ohlc'))
    return annotations[-12:]


def structure(rows, today=None, *, regime=None):
    if not isinstance(rows,(list,tuple)) or len(rows)>MAX_BARS:
        raise ValueError('invalid structure observation bound')
    _,c,v,quality,digest=validated_observations(rows,today)
    if regime is not None and (not isinstance(regime,dict) or regime.get('observation_sha256')!=digest
            or regime.get('quality')!=quality or regime.get('live') is not False
            or regime.get('execution_eligible') is not False):
        raise ValueError('regime evidence does not match structure observations')
    result=dict(version='v5_structure_v1',observation_receipt_version=2,execution_eligible=False,live=False,observation_sha256=digest,
                observations=len(rows),quality=quality,metrics=dict(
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
        def mean(a):return sum(a,D(0))/len(a)
        def fmt(x):return format(x.quantize(D('0.0001')),'f')
        result['annotations']=swing_annotations(rows)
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
