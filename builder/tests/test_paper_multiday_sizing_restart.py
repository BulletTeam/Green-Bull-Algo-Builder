"""Actual saved-revision replay worker survives process death with exact prior equity."""
import json
import os
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from builder.tests import test_single_leg_exit_evidence as fixture_module
gb=fixture_module.gb


def scenario(home,phase):
    fixed=phase.startswith("fixed-")
    if fixed:phase=phase.removeprefix("fixed-")
    d=fixture_module.fixture();first=gb.day_int("2026-12-07")
    for key,ct in list(d.opt.items()):
        if key[1]=="CE":
            t,*cols=ct
            gain=(t//1440==first)&(t%1440>=562)
            values=[a.copy() for a in cols]
            for a in values:a[gain]+=110
            d.opt[key]=(t,*values)
    raw=fixture_module.SingleLegExitEvidenceTests().raw()
    raw["ind"]={}
    raw["general"].update(chart="spot",size_mode="fixed" if fixed else "compound",capital=1000,lots=2,max_lots=10,
                          **{"from":"2026-12-07","to":"2026-12-09"})
    gb.BASE_TF=1
    expected=gb.backtest(d,raw,light="trades")["trades"]
    expected_lots=[2,2,2] if fixed else [2,4,4]
    assert [t["lots"] for t in expected]==expected_lots,expected
    gb.STORE=gb.SQLiteStore(str(Path(home)/"app.db"))
    gb.DATA.update(D=d,src={"inst":"N50"})
    gb.make_feed=lambda *args:(_ for _ in ()).throw(AssertionError("no provider"))
    original=gb.PaperReplayStore.save
    def save_checkpoint(store,sess,new=False):
        original(store,sess,new)
        if phase=="crash" and sess.get("days_done")==1 and sess.get("open"):
            # Prior day is durably closed; second-day position is durably
            # open. Kill this disposable subprocess without graceful cleanup.
            os._exit(42)
    gb.PaperReplayStore.save=save_checkpoint
    if phase=="blocked":
        gb.paper_eval=lambda *a,**k:(_ for _ in ()).throw(AssertionError("incompatible model must not restart"))
    gb.start_replay_supervisor(home)
    owner=gb.STORE.active_user()
    if phase in ("crash","baseline"):
        strategy=gb.STORE.save_strategy(owner,"Compound fixture",raw,inst="N50")
        gb.paper_start(dict(strategy_id=strategy,snapshot_hash=gb.paper_snapshot_hash(raw),mode="replay",
                            **{"from":"2026-12-07","to":"2026-12-09"},step=1,delay=0))
    for slot in list(gb.REPLAY_SLOTS.values()):
        slot["thread"].join(15)
        assert not slot["thread"].is_alive(),"model replay did not finish"
    gb.stop_replay_supervisor()
    listing,=gb.STORE.list_sessions(owner)
    saved=gb.STORE.get_session(owner,listing["id"])
    if phase=="blocked":
        assert saved["status"]=="interrupted",saved
        assert saved["recovery_disposition"]=="model_revision_changed"
        assert not gb.REPLAY_SLOTS
        Path(home,"blocked.json").write_text(json.dumps({k:saved.get(k) for k in
            ("id","closed","today","open","events","now","settings","saved_strategy_revision")},
            ensure_ascii=False,allow_nan=False))
        return
    assert saved["status"]=="done",saved.get("msg")
    assert saved["saved_strategy_revision"]==gb.paper_snapshot_hash(raw)
    assert saved["closed"]==expected,(saved["closed"],expected)
    assert [t["lots"] for t in saved["closed"]]==expected_lots
    Path(home,"result.json").write_text(json.dumps(dict(trades=saved["closed"],events=saved["events"]),
                                                  ensure_ascii=False,allow_nan=False))


class PaperMultidaySizingRestart(unittest.TestCase):
    def phase(self,home,name,expected=0):
        p=subprocess.run([sys.executable,__file__,home,name],capture_output=True,text=True,timeout=40)
        self.assertEqual(p.returncode,expected,p.stderr+p.stdout)
    def remove_model_marker(self,home):
        # Only a disposable test checkpoint is edited to simulate an older
        # published model version; historical modeled fields are not changed.
        with sqlite3.connect(str(Path(home)/"paper_replays.db")) as db:
            uid,rid,raw=db.execute("SELECT owner,run_id,snapshot FROM runs").fetchone()
            old=json.loads(raw)
            self.assertEqual(old.pop("paper_model_revision"),gb.PAPER_MODEL_REVISION)
            db.execute("UPDATE runs SET snapshot=? WHERE owner=? AND run_id=?",(json.dumps(old),uid,rid))
        return old

    def test_legacy_affected_open_checkpoint_retained_without_worker_resume(self):
        with tempfile.TemporaryDirectory() as home:
            self.phase(home,"crash",42)
            old=self.remove_model_marker(home)
            self.assertTrue(old["open"])
            self.phase(home,"blocked")
            saved=json.loads(Path(home,"blocked.json").read_text())
            self.assertEqual(saved,{k:old.get(k) for k in saved})

    def test_legacy_fixed_open_checkpoint_still_recovers(self):
        with tempfile.TemporaryDirectory() as home:
            self.phase(home,"fixed-crash",42)
            self.remove_model_marker(home)
            self.phase(home,"fixed-resume")
            self.assertEqual([t["lots"] for t in json.loads(Path(home,"result.json").read_text())["trades"]],[2,2,2])

    def test_actual_compound_replay_process_loss_matches_uninterrupted_backtest(self):
        with tempfile.TemporaryDirectory() as continuous,tempfile.TemporaryDirectory() as interrupted:
            self.phase(continuous,"baseline")
            self.phase(interrupted,"crash",42)
            self.phase(interrupted,"resume")
            self.assertEqual(json.loads(Path(continuous,"result.json").read_text()),
                             json.loads(Path(interrupted,"result.json").read_text()))


if __name__=="__main__":
    if len(sys.argv)==3:scenario(sys.argv[1],sys.argv[2])
    else:unittest.main()
