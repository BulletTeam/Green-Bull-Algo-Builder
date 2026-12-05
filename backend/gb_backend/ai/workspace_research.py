"""Independent descriptive research on a single, bounded market snapshot."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal as D, localcontext
from itertools import groupby
from statistics import mean
from zoneinfo import ZoneInfo

from . import gb_ai_quant, gb_ai_regime, gb_ai_structure
from .instrument_research import MAX_BARS, summarize
from .research_risk import risk_metrics
from .research_evidence import evidence

WINDOWS = (20, 60, MAX_BARS)
TIMEFRAMES = ('daily', 'weekly')


def selection(timeframe, window):
    if timeframe not in TIMEFRAMES or type(window) is not int or window not in WINDOWS:
        raise ValueError('Invalid research timeframe or observation count')


def week(day):
    day = date.fromisoformat(day)
    return day - timedelta(days=day.weekday())


def weekly_bars(rows, today, capped):
    """Group only observed rows, omit the open and any left-truncated week."""
    current = week(today.isoformat())
    first = week(rows[0]['day']) if rows and capped else None
    result = []
    for monday, observations in groupby(rows, lambda row: week(row['day'])):
        if monday == first or monday >= current:
            continue
        bars = list(observations)
        volumes = [bar['volume'] for bar in bars]
        result.append(dict(day=bars[-1]['day'], open=bars[0]['open'], close=bars[-1]['close'],
                           high=max((r['high'] for r in bars), key=D),
                           low=min((r['low'] for r in bars), key=D),
                           volume=str(sum(map(int, volumes))) if None not in volumes else None,
                           fetched_at=max((r['fetched_at'] for r in bars), key=datetime.fromisoformat),
                           source_bars=len(bars)))
    return result


def fmt(value):
    return None if value is None else format(value, '.4f')


def technical(rows, metrics, quant):
    result = {key:metrics[key] for key in ('sma20', 'sma50', 'rsi14', 'change_5_observations_pct')}
    result.update(prior20_low=None, prior20_high=None, breakout=None,
                  trend90_log_slope_pct=quant['trend90_log_slope_pct'], trend90_r2=quant['trend90_r2'])
    if len(rows) >= 21:
        past = rows[-21:-1]
        low = min(D(row['low']) for row in past)
        high = max(D(row['high']) for row in past)
        close = D(rows[-1]['close'])
        state = 'above prior range' if close > high else 'below prior range' if close < low else 'inside prior range'
        result.update(prior20_low=str(low), prior20_high=str(high), breakout=state)
    return result


def volume_profile(rows):
    """Attribute each observed bar's volume to one of eight closing-price bins."""
    if not rows:
        return []
    prices = [D(r['close']) for r in rows]
    low, high = min(prices), max(prices)
    count = 1 if high == low else 8
    width = (high-low)/count
    bins = [dict(lower=str(low+i*width), upper=str(low+(i+1)*width), volume=0, known=0, missing=0)
            for i in range(count)]
    for row, price in zip(rows, prices):
        item = bins[min(count-1, int((price-low)/width)) if width else 0]
        if row['volume'] is None:
            item['missing'] += 1
        else:
            item['known'] += 1
            item['volume'] += int(row['volume'])
    for item in bins:
        item['volume'] = str(item['volume']) if item['known'] else None
    return bins


def time_cycles(rows, timeframe):
    groups = defaultdict(list)
    increments = []
    last = None
    for row in rows:
        day = date.fromisoformat(row['day'])
        close = D(row['close'])
        label = day.strftime('%a') if timeframe == 'daily' else day.strftime('%b')
        groups[label].append(100*(close/D(row['open'])-1))
        if last is not None:
            increments.append(close/last-1)
        last = close
    seasonal = [dict(bucket=label, count=len(values), mean_pct=fmt(mean(values)))
                for label,values in groups.items()]
    periodicity = []
    for lag in (1, 5, 20):
        xs, ys = increments[:-lag], increments[lag:]
        corr = None
        if len(xs) >= 10:
            a, b = mean(xs), mean(ys)
            xx = sum((x-a)**2 for x in xs)
            yy = sum((y-b)**2 for y in ys)
            if xx and yy:
                corr = sum((x-a)*(y-b) for x,y in zip(xs,ys))/(xx*yy).sqrt()
        periodicity.append(dict(lag=lag, pairs=len(xs), correlation=fmt(corr)))
    return dict(seasonality=seasonal, periodicity=periodicity)


def fuse(trend, facts, volume, cycle, volatility):
    evidence = dict(technical=trend['breakout'], financial=len(facts) or None,
                    volume=volume['volume_ratio5_50'], time=len(cycle['seasonality']) or None,
                    volatility=volatility['realized20_pct'])
    ratio = evidence['volume']
    participation = None
    if trend['breakout'] is not None and ratio is not None:
        relative = D(ratio)
        volume_state = 'above' if relative > 1 else 'below' if relative < 1 else 'at'
        participation = f"Close {trend['breakout']} with mean 5-bar volume {volume_state} its 50-bar mean."
    return dict(evidence=evidence, available=sum(v is not None for v in evidence.values()),
                price_volume=participation, regime=volatility['regime'],
                financial_datasets=sorted({f['dataset'] for f in facts}),
                seasonal_samples=sum(b['count'] for b in cycle['seasonality']))


def analyze(data, timeframe, window, *, today=None, history_capped=False):
    selection(timeframe, window)
    today = today or datetime.now(ZoneInfo('Asia/Kolkata')).date()
    daily = data['bars']
    facts = data.get('facts', [])
    with localcontext() as ctx:
        ctx.prec = 48
        bars = (weekly_bars(daily,today,history_capped) if timeframe == 'weekly' else daily)[-window:]
        metrics = summarize(bars)
        quant = gb_ai_quant.features(bars)
        regime = gb_ai_regime.analyze(bars, today)
        structure = gb_ai_structure.structure(bars, today, regime=regime)
        trend = technical(bars, metrics, quant)
        risk = risk_metrics(bars)
        volume = {k:structure['metrics'][k] for k in ('volume_ratio5_50','amihud60_scaled','mean_turnover_proxy60')}
        volume.update(profile=volume_profile(bars), missing=regime['quality']['missing_volume'],
                      zero=regime['quality']['zero_volume'], depth=None, order_flow=None)
        cycle = time_cycles(bars, timeframe)
        volatility = dict(realized20_pct=risk['return_volatility20_pct'], regime=regime['regime'],
                          range_ratio10_50=quant['true_range_ratio10_50'], distribution=regime['metrics'],
                          implied_volatility=None)
    # Fusion records which independent evidence supports each conclusion. It
    # cannot silently promote a missing component to a neutral/zero score.
    return dict(symbol=data['symbol'], exchange=data['exchange'], instrument=data['instrument'],
                source=data['source'], status=data['status'], timeframe=timeframe, window=window,
                bars=bars, as_of=bars[-1]['day'] if bars else None, live=False, execution_eligible=False,
                quality=regime['quality'], technical=trend, financial=facts, volume=volume, time=cycle,
                volatility=volatility, fusion=fuse(trend,facts,volume,cycle,volatility),
                advanced_evidence=evidence(bars,facts))


def intraday_cycles(rows):
    """Each sample is the observed open-to-close return of one index minute."""
    buckets = defaultdict(list)
    for row in rows:
        minute = int(row['minute']) % 1440
        bucket = minute - (minute - 555) % 30
        buckets[bucket].append(100*(D(row['close'])/D(row['open'])-1))
    return [dict(start=f'{minute//60:02}:{minute%60:02}', count=len(values),
                 mean_pct=fmt(mean(values)), min_pct=fmt(min(values)), max_pct=fmt(max(values)))
            for minute,values in sorted(buckets.items())]
