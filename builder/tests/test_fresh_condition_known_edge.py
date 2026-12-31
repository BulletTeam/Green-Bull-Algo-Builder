"""A fresh model entry requires an observed false predecessor, not unknown."""
import unittest
import hashlib,json,tempfile
from pathlib import Path
from unittest.mock import Mock,patch
import numpy as np
import test_model_condition_bar_evidence as witness
gb=witness.gb


class FreshConditionKnownEdge(unittest.TestCase):
    def conditions(self):
        return [dict(gb.slot("close","above","number",0),group_open=1),
                dict(gb.slot("volume","above","number",50),group_close=1),
                gb.slot("close","below","number",0,join="OR")]

    def raw(self,premium=False):
        raw=witness.ModelConditionBarEvidenceTests().raw(dict(trigger="cond",entry_start="09:20",entry_end="09:20",entry=self.conditions()),fresh=True)
        if premium:raw["general"]["chart"]="prem"
        return raw

    def model(self,prior,premium=False):
        fixture=witness.ModelConditionBarEvidenceTests();D=fixture.fixture()
        values=np.full(len(D.t),100.);values[3]=prior
        if premium:
            key=next(iter(D.opt));D.opt_liq={key:(values,np.full(len(values),100.),1)}
        else:D.v=values
        return fixture.run_model(D,self.raw(premium))

    def test_actual_spot_and_premium_unknown_is_not_false(self):
        for premium in (False,True):
            with self.subTest(premium=premium):
                self.assertEqual(self.model(np.nan,premium),[])
                self.assertEqual(self.model(100,premium),[])
                trade,=self.model(0,premium)
                self.assertEqual(trade["in"],"09:20")

    def test_grouped_kleene_truth_and_known_distinction(self):
        S={"close":np.array([1,1,-1,1]),"volume":np.array([np.nan,100.,np.nan,0.])}
        truth,known=gb.eval_cond_evidence(S,self.conditions(),4)
        self.assertEqual(truth.tolist(),[False,True,True,False])
        self.assertEqual(known.tolist(),[False,True,True,True])
        self.assertEqual(gb.eval_cond(S,self.conditions(),4).tolist(),truth.tolist())

    def test_semantic_checkpoint_scope_and_bound_recovery_guard(self):
        with patch.object(gb,"BASE_TF",1):
            affected=gb.norm_settings(self.raw())
            timed=gb.norm_settings(witness.ModelConditionBarEvidenceTests().raw({},fresh=True))
            nonfresh=gb.norm_settings(witness.ModelConditionBarEvidenceTests().raw(dict(trigger="cond",entry=self.conditions()),fresh=False))
            legacy_premium=gb.norm_settings(witness.ModelConditionBarEvidenceTests().raw({},fresh=True))
            legacy_premium["general"]["chart"]="prem"
        for settings,required in ((affected,True),(timed,False),(nonfresh,False),(legacy_premium,True)):
            self.assertIs(gb.paper_fresh_entry_revision_required(settings),required)
            self.assertIs(gb.paper_fresh_entry_revision_matches({"settings":settings}),not required)
            self.assertTrue(gb.paper_fresh_entry_revision_matches({"settings":settings,"fresh_entry_revision":gb.PAPER_FRESH_ENTRY_REVISION}))
        self.assertFalse(gb.paper_fresh_entry_revision_matches({"settings":{},"fresh_entry_revision":gb.PAPER_FRESH_ENTRY_REVISION}))
        D=witness.ModelConditionBarEvidenceTests().fixture();owner="fixture-owner";route={"live_orders_enabled":False}
        binding={"authority":"postgresql","provider":"groww","owner":owner,"instrument":"N50","route":route}
        snapshot={"status":"running","execution_mode":"paper","mode":"live","live_orders_enabled":False,
                  "execution_started_minute":int(D.t[5]),"inst":"N50","settings":affected,
                  "feed_binding":binding,"replay_data_sha256":gb.replay_dataset_digest(D),
                  "strategy_revision":hashlib.sha256(json.dumps(affected,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()}
        class Feed:strict_complete=True
        store=Mock();clock=Mock(side_effect=AssertionError("clock must not be reached"))
        with self.assertRaisesRegex(ValueError,"fresh condition revision incompatible"):
            gb.recover_bound_paper_run(owner,route,Feed(),store,D,snapshot,1,clock=clock)
        store.claim_recovery.assert_not_called();clock.assert_not_called()

    def test_actual_saved_replay_receipt_persists_revision(self):
        fixture=witness.ModelConditionBarEvidenceTests();D=fixture.fixture();D.v[3]=0
        raw=self.raw();day=gb.day_str(int(D.du[0]));old=gb.DATA.copy()
        with tempfile.TemporaryDirectory() as root:
            store=gb.SQLiteStore(str(Path(root)/"app.db"))
            gb.DATA.update(D=D,src={"inst":"N50"})
            try:
                owner=store.active_user();sid=store.save_strategy(owner,"Fresh evidence fixture",raw,inst="N50")
                with patch.object(gb,"STORE",store),patch.object(gb,"REPLAY_STORE",None),patch.object(gb,"REPLAY_SLOTS",{}),patch.object(gb,"BASE_TF",1),patch.object(gb,"make_feed",side_effect=AssertionError("no broker")):
                    gb.start_replay_supervisor(root)
                    try:
                        run=gb.paper_start(dict(strategy_id=sid,snapshot_hash=gb.paper_snapshot_hash(raw),mode="replay",**{"from":day,"to":day},step=1,delay=0))
                        worker=gb.REPLAY_SLOTS[(owner,run)]["thread"];worker.join(10)
                        self.assertFalse(worker.is_alive());receipt=store.get_session(owner,run)
                        self.assertEqual(receipt["status"],"done")
                        self.assertEqual(receipt["fresh_entry_revision"],gb.PAPER_FRESH_ENTRY_REVISION)
                        self.assertTrue(gb.paper_fresh_entry_revision_matches(receipt))
                        self.assertEqual(len(receipt["closed"]),1)
                        self.assertEqual(receipt["closed"][0]["in"],"09:20")
                    finally:gb.stop_replay_supervisor()
            finally:store.db.close();gb.DATA.update(old)

if __name__=="__main__":unittest.main()
