"""Offline contract tests for the read-only Backtest inventory CLI."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import date
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import backtest_archive_coverage as report
from gb_backend.database.reference_plans import session_row

FIRST, LAST = "2026-11-19", "2026-11-24"
TODAY = date(2026, 11, 30)
NSE = "https://nsearchives.nseindia.com/content/circulars/FAOP71777.pdf"
BSE = "https://www.bseindia.com/markets/MarketInfo/DispNewNoticesCirculars.aspx"


def session(segment, day, state="open", hours=("09:15", "15:30"), reviewed=True):
    url = NSE if segment.startswith("NSE") else BSE
    row = session_row(segment, day, state, url, [(*hours, url)] if state == "open" else [])
    if reviewed:
        row["source_review"] = dict(
            fetched_at="2025-12-01T12:00:00+00:00", valid_from="2026-01-01", valid_through="2026-12-31"
        )
    return (segment, day), row


class Result:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return iter(self.rows)


class Snapshot:
    def __init__(self, calendar, spots, options):
        self.calendar = calendar
        self.spots = spots
        self.options = options
        self.settings = []
        self.params = []

    def exec_driver_sql(self, statement):
        self.settings.append(statement)

    def execute(self, statement, params):
        sql = str(statement)
        self.params.append(params)
        if "gb_market.index_minute_canonical" in sql:
            return Result(self.spots)
        if "gb_market.derivative_observations" in sql:
            return Result(self.options)
        raise AssertionError(sql)


class Pool:
    service = "reader"

    def __init__(self, conn):
        self.conn = conn
        self.transactions = 0

    @contextmanager
    def transaction(self):
        self.transactions += 1
        yield self.conn


class CoverageTests(unittest.TestCase):
    def test_reviewed_days_spot_counts_exact_options_and_missing_dates(self):
        sessions = dict([
            session("NSE_EQ", "2026-11-19"), session("NSE_FNO", "2026-11-19"),
            session("NSE_EQ", "2026-11-20"), session("NSE_FNO", "2026-11-20"),
            session("NSE_EQ", "2026-11-21", "closed"), session("NSE_FNO", "2026-11-21", "closed"),
            session("NSE_EQ", "2026-11-23"), session("NSE_FNO", "2026-11-23", reviewed=False),
            session("NSE_EQ", "2026-11-24"), session("NSE_FNO", "2026-11-24", hours=("09:15", "15:45")),
        ])
        spot = [
            dict(instrument="BN", source=report.UPSTOX_SOURCE, day=date(2026, 11, 19), minutes=375, outside=0),
            dict(instrument="BN", source=report.UPSTOX_SOURCE, day=date(2026, 11, 20), minutes=374, outside=0),
            dict(instrument="BN", source=report.SOURCE, day=date(2026, 11, 20), minutes=375, outside=0),
        ]
        options = [
            dict(instrument="BN", day=date(2026, 11, 19), option_type="CE",
                 bars=375, contracts=1, expiries=1, outside=15, rejected=0),
            dict(instrument="BN", day=date(2026, 11, 19), option_type="PE",
                 bars=375, contracts=1, expiries=1, outside=0, rejected=0),
            dict(instrument="BN", day=date(2026, 11, 20), option_type="CE",
                 bars=371, contracts=1, expiries=1, outside=0, rejected=1, private_field="not output"),
        ]
        conn = Snapshot(sessions, spot, options)
        pool = Pool(conn)
        with patch.object(report, "calendar_rows", return_value=sessions) as calendar:
            result = report.read_coverage(pool, FIRST, LAST, ["BN"], expiry="2026-11-23", today=TODAY)
        calendar.assert_called_once_with(conn, FIRST, LAST)
        self.assertEqual(pool.transactions, 1)
        self.assertIn("REPEATABLE READ, READ ONLY", conn.settings[0])
        self.assertEqual(conn.params[1]["expiry"], date(2026, 11, 23))
        self.assertFalse(result["coverage_verified"])
        self.assertFalse(result["live"])
        bn = result["instruments"][0]
        self.assertEqual(bn["reviewed_open_days"], 3)
        self.assertEqual(bn["reviewed_closed_days"], 1)
        self.assertEqual(bn["complete_spot_sources"], [])
        self.assertEqual(bn["days"][0]["expected_spot_minutes"], 375)
        self.assertEqual(bn["days"][0]["option"]["CE"]["outside"], 15)
        self.assertEqual(
            bn["missing_days"],
            [
                dict(day="2026-11-20", reasons=["rejected_option_observations", "missing_exact_option_PE"]),
                dict(day="2026-11-22", reasons=["calendar_unknown"]),
                dict(day="2026-11-23", reasons=["calendar_stale"]),
                dict(day="2026-11-24", reasons=["calendar_unsupported_session"]),
            ],
        )
        self.assertNotIn("private_field", json.dumps(result))
        self.assertNotIn(NSE, json.dumps(result))

    def test_scope_and_wrong_pool_rejected_before_query(self):
        pool = Pool(None)
        with self.assertRaisesRegex(ValueError, "exceeds 31"):
            report.read_coverage(pool, "2026-01-01", "2026-02-01", ["BN"], today=TODAY)
        with self.assertRaisesRegex(ValueError, "completed"):
            report.read_coverage(pool, FIRST, TODAY.isoformat(), ["BN"], today=TODAY)
        with self.assertRaisesRegex(ValueError, "invalid instrument"):
            report.read_coverage(pool, FIRST, LAST, ["BN", "BN"], today=TODAY)
        with self.assertRaisesRegex(ValueError, "expiry outside"):
            report.read_coverage(pool, FIRST, LAST, ["BN"], today=TODAY, expiry="2026-11-18")
        pool.service = "ingest"
        with self.assertRaisesRegex(ValueError, "reader"):
            report.read_coverage(pool, FIRST, LAST, ["BN"], today=TODAY)
        self.assertEqual(pool.transactions, 0)

    def test_no_bse_backfill_from_nse_and_invalid_digest_remains_stale(self):
        day = "2026-11-19"
        sessions = dict([session("NSE_EQ", day), session("NSE_FNO", day)])
        self.assertEqual(report.calendar_state(sessions, "BSE_EQ", day), ("unknown", None))
        sessions["NSE_FNO", day]["evidence_digest"] = "broken"
        self.assertEqual(report.calendar_state(sessions, "NSE_EQ", day), ("stale", None))

    def test_main_reader_disposes_and_never_prints_secrets(self):
        command = ["--from", "2000-01-01", "--to", "2000-01-02", "--instrument", "BN"]
        with (patch("credential_vault.LocalVault"),
              patch("gb_backend.database.pg_provision.credentials", return_value={"reader": "secret"}),
              patch("gb_backend.database.pg_runtime.RuntimePool") as runtime,
              patch.object(report, "read_coverage", return_value={"coverage_verified": False}),
              redirect_stdout(io.StringIO()) as out):
            self.assertEqual(report.main(command), 0)
        runtime.assert_called_once_with("reader", "secret", port=5433, pool_size=1)
        runtime.return_value.dispose.assert_called_once()
        self.assertEqual(json.loads(out.getvalue()), {"coverage_verified": False})
        with (patch("credential_vault.LocalVault", side_effect=RuntimeError("secret")),
              redirect_stderr(io.StringIO()) as err):
            self.assertEqual(report.main(command), 1)
        self.assertEqual(err.getvalue().strip(), "BACKTEST ARCHIVE COVERAGE FAILED: RuntimeError")

    def test_actual_cli_help_and_invalid_scope_without_vault(self):
        cli = Path(report.__file__)
        run = subprocess.run([sys.executable, str(cli), "--help"], capture_output=True, text=True, check=True)
        self.assertIn("six months", run.stdout)
        self.assertIn("UDAPI1149", run.stdout)
        run = subprocess.run(
            [sys.executable, str(cli), "--from", "2000-01-01", "--to", "2000-02-10"],
            capture_output=True, text=True, check=False
        )
        self.assertEqual(run.returncode, 1)
        self.assertEqual(run.stdout, "")
        self.assertIn("VALUEERROR", run.stderr.upper())


if __name__ == "__main__":
    unittest.main()
