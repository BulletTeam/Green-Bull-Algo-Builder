"""Incomplete higher-timeframe candles do not become condition evidence."""
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class HigherTimeframeEvidenceTests(unittest.TestCase):
    def sources(self, missing=(), ma_type='sma'):
        D = gb.Data()
        D._cache, D._bars = {}, {}
        day = gb.day_int('2026-12-03')
        offsets = np.array([i for i in range(20) if i not in missing])
        D.t = day*1440 + 555 + offsets
        D.o = D.c = 100. + offsets
        D.h, D.l, D.v = D.c + 1, D.c - 1, np.full(len(offsets), 10.)
        gb._spot_finish(D, lambda *_: None, view=True)
        D.base = 1
        ind = gb.default_settings()['ind']
        ind['ma1'].update(type='sma', len=1, tf=5)
        ind['ma2'].update(type=ma_type, len=2, tf=5)
        return D, gb.compute_sources(D, 1, ind)

    def at(self, S, B, source, minute):
        return S[source][np.where(B.e % 1440 == minute)[0][0]]

    def test_complete_series_obeys_confirmation_and_preserves_values(self):
        _, (S, B) = self.sources()
        self.assertTrue(np.isnan(self.at(S, B, 'ma1', 559)))
        self.assertEqual(self.at(S, B, 'ma1', 560), 104.)
        self.assertEqual(self.at(S, B, 'ma2', 565), 106.5)

    def test_partially_observed_htf_never_becomes_condition_evidence(self):
        D, (S, B) = self.sources(missing=[7])
        H = gb.get_bars(D, 5)
        self.assertEqual(H.coverage_complete.tolist(), [True, False, True, True])
        self.assertEqual(self.at(S, B, 'ma1', 560), 104.)
        self.assertTrue(np.isnan(self.at(S, B, 'ma1', 565)))
        result = gb.eval_slot(S, gb.slot('ma1', 'above', 'number', 100), B.n)
        self.assertFalse(result[np.where(B.e % 1440 == 565)[0][0]])
        self.assertEqual(self.at(S, B, 'ma1', 570), 114.)
        self.assertTrue(np.isnan(self.at(S, B, 'ma2', 570)))
        self.assertEqual(self.at(S, B, 'ma2', 575), 116.5)

    def test_stateful_ema_restarts_without_incomplete_seed(self):
        _, (S, B) = self.sources(missing=[7], ma_type='ema')
        self.assertTrue(np.isnan(self.at(S, B, 'ma2', 570)))
        self.assertAlmostEqual(self.at(S, B, 'ma2', 575), 114. + (2./3.)*5.)

    def test_all_groups_incomplete_never_emit_signal(self):
        D, (S, B) = self.sources(missing=[0, 5, 10, 15])
        self.assertFalse(gb.get_bars(D, 5).coverage_complete.any())
        self.assertTrue(np.isnan(S['ma1']).all())
        self.assertTrue(np.isnan(S['ma2']).all())
        self.assertFalse(gb.eval_slot(S, gb.slot('ma1', 'above', 'number', 100), B.n).any())

    def test_fully_absent_htf_interval_is_not_replaced_by_old_value(self):
        _, (S, B) = self.sources(missing=range(5, 10))
        self.assertTrue(np.isnan(self.at(S, B, 'ma1', 566)))
        self.assertEqual(self.at(S, B, 'ma1', 570), 114.)
        self.assertTrue(np.isnan(self.at(S, B, 'ma2', 570)))
        self.assertEqual(self.at(S, B, 'ma2', 575), 116.5)


if __name__ == '__main__':
    unittest.main()
