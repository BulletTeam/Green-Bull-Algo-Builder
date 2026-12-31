"""Actual in-memory multi-session replay parity and unresolved EOD defect."""
from copy import deepcopy
from unittest.mock import patch
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from gb_backend.strategy.shared_paper_parity import compare_multisession_replay_fixture,replay_fixture_identity
from builder.tests import test_premium_contract_scope as fixture_module
gb=fixture_module.gb


class MultisessionPaperReplayParity(unittest.TestCase):
    def setUp(self):
        data=self.data=fixture_module.fixture()
        first=gb.day_int("2026-12-07")
        for key,ct in list(data.opt.items()):
            t=ct[0];p=gb.np.full(len(t),100. if key[1]=="CE" else 50.)
            if key[1]=="CE":
                p[(t//1440==first)&(t%1440>=562)]=50.007
                p[(t//1440==first+1)&(t%1440>=562)]=299.986
            data.opt[key]=(t,p.copy(),p.copy(),p.copy(),p.copy())
        raw=dict(general=dict(chart="spot",tf=1,win_from="09:15",win_to="09:23",sqoff="09:24",
                 capital=1000,lots=2,size_mode="compound",max_lots=10,slip=0,brokerage=0,charges_pct=0,
                 **{"from":"2026-12-07","to":"2026-12-09"}),
                 ind={},cases=[dict(on=True,name="Same",trigger="time",entry_time="09:20",
                 time_stop=2,basket={},legs=[dict(action="BUY",opt=opt,strike=dict(mode="offset",off=0),
                 sl=dict(mode="none"),tp=dict(mode="none")) for opt in ("CE","PE")])])
        b=deepcopy(raw["cases"][0]);b["legs"][0]["action"]="SELL"
        raw["cases"]=[raw["cases"][0],dict(on=False),b]
        with patch.object(gb,"BASE_TF",1):self.settings=gb.norm_settings(raw)
        gb._historical_input(data,"fixture","2026-12-07","2026-12-09","observed")
        self.identity=replay_fixture_identity(gb,data,self.settings)

    def run_fixture(self,expected=None):
        with patch.object(gb,"make_feed",side_effect=AssertionError("no provider")), \
             patch.object(gb,"paper_save",side_effect=AssertionError("no local storage")), \
             patch.object(gb,"start_replay_supervisor",side_effect=AssertionError("no supervisor")), \
             patch.object(gb,"paper_live",side_effect=AssertionError("no live path")), \
             patch.object(gb,"tg_send",side_effect=AssertionError("no external notifications")), \
             patch.object(gb,"send_alert",side_effect=AssertionError("no external notifications")):
            return compare_multisession_replay_fixture(gb,self.data,self.settings,expected=expected or self.identity)

    def test_actual_saved_model_replay_matches_multicase_settled_cents_and_sizing(self):
        report=self.run_fixture()
        self.assertEqual(report["state"],"matched",report)
        self.assertEqual(report["session_count"],3)
        self.assertEqual(report["finalized_days"],3)
        self.assertGreater(report["checkpoint_count"],3)
        self.assertEqual(report["discarded_transitions"],[])
        self.assertFalse(report["execution_eligible"] or report["live_orders_enabled"] or report["real_market_certified"])
        self.assertEqual([g["case_index"] for g in report["cases"]],[0,2])
        a,b=report["cases"]
        self.assertEqual(a["case_name"],b["case_name"])
        self.assertEqual([d["replay_lots"] for d in a["daily"]],[[2],[1],[3]])
        self.assertEqual([d["replay_settled_cents"] for d in a["daily"]],[-49993,50000,50000])
        self.assertNotEqual(a["daily"],b["daily"])
        for case in report["cases"]:
            self.assertEqual(case["historical_receipt_sha256"],case["replay_receipt_sha256"])
            self.assertFalse(case["mismatches"])
        self.assertEqual(self.run_fixture(),report)

    def test_current_eod_discard_is_reported_not_mistaken_for_historical_no_trade(self):
        # Use the existing single-leg missing-deadline fixture, which
        # explicitly retains a Paper mark after the scheduled exit. The
        # basket evaluator may decline entry entirely on missing coverage.
        self.data=fixture_module.fixture()
        self.data._strict_paper=True
        raw=fixture_module.settings()
        raw["general"].update(sqoff="09:24",win_to="09:23",max_trades=1,
                              **{"from":"2026-12-07","to":"2026-12-09"})
        raw["cases"][0].update(entry_end="09:23",time_stop=2)
        with patch.object(gb,"BASE_TF",1):self.settings=gb.norm_settings(raw)
        gb._historical_input(self.data,"fixture","2026-12-07","2026-12-09","observed")
        first=gb.day_int("2026-12-07")
        for key,ct in list(self.data.opt.items()):
            if key[1]=="CE":
                keep=(ct[0]//1440!=first)|(ct[0]%1440<562)
                self.data.opt[key]=tuple(a[keep] for a in ct)
        direct=gb.paper_eval(self.data,self.settings,first*1440+563)
        self.assertTrue(any(t["open"] for t in direct),direct)
        self.assertEqual(self.run_fixture()["reason"],"fixture_identity_mismatch")
        report=self.run_fixture(replay_fixture_identity(gb,self.data,self.settings))
        self.assertEqual(report["state"],"mismatch",report)
        self.assertTrue(report["discarded_transitions"],report)
        self.assertTrue(any(t["retained_open"] and t["trade_date"]=="2026-12-07" for t in report["discarded_transitions"]))
        self.assertTrue(any("eod_unresolved_trade_discarded" in g["mismatches"] for g in report["cases"]))
        self.assertGreater(report["finalized_days"],1)

    def test_changed_saved_settings_or_clock_cannot_substitute(self):
        old=self.settings["general"]["capital"]
        self.settings["general"]["capital"]=old+1
        self.assertEqual(self.run_fixture()["reason"],"fixture_identity_mismatch")
        self.settings["general"]["capital"]=old
        t=self.data.t[-1];self.data.t[-1]=t-1
        self.assertEqual(self.run_fixture()["reason"],"fixture_identity_mismatch")
        self.data.t[-1]=t
        self.assertEqual(replay_fixture_identity(gb,self.data,self.settings),self.identity)


if __name__=="__main__":unittest.main()
