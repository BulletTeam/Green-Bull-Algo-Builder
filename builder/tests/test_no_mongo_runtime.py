"""Retired Mongo entrypoints cannot connect, migrate, or silently fall back."""
from contextlib import redirect_stderr
import io
import os
import unittest
from unittest.mock import patch
import algo_builder as gb


class NoMongoRuntime(unittest.TestCase):
    def test_environment_rejects_before_store_creation(self):
        with patch.dict(os.environ, {"GB_MONGO_URI": "mongodb://fixture.invalid"}, clear=True), \
             patch.object(gb, "MongoStore") as mongo, patch.object(gb, "SQLiteStore") as sqlite:
            with self.assertRaisesRegex(RuntimeError, "MongoDB runtime is retired"):
                gb.init_store("/fixture")
            mongo.assert_not_called()
            sqlite.assert_not_called()

    def test_retired_migration_argument_rejects_before_io(self):
        for uri in ("mongodb://fixture.invalid", ""):
            with self.subTest(uri=uri), patch.dict(os.environ, {}, clear=True), \
                 patch.object(gb, "migrate_sqlite_to_mongo") as migrate, \
                 patch.object(gb, "app_data_dir") as data_dir, \
                 patch.object(gb, "load_data", side_effect=AssertionError("unexpected data loading")) as load, redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as exc:
                    gb.main(argv=["--migrate-to-mongo", uri])
                self.assertEqual(exc.exception.code, 2)
                self.assertIn("MongoDB migration is retired", err.getvalue())
                self.assertNotIn("fixture.invalid", err.getvalue())
                migrate.assert_not_called()
                data_dir.assert_not_called()
                load.assert_not_called()

    def test_main_rejects_environment_before_data_loading(self):
        with patch.dict(os.environ, {"GB_MONGO_URI": "mongodb://fixture.invalid"}, clear=True), \
             patch.object(gb, "load_db", side_effect=AssertionError("unexpected data loading")) as load, \
             patch.object(gb, "app_data_dir") as data_dir, patch.object(gb, "MongoStore") as mongo, \
             patch.object(gb, "SQLiteStore") as sqlite, redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as exc:
                gb.main(argv=["--db", "/fixture", "--market-only"])
            self.assertEqual(exc.exception.code, 2)
            self.assertIn("MongoDB runtime is retired", err.getvalue())
            self.assertNotIn("fixture.invalid", err.getvalue())
            load.assert_not_called()
            data_dir.assert_not_called()
            mongo.assert_not_called()
            sqlite.assert_not_called()

    def test_existing_local_sqlite_default_is_preserved(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(gb, "MongoStore") as mongo, \
             patch.object(gb, "SQLiteStore") as sqlite, patch.object(gb, "STORE", None):
            self.assertIs(gb.init_store("/fixture"), sqlite.return_value)
            sqlite.assert_called_once_with(os.path.join("/fixture", "gb_app.db"))
            mongo.assert_not_called()
