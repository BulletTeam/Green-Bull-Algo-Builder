"""Regression coverage for archived Yahoo responses spanning several import batches."""
from datetime import date, datetime, timedelta
import gzip
import json
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from gb_backend.database import pg_market as market
import equity_ingest as equity


def recording():
    path = Path(__file__).parent / "fixtures/gb_01_02/AADHARHFC.NS.json.gz"
    return json.loads(gzip.decompress(path.read_bytes()))


class YahooArchiveTests(unittest.TestCase):
    def setUp(self):
        self.source = recording()
        self.plans = []

    def publish(self, rows):
        def capture(pool, plan, digest):
            self.assertEqual(market.report(plan)["sha256"], digest)
            self.plans.append(plan)
            return {"state":"imported"}
        with patch.object(market, "apply_plan", side_effect=capture):
            return list(market.publish_yahoo_rows(None, self.source["isin"], self.source["symbol"],
                                                  rows, json.dumps(self.source["request"]), lambda: None))

    def test_max_response_links_all_committed_pages_and_price_evidence(self):
        rows = self.source["rows"]
        self.assertEqual(sum(self.publish(rows)), 634)
        self.assertGreater(len(self.plans), 1)
        self.assertFalse(any("yahoo_response" in page for page in self.plans[:-1]))
        response = self.plans[-1]["yahoo_response"]
        self.assertEqual(response["prior_batches"], [market.report(p)["sha256"] for p in self.plans[:-1]])
        self.assertEqual((response["ticker"], response["first"], response["last"], response["rows"]),
                         ("AADHARHFC.NS", rows[0][1], rows[-1][1], len(rows)))
        self.assertEqual(response["request"], self.source["request"])
        self.assertEqual(response["volume_unknown"], sum(r[7] is None for r in rows))
        for page in self.plans:
            self.assertLess((date.fromisoformat(page["end"])-date.fromisoformat(page["start"])).days, 366)
        observations = [r for p in self.plans for r in p["observations"]]
        self.assertEqual([r["trade_day"] for r in observations], [r[1] for r in rows])
        for observation, raw in zip(observations, rows):
            self.assertEqual(observation["price_basis"], "auto_adjust_false")
            self.assertEqual(observation["close"], str(market.price(raw[6])))
            self.assertEqual(observation["source_fields"]["adjusted_close"], str(market.price(raw[8])))

    def test_duplicate_provider_day_cannot_certify_a_full_response(self):
        rows = self.source["rows"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.publish([*rows, rows[-1]])
        self.assertFalse(any("yahoo_response" in page for page in self.plans))

    def test_recent_scope_never_claims_maximum_history(self):
        today=datetime.now(equity.IST).date()
        day=today-timedelta(days=1)
        index=datetime.combine(day,datetime.min.time(),equity.IST)
        frame=Mock(empty=False)
        frame.iterrows.return_value=[(index,{"Open":100,"High":104,"Low":98,"Close":102,"Volume":23})]
        home=self.enterContext(TemporaryDirectory())
        with patch.object(equity,"HOME",Path(home)):
            con=equity.connect()
        self.addCleanup(con.close)
        con.execute("INSERT INTO universe VALUES (?,?,?,?,?,?,?,?)",
                    (self.source["isin"],self.source["symbol"],None,"EQ",None,1,today.isoformat(),"{}"))
        pool=Mock()
        with patch.object(market,"yahoo_acquisition_state",return_value={"last":None,"full":False,"repair":None}), \
                patch.object(equity,"retry_history",return_value=frame) as fetch, \
                patch.object(market,"publish_yahoo_rows",return_value=[1]) as publish, \
                patch.object(market,"record_yahoo_attempt") as receipt:
            self.assertEqual(equity.save_prices(con,self.source["isin"],Mock(),recent_only=True,
                                                pool=pool,can_continue=lambda:True),1)
        request={"start":(today-timedelta(days=14)).isoformat(),"end":today.isoformat()}
        self.assertEqual(fetch.call_args.args[1],request)
        evidence=dict(request,interval="1d",auto_adjust=False)
        self.assertEqual(json.loads(publish.call_args.args[4]),evidence)
        self.assertEqual(receipt.call_args.args[3],evidence)
        self.assertEqual(con.execute("SELECT day FROM daily_bars").fetchone()[0],day.isoformat())
