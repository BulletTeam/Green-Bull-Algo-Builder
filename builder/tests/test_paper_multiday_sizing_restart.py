"""Actual saved-revision replay worker survives process death with exact prior equity."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from builder.tests import test_single_leg_exit_evidence as fixture_module
gb=fixture_module.gb


def scenario(home,phase):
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
    raw["general"].update(chart="spot",size_mode="compound",capital=1000,lots=2,max_lots=10,
                          **{"from":"2026-12-07","to":"2026-12-09"})
    gb.BASE_TF=1
    expected=gb.backtest(d,raw,light="trades")["trades"]
    assert [t["lots"] for t in expected]==[2,4,4],expected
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
    assert saved["status"]=="done",saved.get("msg")
    assert saved["saved_strategy_revision"]==gb.paper_snapshot_hash(raw)
    assert saved["closed"]==expected,(saved["closed"],expected)
    assert [t["lots"] for t in saved["closed"]]==[2,4,4]
    Path(home,"result.json").write_text(json.dumps(dict(trades=saved["closed"],events=saved["events"]),
                                                  ensure_ascii=False,allow_nan=False))


class PaperMultidaySizingRestart(unittest.TestCase):
    def phase(self,home,name,expected=0):
        p=subprocess.run([sys.executable,__file__,home,name],capture_output=True,text=True,timeout=40)
        self.assertEqual(p.returncode,expected,p.stderr+p.stdout)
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
