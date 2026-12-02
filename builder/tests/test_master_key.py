import os
import runpy
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / "src_py"


class MasterKeyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.key = self.directory / ".master.key"
        self.db = self.directory / "profiles.db"
        env = patch.dict(os.environ, {"GB_MASTER_KEY": ""})
        env.start()
        self.addCleanup(env.stop)
        core = runpy.run_path(str(SRC / "97a_store_core.py"))
        core["os"] = os
        store = runpy.run_path(str(SRC / "97b_store_sqlite.py"), init_globals=core)["SQLiteStore"]
        self.load = lambda: store._load_master(SimpleNamespace(dir=tmp.name, path=self.db))

    def test_concurrent_first_start(self):
        with patch.object(os, "link", side_effect=AssertionError("hardlink unavailable"), create=True):
            with ThreadPoolExecutor(8) as pool:
                keys = list(pool.map(lambda _: self.load(), range(24)))
        self.assertEqual(set(keys), {self.key.read_text()})
        self.assertEqual(self.key.stat().st_mode & 0o777, 0o600)

    def test_existing_key_and_invalid_key(self):
        self.key.write_text("legacy-value\n")
        self.key.chmod(0o600)
        self.assertEqual(self.load(), "legacy-value")
        self.key.write_text("")
        with self.assertRaises(ValueError):
            self.load()
        self.assertEqual(self.key.read_bytes(), b"")

    def test_missing_key_for_existing_database(self):
        self.db.write_bytes(b"synthetic existing file")
        with self.assertRaises(ValueError):
            self.load()
        self.assertFalse(self.key.exists())

    def test_symlink_rejected(self):
        self.key.symlink_to(self.db)
        with self.assertRaises(OSError):
            self.load()
        self.assertFalse(self.db.exists())

class RecordOwnershipTests(unittest.TestCase):
    def test_memory_and_chat_conflicts_preserve_owner(self):
        import json
        import sqlite3
        import threading

        core = runpy.run_path(str(SRC / "97a_store_core.py"))
        store = runpy.run_path(str(SRC / "97b_store_sqlite.py"), init_globals=core)["SQLiteStore"]
        obj = object.__new__(store)
        obj.lock = threading.RLock()
        obj.db = sqlite3.connect(":memory:")
        self.addCleanup(obj.db.close)
        obj._schema()
        for table, key, save, content, payload in [
            ("ai_memory", "mem_id", obj._mem_insert, "summary_json",
             dict(kind="note", symbol="", regime_tag="", summary_json=json.dumps("old"), keywords="")),
            ("ai_chat_log", "msg_id", obj._chat_insert, "content",
             dict(thread_key="t", tab="ai", role="user", content="old", meta_json="{}")),
        ]:
            row = dict(payload, user_id="first", created_at="now", **{key:"shared"})
            save(row)
            with self.assertRaises(ValueError):
                save(dict(row, user_id="second"))
            save(dict(row, **{content:"updated"}))
            self.assertEqual(obj.db.execute(f"SELECT user_id,{content} FROM {table}").fetchall(),
                             [("first", "updated")])
