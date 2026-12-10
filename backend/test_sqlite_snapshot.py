import os
from pathlib import Path
import sqlite3
from contextlib import closing
import tempfile
import unittest

import sqlite_snapshot as backup


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "source.db"
        self.destination = self.root / "snapshot"
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("CREATE TABLE items (value TEXT)")
            db.execute("INSERT INTO items VALUES ('synthetic')")
            db.commit()

    def test_snapshot_integrity_and_no_overwrite(self):
        original = self.source.read_bytes()
        result = backup.create(self.source, self.destination)
        self.assertEqual(backup.verify(self.destination), result)
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual((self.destination / "snapshot.db").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.destination.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(FileExistsError):
            backup.create(self.source, self.destination)
        self.assertEqual(backup.verify(self.destination), result)

    def test_wal_committed_rows_included(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA wal_autocheckpoint=0")
            db.execute("INSERT INTO items VALUES ('committed')")
            db.commit()
            backup.create(self.source, self.destination)
            with closing(sqlite3.connect(self.destination / "snapshot.db")) as copy:
                self.assertEqual(copy.execute("SELECT count(*) FROM items").fetchone(), (2,))

    def test_tamper_detected(self):
        backup.create(self.source, self.destination)
        with (self.destination / "snapshot.db").open("ab") as f:
            f.write(b"tampered")
        with self.assertRaises(ValueError):
            backup.verify(self.destination)

    def test_reject_public_parent_and_symlink_source(self):
        self.root.chmod(0o755)
        with self.assertRaises(PermissionError):
            backup.create(self.source, self.destination)
        self.root.chmod(0o700)
        link = self.root / "link.db"
        link.symlink_to(self.source)
        with self.assertRaises(PermissionError):
            backup.create(link, self.destination)
        self.assertFalse(self.destination.exists())

    def test_missing_or_corrupt_input_never_valid(self):
        with self.assertRaises(FileNotFoundError):
            backup.create(self.root / "missing.db", self.destination)
        self.source.write_bytes(b"not SQLite")
        with self.assertRaises(sqlite3.DatabaseError):
            backup.create(self.source, self.destination)
        self.assertFalse((self.destination / "manifest.json").exists())
        with self.assertRaises(FileNotFoundError):
            backup.verify(self.destination)

    def test_restore_rehearsal_preserves_source_and_backup(self):
        expected = backup.create(self.source, self.destination)
        original = self.source.read_bytes()
        scratch = self.root / "scratch"
        scratch.mkdir(mode=0o700)
        self.assertEqual(backup.rehearse(self.destination, scratch),
                         {**expected, "restore_rehearsal": "passed"})
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(backup.verify(self.destination), expected)
        self.assertEqual(list(scratch.iterdir()), [])

    def test_restore_rehearsal_refuses_tampering_and_unsafe_scratch(self):
        backup.create(self.source, self.destination)
        with self.assertRaises(ValueError):
            backup.rehearse(self.destination, self.destination)
        scratch = self.root / "scratch"
        scratch.mkdir()
        scratch.chmod(0o755)
        with self.assertRaises(PermissionError):
            backup.rehearse(self.destination, scratch)
        scratch.chmod(0o700)
        with (self.destination / "snapshot.db").open("ab") as f:
            f.write(b"tampered")
        with self.assertRaises(ValueError):
            backup.rehearse(self.destination, scratch)
        self.assertEqual(list(scratch.iterdir()), [])

    def test_rehearsal_rejects_ambiguous_manifest_before_scratch_write(self):
        import json
        expected = backup.create(self.source, self.destination)
        original = self.source.read_bytes()
        snapshot = (self.destination / "snapshot.db").read_bytes()
        scratch = self.root / "scratch"
        scratch.mkdir(mode=0o700)
        manifest = self.destination / "manifest.json"
        for invalid in (json.dumps({**expected, "version": True}),
                        json.dumps(expected)[:-1] + ',"version":1}',
                        json.dumps({**expected, "bytes": float(expected["bytes"])})):
            with self.subTest(manifest=invalid):
                manifest.write_text(invalid)
                with self.assertRaises(ValueError):
                    backup.rehearse(self.destination, scratch)
                self.assertEqual(list(scratch.iterdir()), [])
                self.assertEqual(self.source.read_bytes(), original)
                self.assertEqual((self.destination / "snapshot.db").read_bytes(), snapshot)

    def test_rehearsal_never_uses_a_hardlinked_snapshot(self):
        backup.create(self.source, self.destination)
        scratch = self.root / "scratch"
        scratch.mkdir(mode=0o700)
        target = self.destination / "snapshot.db"
        alias = self.root / "alias.db"
        try:
            alias.hardlink_to(target)
        except OSError as exc:
            self.skipTest("filesystem does not support hardlinks: " + type(exc).__name__)
        with self.assertRaises(PermissionError):
            backup.rehearse(self.destination, scratch)
        self.assertEqual(list(scratch.iterdir()), [])
        self.assertEqual(alias.read_bytes(), target.read_bytes())
