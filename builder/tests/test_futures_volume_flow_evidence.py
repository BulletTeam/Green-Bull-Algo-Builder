"""Futures-flow analytics must not turn absent samples into zero volume."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class FuturesVolumeFlowEvidenceTests(unittest.TestCase):
    def flow(self, volume, window=3, days=None):
        v = np.array(volume, dtype=float)
        n = len(v)
        o = np.arange(100., 100. + n)
        return gb.futures_volume_flow(SimpleNamespace(n=n, o=o, h=o+2, l=o,
            c=o+1, v=v, day=np.array(days if days is not None else [1]*n)), window)

    def test_missing_latest_is_not_zero_or_directional_evidence(self):
        out = self.flow([10, 20, 30, np.nan])
        self.assertFalse(out['volume_available'])
        for key in ('flow_last', 'cum_delta', 'cum_delta_slope', 'rvol', 'vwap', 'vwap_z'):
            self.assertIsNone(out[key], key)
        self.assertEqual(out['flow_bias'], 0)
        self.assertEqual(out['vwap_basis'], 'unavailable')

    def test_known_zero_is_valid_distinct_from_unknown(self):
        out = self.flow([10, 20, 30, 0])
        self.assertTrue(out['volume_available'])
        self.assertEqual(out['flow_last'], 0.)
        self.assertEqual(out['cum_delta'], 30.)
        self.assertEqual(out['rvol'], 0.)
        self.assertEqual(out['vwap'], 102.33)
        self.assertEqual(out['vwap_basis'], 'VWAP')

    def test_partial_old_history_does_not_poison_verified_recent_window(self):
        out = self.flow([np.nan, 10, 20, 30], window=3, days=[1, 2, 2, 2])
        self.assertTrue(out['volume_available'])
        self.assertEqual(out['flow_last'], 15.)
        self.assertIsNone(out['cum_delta'])
        self.assertIsNotNone(out['cum_delta_slope'])
        self.assertIsNone(out['rvol'])
        self.assertEqual(out['vwap'], 103.33)

    def test_negative_volume_never_becomes_negative_flow_evidence(self):
        out = self.flow([10, 20, 30, -5])
        self.assertFalse(out['volume_available'])
        self.assertIsNone(out['flow_last'])
        self.assertIsNone(out['cum_delta'])
        self.assertIsNone(out['vwap'])

    def test_recent_gap_does_not_invent_slope_even_when_latest_is_known(self):
        out = self.flow([10, 20, np.nan, 30], window=3)
        self.assertFalse(out['volume_available'])
        self.assertEqual(out['flow_last'], 15.)
        self.assertIsNone(out['cum_delta_slope'])
        self.assertIsNone(out['rvol'])
        self.assertEqual(out['flow_bias'], 0)

    def test_zero_volume_prefix_does_not_create_nan_vwap_deviation(self):
        out = self.flow([0, 10, 20, 30], window=4)
        self.assertTrue(out['volume_available'])
        self.assertEqual(out['vwap'], 103.33)
        self.assertIsNotNone(out['vwap_z'])
        self.assertGreater(out['vwap_z'], 0)

    def test_no_volume_still_has_explicit_twap_not_vwap(self):
        out = self.flow([0, 0, 0, 0])
        self.assertFalse(out['volume_available'])
        self.assertIsNone(out['flow_last'])
        self.assertIsNone(out['cum_delta'])
        self.assertIn('TWAP', out['vwap_basis'])
        self.assertEqual(out['vwap'], 102.5)


if __name__ == '__main__':
    unittest.main()
