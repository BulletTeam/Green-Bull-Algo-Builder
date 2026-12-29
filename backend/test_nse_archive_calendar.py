import io
import json
import zipfile
from contextlib import nullcontext, redirect_stdout
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from gb_backend.database import builder_history, reference_store
from gb_backend.database.nse_archive_calendar import archive_calendar_plan, archive_location, calendar_apply_digest
from gb_backend.database.reference_plans import session_row
from reference_ingest import main

DAY = "2026-11-19"
NEXT = "2026-11-20"
SATURDAY = "2026-11-21"
NOW = datetime(2026, 11, 23, 12, tzinfo=timezone.utc)
NOTICE = "https://nsearchives.nseindia.com/content/circulars/FAOP71777.pdf"
HEAD = "SEGMENT,STATUS,VALID_FROM,VALID_THROUGH,START,END,SOURCE,FETCHED_AT\n"


def schedule(first=DAY, last=SATURDAY, *, closed=None):
    rows = [f"{s},open,{first},{last},09:15,15:30,{NOTICE},2026-11-18T12:00:00+00:00"
            for s in ("NSE_EQ", "NSE_FNO")]
    if closed:
        rows += [f"{s},closed,{closed},{closed},,,{NOTICE},2026-11-18T12:00:00+00:00"
                 for s in ("NSE_EQ", "NSE_FNO")]
    return (HEAD + "\n".join(rows)).encode()


def report(segment, day, *, wrong_date=None, wrong_segment=None, qty="123"):
    url, name = archive_location(segment, day)
    seg = "CM" if segment == "NSE_EQ" else "FO"
    stamp = wrong_date or day
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(name, f"TradDt,BizDt,Sgmt,TtlTradgVol\n{stamp},{stamp},{wrong_segment or seg},{qty}\n")
    return url, stream.getvalue()


class NseArchiveCalendarTests(TestCase):
    def test_positive_download_and_effective_hours_are_both_required(self):
        archives = dict(report(segment, DAY) for segment in ("NSE_EQ", "NSE_FNO"))
        plan, status = archive_calendar_plan(schedule(), DAY, SATURDAY, now=NOW, fetch=archives.get)
        assert [(r["day"], r["state"]) for r in status] == [
            (DAY, "open"), (DAY, "open"), (NEXT, "unknown"), (NEXT, "unknown"),
            (SATURDAY, "unknown"), (SATURDAY, "unknown")]
        assert len(plan["observations"]) == 2
        for row in plan["observations"]:
            assert row["trade_day"] == DAY and row["spans"] == [[555, 930]]
            assert len(row["archive_review"]["report_sha256"]) == 64
        assert reference_store._verify_plan(plan)["observations"] == 2


    def test_stale_hours_and_exact_closures_do_not_fetch(self):
        fetch = Mock(side_effect=AssertionError("should not fetch"))
        plan, status = archive_calendar_plan(schedule(DAY, DAY, closed=NEXT),
                                             NEXT, SATURDAY, now=NOW, fetch=fetch)
        assert [row["state"] for row in status] == ["closed", "closed", "stale", "stale"]
        assert all(row["status"] == "closed" and row["spans"] == [] for row in plan["observations"])
        assert reference_store._verify_plan(plan)["observations"] == 2


    def test_invalid_or_empty_reports_cannot_be_promoted(self):
        for changed in ({"wrong_date": NEXT}, {"wrong_segment": "CD"}, {"qty": "0"}):
            with self.subTest(changed=changed):
                archives = dict([report("NSE_EQ", DAY, **changed)])
                plan, status = archive_calendar_plan(schedule(), DAY, DAY, now=NOW, fetch=archives.get)
                self.assertEqual(plan["observations"], [])
                self.assertEqual([row["state"] for row in status], ["failed", "unknown"])


    def test_unreviewed_day_still_blocks_actual_backtest_even_with_prices(self):
        docs = dict(report(segment, DAY) for segment in ("NSE_EQ", "NSE_FNO"))
        plan, _ = archive_calendar_plan(schedule(), DAY, NEXT, now=NOW, fetch=docs.get)
        calendar = {(r["segment"], r["trade_day"]): r for r in plan["observations"]}
        pool = SimpleNamespace(service="reader", transaction=lambda: nullcontext(Mock()))
        body = dict(instrument="BN", first=DAY, last=NEXT)
        with patch("gb_backend.database.market_inspector.calendar_rows", return_value=calendar), \
                patch.object(builder_history, "_spot_rows") as spot, patch.object(builder_history, "_option_rows") as options:
            dataset, receipt = builder_history._automatic_history(pool, body, date.fromisoformat(DAY),
                date.fromisoformat(NEXT), NOW.date())
        assert dataset is None and receipt["calendar_verified"] is False
        assert receipt["gaps"] == [{"date": NEXT, "reason": "reviewed_calendar_unavailable"}]
        spot.assert_not_called()
        options.assert_not_called()


    def test_cli_preview_reports_proof_and_does_not_need_database(self):
        docs = dict(report(segment, DAY) for segment in ("NSE_EQ", "NSE_FNO"))
        stream = io.StringIO()
        with TemporaryDirectory() as folder, redirect_stdout(stream), patch(
                "gb_backend.database.nse_archive_calendar.fetch_archive", side_effect=docs.get):
            hours = Path(folder) / "reviewed.csv"
            hours.write_bytes(schedule())
            args = ["calendar", "--nse-bhavcopy", "--file", str(hours), "--from", DAY, "--to", DAY]
            self.assertEqual(main(args), 0)
        preview = json.loads(stream.getvalue())
        assert preview["state"] == "planned" and preview["observations"] == 2
        assert preview["evidence"][0]["notice_url"] == NOTICE
        assert preview["live"] is False

    def test_exact_bundled_muhurat_hours_override_ordinary_schedule(self):
        special = "2026-11-08"
        local = Path(__file__).resolve().parent / "reference_data/nse_reviewed_sessions.csv"
        archives = dict(report(segment, special) for segment in ("NSE_EQ", "NSE_FNO"))
        plan, outcomes = archive_calendar_plan(schedule("2026-11-01", SATURDAY),
            special, special, now=NOW, fetch=archives.get, exact_raw=local.read_bytes())
        self.assertEqual({r["segment"]: r["spans"] for r in plan["observations"]},
                         {"NSE_FNO": [[860, 940]]})
        self.assertEqual([r["state"] for r in outcomes], ["unknown", "open"])
        self.assertEqual(reference_store._verify_plan(plan)["observations"], 1)
        self.assertEqual({r["archive_review"]["notice_url"].split("/")[-1]
                          for r in plan["observations"]}, {"FAOP76940.pdf"})

    def test_exact_timing_file_override_can_supersede_regular_range(self):
        raw = schedule() + f"\nNSE_FNO,open,{DAY},{DAY},10:00,12:00,{NOTICE},2026-11-18T12:00:00+00:00".encode()
        archives = dict(report(segment, DAY) for segment in ("NSE_EQ", "NSE_FNO"))
        plan, _ = archive_calendar_plan(raw, DAY, DAY, now=NOW, fetch=archives.get)
        self.assertEqual({r["segment"]: r["spans"] for r in plan["observations"]},
                         {"NSE_EQ": [[555, 930]], "NSE_FNO": [[600, 720]]})
        with self.assertRaisesRegex(ValueError, "overlapping"):
            archive_calendar_plan(raw + raw[raw.rfind(b"\n"):], DAY, DAY, now=NOW, fetch=archives.get)

    def test_only_one_verified_segment_never_runs_backtest(self):
        docs = dict([report("NSE_EQ", DAY)])
        plan, outcomes = archive_calendar_plan(schedule(), DAY, DAY, now=NOW, fetch=docs.get)
        self.assertEqual([r["state"] for r in outcomes], ["open", "unknown"])
        calendar = {(r["segment"], r["trade_day"]): r for r in plan["observations"]}
        pool = SimpleNamespace(service="reader", transaction=lambda: nullcontext(Mock()))
        body = dict(instrument="BN", first=DAY, last=DAY)
        with patch("gb_backend.database.market_inspector.calendar_rows", return_value=calendar), \
                patch.object(builder_history, "_spot_rows") as spot, patch.object(builder_history, "_option_rows") as options:
            dataset, receipt = builder_history._automatic_history(pool, body, date.fromisoformat(DAY),
                date.fromisoformat(DAY), NOW.date())
        self.assertIsNone(dataset)
        self.assertEqual(receipt["state"], "history_unavailable")
        self.assertEqual(receipt["gaps"], [{"date": DAY, "reason": "reviewed_calendar_unavailable"}])
        spot.assert_not_called()
        options.assert_not_called()

    def test_apply_digest_detects_report_changes_not_repeat_acquisition_clock(self):
        docs = dict(report(segment, DAY) for segment in ("NSE_EQ", "NSE_FNO"))
        first, _ = archive_calendar_plan(schedule(), DAY, DAY, now=NOW, fetch=docs.get)
        second, _ = archive_calendar_plan(schedule(), DAY, DAY, now=NOW+timedelta(hours=1), fetch=docs.get)
        self.assertEqual(calendar_apply_digest(first), calendar_apply_digest(second))
        docs.update([report("NSE_EQ", DAY, qty="100")])
        modified, _ = archive_calendar_plan(schedule(), DAY, DAY, now=NOW, fetch=docs.get)
        self.assertNotEqual(calendar_apply_digest(first), calendar_apply_digest(modified))

    def test_cli_central_requires_pin_before_network_or_database(self):
        with TemporaryDirectory() as folder, patch(
                "gb_backend.database.nse_archive_calendar.fetch_archive") as fetch:
            hours = Path(folder) / "reviewed.csv"
            hours.write_bytes(schedule())
            args = ["calendar", "--nse-bhavcopy", "--file", str(hours),
                    "--from", DAY, "--to", DAY, "--central"]
            with self.assertRaises(SystemExit) as failure:
                main(args)
            self.assertEqual(failure.exception.code, 2)
            fetch.assert_not_called()

    def test_archive_write_only_preserves_matching_independently_reviewed_hours(self):
        docs = dict(report(segment, DAY) for segment in ("NSE_EQ", "NSE_FNO"))
        incoming, _ = archive_calendar_plan(schedule(), DAY, DAY, now=NOW, fetch=docs.get)
        old = session_row("NSE_EQ", DAY, "open", NOTICE, [("09:15", "15:30", NOTICE)])
        review = dict(fetched_at=NOW.isoformat(), valid_from=DAY, valid_through=DAY)
        with patch("gb_backend.database.market_inspector.calendar_rows",
                   return_value={("NSE_EQ", DAY): dict(old, source_review=review)}):
            self.assertEqual(reference_store._preserve_reviewed_hours(Mock(), incoming),
                             [incoming["observations"][1]])
        for changed in (dict(old, source_review=None), dict(session_row(
                "NSE_EQ", DAY, "open", NOTICE, [("09:15", "12:00", NOTICE)]), source_review=review),
                dict(session_row("NSE_EQ", DAY, "closed", NOTICE, []), source_review=review)):
            with patch("gb_backend.database.market_inspector.calendar_rows",
                       return_value={("NSE_EQ", DAY): changed}):
                with self.assertRaisesRegex(ValueError, "reference conflict"):
                    reference_store._preserve_reviewed_hours(Mock(), incoming)


BSE_NOTICE = "https://www.bseindia.com/markets/MarketInfo/BhavCopy.aspx"


def bse_schedule():
    return (HEAD + f"BSE_EQ,open,{DAY},{SATURDAY},09:15,15:30,{BSE_NOTICE},2026-11-18T12:00:00+00:00\n"
            f"BSE_FNO,open,{DAY},{SATURDAY},09:15,15:30,{BSE_NOTICE},2026-11-18T12:00:00+00:00").encode()


def bse_report(segment, day, *, body=None):
    url, name = archive_location(segment, day)
    seg = "CM" if segment == "BSE_EQ" else "FO"
    text = body if body is not None else f"TradDt,BizDt,Sgmt,TtlTradgVol\n{day},{day},{seg},500\n"
    return url, text.encode()


class BseArchiveCalendarTests(TestCase):
    def test_bse_location_is_plain_csv_on_the_official_host(self):
        url, name = archive_location("BSE_FNO", DAY)
        self.assertEqual(url, "https://www.bseindia.com/download/BhavCopy/Derivative/"
                              "BhavCopy_BSE_FO_0_0_0_20261119_F_0000.CSV")
        self.assertEqual(name, url.rsplit("/", 1)[1])
        self.assertTrue(archive_location("BSE_EQ", DAY)[0].startswith(
            "https://www.bseindia.com/download/BhavCopy/Equity/"))

    def test_bse_open_day_needs_a_positive_dated_report_and_reviewed_hours(self):
        docs = dict(bse_report(s, DAY) for s in ("BSE_EQ", "BSE_FNO"))
        plan, status = archive_calendar_plan(bse_schedule(), DAY, DAY, now=NOW, fetch=docs.get)
        bse = [(r["segment"], r["state"]) for r in status if r["segment"].startswith("BSE")]
        self.assertEqual(bse, [("BSE_EQ", "open"), ("BSE_FNO", "open")])
        rows = {r["segment"]: r for r in plan["observations"]}
        self.assertEqual(rows["BSE_FNO"]["spans"], [[555, 930]])
        self.assertTrue(rows["BSE_FNO"]["source_url"].startswith("https://www.bseindia.com/"))

    def test_bse_html_or_wrong_date_or_zero_volume_is_not_open(self):
        for body in ("<html>not found</html>",
                     f"TradDt,BizDt,Sgmt,TtlTradgVol\n{NEXT},{NEXT},CM,5\n",
                     f"TradDt,BizDt,Sgmt,TtlTradgVol\n{DAY},{DAY},CM,0\n"):
            docs = dict([bse_report("BSE_EQ", DAY, body=body)])
            plan, status = archive_calendar_plan(bse_schedule(), DAY, DAY, now=NOW, fetch=docs.get)
            eq = [r for r in status if r["segment"] == "BSE_EQ"][0]
            self.assertNotEqual(eq["state"], "open")
            self.assertFalse([r for r in plan["observations"] if r["segment"] == "BSE_EQ"])

    def test_nse_only_schedule_never_adds_bse_outcomes(self):
        docs = dict(report(s, DAY) for s in ("NSE_EQ", "NSE_FNO"))
        _, status = archive_calendar_plan(schedule(), DAY, DAY, now=NOW, fetch=docs.get)
        self.assertEqual({r["segment"] for r in status}, {"NSE_EQ", "NSE_FNO"})
