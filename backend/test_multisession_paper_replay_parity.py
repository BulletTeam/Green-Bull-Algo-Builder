"""Actual in-memory multi-session replay parity and safe EOD interruption."""
from copy import deepcopy
from unittest.mock import patch
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from gb_backend.strategy.shared_paper_parity import (compare_multisession_replay_fixture,
    replay_fixture_identity,_MemoryReplayWitness)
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

    def run_fixture(self,expected=None,terminal=None):
        real_replay=gb.paper_replay
        def observe(sess):
            real_replay(sess)
            if terminal is not None:
                terminal.update(deepcopy({k:sess.get(k) for k in
                    ("status","stop_disposition","days_done","now","closed","today","open","events","mtm","day_pnl")}))
                terminal["checkpoint"]=deepcopy(sess["_checkpoint_store"].previous)
        with patch.object(gb,"paper_replay",side_effect=observe), \
             patch.object(gb,"make_feed",side_effect=AssertionError("no provider")), \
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

    def test_missing_exit_retains_closed_and_unresolved_day_without_advancing(self):
        self.data=fixture_module.fixture()
        self.data._strict_paper=True
        raw=fixture_module.settings()
        raw["general"].update(chart="spot",sqoff="09:24",win_to="09:23",max_trades=2,
                              **{"from":"2026-12-07","to":"2026-12-09"})
        raw["cases"][0].update(entry_end="09:23",time_stop=2)
        earlier=deepcopy(raw["cases"][0])
        earlier.update(entry_time="09:17",time_stop=1)
        raw["cases"].insert(0,earlier)
        with patch.object(gb,"BASE_TF",1):self.settings=gb.norm_settings(raw)
        gb._historical_input(self.data,"fixture","2026-12-07","2026-12-09","observed")
        first=gb.day_int("2026-12-07")
        for key,ct in list(self.data.opt.items()):
            if key[1]=="CE":
                keep=(ct[0]//1440!=first)|(ct[0]%1440<562)
                self.data.opt[key]=tuple(a[keep] for a in ct)
        direct=gb.clean(gb.paper_eval(self.data,self.settings,first*1440+565))
        self.assertEqual([t["open"] for t in direct],[False,True],direct)
        self.assertEqual(self.run_fixture()["reason"],"fixture_identity_mismatch")
        terminal={}
        report=self.run_fixture(replay_fixture_identity(gb,self.data,self.settings),terminal)
        self.assertEqual(report["state"],"mismatch",report)
        self.assertEqual(report["discarded_transitions"],[],report)
        self.assertEqual(report["finalized_days"],0)
        self.assertEqual(terminal["status"],"interrupted")
        self.assertEqual(terminal["stop_disposition"],"unresolved_model_position")
        self.assertEqual(terminal["closed"],[])
        self.assertEqual(terminal["today"],direct)
        self.assertEqual(terminal["open"],direct[1])
        self.assertEqual(terminal["now"],first*1440+565)
        self.assertEqual(terminal["checkpoint"]["status"],"interrupted")
        for k in ("now","days_done","closed","today","open","mtm"):
            self.assertEqual(terminal[k],terminal["checkpoint"][k],k)
        self.assertTrue(all(event["day"]=="2026-12-07" for event in terminal["events"]))
        self.assertTrue(any("terminal_open_position" in g["mismatches"] for g in report["cases"]))

    def test_strict_squareoff_candle_completes_before_finalizing(self):
        self.data._strict_paper=True
        for case in self.settings["cases"]:
            if case["on"]:case["time_stop"]=0
        first=gb.day_int("2026-12-07")
        end=first*1440+564
        at_end=gb.paper_eval(self.data,self.settings,end)
        after_end=gb.paper_eval(self.data,self.settings,end+1)
        self.assertEqual([t["open"] for t in at_end],[True,True])
        self.assertEqual([(t["open"],t["reason"],t["out"]) for t in after_end],
                         [(False,"Square-off","09:24"),(False,"Square-off","09:24")])
        terminal={}
        report=self.run_fixture(replay_fixture_identity(gb,self.data,self.settings),terminal)
        self.assertEqual(report["state"],"matched",report)
        self.assertEqual(report["finalized_days"],3)
        self.assertEqual(report["discarded_transitions"],[])
        self.assertEqual(terminal["now"],(first+2)*1440+565)
        self.assertEqual(terminal["today"],[])
        # Compound sizing admits only five trades in this fixture.
        self.assertEqual(len(terminal["closed"]),5)
        self.assertEqual([d["replay_lots"] for d in report["cases"][0]["daily"]],[[2],[1],[3]])

    def test_missing_squareoff_leg_retains_last_complete_observed_baskets(self):
        self.data._strict_paper=True
        for case in self.settings["cases"]:
            if case["on"]:case["time_stop"]=0
        first=gb.day_int("2026-12-07")
        end=first*1440+564
        for key,ct in list(self.data.opt.items()):
            if key[1]=="PE":
                keep=ct[0]!=end
                self.data.opt[key]=tuple(a[keep] for a in ct)
        retained=gb.clean(gb.paper_eval(self.data,self.settings,end))
        self.assertEqual([t["open"] for t in retained],[True,True])
        # Actual evaluator omits the incomplete basket on the completed
        # square-off sample. An absent receipt cannot prove an exit.
        self.assertEqual(gb.paper_eval(self.data,self.settings,end+1),[])
        terminal={}
        report=self.run_fixture(replay_fixture_identity(gb,self.data,self.settings),terminal)
        self.assertEqual(report["state"],"mismatch",report)
        self.assertEqual(report["discarded_transitions"],[],report)
        self.assertEqual(report["finalized_days"],0)
        self.assertEqual(terminal["status"],"interrupted")
        self.assertEqual(terminal["stop_disposition"],"unresolved_model_position")
        self.assertEqual(terminal["closed"],[])
        self.assertEqual(terminal["today"],retained)
        self.assertEqual(terminal["open"],retained[0])
        self.assertEqual(terminal["now"],end)
        self.assertEqual(terminal["checkpoint"]["today"],retained)
        self.assertEqual(terminal["checkpoint"]["status"],"interrupted")
        self.assertTrue(all(event["day"]=="2026-12-07" for event in terminal["events"]))

    def _intraday_missing_fixture(self):
        self.data._strict_paper=True
        earlier=deepcopy(self.settings["cases"][0])
        earlier.update(entry_time="09:17",time_stop=1)
        self.settings["cases"].insert(0,earlier)
        first=gb.day_int("2026-12-07")
        # Two later baskets have observed nonzero marks. The earlier basket
        # completed validly before the missing scheduled exit at 09:22.
        for key,ct in list(self.data.opt.items()):
            if key[1]=="PE":
                arrays=[a.copy() for a in ct]
                for a in arrays[1:]:
                    a[arrays[0]==first*1440+558]=53.
                    a[arrays[0]==first*1440+561]=55.
                keep=arrays[0]!=first*1440+562
                self.data.opt[key]=tuple(a[keep] for a in arrays)
        return first*1440+562

    def test_missing_intraday_exit_preserves_complete_observation_before_loss(self):
        last=self._intraday_missing_fixture()
        retained=gb.clean(gb.paper_eval(self.data,self.settings,last))
        self.assertEqual([(t["case_index"],t["open"],t["net"]) for t in retained],
                         [(0,False,30.),(1,True,50.),(3,True,50.)])
        # The completed exit minute omits both open baskets; the earlier
        # closed trade still exists. Do not accept this as an observed exit.
        self.assertEqual(gb.clean(gb.paper_eval(self.data,self.settings,last+1)),retained[:1])
        terminal={}
        report=self.run_fixture(replay_fixture_identity(gb,self.data,self.settings),terminal)
        self.assertEqual(report["state"],"mismatch",report)
        self.assertEqual(report["discarded_transitions"],[],report)
        self.assertEqual(report["finalized_days"],0)
        self.assertEqual(terminal["status"],"interrupted")
        self.assertEqual(terminal["stop_disposition"],"unresolved_model_position")
        self.assertEqual(terminal["closed"],[])
        self.assertEqual(terminal["today"],retained)
        self.assertEqual(terminal["open"],retained[1])
        self.assertEqual(terminal["now"],last)
        self.assertEqual(terminal["day_pnl"],130.)
        self.assertEqual(terminal["mtm"][-1],[last,130.])
        self.assertEqual([m[0] for m in terminal["mtm"]],list(range(last-6,last+1)))
        self.assertEqual([(e["k"],e["t"]) for e in terminal["events"]],
                         [("ENTRY","09:18"),("EXIT","09:19"),("ENTRY","09:21"),("ENTRY","09:21")])
        self.assertTrue(all(e["day"]=="2026-12-07" for e in terminal["events"]))
        self.assertEqual(terminal["checkpoint"]["status"],"interrupted")
        for k in ("now","days_done","closed","today","open","mtm"):
            self.assertEqual(terminal[k],terminal["checkpoint"][k],k)
        self.assertEqual([c["case_index"] for c in report["cases"]
                          if "terminal_open_position" in c["mismatches"]],[1,3])

    def test_witness_independently_detects_intraday_receipt_loss(self):
        last=self._intraday_missing_fixture()
        witness=_MemoryReplayWitness(gb,self.settings["cases"])
        # Exercise the bare tick, bypassing replay's acceptance guard so the
        # witness itself must reject disappearance before a day transition.
        sess=dict(mode="replay",status="running",settings=self.settings,now=0,
                  days_done=0,closed=[],today=[],open=None,events=[],mtm=[],
                  _checkpoint_store=witness)
        gb.paper_tick(sess,self.data,last)
        witness.save(sess)
        gb.paper_tick(sess,self.data,last+1)
        witness.save(sess)
        self.assertEqual([t["case_index"] for t in witness.discarded],[1,3])
        self.assertEqual(witness.issues[0],set())
        for ci in (1,3):
            self.assertIn("intraday_retained_trade_discarded",witness.issues[ci])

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
