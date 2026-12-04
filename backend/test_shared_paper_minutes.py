"""Private completed-minute cache regressions."""
import unittest
from datetime import datetime
from contextlib import nullcontext
from unittest.mock import patch
from groww_builder_feed import GrowwPaperFeed,PaperMinuteCache
from groww_paper_candles import EPOCH


class SharedPaperMinuteTests(unittest.TestCase):
    def test_capacity_expiry_and_independent_rows(self):
        now=[0]
        c=PaperMinuteCache(capacity=2,ttl=10,clock=lambda:now[0])
        c.put("a",[(1,2)])
        rows=c.get("a");rows.clear()
        self.assertEqual(c.get("a"),[(1,2)])
        c.put("b",[(2,3)]);c.put("c",[(3,4)])
        self.assertIsNone(c.get("a"))
        now[0]=10
        self.assertIsNone(c.get("b"))

    def test_exact_private_session_and_complete_only(self):
        c=PaperMinuteCache()
        minute=int((datetime(2026,12,3,9,16)-EPOCH).total_seconds()/60)
        rows=[(minute-1,100.,100.,100.,100.,1)]
        def feed(scope,token="token"):
            f=GrowwPaperFeed(lambda:(token,"UCC"),minute_cache=c,cache_scope=scope,
                            session_factory=lambda:nullcontext(None),pause=lambda _:None)
            f.set_minute(minute)
            f.exchange="NSE";f.mapping={"spot_groww_symbol":"NSE-NIFTY"}
            return f
        with patch("groww_builder_feed.verify_account"),patch("groww_builder_feed._fetch_verified",
                return_value=dict(rows=rows,missing_minutes=0)) as fetch:
            a=feed(("owner","account","session"))
            b=feed(("owner","account","session"))
            self.assertEqual(a._read("CASH","NSE-NIFTY"),(200,rows))
            self.assertEqual(b._read("CASH","NSE-NIFTY"),(200,rows))
            self.assertEqual(fetch.call_count,1)
            for scope,token in [(("other","account","session"),"token"),
                                (("owner","account","new-session"),"token"),
                                (("owner","account","session"),"changed")]:
                self.assertEqual(feed(scope,token)._read("CASH","NSE-NIFTY"),(200,rows))
            self.assertEqual(fetch.call_count,4)
            fetch.return_value=dict(rows=[],missing_minutes=1)
            self.assertEqual(a._read("FNO","NSE-TEST"),(200,[]))
            self.assertEqual(b._read("FNO","NSE-TEST"),(200,[]))
            self.assertEqual(fetch.call_count,6)
