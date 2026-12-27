"""ADX must count observed DX samples rather than zero-filled warm-up."""
from pathlib import Path
import sys
import unittest
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class AdxWarmupTests(unittest.TestCase):
    def test_directional_trend_waits_for_full_observed_dx_window(self):
        for direction in (1,-1):
            for n, smooth in ((3,3),(5,4)):
                close=100.+direction*np.arange(15.)
                adx,plus,minus=gb.dmi_calc(close+1,close-1,close,n,smooth)
                first=n+smooth-2
                np.testing.assert_array_equal(np.isnan(adx[:first]),True)
                np.testing.assert_allclose(adx[first:],100.,rtol=0,atol=1e-10)
                observed=plus if direction==1 else minus
                self.assertTrue(np.isfinite(observed[n-1:]).all())

    def test_real_nondirectional_range_produces_zero_not_missing(self):
        close=np.full(12,100.)
        adx,plus,minus=gb.dmi_calc(close+1,close-1,close,3,3)
        np.testing.assert_array_equal(np.isnan(adx[:4]),True)
        np.testing.assert_allclose(adx[4:],0.)
        np.testing.assert_allclose(plus[2:],0.)
        np.testing.assert_allclose(minus[2:],0.)

    def test_zero_true_range_has_no_directional_evidence(self):
        close=np.full(12,100.)
        adx,plus,minus=gb.dmi_calc(close,close,close,3,3)
        self.assertTrue(np.isnan(adx).all())
        self.assertTrue(np.isnan(plus).all())
        self.assertTrue(np.isnan(minus).all())
