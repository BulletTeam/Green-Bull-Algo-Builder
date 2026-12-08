"""Verify publication fails closed before opening a database transaction."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from gb_backend.database.reference_event_plans import event_plan, validate_event_plan
from gb_backend.database.reference_event_store import apply_event_plan, ingest_equity_events


class ReferenceEventStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'missing.db'
        self.now = dt.datetime(2026,11,28,tzinfo=dt.timezone.utc)
        self.plan = event_plan(self.path,'INE000A01001',now=self.now)
        self.digest = validate_event_plan(self.plan,now=self.now)

    def test_no_write_with_reader_or_unverified_digest(self):
        # Deliberately no transaction method: every rejected request must stop first.
        reader, ingest = SimpleNamespace(service='reader'), SimpleNamespace(service='ingest')
        with self.assertRaisesRegex(ValueError,'ingest service'):
            apply_event_plan(reader,self.plan,self.digest,now=self.now)
        with self.assertRaisesRegex(ValueError,'digest mismatch'):
            apply_event_plan(ingest,self.plan,'0'*64,now=self.now)
        with self.assertRaisesRegex(ValueError,'ingest service'):
            ingest_equity_events(reader,self.path,'INE000A01001',now=self.now)

    def test_empty_source_retains_real_missing_coverage_and_checks_guard(self):
        self.assertEqual(self.plan['observations'],[])
        self.assertEqual(set(self.plan['coverage'].values()),{'missing'})
        def stop():
            raise InterruptedError('stop before transaction')
        with self.assertRaises(InterruptedError):
            apply_event_plan(SimpleNamespace(service='ingest'),self.plan,self.digest,now=self.now,check=stop)


if __name__ == '__main__':
    unittest.main()
