"""Historical option evidence is contract-specific, causal, and never execution approval."""
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class Tests(unittest.TestCase):
    def fixture(self, root, legacy=False):
        day=gb.day_int("2026-12-03")
        expiry=gb.day_int("2026-12-10")
        start=day*1440+555
        with sqlite3.connect(Path(root)/"gb.db") as c:
            c.execute("CREATE TABLE bars(instr,t,o,h,l,c,v)")
            c.executemany("INSERT INTO bars VALUES(?,?,?,?,?,?,?)",
                          [("N50",start+i,24000,24001,23999,24000,10) for i in range(3)])
        with sqlite3.connect(Path(root)/"gb_opt.db") as c:
            c.execute("CREATE TABLE contracts(cid,instr,expiry,otype,strike,lot)")
            c.executemany("INSERT INTO contracts VALUES(?,?,?,?,?,?)",[
                (1,"N50","2026-12-10","CE",24000,65),
                (2,"N50","2026-12-10","PE",24000,50)])
            c.execute("CREATE TABLE obars(cid,t,o,h,l,c"+("" if legacy else ",v,oi")+")")
            for cid in (1,2):
                for i,v in enumerate((100,999999,0)):
                    row=(cid,start+i,10000,10100,9900,10000)
                    if not legacy:row+=(v*cid,700 if i==0 else None)
                    c.execute("INSERT INTO obars VALUES("+",".join("?" for _ in row)+")",row)
        return gb._load_db_raw(root,"N50",log=lambda *args:None), (expiry,"CE",24000.),start

    def test_sqlite_unsafe_source_counts_unknown_before_float_conversion(self):
        with tempfile.TemporaryDirectory() as root:
            _,key,start=self.fixture(root)
            with sqlite3.connect(Path(root)/"gb.db") as c:
                c.execute("UPDATE bars SET v=? WHERE t=?",(2**53+1,start))
                c.execute("UPDATE bars SET v=0 WHERE t=?",(start+1,))
            with sqlite3.connect(Path(root)/"gb_opt.db") as c:
                c.execute("UPDATE obars SET v=?,oi=? WHERE cid=1 AND t=?",(2**53+1,2**53+1,start))
                c.execute("UPDATE obars SET v=0,oi=? WHERE cid=1 AND t=?",(2**53,start+1))
            D=gb._load_db_raw(root,"N50",log=lambda *_:None)
            self.assertTrue(np.isnan(D.v[0]));self.assertEqual(D.v[1],0)
            x=gb.option_liquidity(D,key,start+1,65,65,0)
            self.assertEqual((x["volume"],x["oi"],x["state"]),(None,None,"unknown"))
            z=gb.option_liquidity(D,key,start+2,65,65,0)
            self.assertEqual((z["volume"],z["oi"],z["state"]),(0,2**53,"zero_volume"))
            proof=D.historical_input["count_evidence"]
            self.assertEqual(proof["spot_volume"]["precision_limited"],1)
            self.assertEqual(proof["spot_volume"]["observed_zero"],1)
            self.assertEqual(proof["option_volume"]["precision_limited"],1)
            self.assertEqual(proof["option_oi"]["precision_limited"],1)
            self.assertTrue(proof["unknown_not_zero"])

    def test_exact_source_rows_overflow_group_is_unknown_for_spot_premium_and_replay(self):
        with tempfile.TemporaryDirectory() as root:
            _,key,start=self.fixture(root)
            for first,expected in ((2**53-1,None),(2**53-2,float(2**53))):
                values=[first,2,0]
                with sqlite3.connect(Path(root)/"gb.db") as c:
                    for i,v in enumerate(values):c.execute("UPDATE bars SET v=? WHERE t=?",(v,start+i))
                with sqlite3.connect(Path(root)/"gb_opt.db") as c:
                    for i,v in enumerate(values):c.execute("UPDATE obars SET v=? WHERE cid=1 AND t=?",(v,start+i))
                D=gb._load_db_raw(root,"N50",log=lambda *_:None)
                self.assertTrue(D._exact_archive_counts)
                exact_digest=gb.replay_dataset_digest(D)
                D._exact_archive_counts=False
                predecessor_digest=gb.replay_dataset_digest(D)
                D._exact_archive_counts=True
                if expected is None:self.assertNotEqual(exact_digest,predecessor_digest)
                else:self.assertEqual(exact_digest,predecessor_digest)
                self.assertEqual(D.historical_input["count_evidence"]["grouped_volume_above_exact_limit"],"unknown")
                premium=gb.contract_view(D,D.opt[key],key)
                replay=gb.paper_view(D,start+3,3)
                for source in (D,premium,replay):
                    result=gb.get_bars(source,3).v[0]
                    if expected is None:self.assertTrue(np.isnan(result))
                    else:self.assertEqual(result,expected)
                    self.assertEqual(gb.get_bars(source,1).v[0],first)
                if expected is None:
                    self.assertTrue(np.isnan(gb.compute_sources(D,3,gb.default_settings()["ind"])[0]["volume"][0]))

    def test_futures_overlay_missing_and_unsafe_are_not_zero(self):
        with tempfile.TemporaryDirectory() as root:
            _,key,start=self.fixture(root)
            with sqlite3.connect(Path(root)/"gb.db") as c:
                c.execute("CREATE TABLE fvol(instr,t,v)")
                c.executemany("INSERT INTO fvol VALUES(?,?,?)",[("N50",start,2**53+1),("N50",start+1,0)])
            D=gb._load_db_raw(root,"N50",log=lambda *_:None)
            self.assertTrue(np.isnan(D.v[0]))
            self.assertEqual(D.v[1],0)
            self.assertTrue(np.isnan(D.v[2]))
            proof=D.historical_input["count_evidence"]
            self.assertEqual(proof["volume_model_basis"],"futures_exact_minute_overlay")
            self.assertEqual(proof["futures_volume"]["unmatched_spot_minutes"],1)

    def test_csv_count_lexemes_preserve_exactness_with_missing_rows(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);opts=root/"options";opts.mkdir();spot=root/"spot.csv"
            spot.write_text("DateTime,Open,High,Low,Close,Volume\n"
                            "2026-12-03 09:15:00,100,101,99,100,9007199254740993\n"
                            "2026-12-03 09:16:00,100,101,99,100,0\n"
                            "2026-12-03 09:17:00,100,101,99,100,\n"
                            "2026-12-03 09:18:00,100,101,99,100,9007199254740992\n"
                            "2026-12-03 09:19:00,100,101,99,100,NA\n")
            (opts/"one.csv").write_text("DateTime,Expiry,Type,Strike,Lot,Open,High,Low,Close,Volume,Open_Interest\n"
                           "2026-12-03 09:15:00,2026-12-10,CE,100,65,10,11,9,10,9007199254740993,9007199254740993\n"
                           "2026-12-03 09:16:00,2026-12-10,CE,100,65,10,11,9,10,0,2.5\n"
                           "2026-12-03 09:17:00,2026-12-10,CE,100,65,10,11,9,10,,bad\n"
                           "2026-12-03 09:18:00,2026-12-10,CE,100,65,10,11,9,10,9007199254740992,1\n"
                           "2026-12-03 09:19:00,2026-12-10,CE,100,65,10,11,9,10,NA,NULL\n")
            D=gb.load_data(str(spot),str(opts),log=lambda *_:None)
            vol,oi,interval=next(iter(D.opt_liq.values()))
            for counts in (D.v,vol):
                self.assertTrue(np.isnan(counts[0]) and np.isnan(counts[2]))
                self.assertEqual(counts[1],0)
                self.assertEqual(counts[3],2**53)
                self.assertTrue(np.isnan(counts[4]))
            self.assertTrue(np.isnan(oi[:3]).all());self.assertEqual(oi[3],1);self.assertTrue(np.isnan(oi[4]))
            self.assertIsNone(interval) # CSV does not establish minute completion.
            proof=D.historical_input["count_evidence"]
            self.assertEqual(proof["option_volume"],{"observed":2,"missing":2,"invalid":0,"precision_limited":1,"observed_zero":1})
            self.assertEqual(proof["option_oi"]["invalid"],2)
            self.assertEqual(gb.archive_count(float(2**53))[1],"precision_limited")
            self.assertEqual(gb.archive_count(2**53)[1],"observed")

    def test_db_previous_bar_not_entry_or_future(self):
        with tempfile.TemporaryDirectory() as root:
            D,key,start=self.fixture(root)
            x=gb.option_liquidity(D,key,start+1,130,65,.5)
            self.assertEqual((x["lot_size"],x["contract_lot_size"],x["quantity"]),(65,65,130))
            self.assertEqual((x["volume"],x["oi"],x["candle_time"]),(100,700,"09:15"))
            self.assertEqual(x["estimated_entry_slippage"],65)
            self.assertEqual(x["state"],"volume_observed_depth_unknown")
            self.assertFalse(x["liquidity_verified"] or x["execution_eligible"])
            self.assertIsNone(x["bid_ask_spread"])
            self.assertIsNone(x["executable_depth"])

    def test_exact_side_and_lot_mismatch(self):
        with tempfile.TemporaryDirectory() as root:
            D,key,start=self.fixture(root)
            x=gb.option_liquidity(D,(key[0],"PE",key[2]),start+1,65,65,.5)
            self.assertEqual(x["volume"],200)
            self.assertEqual(x["contract_lot_size"],50)
            self.assertEqual(x["lot_status"],"mismatch")
            self.assertFalse(x["execution_eligible"])

    def test_unknown_open_missing_stale_and_legacy(self):
        for legacy in (False,True):
            with self.subTest(legacy=legacy),tempfile.TemporaryDirectory() as root:
                D,key,start=self.fixture(root,legacy)
                for entry in (start,start+10,start+1440):
                    self.assertEqual(gb.option_liquidity(D,key,entry,65,65,.5)["state"],"unknown")
                if legacy:
                    self.assertIsNone(gb.option_liquidity(D,key,start+1,65,65,.5)["volume"])

    def test_zero_volume_and_unknown_oi(self):
        with tempfile.TemporaryDirectory() as root:
            D,key,start=self.fixture(root)
            x=gb.option_liquidity(D,key,start+3,65,65,.5)
            self.assertEqual(x["state"],"zero_volume")
            self.assertEqual(x["volume"],0)
            self.assertIsNone(x["oi"])
            self.assertFalse(x["execution_eligible"])

    def test_digest_and_paper_view_carry_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            D,key,start=self.fixture(root)
            old=gb.replay_dataset_digest(D)
            view=gb.paper_view(D,start+3,1)
            self.assertEqual(gb.option_liquidity(view,key,start+1,65,65,.5)["volume"],100)
            D.opt_liq[key][0][0]=101
            self.assertNotEqual(old,gb.replay_dataset_digest(D))

    def test_unknown_interval_and_invalid_volume_fail_closed(self):
        with tempfile.TemporaryDirectory() as root:
            D,key,start=self.fixture(root)
            vol,oi,_=D.opt_liq[key]
            D.opt_liq[key]=(vol,oi,None)
            self.assertIsNone(gb.option_liquidity(D,key,start+1,65,65,.5)["volume"])
            for invalid in (np.nan,np.inf,-1,1.5):
                vol[0]=invalid
                D.opt_liq[key]=(vol,oi,1)
                self.assertEqual(gb.option_liquidity(D,key,start+1,65,65,.5)["state"],"unknown")


    def test_basket_backtest_paper_and_reopened_checkpoint_share_observed_leg_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            D,key,start=self.fixture(root)
            day=gb.day_str(start//1440)
            for opt,closing in (("CE",102),("PE",98)):
                for column in D.opt[(key[0],opt,key[2])][1:]:
                    column[2]=closing
            settings=dict(general=dict(tf=1,win_from="09:15",sqoff="09:17",
                 **{"from":day,"to":day},max_trades=1,slip=0,brokerage=0,charges_pct=0),
                 cases=[dict(on=True,entry=[],exit=[],trigger="time",entry_time="09:16",
                             legs=[dict(action="BUY",opt="CE"),dict(action="SELL",opt="PE")])])
            with patch.object(gb,"make_feed",side_effect=AssertionError("fixture must not open a broker feed")):
                backtest,=gb.backtest(D,settings,light="trades")["trades"]
                paper,=gb.paper_eval(D,settings,start+3)
            self.assertEqual((backtest["net"],backtest["reason"]),(230,"Square-off"))
            self.assertEqual(paper,backtest)
            self.assertEqual([(l["opt"],l["qty"],l["liquidity"]["volume"]) for l in paper["legs"]],
                             [("CE",65,100),("PE",50,200)])
            self.assertTrue(all(not l["liquidity"]["execution_eligible"] for l in paper["legs"]))
            self.assertFalse(D.historical_input["point_in_time_universe_verified"])
            digest=gb.replay_dataset_digest(D)
            checkpoint=gb.PaperReplayStore(root)
            try:
                checkpoint.save(dict(_uid="fixture-owner",id="one",status="running",
                                     closed=[paper],data_digest=digest),new=True)
            finally:
                checkpoint.close()
            reopened=gb.PaperReplayStore(root)
            try:
                (owner,state),=reopened.pending()
                self.assertEqual(owner,"fixture-owner")
                self.assertEqual(state["data_digest"],digest)
                self.assertEqual(gb.clean([paper]),state["closed"])
            finally:
                reopened.close()


if __name__=="__main__":unittest.main()
