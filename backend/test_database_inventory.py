import json
import sqlite3
import tempfile
import unittest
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

    def test_wal_visible(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE bars (price INTEGER)')
            db.execute('INSERT INTO bars VALUES (100)')
            db.commit()
            self.assertEqual(inventory(self.path)['tables']['bars'], 1)


if __name__ == '__main__':
    unittest.main()
