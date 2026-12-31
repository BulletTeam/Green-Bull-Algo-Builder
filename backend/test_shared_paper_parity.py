"""Actual shared evaluator dry-run, never provider or production data."""
from copy import deepcopy
from unittest.mock import patch
import unittest

from gb_backend.strategy.shared_paper_parity import compare_shared_paper_fixture,fixture_identity
import test_strategy_parity as fixture_module
gb=fixture_module.gb


class SharedPaperFixtureParity(unittest.TestCase):
    def setUp(self):
        fixture=fixture_module.StrategyParity();fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        data=self.data=fixture.d
        raw=fixture.raw
        partial=deepcopy(raw["cases"][0]);partial.update(name="Same",basket={})
        partial["legs"][0].update(lots=2,tg=dict(on=True,unit="pct",t1=dict(val=1,qty=50)))
        roll=deepcopy(raw["cases"][0]);roll.update(name="Same",basket=dict(adjust=True,adj_ratio=2.05,adj_delta=0,adj_max=1,adjust_search_steps=2))
        roll["legs"][0].update(action="SELL",role="main")
        for col in data.opt[(fixture.near,"PE",23950.)][1:]:col[3:]=101
        reentry=deepcopy(raw["cases"][0]);reentry.update(name="Re-entry",time_stop=0,
            basket=dict(reentry=1,reentry_mode="asap",on_leg_sl="none"))
        reentry["legs"][0].update(action="SELL",role="main",exp="next")
        reentry["legs"][1]["action"]="BUY"
        for leg in reentry["legs"]:
            leg.update(sl=dict(mode="pts",val=1),tp=dict(mode="none"),tg=dict(on=False))
        self.settings=gb.norm_settings(dict(raw,ind={},cases=[partial,dict(on=False),roll,reentry]))
        data._strict_paper=True;data._basket_catalog_strikes=data.strikes.copy()
        self.contracts=[dict(expiry=gb.day_str(expiry),option_type=opt,strike=strike,lot_size=10,
                         tick_size="0.05",groww_symbol="NSE-PARITY"+str(i),exchange_token=str(i+10))
                         for i,(expiry,opt,strike) in enumerate(data.opt)]
        self.identity=fixture_identity(gb,data,self.settings,self.contracts,"NSE")

    def run_fixture(self):
        with patch.object(gb,"make_feed",side_effect=AssertionError("no provider")), \
             patch.object(gb,"tg_send",side_effect=AssertionError("no external notifications")), \
             patch.object(gb,"send_alert",side_effect=AssertionError("no external notifications")):
            return compare_shared_paper_fixture(gb,self.data,self.settings,self.contracts,"NSE",expected=self.identity)

    def test_same_fixture_actual_multicase_backtest_paper_and_synthetic_events(self):
        before=gb.replay_dataset_digest(self.data)
        report=self.run_fixture()
        self.assertEqual(report["state"],"matched",report)
        self.assertFalse(report["execution_eligible"] or report["live_orders_enabled"] or report["real_market_certified"])
        self.assertTrue(report["synthetic_only"])
        self.assertEqual([x["case_index"] for x in report["cases"]],[0,2,3])
        a,b,c=report["cases"]
        self.assertEqual(a["case_name"],b["case_name"])
        self.assertGreater(a["synthetic_event_counts"]["partial"],0)
        self.assertIn("modeled_roll_close",b["observed_model_states"])
        self.assertIn("modeled_pending_reentry",c["observed_model_states"])
        self.assertGreater(c["synthetic_event_counts"]["entry"],2)
        for case in report["cases"]:
            self.assertEqual(case["historical_receipt_sha256"],case["paper_receipt_sha256"])
            self.assertFalse(case["mismatches"])
            self.assertGreater(case["historical_trade_count"],0)
        self.assertEqual(self.run_fixture(),report)
        self.assertEqual(gb.replay_dataset_digest(self.data),before)

    def test_different_pinned_settings_source_catalog_or_clock_cannot_substitute(self):
        general=self.settings["general"]
        old=general["capital"];general["capital"]=old+100
        self.assertEqual(self.run_fixture()["reason"],"fixture_identity_mismatch")
        general["capital"]=old
        value=self.data.v[0];self.data.v[0]=value+1
        self.assertEqual(self.run_fixture()["reason"],"fixture_identity_mismatch")
        self.data.v[0]=value
        key=next(iter(self.data._basket_catalog_strikes))
        old_strikes=self.data._basket_catalog_strikes[key]
        self.data._basket_catalog_strikes[key]=old_strikes.copy()+1
        self.assertEqual(self.run_fixture()["reason"],"fixture_identity_mismatch")
        self.data._basket_catalog_strikes[key]=old_strikes
        clock=self.data.t[-1];self.data.t[-1]=clock-1
        self.assertEqual(self.run_fixture()["reason"],"fixture_identity_mismatch")
        self.data.t[-1]=clock
        self.assertEqual(fixture_identity(gb,self.data,self.settings,self.contracts,"NSE"),self.identity)

    def test_revised_per_case_prefix_is_not_reported_as_matching(self):
        # Simulate a faulty historical serializer, without changing the
        # actual Paper evaluator or using fake fills as successful evidence.
        original=gb.backtest
        def altered(data,settings,**kwargs):
            result=original(data,settings,**kwargs)
            if kwargs.get("now") is None:
                result=deepcopy(result)
                t=next(x for x in result["trades"] if x["case_index"]==2)
                t["net"]+=1
            return result
        with patch.object(gb,"backtest",side_effect=altered):
            report=self.run_fixture()
        self.assertEqual(report["state"],"mismatch",report)
        self.assertIn("terminal_trade_receipt_mismatch",report["cases"][1]["mismatches"])
        self.assertEqual(report["cases"][0]["state"],"matched")


if __name__=="__main__":unittest.main()
