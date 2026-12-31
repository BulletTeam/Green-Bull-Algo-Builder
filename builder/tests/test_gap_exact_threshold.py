"""Exact nominal gap limit and independent old Paper recovery fence."""
from pathlib import Path
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb
from builder.tests import test_session_level_evidence as session
from builder.tests import test_model_condition_bar_evidence as conditions


class ExactGapThreshold(unittest.TestCase):
    def fixture(self,opening):
        D,day=session.SessionLevelEvidenceTests().fixture(opening=opening)
        ex=D.expiries[0];key=(ex,"PE",100.)
        D.opt[key]=tuple(a.copy() for a in D.opt[(ex,"CE",100.)])
        D.opt_contract_lot[key]=5;D.strikes[(ex,"PE")]=np.array([100.])
        return D,day

    def test_both_signs_and_next_representable_above_below_single_basket_paper(self):
        values=[(105.,False),(95.,False),(105.00000000000001,True),(94.99999999999999,True),
                (np.nextafter(105.,-np.inf),False),(np.nextafter(95.,np.inf),False)]
        for price,exceeds in values:
            with self.subTest(price=price):
                D,d=self.fixture(price)
                self.assertIs(gb.observed_session_gap_exceeds(D,d,5.),exceeds)
                if price in (105.,95.):self.assertEqual(abs(gb.observed_session_gap(D,d)),5.)
                for basket in (False,True):
                    raw=conditions.ModelConditionBarEvidenceTests().raw({})
                    raw["general"].update(gap_max=5.,**{"from":gb.day_str(d),"to":gb.day_str(d)})
                    if basket:
                        legs=[gb.default_leg("BUY","CE"),gb.default_leg("SELL","PE")]
                        for leg in legs:leg.update(sl=dict(mode="none"),tp=dict(mode="none"))
                        raw["cases"][0]["legs"]=legs
                    with patch.object(gb,"BASE_TF",1):
                        bt=gb.backtest(D,raw,light="trades")
                        paper=gb.paper_eval(D,raw,d*1440+566)
                    self.assertEqual(len(bt["trades"]),0 if exceeds else 1)
                    self.assertEqual(paper,bt["trades"])
                    if exceeds:self.assertGreaterEqual(bt["meta"]["skipped"].get("গ্যাপ ফিল্টার",0),1)
                sell=gb.sell_defaults()
                sell["entry"].update(time="09:20",gap_max=5.)
                sell["exit"]["time"]="09:25"
                for leg in sell["legs"]:leg.update(sl=0,tp=0)
                direct=gb.sell_backtest(D,sell)
                self.assertEqual(len(direct["trades"]),0 if exceeds else 1)
                if exceeds:self.assertEqual(direct["meta"]["skipped"].get("গ্যাপ ফিল্টার"),1)

    def test_missing_current_open_or_prior_close_unknown(self):
        for args in ({"missing_open":True},{"missing_prior":[374]}):
            D,d=session.SessionLevelEvidenceTests().fixture(**args)
            self.assertIsNone(gb.observed_session_gap_exceeds(D,d,5.))
            self.assertIsNone(gb.observed_session_gap(D,d))

    def test_legacy_enabled_gap_interrupted_with_retained_receipt_no_eval(self):
        D,d=self.fixture(105.)
        old_data=gb.DATA.copy()
        with tempfile.TemporaryDirectory() as root:
            store=gb.SQLiteStore(str(Path(root)/"app.db"))
            gb.DATA.update(D=D,src={"inst":"N50"})
            try:
                settings={"general":{"gap_max":5,"capital":100,"tf":1},"cases":[]}
                checkpoint={"_uid":"local_admin","id":"legacy-gap","name":"Legacy gap",
                    "status":"running","mode":"replay","inst":"N50","settings":settings,
                    "replay_data_sha256":gb.replay_dataset_digest(D),"today":[],"open":None,
                    "closed":[{"net":5,"date":gb.day_str(d-1),"open":False}],
                    "events":[{"k":"EXIT","msg":"Prior modeled exit"}],"from":gb.day_str(d-1),
                    "to":gb.day_str(d),"started":"2026-12-03","days_done":1,"n_days":2}
                old=gb.PaperReplayStore(root)
                try:old.save(checkpoint,new=True)
                finally:old.close()
                self.assertFalse(gb.paper_gap_filter_revision_matches(checkpoint))
                self.assertTrue(gb.paper_gap_filter_revision_matches(dict(checkpoint,gap_filter_revision=gb.PAPER_GAP_FILTER_REVISION)))
                self.assertTrue(gb.paper_gap_filter_revision_matches(dict(checkpoint,settings={"general":{"gap_max":0}})))
                with patch.object(gb,"STORE",store),patch.object(gb,"REPLAY_STORE",None),patch.object(gb,"REPLAY_SLOTS",{}),patch.object(gb,"paper_eval",side_effect=AssertionError("old gap model must not run")):
                    gb.start_replay_supervisor(root)
                    try:
                        self.assertEqual(gb.REPLAY_STORE.pending(),[])
                        archived=store.get_session("local_admin",checkpoint["id"])
                        self.assertEqual(archived["status"],"interrupted")
                        self.assertEqual(archived["gap_filter_recovery"],"unverified_model_revision")
                        self.assertEqual(archived["pnl"],5)
                        self.assertEqual(archived["closed"],checkpoint["closed"])
                        self.assertEqual(archived["events"],checkpoint["events"])
                        self.assertIsNone(store.get_session("another-owner",checkpoint["id"]))
                    finally:gb.stop_replay_supervisor()
                    # Subsequent supervisor start never resumes the archived run.
                    gb.start_replay_supervisor(root)
                    try:self.assertEqual(gb.REPLAY_STORE.pending(),[])
                    finally:gb.stop_replay_supervisor()
            finally:store.db.close();gb.DATA.update(old_data)

    def test_new_saved_positive_gap_replay_persists_model_revision(self):
        D,d=self.fixture(105.)
        old=gb.DATA.copy()
        with tempfile.TemporaryDirectory() as root:
            store=gb.SQLiteStore(str(Path(root)/"app.db"))
            gb.DATA.update(D=D,src={"inst":"N50"})
            try:
                raw=conditions.ModelConditionBarEvidenceTests().raw({})
                raw["general"].update(gap_max=5.,**{"from":gb.day_str(d),"to":gb.day_str(d)})
                owner=store.active_user()
                sid=store.save_strategy(owner,"Exact gap revision",raw,inst="N50")
                with patch.object(gb,"STORE",store),patch.object(gb,"REPLAY_STORE",None),patch.object(gb,"REPLAY_SLOTS",{}),patch.object(gb,"BASE_TF",1),patch.object(gb,"make_feed",side_effect=AssertionError("no broker")):
                    gb.start_replay_supervisor(root)
                    try:
                        run=gb.paper_start(dict(strategy_id=sid,snapshot_hash=gb.paper_snapshot_hash(raw),
                            mode="replay",**{"from":gb.day_str(d),"to":gb.day_str(d)},step=1,delay=0))
                        worker=gb.REPLAY_SLOTS[(owner,run)]["thread"]
                        worker.join(10)
                        self.assertFalse(worker.is_alive())
                        receipt=store.get_session(owner,run)
                        self.assertEqual(receipt["status"],"done")
                        self.assertEqual(receipt["gap_filter_revision"],gb.PAPER_GAP_FILTER_REVISION)
                        self.assertTrue(gb.paper_gap_filter_revision_matches(receipt))
                        self.assertEqual(len(receipt["closed"]),1)
                        self.assertEqual(receipt["pnl"],2.5)
                    finally:gb.stop_replay_supervisor()
            finally:store.db.close();gb.DATA.update(old)

    def test_bound_legacy_positive_filter_rejected_before_claim_or_clock(self):
        D,d=self.fixture(105.)
        owner="fixture-owner";route={"live_orders_enabled":False}
        settings={"general":{"gap_max":5}}
        binding={"authority":"postgresql","provider":"groww","owner":owner,"instrument":"N50","route":route}
        snapshot={"status":"running","execution_mode":"paper","mode":"live","live_orders_enabled":False,
            "execution_started_minute":d*1440+560,"inst":"N50","settings":settings,
            "feed_binding":binding,"replay_data_sha256":gb.replay_dataset_digest(D),
            "strategy_revision":hashlib.sha256(json.dumps(settings,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()}
        class Feed:strict_complete=True
        store=Mock();clock=Mock(side_effect=AssertionError("clock not reached"))
        with self.assertRaisesRegex(ValueError,"gap filter revision incompatible"):
            gb.recover_bound_paper_run(owner,route,Feed(),store,D,snapshot,1,clock=clock)
        store.claim_recovery.assert_not_called();clock.assert_not_called()


if __name__=="__main__":unittest.main()
