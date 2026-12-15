from datetime import date
import unittest

from private_upstox_equity import daily_rows


class EquityTests(unittest.TestCase):
    def test_daily_scope_and_duplicate_rejection(self):
        day=date(2026,12,14)
        body={"status":"success","data":{"candles":[["2026-12-14T00:00:00+05:30",20,23,18,22,190,0]]}}
        self.assertEqual(daily_rows(body,day,day)[0][-1],190)
        with self.assertRaises(ValueError):
            daily_rows(body,date(2026,12,13),date(2026,12,13))
        body["data"]["candles"] *= 2
        with self.assertRaises(ValueError):
            daily_rows(body,date(2026,12,13),day)
