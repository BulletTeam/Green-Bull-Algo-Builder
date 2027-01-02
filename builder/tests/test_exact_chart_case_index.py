"""GB-09-07: duplicate mutable case names cannot alias retained charts."""
from pathlib import Path
import copy
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb
import test_option_liquidity as archive_fixture


def complete_duplicate_cases(root,store):
    _,_,start=archive_fixture.Tests().fixture(root)
    day=gb.day_str(start//1440)
    with sqlite3.connect(Path(root)/"gb.db") as c:
        c.execute("DELETE FROM bars")
        c.executemany("INSERT INTO bars VALUES(?,?,?,?,?,?,?)",
          [("N50",start+i,24000+i,24001+i,23999+i,24000+i,10) for i in range(10)])
    with sqlite3.connect(Path(root)/"gb_opt.db") as c:
        c.execute("DELETE FROM contracts WHERE cid=2")
        c.execute("DELETE FROM obars")
        c.execute("CREATE TABLE ostate(cid,done)")
        c.execute("INSERT INTO ostate VALUES(1,1)")
        c.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",
          [(1,start+i,10000+i*100,10100+i*100,9900+i*100,10000+i*100,100,700) for i in range(10)])
    D=gb._load_db_raw(root,"N50",log=lambda *_:None)
    def case(clock,source,stop,target):
        return dict(name="Same case",on=True,action="BUY",opt="CE",trigger="time",
                    entry_time=clock,time_stop=1,entry=[gb.slot(source,"above","number",-1)],
                    exit=[],sl=dict(mode="pts",val=stop),tp=dict(mode="pts",val=target))
    raw=dict(general=dict(tf=1,win_from="09:15",sqoff="09:24",
              **{"from":day,"to":day},max_trades=2,slip=0,brokerage=0,charges_pct=0),
              cases=[case("09:16","dayo",10,20),case("09:20","dayh",30,40)])
    gb.DATA.update(D=D,src=dict(inst="N50",mode="db",db_dir=root))
    with patch.object(gb,"STORE",store):
        jid=gb.start_job("run",{"settings":raw})
        for _ in range(500):
            job=gb.JOBS[jid]
            if job["status"] in ("done","error"):break
            time.sleep(.01)
        assert job["status"]=="done",job
        report=job["result"]
        assert [t["case_index"] for t in report["trades"]]==[0,1],report["trades"]
        assert report["stats"]["all"]["net"]==130,report["stats"]["all"]
        return report["saved_run"]["run_id"],D


class ExactChartCaseIndex(unittest.TestCase):
    def test_actual_two_duplicate_name_cases_saved_and_reopened(self):
        old=gb.DATA.copy()
        with tempfile.TemporaryDirectory() as root:
            db=str(Path(root)/"app.db")
            s=gb.SQLiteStore(db)
            try:run,D=complete_duplicate_cases(root,s)
            finally:s.db.close()
            fresh=gb.SQLiteStore(db)
            try:
                with patch.object(gb,"STORE",fresh),patch.object(gb,"backtest",side_effect=AssertionError("No rerun")):
                    report=gb.vault_api("run",{"run_id":run})
                    settings=report["settings"]
                    cases=report["result"]["an"]["by_case"]
                    self.assertEqual([r["case_index"] for r in cases],[0,1])
                    self.assertEqual([r["case_name"] for r in cases],["Same case","Same case"])
                    self.assertEqual(len({r["k"] for r in cases}),2)
                    for i,c in enumerate(cases):
                        self.assertEqual(c["case_identity"],"exact_case_index")
                        self.assertEqual((c["n"],c["net"]),(1,report["result"]["trades"][i]["net"]))
                    self.assertEqual(sum(c["net"] for c in cases),130)
                    for i,source,stop,target in ((0,"dayo",10,20),(1,"dayh",30,40)):
                        trade=report["result"]["trades"][i]
                        chart=gb.vault_api("run_chart",{"run_id":run,"trade_index":i,"leg_index":0})
                        self.assertEqual(chart["case_evidence"],dict(state="exact_case_index",case_index=i,case_name="Same case"))
                        self.assertEqual([x["id"] for x in chart["overlays"]],[source])
                        self.assertEqual({x["name"]:x["v"] for x in chart["lines"]},
                            {"এন্ট্রি":trade["entry"],"SL":trade["entry"]-stop,"টার্গেট":trade["entry"]+target})
                        self.assertEqual(chart["marks"]["prem"][0]["p"],trade["entry"])
                    first=copy.deepcopy(report["result"]["trades"][0])
                    first.pop("case_index")
                    ambiguous=gb.chart_data(D,settings,first)
                    self.assertEqual(ambiguous["case_evidence"]["state"],"unavailable")
                    self.assertFalse(ambiguous["overlays"] or ambiguous["panes"] or ambiguous["lines"])
                    self.assertTrue(ambiguous["spot"] and ambiguous["prem"] and ambiguous["marks"]["prem"])
                    first["case_index"]=7
                    self.assertEqual(gb.chart_data(D,settings,first)["case_evidence"]["state"],"unavailable")
                    unique=copy.deepcopy(settings);unique["cases"][1]["name"]="Different"
                    first.pop("case_index")
                    self.assertEqual(gb.chart_data(D,unique,first)["case_evidence"],
                          dict(state="unique_legacy_name",case_index=0,case_name="Same case"))
            finally:
                fresh.db.close()
                gb.DATA.update(old)


if __name__=="__main__":unittest.main()
