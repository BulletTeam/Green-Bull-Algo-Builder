"""Price-action arrays depend on the bar series, not Advisor MA/RSI knobs."""
import copy
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


NAMES = ('swh', 'swl', 'bos', 'choch', 'fvgb', 'fvgs', 'insb', 'nr7')


def fixture(days=3):
    D = gb.Data()
    D._cache, D._bars = {}, {}
    d = gb.day_int('2026-09-01')
    D.t = np.concatenate([np.arange((d+i)*1440+555, (d+i)*1440+930) for i in range(days)])
    x = np.arange(len(D.t), dtype=float)
    D.o = 1000 + .03*x + 8*np.sin(x/17)
    D.c = D.o + np.sin(x/3)
    D.h = np.maximum(D.o, D.c) + 1
    D.l = np.minimum(D.o, D.c) - 1
    D.v = 100 + x % 17
    gb._spot_finish(D, lambda *_: None, view=True)
    D.base = 1
    return D


class IndicatorPriceActionCacheTests(unittest.TestCase):
    def test_same_bar_price_action_reused_exactly_across_indicator_variants(self):
        D = fixture()
        ind = gb.default_settings()['ind']
        one, B = gb.compute_sources(D, 1, ind)
        changed = copy.deepcopy(ind)
        changed['rsi']['len'] = 7
        two, C = gb.compute_sources(D, 1, changed)
        self.assertIs(B, C)
        self.assertFalse(np.array_equal(one['rsi'], two['rsi'], equal_nan=True))
        fresh, _ = gb.compute_sources(fixture(), 1, changed)
        for name in NAMES:
            self.assertIs(one[name], two[name], name)
            np.testing.assert_array_equal(two[name], fresh[name], err_msg=name)
            self.assertFalse(two[name].flags.writeable, name)

    def test_indicator_cache_eviction_does_not_repeat_bar_only_arrays(self):
        D = fixture()
        ind = gb.default_settings()['ind']
        first, _ = gb.compute_sources(D, 1, ind)
        for n in range(7, 15):
            changed = copy.deepcopy(ind)
            changed['ma1']['len'] = n
            last, _ = gb.compute_sources(D, 1, changed)
        self.assertLessEqual(len(D._cache), 6)
        for name in NAMES:
            self.assertIs(first[name], last[name], name)

    def test_distinct_timeframes_and_fresh_data_do_not_share_arrays(self):
        D = fixture()
        ind = gb.default_settings()['ind']
        a, _ = gb.compute_sources(D, 1, ind)
        b, _ = gb.compute_sources(D, 5, ind)
        c, _ = gb.compute_sources(fixture(), 1, ind)
        for name in NAMES:
            self.assertIsNot(a[name], b[name])
            self.assertIsNot(a[name], c[name])


if __name__ == '__main__':
    unittest.main()
