"""Bounded chronological threshold selection, never live or point-in-time verified."""
from decimal import Decimal as D, localcontext
from .gb_ai_validation import _er14, WARMUP, HORIZON, COST, validated_replay_history, history_digest
from .gb_ai_bootstrap import simulate, CALC_CONTEXT as WALKFORWARD_CONTEXT

MAX_HISTORY = 1000
TRAIN = 12
GAP = 1
TEST = 6
THRESHOLDS = (D('0.20'), D('0.30'), D('0.50'))
MIN_HISTORY = WARMUP + (TRAIN + GAP + TEST)*HORIZON + 1


def _fmt(x):
    if abs(x) > D('1e18'):
        raise ValueError('replay magnitude exceeds display bounds')
    return format(x.quantize(D('0.0001')), 'f')


def walkforward(rows):
    closes,opens=validated_replay_history(rows,MAX_HISTORY)
    result = dict(status='insufficient_history', version='v5_walkforward_er_grid_v1',
                  live=False, execution_eligible=False, point_in_time_verified=False,
                  history_count=len(rows), minimum_history=MIN_HISTORY, history_cap=MAX_HISTORY,
                  train_periods=TRAIN, embargo_periods=GAP, test_periods=TEST,
                  horizon_observations=HORIZON, cost_bps_per_side=10,
                  thresholds=[str(t) for t in THRESHOLDS], folds=[], metrics=None, bootstrap=None,
                  observation_sha256=history_digest(rows),
                  limitations=['Retrospective chronological folds on latest stored revisions, not verified point-in-time data.',
                               'Fixed illustrative candidate grid and costs; no claim of independent external validation.',
                               'One full period embargo; no test data in threshold selection.',
                               'Unverified corporate actions, session coverage, fills and liquidity; no annualization.'])
    if len(rows) < MIN_HISTORY:
        return result
    with localcontext(WALKFORWARD_CONTEXT):
        periods = []
        for entry in range(WARMUP, len(rows)-HORIZON, HORIZON):
            exit_ = entry+HORIZON
            past = closes[entry-WARMUP:entry]
            trend = sum(past[-20:])/20 > sum(past)/50
            er = _er14(past)
            factor = opens[exit_]*(1-COST)/(opens[entry]*(1+COST))
            periods.append((entry,exit_,trend,er,factor))
        def score(ps, threshold):
            equity = D(1)
            for _,_,trend,er,factor in ps:
                if trend and er >= threshold:
                    equity *= factor
            return equity
        equity = benchmark = peak = D(1)
        drawdown = D(0)
        active = wins = tested = 0
        fold_counts = dict(ahead=0, tied=0, behind=0)
        pairs = []
        for start in range(TRAIN+GAP, len(periods)-TEST+1, TEST):
            train = periods[start-GAP-TRAIN:start-GAP]
            test = periods[start:start+TEST]
            # Deterministic tie-break: prefer the higher threshold (less permissive).
            chosen = max(THRESHOLDS,key=lambda t:(score(train,t),t))
            train_score = score(train,chosen)
            fold_equity = fold_benchmark = D(1)
            fold_active = 0
            for _,_,trend,er,factor in test:
                take = trend and er >= chosen
                actual = factor if take else D(1)
                pairs.append((actual,factor))
                active += int(take)
                wins += int(take and factor>1)
                fold_active += int(take)
                fold_equity *= actual
                fold_benchmark *= factor
                equity *= actual
                benchmark *= factor
                peak = max(peak,equity)
                drawdown = max(drawdown,1-equity/peak)
                tested += 1
            relative = 'tied'
            if fold_equity > fold_benchmark:
                relative = 'ahead'
            elif fold_equity < fold_benchmark:
                relative = 'behind'
            fold_counts[relative] += 1
            train_input_start=train[0][0]-WARMUP
            train_input_end=train[-1][1]+1
            test_input_start=test[0][0]-WARMUP
            test_input_end=test[-1][1]+1
            result['folds'].append(dict(train_input_first_day=rows[train_input_start]['day'],
                                        train_input_last_day=rows[train_input_end-1]['day'],
                                        train_input_sha256=history_digest(rows[train_input_start:train_input_end]),
                                        test_input_first_day=rows[test_input_start]['day'],
                                        test_input_last_day=rows[test_input_end-1]['day'],
                                        train_start=rows[train[0][0]-1]['day'],
                                        train_end=rows[train[-1][1]]['day'],
                                        test_signal_start=rows[test[0][0]-1]['day'],
                                        test_entry_start=rows[test[0][0]]['day'],
                                        test_end=rows[test[-1][1]]['day'],
                                        threshold=str(chosen),active_periods=fold_active,
                                        train_observation_sha256=history_digest(rows[:train[-1][1]+1]),
                                        embargo_entry_day=rows[periods[start-GAP][0]]['day'],
                                        embargo_exit_day=rows[periods[start-1][1]]['day'],
                                        test_observation_sha256=history_digest(rows[test_input_start:test_input_end]),
                                        benchmark_comparison=relative,
                                        excess_return_pp=_fmt((fold_equity-fold_benchmark)*100),
                                        train_return_pct=_fmt((train_score-1)*100),
                                        test_return_pct=_fmt((fold_equity-1)*100),
                                        benchmark_return_pct=_fmt((fold_benchmark-1)*100)))
        result.update(status='walkforward_replay',bootstrap=simulate(pairs),metrics=dict(
            tested_periods=tested,active_periods=active,fold_counts=fold_counts,
            available_periods=len(periods),untested_periods=len(periods)-tested,
            net_return_pct=_fmt((equity-1)*100),benchmark_return_pct=_fmt((benchmark-1)*100),
            excess_return_pp=_fmt((equity-benchmark)*100),endpoint_drawdown_pct=_fmt(drawdown*100),
            active_win_rate_pct=_fmt(D(wins)*100/active) if active else None))
    return result
