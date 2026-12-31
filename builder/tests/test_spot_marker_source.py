"""Actual spot signal reference, independent premium execution, missing source."""
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb
import test_option_liquidity as archive_fixture


def complete_spot_marker_runs(root,store):
    _,_,start=archive_fixture.Tests().fixture(root)
    day=gb.day_str(start//1440)
    with sqlite3.connect(Path(root)/"gb_opt.db") as c:
        c.execute("DELETE FROM contracts WHERE cid=2")
        c.execute("DELETE FROM obars")
        c.execute("CREATE TABLE ostate(cid,done)")
        c.execute("INSERT INTO ostate VALUES(1,1)")
        c.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",
          [(1,start+i,10000+i*100,10100+i*100,9900+i*100,10000+i*100,100,700) for i in range(15)])
    jobs={}
    with patch.object(gb,"STORE",store):
        for key,tf,entry,missing in (("1m",1,"09:16",False),("5m",5,"09:20",False),("missing",1,"09:16",True)):
            with sqlite3.connect(Path(root)/"gb.db") as c:
                c.execute("DELETE FROM bars")
                c.executemany("INSERT INTO bars VALUES(?,?,?,?,?,?,?)",
                    [("N50",start+i,24000+i,24001+i,23999+i,24000+i,10)
                     for i in range(15) if not (missing and i==14)])
            D=gb._load_db_raw(root,"N50",log=lambda *_:None)
            gb.DATA.update(D=D,src=dict(inst="N50",mode="db",db_dir=root))
            settings=dict(general=dict(tf=tf,delay=2,win_from="09:15",sqoff="09:29",
                **{"from":day,"to":day},max_trades=1,slip=0,brokerage=0,charges_pct=0),
                cases=[dict(on=True,trigger="time",entry_time=entry,entry=[],exit=[],action="BUY",opt="CE",
                            sl=dict(mode="none"),tp=dict(mode="none"))])
            jid=gb.start_job("run",{"settings":settings})
            for _ in range(500):
                job=gb.JOBS[jid]
                if job["status"] in ("done","error"):break
                time.sleep(.01)
            assert job["status"]=="done",job
            result=job["result"]
            assert len(result["trades"])==1,result["meta"]
            trade=result["trades"][0]
            assert trade["in"]==("09:22" if tf==5 else "09:18"),trade
            assert trade["out"]=="09:29",trade
            assert result["stats"]["all"]["net"]==(455 if tf==5 else 715),result["stats"]["all"]
            jobs[key]=result["saved_run"]["run_id"]
    return jobs,start


class SpotMarkerSource(unittest.TestCase):
    def test_actual_delayed_1m_5m_and_missing_spot_reopen(self):
        old=gb.DATA.copy()
        with tempfile.TemporaryDirectory() as root:
            db=str(Path(root)/"app.db")
            s=gb.SQLiteStore(db)
            try:runs,start=complete_spot_marker_runs(root,s)
            finally:s.db.close()
            fresh=gb.SQLiteStore(db)
            try:
                with patch.object(gb,"STORE",fresh),patch.object(gb,"backtest",side_effect=AssertionError("No rerun")),patch.object(gb,"chart_data",side_effect=AssertionError("No chart regeneration")):
                    for key,run in runs.items():
                        report=gb.vault_api("run",{"run_id":run})
                        trade,=report["result"]["trades"]
                        chart=gb.vault_api("run_chart",{"run_id":run,"trade_index":0,"leg_index":0})
                        incoming=chart["marks"]["spot"][0]
                        tf=5 if key=="5m" else 1
                        self.assertEqual(incoming,dict(t=start*60,p=24000+tf-1,k="in",
                            event_t=(start+tf+2)*60,source_end=(start+tf)*60,reference="signal_close"))
                        self.assertEqual(incoming["event_t"],chart["marks"]["prem"][0]["t"])
                        self.assertEqual(incoming["p"],trade["spot"])
                        self.assertEqual(chart["marks"]["spot_reference_evidence"]["entry"],"signal_close")
                        if key=="missing":
                            self.assertEqual(chart["marks"]["spot_reference_evidence"]["exit"],"unavailable")
                            self.assertEqual(len(chart["marks"]["spot"]),1)
                        else:
                            outgoing=chart["marks"]["spot"][1]
                            self.assertEqual(outgoing["reference"],"exit_context_close")
                            self.assertEqual(outgoing["event_t"],(start+14)*60)
                            self.assertEqual(outgoing["t"],(start+(10 if tf==5 else 14))*60)
                            self.assertEqual(outgoing["source_end"],(start+15)*60)
                        self.assertEqual(chart["marks"]["prem"][1]["t"],(start+14)*60)
                        self.assertEqual(chart["marks"]["prem"][1]["p"],trade["exit"])
                # A direct chart generation cannot substitute a neighboring
                # spot bar if the immutable signal source is unavailable.
                record=fresh.read_completed_backtest(fresh.active_user(),runs["1m"])
                trade,=record["result"]["trades"]
                with sqlite3.connect(Path(root)/"gb.db") as c:
                    c.execute("DELETE FROM bars WHERE t=?", (start,))
                D=gb._load_db_raw(root,"N50",log=lambda *_:None)
                with patch.object(gb,"BASE_TF",1):
                    chart=gb.chart_data(D,record["settings"],trade)
                self.assertEqual(chart["marks"]["spot_reference_evidence"]["entry"],"unavailable")
                self.assertFalse(any(m["k"]=="in" for m in chart["marks"]["spot"]))
                self.assertEqual(chart["marks"]["prem"][0]["t"],(start+3)*60)
            finally:
                fresh.db.close()
                gb.DATA.update(old)


if __name__=="__main__":unittest.main()
