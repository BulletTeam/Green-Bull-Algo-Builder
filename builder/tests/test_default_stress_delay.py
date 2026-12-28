"""Default stress scenarios preserve the configured source-bar delay."""
import copy
import unittest
from unittest.mock import patch

from builder.tests.test_premium_contract_scope import fixture, settings, gb


class DefaultStressDelayTests(unittest.TestCase):
    def dataset(self):
        D = fixture()
        for key, ct in list(D.opt.items()):
            t, *ohlc = ct
            # Nonlinear time-varying premium: a delayed trade genuinely changes
            # its modeled P&L. Preserve the existing OHLC geometry.
            delta = ((t % 1440) - 555)**2 / 100
            D.opt[key] = (t, *(a + delta for a in ohlc))
        return D

    def expected(self, D, raw, delay, slip=1, brokerage=1):
        cfg = copy.deepcopy(raw)
        cfg['general']['delay'] = delay
        cfg['general']['slip'] *= slip
        cfg['general']['brokerage'] *= brokerage
        stats = gb.backtest(D, cfg, light=True)['stats']['all']
        return {key: stats[key] for key in ('n', 'net', 'pf', 'win', 'dd', 'exp')}

    def assert_row(self, row, expected, delay):
        self.assertEqual({key: row[key] for key in expected}, expected)
        self.assertEqual(row['assumptions']['delay'], delay)

    def test_nonzero_delay_keeps_baseline_and_relative_scenarios(self):
        D = self.dataset()
        raw = settings()
        raw['general'].update(delay=3, slip=.05, brokerage=.1)
        before = copy.deepcopy(raw)
        with patch.object(gb, 'BASE_TF', 1):
            out = gb.stress_test(D, raw)
            # Every scenario's actual modeled result must match a direct run
            # with only the named cost/delay change.
            specs = [(3,1,1), (3,2,1), (3,3,1), (3,3,1.5), (4,1,1), (5,2,1)]
            self.assertEqual(len(out['rows']), len(specs))
            for row, (delay, slip, brokerage) in zip(out['rows'], specs):
                self.assert_row(row, self.expected(D, raw, delay, slip, brokerage), delay)
        self.assertEqual(out['unavailable'], [])
        self.assertEqual(raw, before)

    def test_total_delay_cap_never_silently_clamps_or_reduces(self):
        D = self.dataset()
        for base, valid, unsupported in ((4, [4,4,4,4,5], [6]), (5, [5,5,5,5], [6,7])):
            raw = settings()
            raw['general']['delay'] = base
            with patch.object(gb, 'BASE_TF', 1), patch.object(gb, 'backtest', wraps=gb.backtest) as run:
                out = gb.stress_test(D, raw)
            self.assertEqual([call.args[1]['general']['delay'] for call in run.call_args_list], valid)
            self.assertEqual([row['assumptions']['delay'] for row in out['rows']], valid)
            self.assertEqual([row['requested_total_delay_bars'] for row in out['unavailable']], unsupported)
            for row in out['unavailable']:
                self.assertEqual(row['state'], 'total_delay_exceeds_supported_limit')
                self.assertEqual(row['maximum_delay_bars'], 5)
                self.assertNotIn('net', row)

    def test_zero_delay_legacy_scenarios_match_direct_model(self):
        D = self.dataset()
        raw = settings()
        with patch.object(gb, 'BASE_TF', 1):
            out = gb.stress_test(D, raw)
            specs = [(0,1,1), (0,2,1), (0,3,1), (0,3,1.5), (1,1,1), (2,2,1)]
            self.assertEqual(len(out['rows']), 6)
            for row, (delay, slip, brokerage) in zip(out['rows'], specs):
                expected = self.expected(D, raw, delay, slip, brokerage)
                self.assertEqual({key: row[key] for key in expected}, expected)


if __name__ == '__main__':
    unittest.main()
