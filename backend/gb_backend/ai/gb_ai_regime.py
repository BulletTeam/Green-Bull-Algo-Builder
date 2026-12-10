"""Instrument-only historical regime, adapted from GB-QAI v4 equity_regime_3state."""
from datetime import date, datetime, timezone
from decimal import Context, Decimal as D, DecimalException, ROUND_HALF_EVEN, localcontext
from hashlib import sha256
import json
from zoneinfo import ZoneInfo

MAX_REGIME_BARS = 252
IST = ZoneInfo('Asia/Kolkata')
CALC_CONTEXT=Context(prec=40,rounding=ROUND_HALF_EVEN)


def _canonical_price(value):
    raw=format(value,'f')
    return raw.rstrip('0').rstrip('.') if '.' in raw else raw


def validated_observations(rows,today=None):
    """Shared bounded regime/structure input and normalized evidence identity."""
    if today is None:today=datetime.now(IST).date()
    if type(today) is not date:raise ValueError('invalid research date')
    if not isinstance(rows,(list,tuple)) or len(rows)>MAX_REGIME_BARS:
        raise ValueError('invalid regime observation bound')
    days,closes,volumes,source=[],[],[],[]
    missing_volume=zero_volume=gaps=jumps=0
    with localcontext(CALC_CONTEXT):
        for row in rows:
            try:
                day=date.fromisoformat(row['day'])
                fetched=datetime.fromisoformat(row['fetched_at'])
                o,h,l,c=(D(str(row[k])) for k in ('open','high','low','close'))
                v=None if row.get('volume') is None else D(str(row['volume']))
            except (KeyError,TypeError,ValueError,AttributeError,DecimalException) as exc:
                raise ValueError('invalid regime observation') from exc
            if day.isoformat()!=row['day'] or day>=today or (days and day<=days[-1]):
                raise ValueError('invalid observation date')
            if not all(x.is_finite() and D('0.00000001')<=x<D('1e12') for x in (o,h,l,c)) or l>min(o,c) or h<max(o,c):
                raise ValueError('invalid OHLC')
            if fetched.utcoffset() is None or not day<=fetched.astimezone(IST).date()<=today:
                raise ValueError('invalid fetch timestamp')
            if days:
                gaps+=int((day-days[-1]).days>7)
                jumps+=int(abs(c/closes[-1]-1)>=D('0.20'))
            if v is None:missing_volume+=1
            elif not v.is_finite() or not 0<=v<=D('1e18') or v!=v.to_integral_value():
                raise ValueError('invalid volume')
            else:zero_volume+=int(v==0)
            days.append(day);closes.append(c);volumes.append(v)
            basis=row.get('price_basis')
            if basis is not None and (not isinstance(basis,str) or not 1<=len(basis)<=64):
                raise ValueError('invalid price basis')
            source.append([day.isoformat(),fetched.astimezone(timezone.utc).isoformat(),
                           *[_canonical_price(x) for x in (o,h,l,c)],
                           None if v is None else str(int(v)),basis])
    n=len(days);age=(today-days[-1]).days if n else None
    review=bool(gaps or jumps or missing_volume or zero_volume)
    state=('no_observations' if age is None else 'stale_archive' if age>7 else
           'review_required' if review else 'historical_only')
    quality=dict(evidence_state=state,observations=n,first_day=days[0].isoformat() if n else None,
                 last_day=days[-1].isoformat() if n else None,calendar_age_days=age,
                 gaps_over_7_calendar_days=gaps,close_jumps_ge_20_pct=jumps,
                 missing_volume=missing_volume,zero_volume=zero_volume,
                 session_coverage_verified=False,corporate_actions_verified=False,
                 review_required=review or state=="stale_archive")
    digest=sha256(json.dumps([today.isoformat(),source],separators=(',',':'),allow_nan=False).encode()).hexdigest()
    return days,closes,volumes,quality,digest


def analyze(rows, today=None):
    days,closes,_,quality,digest=validated_observations(rows,today)
    n=len(days)
    with localcontext(CALC_CONTEXT):
        result=dict(version='v5_instrument_regime_v2',scope='instrument_only',observation_sha256=digest,status='insufficient_history',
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
