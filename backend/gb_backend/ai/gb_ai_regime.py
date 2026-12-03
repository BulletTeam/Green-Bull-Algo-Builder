"""Instrument-only historical regime, adapted from GB-QAI v4 equity_regime_3state."""
from datetime import date, datetime
from decimal import Decimal as D, localcontext
from zoneinfo import ZoneInfo

MAX_REGIME_BARS = 252
IST = ZoneInfo('Asia/Kolkata')


def analyze(rows, today=None):
    today = today or datetime.now(IST).date()
    if len(rows) > MAX_REGIME_BARS:
        raise ValueError('too many regime observations')
    days, closes = [], []
    missing_volume = zero_volume = gaps = jumps = 0
    with localcontext() as ctx:
        ctx.prec = 40
        for row in rows:
            day = date.fromisoformat(row['day'])
            if day.isoformat() != row['day'] or day >= today or (days and day <= days[-1]):
                raise ValueError('invalid observation date')
            o,h,l,c = (D(str(row[k])) for k in ('open','high','low','close'))
            if not all(v.is_finite() and D('0.00000001') <= v < D('1e12') for v in (o,h,l,c)) or l>min(o,c) or h<max(o,c):
                raise ValueError('invalid OHLC')
            fetched = datetime.fromisoformat(row['fetched_at'])
            if fetched.utcoffset() is None or fetched.astimezone(IST).date()<day:
                raise ValueError('invalid fetch timestamp')
            if days:
                gaps += int((day-days[-1]).days>7)
                jumps += int(abs(c/closes[-1]-1)>=D('0.20'))
            if row.get('volume') is None:
                missing_volume += 1
            else:
                v = D(str(row['volume']))
                if not v.is_finite() or v<0 or v!=v.to_integral_value():
                    raise ValueError('invalid volume')
                zero_volume += int(v==0)
            days.append(day);closes.append(c)
        n=len(days)
        age=(today-days[-1]).days if n else None
        quality=dict(observations=n,first_day=days[0].isoformat() if n else None,
                     last_day=days[-1].isoformat() if n else None,calendar_age_days=age,
                     gaps_over_7_calendar_days=gaps,close_jumps_ge_20_pct=jumps,
                     missing_volume=missing_volume,zero_volume=zero_volume,
                     session_coverage_verified=False,corporate_actions_verified=False,
                     review_required=bool(gaps or jumps or missing_volume or zero_volume or (age is not None and age>7)))
        result=dict(version='v5_instrument_regime_v1',scope='instrument_only',status='insufficient_history',
                    regime=None,metrics=None,quality=quality,minimum_observations=120,
                    history_cap=MAX_REGIME_BARS,execution_eligible=False,live=False,
                    limitations=['Historical instrument regime, not a broad-market or benchmark regime.',
                                 'Calendar gaps and large moves are review flags, not proven data errors.',
                                 'No session calendar, adjustment verification, annualization or forecast.'])
        if n<120:
            return result
        def mean(v):return sum(v,D(0))/len(v)
        def sd(v):
            m=mean(v)
            return (sum((x-m)**2 for x in v)/(len(v)-1)).sqrt()
        def percentile(v,p):
            ordered=sorted(v);index=D(len(v)-1)*p;i=int(index)
            return ordered[i]+(ordered[min(i+1,len(v)-1)]-ordered[i])*(index-i)
        logs=[c.ln() for c in closes]
        returns=[b-a for a,b in zip(logs,logs[1:])]
        vols=[sd(returns[i-20:i]) for i in range(20,len(returns)+1)]
        vol=vols[-1];median=percentile(vols,D('0.50'));p70=percentile(vols,D('0.70'))
        window=200 if n>=200 else 120
        ma=mean(closes[-window:]);slope=mean(closes[-50:])/mean(closes[-60:-10])-1
        dd=closes[-1]/max(closes)-1;above=closes[-1]>ma
        if (not above and (vol>median*D('1.15') or dd<D('-0.10'))) or dd<D('-0.15'):
            regime='BEAR_VOLATILE'
        elif above and slope>0 and vol<=p70:
            regime='BULL_CALM'
        else:
            regime='CONSOLIDATION'
        def fmt(v):return format(v.quantize(D('0.0001')),'f')
        result.update(status='historical_regime',regime=regime,metrics=dict(
            ma_window=window,above_ma=above,ma=fmt(ma),slope50_pct=fmt(slope*100),
            log_vol20_pct=fmt(vol*100),log_vol_median_pct=fmt(median*100),
            log_vol_p70_pct=fmt(p70*100),drawdown_from_sample_peak_pct=fmt(dd*100)))
        return result
