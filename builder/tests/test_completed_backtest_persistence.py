"""GB-09-09: execute the real historical job, reopen from an independent session."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_option_liquidity as fixture
import algo_builder as gb


class CompletedRun(unittest.TestCase):
    def test_preexisting_summary_only_library_survives_upgrade(self):
        with tempfile.TemporaryDirectory() as home:
            db=str(Path(home)/"app.db")
            store=gb.SQLiteStore(db)
            owner=store.active_user()
            settings={"general":{"tf":5},"cases":[]}
            summary={"n":2,"net":145,"dd":20}
            sid=store.save_strategy(owner,"Old strategy",settings,stats=summary,inst="N50")
            # The predecessor schema had the same strategies table but no
            # completed_backtests table. Reopen with the new schema initializer.
            store.db.execute("DROP TABLE completed_backtests")
            store.db.execute("DROP TABLE strategy_revisions")
            store.db.commit()
            store.db.close()
            reopened=gb.SQLiteStore(db)
            try:
                with patch.object(gb,"STORE",reopened),patch.object(gb,"backtest",side_effect=AssertionError("no rerun")):
                    record=gb.vault_api("get",{"id":sid})
                    self.assertEqual(record["settings"],settings)
                    self.assertEqual(record["summary"],summary)
                    self.assertNotIn("run_id",record)
                    self.assertEqual(record["paper_revisions"],[])
            finally:reopened.db.close()

    def test_run_auto_saved_owner_scoped_and_exact_reopen(self):
        with tempfile.TemporaryDirectory() as home:
            D,key,start=fixture.Tests().fixture(home)
            day=gb.day_str(start//1440)
            # Explicitly a representable model float, not raw provider-count
            # certification. JS JSON.stringify prints this integer differently.
            big=1000000000000000128
            D.v[0]=float(big)
            D.opt_liq[key][0][0]=float(big)
            for opt,closing in (("CE",102),("PE",98)):
                for column in D.opt[(key[0],opt,key[2])][1:]:
                    column[2]=closing
            settings=dict(general=dict(tf=1,win_from="09:15",sqoff="09:17",
                **{"from":day,"to":day},max_trades=1,slip=0,brokerage=0,charges_pct=0),
                cases=[dict(on=True,entry=[],exit=[],trigger="time",entry_time="09:16",
                            legs=[dict(action="BUY",opt="CE"),dict(action="SELL",opt="PE")])])
            db=str(Path(home)/"app.db")
            store=gb.SQLiteStore(db)
            owner=store.active_user()
            other=store.create_user("Other")
            if isinstance(other,dict):other=other["user_id"]
            old=gb.DATA.copy()
            try:
                gb.DATA.update(D=D,src=dict(inst="N50",mode="db",db_dir=home))
                with patch.object(gb,"STORE",store):
                    jid=gb.start_job("run",{"settings":settings})
                    for _ in range(300):
                        job=gb.JOBS[jid]
                        if job["status"] in ("done","error"):break
                        time.sleep(.01)
                    self.assertEqual(job["status"],"done",job)
                    result=job["result"]
                    self.assertEqual(result["stats"]["all"]["net"],230)
                    self.assertEqual(result["trades"][0]["legs"][0]["liquidity"]["volume"],big)
                    rid=result["saved_run"]["run_id"]
                    sid=result["saved_run"]["strategy_id"]
                    snapshot=result["report"]["settings"]
                    charts=gb.completed_backtest_charts(D,snapshot,result)
                    self.assertEqual(store.save_completed_backtest(owner,rid,"N50",result,charts),result)
                    self.assertEqual(len([x for x in store.list_strategies(owner) if x.get("run_id")]),1)
                    second_id=gb.uuid.uuid4().hex
                    second=store.save_completed_backtest(owner,second_id,"N50",result,charts)
                    self.assertNotEqual(second["saved_run"]["strategy_id"],sid)
                    self.assertEqual(store.read_completed_backtest(owner,rid)["result"],result)
                # Simulate an existing GB-09-09 database predating the
                # strategy revision table: exact report input is still provable.
                store.db.execute("DROP TABLE strategy_revisions")
                store.db.commit()
                store.db.close()
                reopened=gb.SQLiteStore(db)
                try:
                    with patch.object(gb,"STORE",reopened),patch.object(gb,"backtest",side_effect=AssertionError("no rerun")):
                        reopened.set_active_user(owner)
                        visible=gb.vault_api("list",{})["items"]
                        self.assertEqual({x["run_id"] for x in visible if x.get("run_id")},{rid,second_id})
                        receipt=gb.vault_api("run",{"run_id":rid})
                        self.assertEqual(receipt["result"],result)
                        self.assertEqual(receipt["settings"],result["report"]["settings"])
                        export=gb.vault_api("run_export",{"run_id":rid})
                        exact=json.loads(json.dumps(export,ensure_ascii=False,allow_nan=False))
                        self.assertEqual(exact["trades"][0]["legs"][0]["liquidity"]["volume"],big)
                        self.assertEqual(exact["complete_result"],result)
                        chart=gb.vault_api("run_chart",{"run_id":rid,"trade_index":0,"leg_index":0})
                        self.assertEqual(chart["marks"]["prem"][0]["p"],result["trades"][0]["legs"][0]["entry"])
                        self.assertTrue(chart["spot"] and chart["prem"])
                        self.assertEqual(chart,charts["0:0"])
                        self.assertEqual(reopened.get_strategy(owner,sid)["run_id"],rid)
                        digest=result["report"]["settings_sha256"]
                        self.assertEqual(reopened.paper_revision_items(owner,sid)[0]["snapshot_hash"],digest)
                        self.assertEqual(reopened.get_paper_revision(owner,sid,digest)["settings"],snapshot)
                        self.assertIsNone(reopened.get_paper_revision(other,sid,digest))
                        self.assertIsNone(reopened.get_strategy(other,sid))
                        reopened.set_active_user(other)
                        with self.assertRaises(ValueError):gb.vault_api("run",{"run_id":rid})
                        with self.assertRaises(ValueError):gb.vault_api("run_export",{"run_id":rid})
                finally:reopened.db.close()
            finally:gb.DATA.update(old)

if __name__=="__main__":unittest.main()
