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

    def test_closure_head_preserves_both_existing_core_upgrade_paths(self):
        revisions=ScriptDirectory.from_config(config_for('core'))
        merged=revisions.get_revision('core_093')
        self.assertEqual(set(merged.down_revision), {'core_091','core_092'})
        self.assertEqual(revisions.get_revision('core_091').down_revision,'core_068')
        self.assertEqual(revisions.get_revision('core_092').down_revision,'core_088')
        self.assertEqual(set(revisions.get_revision('core_096').down_revision), {'core_093','core_095'})
        self.assertEqual(set(revisions.get_revision('core_086').down_revision), {'core_096','core_077'})
        self.assertEqual(revisions.get_revision('core_077').down_revision,'core_089')
        self.assertEqual(revisions.get_revision('core_094').down_revision,'core_092')
        self.assertEqual(set(revisions.get_revision('core_090').down_revision), {'core_086','core_094'})
        self.assertEqual(revisions.get_revision('core_085').down_revision,'core_096')
        self.assertEqual(set(revisions.get_revision('core_084').down_revision), {'core_085','core_090'})
        self.assertEqual(revisions.get_revision('core_083').down_revision,'core_090')
        self.assertEqual(set(revisions.get_revision('core_082').down_revision), {'core_083','core_084'})
        self.assertEqual(revisions.get_revision('core_069').down_revision, 'core_082')
        self.assertEqual(revisions.get_revision('core_097').down_revision, 'core_069')
        self.assertEqual(revisions.get_revision('core_098').down_revision, 'core_097')
        self.assertEqual(revisions.get_revision('core_099').down_revision, 'core_098')
        self.assertEqual(revisions.get_revision('core_100').down_revision, 'core_099')
        self.assertEqual(revisions.get_revision('core_101').down_revision, 'core_100')
        self.assertEqual(revisions.get_revision('core_102').down_revision, 'core_101')
        self.assertEqual(revisions.get_revision('core_103').down_revision, 'core_102')
        self.assertEqual(revisions.get_revision('core_104').down_revision, 'core_103')
        self.assertEqual(revisions.get_revision('core_105').down_revision, 'core_104')
        self.assertEqual(revisions.get_revision('core_106').down_revision, 'core_105')
        self.assertEqual(revisions.get_revision('core_107').down_revision, 'core_106')
        self.assertEqual(revisions.get_revision('core_108').down_revision, 'core_107')
        self.assertEqual(revisions.get_revision('core_109').down_revision, 'core_108')
        self.assertEqual(revisions.get_revision('core_110').down_revision, 'core_109')
        self.assertEqual(revisions.get_revision('core_111').down_revision, 'core_110')
        self.assertEqual(revisions.get_revision('core_112').down_revision, 'core_111')
        self.assertEqual(revisions.get_revision('core_113').down_revision, 'core_112')
        self.assertEqual(revisions.get_revision('core_114').down_revision, 'core_113')
        self.assertEqual(revisions.get_revision('core_115').down_revision, 'core_114')
        self.assertEqual(revisions.get_revision('core_116').down_revision, 'core_115')
        self.assertEqual(revisions.get_revision('core_117').down_revision, 'core_116')
        self.assertEqual(len(revisions.get_heads()),1)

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
        self.assertEqual(HEADS, {'core': 'core_117', 'market': 'market_015'})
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
                    self.assertIn('CREATE TABLE gb_private.broker_slots',sql)
                    self.assertIn("CONSTRAINT broker_slots_known",sql)
                    self.assertIn("(5,NULL,'Reserved 1',true),(6,NULL,'Reserved 2',true)",sql)
                    self.assertIn("GRANT SELECT ON gb_private.broker_slots TO gb_core_runtime,gb_account_admin",sql)
                    self.assertNotIn("GRANT INSERT ON gb_private.broker_slots",sql)
                    self.assertIn("REVOKE ALL ON FUNCTION gb_private.register_verified_broker(uuid,uuid,text,text,bytea) FROM PUBLIC",sql)
                    self.assertIn("GRANT EXECUTE ON FUNCTION gb_private.register_verified_broker(uuid,uuid,text,text,bytea) TO gb_account_admin",sql)
                    self.assertNotIn("GRANT EXECUTE ON FUNCTION gb_private.register_verified_broker(uuid,uuid,text,text,bytea) TO gb_core_runtime",sql)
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

    def test_market_014_source_generation_contract(self):
        output=io.StringIO()
        command.upgrade(config_for('market',output=output),'market_013:market_014',sql=True)
        sql=output.getvalue()
        self.assertIn('CREATE TABLE gb_market.backtest_source_generations',sql)
        self.assertIn('GRANT SELECT ON gb_market.backtest_source_generations TO gb_market_reader',sql)
        self.assertNotIn('GRANT INSERT ON gb_market.backtest_source_generations',sql)
        self.assertNotIn('GRANT UPDATE ON gb_market.backtest_source_generations',sql)
        self.assertNotIn('GRANT DELETE ON gb_market.backtest_source_generations',sql)
        self.assertEqual(sql.count('CREATE TRIGGER gb_bt_source_'),37)
        self.assertEqual(sql.count('ENABLE ALWAYS TRIGGER gb_bt_source_'),37)
        self.assertIn('REFERENCING OLD TABLE AS bt_old NEW TABLE AS bt_new',sql)
        self.assertIn('BEFORE TRUNCATE',sql)
        self.assertIn('pg_advisory_xact_lock(573418684)',sql)
        self.assertIn('SELECT * FROM bt_old EXCEPT SELECT * FROM bt_new',sql)
        self.assertIn('Unsupported Backtest source relation topology',sql)
        self.assertEqual(ScriptDirectory.from_config(config_for('market')).get_revision('market_014').down_revision,'market_013')

    def test_chart_drawing_revision_migration_is_owner_append_only(self):
        output=io.StringIO()
        command.upgrade(config_for('core',output=output),'core_106:core_107',sql=True)
        sql=output.getvalue()
        table='gb_private.chart_drawing_revisions'
        self.assertIn('CREATE TABLE '+table,sql)
        self.assertIn('GRANT SELECT,INSERT ON '+table+' TO gb_core_runtime',sql)
        self.assertIn('ALTER TABLE '+table+' FORCE ROW LEVEL SECURITY',sql)
        self.assertIn('WITH CHECK(owner_id=',sql)
        self.assertNotIn('GRANT UPDATE ON '+table,sql)
        self.assertNotIn('GRANT DELETE ON '+table,sql)
        self.assertNotIn('INSERT INTO '+table,sql)
        self.assertIn("SET version_num='core_107'",sql)

    def test_paged_backtest_migration_preserves_legacy_and_staging_guards(self):
        output=io.StringIO()
        command.upgrade(config_for('core',output=output),'core_107:core_108',sql=True)
        sql=output.getvalue()
        for name in ('backtest_paged_attempts','backtest_paged_pages','backtest_paged_freezes'):
            table='gb_private.'+name
            self.assertIn('CREATE TABLE '+table,sql)
            self.assertIn('GRANT SELECT,INSERT ON '+table+' TO gb_core_runtime',sql)
            self.assertIn('ALTER TABLE '+table+' FORCE ROW LEVEL SECURITY',sql)
            self.assertIn('REVOKE ALL ON '+table+' FROM PUBLIC',sql)
            self.assertNotIn('GRANT UPDATE ON '+table,sql)
            self.assertNotIn('GRANT DELETE ON '+table,sql)
        self.assertIn("ADD COLUMN storage_format text NOT NULL DEFAULT 'legacy_v1'",sql)
        self.assertIn("storage_format='paged_v1' AND attempt_id IS NOT NULL AND octet_length(charts)=0",sql)
        self.assertIn('CREATE TRIGGER bpp_guard_append',sql)
        self.assertIn('CREATE TRIGGER bpf_guard_freeze',sql)
        self.assertIn('CREATE TRIGGER cbr_paged_guard_publish',sql)
        self.assertIn("encode(sha256(payload),'hex')=compressed_sha256",sql)
        self.assertIn("current_setting('transaction_isolation') <> 'read committed'",sql)
        self.assertNotIn('DROP TABLE',sql)
        self.assertNotIn('UPDATE gb_private.completed_backtest_reports',sql)
        self.assertIn("SET version_num='core_108'",sql)

    def test_model_snapshot_migration_is_private_quota_fenced_and_append_only(self):
        output=io.StringIO()
        command.upgrade(config_for('core',output=output),'core_108:core_109',sql=True)
        sql=output.getvalue()
        for name in ('model_snapshot_attempts','model_snapshot_frames','model_snapshot_frozen','model_snapshot_seals'):
            table='gb_private.'+name
            self.assertIn('CREATE TABLE '+table,sql)
            self.assertIn('GRANT SELECT,INSERT ON '+table+' TO gb_core_runtime',sql)
            self.assertIn('ALTER TABLE '+table+' FORCE ROW LEVEL SECURITY',sql)
            self.assertNotIn('GRANT UPDATE ON '+table,sql)
            self.assertNotIn('GRANT DELETE ON '+table,sql)
        self.assertIn('VALUES(true,0,0,0,0,0,0)',sql)
        self.assertIn("current_setting('gb.model_snapshot_attempt_id',true)",sql)
        self.assertIn("encode(sha256(payload),'hex')=packed_sha256",sql)
        self.assertIn("encode(sha256(manifest),'hex')=manifest_sha256",sql)
        self.assertIn('CREATE TRIGGER append_model_snapshot_frame',sql)
        self.assertIn('CREATE TRIGGER freeze_model_snapshot',sql)
        self.assertIn('SECURITY DEFINER SET search_path=pg_catalog',sql)
        self.assertNotIn('DROP TABLE',sql)
        self.assertIn("SET version_num='core_109'",sql)

    def test_paged_backtest_quota_migration_default_disabled_and_no_deletion(self):
        output=io.StringIO()
        command.upgrade(config_for('core',output=output),'core_109:core_110',sql=True)
        sql=output.getvalue()
        for table in ('backtest_paged_quota','backtest_paged_owner_usage','backtest_paged_attempt_usage'):
            self.assertIn('CREATE TABLE gb_private.'+table,sql)
            self.assertNotIn('GRANT SELECT ON gb_private.'+table,sql)
            self.assertNotIn('GRANT UPDATE ON gb_private.'+table,sql)
        self.assertIn('INSERT INTO gb_private.backtest_paged_quota VALUES(true,0,0,0,0,0,0,0,0)',sql)
        self.assertIn('SET LOCAL row_security=off',sql)
        self.assertIn('c.relacl IS NULL',sql)
        self.assertIn('actual AS MATERIALIZED',sql)
        self.assertIn('CHECK(pending OR reserved_bytes=charged_bytes)',sql)
        self.assertIn('CHECK(attempt_bytes>=0 AND attempt_bytes<=134217728',sql)
        self.assertIn('DO $quota_acl$',sql)
        self.assertIn('$quota_acl$;',sql)
        self.assertIn('CREATE TRIGGER bpr_quota_reserve AFTER INSERT',sql)
        self.assertIn('CREATE TRIGGER bpr_quota_charge_page AFTER INSERT',sql)
        self.assertIn('CREATE TRIGGER bpr_quota_settle AFTER INSERT',sql)
        self.assertIn("ERRCODE='GB001'",sql)
        self.assertNotIn('DELETE FROM gb_private.backtest_paged_',sql)
        self.assertNotIn('UPDATE gb_private.completed_backtest_reports',sql)
        self.assertNotIn('DISABLE ROW LEVEL SECURITY',sql)
        self.assertIn("SET version_num='core_110'",sql)

    def test_long_backtest_job_migration_default_disabled_and_lease_fence(self):
        output=io.StringIO()
        command.upgrade(config_for('core',output=output),'core_110:core_111',sql=True)
        sql=output.getvalue()
        self.assertIn('INSERT INTO gb_private.long_backtest_job_policy VALUES(true,false,0,0,0,0,0,0,0,0,0,0,0)',sql)
        for table in ('long_backtest_jobs','long_backtest_job_sources'):
            self.assertIn('CREATE TABLE gb_private.'+table,sql)
            self.assertIn('ALTER TABLE gb_private.'+table+' FORCE ROW LEVEL SECURITY',sql)
            self.assertIn('GRANT SELECT,INSERT ON gb_private.'+table+' TO gb_core_runtime',sql)
            self.assertNotIn('GRANT UPDATE ON gb_private.'+table,sql)
            self.assertNotIn('GRANT DELETE ON gb_private.'+table,sql)
        self.assertIn('last_day-first_day BETWEEN 0 AND 731',sql)
        self.assertIn('FOR UPDATE SKIP LOCKED',sql)
        self.assertIn('lease_until<=clock_timestamp()',sql)
        self.assertIn('CREATE TRIGGER cbr_long_backtest_guard BEFORE INSERT ON gb_private.completed_backtest_reports',sql)
        self.assertIn('CREATE TRIGGER cbr_long_backtest_success AFTER INSERT ON gb_private.completed_backtest_reports',sql)
        self.assertIn('a.source_hash=bound.source_hash',sql)
        self.assertNotIn('DELETE FROM gb_private.long_backtest_',sql)
        self.assertNotIn('CREATE TABLE gb_market.',sql)
        self.assertIn("SET version_num='core_111'",sql)

    def test_822_structural_migration_changes_only_date_checks(self):
        output=io.StringIO()
        command.upgrade(config_for('core',output=output),'core_116:core_117',sql=True)
        sql=output.getvalue()
        for table in ('long_backtest_jobs','model_snapshot_attempts'):
            self.assertIn('gb_private.'+table+' DROP CONSTRAINT ',sql)
            self.assertIn('quote_ident(old_name)',sql)
            self.assertIn('ADD CONSTRAINT '+table+'_historical_window_check',sql)
        self.assertEqual(sql.count('CHECK(last_day-first_day BETWEEN 0 AND 821)'),2)
        self.assertNotIn('UPDATE gb_private.',sql)
        self.assertNotIn('GRANT ',sql)
        self.assertNotIn('DISABLE ROW LEVEL SECURITY',sql)
        self.assertIn("SET version_num='core_117'",sql)

    def test_vps_core_revisions_preserve_named_checks_and_user_isolation(self):
        output = io.StringIO()
        command.upgrade(config_for('core', output=output), 'core_069:core_106', sql=True)
        sql = output.getvalue()
        expected = {
            'quant_view_state': ('quant_view_state_revision_check', 'quant_view_state_state_check'),
            'portfolio_report_preview': ('portfolio_report_preview_reports_check',),
        }
        for table, constraints in expected.items():
            with self.subTest(table=table):
                self.assertIn('CREATE TABLE gb_private.' + table, sql)
                self.assertIn('ALTER TABLE gb_private.' + table + ' FORCE ROW LEVEL SECURITY', sql)
                self.assertIn('REVOKE ALL ON gb_private.' + table + ' FROM PUBLIC', sql)
                self.assertIn('CREATE POLICY scoped_owner ON gb_private.' + table + ' TO gb_core_runtime', sql)
                for name in constraints:
                    self.assertIn('CONSTRAINT ' + name + ' CHECK(', sql)
        self.assertNotIn('DROP TABLE', sql)
        self.assertIn("SET version_num='core_106'", sql)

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
            self.assertEqual(upgrade.call_args.args[1], HEADS['core'])
            config.return_value.get_current_revision.return_value = 'core_035'
            with self.assertRaisesRegex(RuntimeError, 'Unexpected schema revision'):
                migrate(conn, 'core')

    def test_unregistered_disk_head_cannot_open_migration_transaction(self):
        conn=Mock()
        conn.exec_driver_sql.return_value.scalar_one.return_value='gb_core'
        with patch('pg_migrate.ScriptDirectory.from_config',create=True) as scripts, \
                patch('pg_migrate.command.upgrade') as upgrade:
            scripts.return_value.get_heads.return_value=['unreviewed_fixture']
            with self.assertRaisesRegex(RuntimeError,'Migration directory head differs'):
                migrate(conn,'core')
        conn.exec_driver_sql.assert_not_called()
        upgrade.assert_not_called()

    def test_migration_requires_caller_controlled_transaction(self):
        conn=Mock()
        conn.in_transaction.return_value=False
        conn.exec_driver_sql.return_value.scalar_one.return_value='gb_core'
        with patch('pg_migrate.command.upgrade') as upgrade:
            with self.assertRaisesRegex(RuntimeError,'Migration requires an active transaction'):
                migrate(conn,'core')
        upgrade.assert_not_called()
        conn.exec_driver_sql.assert_not_called()

    def test_market_head_drift_blocks_both_database_connections(self):
        from pg_migrate import run

        for mode in ('check','apply'):
            with self.subTest(mode=mode), \
                 patch.object(ScriptDirectory,'from_config') as scripts, \
                 patch('pg_migrate.getpass.getpass',side_effect=AssertionError('asked for credentials before validating both heads')) as password, \
                 patch('sqlalchemy.create_engine') as engine:
                scripts.side_effect=[Mock(get_heads=lambda:[HEADS['core']]),
                                     Mock(get_heads=lambda:['unregistered_market_fixture'])]
                with self.assertRaisesRegex(RuntimeError,'Migration directory head differs'):
                    run(mode)
                self.assertEqual(scripts.call_count,2)
                password.assert_not_called()
                engine.assert_not_called()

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
                expected_grants=(True,True,False,False,False,False,False)
                def connection(row=identity, roles=membership, revision=rev, grants=expected_grants):
                    from unittest.mock import MagicMock
                    conn = MagicMock()
                    cur = conn.cursor.return_value.__enter__.return_value
                    cur.fetchone.side_effect = [row, grants]
                    cur.fetchall.side_effect = [roles, [(revision,)]]
                    return conn, cur
                conn, cur = connection()
                checkout(conn, None, None)
                conn.rollback.assert_called_once()
                self.assertIn(call('SELECT version_num FROM public.alembic_version'), cur.execute.call_args_list)
                (grant_call,)=[q for q in cur.execute.call_args_list if 'has_database_privilege' in q.args[0]]
                self.assertEqual(grant_call.args[1],(group,'gb_market' if db=='gb_core' else 'gb_core'))
                self.assertIn('has_table_privilege',grant_call.args[0])
                for n,expected in enumerate(expected_grants):
                    with self.subTest(privilege=n):
                        grants=expected_grants[:n]+(not expected,)+expected_grants[n+1:]
                        conn,_=connection(grants=grants)
                        with self.assertRaisesRegex(DisconnectionError,"Unexpected runtime privilege"):
                            checkout(conn,None,None)
                        conn.rollback.assert_called_once()
                        conn.commit.assert_not_called()
                for kwargs in ({'row': identity[:3] + ('leaked',) + identity[4:]}, {'roles': []}):
                    conn, _ = connection(**kwargs)
                    with self.assertRaises(DisconnectionError):
                        checkout(conn, None, None)
                    conn.rollback.assert_called_once()

    def test_runtime_revision_error_survives_pool_checkout_and_startup(self):
        from sqlalchemy.event import listens_for
        from sqlalchemy.pool import QueuePool
        from unittest.mock import MagicMock
        from gb_backend.database.pg_identity import PgIdentity

        expected = HEADS["market"]
        wrong = "market_001"
        for revisions, observed in (
            ([(wrong,)], wrong), ([], "<missing>"),
            ([(wrong,), (expected,)], "<multiple>"),
            ([("bad\nlog entry",)], "<invalid>"),
        ):
            with self.subTest(revisions=revisions):
                conn = MagicMock()
                cur = conn.cursor.return_value.__enter__.return_value
                def query(sql, *args):
                    if sql.startswith("SELECT current_database(),"):
                        cur.fetchone.return_value = (
                            "gb_market", "gb_reader_login", "gb_reader_login", None,
                            True, True, False, False, False, False, False)
                    elif "rolname<>current_user" in sql:
                        cur.fetchall.return_value = [
                            ("gb_market_reader", False, False, False, False, False, False)]
                    elif "has_database_privilege" in sql:
                        cur.fetchone.return_value = (True, True, False, False, False, False, False)
                    elif "public.alembic_version" in sql:
                        cur.fetchall.return_value = revisions
                    else:
                        self.fail(f"Unexpected fixture query: {sql}")
                cur.execute.side_effect = query
                connector = Mock(return_value=conn)
                pool = QueuePool(connector)
                # The real pool dispatcher must not retry or mask this error.
                engine = Mock()
                engine.connect = pool.connect
                state = MagicMock()
                state.identity.service = "identity"
                state.workspaces.service = "workspace"
                state.accounts.service = "account"
                with patch("gb_backend.database.pg_runtime.create_engine", return_value=engine), \
                     patch("gb_backend.database.pg_runtime.event.listens_for",
                           side_effect=lambda _engine, name: listens_for(pool, name)):
                    state.market_reader = RuntimePool("reader", "fixture")
                    with self.assertRaisesRegex(RuntimeError, "Unexpected runtime schema revision") as caught:
                        PgIdentity.check_database_ready(state)
                self.assertEqual(type(caught.exception).__name__, "RuntimeSchemaRevisionError")
                self.assertEqual(str(caught.exception),
                    f"Unexpected runtime schema revision: db={observed} expected={expected}")
                connector.assert_called_once()
                conn.rollback.assert_called_once()
                conn.close.assert_called_once()
                pool.dispose()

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



class LegacySnapshotValidationTests(unittest.TestCase):
    def _snapshot(self):
        return dict(version=1,source_id=str(uuid4()),legacy_user="old_fixture",target_username="alice",
                    records=dict(portfolios=[],watchlists=[dict(list_id="w1",folder_id=None,
                       name="Watch",symbols_json='[{"symbol":"TEST","exchange":"NSE"}]',
                       updated_at="2026-01-02")]))

    def test_legacy_archive_plan_checks_exact_supported_fields(self):
        from copy import deepcopy
        from legacy_import import plan
        original=self._snapshot()
        self.assertEqual(plan(original)["counts"],{"portfolios":0,"watchlists":1})
        for mutate in (
            lambda s:s.update(version=True),
            lambda s:s.update(target_username=" Alice "),
            lambda s:s.update(source_id="not-a-uuid"),
            lambda s:s["records"].update(profiles=[]),
            lambda s:s["records"].get("watchlists")[0].update(profile_fixture="exclude"),
            lambda s:s["records"]["watchlists"].append(s["records"]["watchlists"][0]),
            lambda s:s["records"]["watchlists"][0].update(symbols_json="{}"),
        ):
            sample=deepcopy(original);mutate(sample)
            with self.subTest(mutation=mutate),self.assertRaises(ValueError):plan(sample)

    def test_confirmation_hash_does_not_authorize_unreviewed_record_shape(self):
        from hashlib import sha256
        from legacy_import import canonical,write_snapshot
        sample=self._snapshot()
        sample["records"]["watchlists"][0]["unrecognized_data"]="fixture"
        expected=sha256(canonical(sample)).hexdigest()
        connection=Mock()
        with self.assertRaisesRegex(ValueError,"Invalid legacy record fields"):
            write_snapshot(connection,uuid4(),sample,expected)
        connection.execute.assert_not_called()


if __name__ == '__main__':
    unittest.main()
