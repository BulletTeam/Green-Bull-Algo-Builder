import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import sqlite_snapshot as backup

class SnapshotDescriptorTests(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.source=self.root/'source.db';self.target=self.root/'snapshot'
        with closing(sqlite3.connect(self.source)) as db:
            db.execute('CREATE TABLE sample(x)');db.commit()
        self.report=backup.create(self.source,self.target)

    def test_ambiguous_and_boolean_manifest_fields(self):
        manifest=self.target/'manifest.json'
        for invalid in (json.dumps({**self.report,'version':True}),json.dumps(self.report)[:-1]+',"version":1}',json.dumps({**self.report,'bytes':float(self.report['bytes'])})):
            manifest.write_text(invalid)
            with self.assertRaises(ValueError):backup.verify(self.target)

    def test_snapshot_replacement_during_integrity_check_is_rejected(self):
        target=self.target/'snapshot.db';real=backup.check_database
        def changed(path):
            real(path)
            replacement=target.with_name('replacement.db');replacement.write_bytes(target.read_bytes());replacement.chmod(0o600);replacement.replace(target)
        with patch.object(backup,'check_database',side_effect=changed):
            with self.assertRaises(ValueError):backup.verify(self.target)

    def test_invalid_timeout_does_not_create_destination(self):
        dest=self.root/'invalid'
        for timeout in (True,1.5):
            with self.assertRaises(ValueError):backup.create(self.source,dest,timeout)
            self.assertFalse(dest.exists())
