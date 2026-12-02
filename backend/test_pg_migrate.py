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

    def test_provisioning_schema_matches_migration_heads(self):
        from pg_migrate import DATABASES
        from pg_provision import DATABASES as required
        self.assertEqual(required,{database: HEADS[name] for name,database in DATABASES.items()})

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
