import unittest
from unittest.mock import patch

from starlette.testclient import TestClient

import app as market


class LocalMarketTests(unittest.TestCase):
    def client(self, peer="127.0.0.1"):
        return TestClient(market.app, base_url="http://127.0.0.1:8000", client=(peer, 37200))

    def test_status_and_bounded_update(self):
        with self.client() as c, patch.object(market, "_status_snapshot", return_value={"spot": {}}):
            self.assertEqual(c.get("/status").json(), {"spot": {}})
            with patch.dict(market._state, running=False), patch.object(market.threading, "Thread") as worker:
                self.assertTrue(c.post("/update").json()["started"])
                self.assertFalse(c.post("/update").json()["started"])
                worker.assert_called_once()

    def test_local_origin_required_before_work(self):
        with self.client() as c, self.client("192.0.2.1") as remote:
            for path, method in [("/update", "POST"), ("/status", "GET")]:
                self.assertEqual(c.request(method, path, headers={"Origin": "https://example.org"}).status_code, 403)
                self.assertEqual(c.request(method, path, headers={"Host": "example.org"}).status_code, 400)
                self.assertEqual(remote.request(method, path).status_code, 403)

    def test_worker_start_failure_is_retryable(self):
        with self.client() as c, patch.dict(market._state, running=False), patch.object(market.threading, "Thread") as worker:
            worker.return_value.start.side_effect = RuntimeError("unavailable")
            self.assertEqual(c.post("/update").status_code, 503)
            self.assertFalse(market._state["running"])


class BuilderGlobalIndexApiTests(unittest.TestCase):
    def test_global_quote_coverage_distinguishes_stale_missing_and_demo(self):
        import datetime as dt
        import math
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path

        day=dt.date(2025,1,10)
        epoch=dt.date(1970,1,1)
        def history(first,last):
            return [((d-epoch).days*86400+9*3600+15*60,90,105,88,c,None)
                    for d,c in ((first,100),(last,102))]
        symbols=["^NSEI","^INDIAVIX","^FTSE","^GSPC","^IXIC","^HSI"]
        normal=history(day-dt.timedelta(days=1),day)
        responses={"^NSEI":(normal,False,None),
                   "^INDIAVIX":(normal,False,None),
                   "^FTSE":(history(day-dt.timedelta(days=10),day-dt.timedelta(days=9)),False,None),
                   "^GSPC":(normal,True,None),
                   "^IXIC":(normal,False,"provider incomplete"),
                   "^HSI":(normal[::-1],False,None)}
        src=Path(__file__).resolve().parents[1]/"builder/src_py/84c_mkt_api.py"
        ns=dict(dt=dt,math=math,ThreadPoolExecutor=ThreadPoolExecutor,
                _DB_INDEX={"^NSEI":"N50"},db_market_today=lambda:day,
                GLOBAL_IDX=[(s,s) for s in symbols],md_daily=responses.__getitem__)
        exec(compile(src.read_text(),str(src),"exec"),ns)
        report=ns["mkt_global"]()
        items={r["sym"]:r for r in report["items"]}
        self.assertIsNone(items["^FTSE"]["ltp"])
        self.assertEqual(items["^FTSE"]["state"],"stale")
        self.assertEqual(items["^FTSE"]["asof"],"2025-01-01")
        self.assertEqual(items["^GSPC"]["state"],"demo_blocked")
        self.assertEqual(items["^IXIC"]["state"],"unavailable")
        self.assertEqual(items["^HSI"]["state"],"unavailable")
        for sym in symbols[2:]:
            self.assertIsNone(items[sym]["ltp"])
            self.assertIsNone(items[sym]["pct"])
            self.assertEqual(items[sym]["spark"],[])
        self.assertEqual(items["^NSEI"]["source"],"db")
        self.assertEqual(items["^INDIAVIX"]["source"],"web")
        self.assertEqual(items["^NSEI"]["ltp"],102)
        self.assertEqual(items["^NSEI"]["state"],"observed")
        self.assertEqual(report["market_status"],"unverified")
        self.assertFalse(report["demo"])
