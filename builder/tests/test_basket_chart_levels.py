"""GB-09-07: the stored chart uses actual per-entry basket leg levels."""
import copy
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb
import test_option_liquidity as archive_fixture


def complete_basket(root, store):
    D,key,start=archive_fixture.Tests().fixture(root)
    # Same entry prices, but distinct contract quantities and opposite P/L.
    for opt,closing in (("CE",102),("PE",98)):
        for column in D.opt[(key[0],opt,key[2])][1:]:
            column[2]=closing
    # Local UI startup reads the retained archive catalog.
    import sqlite3
    with sqlite3.connect(Path(root)/"gb_opt.db") as c:
        c.execute("CREATE TABLE ostate(cid,done)")
        c.executemany("INSERT INTO ostate VALUES(?,1)",[(1,),(2,)])
    day=gb.day_str(start//1440)
    buy=gb.default_leg("BUY","CE","hedge",lots=2)
    sell=gb.default_leg("SELL","PE","main",lots=2)
    for leg,stop,target,partial in ((buy,10,20,5),(sell,11,25,7)):
        leg["sl"]={"mode":"pts","val":stop}
        leg["tp"]={"mode":"pts","val":target}
        leg["tg"].update(on=True,unit="pts",t1={"val":partial,"qty":50})
    raw=dict(general=dict(tf=1,win_from="09:15",sqoff="09:17",
                **{"from":day,"to":day},max_trades=1,slip=0,brokerage=0,charges_pct=0),
             cases=[dict(on=True,entry=[],exit=[],trigger="time",entry_time="09:16",
                action="BUY",sl={"mode":"pts","val":40},tp={"mode":"pts","val":60},
                legs=[buy,sell])])
    gb.DATA.update(D=D,src=dict(inst="N50",mode="db",db_dir=root))
    with patch.object(gb,"STORE",store):
        jid=gb.start_job("run",{"settings":raw})
        for _ in range(500):
            job=gb.JOBS[jid]
            if job["status"] in ("done","error"):break
            time.sleep(.01)
        assert job["status"]=="done",job
        report=job["result"]
        assert report["stats"]["all"]["net"]==460,report["stats"]["all"]
        assert len(report["trades"])==1
        # Shared semantics: same actual model and receipt, not a broker fill.
        paper=gb.paper_eval(D,raw,start+3)
        assert paper==report["trades"],(paper,report["trades"])
        return report["saved_run"]["run_id"],D


EXPECTED = [
    dict(raw_entry=100, initial_sl=90, target=120,
         partial_targets=[dict(price=105,lots=1,tag="T1")]),
    dict(raw_entry=100, initial_sl=111, target=75,
         partial_targets=[dict(price=93,lots=1,tag="T1")]),
]


class BasketChartLevels(unittest.TestCase):
    def test_actual_selected_leg_receipt_and_legacy(self):
        old=gb.DATA.copy()
        with tempfile.TemporaryDirectory() as root:
            db=str(Path(root)/"app.db")
            store=gb.SQLiteStore(db)
            try:
                run,D=complete_basket(root,store)
            finally:store.db.close()
            fresh=gb.SQLiteStore(db)
            try:
                with patch.object(gb,"STORE",fresh), patch.object(gb,"backtest",side_effect=AssertionError("no rerun")):
                    record=gb.vault_api("run",{"run_id":run})
                    trade,=record["result"]["trades"]
                    self.assertEqual([l["chart_levels"] for l in trade["legs"]],EXPECTED)
                    for i,expected in enumerate(EXPECTED):
                        chart=gb.vault_api("run_chart",{"run_id":run,"trade_index":0,"leg_index":i})
                        self.assertEqual(chart["level_evidence"],"recorded_basket_initial_plan")
                        self.assertEqual({x["name"]:x["v"] for x in chart["lines"]},
                            {"এন্ট্রি":expected["raw_entry"], "SL":expected["initial_sl"],
                             "টার্গেট":expected["target"], "T1":expected["partial_targets"][0]["price"]})
                        self.assertEqual(chart["marks"]["prem"][0]["p"],100)
                    body=dict(trade["legs"][1],date=trade["date"],case=trade["case"],side="SELL PE 24000",basket_leg=True)
                    body.pop("chart_levels")
                    legacy=gb.chart_data(D,record["settings"],body)
                    self.assertEqual(legacy["level_evidence"],"unavailable")
                    self.assertEqual(legacy["lines"],[])
                    malformed=copy.deepcopy(body)
                    malformed["chart_levels"]=dict(EXPECTED[1],raw_entry=99)
                    self.assertEqual(gb.chart_data(D,record["settings"],malformed)["lines"],[])
                    prior=copy.deepcopy(record["result"]["trades"])
                    for leg in prior[0]["legs"]:leg.pop("chart_levels")
                    self.assertTrue(gb.paper_recovery_receipt_matches(record["result"]["trades"],prior))
                    self.assertNotIn("chart_levels",prior[0]["legs"][0])
                    self.assertIn("chart_levels",record["result"]["trades"][0]["legs"][0])
                    wrong=copy.deepcopy(prior)
                    wrong[0]["legs"][0]["qty"]+=1
                    self.assertFalse(gb.paper_recovery_receipt_matches(record["result"]["trades"],wrong))
                    wrong=copy.deepcopy(record["result"]["trades"])
                    wrong[0]["legs"][0]["chart_levels"]["initial_sl"]+=1
                    self.assertFalse(gb.paper_recovery_receipt_matches(record["result"]["trades"],wrong))
            finally:
                fresh.db.close()
                gb.DATA.update(old)


if __name__=="__main__":unittest.main()
