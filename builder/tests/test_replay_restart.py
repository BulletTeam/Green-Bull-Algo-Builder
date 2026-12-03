import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


def fixture(directory, phase):
    gb.STORE = gb.SQLiteStore(os.path.join(directory, "app.db"))
    d = gb.Data()
    d.du = gb.np.array([1, 2])
    d.t = gb.np.array([day * 1440 + 560 + i for day in d.du for i in range(3)])
    d.o = d.h = d.l = d.c = d.v = gb.np.ones(6)
    d.opt, d.exp_range, d.exp_lot = {}, {}, {}
    gb.DATA.update(D=d, src={"inst": "TEST"})
    if phase == "changed":
        d.c[0] = 9
    def evaluate(data, settings, now):
        return [dict(date=gb.day_str(now // 1440), side="long", case="A", entry=1,
                     lots=1, open=now % 1440 < 562, net=5, reason="close", exit=2,
                     **{"in": "09:20"})]
    gb.paper_eval = evaluate
    gb.norm_settings = lambda value: value
    original = gb.PaperReplayStore.save
    def save(store, sess, new=False):
        original(store, sess, new)
        if phase == "crash" and sess["days_done"] == 1 and sess.get("open"):
            os._exit(42)
    gb.PaperReplayStore.save = save
    gb.start_replay_supervisor(directory)
    if phase in ("crash", "baseline", "stop"):
        gb.paper_start({"settings": {"general": {"tf": 5, "sqoff": "09:22", "capital": 100},
                                     "cases": []}, "from": gb.day_str(1), "to": gb.day_str(2),
                        "step": 1, "delay": 10 if phase == "stop" else 0})
    if phase == "stop":
        assert gb.paper_control("stop")[1] == 200
        os._exit(43)
    for slot in gb.REPLAY_SLOTS.values():
        slot["thread"].join(10)
        assert not slot["thread"].is_alive()
    gb.stop_replay_supervisor()


class RestartTests(unittest.TestCase):
    def run_phase(self, directory, phase, expected=0):
        r = subprocess.run([sys.executable, __file__, directory, phase], capture_output=True,
                           text=True, timeout=20)
        self.assertEqual(r.returncode, expected, r.stderr)

    def results(self, directory):
        with sqlite3.connect(os.path.join(directory, "app.db")) as db:
            return db.execute("SELECT user_id,status,pnl,trades_json,events_json FROM trade_sessions").fetchall()

    def test_process_death_mid_position_matches_continuous_run(self):
        with tempfile.TemporaryDirectory() as crashed, tempfile.TemporaryDirectory() as baseline:
            self.run_phase(baseline, "baseline")
            self.run_phase(crashed, "crash", 42)
            self.run_phase(crashed, "resume")
            self.run_phase(crashed, "resume")
            rows = self.results(crashed)
            self.assertEqual(rows, self.results(baseline))
            self.assertEqual(len(rows), 1)
            owner, state, pnl, trades, events = rows[0]
            self.assertEqual((owner, state, pnl), ("local_admin", "done", 10))
            self.assertEqual(len(json.loads(trades)), 2)
            self.assertEqual([e["k"] for e in json.loads(events)], ["ENTRY", "EXIT"] * 2)

    def test_explicit_stop_survives_abrupt_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            self.run_phase(directory, "stop", 43)
            self.run_phase(directory, "resume")
            self.assertEqual(self.results(directory)[0][1], "stopped")

    def test_revised_data_does_not_continue(self):
        with tempfile.TemporaryDirectory() as directory:
            self.run_phase(directory, "crash", 42)
            self.run_phase(directory, "changed")
            self.assertEqual(self.results(directory)[0][1:3], ("error", 5))

    def test_single_supervisor_and_owner_checkpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            store = gb.PaperReplayStore(directory)
            try:
                with self.assertRaises(BlockingIOError):
                    gb.PaperReplayStore(directory)
                for owner in ("alice", "bob"):
                    store.save({"_uid": owner, "status": "running"}, new=True)
                store.cancel("alice")
                store.save({"_uid": "alice", "status": "running"})
                self.assertEqual({u:s["status"] for u,s in store.pending()},
                                 {"alice":"stopped","bob":"running"})
            finally:
                store.close()


if __name__ == "__main__":
    fixture(sys.argv[1], sys.argv[2])
