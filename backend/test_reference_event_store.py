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


    def _publication(self, *, conflict=False, other_digest=None):
        from contextlib import nullcontext
        import json
        from unittest.mock import Mock,patch
        from event_ingest import parse_snapshot
        from gb_backend.database import reference_event_store as store
        observations=parse_snapshot(self.plan["isin"],"calendar","2026-11-26","yahoo",
                  json.dumps({"Ex-Dividend Date":"2026-12-07"}),"2026-11-26T12:00:00+05:30",now=self.now)
        plan=dict(self.plan,observations=observations,coverage=dict(self.plan["coverage"],calendar="available"))
        digest=validate_event_plan(plan,now=self.now)
        conn=Mock()
        pool=Mock(service="ingest")
        pool.transaction.return_value=nullcontext(conn)
        def query(c,sql,**params):
            self.assertIs(c,conn)
            result=Mock()
            if "FROM gb_market.instruments" in sql:
                result.scalars.return_value.all.return_value=["instrument"]
            elif "SELECT plan_digest FROM gb_market.equity_event_imports" in sql:
                result.scalar_one_or_none.return_value=other_digest
            elif "SELECT EXISTS" in sql:
                result.scalar_one.return_value=conflict
            elif "INSERT INTO gb_market.equity_event_imports" in sql:
                result.scalar_one_or_none.return_value=digest
            else:
                result.scalar_one.return_value=1
            return result
        with patch.object(store,"_q",side_effect=query) as calls:
            if other_digest or conflict:
                with self.assertRaisesRegex(ValueError,"conflicting event (capture|acquisition)"):
                    apply_event_plan(pool,plan,digest,now=self.now)
            else:
                result=apply_event_plan(pool,plan,digest,now=self.now)
                self.assertEqual(result["state"],"imported")
                self.assertEqual(result["inserted_observations"],1)
        return [q.args[1] for q in calls.call_args_list]

    def test_conflicting_capture_is_rejected_before_immutable_insert(self):
        queries=self._publication(other_digest="b"*64)
        self.assertFalse(any("INSERT INTO" in q for q in queries))

    def test_existing_acquisition_can_never_gain_a_conflicting_payload(self):
        queries=self._publication(conflict=True)
        self.assertFalse(any("INSERT INTO gb_market.equity_event_observations" in q for q in queries))

    def test_valid_publication_checks_existing_acquisitions_under_lock(self):
        queries=self._publication()
        locked=next(i for i,q in enumerate(queries) if "pg_advisory_xact_lock" in q)
        verify=next(i for i,q in enumerate(queries) if "IS DISTINCT FROM" in q and "raw_payload" in q)
        inserted=next(i for i,q in enumerate(queries) if "INSERT INTO gb_market.equity_event_observations" in q)
        self.assertLess(locked,verify)
        self.assertLess(verify,inserted)


if __name__ == '__main__':
    unittest.main()
