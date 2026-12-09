import io
import runpy
import unittest
from unittest.mock import Mock, patch, call
from uuid import uuid4
from sqlalchemy.exc import DisconnectionError
from pg_runtime import RuntimePool, SERVICES

from alembic import command
from alembic.script import ScriptDirectory
from pg_migrate import config_for, migrate, ROOT, HEADS


class Tests(unittest.TestCase):
    def test_revision_heads(self):
        for name in ('core', 'market'):
            self.assertEqual(ScriptDirectory.from_config(config_for(name)).get_current_head(), HEADS[name])

    def test_offline_sql(self):
        for name in ('core', 'market'):
            with self.subTest(name=name):
                output = io.StringIO()
                command.upgrade(config_for(name, output=output), 'head', sql=True)
                sql = output.getvalue()
                ddl = runpy.run_path(str(ROOT/name/'versions'/'001_initial.py'))['DDL']
                for statement in ddl.split(';'):
                    if statement.strip():
                        self.assertIn(statement.strip()+';', sql)
                self.assertIn('BEGIN;', sql)
                self.assertIn('COMMIT;', sql)
                self.assertIn("VALUES ('"+name+"_001')", sql)

    def test_runtime_schema_acl_migrations(self):
        self.assertEqual(HEADS, {'core': 'core_089', 'market': 'market_013'})
        roles = {'core': 'gb_identity_runtime,gb_core_runtime,gb_account_admin',
                 'market': 'gb_market_ingest,gb_market_reader'}
        for name in roles:
            with self.subTest(name=name):
                output = io.StringIO()
                command.upgrade(config_for(name, output=output), 'head', sql=True)
                sql = output.getvalue()
                self.assertIn('REVOKE ALL ON public.alembic_version FROM PUBLIC,' + roles[name], sql)
                self.assertIn('GRANT SELECT ON public.alembic_version TO ' + roles[name], sql)
                self.assertNotIn('GRANT ALL ON public.alembic_version', sql)
                if name == 'market':
                    self.assertIn("CHECK(source IN ('legacy_gb_spot','upstox_spot'))", sql)
                    self.assertIn('CREATE TABLE gb_market.reviewed_session_sources',sql)
                    self.assertIn('REFERENCES gb_market.reviewed_session_days(segment,trade_day,source_url,evidence_digest)',sql)
                    self.assertIn('CHECK(valid_from<=trade_day AND trade_day<=valid_through)',sql)
                    self.assertIn('GRANT SELECT,INSERT ON gb_market.reviewed_session_sources TO gb_market_ingest',sql)
                    self.assertIn('GRANT SELECT ON gb_market.reviewed_session_sources TO gb_market_reader',sql)
                    self.assertIn('CREATE TABLE gb_market.daily_price_basis', sql)
                    self.assertIn('REFERENCES gb_market.daily_observations', sql)
                    self.assertIn("CHECK(basis='auto_adjust_false')", sql)
                    self.assertIn('CHECK(published_day IS NULL OR published_day>=period) NOT VALID', sql)
                    self.assertIn('GRANT SELECT,INSERT ON gb_market.daily_price_basis TO gb_market_ingest', sql)
                    self.assertIn('GRANT SELECT ON gb_market.daily_price_basis TO gb_market_reader', sql)
                    self.assertNotIn('UPDATE gb_market.daily_observations SET', sql)
                    for table in ('instrument_symbol_history','instrument_listing_intervals','instrument_exchange_metadata'):
                        self.assertIn('CREATE TABLE gb_market.'+table, sql)
                        self.assertIn('GRANT SELECT,INSERT ON gb_market.'+table+' TO gb_market_ingest', sql)
                        self.assertIn('GRANT SELECT ON gb_market.'+table+' TO gb_market_reader', sql)
                        self.assertNotIn('GRANT UPDATE ON gb_market.'+table, sql)
                        self.assertNotIn('GRANT DELETE ON gb_market.'+table, sql)
                    self.assertIn('CREATE TRIGGER close_symbol_once', sql)
                    self.assertIn('CREATE TRIGGER close_listing_once', sql)
                    self.assertIn('CHECK((absent_from IS NULL)=(evidence_digest_to IS NULL))', sql)
                    self.assertIn('GRANT UPDATE(valid_to) ON gb_market.instrument_symbol_history TO gb_market_ingest', sql)
                    self.assertIn('GRANT UPDATE(absent_from,evidence_digest_to) ON gb_market.instrument_listing_intervals TO gb_market_ingest', sql)
                else:
                    self.assertIn('CREATE TABLE gb_private.lab_attachments',sql)
                    self.assertIn("CHECK(category IN ('app_history','paper_history','app_auxiliary','paper_auxiliary','alerts_history'))",sql)
                    self.assertIn("DROP CONSTRAINT legacy_history_category_check",sql)
                    self.assertIn("CHECK(char_length(filename)>=1 AND char_length(filename)<=120",sql)
                    self.assertNotIn("CHECK(char_length(filename) BETWEEN 1 AND 120",sql)
                    self.assertIn('FOREIGN KEY(owner_id,project_id) REFERENCES gb_private.lab_projects(owner_id,project_id)',sql)
                    self.assertIn('FOREIGN KEY(default_layout_owner) REFERENCES gb_private.lab_layout(owner_id)',sql)
                    self.assertIn("encode(sha256(content),'hex')",sql)
                    self.assertIn('GRANT SELECT,INSERT,DELETE ON gb_private.lab_attachments TO gb_core_runtime',sql)
                    self.assertIn('ALTER TABLE gb_private.lab_attachments FORCE ROW LEVEL SECURITY',sql)
                    self.assertNotIn('GRANT UPDATE ON gb_private.lab_attachments',sql)
                    self.assertIn('legacy_import_owner_reconciliation', sql)
                    self.assertIn('FORCE ROW LEVEL SECURITY', sql)
                latest = next((ROOT / name / 'versions').glob(HEADS[name].split('_')[1] + '_*.py'))
                with self.assertRaisesRegex(RuntimeError, 'Destructive downgrade disabled'):
                    runpy.run_path(str(latest))['downgrade']()

    def test_live_minute_schema_and_recovery_evidence(self):
        output = io.StringIO()
        command.upgrade(config_for('market', output=output), 'head', sql=True)
        sql = output.getvalue()
        for table in ('minute_instrument_terms','minute_source_mapping','minute_observations',
                      'minute_gap_queue','minute_gap_attempts'):
            self.assertIn('CREATE TABLE gb_market.'+table, sql)
            self.assertIn('REVOKE ALL ON gb_market.'+table+' FROM PUBLIC', sql)
            self.assertIn('GRANT SELECT,INSERT ON gb_market.'+table+' TO gb_market_ingest', sql)
            self.assertIn('GRANT SELECT ON gb_market.'+table+' TO gb_market_reader', sql)
            self.assertNotIn('GRANT DELETE ON gb_market.'+table, sql)
        self.assertIn('REFERENCES gb_market.minute_observations(instrument_id,minute_start,provider,source_digest,finality)', sql)
        self.assertIn("CHECK(resolved_finality='provider_final')", sql)
        self.assertIn('CHECK(observed_at>=minute_start+interval', sql)
        self.assertIn('Minute outside reviewed open session', sql)
        self.assertIn('Minute after contract expiry', sql)
        self.assertIn('CREATE INDEX minute_gap_expired_lease', sql)
        self.assertNotIn('GRANT UPDATE ON gb_market.minute_observations', sql)
        self.assertIn('NULLS NOT DISTINCT WHERE', sql)

    def test_migration_serializes_and_checks_revision(self):
        conn = Mock()
        conn.exec_driver_sql.return_value.scalar_one.return_value = 'gb_core'
        with patch('pg_migrate.command.upgrade') as upgrade, patch('pg_migrate.MigrationContext.configure') as config:
            config.return_value.get_current_revision.return_value = HEADS['core']
            self.assertEqual(migrate(conn, 'core'), HEADS['core'])
            self.assertEqual(conn.exec_driver_sql.call_args_list, [
                call('SELECT current_database()'), call("SET LOCAL statement_timeout='30s'"),
                call("SET LOCAL lock_timeout='5s'"), call('SET LOCAL search_path=public'),
                call('SELECT pg_advisory_xact_lock(573418681)')])
            upgrade.assert_called_once()
            config.return_value.get_current_revision.return_value = 'core_035'
            with self.assertRaisesRegex(RuntimeError, 'Unexpected schema revision'):
                migrate(conn, 'core')

    def test_runtime_checkout_rejects_schema_and_scope_drift(self):
        # Capture the actual SQLAlchemy checkout listener; no substitute implementation.
        for service, (db, login, group) in SERVICES.items():
            with self.subTest(service=service):
                listeners = []
                def listen(engine, name):
                    self.assertEqual(name, 'checkout')
                    def decorator(fn):
                        listeners.append(fn)
                        return fn
                    return decorator
                with patch('gb_backend.database.pg_runtime.create_engine'), patch('gb_backend.database.pg_runtime.event.listens_for', side_effect=listen):
                    RuntimePool(service, 'fixture')
                checkout, = listeners
                rev = HEADS['core' if db == 'gb_core' else 'market']
                membership = [(group, False, False, False, False, False, False)]
                identity = (db, login, login, None, True, True, False, False, False, False, False)
                def connection(row=identity, roles=membership, revision=rev):
                    from unittest.mock import MagicMock
                    conn = MagicMock()
                    cur = conn.cursor.return_value.__enter__.return_value
                    cur.fetchone.return_value = row
                    cur.fetchall.side_effect = [roles, [(revision,)]]
                    return conn, cur
                conn, cur = connection()
                checkout(conn, None, None)
                conn.rollback.assert_called_once()
                self.assertIn(call('SELECT version_num FROM public.alembic_version'), cur.execute.call_args_list)
                for kwargs in ({'revision': 'wrong'}, {'row': identity[:3] + ('leaked',) + identity[4:]}, {'roles': []}):
                    conn, _ = connection(**kwargs)
                    with self.assertRaises(DisconnectionError):
                        checkout(conn, None, None)
                    conn.rollback.assert_called_once()

    def test_runtime_pool_bounds_and_scope(self):
        with patch('gb_backend.database.pg_runtime.create_engine') as engine, patch('gb_backend.database.pg_runtime.event.listens_for'):
            for kwargs in ({'pool_size': True}, {'pool_size': 5}, {'port': 5433.0}, {'port': 0}):
                with self.assertRaises(ValueError):
                    RuntimePool('reader', 'fixture', **kwargs)
            engine.assert_not_called()
            with self.assertRaises(ValueError):
                RuntimePool('unknown', 'fixture')
            with self.assertRaises(ValueError):
                RuntimePool('reader', '')
            workspace = RuntimePool('workspace', 'fixture')
            reader = RuntimePool('reader', 'fixture')
            with self.assertRaises(ValueError):
                workspace.transaction()
            with self.assertRaises(ValueError):
                workspace.workspace('not-trusted-uuid')
            with self.assertRaises(ValueError):
                reader.workspace(uuid4())

    def test_runtime_readiness_checks_real_checkout_and_rejects_missing_connector(self):
        from gb_backend.database.pg_identity import PgIdentity
        from unittest.mock import MagicMock
        with patch('gb_backend.database.pg_runtime.create_engine') as engine, patch('gb_backend.database.pg_runtime.event.listens_for'):
            pool=RuntimePool('reader','fixture')
            conn=engine.return_value.connect.return_value.__enter__.return_value
            conn.exec_driver_sql.return_value.scalar_one.return_value=1
            self.assertTrue(pool.check_ready())
            conn.exec_driver_sql.assert_called_once_with("SELECT 1")
            conn.exec_driver_sql.return_value.scalar_one.return_value=0
            with self.assertRaises(RuntimeError):pool.check_ready()
        fake=MagicMock()
        fake.identity.service='identity';fake.workspaces.service='workspace'
        fake.accounts.service='account';fake.market_reader.service='reader'
        self.assertTrue(PgIdentity.check_database_ready(fake))
        for p in (fake.identity,fake.workspaces,fake.accounts,fake.market_reader):
            p.check_ready.assert_called_once()
        fake.market_reader=None
        with self.assertRaisesRegex(RuntimeError,"reader"):
            PgIdentity.check_database_ready(fake)

    def test_wrong_target(self):
        conn = Mock()
        conn.exec_driver_sql.return_value.scalar_one.return_value = 'postgres'
        with self.assertRaisesRegex(RuntimeError, 'Wrong target'):
            migrate(conn, 'core')
        self.assertEqual(conn.exec_driver_sql.call_count, 1)

    def test_unknown_target(self):
        with self.assertRaises(ValueError):
            config_for('other')

    def test_downgrade_disabled(self):
        for name in ('core', 'market'):
            with self.assertRaisesRegex(RuntimeError, 'Destructive downgrade disabled'):
                runpy.run_path(str(ROOT/name/'versions'/'001_initial.py'))['downgrade']()


if __name__ == '__main__':
    unittest.main()
