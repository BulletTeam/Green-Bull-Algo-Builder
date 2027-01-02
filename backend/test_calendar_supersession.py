"""Exact reviewed correction contract and a disposable PostgreSQL regression.

The real PostgreSQL test is invoked explicitly using a dedicated disposable
database administered by the calling integration test. It must never connect
to a project or production cluster.
"""
import importlib.util
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from gb_backend.database.calendar_supersession import (
    DATES, REVIEWED_PLAN_DIGEST, apply_reviewed_bse_muhurat_correction,
    reviewed_bse_muhurat_plan,
)
from gb_backend.database.reference_plans import digest
from gb_backend.database.market_inspector import calendar_rows

MIGRATION = Path(__file__).parent / "pg_migrations/market/versions/015_calendar_supersession.py"


def migration_module():
    spec = importlib.util.spec_from_file_location("market015_review", MIGRATION)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class CalendarSupersessionTest(TestCase):
    def test_plan_reconstructs_exact_reviewed_dates_and_hash(self):
        plan = reviewed_bse_muhurat_plan()
        self.assertEqual(digest(plan), REVIEWED_PLAN_DIGEST)
        self.assertEqual([r["new"]["spans"] for r in plan["entries"]],
                         [[[1080, 1140]], [[825, 885]]])
        self.assertEqual([r["old"]["spans"] for r in plan["entries"]],
                         [[[555, 930]], [[555, 930]]])
        self.assertTrue(all(r["new"]["segment"] == "BSE_EQ" for r in plan["entries"]))
        self.assertEqual(migration_module().PLAN, REVIEWED_PLAN_DIGEST)

    def test_wrong_digest_and_inactive_connection_fail_before_sql(self):
        c = Mock()
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            apply_reviewed_bse_muhurat_correction(c, confirmed_plan_digest="0"*64)
        c.in_transaction.return_value = False
        with self.assertRaisesRegex(ValueError, "active transaction"):
            apply_reviewed_bse_muhurat_correction(c, confirmed_plan_digest=REVIEWED_PLAN_DIGEST)
        c.execute.assert_not_called()

    def test_only_exact_function_and_status(self):
        c = Mock()
        c.in_transaction.return_value = True
        c.execute.return_value.scalar_one.return_value = "applied"
        result = apply_reviewed_bse_muhurat_correction(c, confirmed_plan_digest=REVIEWED_PLAN_DIGEST)
        self.assertEqual(result["reviewed_dates"], 2)
        args = c.execute.call_args.args
        self.assertEqual(str(args[0]), "SELECT gb_market.supersede_bse_muhurat_v1(:digest)")
        self.assertEqual(args[1], {"digest": REVIEWED_PLAN_DIGEST})
        c.execute.return_value.scalar_one.return_value = "pending"
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            apply_reviewed_bse_muhurat_correction(c, confirmed_plan_digest=REVIEWED_PLAN_DIGEST)

    def test_migration_preserves_current_and_old_source_rows(self):
        m = migration_module()
        with patch.object(m.op, "execute") as exe:
            m.upgrade()
        sql = "\n".join(c.args[0] for c in exe.call_args_list)
        self.assertIn("FROM gb_market.reviewed_session_days", sql)
        self.assertIn("REFERENCES gb_market.reviewed_session_versions", sql)
        self.assertIn("CREATE FUNCTION gb_market.supersede_bse_muhurat_v1", sql)
        self.assertIn("pg_advisory_xact_lock(573418684)", sql)
        self.assertIn("FOREIGN KEY(segment,trade_day,previous_evidence_digest)", sql)
        self.assertIn("v.previous_evidence_digest", sql)
        self.assertNotIn("SELECT gb_market.supersede_bse_muhurat_v1(", sql)
        self.assertNotIn("DELETE FROM gb_market.reviewed_session_sources", sql)
        self.assertNotIn("UPDATE gb_market.reviewed_session_sources", sql)
        self.assertIn("FROM PUBLIC,gb_market_ingest,gb_market_reader", sql)
        for _,_,_,_,old,new in DATES:
            self.assertIn(old, sql)
            self.assertIn(new, sql)


def seed_disposable_preupgrade(connection):
    """Seed only the two exact historical rows in a guarded disposable DB."""
    assert connection.in_transaction()
    def q(sql, **kwargs):
        return connection.execute(text(sql), kwargs)
    assert q("SELECT current_database()").scalar_one() == "gb_calendar_supersession_test"
    assert q("SELECT current_user").scalar_one() not in ("gb_ingest_login", "gb_reader_login")
    plan = reviewed_bse_muhurat_plan()
    old_batch = "a"*64
    q("""INSERT INTO gb_market.reference_batches(digest,kind,source,observation_count)
        VALUES(:d,'calendar','disposable-fixture',2)""", d=old_batch)
    import json
    for entry in plan["entries"]:
        row = entry["old"]
        p = dict(row, batch=old_batch, spans_json=json.dumps(row["spans"]))
        q("""INSERT INTO gb_market.reviewed_session_days
            (segment,trade_day,status,source_url,spans,evidence_digest,batch_digest)
            VALUES(:segment,:trade_day,:status,:source_url,CAST(:spans_json AS jsonb),:evidence_digest,:batch)""", **p)
        q("""INSERT INTO gb_market.reviewed_session_sources
            (segment,trade_day,fetched_at,valid_from,valid_through,source_url,evidence_digest,batch_digest)
            VALUES(:segment,:trade_day,transaction_timestamp()-interval '1 hour',
                   :trade_day,:trade_day,:source_url,:evidence_digest,:batch)""", **p)


def regression_disposable_postgres(connection, *, preseeded=False):
    """Run after Market015 in an outer disposable PostgreSQL transaction.

    For migration upgrade coverage, call seed_disposable_preupgrade before
    upgrading the populated fixture to Market015; then preseeded=True.
    No function here opens the database or commits its transaction.
    """
    assert connection.in_transaction()
    def q(sql, **kwargs):
        return connection.execute(text(sql), kwargs)
    assert q("SELECT current_database()").scalar_one() == "gb_calendar_supersession_test"
    if not preseeded:
        seed_disposable_preupgrade(connection)
    plan = reviewed_bse_muhurat_plan()
    assert q("SELECT count(*) FROM gb_market.reviewed_session_versions").scalar_one() == 2
    # Runtime roles cannot invoke the correction or write revision history.
    assert not q("""SELECT has_function_privilege('gb_market_ingest',
                    'gb_market.supersede_bse_muhurat_v1(text)','EXECUTE')""").scalar_one()
    assert not q("""SELECT has_table_privilege('gb_market_ingest',
                    'gb_market.reviewed_session_versions','INSERT,UPDATE,DELETE,TRUNCATE')""").scalar_one()
    assert not q("""SELECT has_function_privilege('gb_market_reader',
                    'gb_market.supersede_bse_muhurat_v1(text)','EXECUTE')""").scalar_one()

    def generation():
        return q("""SELECT day::text,generation::text FROM gb_market.backtest_source_generations
            WHERE domain='calendar' AND scope='BSE_EQ'
              AND day IN (date '2024-11-01',date '2025-10-21') ORDER BY day""").all()

    def counts():
        return tuple(q("SELECT count(*) FROM gb_market."+name).scalar_one() for name in (
            "reviewed_session_days","reviewed_session_sources","reviewed_session_versions"))

    before = generation()
    tally = counts()
    try:
        with connection.begin_nested():
            q("SELECT gb_market.supersede_bse_muhurat_v1(:d)", d="0"*64)
        raise AssertionError("wrong digest admitted")
    except DBAPIError:
        pass
    assert generation() == before and counts() == tally
    # Normal direct canonical rewrite, including a valid-looking correction,
    # cannot evade the explicit predecessor-bound version guard.
    try:
        with connection.begin_nested():
            q("""UPDATE gb_market.reviewed_session_days SET spans='[[1,2]]'::jsonb
                 WHERE segment='BSE_EQ' AND trade_day=date '2024-11-01'""")
        raise AssertionError("unversioned canonical edit admitted")
    except DBAPIError:
        pass
    assert generation() == before and counts() == tally
    # Simulate an exact current-row mismatch on the second date. The first
    # must not be touched, even if the independent fixture admin removed a
    # canonical row. No history is deleted.
    tx = connection.begin_nested()
    try:
        q("""DELETE FROM gb_market.reviewed_session_days
             WHERE segment='BSE_EQ' AND trade_day=date '2025-10-21'""")
        try:
            with connection.begin_nested():
                apply_reviewed_bse_muhurat_correction(connection,
                    confirmed_plan_digest=REVIEWED_PLAN_DIGEST)
            raise AssertionError("missing old canonical date admitted")
        except DBAPIError:
            pass
        assert q("""SELECT count(*) FROM gb_market.reviewed_session_versions
                  WHERE previous_evidence_digest IS NOT NULL""").scalar_one() == 0
    finally:
        tx.rollback()
    assert generation() == before and counts() == tally
    # Simulate rollback after a fully applied correction.
    tx = connection.begin_nested()
    applied = apply_reviewed_bse_muhurat_correction(connection, confirmed_plan_digest=REVIEWED_PLAN_DIGEST)
    assert applied["state"] == "applied"
    assert generation() != before
    tx.rollback()
    assert generation() == before and counts() == tally

    assert apply_reviewed_bse_muhurat_correction(connection,
               confirmed_plan_digest=REVIEWED_PLAN_DIGEST)["state"] == "applied"
    after = generation()
    assert after != before
    assert counts() == (tally[0], tally[1]+2, tally[2]+2)
    for entry in plan["entries"]:
        row = entry["new"]
        old = entry["old"]
        selected = calendar_rows(connection, row["trade_day"], row["trade_day"])[("BSE_EQ", row["trade_day"])]
        assert selected["spans"] == row["spans"] and selected["evidence_digest"] == row["evidence_digest"]
        assert selected["source_review"] == row["source_review"]
        assert q("""SELECT count(*) FROM gb_market.reviewed_session_versions
                    WHERE segment='BSE_EQ' AND trade_day=:d AND evidence_digest=:e""",
                 d=old["trade_day"],e=old["evidence_digest"]).scalar_one() == 1
        assert q("""SELECT count(*) FROM gb_market.reviewed_session_sources
                    WHERE segment='BSE_EQ' AND trade_day=:d AND evidence_digest=:e""",
                 d=old["trade_day"],e=old["evidence_digest"]).scalar_one() == 1
    assert apply_reviewed_bse_muhurat_correction(connection,
               confirmed_plan_digest=REVIEWED_PLAN_DIGEST)["state"] == "already_applied"
    assert generation() == after
    assert counts() == (tally[0], tally[1]+2, tally[2]+2)
    try:
        with connection.begin_nested():
            q("UPDATE gb_market.reviewed_session_versions SET status='closed'")
        raise AssertionError("historical versions mutable")
    except DBAPIError:
        pass
