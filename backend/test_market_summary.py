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
