"""GB-08-01: local legacy backtests must not persist wrong-quantity reports.

The archive loader records exact option contract lots separately from its
legacy expiry-wide lot. The Secure Desk already rejects conflicting or
missing lot identity. Exercise the actual local historical job using
loaded SQLite input and persistence, not a direct mocked evaluator.
"""
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

import algo_builder as gb
import test_option_liquidity as fixture


class LocalSingleLotGuard(unittest.TestCase):
    def scenario(self, mode, *, basket=False):
        with tempfile.TemporaryDirectory() as home:
            _, _, start = fixture.Tests().fixture(home)
            day = gb.day_str(start//1440)
            with sqlite3.connect(Path(home)/"gb_opt.db") as conn:
                if mode == "consistent":
                    conn.execute("UPDATE contracts SET lot=65 WHERE cid=2")
                elif mode == "missing":
                    conn.execute("UPDATE contracts SET lot=NULL WHERE cid=1")
                elif mode != "conflict":
                    self.fail("invalid test scenario")
                for cid, price in ((1,10200),(2,9800)):
                    conn.execute("UPDATE obars SET o=?,h=?,l=?,c=? WHERE cid=? AND t=?",
                                 (price,price,price,price,cid,start+2))
            data = gb._load_db_raw(home,"N50",log=lambda *_:None)
            self.assertEqual(data.historical_input["source"],"sqlite_archive")
            case = dict(on=True,trigger="time",entry_time="09:16",entry=[],exit=[],
                        action="BUY",opt="CE",sl={"mode":"none","val":0},tp={"mode":"none","val":0})
            if basket:
                case["legs"]=[dict(action="BUY",opt="CE"),dict(action="SELL",opt="PE")]
            settings = dict(general=dict(tf=1,win_from="09:15",sqoff="09:17",max_trades=1,
                        slip=0,brokerage=0,charges_pct=0,**{"from":day,"to":day}),cases=[case])
            store = gb.SQLiteStore(str(Path(home)/"fixture.db"))
            owner = store.active_user()
            before = gb.DATA.copy()
            try:
                gb.DATA.update(D=data,src=dict(inst="N50",mode="db",db_dir=home))
                with patch.object(gb,"STORE",store), \
                     patch.object(gb,"make_feed",side_effect=AssertionError("Historical fixture cannot contact broker")), \
                     patch.object(gb.traceback,"print_exc"):
                    jid = gb.start_job("run",{"settings":settings})
                    for _ in range(300):
                        job=gb.JOBS[jid]
                        if job["status"] in ("done","error"):
                            break
                        time.sleep(.01)
                if not basket and mode != "consistent":
                    self.assertEqual(job["status"],"error",job)
                    self.assertIn("Exact selected historical contract lot",job["error"])
                    self.assertEqual(store.list_strategies(owner),[])
                    return
                self.assertEqual(job["status"],"done",job)
                result=job["result"];trade,=result["trades"]
                self.assertEqual(trade["net"],230 if basket else 130)
                self.assertEqual([leg["qty"] for leg in trade["legs"]] if basket else [trade["qty"]],
                                 [65,50] if basket else [65])
                self.assertTrue(result["saved_run"]["run_id"])
                self.assertEqual(len(store.list_strategies(owner)),1)
            finally:
                gb.DATA.update(before)
                store.db.close()

    def test_contradictory_local_single_contract_lot_rejected_before_receipt(self):
        self.scenario("conflict")

    def test_missing_selected_local_single_contract_lot_rejected_before_receipt(self):
        self.scenario("missing")

    def test_consistent_local_single_contract_lot_can_finish(self):
        self.scenario("consistent")

    def test_local_mixed_basket_uses_exact_per_leg_lot(self):
        self.scenario("conflict",basket=True)
