"""Exact timestamp and numeric normalization at the shared archive boundary."""
import datetime as dt
from decimal import Decimal
from unittest import TestCase

from gb_backend.brokers.upstox.archive_candles import (
    archive_count, exact_paise, normalized_rows, wall_minute,
)

DAY=dt.date(2025,10,21)
STAMP="2025-10-21T09:15:00+05:30"
ROW=[STAMP,"100.05","102.15","99.05","101.10","9007199254740993",None]


class ArchiveCandleTests(TestCase):
    def test_ist_and_utc_are_same_wall_minute(self):
        self.assertEqual(wall_minute(STAMP),wall_minute("2025-10-21T03:45:00+00:00"))
        for stamp in ("2025-10-21T09:15:00","2025-10-21T09:15:01+05:30",
                      "2025-10-21T09:15:00+05:30:01",None,"2025-10-21"):
            with self.subTest(stamp=stamp),self.assertRaises(ValueError):wall_minute(stamp)

    def test_count_and_price_precision(self):
        self.assertEqual(archive_count("9007199254740993"),9007199254740993)
        self.assertEqual(archive_count(0),0)
        self.assertIsNone(archive_count(None))
        self.assertEqual(exact_paise("100.05"),10005)
        for x in (True,"NaN","Infinity",2**63,"0.1",-1,float(2**53)):
            with self.subTest(x=x),self.assertRaises(ValueError):archive_count(x)
        for x in ("0.001","1000000000000","1.000000000000000000000000000000001"):
            with self.subTest(x=x),self.assertRaises(ValueError):exact_paise(x)

    def test_rows_are_sorted_without_gap_fill_or_unknown_count_coercion(self):
        second=["2025-10-21T09:17:00+05:30",100,102,99,101,None,0]
        rows=normalized_rows([second,ROW],first=DAY,last=DAY)
        self.assertEqual(rows[0],(wall_minute(STAMP),Decimal("100.05"),Decimal("102.15"),
                                 Decimal("99.05"),Decimal("101.10"),9007199254740993,None))
        self.assertEqual(rows[1][0]-rows[0][0],2)
        self.assertEqual(rows[1][-2:],(None,0))
        self.assertEqual(normalized_rows([],first=DAY,last=DAY),[])

    def test_out_of_scope_duplicate_and_corrupt_rows_fail(self):
        for rows in ([ROW,["2025-10-21T03:45:00Z",*ROW[1:]]],
                     [["2025-10-22T09:15:00+05:30",*ROW[1:]]],
                     [ROW[:-3]],[["2025-10-21T09:15:00+05:30",100,98,99,101,0,0]],
                     [[*ROW[:5],-1,0]]):
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                normalized_rows(rows,first=DAY,last=DAY)
        self.assertEqual(normalized_rows([["2025-10-21T08:00:00+05:30",*ROW[1:]]],first=DAY,last=DAY),[])
