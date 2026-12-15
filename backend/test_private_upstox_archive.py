"""Offline minute evidence; disposable PostgreSQL ACL fixture also used in CI."""
from contextlib import nullcontext
from datetime import date, datetime, timezone
from unittest import TestCase
from unittest.mock import Mock
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from gb_backend.database import private_upstox_archive as archive
from gb_backend.database.derivative_plans import epoch_bounds

DAY = "2025-10-10"
D = date.fromisoformat(DAY)
TODAY = date(2025, 11, 1)
SLOT = epoch_bounds(D, D)[0] + 555 * 60
WITNESS = "1" * 64


def batch(close=10):
    return archive.minute_batch("BN", DAY, WITNESS, ((555, 556),),
                                [(SLOT, 10, 12, 8, close, 0, None)], today=TODAY)


class PrivateArchiveTests(TestCase):
    def test_minute_proof_rejects_non_session_and_bad_candle(self):
        for ts, close in ((SLOT - 60, 10), (SLOT + 1, 10), (SLOT, 15)):
            with self.assertRaises(ValueError):
                archive.minute_batch("BN", DAY, WITNESS, ((555, 556),),
                                     [(ts, 10, 12, 8, close, 0, None)], today=TODAY)
        self.assertEqual(batch()["rows"][0][-2:], [0, None])

    def test_stale_binding_does_not_write_or_publish_status(self):
        o, a = uuid4(), uuid4()
        conn = Mock()
        pool = Mock(service="workspace")
        pool.workspace.return_value = nullcontext(conn)
        now = datetime.now(timezone.utc)
        conn.execute.return_value.one_or_none.return_value = (2, now)
        self.assertEqual(archive.publish(pool, o, a, (1, now), batch(), today=TODAY), "account_unavailable")
        self.assertEqual(archive.report_failure(pool, o, a, (1, now), "upstox_token_expired"), "account_unavailable")
        self.assertEqual(conn.execute.call_count, 2)
        with self.assertRaises(ValueError):
            archive.publish(Mock(service="ingest"), o, a, (1, now), batch(), today=TODAY)

    def test_migration_sql_uses_owner_rls_without_public_or_update_for_bars(self):
        from io import StringIO
        from alembic import command
        from pg_migrate import config_for
        output = StringIO()
        command.upgrade(config_for("core", output=output), "core_098:core_099", sql=True)
        sql = output.getvalue()
        self.assertIn("FORCE ROW LEVEL SECURITY", sql)
        self.assertIn("REVOKE ALL ON gb_private.upstox_minute_batches FROM PUBLIC", sql)
        self.assertIn("GRANT SELECT,INSERT ON gb_private.upstox_minute_batches TO gb_core_runtime", sql)
        self.assertNotIn("GRANT UPDATE ON gb_private.upstox_minute_batches", sql)


def exercise_private_upstox_archive(pools, owner, stranger):
    """Use actual role-scoped transactions, never broker or real network calls."""
    account = uuid4()
    with pools["account"].transaction() as c:
        c.execute(text("SELECT gb_private.register_verified_broker(:u,:a,'upstox','FIXTUREPRIVATEUPX',:v)"),
                  dict(u=owner, a=account, v=bytes(64)))
    w = pools["workspace"]
    with w.workspace(owner) as c:
        c.execute(text("""INSERT INTO gb_private.routing_preferences(owner_id,data_mode,data_account_id,execution_account_id)
            VALUES(:u,'own',:a,:a)"""), dict(u=owner, a=account))
        binding = archive.selected_account(c, owner, account)
    assert binding is not None
    assert archive.publish(w, owner, account, binding, batch(), today=TODAY) == "stored"
    assert archive.publish(w, owner, account, binding, batch(), today=TODAY) == "already_stored"
    assert archive.publish(w, owner, account, binding, batch(close=9), today=TODAY) == "archive_conflict"
    assert archive.read_batch(w, owner, account, "BN", DAY, "spot", "BN", WITNESS, today=TODAY) == batch()
    assert archive.read_batch(w, owner, account, "BN", DAY, "spot", "BN", "2"*64, today=TODAY) is None
    assert archive.report_failure(w, owner, account, binding, "upstox_token_expired") == "upstox_token_expired"
    status = archive.status(w, owner, account)
    assert status["state"] == "upstox_token_expired" and status["last_success_at"]
    assert status["coverage_verified"] is False
    assert archive.read_batch(w, stranger, account, "BN", DAY, "spot", "BN", WITNESS, today=TODAY) is None
    with w.workspace(stranger) as c:
        for name in ("upstox_minute_batches", "upstox_intake_status"):
            assert c.execute(text(f"SELECT count(*) FROM gb_private.{name}")).scalar_one() == 0
    try:
        with w.workspace(owner) as c:
            c.execute(text("UPDATE gb_private.upstox_minute_batches SET payload=payload"))
    except DBAPIError:
        pass
    else:
        raise AssertionError("private candle update accepted")
    from test_private_history_evidence import exercise_private_history_evidence_postgres
    exercise_private_history_evidence_postgres(pools,owner,account,stranger,binding)
    # Drop the route for the later fixture phases; account and immutable candles remain.
    with w.workspace(owner) as c:
        c.execute(text("""UPDATE gb_private.routing_preferences SET data_mode='central_groww',data_account_id=NULL,
            revision=revision+1 WHERE owner_id=:u"""), dict(u=owner))
    assert archive.status(w, owner, account)["state"] == "account_unavailable"
