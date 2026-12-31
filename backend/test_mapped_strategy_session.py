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
                                     ("INDEX","IDX_I",1)):
            key=self.seed(kind,segment)
            self.db.execute("UPDATE bars SET o=110,h=111,l=109,c=110 WHERE series_id=? AND ts=?",
                            (key,self.start+15*60))
            self.db.commit()
            result=self.model(kind,segment,units)
            model=result["model"]
            self.assertFalse(model["execution_eligible"])
            self.assertEqual(model["units_per_lot"],units)
            self.assertEqual(model["net"],20*units)
            t,=model["trades"]
            self.assertEqual((t["entry"],t["exit"],t["quantity"],t["entry_price"],t["exit_price"]),
                             ("09:20","09:30",2*units,100,110))
            self.assertEqual(t["entry_liquidity"],"observed_positive")
            self.db.execute("UPDATE bars SET volume=NULL WHERE series_id=?", (key,))
            self.db.commit()
            replay=self.model(kind,segment,units)["model"]
            self.assertEqual(replay["net"],model["net"])
            self.assertEqual(replay["trades"][0]["entry_liquidity"],"unknown")
            self.assertNotEqual(replay["source_sha256"],model["source_sha256"])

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
