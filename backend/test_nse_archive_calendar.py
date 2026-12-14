import io
import json
import zipfile
from contextlib import nullcontext, redirect_stdout
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from gb_backend.database import builder_history, reference_store
from gb_backend.database.nse_archive_calendar import archive_calendar_plan, archive_location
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
