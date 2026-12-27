"""Premium condition and chart use exact existing option-volume evidence."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from builder.tests.test_premium_contract_scope import fixture, settings, model, gb


class PremiumVolumeEvidenceTests(unittest.TestCase):
    def raw(self, op='above', value=100):
        raw = settings()
        raw['general']['fresh'] = False
        raw['cases'][0].update(trigger='cond', entry_start='09:20', entry=[gb.slot('volume',op,'number',value)])
        return raw

    def add_volume(self, D, value=200.):
        D.opt_liq = {key:(np.full(len(ct[0]),value), None, 1) for key,ct in D.opt.items()}

    def test_observed_option_volume_drives_actual_premium_trade_and_chart(self):
        D = fixture()
        self.add_volume(D)
        raw = self.raw()
        out = model(D, raw)
        self.assertEqual(len(out['trades']), 3)
        t = out['trades'][0]
        self.assertEqual(t['in'], '09:20')
        with patch.object(gb, 'BASE_TF', 1):
            chart = gb.chart_data(D, raw, t)
            replay = gb.paper_eval(D, raw, gb.day_int(t['date'])*1440+562)
        pane = next(p for p in chart['ppan'] if p['id']=='volume')
        self.assertTrue(pane['data'])
        self.assertTrue(all(p['v']==200. for p in pane['data']))
        self.assertEqual(replay,[t])

    def test_unknown_option_volume_is_not_observed_zero_signal(self):
        D = fixture()
        self.assertEqual(model(D, self.raw('below', 1))['trades'], [])
        D = fixture()
        self.add_volume(D, value=0.)
        self.assertEqual(len(model(D, self.raw('below', 1))['trades']), 3)

    def test_exact_array_validation_and_chart_identity_fallback(self):
        D = fixture()
        key, ct = next(iter(D.opt.items()))
        volume = np.full(len(ct[0]),200.)
        volume[:4] = [0., np.nan, -1., .5]
        D.opt_liq = {key:(volume,None,1)}
        V = gb.contract_view(D,ct)
        np.testing.assert_array_equal(V.v[:5], [0,np.nan,np.nan,np.nan,200])
        D.opt_liq[key] = (volume[:-1],None,1)
        self.assertTrue(np.isnan(gb.contract_view(D,ct).v).all())
        D.opt_liq[key] = (volume,None,None)
        self.assertTrue(np.isnan(gb.contract_view(D,ct).v).all())

    def test_strict_paper_does_not_use_future_option_volume(self):
        D = fixture()
        D._strict_paper = True
        self.add_volume(D, value=0.)
        day = gb.day_int('2026-12-07')
        for key, ct in D.opt.items():
            D.opt_liq[key][0][ct[0] == day*1440+560] = 200.
        raw = self.raw()
        with patch.object(gb, 'BASE_TF', 1):
            self.assertEqual(gb.paper_eval(D, raw, day*1440+560), [])
            trade, = gb.paper_eval(D, raw, day*1440+563)
        self.assertEqual(trade['in'], '09:21')

    def test_fully_absent_minute_restarts_volume_average_and_blocks_vwap(self):
        D = fixture()
        key, ct = next(iter(D.opt.items()))
        keep = np.arange(len(ct[0])) != 2
        ct = tuple(a[keep] for a in ct)
        D.opt[key] = ct
        D.opt_liq = {key:(np.full(len(ct[0]),200.),None,1)}
        inds = gb.default_settings()['ind']
        inds['vol']['len'] = 2
        S,_ = gb.compute_sources(gb.contract_view(D,ct),1,inds)
        self.assertEqual(S['volume'][2],200.)
        self.assertTrue(np.isnan(S['volsma'][2]))
        self.assertEqual(S['volsma'][3],200.)
        self.assertTrue(np.isnan(S['vwap'][3]))

    def test_premium_vwap_does_not_fill_missing_volume_with_equal_weights(self):
        D = fixture()
        key, ct = next(iter(D.opt.items()))
        volume = np.full(len(ct[0]),200.)
        volume[2] = np.nan
        D.opt_liq = {key:(volume,None,1)}
        V = gb.contract_view(D,ct)
        inds = gb.default_settings()['ind']
        inds['vol']['len'] = 2
        S,B = gb.compute_sources(V,1,inds)
        self.assertAlmostEqual(S['vwap'][1], (ct[4][0]+ct[4][1])/2)
        self.assertTrue(np.isnan(S['volume'][2]))
        self.assertTrue(np.isnan(S['volsma'][3]))
        self.assertTrue(np.isnan(S['vwap'][4]))
        self.assertTrue(np.isfinite(S['vwap'][45]))
        D.opt_liq[key] = (np.zeros(len(ct[0])),None,1)
        S,_ = gb.compute_sources(gb.contract_view(D,ct),1,inds)
        self.assertTrue(np.isnan(S['vwap']).all())


if __name__ == '__main__':
    unittest.main()
