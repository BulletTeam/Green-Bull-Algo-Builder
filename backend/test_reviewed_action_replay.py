from unittest import TestCase
from datetime import date,datetime,timezone
from unittest.mock import MagicMock
from gb_backend.ai.reviewed_action_replay import reviewed_action_replay,unavailable
from gb_backend.database.reviewed_action_history import read_reviewed_actions


def bar(day,close,basis='auto_adjust_false'):
    return dict(day=day,close=str(close),fetched_at=day+'T18:00:00+05:30',price_basis=basis)


def observation(**overrides):
    return dict(dict(event_digest='a'*64,symbol='FIXTURE',series='EQ',ex_day='2025-01-02',record_day='2025-01-03',
        purpose='Dividend',categories=['dividend'],report_digest='b'*64,source_url='https://www.nseindia.com/companies-listing/corporate-filings-actions',
        observed_at='2025-01-04T12:00:00+00:00',batch_digest='c'*64,imported_at='2025-01-04T13:00:00+00:00'),**overrides)


class ReviewedActionReplayTests(TestCase):
    def test_strict_prior_after_and_duplicate_event_provenance(self):
        bars=[bar('2025-01-01',100),bar('2025-01-02',101),bar('2025-01-03',105),bar('2025-01-04',106,'unknown')]
        rows=[observation(),observation(report_digest='d'*64),observation(event_digest='e'*64,ex_day=None)]
        sample=dict(status='available',observations=rows,window_first=bars[0]['day'],window_last=bars[-1]['day'],cutoff='2025-01-05T00:00:00+00:00',truncated=False)
        r=reviewed_action_replay(bars,sample)
        self.assertEqual((len(r['events']),r['retained_observations'],r['unknown_ex_date_observations']),(1,3,1))
        e=r['events'][0];self.assertEqual(e['pre_event']['day'],'2025-01-01');self.assertEqual(e['same_day']['day'],'2025-01-02')
        self.assertEqual([x['day'] for x in e['after']],['2025-01-03','2025-01-04'])
        self.assertEqual(e['after'][0]['raw_close_change_pct'],'5.00000000');self.assertIsNone(e['after'][1]['raw_close_change_pct'])
        self.assertEqual([x['report_digest'] for x in e['references']],['b'*64,'d'*64])
        self.assertFalse(any(r[k] for k in ('identity_verified','point_in_time_verified','adjusted_return_verified','live','execution_eligible')))
    def test_absent_scope_does_not_publish_events(self):
        for state in ('owner_scope_required','exchange_source_unavailable','no_retained_actions','no_stored_price_window'):
            self.assertEqual(reviewed_action_replay([],dict(status=state)),unavailable(state))
    def test_exact_eq_symbol_and_observation_import_cutoff(self):
        c=MagicMock();first=date(2025,1,1);last=date(2025,1,4);cutoff=datetime(2025,1,5,tzinfo=timezone.utc)
        c.execute.return_value.mappings.return_value.all.return_value=[]
        self.assertEqual(read_reviewed_actions(c,'BSE','FIXTURE',first,last,cutoff)['status'],'exchange_source_unavailable')
        c.execute.assert_not_called()
        r=read_reviewed_actions(c,'NSE','FIXTURE',first,last,cutoff);self.assertEqual(r['status'],'no_retained_actions')
        stmt,params=c.execute.call_args.args
        self.assertEqual(params,dict(symbol='FIXTURE',first=first,last=last,cutoff=cutoff,limit=51))
        for term in ("o.series='EQ'","o.symbol=:symbol","o.observed_at<:cutoff","b.imported_at<:cutoff","b.source='reviewed_sqlite_actions'"):
            self.assertIn(term,str(stmt))
