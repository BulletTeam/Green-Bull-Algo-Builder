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


if __name__ == '__main__':
    unittest.main()
