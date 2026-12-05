import io
import runpy
import unittest
from unittest.mock import Mock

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

    def test_all_revisions_form_one_linear_chain(self):
        for name in ('core', 'market'):
            revisions = list(ScriptDirectory.from_config(config_for(name)).walk_revisions())
            self.assertEqual(len(revisions), int(HEADS[name].rsplit('_', 1)[1]))
            for i, rev in enumerate(reversed(revisions), 1):
                self.assertEqual(rev.revision, f'{name}_{i:03d}')
                self.assertEqual(rev.down_revision, f'{name}_{i-1:03d}' if i > 1 else None)
                with self.assertRaisesRegex(RuntimeError, 'Destructive downgrade disabled'):
                    rev.module.downgrade()

    def test_new_schema_offline_ddl(self):
        for name, tables in {
            'core': ('research_artifacts','research_artifact_grants','alert_rule_revisions',
                     'alert_evidence','notification_preferences','notification_delivery_attempts',
                     'market_protection_revisions','chart_layout_revisions','backtest_receipts',
                     'run_evidence_receipts'),
            'market': ('instrument_reference_revisions','contract_revisions','derivative_observations',
                       'session_calendar_revisions','market_event_revisions','coverage_receipts',
                       'ingestion_jobs','ingestion_attempts'),
        }.items():
            output = io.StringIO()
            command.upgrade(config_for(name, output=output), 'head', sql=True)
            sql = output.getvalue()
            schema = 'gb_private' if name == 'core' else 'gb_market'
            for table in tables:
                qualified = f'{schema}.{table}'
                self.assertIn('CREATE TABLE ' + qualified, sql)
                self.assertIn('REVOKE ALL ON ' + qualified + ' FROM PUBLIC', sql)
                if name == 'core':
                    self.assertIn('ALTER TABLE ' + qualified + ' FORCE ROW LEVEL SECURITY', sql)
                else:
                    self.assertIn('GRANT SELECT ON ' + qualified + ' TO gb_market_reader', sql)
            if name == 'core':
                self.assertIn("CHECK(action_mode='alert_only')", sql)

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
