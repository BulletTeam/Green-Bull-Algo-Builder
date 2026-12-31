"""GB-09-07: actual retained historical chart keeps unknown and zero distinct."""
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb
import test_option_liquidity as archive_fixture


VOLUMES = {
    "mixed": [10, 0, None, 10, 10, 20],
    "zero": [0] * 6,
    "known": [10, 10, 10, 10, 10, 20],
}


def complete_runs(root, store):
    _, _, start = archive_fixture.Tests().fixture(root)
    day = gb.day_str(start // 1440)
    with sqlite3.connect(Path(root) / "gb_opt.db") as c:
        c.execute("CREATE TABLE ostate(cid,done)")
        c.execute("INSERT INTO ostate VALUES(1,1)")
        c.execute("DELETE FROM contracts WHERE cid=2")
        c.execute("DELETE FROM obars WHERE cid=2")
        for i in range(3, 6):
            c.execute("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",
                      (1, start+i, 10200, 10300, 10100, 10200, 100, 700))
    settings = dict(general=dict(tf=1, win_from="09:15", sqoff="09:20",
                    **{"from": day, "to": day}, max_trades=1, slip=0,
                    brokerage=0, charges_pct=0),
                    cases=[dict(on=True, entry=[], exit=[], trigger="time",
                        entry_time="09:16", action="BUY", opt="CE")])
    jobs = {}
    with patch.object(gb, "STORE", store):
        for key, volumes in VOLUMES.items():
            with sqlite3.connect(Path(root) / "gb.db") as c:
                c.execute("DELETE FROM bars")
                c.executemany("INSERT INTO bars VALUES(?,?,?,?,?,?,?)", [
                    ("N50", start+i, 24000, 24001, 23999, 24000, v)
                    for i, v in enumerate(volumes)])
            D = gb._load_db_raw(root, "N50", log=lambda *_: None)
            gb.DATA.update(D=D, src=dict(inst="N50", mode="db", db_dir=root))
            jid = gb.start_job("run", {"settings": settings})
            for _ in range(500):
                job = gb.JOBS[jid]
                if job["status"] in ("done", "error"):
                    break
                time.sleep(.01)
            assert job["status"] == "done", job
            result = job["result"]
            assert len(result["trades"]) == 1, result["meta"]
            assert result["stats"]["all"]["net"] == 130, result["stats"]["all"]
            jobs[key] = result["saved_run"]["run_id"]
    return jobs


class ChartVolumeEvidence(unittest.TestCase):
    def test_reopen_actual_saved_zero_unknown_and_positive(self):
        old = gb.DATA.copy()
        with tempfile.TemporaryDirectory() as root:
            db = str(Path(root) / "app.db")
            store = gb.SQLiteStore(db)
            try:
                jobs = complete_runs(root, store)
            finally:
                store.db.close()
            fresh = gb.SQLiteStore(db)
            try:
                with patch.object(gb, "STORE", fresh), patch.object(gb, "backtest", side_effect=AssertionError("never rerun")), patch.object(gb, "chart_data", side_effect=AssertionError("never regenerate")):
                    for key, run_id in jobs.items():
                        receipt = gb.vault_api("run", {"run_id": run_id})
                        self.assertEqual(receipt["result"]["stats"]["all"]["net"], 130)
                        chart = gb.vault_api("run_chart", {"run_id": run_id, "trade_index": 0, "leg_index": 0})
                        self.assertEqual(chart["volume_evidence_version"], 1)
                        self.assertEqual([p["v"] for p in chart["vol"]], VOLUMES[key])
                        self.assertEqual([p["t"] for p in chart["vol"]], [b["t"] for b in chart["spot"]])
                        self.assertEqual(chart["marks"]["prem"][0]["p"], 100)
            finally:
                fresh.db.close()
                gb.DATA.update(old)


    def test_partial_bucket_and_invalid_counts_never_observed(self):
        old = gb.DATA.copy()
        with tempfile.TemporaryDirectory() as root:
            store = gb.SQLiteStore(str(Path(root) / "app.db"))
            try:
                runs = complete_runs(root, store)
                receipt = store.read_completed_backtest(store.active_user(), runs["known"])
                settings = receipt["settings"]
                body = receipt["result"]["trades"][0]
                settings["general"]["tf"] = 3
                start = gb.day_int(body["date"])*1440+555
                with sqlite3.connect(Path(root) / "gb.db") as c:
                    c.execute("DELETE FROM bars WHERE t=?", (start+1,))
                D = gb._load_db_raw(root, "N50", log=lambda *_: None)
                chart = gb.chart_data(D, settings, body)
                self.assertEqual([p["v"] for p in chart["vol"]], [None, 40])
                settings["general"]["tf"] = 1
                for bad in (float("nan"), -1, .5, 2**53):
                    D.v[0] = bad
                    D._bars.clear()
                    D._cache.clear()
                    ch = gb.chart_data(D, settings, body)
                    self.assertIsNone(ch["vol"][0]["v"])
            finally:
                store.db.close()
                gb.DATA.update(old)


if __name__ == "__main__":
    unittest.main()
