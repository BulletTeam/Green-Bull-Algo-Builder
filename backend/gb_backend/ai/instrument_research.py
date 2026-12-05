"""Descriptive daily research, never live prices, AI output or trading signals."""
from decimal import Decimal, InvalidOperation, localcontext
from datetime import date

MAX_BARS = 120


def _mean(values):
    return sum(values)/len(values)


def chart_sma_series(rows):
    """Same SMA arithmetic as descriptive research; sample-aligned overlay."""
    if len(rows)>MAX_BARS:raise ValueError('too many bars')
    closes=[Decimal(str(row['close'])) for row in rows]
    result=[]
    with localcontext() as ctx:
        ctx.prec=40
        for i,row in enumerate(rows):
            result.append(dict(day=row['day'],**{
                'sma'+str(k):format(_mean(closes[i+1-k:i+1]).quantize(Decimal('0.0001')),'f')
                if i+1>=k else None for k in (20,50)}))
    return result


def summarize(rows):
    if len(rows) > MAX_BARS:
        raise ValueError('too many bars')
    closes = []
    highs = []
    lows = []
    previous = None
    for row in rows:
        day = date.fromisoformat(row['day'])
        if previous is not None and day <= previous:
            raise ValueError('invalid day order')
        previous = day
        try:
            o,h,l,c = (Decimal(str(row[k])) for k in ('open','high','low','close'))
        except InvalidOperation:
            raise ValueError('invalid bar') from None
        if not all(v.is_finite() and 0<v<Decimal('1e12') for v in (o,h,l,c)) or l>min(o,c) or h<max(o,c):
            raise ValueError('invalid bar')
        closes.append(c);highs.append(h);lows.append(l)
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
                    range20_low=fmt(min(lows[-20:])) if n>=20 else None)
