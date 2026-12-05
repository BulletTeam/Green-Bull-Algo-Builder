import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from database_inventory import build_report, inventory, file_sizes, postgres_inventory
from config import load_settings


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

    def test_dangling_symlink_and_sizes(self):
        link = self.home / 'missing-link.db'
        link.symlink_to(self.home / 'missing.db')
        self.assertEqual(inventory(link), {'status':'unsafe_path'})
        self.assertIsNone(file_sizes(link)['total_bytes'])
        self.create()
        report = build_report(self.home,self.home/'app.db',self.home/'auth.db')
        sizes = report['storage']['market']['gb.db']
        self.assertEqual(sizes['database'],self.path.stat().st_size)
        self.assertGreaterEqual(sizes['total_bytes'],sizes['database'])

    def test_inventory_bounds_and_reader_scope(self):
        from types import SimpleNamespace
        for budget in (0,31,True,float('nan')):
            with self.assertRaises(ValueError):
                inventory(self.path,budget_seconds=budget)
        with self.assertRaises(ValueError):
            postgres_inventory(SimpleNamespace(service='workspace'))
        with self.assertRaises(ValueError):
            postgres_inventory(SimpleNamespace(service='reader'),limit=501)

    def test_settings_are_bounded_non_secret_and_fail_closed(self):
        env={'GB_HOME':str(self.home/'new-data'),'GB_PG_PORT':'5544',
             'GB_DB_POOL_SIZE':'4','GB_MARKET_PORT':'8005','GB_LIVE_ORDERS':'true',
             'GB_PASSWORD':'secret-marker'}
        settings=load_settings(env)
        self.assertEqual(settings.pg_port,5544)
        self.assertEqual(settings.market_url,'http://127.0.0.1:8005')
        self.assertEqual(settings.database_target('reader')['database'],'gb_market')
        self.assertEqual(settings.database_target('workspace')['database'],'gb_core')
        self.assertFalse(settings.live_orders_enabled)
        self.assertNotIn('secret-marker',repr(settings))
        self.assertFalse(settings.data_dir.exists())
        for change in ({'GB_DB_POOL_SIZE':'5'},{'GB_PG_PORT':'0'},
                       {'GB_MARKET_PORT':'8001'},{'GB_HOME':''}):
            with self.assertRaises(ValueError):
                load_settings(dict(env,**change))
        with self.assertRaises(ValueError):
            settings.database_target('admin')

    def test_wal_visible(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE bars (price INTEGER)')
            db.execute('INSERT INTO bars VALUES (100)')
            db.commit()
            self.assertEqual(inventory(self.path)['tables']['bars'], 1)


if __name__ == '__main__':
    unittest.main()
