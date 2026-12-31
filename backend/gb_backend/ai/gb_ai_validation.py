"""GB AI v5: bounded retrospective replay, never an executable recommendation."""
from decimal import Decimal as D, localcontext
from .instrument_research import summarize, MAX_BARS
from datetime import date
from decimal import InvalidOperation
from .research_evidence import canonical
from gb_ai_quant import cost_sensitivity, CALC_CONTEXT as REPLAY_CONTEXT

RULE = 'v5_sma20_50_v4_kaufman14_v1'
COST = D('0.001')  # Illustrative 10 bps per side, not a broker tariff.
HORIZON = 5
WARMUP = 50


def _er14(closes):
    # Port of GB-QAI v4 kaufman_er (90b_ai_fno_quant.py), validated Decimal data.
    w = closes[-15:]
    path = sum(abs(b-a) for a,b in zip(w,w[1:]))
    return abs(w[-1]-w[0])/path if path else D(0)


def _signal(closes):
    er = _er14(closes)
    return sum(closes[-20:])/20 > sum(closes[-50:])/50 and er >= D('0.30'), er


def validated_replay_history(rows,limit=MAX_BARS):
    if not isinstance(rows,(list,tuple)) or len(rows)>limit:
        raise ValueError('invalid replay history bound')
    closes=[];opens=[]
    for start in range(0,len(rows),MAX_BARS):
        chunk=rows[start:start+MAX_BARS]
        # Use the existing canonical OHLC summary validator. The optional
        # private helper introduced in another branch is not a dependency.
        try:
            with localcontext(REPLAY_CONTEXT):
                summarize(chunk)
            for r in chunk:
                if date.fromisoformat(r['day']).isoformat()!=r['day']:
                    raise ValueError('noncanonical observation date')
            c=[D(str(r['close'])) for r in chunk]
            o=[D(str(r['open'])) for r in chunk]
            h=[D(str(r['high'])) for r in chunk]
            l=[D(str(r['low'])) for r in chunk]
        except (KeyError,TypeError,InvalidOperation) as exc:
            raise ValueError('invalid replay observation') from exc
        if start and chunk[0]['day']<=rows[start-1]['day']:
            raise ValueError('invalid replay chronology')
        if any(v<D('1e-8') for series in (o,c,h,l) for v in series):
            raise ValueError('replay price outside precision bounds')
        closes.extend(c);opens.extend(o)
    return closes,opens


def history_digest(rows):
    return canonical([{k:str(row[k]) if row.get(k) is not None else None
                       for k in ('day','open','high','low','close','fetched_at','price_basis')} for row in rows])[1]


def current_rule(rows):
    closes,_=validated_replay_history(rows)
    if len(rows) < WARMUP:
        return None
    with localcontext(REPLAY_CONTEXT):
        bullish, er = _signal(closes)
        return dict(rule=RULE, signal='long' if bullish else 'cash', as_of=rows[-1]['day'],
                    efficiency_ratio14=format(er.quantize(D('0.0001')), 'f'),
                    observation_sha256=history_digest(rows),live=False,execution_eligible=False)


def replay(rows):
    closes,opens=validated_replay_history(rows)
    result = dict(rule=RULE, status='insufficient_history', live=False,
                  execution_eligible=False, point_in_time_verified=False,
                  cost_bps_per_side=10, horizon_observations=HORIZON,
                  warmup_observations=WARMUP, sample_count=0, active_count=0,
                  metrics=None, periods=[], cost_sensitivity=[], observation_sha256=history_digest(rows), limitations=[
                      'Retrospective fixed-rule replay, not historical AI model predictions.',
                      'Latest stored revisions; point-in-time data, corporate actions and session coverage unverified.',
                      'Next observed open to open; illustrative costs, no fill or liquidity guarantee.',
                      'Small sample, no parameter fitting; not independent out-of-sample proof.',
                      'Drawdown measured only at period endpoints, not intraperiod.'])
    if len(rows) < WARMUP+6*HORIZON+1:
        return result
    with localcontext(REPLAY_CONTEXT):
        strategy = benchmark = peak = D(1)
        maxdd = D(0)
        wins = active = 0
        fills = []
        def fmt(v):
            if abs(v)>D('1e18'):raise ValueError('replay magnitude outside display bounds')
            return format(v.quantize(D('0.0001')), 'f')
        for entry in range(WARMUP, len(rows)-HORIZON, HORIZON):
            exit_ = entry+HORIZON
            bullish, er = _signal(closes[:entry])
            # Always-long benchmark and active rule share dates/cost convention.
            factor = opens[exit_]*(1-COST)/(opens[entry]*(1+COST))
            fills.append((bullish,opens[entry],opens[exit_]))
            actual = factor if bullish else D(1)
            strategy *= actual
            benchmark *= factor
            peak = max(peak,strategy)
            maxdd = max(maxdd,1-strategy/peak)
            active += int(bullish)
            wins += int(bullish and factor>1)
            result['periods'].append(dict(signal_day=rows[entry-1]['day'],entry_day=rows[entry]['day'],
                                          exit_day=rows[exit_]['day'],signal='long' if bullish else 'cash',
                                          signal_observation_sha256=history_digest(rows[:entry]),
                                          efficiency_ratio14=fmt(er),net_return_pct=fmt((actual-1)*100),
                                          benchmark_return_pct=fmt((factor-1)*100),
                                          strategy_index=fmt(strategy*100),benchmark_index=fmt(benchmark*100)))
        n = len(result['periods'])
        result.update(status='historical_replay',sample_count=n,active_count=active,
                      cost_sensitivity=cost_sensitivity(fills),
                      metrics=dict(strategy_return_pct=fmt((strategy-1)*100),
                                   benchmark_return_pct=fmt((benchmark-1)*100),
                                   excess_return_pp=fmt((strategy-benchmark)*100),
                                   endpoint_drawdown_pct=fmt(maxdd*100),
                                   active_win_rate_pct=fmt(D(wins)*100/active) if active else None))
    return result
