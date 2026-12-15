"""Admin calendar receipt fixture; no broker or production database."""
from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from sqlalchemy.exc import DBAPIError
from gb_backend.database import pg_market


class AdminArchiveDatesTests(TestCase):
    def test_stored_dates_and_independent_unavailable_states(self):
        conn = Mock()
        conn.begin_nested.side_effect = lambda: nullcontext()
        pool = SimpleNamespace(service="reader", transaction=lambda: nullcontext(conn))
        day = date(2026, 12, 14)

        def query(c, sql, **params):
            self.assertEqual(c, conn)
            self.assertIn("LIMIT 1", sql)
            self.assertNotIn("COUNT(DISTINCT", sql)
            self.assertEqual(params["first"], date(2026, 11, 15))
            result = Mock()
            result.scalar_one_or_none.return_value = day
            if params.get("archive") == "upstox_option":
                result.one.return_value = (day, False)
            elif params.get("archive") == "upstox_future_proxy":
                result.one.return_value = (None, False)
            if params.get("kind"):
                err = Exception()
                err.sqlstate = "57014" if params["kind"] == "future" else "42P01"
                raise DBAPIError(sql, {}, err)
            return result

        with patch.object(pg_market,"q",side_effect=query), patch("time.monotonic",return_value=0):
            result = pg_market.archive_dates(pool,today=date(2026, 12, 15))
        timeouts = [int(call.args[0].rsplit(" ",1)[1])
                    for call in conn.exec_driver_sql.call_args_list
                    if call.args[0].startswith("SET LOCAL statement_timeout")]
        self.assertEqual(timeouts,[400,400,400,400,1050,400,1050,400,400])
        by_key = {r["key"]:r for r in result["items"]}
        self.assertEqual(len(by_key),9)
        self.assertEqual(by_key["options"]["last_day"],"2026-12-14")
        self.assertEqual(by_key["stock_daily"]["last_day"],"2026-12-14")
        self.assertEqual(by_key["futures_exact"]["state"],"timeout")
        self.assertEqual(by_key["futures_proxy"]["state"],"not_observed_in_window")
        self.assertEqual(by_key["stock_minute"]["state"],"unavailable")
        self.assertFalse(result["coverage_verified"])
        self.assertFalse(result["live"])
        self.assertIsNone(by_key["futures_proxy"]["last_day"])

    def test_ingest_role_rejected(self):
        with self.assertRaisesRegex(ValueError,"reader service"):
            pg_market.archive_dates(SimpleNamespace(service="ingest"))
