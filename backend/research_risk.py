"""Descriptive risk metrics on bounded, validated daily observations."""
from decimal import Decimal as D, localcontext


def risk_metrics(rows):
    # Caller validates ordering, OHLC and bounds with instrument_research.summarize.
    with localcontext() as ctx:
        ctx.prec = 40
        close = [D(r['close']) for r in rows]
        high = [D(r['high']) for r in rows]
        low = [D(r['low']) for r in rows]
        def fmt(v):
            return None if v is None else format(v.quantize(D('0.0001')), 'f')
        def mean(v):
            return sum(v, D(0)) / len(v)
        returns = [b/a-1 for a,b in zip(close, close[1:])]
        vol = None
        if len(returns) >= 20:
            v = returns[-20:]
            m = mean(v)
            vol = (sum((x-m)**2 for x in v)/19).sqrt()*100
        peak = None
        drawdown = D(0)
        for p in close:
            peak = p if peak is None else max(peak,p)
            drawdown = max(drawdown,1-p/peak)
        atr = None
        if len(close) >= 15:
            tr = [max(high[i]-low[i],abs(high[i]-close[i-1]),abs(low[i]-close[i-1])) for i in range(1,len(close))]
            atr = mean(tr[:14])
            for t in tr[14:]:
                atr = (13*atr+t)/14
        mid = upper = lower = None
        if len(close) >= 20:
            v = close[-20:]
            mid = mean(v)
            sigma = mean([(p-mid)**2 for p in v]).sqrt()
            upper,lower = mid+2*sigma,mid-2*sigma
        return dict(atr14=fmt(atr),bollinger20_mid=fmt(mid),bollinger20_upper=fmt(upper),
                    bollinger20_lower=fmt(lower),return_volatility20_pct=fmt(vol),
                    sample_max_drawdown_pct=fmt(drawdown*100) if len(close)>=2 else None)
