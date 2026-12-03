"""Historical preview selection is explicit and does not change strategy settings."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class PayoffWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.d = gb.day_int("2026-12-03")
        self.a, self.b = self.d + 1, self.d + 8
        self.t = self.d * 1440 + 560
        self.D = SimpleNamespace(du=gb.np.array([self.d]),
            t=gb.np.array([self.t]), expiries=[self.a,self.b],
            exp_range={e:(self.t,self.t) for e in [self.a,self.b]},
            exp_lot={self.a:65,self.b:50},
            opt_contract_lot={(self.a,"CE",24000.):25},
            strikes={(e,"CE"):gb.np.array([24000.,24100.]) for e in [self.a,self.b]})
        self.raw = {"entry":{"time":"09:20","min_dte":0},"size":{"lots":2}}

    def test_historical_expiry_coverage(self):
        self.assertEqual(gb.payoff_expiry_choices(self.D),(self.d,[self.a,self.b]))
        with self.assertRaises(ValueError):
            gb.payoff_expiry_choices(self.D,"2026-12-02")
        with self.assertRaises(ValueError):
            gb.sell_preview(self.D,self.raw,expiry_str="2026-12-20")

    def test_no_future_option_bar_and_lot_multiplier(self):
        def setup(view,cfg,d,ex,te):
            self.assertTrue(view._strict_paper)
            self.assertFalse(hasattr(self.D,"_strict_paper"))
            self.assertEqual(ex,self.a)
            ct=(gb.np.array([te]),gb.np.array([100.]))
            return [{"act":"BUY","opt":"CE","strike":24000.,"lots":3,
                     "ex":ex,"role":"core","ct":ct,"j0":0}],24000.
        with patch.object(gb,"_sell_day_setup",side_effect=setup):
            r=gb.sell_preview(self.D,self.raw)
        self.assertEqual((r["expiry"],r["time"],r["source"]), (gb.day_str(self.a),"09:20","historical_dataset"))
        self.assertEqual((r["legs"][0]["lots"],r["legs"][0]["qty"],r["legs"][0]["lot_size"]),(6,150,25))
        self.assertEqual(r["legs"][0]["lot_source"],"contract")
        ct=(gb.np.array([self.t+1]),gb.np.array([100.]))
        leg={"act":"BUY","opt":"CE","strike":24000.,"lots":1,"ex":self.a,"role":"core","ct":ct,"j0":0}
        with patch.object(gb,"_sell_day_setup",return_value=([leg],24000.)):
            with self.assertRaises(ValueError):
                gb.sell_preview(self.D,self.raw)

    def test_manual_expiry_and_later_leg(self):
        def setup(view,cfg,d,ex,te):
            self.assertEqual(ex,self.a)
            ct=(gb.np.array([te]),gb.np.array([100.]))
            return [dict(act="BUY",opt="CE",strike=24000.,lots=1,ex=self.b,role="core",ct=ct,j0=0)],24000.
        with patch.object(gb,"_sell_day_setup",side_effect=setup):
            r=gb.sell_preview(self.D,self.raw,expiry_str=gb.day_str(self.a))
        self.assertTrue(r["mixed_expiry"])
        self.assertIsNone(r["margin"])
        self.assertEqual(r["legs"][0]["qty"],100)
        self.assertEqual(r["legs"][0]["ex"],gb.day_str(self.b))


if __name__=="__main__":
    unittest.main()
