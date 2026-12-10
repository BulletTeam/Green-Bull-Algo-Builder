import datetime as dt
import unittest
from uuid import UUID

from gb_backend.database.reference_event_reader import event_scope, owner_event_search


class ReferenceEventReaderTests(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026,11,28,tzinfo=dt.timezone.utc)
        self.body = dict(instrument_id='4f146faf-5867-4a31-944e-7bdbec983d0a',
                         first='2026-11-01',last='2026-12-31',category='earnings')

    def test_bounded_window_category_and_future_calendar_dates(self):
        scope = event_scope(self.body,now=self.now)
        self.assertEqual(scope['instrument_id'],UUID(self.body['instrument_id']))
        self.assertEqual(scope['last'],dt.date(2026,12,31))
        self.assertEqual(scope['cutoff'],self.now)
        for changes in ({'first':'2025-01-01'}, {'last':'2026-10-31'},
                        {'category':'unknown'}, {'instrument_id':'NSE:TEST'},
                        {'limit':0}, {'limit':True}, {'limit':21}, {'owner_id':'owner'},
                        {'after':{'event_day':'2027-01-01','evidence_digest':'a'*64}}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                event_scope(dict(self.body,**changes),now=self.now)
        cursor = dict(event_day='2026-10-30',evidence_digest='a'*64)
        self.assertEqual(event_scope(dict(self.body,after=cursor),now=self.now)['after_digest'],'a'*64)

    def test_authentication_precedes_scope_and_database_read(self):
        # Authorization is a mandatory dependency, never a caller-supplied role.
        class DeniedService:
            def _admin_market_reader(self,token):
                raise PermissionError('forbidden')
        with self.assertRaisesRegex(PermissionError,'forbidden'):
            owner_event_search(DeniedService(),'untrusted',None)


    def test_page_pins_acquisition_and_import_cutoffs(self):
        from contextlib import nullcontext
        from unittest.mock import Mock,patch
        from gb_backend.database import reference_event_reader as reader
        pool=Mock(service="reader")
        conn=Mock()
        pool.transaction.return_value=nullcontext(conn)
        scope=event_scope(dict(self.body,limit=1),now=self.now)
        ident=dict(instrument_id=scope["instrument_id"],isin="INE000A01001",symbol="FIXTURE")
        receipt=dict(plan_digest="d"*64,captured_at=self.now,
                     coverage=dict(earnings_history="available",calendar="missing",announcements="missing"))
        def row(code,d):
            return dict(event_day=d,event_end_day=d,observed_at=self.now,evidence_digest=code*64)
        def fetch(c,sql,**params):
            self.assertIs(c,conn)
            rv=Mock()
            if "FROM gb_market.instruments" in sql:
                rv.mappings.return_value.one_or_none.return_value=ident
            elif "FROM gb_market.equity_event_imports WHERE" in sql:
                rv.mappings.return_value.one_or_none.return_value=receipt
            elif "max(o.observed_at)" in sql:
                rv.all.return_value=[("earnings_history",self.now)]
            else:
                rv.mappings.return_value.all.return_value=[row("a",scope["first"]),row("b",scope["last"])]
            return rv
        with patch.object(reader,"_query",side_effect=fetch) as queries:
            first=reader._read_events(pool,scope)
        self.assertEqual(first["next"]["as_of"],self.now.isoformat())
        later=self.now+dt.timedelta(minutes=1)
        next_scope=event_scope(dict(self.body,after=first["next"]),now=later)
        self.assertEqual(next_scope["cutoff"],self.now)
        by_sql=[q.args[1] for q in queries.call_args_list]
        self.assertIn("imported_at<=:cutoff",by_sql[1])
        self.assertIn("r.imported_at<=:cutoff",by_sql[2])
        self.assertIn("o.observed_at<=r.captured_at",by_sql[2])
        self.assertIn("r.imported_at<=:cutoff",by_sql[3])
        self.assertEqual(first["coverage"]["earnings_history"],"available")

    def test_continuation_rejects_naive_or_future_cutoff(self):
        for stamp in (self.now.replace(tzinfo=None),self.now+dt.timedelta(seconds=1)):
            cursor=dict(event_day=self.body["first"],evidence_digest="a"*64,as_of=stamp.isoformat())
            with self.subTest(stamp=stamp),self.assertRaisesRegex(ValueError,"invalid event cutoff"):
                event_scope(dict(self.body,after=cursor),now=self.now)


if __name__ == '__main__':
    unittest.main()
