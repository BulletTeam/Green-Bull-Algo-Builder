"""Historical Strategy Studio review against exact archived Dhan instruments."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

from gb_backend.brokers.dhan.dhan_ingest import connect
from gb_backend.strategy import mapped_session

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "builder"))
import algo_builder as engine


class MappedSessionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.db = connect(self.home / "gb_dhan.db")
        self.addCleanup(self.db.close)
        self.day = "2025-01-02"
        self.start = int(dt.datetime.fromisoformat(self.day + "T09:15:00+05:30").timestamp())
        self.settings = engine.default_settings()
        self.settings["general"].update(tf=15, fresh=False)
        case = self.settings["cases"][0]
        case.update(on=True, trigger="cond", entry=[engine.slot(num=50)], exit=[engine.slot(num=250)])

    def seed(self, kind, segment, interval=1, endpoint="intraday"):
        spec = dict(securityId="13", exchangeSegment=segment, instrument=kind, interval=str(interval))
        raw = json.dumps(spec, sort_keys=True, separators=(",", ":"))
        key = hashlib.sha256((endpoint + raw).encode()).hexdigest()
        self.db.execute("INSERT INTO series VALUES (?,?,?)", (key, endpoint, raw))
        self.db.executemany("INSERT INTO bars(series_id,ts,o,h,l,c,volume,fetched_at) VALUES (?,?,?,?,?,?,?,?)",
                            [(key, self.start+i*60, 100, 101, 99, 100, 2, self.start+86400)
                             for i in range(0, 375, interval)])
        self.db.commit()
        return key

    def review(self, kind, segment, interval=1):
        return mapped_session.review(engine, self.home, dict(instrument=kind, segment=segment,
            security_id="13", interval=interval, day=self.day, settings=self.settings))

    def test_all_asset_classes_use_exact_archived_series_and_draft_rules(self):
        for kind, segment, interval in (("EQUITY","NSE_EQ",15), ("INDEX","IDX_I",1),
                                        ("FUTIDX","NSE_FNO",1), ("OPTSTK","NSE_FNO",1)):
            with self.subTest(kind=kind):
                key = self.seed(kind, segment, interval)
                result = self.review(kind, segment, interval)
                self.assertEqual(result["series_id"], key)
                self.assertEqual(result["state"], "reviewed")
                self.assertGreater(result["cases"][0]["entry_matches"], 0)
                self.assertEqual(result["cases"][0]["exit_matches"], 0)

    def test_missing_mapping_and_incomplete_or_invalid_bars(self):
        self.seed("OPTIDX","NSE_FNO",endpoint="rollingoption")
        self.assertEqual(self.review("OPTIDX","NSE_FNO")["state"], "unmapped")
        self.assertEqual(self.model("OPTIDX","NSE_FNO",50)["state"],"unmapped")
        key = self.seed("FUTSTK","NSE_FNO")
        self.db.execute("UPDATE bars SET h=1 WHERE series_id=? AND ts=?", (key,self.start))
        self.db.commit()
        self.assertEqual(self.review("FUTSTK","NSE_FNO")["state"], "invalid_candles")
        self.db.execute("DELETE FROM bars WHERE series_id=? AND ts=?", (key,self.start))
        self.db.commit()
        self.assertEqual(self.review("FUTSTK","NSE_FNO")["state"], "incomplete_session")

    def test_vault_roundtrip_binds_exact_source_and_blocks_unrelated_runs(self):
        key = self.seed("FUTSTK","NSE_FNO")
        result = self.review("FUTSTK","NSE_FNO")
        self.settings["general"]["mapped_series"] = result["binding"]
        vault = engine.StrategyVault(str(self.home / "vault"))
        saved = vault.save_new("Future close rule",self.settings)
        self.settings = vault.get(saved)["settings"]
        self.assertEqual(self.review("FUTSTK","NSE_FNO")["series_id"],key)
        self.seed("EQUITY","NSE_EQ")
        with self.assertRaisesRegex(ValueError,"binding"):
            self.review("EQUITY","NSE_EQ")
        with self.assertRaisesRegex(ValueError,"mapped instrument"):
            engine.backtest(None,self.settings)
        self.settings["cases"][0]["entry"] = [engine.slot(num=250)]
        self.assertEqual(self.review("FUTSTK","NSE_FNO")["cases"][0]["entry_matches"],0)

    def model(self, kind, segment, units):
        return mapped_session.review(engine, self.home, dict(instrument=kind, segment=segment,
            security_id="13", interval=1, day=self.day, settings=self.settings, model_units=units))

    def test_historical_model_exact_open_exit_quantities_and_liquidity(self):
        self.settings["general"].update(tf=5, lots=2, sqoff="09:30", brokerage=0,
                                        slip=0, charges_pct=0)
        self.settings["cases"][0].update(trigger="time", entry_time="09:20", exit=[])
        for kind, segment, units in (("EQUITY","NSE_EQ",1), ("FUTSTK","NSE_FNO",65),
                                     ("INDEX","IDX_I",1),("OPTIDX","NSE_FNO",50),("OPTSTK","NSE_FNO",25)):
            key=self.seed(kind,segment)
            self.db.execute("UPDATE bars SET o=110,h=111,l=109,c=110 WHERE series_id=? AND ts=?",
                            (key,self.start+15*60))
            self.db.commit()
            result=self.model(kind,segment,units)
            model=result["model"]
            self.assertFalse(model["execution_eligible"])
            self.assertFalse(model["expiry_payoff_available"] or model["broker_contract_metadata_verified"])
            self.assertEqual(model["price_basis"],"exact_mapped_option_premium" if kind.startswith("OPT") else "exact_mapped_ohlc")
            self.assertEqual(model["units_per_lot"],units)
            self.assertEqual(model["net"],20*units)
            t,=model["trades"]
            self.assertEqual((t["entry"],t["exit"],t["quantity"],t["entry_price"],t["exit_price"]),
                             ("09:20","09:30",2*units,100,110))
            self.assertEqual(t["entry_liquidity"],"observed_positive")
            self.assertEqual(len(model["source_snapshot"]["rows"]),375)
            self.assertEqual(set(model["component_sha256"]),{"engine","mapped_model","mapped_session","setup_sources","setup_evidence"})
            self.assertTrue(all(len(x)==64 for x in model["component_sha256"].values()))
            chart=model["chart"]
            self.assertEqual((len(chart["candles"]),chart["drawdown"]),(375,0))
            self.assertEqual([m["kind"] for m in chart["markers"]],["model_entry","model_exit"])
            self.assertEqual([m["price"] for m in chart["markers"]],[100,110])
            self.assertEqual(chart["payoffs"][0]["points"],[{"price":99,"gross":-2*units},{"price":111,"gross":22*units}])
            self.assertEqual(chart["equity"][0]["net"],20*units)
            from gb_backend.strategy.mapped_model import reproduce
            exported=json.loads(result["model_export"])
            self.assertEqual(reproduce(engine,exported),exported)
            self.db.execute("UPDATE bars SET volume=NULL WHERE series_id=?", (key,))
            self.db.commit()
            replay=self.model(kind,segment,units)["model"]
            self.assertEqual(replay["net"],model["net"])
            self.assertEqual(replay["trades"][0]["entry_liquidity"],"unknown")
            self.assertNotEqual(replay["source_sha256"],model["source_sha256"])

    def test_short_exact_option_premium_is_price_scenario_not_expiry_loss_bound(self):
        key=self.seed("OPTIDX","NSE_FNO")
        self.settings["general"].update(tf=5,lots=2,sqoff="09:30",brokerage=0,slip=0,charges_pct=0)
        self.settings["cases"][0].update(trigger="time",entry_time="09:20",exit=[],action="SELL")
        self.db.execute("UPDATE bars SET o=90,h=91,l=89,c=90 WHERE series_id=? AND ts=?",(key,self.start+15*60))
        self.db.commit()
        model=self.model("OPTIDX","NSE_FNO",50)["model"]
        self.assertEqual(model["net"],1000.)
        self.assertEqual(model["trades"][0]["side"],"SELL")
        self.assertEqual(model["chart"]["payoffs"][0]["points"],[{"price":89,"gross":1100.},{"price":101,"gross":-100.}])
        self.assertFalse(model["expiry_payoff_available"] or model["broker_contract_metadata_verified"] or model["execution_eligible"])
        self.assertIn("NOT an option expiry payoff",str(model["limitations"]))
        self.assertEqual(model["source_snapshot"]["binding"]["security_id"],"13")
        from gb_backend.strategy.mapped_model import reproduce
        self.assertEqual(reproduce(engine,model),model)
        self.settings["cases"][0]["strike"]["mode"]="fixed"
        self.settings["cases"][0]["strike"]["fixed"]=100
        with self.assertRaisesRegex(ValueError,"outside this model"):
            self.model("OPTIDX","NSE_FNO",50)

    def test_report_export_has_consumed_inputs_only_and_detects_tampering(self):
        from gb_backend.strategy.mapped_model import reproduce,digest
        self.seed("EQUITY","NSE_EQ")
        self.settings["general"].update(tf=5,api_token="not-in-export")
        c=self.settings["cases"][0]
        c["private_extra"]="not-in-export"
        c["entry"]=[dict(engine.slot("close","above","number",999),left_formula="close - open",
                         ignored_secret="not-in-export")]
        c["exit"]=[]
        receipt=self.model("EQUITY","NSE_EQ",1)["model"]
        self.assertEqual(receipt["trades"],[])
        self.assertEqual((len(receipt["chart"]["candles"]),receipt["chart"]["payoffs"]),(375,[]))
        self.assertEqual(receipt["input_snapshot"]["cases"][0]["entry"][0]["left_formula"],"close - open")
        self.assertNotIn("not-in-export",json.dumps(receipt))
        self.assertEqual(reproduce(engine,receipt),receipt)
        altered=json.loads(json.dumps(receipt))
        altered["source_snapshot"]["rows"][0][1]=101
        with self.assertRaisesRegex(ValueError,"receipt digest differs"):
            reproduce(engine,altered)
        altered["receipt_sha256"]=digest({k:v for k,v in altered.items() if k!="receipt_sha256"})
        with self.assertRaisesRegex(ValueError,"source evidence differs"):
            reproduce(engine,altered)
        altered=json.loads(json.dumps(receipt));altered["engine_sha256"]="0"*64
        altered["receipt_sha256"]=digest({k:v for k,v in altered.items() if k!="receipt_sha256"})
        with self.assertRaisesRegex(ValueError,"code revision unavailable"):
            reproduce(engine,altered)

    def test_huge_volume_is_unknown_not_rounded_in_model_condition(self):
        key=self.seed("EQUITY","NSE_EQ")
        self.db.execute("UPDATE bars SET volume=? WHERE series_id=? AND ts=?",
                        (2**53+1,key,self.start))
        self.db.commit()
        self.settings["cases"][0]["entry"]=[engine.slot("volume","above","number",1)]
        with self.assertRaisesRegex(ValueError,"unknown observations"):
            self.model("EQUITY","NSE_EQ",1)

    def test_partial_exits_are_retained_in_chart_and_original_quantity_payoff(self):
        key=self.seed("FUTSTK","NSE_FNO")
        self.settings["general"].update(tf=5,lots=2,sqoff="09:30",brokerage=2,slip=0,charges_pct=0)
        self.settings["cases"][0].update(trigger="time",entry_time="09:20",exit=[],
             sl={"mode":"none"},tp={"mode":"none"},tg={"on":True,"unit":"pts",
             "t1":{"val":5,"qty":50},"a1":{"mode":"none"},"t2":{"on":False}})
        self.db.execute("UPDATE bars SET o=100,h=106,l=99,c=105,volume=999999 WHERE series_id=? AND ts=?",
                        (key,self.start+6*60))
        self.db.execute("UPDATE bars SET volume=0 WHERE series_id=? AND ts=?",
                        (key,self.start+5*60))
        self.db.execute("UPDATE bars SET o=110,h=111,l=109,c=110 WHERE series_id=? AND ts=?",
                        (key,self.start+15*60))
        self.db.commit()
        receipt=self.model("FUTSTK","NSE_FNO",65)["model"]
        trade,=receipt["trades"]
        self.assertEqual((trade["gross"],trade["costs"],trade["net"]),(975,6,969))
        self.assertEqual([(x["quantity"],x["price"],x["liquidity"]) for x in trade["exits"]],
                         [(65,105,"observed_zero"),(65,110,"observed_positive")])
        self.assertEqual([m["quantity"] for m in receipt["chart"]["markers"]],[130,65,65])
        self.assertEqual(receipt["chart"]["payoffs"][0]["points"],
                         [{"price":99,"gross":-130},{"price":111,"gross":1430}])
        from gb_backend.strategy.mapped_model import reproduce
        self.assertEqual(reproduce(engine,receipt),receipt)

    def test_closed_equity_drawdown_is_reconciled_from_actual_modeled_trades(self):
        key=self.seed("EQUITY","NSE_EQ")
        self.settings["general"].update(tf=1,lots=1,win_from="09:20",win_to="09:24",sqoff="09:30",
                                        max_trades=2,brokerage=0,slip=0,charges_pct=0,fresh=False)
        self.settings["cases"][0].update(trigger="cond",entry=[engine.slot("close","above","number",0)],
                         exit=[],time_stop=1,sl={"mode":"none"},tp={"mode":"none"})
        for i,p in ((6,90),(7,100),(8,120)):
            self.db.execute("UPDATE bars SET o=?,h=?,l=?,c=? WHERE series_id=? AND ts=?",
                            (p,p+1,p-1,p,key,self.start+i*60))
        self.db.commit()
        receipt=self.model("EQUITY","NSE_EQ",1)["model"]
        self.assertEqual([t["net"] for t in receipt["trades"]],[-10,20])
        self.assertEqual([r["net"] for r in receipt["chart"]["equity"]],[-10,10])
        self.assertEqual([r["drawdown"] for r in receipt["chart"]["equity"]],[10,0])
        self.assertEqual(receipt["chart"]["drawdown"],10)
        self.assertEqual(receipt["net"],10)

    def make_integer_volume_archive(self):
        # Exact retained INTEGER fixture; ordinary Dhan archive REAL affinity
        # cannot assert source integer precision at or above 2**53.
        self.db.executescript("""
            ALTER TABLE bars RENAME TO bars_real;
            CREATE TABLE bars (series_id TEXT NOT NULL, ts INTEGER NOT NULL,
                o REAL,h REAL,l REAL,c REAL,volume INTEGER,iv REAL,oi REAL,
                strike REAL,spot REAL,fetched_at INTEGER NOT NULL,
                PRIMARY KEY(series_id,ts)) WITHOUT ROWID;
            INSERT INTO bars SELECT * FROM bars_real;
            DROP TABLE bars_real;
        """)
        self.db.commit()

    def test_previous_completed_counts_never_entry_candle_or_invalid_real(self):
        from gb_backend.strategy.mapped_model import reproduce, mapped_liquidity_evidence
        key=self.seed("OPTIDX","NSE_FNO")
        self.settings["general"].update(tf=5,lots=1,sqoff="09:30",brokerage=0,slip=0,charges_pct=0)
        self.settings["cases"][0].update(trigger="time",entry_time="09:20",exit=[])
        self.db.execute("UPDATE bars SET o=110,h=111,l=109,c=110,volume=999999 WHERE series_id=? AND ts=?",
                        (key,self.start+15*60))
        self.db.execute("UPDATE bars SET volume=999999 WHERE series_id=? AND ts=?",(key,self.start+5*60))
        self.db.execute("UPDATE bars SET volume=0 WHERE series_id=? AND ts=?",(key,self.start+14*60))
        for value,expected,count in ((2,"observed_positive",2),(0,"observed_zero",0),(None,"unknown",None),
                                     (.5,"unknown",None),(-1,"unknown",None),(2**53+1,"unknown",None)):
            with self.subTest(value=value):
                self.db.execute("UPDATE bars SET volume=? WHERE series_id=? AND ts=?",(value,key,self.start+4*60))
                self.db.commit()
                result=self.model("OPTIDX","NSE_FNO",65);model=result["model"]
                self.assertEqual(model["net"],650.)
                self.assertEqual(model["trades"][0]["quantity"],65)
                trade,=model["trades"]
                incoming=trade["entry_liquidity_evidence"]
                self.assertEqual(trade["entry_liquidity"],expected)
                self.assertEqual(incoming["state"],expected)
                self.assertEqual(incoming["source_minute"],trade["entry_minute"]-1)
                self.assertEqual(incoming["volume"],count)
                self.assertEqual(incoming["volume_exact"],None if count is None else str(count))
                self.assertEqual(trade["exits"][0]["liquidity"],"observed_zero")
                self.assertEqual(trade["exits"][0]["liquidity_evidence"]["source_minute"],trade["exit_minute"]-1)
                self.assertEqual(model["chart"]["candles"][4]["volume"],count)
                self.assertEqual(model["source_snapshot"]["rows"][5][5],999999)
                if value==2**53+1:
                    self.assertEqual(model["source_snapshot"]["rows"][4][5],float(value))
                    self.assertIsInstance(model["source_snapshot"]["rows"][4][5],float)
                self.assertEqual(reproduce(engine,json.loads(result["model_export"])),model)
        rows=model["source_snapshot"]["rows"];data=mapped_session.session_view(engine,rows,1)
        first=mapped_liquidity_evidence(engine,rows,data,int(data.t[0]))
        self.assertEqual(first["state"],"unknown")
        self.assertIsNone(first["source_minute"])

    def test_exact_integer_archive_retains_high_count_bytes_but_not_float_signal(self):
        from gb_backend.strategy.mapped_model import reproduce
        key=self.seed("OPTSTK","NSE_FNO")
        self.make_integer_volume_archive()
        exact=2**53+1
        self.settings["general"].update(tf=5,lots=1,sqoff="09:30",brokerage=0,slip=0,charges_pct=0)
        self.settings["cases"][0].update(trigger="time",entry_time="09:20",exit=[])
        self.db.execute("UPDATE bars SET volume=? WHERE series_id=? AND ts=?",(exact,key,self.start+4*60))
        self.db.execute("UPDATE bars SET o=110,h=111,l=109,c=110 WHERE series_id=? AND ts=?",(key,self.start+15*60))
        self.db.commit()
        response=self.model("OPTSTK","NSE_FNO",65);model=response["model"]
        self.assertEqual(model["net"],650.)
        evidence=model["trades"][0]["entry_liquidity_evidence"]
        self.assertEqual(evidence["count_origin"],"retained_integer")
        self.assertEqual(evidence["volume"],exact)
        self.assertEqual(evidence["volume_exact"],str(exact))
        self.assertIsInstance(model["source_snapshot"]["rows"][4][5],int)
        self.assertEqual(model["source_snapshot"]["rows"][4][5],exact)
        self.assertEqual(model["chart"]["candles"][4]["volume"],exact)
        data=mapped_session.session_view(engine,model["source_snapshot"]["rows"],1)
        self.assertTrue(engine.np.isnan(data.v[4]))
        self.assertEqual(reproduce(engine,json.loads(response["model_export"])),model)

    def test_historical_model_refuses_unknown_source_units_and_basket(self):
        self.seed("EQUITY","NSE_EQ")
        with self.assertRaisesRegex(ValueError,"explicit units"):
            self.model("EQUITY","NSE_EQ",65)
        with self.assertRaisesRegex(ValueError,"explicit units"):
            self.model("EQUITY","NSE_EQ",True)
        c=self.settings["cases"][0]
        c["entry"]=[engine.slot(l="rsi",num=40)]
        with self.assertRaisesRegex(ValueError,"unavailable historical source"):
            self.model("EQUITY","NSE_EQ",1)
        c["entry"]=[engine.slot(num=50)]
        c["basket"]["mtm_sl"]=100
        with self.assertRaisesRegex(ValueError,"outside this model"):
            self.model("EQUITY","NSE_EQ",1)

    def test_uncertain_volume_does_not_become_zero_matches(self):
        self.seed("INDEX","IDX_I")
        self.db.execute("UPDATE bars SET volume=NULL")
        self.db.commit()
        self.settings["cases"][0]["entry"] = [engine.slot(l="volume",num=0)]
        case = self.review("INDEX","IDX_I")["cases"][0]
        self.assertGreater(case["entry_unknown"], 0)


if __name__ == "__main__":
    unittest.main()
