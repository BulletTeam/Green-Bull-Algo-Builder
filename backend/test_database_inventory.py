import json
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch
from contextlib import closing
from pathlib import Path

from database_inventory import build_report, inventory


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.path = self.home / 'gb.db'

    def tearDown(self):
        self.tmp.cleanup()

    def create(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE bars (price INTEGER)')
            db.executemany('INSERT INTO bars VALUES (?)', [(100,), (200,)])
            db.execute('CREATE TABLE "quoted""name" (token TEXT)')
            db.execute('INSERT INTO "quoted""name" VALUES (?)', ('private-token-value',))

    def test_counts_and_no_secret(self):
        self.create()
        before = self.path.read_bytes()
        result = inventory(self.path)
        self.assertEqual(result, {'status': 'ok', 'tables': {'bars': 2, 'quoted"name': 1}})
        self.assertNotIn('private-token-value', json.dumps(result))
        self.assertEqual(before, self.path.read_bytes())

    def test_missing_not_created(self):
        self.assertEqual(inventory(self.path), {'status': 'missing'})
        self.assertFalse(self.path.exists())

    def test_corrupt_file(self):
        self.path.write_bytes(b'not sqlite')
        self.assertEqual(inventory(self.path)['status'], 'unavailable')

    def test_symlink_rejected(self):
        self.create()
        link = self.home / 'link.db'
        link.symlink_to(self.path)
        self.assertEqual(inventory(link)['status'], 'unsafe_path')

    def test_directory_rejected(self):
        self.assertEqual(inventory(self.home)['status'], 'unsafe_path')

    def test_market_and_core_separated(self):
        self.create()
        result = build_report(self.home, self.home/'app.db', self.home/'auth.db')
        self.assertEqual(result['market']['gb.db']['tables']['bars'], 2)
        self.assertEqual(result['core']['identity']['status'], 'missing')
        self.assertEqual(len(result['market']), 9)

    def test_dangling_symlink_is_reported_as_unsafe(self):
        link = self.home / 'dangling.db'
        link.symlink_to(self.home / 'no-db.db')
        self.assertEqual(inventory(link), {'status': 'unsafe_path'})

    def test_inventory_query_budget_is_not_partial_success(self):
        self.create()
        ticks = iter((0.0, 6.0))
        self.assertEqual(inventory(self.path, clock=lambda: next(ticks)), {'status': 'timed_out'})

    def test_default_report_never_calls_legacy_counts_canonical_health(self):
        report = build_report(self.home, self.home/'app.db', self.home/'auth.db')
        self.assertEqual(report['postgresql']['status'], 'not_checked')
        self.assertFalse(report['postgresql']['migration_verified'])

    def test_postgresql_roles_checked_separately_without_leaking_secrets(self):
        services = ('identity', 'workspace', 'account', 'ingest', 'reader')
        pools = {name: Mock(name=name) for name in services}
        for pool in pools.values():
            pool.check_ready.return_value = True
        pools['reader'].check_ready.side_effect = RuntimeError('private-password')
        def runtime(service, supplied, *, port, pool_size):
            self.assertEqual(supplied, 'private-password')
            self.assertEqual((port, pool_size), (5434, 1))
            return pools[service]
        with patch('credential_vault.LocalVault'), \
             patch('pg_provision.credentials', return_value=dict.fromkeys(services, 'private-password')), \
             patch('pg_runtime.RuntimePool', side_effect=runtime):
            report = build_report(self.home, self.home/'app.db', self.home/'auth.db',
                                  pg_directory=self.home, pg_port=5434)['postgresql']
        self.assertEqual(report['status'], 'degraded')
        self.assertEqual(report['databases'], {'core': 'ready', 'market': 'unavailable'})
        self.assertEqual(report['services']['reader'], 'unavailable')
        self.assertFalse(report['migration_verified'])
        self.assertNotIn('private-password', json.dumps(report))
        for pool in pools.values(): pool.dispose.assert_called_once_with()

    def test_postgresql_migration_head_status_requires_all_role_guards(self):
        services = ('identity', 'workspace', 'account', 'ingest', 'reader')
        with patch('credential_vault.LocalVault'), \
             patch('pg_provision.credentials', return_value=dict.fromkeys(services, 'fixture')), \
             patch('pg_runtime.RuntimePool') as factory:
            factory.return_value.check_ready.return_value = True
            report = build_report(self.home, self.home/'app.db', self.home/'auth.db',
                                  pg_directory=self.home)['postgresql']
        self.assertEqual(report['status'], 'ready')
        self.assertTrue(report['migration_verified'])
        self.assertFalse(report['coverage_verified'])
        self.assertEqual(factory.call_count, len(services))

    def test_missing_postgresql_vault_fails_closed_without_password_read(self):
        with patch('pg_runtime.RuntimePool') as factory:
            report = build_report(self.home, self.home/'app.db', self.home/'auth.db',
                                  pg_directory=self.home)['postgresql']
        factory.assert_not_called()
        self.assertEqual(report['status'], 'credentials_unavailable')
        self.assertFalse(report['migration_verified'])

    def test_wal_visible(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE bars (price INTEGER)')
            db.execute('INSERT INTO bars VALUES (100)')
            db.commit()
            self.assertEqual(inventory(self.path)['tables']['bars'], 1)


if __name__ == '__main__':
    unittest.main()
