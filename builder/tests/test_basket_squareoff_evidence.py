"""A basket may not invent a scheduled exit from an earlier observed mark."""
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class BasketSquareoffEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.day = gb.day_int('2026-12-03')
        self.t = self.day * 1440 + 560
        ex = self.day + 7
        D = self.data = gb.Data()
        D.base = 1
        D.t = np.arange(self.t - 5, self.t + 6)
        D.o = D.c = np.full(len(D.t), 100.)
        D.h, D.l, D.v = D.o + 1, D.o - 1, np.full(len(D.t), 100.)
        gb._spot_finish(D, lambda *_: None, view=True)
        D.expiries = [ex]
        D.exp_lot = {ex: 5}
        D.exp_range = {ex: (self.t, self.t + 5)}
        D.strikes = {(ex, opt): np.array([100.]) for opt in ('CE', 'PE')}
        D.opt_contract_lot = {(ex, opt, 100.): 5 for opt in ('CE', 'PE')}
        self.raw = gb.sell_defaults()
        self.raw['exit']['time'] = '09:24'
        self.raw['general'].update(slip=0, brokerage=0, charges_pct=0)
        for leg in self.raw['legs']:
            leg.update(sl=0, tp=0)
        self.contracts([0, 1, 2], [0, 1, 2])

    def contracts(self, ce, pe):
        def rows(offsets):
            p = 20. - np.array(offsets, dtype=float)
            return self.t + np.array(offsets), p, p, p, p
        ex = self.data.expiries[0]
        self.data.opt = {(ex, 'CE', 100.): rows(ce), (ex, 'PE', 100.): rows(pe)}

    def run_model(self, **kwargs):
        return gb.sell_backtest(self.data, self.raw, **kwargs)

    def test_missing_both_squareoff_marks_cannot_create_realized_trade(self):
        result = self.run_model()
        self.assertEqual(result['trades'], [])
        self.assertEqual(result['meta']['skipped']['Scheduled basket exit bar unavailable'], 1)

    def test_exact_squareoff_and_early_verified_mtm_exit_remain_valid(self):
        self.contracts([0, 1, 2, 4], [0, 1, 2, 4])
        trade, = self.run_model()['trades']
        self.assertEqual((trade['reason'], trade['out'], trade['net']), ('Square-off', '09:24', 40.))
        self.contracts([0, 1, 2], [0, 1, 2])
        self.raw['exit']['basket_tp'] = 10
        trade, = self.run_model()['trades']
        self.assertEqual((trade['reason'], trade['out'], trade['net']), ('Basket TP', '09:21', 10.))

    def test_timed_stop_requires_exact_scheduled_mark(self):
        result = self.run_model(time_stop=3)
        self.assertEqual(result['trades'], [])
        self.assertEqual(result['meta']['skipped']['Scheduled basket exit bar unavailable'], 1)

    def test_paper_after_deadline_remains_marked_and_explicitly_incomplete(self):
        self.data._strict_paper = True
        result = self.run_model(now=self.t + 5)
        trade, = result['trades']
        self.assertTrue(trade['open'])
        self.assertTrue(all(leg['exit_is_mark'] for leg in trade['legs']))
        self.assertEqual(result['meta']['skipped']['Scheduled basket exit bar unavailable'], 1)

    def test_strict_paper_does_not_label_uncompleted_deadline_missing(self):
        self.data._strict_paper = True
        self.contracts([0, 1, 2, 4], [0, 1, 2, 4])
        early = self.run_model(now=self.t + 4)
        self.assertTrue(early['trades'][0]['open'])
        self.assertNotIn('Scheduled basket exit bar unavailable', early['meta']['skipped'])
        complete = self.run_model(now=self.t + 5)
        self.assertFalse(complete['trades'][0]['open'])
        self.assertEqual(complete['trades'][0]['out'], '09:24')

    def test_one_missing_leg_remains_explicitly_incomplete(self):
        self.contracts([0, 1, 2], [0, 1])
        result = self.run_model()
        self.assertEqual(result['trades'], [])
        self.assertEqual(result['meta']['skipped']['Incomplete contemporaneous basket marks'], 1)
        self.assertEqual(result['meta']['skipped']['Scheduled basket exit bar unavailable'], 1)


if __name__ == '__main__':
    unittest.main()
