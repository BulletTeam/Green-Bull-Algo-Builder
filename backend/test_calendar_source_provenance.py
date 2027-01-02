"""Calendar-only official circular locators; historical gates remain unchanged."""
import datetime as dt
import unittest
from unittest.mock import Mock

from reference_ingest import calendar_source_url, source_url, parse_sessions
from gb_backend.database import reference_plans as plans, reference_store as store
from gb_backend.database.nse_archive_calendar import archive_calendar_plan

NSE_EQ = "https://nsearchives.nseindia.in/content/circulars/CMPT77281.pdf"
NSE_FNO = "https://www.archive.nseclearing.in/content/circulars/CMPT77279.pdf"
BSE = ("https://www.bseindia.com/markets/MarketInfo/"
       "DispNewNoticesCirculars.aspx?page=20251212-8")
OLD = "https://archives.nseindia.com/content/circulars/CMTR71775.pdf"
DAY = "2026-12-25"
TODAY = dt.date(2027, 1, 2)
FETCHED = "2026-12-26T08:00:00+00:00"  # parser fixture timestamp only


class CalendarProvenanceTests(unittest.TestCase):
    def test_reviewed_locators_are_calendar_only(self):
        for exchange, url in (("NSE", NSE_EQ), ("NSE", NSE_FNO), ("BSE", BSE)):
            with self.subTest(url=url):
                self.assertEqual(calendar_source_url(url, exchange), url)
                with self.assertRaises(ValueError):
                    source_url(url, exchange)
                with self.assertRaises(ValueError):
                    plans.checked_url(url, exchange)
                with self.assertRaises(ValueError):
                    calendar_source_url(url, "BSE" if exchange == "NSE" else "NSE")
        self.assertEqual(calendar_source_url(OLD, "NSE"), source_url(OLD, "NSE"))

    def test_reject_noncanonical_extensions(self):
        rejected = (
            ("NSE", NSE_EQ + "?redirect=https://other.invalid"),
            ("NSE", NSE_EQ + "#page=1"),
            ("NSE", NSE_EQ.replace(".in/", ".in:443/")),
            ("NSE", NSE_EQ.replace("https://", "https://user@")),
            ("NSE", NSE_EQ.replace("nsearchives.nseindia.in", "nsearchives.nseindia.in.evil.invalid")),
            ("NSE", NSE_EQ.replace("/content/", "/content/../content/")),
            ("NSE", NSE_EQ.replace("CMPT", "%43MPT")),
            ("NSE", NSE_EQ.replace("CMPT", "UNKNOWN")),
            ("NSE", NSE_FNO.replace("www.archive.nseclearing.in", "archive.nseclearing.in")),
            ("BSE", BSE + "&redirect=https://other.invalid"),
            ("BSE", BSE + "&page=20251212-9"),
            ("BSE", BSE + "#notice"),
            ("BSE", BSE.replace("?page=", "?%70age=")),
            ("BSE", BSE.replace("?page=", "?page%3D")),
            ("BSE", BSE.replace("20251212-8", "20250230-8")),
            ("BSE", BSE.replace("20251212-8", "20251212-0")),
            ("BSE", BSE.replace("www.bseindia.com", "www.bseindia.com:443")),
            ("BSE", BSE.replace("www.bseindia.com", "www.bseindia.com.evil.invalid")),
            ("BSE", BSE.replace("https://", "https://user@")),
            ("BSE", BSE.replace("DispNewNoticesCirculars.aspx", "Redirect.aspx")),
        )
        for exchange, url in rejected:
            with self.subTest(url=url), self.assertRaises(ValueError):
                calendar_source_url(url, exchange)

    def test_completed_explicit_calendar_rows_validate_but_future_remains_unknown(self):
        header = "SEGMENT,DAY,STATUS,START,END,SOURCE,FETCHED_AT,VALID_FROM,VALID_THROUGH"
        # Synthetic hours exercise parser plumbing; never a published timetable.
        rows = [
            f"BSE_EQ,{DAY},closed,,,{BSE},{FETCHED},2026-01-01,2026-12-31",
            f"BSE_FNO,{DAY},closed,,,{BSE},{FETCHED},2026-01-01,2026-12-31",
            f"NSE_EQ,2026-12-24,open,09:15,09:17,{NSE_EQ},{FETCHED},2026-12-01,2026-12-31",
            f"NSE_FNO,2026-12-24,open,09:15,09:17,{NSE_FNO},{FETCHED},2026-12-01,2026-12-31",
            f"NSE_EQ,2027-01-02,closed,,,{OLD},{FETCHED},2027-01-01,2027-01-31",
            f"NSE_EQ,2027-01-04,open,09:15,09:17,{OLD},{FETCHED},2027-01-01,2027-01-31",
        ]
        raw = ("\n".join([header, *rows]) + "\n").encode()
        parsed, _ = parse_sessions(raw)
        self.assertEqual(len(parsed), 6)
        result = list(plans.official_calendar_plans(raw, today=TODAY))
        self.assertEqual(len(result), 1)
        plan = result[0]
        self.assertEqual({r["trade_day"] for r in plan["observations"]}, {DAY, "2026-12-24"})
        self.assertEqual(len(plan["observations"]), 4)
        self.assertEqual(store._verify_plan(plan), plans.report(plan))
        self.assertFalse(plans.report(plan)["provider_verified"])
        with self.assertRaises(ValueError):
            plans.scope_days("2027-01-02", "2027-01-04", today=TODAY)

    def test_bse_exact_closure_provenance_requires_no_bhavcopy(self):
        raw = ("SEGMENT,STATUS,VALID_FROM,VALID_THROUGH,START,END,SOURCE,FETCHED_AT\n"
               f"BSE_EQ,closed,{DAY},{DAY},,,{BSE},{FETCHED}\n"
               f"BSE_FNO,closed,{DAY},{DAY},,,{BSE},{FETCHED}\n").encode()
        fetch = Mock(side_effect=AssertionError("closed row must never fetch market data"))
        now = dt.datetime(2027, 1, 2, tzinfo=dt.timezone.utc)
        plan, outcomes = archive_calendar_plan(raw, DAY, DAY, now=now, fetch=fetch)
        fetch.assert_not_called()
        self.assertEqual({r["segment"] for r in plan["observations"]}, {"BSE_EQ", "BSE_FNO"})
        self.assertTrue(all(r["status"] == "closed" and r["source_url"] == BSE
                            and r["archive_review"]["report_sha256"] is None
                            for r in plan["observations"]))
        self.assertEqual(store._verify_plan(plan), plans.report(plan))
        self.assertFalse(plans.report(plan)["provider_verified"])
        self.assertTrue(all(r["state"] == "closed" for r in outcomes if r["segment"].startswith("BSE")))


if __name__ == "__main__":
    unittest.main()
