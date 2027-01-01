"""Descriptive risk metrics on bounded, validated daily observations."""
from decimal import Decimal as D, DecimalException, localcontext, Context, ROUND_HALF_EVEN
from .instrument_research import MAX_BARS, _validated_ohlc


def _validated_hlc(rows):
    if not isinstance(rows,(list,tuple)) or len(rows)>MAX_BARS:
        raise ValueError("invalid risk history bound")
    if any(not isinstance(row,dict) for row in rows):
        raise ValueError("invalid risk observation")
    # Keep both evidence paths: dated archive OHLC and completed chart OHLC.
    # HLC-only callers supply ordered observations without a date identity.
    if any("start_ms" in row for row in rows):
        if any("day" in row for row in rows):
            raise ValueError("mixed risk observation scope")
        return _validated_ohlc(rows,intraday=True)
    if any("day" in row or "open" in row for row in rows):
        return _validated_ohlc(rows)
    close=[];high=[];low=[]
    for row in rows:
        try:c,h,l=(D(str(row[k])) for k in ("close","high","low"))
        except (DecimalException,KeyError,TypeError) as exc:
            raise ValueError("invalid risk observation") from exc
        if not all(v.is_finite() and 0<v<D("1e12") for v in (c,h,l)) or not l<=c<=h:
            raise ValueError("invalid risk observation")
        close.append(c);high.append(h);low.append(l)
    return close,high,low


def risk_metrics(rows):
    """Observed HLC risk; reject invalid inputs rather than emit risk numbers."""
    close,high,low=_validated_hlc(rows)
    try:return _calculate(close,high,low)
    except DecimalException as exc:
        raise ValueError("risk calculation outside numeric bounds") from exc


def _calculate(close,high,low):
    # Match the canonical summary regardless of the caller's Decimal context.
    with localcontext(Context(prec=40,rounding=ROUND_HALF_EVEN)):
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
        # Use observed closes, not interpolated sessions or intrabar extrema.
        # Equal highs reset the underwater duration; a new peak closes recovery.
        peak = None
        drawdown = D(0)
        underwater = longest = 0
        drawdowns = []
        for p in close:
            if peak is None or p >= peak:
                peak = p
                underwater = 0
            else:
                underwater += 1
                longest = max(longest, underwater)
            depth = 1-p/peak
            drawdowns.append(depth)
            drawdown = max(drawdown, depth)
        # Historical lower-tail statistics on simple observed returns, without
        # distribution assumptions. Require at least 20 intervals, and disclose
        # the actual tail size (only one observation at the minimum sample).
        tail = sorted(returns)[:(len(returns)+19)//20] if len(returns)>=20 else []
        downside = (mean([min(r,D(0))**2 for r in returns]).sqrt()*100
                    if len(returns)>=2 else None)
        ulcer = (mean([d*d for d in drawdowns]).sqrt()*100
                 if len(close)>=2 else None)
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
                    sample_max_drawdown_pct=fmt(drawdown*100) if len(close)>=2 else None,
                    current_drawdown_pct=fmt(drawdowns[-1]*100) if len(close)>=2 else None,
                    current_underwater_observations=underwater if len(close)>=2 else None,
                    longest_underwater_observations=longest if len(close)>=2 else None,
                    ulcer_index_pct=fmt(ulcer),
                    downside_deviation_pct=fmt(downside),
                    lower_tail_5pct_boundary_return_pct=fmt(tail[-1]*100) if tail else None,
                    lower_tail_5pct_mean_return_pct=fmt(mean(tail)*100) if tail else None,
                    lower_tail_observations=len(tail) if tail else None,
                    return_observations=len(returns) if returns else None)
