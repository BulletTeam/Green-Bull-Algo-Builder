"""GB AI memory contract, with opt-in disposable PostgreSQL RLS checks."""
from datetime import date
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from uuid import uuid4

from alembic import command
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import DBAPIError

from gb_backend.ai.gb_ai_memory import AIMemory, MemoryError
from pg_migrate import config_for, migrate


class MemoryContract(unittest.TestCase):
    def setUp(self):
        self.owner = uuid4()
        self.db = Mock()
        self.store = AIMemory(self.db, self.owner)

    def test_writes_require_explicit_opt_in_before_sql(self):
        for value in (False, None, 1, "yes"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(MemoryError, "explicit_memory_opt_in"):
                    self.store.record_turn(uuid4(), uuid4(), question="hi", answer="hello",
                                           source="deterministic", remember=value)
                with self.assertRaisesRegex(MemoryError, "explicit_memory_opt_in"):
                    self.store.save_preference("language", "bn", remember=value)
                with self.assertRaisesRegex(MemoryError, "explicit_memory_opt_in"):
                    self.store.save_context(uuid4(), exchange="NSE", symbol="FIXTURE",
                                            as_of=date(2024, 1, 1), evidence_sha256="a"*64, remember=value)
        self.db.execute.assert_not_called()

    def test_scope_is_checked_before_each_public_read_or_delete(self):
        self.db.execute.return_value.scalar_one.side_effect = [None, str(uuid4()), ""]
        for step in (lambda: self.store.read_chat(uuid4()),
                     lambda: self.store.delete_context(uuid4()),
                     self.store.list_preferences):
            with self.assertRaisesRegex(MemoryError, "authenticated_owner_required"):
                step()
        self.assertEqual(self.db.execute.call_count, 3)
        self.assertTrue(all("current_setting" in str(c.args[0]) for c in self.db.execute.call_args_list))
        with self.assertRaisesRegex(MemoryError, "authenticated_owner_required"):
            AIMemory(self.db, str(self.owner))

    def test_validation_rejects_unbounded_and_credential_like_content(self):
        denied = ("password: fixture-only", "OTP=123456",
                  "access_token=synthetic", "-----BEGIN PRIVATE KEY-----",
                  "Authorization: Bearer synthetic-fixture")
        for value in denied:
            with self.subTest(value=value), self.assertRaisesRegex(MemoryError, "credential_like"):
                self.store.save_preference("topic", value, remember=True)
        for value in ("\x00", chr(0xD800), " " * 501, ""):
            with self.assertRaisesRegex(MemoryError, "invalid_memory_text"):
                self.store.save_preference("topic", value, remember=True)
        with self.assertRaisesRegex(MemoryError, "invalid_memory_source"):
            self.store.record_turn(uuid4(), uuid4(), question="hi", answer="hello",
                                   source="client_claim", remember=True)
        with self.assertRaisesRegex(MemoryError, "invalid_research_context"):
            self.store.save_context(uuid4(), exchange="NSE", symbol="FIXTURE",
                                    as_of=date(2024, 3, 4), evidence_sha256="typo", remember=True)
        for limit in (True, 0, 51):
            with self.assertRaisesRegex(MemoryError, "invalid_memory_limit"):
                self.store.read_chat(uuid4(), limit=limit)
        with self.assertRaisesRegex(MemoryError, "invalid_memory_cursor"):
            self.store.read_chat(uuid4(), before={"created_at": "2025-03-01T08:00:00", "turn_id": str(uuid4())})
        self.db.execute.assert_not_called()

    def test_expected_migration_chain_and_least_privilege(self):
        output = StringIO()
        command.upgrade(config_for("core", output=output), "core_089:core_077", sql=True)
        sql = output.getvalue()
        self.assertIn("SET version_num='core_077' WHERE alembic_version.version_num = 'core_089'", sql)
        for name in ("ai_chat_turns", "ai_preferences", "ai_research_contexts"):
            table = "gb_private." + name
            self.assertIn("CREATE TABLE " + table, sql)
            self.assertIn("ALTER TABLE " + table + " FORCE ROW LEVEL SECURITY", sql)
            self.assertIn("REVOKE ALL ON " + table + " FROM PUBLIC,gb_identity_runtime,gb_account_admin", sql)
            self.assertIn("GRANT SELECT,INSERT,DELETE ON " + table + " TO gb_core_runtime", sql)
        self.assertIn("ON DELETE SET NULL (context_id)", sql)
        self.assertNotIn("GRANT UPDATE ON gb_private.ai_chat_turns", sql)


@unittest.skipUnless(os.environ.get("GB_AI_MEMORY_TEST_POSTGRES") == "yes",
                     "real RLS test requires a fresh disposable PostgreSQL cluster")
class MemoryPostgres(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("GB_PG_DISPOSABLE") != "yes":
            raise RuntimeError("Disposable PostgreSQL cluster required")
        import psycopg
        from pg_provision import provision, credentials
        from pg_runtime import RuntimePool
        from credential_vault import LocalVault

        port = int(os.environ["GB_PG_PORT"])
        password = os.environ["GB_PG_FIXTURE_PASSWORD"]
        url = dict(username="gb_admin", password=password, host="127.0.0.1", port=port)
        with psycopg.connect(dbname="postgres", user="gb_admin", password=password,
                             host="127.0.0.1", port=port, autocommit=True) as c:
            for database in ("gb_core", "gb_market"):
                c.execute("CREATE DATABASE " + database)
        cls.core = create_engine(URL.create("postgresql+psycopg", database="gb_core", **url), hide_parameters=True)
        market = create_engine(URL.create("postgresql+psycopg", database="gb_market", **url), hide_parameters=True)
        cls.addClassCleanup(cls.core.dispose)
        cls.addClassCleanup(market.dispose)
        cls.a, cls.b = uuid4(), uuid4()
        with cls.core.begin() as c:
            command.upgrade(config_for("core", c), "core_089")
            # Owner accounts and a legacy private note must survive the add-only upgrade.
            for i, owner in enumerate((cls.a, cls.b)):
                c.execute(text("""INSERT INTO gb_identity.users
                    (uid,username,password_hash,password_salt,password_iterations,role)
                    VALUES(:id,:name,:hash,:salt,600000,'researcher')"""),
                    dict(id=owner, name=f"memory_fixture_{i}", hash=bytes(32), salt=bytes(32)))
            c.execute(text("""INSERT INTO gb_private.ai_memory(owner_id,memory_id,kind,payload)
                   VALUES(:id,:mem,'note','{"text":"untouched legacy note"}'::jsonb)"""),
                      dict(id=cls.a, mem=uuid4()))
        with cls.core.begin() as c:
            from pg_migrate import HEADS
            assert migrate(c, "core") == HEADS["core"]
            assert c.execute(text("SELECT payload->>'text' FROM gb_private.ai_memory")).scalar_one() == "untouched legacy note"
        with market.begin() as c:
            migrate(c, "market")
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        vault = Path(tmp.name) / "private"
        provision(vault, password, port)
        passwords = credentials(LocalVault(vault), port)
        cls.pools = {role: RuntimePool(role, passwords[role], port=port, pool_size=1)
                     for role in ("workspace", "account", "identity")}
        for pool in cls.pools.values():
            cls.addClassCleanup(pool.dispose)

    def test_two_owners_roundtrip_retries_pagination_and_delete(self):
        pool = self.pools["workspace"]
        chat, first, second, context = uuid4(), uuid4(), uuid4(), uuid4()
        stamp = dict(exchange="NSE", symbol="FIXTURE", as_of=date(2025, 1, 1),
                     evidence_sha256="a"*64, remember=True)
        turn = dict(question="পরের গবেষণা", answer="শুধু যাচাই করা তথ্য",
                    source="deterministic", context_id=context, remember=True)
        with pool.workspace(self.a) as c:
            a = AIMemory(c, self.a)
            self.assertTrue(a.save_context(context, **stamp)["created"])
            self.assertFalse(a.save_context(context, **stamp)["created"])
            with self.assertRaisesRegex(MemoryError, "memory_conflict"):
                a.save_context(context, **{**stamp, "symbol": "OTHER"})
            self.assertTrue(a.record_turn(chat, first, **turn)["created"])
            self.assertFalse(a.record_turn(chat, first, **turn)["created"])
            with self.assertRaisesRegex(MemoryError, "memory_conflict"):
                a.record_turn(chat, first, **{**turn, "answer": "replacement"})
            a.record_turn(chat, second, **{**turn, "question": "Second turn"})
            a.save_preference("language", "bn", remember=True)
            a.save_preference("language", "bn-en", remember=True)
            self.assertEqual(a.list_preferences()[0]["value"], "bn-en")
        with pool.workspace(self.b) as c:
            b = AIMemory(c, self.b)
            self.assertEqual(b.read_chat(chat)["items"], [])
            self.assertEqual(b.list_contexts(), [])
            self.assertEqual(b.list_preferences(), [])
            self.assertFalse(b.delete_context(context))
            self.assertEqual(b.delete_chat(chat), 0)
            self.assertFalse(b.delete_preference("language"))
            self.assertEqual(c.execute(text("SELECT count(*) FROM gb_private.ai_chat_turns")).scalar_one(), 0)
            with self.assertRaisesRegex(MemoryError, "research_context_unavailable"):
                b.record_turn(chat, first, **turn)
            with self.assertRaisesRegex(MemoryError, "authenticated_owner_required"):
                AIMemory(c, self.a).read_chat(chat)
            b.save_preference("language", "en", remember=True)
        # A fixture-only admin tie so the UUID secondary key is exercised.
        with self.core.begin() as c:
            c.execute(text("""UPDATE gb_private.ai_chat_turns
                SET created_at='2025-01-01T00:00:00Z' WHERE owner_id=:owner AND chat_id=:chat"""),
                      {"owner": self.a, "chat": chat})
        with pool.workspace(self.a) as c:
            a = AIMemory(c, self.a)
            first_page = a.read_chat(chat, limit=1)
            second_page = a.read_chat(chat, limit=1, before=first_page["next"])
            self.assertEqual([row["turn_id"] for row in first_page["items"] + second_page["items"]],
                             sorted([str(first), str(second)], reverse=True))
            self.assertIsNone(second_page["next"])
            self.assertTrue(a.delete_context(context))
            self.assertTrue(all(row["context_id"] is None for row in a.read_chat(chat)["items"]))
            self.assertTrue(a.delete_preference("language"))
            self.assertEqual(a.delete_chat(chat), 2)
            self.assertEqual(a.read_chat(chat)["items"], [])
        with pool.workspace(self.b) as c:
            self.assertEqual(AIMemory(c, self.b).list_preferences()[0]["value"], "en")
        with self.core.connect() as c:
            self.assertEqual(c.execute(text("SELECT count(*) FROM gb_private.ai_chat_turns")).scalar_one(), 0)

    def test_database_blocks_foreign_writes_and_nonworkspace_roles(self):
        pool = self.pools["workspace"]
        context = uuid4()
        with pool.workspace(self.b) as c:
            AIMemory(c, self.b).save_context(context, exchange="NSE", symbol="FIXTURE",
                as_of=date(2024, 1, 2), evidence_sha256="b"*64, remember=True)
        with pool.workspace(self.a) as c:
            name = c.execute(text("SELECT current_user")).scalar_one()
            self.assertEqual(name, "gb_workspace_login")
            with self.assertRaises(DBAPIError), c.begin_nested():
                c.execute(text("""INSERT INTO gb_private.ai_preferences(owner_id,preference_key,value)
                                  VALUES(:owner,'foreign_write','no')"""), {"owner": self.b})
            with self.assertRaises(DBAPIError) as err, c.begin_nested():
                c.execute(text("""INSERT INTO gb_private.ai_chat_turns
                  (owner_id,chat_id,turn_id,question,answer,source,context_id)
                  VALUES(:owner,:chat,:turn,'question','answer','deterministic',:ctx)"""),
                          {"owner": self.a, "chat": uuid4(), "turn": uuid4(), "ctx": context})
            self.assertEqual(err.exception.orig.sqlstate, "23503")
            with self.assertRaises(DBAPIError), c.begin_nested():
                c.execute(text("UPDATE gb_private.ai_chat_turns SET answer='replace'"))
        for service in ("identity", "account"):
            for table in ("ai_chat_turns", "ai_research_contexts", "ai_preferences"):
                with self.subTest(service=service, table=table), self.pools[service].transaction() as c:
                    with self.assertRaises(DBAPIError), c.begin_nested():
                        c.execute(text(f"SELECT * FROM gb_private.{table}"))
        # Reset after the previous commit and reject a missing owner even on the same pool.
        with pool._transaction() as c:
            self.assertEqual(c.execute(text("SELECT count(*) FROM gb_private.ai_preferences")).scalar_one(), 0)
            with self.assertRaisesRegex(MemoryError, "authenticated_owner_required"):
                AIMemory(c, self.a).list_preferences()
        with pool.workspace(self.b) as c:
            self.assertTrue(AIMemory(c, self.b).delete_context(context))


if __name__ == "__main__":
    unittest.main()
