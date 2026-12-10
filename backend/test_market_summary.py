import sqlite3
import unittest
from contextlib import closing

import store


class MarketSummaryTests(unittest.TestCase):
    def test_empty(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute(store.SCHEMA[0])
            self.assertEqual(store.summary(db, "N50"), {"bars": 0})

    def test_quality_and_single_statement(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute(store.SCHEMA[0])
            rows = [("N50", t, 100, 101, 99, 100, 0) for t in range(360)]
            rows += [("N50", 1440, 100, 98, 99, 100, 0),
                     ("N50", 1441, 100, None, 101, 100, 0),
                     ("N50", 1442, None, 0, 0, 100, 0),
                     ("BN", 1440, 100, 0, 0, 100, 0)]
            db.executemany("INSERT INTO bars VALUES(?,?,?,?,?,?,?)", rows)
            queries = []
            db.set_trace_callback(queries.append)
            result = store.summary(db, "N50")
            db.set_trace_callback(None)
            self.assertEqual(result, {
                "bars": 363, "days": 2, "first_day": "1970-01-01",
                "last_day": "1970-01-02", "bad_ohlc": 2, "short_days": 1,
            })
            self.assertEqual(len(queries), 1)
            self.assertEqual(store.summary(db, "BN")["bars"], 1)


class GlobalDailyProviderTests(unittest.TestCase):
    def setUp(self):
        import json
        import math
        import threading
        from pathlib import Path

        src=Path(__file__).resolve().parents[1]/"builder/src_py/84a_mdata_core.py"
        self.ns=dict(json=json,math=math,threading=threading)
        exec(compile(src.read_text(),str(src),"exec"),self.ns)
        self.packet={"chart":{"result":[{"meta":{"symbol":"^GSPC"},"timestamp":[1704205800,1704292200],
            "indicators":{"quote":[{"open":[100,101],"high":[102,104],"low":[99,100],
                                     "close":[101,102],"volume":[0,None]}]}}]}}
        self.ns["_http"]=lambda *_:json.dumps(self.packet)

    def test_provider_keeps_missing_volume_distinct_from_observed_zero(self):
        rows=self.ns["YahooData"]().daily("^GSPC")
        self.assertEqual([r[-1] for r in rows],[0,None])
        self.assertEqual([r[0] for r in rows],[1704225600,1704312000])
        self.assertEqual([r[4] for r in rows],[101,102])

    def test_provider_rejects_wrong_symbol_duplicate_time_and_malformed_bars(self):
        from copy import deepcopy
        for field,replacement in (("identity","^IXIC"),("timestamp",[1704205800]*2),
                ("close",[101,float("inf")]),("high",[102,100]),("volume",[0.,2.5]),("open",[100])):
            with self.subTest(field=field):
                packet=deepcopy(self.packet)
                result=packet["chart"]["result"][0]
                if field=="identity":
                    result["meta"]["symbol"]=replacement
                elif field=="timestamp":
                    result["timestamp"]=replacement
                else:
                    result["indicators"]["quote"][0][field]=replacement
                self.ns["_http"]=lambda *_,p=packet:self.ns["json"].dumps(p)
                with self.assertRaises(ValueError):
                    self.ns["YahooData"]().daily("^GSPC")
