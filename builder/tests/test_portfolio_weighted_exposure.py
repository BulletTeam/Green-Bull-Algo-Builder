"""Weighted portfolio P&L and modeled exposure use the same scale."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class PortfolioWeightedExposureTests(unittest.TestCase):
    def setUp(self):
        self.data = D = gb.Data()
        D._bars, D._cache = {}, {}
        days = np.arange(gb.day_int('2026-12-07'), gb.day_int('2026-12-12'))
        t = np.concatenate([np.arange(d*1440+555, d*1440+570) for d in days])
        D.t = t
        D.o = D.c = np.full(len(t), 100.)
        D.h, D.l, D.v = D.o+1, D.o-1, np.full(len(t), 100.)
        gb._spot_finish(D, lambda *_: None, view=True)
        D.base = 1
        ex = int(days[-1])+7
        key = (ex, 'CE', 100.)
        prices = np.concatenate([20. + i + np.arange(15)*(i+1)/10 for i in range(len(days))])
        D.opt = {key: (t, prices, prices, prices, prices)}
        D.exp_range, D.expiries = {ex: (int(t[0]), int(t[-1]))}, [ex]
        D.exp_lot, D.opt_contract_lot = {ex: 5}, {key: 5}
        D.strikes = {(ex, 'CE'): np.array([100.])}
        self.raw = dict(general=dict(chart='spot', tf=1, win_from='09:15', win_to='09:28', sqoff='09:29',
                          slip=0, brokerage=0, charges_pct=0, max_trades=1, delay=0),
                        cases=[dict(trigger='time', entry_time='09:20', time_stop=2,
                                    sl=dict(mode='none'), tp=dict(mode='none'))])
        self.payload = dict(capital=1000, items=[dict(name='A', weight=2, settings=self.raw),
                                                dict(name='B', weight=.5, settings=copy.deepcopy(self.raw))])

    def run_base(self):
        with patch.object(gb, 'BASE_TF', 1):
            return gb.backtest(self.data, self.raw, light='trades')['trades']

    def run_quant(self, payload=None):
        with patch.object(gb, 'BASE_TF', 1):
            return gb.analyze_algo_portfolio_quant(self.data, payload or self.payload)

    def test_weighted_peak_exposure_reconciles_same_pnl_weight(self):
        tr = self.run_base()
        self.assertEqual(len(tr), 5)
        out = self.run_quant()
        self.assertAlmostEqual(out['base']['combined']['net'], 2.5 * sum(t['net'] for t in tr))
        self.assertEqual(out['margin_overlap']['peak_margin'], round(2.5 * max(t['deployed'] for t in tr)))
        self.assertEqual(out['margin_overlap']['peak_day'], tr[-1]['date'])

    def test_same_minute_modeled_exit_still_consumes_entry_exposure(self):
        for key, (t, o, h, l, c) in self.data.opt.items():
            self.data.opt[key] = (t, o, h, l - 2., c)
        self.raw['cases'][0]['sl'] = dict(mode='pts', val=1)
        self.payload['items'][1]['settings']['cases'][0]['sl'] = dict(mode='pts', val=1)
        tr = self.run_base()
        self.assertTrue(all(t['in'] == t['out'] for t in tr))
        out = self.run_quant()
        self.assertEqual(out['margin_overlap']['peak_margin'], round(2.5 * max(t['deployed'] for t in tr)))
        self.assertEqual(out['margin_overlap']['basis'], 'weighted_model_minute_upper_bound')

    def test_missing_deployment_makes_total_exposure_unknown(self):
        with patch.object(gb, 'BASE_TF', 1):
            model = gb.portfolio_run(self.data, self.payload, keep_trades=True)
        row = model['_merged'][0]
        row['deployed'] = None
        row['margin'] = None
        with patch.object(gb, 'portfolio_run', return_value=model):
            out = self.run_quant()['margin_overlap']
        self.assertEqual(out['coverage'], dict(observed=9, total=10))
        self.assertIsNone(out['peak_margin'])
        self.assertIsNone(out['over_capital'])
        self.assertGreater(out['observed_peak_margin'], 0)

    def test_explicit_invalid_multiplier_is_not_silent_default_or_reversal(self):
        for bad in (0, -1, float('nan'), float('inf'), True):
            with self.subTest(bad=bad):
                self.payload['items'][0]['weight'] = bad
                with self.assertRaisesRegex(ValueError, 'Portfolio weight'):
                    self.run_quant()


if __name__ == '__main__':
    unittest.main()
