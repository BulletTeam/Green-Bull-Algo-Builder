"""Independent descriptive research on a single, bounded market snapshot."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal as D, localcontext
from itertools import groupby
from statistics import mean, median
from zoneinfo import ZoneInfo

from . import gb_ai_quant, gb_ai_regime, gb_ai_structure, trend_genesis
from .instrument_research import MAX_BARS, summarize
from .research_risk import risk_metrics
from .research_evidence import evidence
from .market_workbench import financial_history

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
    trend_genesis.validate(rows)
    if type(today) is not date:raise ValueError("invalid weekly research day")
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
                           source_bars=len(bars),
                           price_basis=(bars[0].get("price_basis") or "unknown")
                           if len({r.get("price_basis") or "unknown" for r in bars})==1 else "mixed"))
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


def compact_history(rows):
    """Lossless rectangular representation of the exact source observations.

    Missing optional fields differ from explicit null. Preserve that distinction
    so an exported snapshot can be reconstructed and checked against its digest.
    """
    columns=sorted({k for row in rows for k in row})
    missing={}
    result=[]
    for i,row in enumerate(rows):
        absent=[j for j,k in enumerate(columns) if k not in row]
        if absent:missing[str(i)]=absent
        result.append([row.get(k) for k in columns])
    return dict(columns=columns,rows=result,absent_columns=missing)


def fundamental_evidence(latest, history, bars):
    """Reported period comparisons; no financial unit/date inference."""
    coverage={}
    for row in latest:
        group=coverage.setdefault(row["dataset"],dict(facts=0,missing_unit=0,missing_publication=0,periods=set(),sources=set()))
        group["facts"]+=1
        group["missing_unit"]+=int(not row.get("unit"))
        group["missing_publication"]+=int(not row.get("published_day"))
        if row.get("period"):group["periods"].add(row["period"])
        if row.get("source"):group["sources"].add(row["source"])
    coverage={key:dict(value,periods=sorted(value["periods"]),sources=sorted(value["sources"]))
              for key,value in coverage.items()}
    selected=[]
    truncated=[]
    growth=[]
    if history is not None:
        # Keep the report bounded, with exact selected evidence. Valuation
        # observations are acquisition-dated; statements are period-dated.
        groups=defaultdict(list)
        for row in history["facts"]:groups[(row["dataset"],row["metric"])].append(row)
        for (dataset,metric),items in sorted(groups.items()):
            # Statements are ordered by reporting period, not acquisition time.
            # A recent revision of an old statement cannot hide newer periods.
            # Keep simultaneous conflicting revisions as ambiguous evidence.
            def acquired(row):
                stamp=datetime.fromisoformat(row["observed_at"])
                if stamp.utcoffset() is None:raise ValueError("missing financial acquisition timezone")
                return stamp
            ordered=sorted(items,key=lambda r:(acquired(r),r["period"],str(r.get("source")),str(r.get("version")),str(r["value"])),reverse=True)
            grouped={}
            for row in ordered:
                key=(acquired(row),row["source"]) if dataset=="info" else (row["period"],row["source"])
                group=grouped.setdefault(key,[])
                if not group or acquired(row)==acquired(group[0]):
                    if row not in group:group.append(row)
            if dataset=="info":
                candidates=[r for group in grouped.values() for r in group]
            else:
                candidates=sorted((r for group in grouped.values() for r in group),
                                  key=lambda r:(r["period"],acquired(r),str(r.get("source")),str(r.get("version")),str(r["value"])),reverse=True)
            limit=8 if dataset=="info" else 4
            sample=candidates[:limit]
            if len(candidates)>limit:truncated.append(dict(dataset=dataset,metric=metric))
            selected.extend(sample)
            if dataset=="info":continue
            periods=sorted({r["period"] for r in candidates},reverse=True)
            if len(periods)<2:continue
            current_group=[r for r in candidates if r["period"]==periods[0]]
            prior_group=[r for r in candidates if r["period"]==periods[1]]
            current,prior=current_group[0],prior_group[0]
            ambiguous=len(current_group)!=1 or len(prior_group)!=1
            same=(not ambiguous and current.get("unit") and current["unit"]==prior.get("unit")
                  and current.get("source") and current["source"]==prior.get("source"))
            delta=pct=None
            if same:
                x,y=D(current["value"]),D(prior["value"])
                if x.is_finite() and y.is_finite():
                    delta=fmt(x-y)
                    pct=fmt(100*(x/y-1)) if y>0 else None
            growth.append(dict(dataset=dataset,metric=metric,current=current,prior=prior,
                               current_candidates=len(current_group),prior_candidates=len(prior_group),
                               absolute_change=delta,change_pct=pct,
                               reason="ambiguous_period_revision_or_source" if ambiguous else None if pct is not None else "nonpositive_prior_or_incompatible_period_unit_source"))
    details=financial_history(bars,selected) if selected else None
    # Full filing/acquisition replay remains the existing financial-history
    # tool. Here retain at most eight most recent event paths plus exact inputs.
    events=details["events"] if details else []
    return dict(status="historical_facts" if selected else "latest_only" if latest else "unavailable",
                coverage=coverage,latest_fact_count=len(latest),history_fact_count=len(selected),
                history_source_truncated=history["truncated"] if history is not None else [],
                report_truncated=truncated,history=compact_history(selected),period_changes=growth,
                valuation_bands=details["bands"] if details else [],
                valuations=details["valuations"] if details else [],
                recent_events=events[-8:],event_count=len(events),
                method="Latest retained facts and bounded earlier reporting periods or acquisition observations. Period changes compare the two newest distinct reporting periods with unambiguous latest revisions, matching source and explicit units; percentage change requires positive prior value. Event replay is retrospective, not an announcement-time or causal claim.")


def participation(rows):
    """Observed volume by close direction, not buyer/seller aggressor flow."""
    groups={k:dict(direction=k,observations=0,known=0,missing=0,volume=0)
            for k in ("up","down","flat","no_prior")}
    previous=None
    for row in rows:
        close=D(row["close"])
        direction="no_prior" if previous is None else "up" if close>previous else "down" if close<previous else "flat"
        item=groups[direction];item["observations"]+=1
        if row.get("volume") is None:item["missing"]+=1
        else:
            item["known"]+=1
            item["volume"]+=int(row["volume"])
        previous=close
    for item in groups.values():
        item["volume"]=str(item["volume"]) if item["known"] else None
    return list(groups.values())


def time_cycles(rows, timeframe):
    groups = defaultdict(list)
    increments = []
    durations = defaultdict(int)
    last = None
    last_day = None
    for row in rows:
        day = date.fromisoformat(row['day'])
        close = D(row['close'])
        label = day.strftime('%a') if timeframe == 'daily' else day.strftime('%b')
        groups[label].append(100*(close/D(row['open'])-1))
        if last is not None:
            increments.append(close/last-1)
            durations[(day-last_day).days]+=1
        last = close;last_day=day
    seasonal=[]
    for label,values in groups.items():
        avg=mean(values);n=len(values)
        sd=(sum((v-avg)**2 for v in values)/(n-1)).sqrt() if n>=2 else None
        seasonal.append(dict(bucket=label,count=n,mean_pct=fmt(avg),median_pct=fmt(median(values)),
                             minimum_pct=fmt(min(values)),maximum_pct=fmt(max(values)),std_pct=fmt(sd),
                             positive=sum(v>0 for v in values),zero=sum(v==0 for v in values),
                             negative=sum(v<0 for v in values),
                             sample_state="descriptive" if n>=10 else "small_sample"))
    periodicity = []
    for lag in (1, 5, 10, 20):
        xs, ys = increments[:-lag], increments[lag:]
        corr = None
        if len(xs) >= 10:
            a, b = mean(xs), mean(ys)
            xx = sum((x-a)**2 for x in xs)
            yy = sum((y-b)**2 for y in ys)
            if xx and yy:
                corr = sum((x-a)*(y-b) for x,y in zip(xs,ys))/(xx*yy).sqrt()
        periodicity.append(dict(lag=lag, pairs=len(xs), correlation=fmt(corr),
                                state="descriptive" if corr is not None else "insufficient_or_constant"))
    return dict(seasonality=seasonal, periodicity=periodicity,return_observations=len(increments),
                interval_durations=[dict(calendar_days=k,count=v) for k,v in sorted(durations.items())],
                method="Observed open-to-close returns by weekday or last-observation month; close-to-close autocorrelation uses observation lags, not verified session intervals. Small samples, dependence, missing sessions and multiple comparisons limit interpretation. No periodic forecast.")


def fuse(trend, facts, volume, cycle, volatility, *, genesis=None, financial=None):
    readings = dict(technical=trend['breakout'], financial=len(facts) or None,
                    volume=volume['volume_ratio5_50'], time=len(cycle['seasonality']) or None,
                    volatility=volatility['realized20_pct'])
    ratio = readings['volume']
    participation = None
    if trend['breakout'] is not None and ratio is not None:
        relative = D(ratio)
        volume_state = 'above' if relative > 1 else 'below' if relative < 1 else 'at'
        participation = f"Close {trend['breakout']} with mean 5-bar volume {volume_state} its 50-bar mean."
    return dict(evidence=readings, available=sum(v is not None for v in readings.values()),
                price_volume=participation, regime=volatility['regime'],
                financial_datasets=sorted({f['dataset'] for f in facts}),
                seasonal_samples=sum(b['count'] for b in cycle['seasonality']),
                engine_states=dict(technical=(genesis or {}).get("status","unavailable"),
                                   financial=(financial or {}).get("status","unavailable"),
                                   participation="reported_volume" if any(x["known"] for x in volume.get("profile",[])) else "unavailable",
                                   cycle="descriptive" if cycle["seasonality"] else "unavailable",
                                   volatility=volatility.get("regime_status","unavailable")),
                historical_outcomes=(genesis or {}).get("event_counts"),
                method="Independent evidence inventory, not a composite score or probability. Different windows, sources and reporting dates are retained. No strategy, entry/exit recommendation or order authorization.")


def analyze(data, timeframe, window, *, today=None, history_capped=False):
    selection(timeframe, window)
    today = today or datetime.now(ZoneInfo('Asia/Kolkata')).date()
    daily = data['bars']
    if type(today) is not date:raise ValueError('invalid research day')
    # Validate the complete source before weekly reduction or window slicing;
    # invalid omitted observations must not disappear inside an aggregate.
    if any(date.fromisoformat(row['day'])>=today for row in daily):
        raise ValueError('research requires completed observations before research day')
    if timeframe=='daily':trend_genesis.validate(daily)
    facts = data.get('facts', [])
    with localcontext() as ctx:
        ctx.prec = 48
        full = weekly_bars(daily,today,history_capped) if timeframe == 'weekly' else daily
        bars = full[-window:]
        metrics = summarize(bars)
        quant = gb_ai_quant.features(bars)
        regime = gb_ai_regime.analyze(bars, today)
        structure = gb_ai_structure.structure(bars, today, regime=regime)
        trend = technical(bars, metrics, quant)
        genesis = trend_genesis.analyze(full,history_capped=history_capped)
        genesis["source_history"]=compact_history(full)
        financial = fundamental_evidence(facts,data.get("financial_history"),daily)
        risk = risk_metrics(bars)
        volume = {k:structure['metrics'][k] for k in ('volume_ratio5_50','amihud60_scaled','mean_turnover_proxy60')}
        volume.update(profile=volume_profile(bars), missing=regime['quality']['missing_volume'],
                      zero=regime['quality']['zero_volume'], direction_groups=participation(bars),
                      depth=None, order_flow=None,
                      direction_method="Reported volume grouped by close relative to prior close; not signed order flow, market depth or executed value.")
        cycle = time_cycles(bars, timeframe)
        ratio=quant['true_range_ratio10_50']
        range_state=None if ratio is None else "expanded" if D(ratio)>1 else "contracted" if D(ratio)<1 else "unchanged"
        volatility = dict(realized20_pct=risk['return_volatility20_pct'], regime=regime['regime'],
                          regime_status=regime['status'],range_ratio10_50=ratio,range_state=range_state,
                          contracting_ranges30=quant['contracting_ranges30'],variance_ratio5_60=quant['variance_ratio5_60'],
                          downside_deviation60_pct=quant['downside_deviation60_pct'],risk=risk,
                          distribution=regime['metrics'],implied_volatility=None,
                          implied_volatility_status="not_available_in_daily_equity_source",
                          method="Observation-based realized volatility, drawdown, ATR, bands and historical instrument regime; no annualization or inferred contract IV.")
        advanced=evidence(bars,facts)
    return dict(symbol=data['symbol'], exchange=data['exchange'], instrument=data['instrument'],
                source=data['source'], status=data['status'], timeframe=timeframe, window=window,
                bars=bars, as_of=bars[-1]['day'] if bars else None, live=False, execution_eligible=False,
                quality=regime['quality'], technical=trend,trend_genesis=genesis,financial=facts,
                fundamental_evidence=financial,volume=volume,time=cycle,volatility=volatility,
                fusion=fuse(trend,facts,volume,cycle,volatility,genesis=genesis,financial=financial),
                advanced_evidence=advanced)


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


def intraday_cycle_evidence(rows,calendar,segment):
    """Gap-aware intraday cycle analysis over the full selected archive window.

    Reviewed session boundaries take precedence. Unknown calendars are kept
    separate and nominal minute labels are not certified exchange sessions.
    No interpolation, cross-session return or inferred missing-volume zero.
    """
    from datetime import date,timedelta
    epoch=date(1970,1,1)
    if len(rows)>20*1440:raise ValueError("intraday evidence bound")
    sessions={};by_bucket=defaultdict(list);pairs=defaultdict(list);excluded=0
    previous=None
    with localcontext() as ctx:
        ctx.prec=48
        for row in rows:
            minute=row["minute"]
            if type(minute) is not int or (previous is not None and minute<=previous):
                raise ValueError("invalid intraday chronology")
            previous=minute
            day=(epoch+timedelta(days=minute//1440)).isoformat()
            wall=minute%1440
            o,h,l,c=(D(str(row[k])) for k in ("open","high","low","close"))
            if any(not x.is_finite() or x<=0 or x>=D("1e12") for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:
                raise ValueError("invalid intraday OHLC")
            review=calendar.get((segment,day))
            spans=review["spans"] if review is not None and review["status"]=="open" else [] if review is not None else [(555,930)]
            span=next(((a,b) for a,b in spans if a<=wall<b),None)
            if span is None:
                excluded+=1;continue
            basis="reviewed" if review is not None else "nominal_unverified"
            session=sessions.setdefault(day,dict(day=day,calendar=basis,
                calendar_digest=review.get("evidence_digest") if review else None,
                expected=sum(b-a for a,b in spans) if review else None,
                rows={}))
            value=100*(c/o-1)
            v=row.get("volume")
            if v is not None and (type(v) is not int or v<0):raise ValueError("invalid intraday volume")
            session["rows"][wall]=(c,span)
            bucket=wall-(wall-span[0])%30
            by_bucket[(basis,bucket)].append((value,v,day))
        # Each close-to-close pair requires every intermediate minute in the
        # same session span. Missing minutes do not become longer-period returns.
        for session in sessions.values():
            points=session["rows"]
            for m,(close,span) in points.items():
                for lag in (1,5,15,30,60):
                    if m-lag<span[0]:continue
                    if all(x in points and points[x][1]==span for x in range(m-lag,m+1)):
                        pairs[(session["calendar"],lag)].append(100*(close/points[m-lag][0]-1))
        def distribution(values):
            n=len(values)
            avg=mean(values) if n else None
            sd=(sum((x-avg)**2 for x in values)/(n-1)).sqrt() if n>=2 else None
            return dict(count=n,mean_pct=fmt(avg),median_pct=fmt(median(values)) if n else None,
                        minimum_pct=fmt(min(values)) if n else None,maximum_pct=fmt(max(values)) if n else None,
                        std_pct=fmt(sd),positive=sum(x>0 for x in values),negative=sum(x<0 for x in values),
                        zero=sum(x==0 for x in values))
        buckets=[]
        for (basis,minute),items in sorted(by_bucket.items()):
            known=[v for _,v,_ in items if v is not None]
            buckets.append(dict(calendar=basis,start=f"{minute//60:02}:{minute%60:02}",
                sessions=len({day for _,_,day in items}),known_volume=len(known),missing_volume=len(items)-len(known),
                observed_volume=str(sum(known)) if known else None,**distribution([x for x,_,_ in items])))
        horizons=[dict(calendar=basis,lag_minutes=lag,**distribution(pairs[(basis,lag)]))
                  for basis in ("reviewed","nominal_unverified") for lag in (1,5,15,30,60)]
        coverage=[]
        # Include reviewed open/closed dates even if the source has zero rows.
        for (seg,day),review in sorted(calendar.items()):
            if seg!=segment or day in sessions:continue
            expected=sum(b-a for a,b in review["spans"]) if review["status"]=="open" else 0
            sessions[day]=dict(day=day,calendar="reviewed",calendar_digest=review.get("evidence_digest"),expected=expected,rows={})
        for day,session in sorted(sessions.items()):
            count=len(session["rows"]);expected=session["expected"]
            coverage.append(dict(day=day,calendar=session["calendar"],calendar_digest=session["calendar_digest"],
                observations=count,expected_minutes=expected,missing_minutes=expected-count if expected is not None else None))
    return dict(buckets=buckets,horizons=horizons,coverage=coverage,excluded_minutes=excluded,
                observed_minutes=sum(x["observations"] for x in coverage),
                method="Within reviewed session spans or explicitly unverified nominal spans; half-hour open-to-close distributions, exact contiguous same-span close-to-close horizons, source volume coverage. No gap filling or forecast.",
                live=False,execution_eligible=False)
