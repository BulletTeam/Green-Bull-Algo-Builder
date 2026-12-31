"""Independent descriptive research on a single, bounded market snapshot."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal as D, InvalidOperation, localcontext
from itertools import groupby
from statistics import mean, median
from zoneinfo import ZoneInfo

from . import gb_ai_quant, gb_ai_regime, gb_ai_structure, trend_genesis
from .instrument_research import MAX_BARS, summarize
from .research_risk import risk_metrics
from .research_evidence import evidence
from .market_workbench import financial_history

WINDOWS = (20, 60, MAX_BARS)
TIMEFRAMES = ('daily', 'weekly', 'monthly')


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
                           source_bars=len(bars),
                           price_basis=(bars[0].get("price_basis") or "unknown")
                           if len({r.get("price_basis") or "unknown" for r in bars})==1 else "mixed"))
    return result


def period_start(day, timeframe):
    if timeframe == 'weekly':
        return day - timedelta(days=day.weekday())
    if timeframe == 'monthly':
        return day.replace(day=1)
    raise ValueError('invalid calendar timeframe')


def period_end(start, timeframe):
    if timeframe == 'weekly':
        return start + timedelta(days=7)
    if timeframe == 'monthly':
        return (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    raise ValueError('invalid calendar timeframe')


def completed_periods(rows, calendar, timeframe, today):
    """Project only elapsed periods with one exact bar per explicitly reviewed open day."""
    from .research_evidence import canonical
    current = period_start(today, timeframe)
    bars, rejected = [], []
    for start, observations in groupby(rows, lambda row: period_start(date.fromisoformat(row['day']), timeframe)):
        finish = period_end(start, timeframe)
        if finish > current:
            continue
        sample = list(observations)
        keys = [(start + timedelta(days=i)).isoformat() for i in range((finish-start).days)]
        reviewed = [calendar.get(k) for k in keys]
        if any(not r or r.get('status') not in ('open', 'closed') or not r.get('source_review') for r in reviewed):
            rejected.append(dict(period_start=start.isoformat(), reason='calendar_unknown'))
            continue
        required = [k for k, r in zip(keys, reviewed) if r['status'] == 'open']
        if not required or required != [r['day'] for r in sample]:
            rejected.append(dict(period_start=start.isoformat(), reason='session_observations_mismatch'))
            continue
        basis = {r.get('price_basis') or 'unknown' for r in sample}
        if len(basis) != 1 or basis.intersection(('unknown','mixed')):
            rejected.append(dict(period_start=start.isoformat(), reason='unverified_price_basis'))
            continue
        volume = [r['volume'] for r in sample]
        bars.append(dict(day=sample[-1]['day'],period_start=start.isoformat(),
                         period_end=finish.isoformat(),coverage_state='complete_reviewed_sessions',
                         open=sample[0]['open'],close=sample[-1]['close'],high=max((r['high'] for r in sample),key=D),
                         low=min((r['low'] for r in sample),key=D),volume=str(sum(map(int,volume))) if None not in volume else None,
                         source_bars=len(sample),expected_sessions=len(required),price_basis=next(iter(basis)),
                         fetched_at=(max((r['fetched_at'] for r in sample),key=datetime.fromisoformat)
                                     if all(r.get('fetched_at') for r in sample) else None),
                         calendar_evidence_sha256=canonical(reviewed)[1],observation_evidence_sha256=canonical(sample)[1]))
    return bars, dict(completed=len(bars), rejected=rejected, current_period_start=current.isoformat(),
                      current_period_excluded=True, end_exclusive=True)


def contiguous_period_suffix(bars):
    """Do not compute a one-period return across an omitted period."""
    first = len(bars)
    for i in range(len(bars)-1,-1,-1):
        if i+1<len(bars) and (bars[i]['period_end'] != bars[i+1]['period_start'] or
                              bars[i]['price_basis'] != bars[i+1]['price_basis']):
            break
        first = i
    return bars[first:]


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
    if timeframe not in TIMEFRAMES or not isinstance(rows,(list,tuple)) or len(rows)>MAX_BARS:
        raise ValueError("invalid cycle observation scope")
    groups = defaultdict(list)
    durations = defaultdict(int)
    increments = []
    last = None
    previous_day = None
    for row in rows:
        try:
            observed_day=date.fromisoformat(row['day'])
            day=date.fromisoformat(row['period_start']) if timeframe=='monthly' else observed_day
            op,close=(D(str(row[k])) for k in ('open','close'))
        except (KeyError,TypeError,ValueError,InvalidOperation) as exc:
            raise ValueError("invalid cycle observation") from exc
        if (observed_day.isoformat()!=row['day'] or (previous_day is not None and observed_day<=previous_day)
                or (timeframe=='monthly' and (day.isoformat()!=row['period_start'] or day!=observed_day.replace(day=1)))
                or not all(x.is_finite() and 0<x<D('1e12') for x in (op,close))):
            raise ValueError("invalid cycle observation chronology or price")
        label = day.strftime('%a') if timeframe == 'daily' else day.strftime('%b')
        groups[label].append(100*(close/op-1))
        if last is not None:
            increments.append(close/last-1)
            # A calendar distance is an observed endpoint property, not a
            # reviewed expected-session count. Never insert synthetic sessions.
            durations[(observed_day-previous_day).days]+=1
        last = close
        previous_day = observed_day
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
                interval_durations=[dict(calendar_days=days,count=count) for days,count in sorted(durations.items())],
                method="Open-to-close returns bucketed by weekday for daily, closing month for weekly, or calendar month for monthly. Close-to-close autocorrelation uses observation lags; calendar-day distances are the exact observed closing date differences, not a verified missing-session count. No exchange calendar is inferred. Small samples, dependence, missing sessions and multiple comparisons limit interpretation. No periodic forecast.")


def joint_observation_evidence(bars, timeframe):
    """Matched-bar descriptive relationships; never a prediction or order signal.

    Use only the selected window. No imputation, no forward observations and
    no claim that observation lag is an exchange-session lag.
    """
    samples=[]
    history=[]
    for row in bars:
        op,hi,lo,close=(D(row[k]) for k in ('open','high','low','close'))
        current=D(row['volume']) if row.get('volume') is not None else None
        prior=history[-20:]
        relative=None
        if current is not None and len(prior)==20 and all(v is not None for v in prior):
            baseline=sum(prior)/20
            if baseline>0:relative=current/baseline
        history.append(current)
        if op<=0:continue
        day=date.fromisoformat(row['period_start'] if timeframe=='monthly' else row['day'])
        samples.append(dict(day=row['day'],bucket=day.strftime('%a' if timeframe=='daily' else '%b'),
                            return_pct=100*(close/op-1),range_pct=100*(hi-lo)/op,
                            relative_volume=relative))
    relationships=[]
    for left,right in (('return_pct','relative_volume'),('range_pct','relative_volume'),
                       ('return_pct','range_pct')):
        pairs=[(r[left],r[right]) for r in samples if r[left] is not None and r[right] is not None]
        corr=None
        if len(pairs)>=10:
            xs,ys=zip(*pairs)
            mx,my=mean(xs),mean(ys)
            xx=sum((x-mx)**2 for x in xs); yy=sum((y-my)**2 for y in ys)
            if xx and yy:corr=sum((x-mx)*(y-my) for x,y in pairs)/(xx*yy).sqrt()
        relationships.append(dict(left=left,right=right,pairs=len(pairs),correlation=fmt(corr),
                                  state='descriptive' if corr is not None else 'insufficient_or_constant'))
    groups=defaultdict(list)
    for r in samples:
        if r['relative_volume'] is not None:
            groups[(r['bucket'],'above' if r['relative_volume']>1 else 'at_or_below')].append(r)
    conditions=[]
    for (bucket,state),rows in sorted(groups.items()):
        n=len(rows)
        returns=[r['return_pct'] for r in rows]
        conditions.append(dict(bucket=bucket,relative_volume_state=state,count=n,
                               positive=sum(v>0 for v in returns),negative=sum(v<0 for v in returns),
                               zero=sum(v==0 for v in returns),mean_return_pct=fmt(mean(returns)),
                               mean_range_pct=fmt(mean([r['range_pct'] for r in rows])),
                               state='descriptive' if n>=10 else 'small_sample'))
    return dict(version='joint_observations_v1',timeframe=timeframe,
                first_day=samples[0]['day'] if samples else None,
                last_day=samples[-1]['day'] if samples else None,
                observations=len(samples),relative_volume_observations=sum(r['relative_volume'] is not None for r in samples),
                relationships=relationships,conditions=conditions,
                financial_relationship_state='not_aligned_to_bar_level_publication_evidence',
                method='Matched observed bars: open-to-close return, high-low range divided by open, and current volume divided by the prior 20 known observations. Same-bar Pearson associations and calendar/volume conditional summaries are descriptive; overlapping price features, dependence, gaps and multiple comparisons limit inference. No causal or predictive claim.')


def fuse(trend, facts, volume, cycle, volatility, *, genesis=None, financial=None, bars=(), timeframe='daily'):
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
                joint_observations=joint_observation_evidence(bars,timeframe),
                method="Independent evidence inventory, not a composite score or probability. Different windows, sources and reporting dates are retained. No strategy, entry/exit recommendation or order authorization.")


def prepare_workspace_scope(data, timeframe, window, *, today=None, history_capped=False):
    selection(timeframe, window)
    today = today or datetime.now(ZoneInfo('Asia/Kolkata')).date()
    daily = data['bars']
    period_quality = None
    if timeframe in ('weekly','monthly'):
        projected,period_quality=completed_periods(daily,data.get('reviewed_calendar',{}),timeframe,today)
        full=contiguous_period_suffix(projected)
        period_quality['continuous_observations']=len(full)
        period_quality['latest_elapsed_period_available']=bool(full and full[-1]['period_end']==period_quality['current_period_start'])
        period_quality['daily_input_capped']=history_capped
    else:
        full=daily
    return full,full[-window:],period_quality,today


def analyze(data, timeframe, window, *, today=None, history_capped=False, _prepared=None):
    if _prepared is None:
        full,bars,period_quality,today=prepare_workspace_scope(data,timeframe,window,today=today,history_capped=history_capped)
        prepared_metrics=None
    else:
        # Server-only exact-source dependency graph; never accepted from API JSON.
        (full,bars,period_quality,today),prepared_metrics=_prepared
    daily=data['bars']
    facts=data.get('facts',[])
    with localcontext() as ctx:
        ctx.prec = 48
        metrics = summarize(bars) if prepared_metrics is None else prepared_metrics
        quant = gb_ai_quant.features(bars)
        regime = gb_ai_regime.analyze(bars, today)
        structure = gb_ai_structure.structure(bars, today, regime=regime)
        trend = technical(bars, metrics, quant)
        genesis = trend_genesis.analyze(full,history_capped=history_capped)
        genesis["source_history"]=compact_history(full)
        financial = fundamental_evidence(facts,data.get("financial_history"),daily)
        if prepared_metrics is None:risk=risk_metrics(bars)
        else:
            from .prepared_public_store import RISK_KEYS
            risk={key:prepared_metrics[key] for key in RISK_KEYS}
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
    result=dict(symbol=data['symbol'], exchange=data['exchange'], instrument=data['instrument'],
                source=data['source'], status=data['status'], timeframe=timeframe, window=window,
                bars=bars, as_of=bars[-1]['day'] if bars else None, live=False, execution_eligible=False,
                quality=regime['quality'], technical=trend,trend_genesis=genesis,financial=facts,
                fundamental_evidence=financial,volume=volume,time=cycle,volatility=volatility,
                fusion=fuse(trend,facts,volume,cycle,volatility,genesis=genesis,financial=financial,bars=bars,timeframe=timeframe),
                advanced_evidence=advanced)
    if period_quality is not None:result['period_quality']=period_quality
    return result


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


def intraday_cycle_evidence(rows,calendar,segment,*,selected_days=()):
    """Gap-aware intraday cycle analysis over the full selected archive window.

    Reviewed session boundaries take precedence. Unknown calendars are kept
    separate and nominal minute labels are not certified exchange sessions.
    No interpolation, cross-session return or inferred missing-volume zero.
    """
    from datetime import date,timedelta
    from gb_backend.market_data.chart_sessions import reviewed_calendar_day
    epoch=date(1970,1,1)
    if len(rows)>20*1440:raise ValueError("intraday evidence bound")
    if not isinstance(selected_days,(list,tuple)) or len(selected_days)>20:
        raise ValueError("invalid cycle selected dates")
    if any(not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day for day in selected_days):
        raise ValueError("invalid cycle selected date")
    if list(selected_days)!=sorted(set(selected_days)):
        raise ValueError("invalid cycle selected date order")
    selected=set(selected_days)
    resolved={}
    def exact_review(day):
        # A LEFT JOIN may retain an official calendar row without a valid
        # independent acquisition/source review. Its stored day status and
        # spans cannot establish reviewed-session coverage on their own.
        if day not in resolved:
            candidate=reviewed_calendar_day(calendar,segment,day)
            resolved[day]=candidate if candidate["source_review"] is not None else None
        return resolved[day]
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
            if selected and day not in selected:
                raise ValueError("intraday observation outside selected archive window")
            wall=minute%1440
            o,h,l,c=(D(str(row[k])) for k in ("open","high","low","close"))
            if any(not x.is_finite() or x<=0 or x>=D("1e12") for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:
                raise ValueError("invalid intraday OHLC")
            review=exact_review(day)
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
        for (seg,day),_ in sorted(calendar.items()):
            if seg!=segment or day in sessions or (selected and day not in selected):continue
            review=exact_review(day)
            if review is None:
                sessions[day]=dict(day=day,calendar="nominal_unverified",calendar_digest=None,expected=None,rows={})
            else:
                expected=sum(b-a for a,b in review["spans"]) if review["status"]=="open" else 0
                sessions[day]=dict(day=day,calendar="reviewed",calendar_digest=review["evidence_digest"],expected=expected,rows={})
        # Empty dates without a reviewed calendar are still part of the
        # selected archive window. Show zero observations with unknown expected
        # and missing counts, never infer an open/closed session from absence.
        for day in selected_days:
            sessions.setdefault(day,dict(day=day,calendar="nominal_unverified",
                calendar_digest=None,expected=None,rows={}))
        for day,session in sorted(sessions.items()):
            count=len(session["rows"]);expected=session["expected"]
            coverage.append(dict(day=day,calendar=session["calendar"],calendar_digest=session["calendar_digest"],
                observations=count,expected_minutes=expected,missing_minutes=expected-count if expected is not None else None))
    return dict(buckets=buckets,horizons=horizons,coverage=coverage,excluded_minutes=excluded,
                observed_minutes=sum(x["observations"] for x in coverage),
                method="Within reviewed session spans or explicitly unverified nominal spans; half-hour open-to-close distributions, exact contiguous same-span close-to-close horizons, source volume coverage. No gap filling or forecast.",
                live=False,execution_eligible=False)


# Same minute options as Desk chart; neither defaults to daily on missing data.
CHART_RESEARCH_SECONDS = (60, 180, 300, 900, 1800, 3600)
_CHART_MINUTE = 60000
_CHART_DAY = 86400000
_CHART_IST = 19800000
_CHART_ENGINES = ('technical', 'structure', 'volume', 'volatility', 'fundamentals', 'cycles')


def chart_research_selection(timeframe_seconds, window, anchor_ms):
    if (type(timeframe_seconds) is not int or timeframe_seconds not in CHART_RESEARCH_SECONDS
            or type(window) is not int or window not in (20,60,120)
            or type(anchor_ms) is not int or not 946684800000<=anchor_ms<4102444800000
            or anchor_ms % _CHART_MINUTE):
        raise ValueError('invalid chart research selection')


def _chart_session(row):
    t=row['start_ms']
    midnight=(t+_CHART_IST)//_CHART_DAY*_CHART_DAY-_CHART_IST
    if row.get('calendar_known') is True:
        start,end=row.get('session_start_ms'),row.get('session_end_ms')
        if (type(start) is int and type(end) is int and not start%_CHART_MINUTE and not end%_CHART_MINUTE
                and midnight<=start<=t<end<=midnight+_CHART_DAY):
            return start,end,'reviewed'
        return t,t+_CHART_MINUTE,'outside_reviewed_grid'
    nominal=midnight+555*_CHART_MINUTE
    return (midnight,nominal,'nominal_unknown') if t<nominal else (nominal,midnight+_CHART_DAY,'nominal_unknown')


def _chart_candles(rows, seconds, anchor_ms, reviewed_days):
    """No hole filling. Exact display bucket geometry, excluding open/incomplete buckets."""
    if not isinstance(rows,list) or len(rows)>1000:
        raise ValueError('invalid chart history bound')
    step=seconds*1000
    groups=[]
    previous=0
    for row in rows:
        if not isinstance(row,dict):raise ValueError('invalid chart observation')
        t=row.get('start_ms')
        if type(t) is not int or t%_CHART_MINUTE or not max(previous+1,946684800000)<=t<=anchor_ms:
            raise ValueError('invalid chart chronology')
        previous=t
        o,h,l,c=(gb_ai_quant._price(row.get(k)) for k in ('open','high','low','close'))
        if not l<=min(o,c)<=max(o,c)<=h:raise ValueError('invalid chart OHLC')
        v=row.get('volume')
        if v is not None:
            if (type(v) not in (str,int) or not str(v).isascii()
                    or not str(v).isdecimal() or len(str(v))>19):
                raise ValueError('invalid chart volume')
            v=int(v)
        begin,end,calendar=_chart_session(row)
        start=begin+(t-begin)//step*step
        close_at=min(start+step,end)
        key=(start,begin,end,calendar)
        if groups and groups[-1]['key']==key:
            g=groups[-1]
            g['high']=max(g['high'],h);g['low']=min(g['low'],l);g['close']=c
            g['last']=t;g['count']+=1
            g['volume']=None if g['volume'] is None or v is None else g['volume']+v
        else:
            groups.append(dict(key=key,start_ms=start,end_ms=close_at,first=t,last=t,count=1,
                               open=o,high=h,low=l,close=c,volume=v))
    complete=[g for g in groups if g['key'][3]!='outside_reviewed_grid' and
              g['end_ms']<=anchor_ms+_CHART_MINUTE and g['first']==g['start_ms'] and
              g['last']==g['end_ms']-_CHART_MINUTE and g['count']==(g['end_ms']-g['start_ms'])//_CHART_MINUTE]
    def connects(a,b):
        if a['end_ms']==b['start_ms']:return True
        # Overnight/split-session price changes are not gaps only when both
        # fully reviewed boundary sessions and all intervening dates are known.
        _,_,a_close,a_review=a['key'];_,b_open,_,b_review=b['key']
        if (a_review,b_review)!=('reviewed','reviewed') or a['end_ms']!=a_close or b['start_ms']!=b_open:
            return False
        day=lambda ms:datetime.fromtimestamp(ms/1000,ZoneInfo('Asia/Kolkata')).date()
        first,last=day(a['start_ms']),day(b['start_ms'])
        return (reviewed_days.get(first.isoformat())=='grid_observed'
                and reviewed_days.get(last.isoformat())=='grid_observed'
                and all(reviewed_days.get((first+timedelta(days=i)).isoformat())=='closed'
                        for i in range(1,(last-first).days)))
    chain=[]
    for g in complete:
        if chain and not connects(chain[-1],g):chain=[]
        chain.append(g)
    def code(g):
        return {k:str(g[k]) for k in ('open','high','low','close')} | {
            'start_ms':g['start_ms'],'end_ms':g['end_ms'],'observed_minutes':g['count'],
            'calendar_state':g['key'][3],'volume':str(g['volume']) if g['volume'] is not None else None}
    # If the latest nominally closed bucket itself was incomplete, earlier
    # data may still be described but must not be presented as a current signal.
    closed=[g for g in groups if g['end_ms']<=anchor_ms+_CHART_MINUTE]
    last_closed_complete=bool(chain and closed and chain[-1] is closed[-1])
    return [code(g) for g in chain],len(groups)-len(complete),last_closed_complete


def chart_research(scope, rows=(), *, now_ms, source_time_ms=None, reviewed_days=None, reason=None, studies=None):
    """Bounded exact-timeframe technical evidence, never an order recommendation."""
    from .research_evidence import canonical
    seconds,window,anchor=scope['timeframe_seconds'],scope['window'],scope['anchor_ms']
    chart_research_selection(seconds,window,anchor)
    historical=scope['source']=='index_archive'
    unavailable=lambda why:dict(state='unavailable',reason=why)
    exact_chain=[]
    bars=[]
    excluded=0
    last_closed_complete=False
    age=(now_ms-source_time_ms if type(source_time_ms) is int and source_time_ms<=now_ms else None)
    stale=(not historical and reason is None and (age is None or age>2000))
    if stale:reason='source_stale_or_missing'
    if reason is None:
        exact_chain,excluded,last_closed_complete=_chart_candles(rows,seconds,anchor,reviewed_days or {})
        bars=exact_chain[-window:]
        if not bars:reason='no_fully_observed_closed_candle'
    n=len(bars)
    calendar=bool(bars and all(x['calendar_state']=='reviewed' for x in bars))
    quality=dict(bars_used=n,requested_bars=window,missing_volume_bars=sum(x['volume'] is None for x in bars),
                 calendar_verified=calendar,provider_coverage_verified=False,source_age_ms=age,
                 source_time_ms=source_time_ms,historical=historical,excluded_buckets=excluded,
                 latest_closed_bucket_complete=last_closed_complete,
                 reason=reason or ('closed_bucket_incomplete' if not last_closed_complete else
                         'insufficient_window' if n<window else 'unreviewed_session' if not calendar else None))
    eligible=bool(not reason and last_closed_complete and n>=window)
    signal=dict(state='unavailable' if reason else 'insufficient',condition=None,candle_ms=None,
                authority='read_only',basis='exact_closed_candles')
    engines={k:unavailable(reason or 'insufficient_candles') for k in _CHART_ENGINES}
    engines['fundamentals']=dict(state='unsupported',reason='no_candle_resolved_fundamental_observations')
    engines['cycles']=dict(state='insufficient',reason='use_repeated_reviewed_sessions_for_cycle_inference')
    if bars:
        with localcontext() as ctx:
            ctx.prec=48
            metrics=summarize(bars,intraday=True)
            quant=gb_ai_quant.features(bars,intraday=True)
            trend=technical(bars,metrics,quant)
            engines['technical']=dict(state='observed' if n>=20 else 'insufficient',
                                      metrics=trend,observations=n)
            engines['structure']=dict(state='observed' if n>=5 else 'insufficient',observations=n,
                         swings=gb_ai_structure.swing_annotations(bars,intraday=True))
            engines['volume']=dict(state='unavailable' if quality['missing_volume_bars']==n else
                          'partial' if quality['missing_volume_bars'] else 'observed',
                          reason='reported_volume_missing' if quality['missing_volume_bars'] else None,
                          profile=volume_profile(bars),direction_groups=participation(bars))
            engines['volatility']=dict(state='observed' if n>=21 else 'insufficient',
                       metrics=risk_metrics(bars),range_ratio10_50=quant['true_range_ratio10_50'],
                       annualized=False,implied_volatility=None)
        if eligible and n>=21 and trend['breakout']:
            signal.update(state='observed_condition',condition=trend['breakout'].replace(' ','_'),
                          candle_ms=bars[-1]['start_ms'],metric='prior20_range',
                          prior20_low=trend['prior20_low'],prior20_high=trend['prior20_high'])
        elif eligible and trend['sma20'] is not None:
            close,ma=D(bars[-1]['close']),D(trend['sma20'])
            signal.update(state='observed_condition',condition='above_sma20' if close>ma else
                          'below_sma20' if close<ma else 'at_sma20',candle_ms=bars[-1]['start_ms'],
                          metric='sma20',reference=trend['sma20'])
    result={**scope,'state':'stale' if stale or reason in ('chart_anchor_changed','chart_generation_changed',
             'source_stale_or_missing') else 'unavailable' if reason else 'partial' if quality['reason'] or not historical else 'observed',
            'quality':quality,'engines':engines,'bars':bars,'signal':signal,
            'live':False,'execution_eligible':False,'live_orders_enabled':False}
    if studies is not None:
        from .advanced_scan import calculate_chart_indicators
        # Warm up on the bounded exact same-source chain, not the display
        # window. A 120-point response cannot itself hold a regular 375-minute
        # prior session, and truncating first also breaks longer rolling studies.
        exact = [dict(row,time_ms=row['start_ms']) for row in exact_chain] if last_closed_complete else []
        # Calendar bounds come only from the canonical source. The complete
        # chart chain has already fenced missing and unreviewed intervening dates.
        intervals = {}
        if studies and exact and last_closed_complete:
            left = (exact[0]['time_ms'] + _CHART_IST)//_CHART_DAY
            right = (exact[-1]['time_ms'] + _CHART_IST)//_CHART_DAY
            for row in rows:
                start,end,state = _chart_session(row)
                day = (row['start_ms'] + _CHART_IST)//_CHART_DAY
                if left <= day <= right:
                    intervals.setdefault(day,set()).add((start,end) if state == 'reviewed' else None)
        sessions = ()
        if intervals and all(len(spans)==1 and None not in spans for spans in intervals.values()):
            sessions = tuple(next(iter(spans)) for _,spans in sorted(intervals.items()))
        projection=calculate_chart_indicators(exact,studies,timeframe_seconds=seconds,reviewed_sessions=sessions)
        projection['timestamps_ms']=projection['timestamps_ms'][-window:]
        for item in projection['indicators']:
            item['series']={line:values[-window:] for line,values in item['series'].items()}
            if not last_closed_complete:
                item['reason']=quality['reason']
            elif not any(value is not None for values in item['series'].values() for value in values):
                item.update(state='unavailable',reason=item['reason'] or 'no_verified_value_in_display_window')
        result['studies']=projection
    result['evidence_sha256']=canonical(result)[1]
    return result



def lab_calendar_chart(data, today):
    """Project the exact Lab plot rows and bind a per-frame receipt."""
    from .research_evidence import canonical
    chart = dict(data)
    calendar = chart.pop('reviewed_calendar',{})
    chart['chart_weeks'],weeks = completed_periods(chart['bars'],calendar,'weekly',today)
    chart['chart_months'],months = completed_periods(chart['bars'],calendar,'monthly',today)
    for bar in chart['chart_weeks']:
        bar['week_start'] = bar['period_start']
    chart['chart_period_quality'] = dict(daily='stored_observations_only',weekly=weeks,monthly=months)
    basis = {key:chart[key] for key in ('instrument','exchange','symbol','source')}
    chart['chart_receipts'] = {
        frame:canonical(dict(**basis,timeframe=frame,bars=chart[key],
                             reviewed_calendar=calendar if frame=='daily' else None))[1]
        for frame,key in (('daily','bars'),('weekly','chart_weeks'),('monthly','chart_months'))
    }
    return chart


def calendar_chart_studies(bars, timeframe, selections, *, today, calendar=None, reviewed_daily_suffix=False):
    """Read-only plots from receipt-bound elapsed rows; never roll across unknown gaps."""
    from .advanced_scan import calculate_chart_indicators
    from datetime import timezone
    selection(timeframe,20)
    canonical, boundaries = [], []
    last_start = last_end = last_basis = None
    for row in bars:
        day = date.fromisoformat(row['day'])
        start = date.fromisoformat(row.get('period_start',row['day']))
        end = date.fromisoformat(row['period_end']) if row.get('period_end') else start+timedelta(days=1)
        if timeframe=='daily':
            if start!=day or end!=start+timedelta(days=1) or end>today:
                raise ValueError('invalid elapsed daily bar')
        elif (start!=period_start(day,timeframe) or end!=period_end(start,timeframe)
              or end>today or row.get('coverage_state')!='complete_reviewed_sessions'):
            raise ValueError('invalid elapsed calendar bar')
        if last_start is not None and last_start>=start:
            raise ValueError('invalid calendar bar chronology')
        basis = row.get('price_basis')
        if last_start is not None:
            connected = basis==last_basis and basis not in (None,'unknown','mixed')
            if timeframe!='daily':
                connected = connected and last_end==start
            elif reviewed_daily_suffix:
                # The archive reader proves the latest contiguous accepted sequence
                # against all source-calendar dates before handing it to this path.
                connected = connected and row.get('coverage_state')=='complete_reviewed_minutes'
            elif calendar is not None and (start-last_start).days <= 32:
                for i in range((start-last_start).days+1):
                    expected = 'open' if i in (0,(start-last_start).days) else 'closed'
                    review = calendar.get((last_start+timedelta(days=i)).isoformat())
                    if not review or review.get('status')!=expected or not review.get('source_review'):
                        connected = False
                        break
            else:
                # Without independent equity session observations, do not bridge a missing day.
                connected = connected and last_end==start
            if not connected:
                boundaries.append(len(canonical))
        canonical.append(dict(row,time_ms=int(datetime.combine(start,datetime.min.time(),tzinfo=timezone.utc).timestamp()*1000)))
        last_start,last_end,last_basis=start,end,basis
    result=calculate_chart_indicators(canonical,selections,break_before=boundaries)
    for item in result['indicators']:
        if item['id'] in ('vwap','orb','pivots','cpr','smc'):
            item['reason']='requires_reviewed_intraday_sessions'
    return result
