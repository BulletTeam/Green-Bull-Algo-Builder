"""Descriptive daily research, never live prices, AI output or trading signals."""
from decimal import Decimal, InvalidOperation, localcontext
from datetime import date
from .observed_speed import measure

MAX_BARS = 120


def _mean(values):
    return sum(values)/len(values)


def _validated_ohlc(rows,*,intraday=False):
    """One observation contract for the summary and chart indicators."""
    if not isinstance(rows,(list,tuple)) or len(rows)>MAX_BARS:
        raise ValueError('invalid bar history bound')
    previous=None
    closes=[];highs=[];lows=[]
    for row in rows:
        try:
            if intraday:
                day=row['start_ms']
                if type(day) is not int or day<946684800000 or day%60000:
                    raise ValueError('invalid candle timestamp')
            else:
                raw_day=row['day']
                day=date.fromisoformat(raw_day)
                if day.isoformat()!=raw_day:raise ValueError('invalid day')
            if previous is not None and day<=previous:
                raise ValueError('invalid day order')
            o,h,l,c=(Decimal(str(row[k])) for k in ('open','high','low','close'))
        except (InvalidOperation,KeyError,TypeError) as exc:
            raise ValueError('invalid bar') from exc
        if not all(v.is_finite() and 0<v<Decimal('1e12') for v in (o,h,l,c)) or l>min(o,c) or h<max(o,c):
            raise ValueError('invalid bar')
        closes.append(c);highs.append(h);lows.append(l);previous=day
    return closes,highs,lows


def chart_sma_series(rows):
    """Same validated input and SMA arithmetic as descriptive research."""
    closes,_,_=_validated_ohlc(rows)
    result=[]
    with localcontext() as ctx:
        ctx.prec=40
        for i,row in enumerate(rows):
            result.append(dict(day=row['day'],**{
                'sma'+str(k):format(_mean(closes[i+1-k:i+1]).quantize(Decimal('0.0001')),'f')
                if i+1>=k else None for k in (20,50)}))
    return result


def summarize(rows,*,intraday=False):
    closes,highs,lows=_validated_ohlc(rows,intraday=intraday)
    def fmt(n):
        return format(n.quantize(Decimal('0.0001')), 'f') if n is not None else None
    with localcontext() as ctx:
        ctx.prec=40
        n=len(closes)
        def change(k):
            return fmt((closes[-1]/closes[-1-k]-1)*100) if n>k else None
        def sma(k):
            return fmt(_mean(closes[-k:])) if n>=k else None
        rsi=None
        if n>=15:
            changes=[b-a for a,b in zip(closes,closes[1:])]
            gain=sum(max(x,Decimal(0)) for x in changes[:14])/14
            loss=sum(max(-x,Decimal(0)) for x in changes[:14])/14
            for x in changes[14:]:
                gain=(13*gain+max(x,Decimal(0)))/14
                loss=(13*loss+max(-x,Decimal(0)))/14
            rsi=fmt(Decimal(100)*gain/(gain+loss)) if gain+loss else None
        return dict(bar_count=n,latest_close=str(closes[-1]) if n else None,
                    last_observation_change_pct=change(1),change_5_observations_pct=change(5),
                    change_20_observations_pct=change(20),sma20=sma(20),sma50=sma(50),rsi14=rsi,
                    range20_high=fmt(max(highs[-20:])) if n>=20 else None,
                    range20_low=fmt(min(lows[-20:])) if n>=20 else None,
                    observed_speed=measure([(r['start_ms' if intraday else 'day'],c)
                                           for r,c in zip(rows,closes)],resolution='minute' if intraday else 'day'))
