import sqlite3
import unittest
import gap_recovery as m

class Tests(unittest.TestCase):
    def setUp(self):
        self.c=m.connect(':memory:')
        self.row=dict(segment='NSE_EQ',day='2026-11-08',start='18:00',end='19:00',source='exchange circular')
    def tearDown(self): self.c.close()
    def reviewed(self):
        from reference_ingest import import_sessions
        url='https://www.nseindia.com/market-data/holiday-calendar'
        return import_sessions(self.c,('SEGMENT,DAY,STATUS,START,END,SOURCE\nNSE_EQ,2026-11-08,open,18:00,19:00,'+url+'\n').encode())
    def test_special_session(self):
        m.import_calendar(self.c,[self.row])
        self.assertEqual(len(m.expected(self.row['day'],[('18:00','19:00')],15)),4)
        self.assertEqual(self.c.execute('select count(*) from sessions').fetchone()[0],1)
    def test_overlap(self):
        with self.assertRaises(ValueError): m.import_calendar(self.c,[self.row,dict(self.row,start='18:30')])
    def test_replace(self):
        m.import_calendar(self.c,[self.row]); m.import_calendar(self.c,[dict(self.row,start='18:30')])
        self.assertEqual(self.c.execute('select start from sessions').fetchall(),[('18:30:00',)])
    def test_equity_listing_and_holiday(self):
        self.reviewed()
        with sqlite3.connect(':memory:') as src:
            src.executescript("create table universe_history(isin,observed_on,active); create table daily_bars(isin,day,source); insert into universe_history values('A','2026-11-08',1),('B','2026-11-09',1),('C','2026-11-08',0);")
            m.audit_equity(self.c,src,'2026-11-01','2026-11-10')
            self.assertEqual(self.c.execute('select identity,missing from gaps').fetchall(),[('A',1)])
            src.execute("insert into daily_bars values('A','2026-11-08','yahoo')")
            m.audit_equity(self.c,src,'2026-11-01','2026-11-10')
            self.assertEqual(self.c.execute('select status from gaps').fetchone()[0],'covered')
    def test_queue_idempotent(self):
        self.reviewed()
        m.import_index_map(self.c,[dict(security_id='13',segment='NSE_EQ')])
        m.record(self.c,'dhan','x','2026-11-08',1,4)
        with sqlite3.connect(':memory:') as src:
            src.executescript('create table series(id,spec,endpoint); create table jobs(series_id,start,end,status default "pending",primary key(series_id,start,end)); create table bars(series_id,ts);')
            import json
            src.execute('insert into series values(?,?,?)',('x',json.dumps(dict(instrument='INDEX',exchangeSegment='IDX_I',securityId='13',interval='15')),'intraday'))
            src.execute("insert into jobs values('x','2026-11-01','2026-11-09','received')")
            self.assertEqual(m.queue_dhan(self.c,src),1)
            self.assertEqual(m.queue_dhan(self.c,src),0)
            self.assertEqual(src.execute("select status from jobs where start='2026-11-08'").fetchone(),('pending',))
    def test_legacy_calendar_never_repairs_reviewed_session(self):
        self.reviewed()
        with self.assertRaises(ValueError):m.import_calendar(self.c,[dict(self.row,start='18:30')])
        self.assertEqual(m.minute_grid([(555,560),(565,570)],3),{555,558,565,568})
        grid=m.compare_grid([(555,558)],{555,557,559})
        self.assertEqual(grid['missing'],{556})
        self.assertEqual(grid['extra'],{559})
    def test_unreviewed_calendar_not_used(self):
        m.import_calendar(self.c,[self.row])
        self.assertEqual(m.reviewed_spans(self.c,'NSE_EQ','2026-11-01','2026-11-10'),{})
    def test_no_unverified_calendar(self):
        with self.assertRaises(ValueError): m.import_calendar(self.c,[dict(self.row,source='')])
    def test_index_candidate(self):
        self.reviewed()
        with sqlite3.connect(':memory:') as src:
            src.executescript('create table series(id,spec,endpoint); create table jobs(series_id,start,end,status); create table bars(series_id,ts);')
            import json
            src.execute('insert into series values(?,?,?)',('x',json.dumps(dict(instrument='INDEX',exchangeSegment='IDX_I',securityId='13',interval='15')),'intraday'))
            src.execute("insert into jobs values('x','2026-11-08','2026-11-09','received')")
            src.execute('insert into bars values(?,?)',('x',min(m.expected('2026-11-08',[('18:00','19:00')],15))))
            m.import_index_map(self.c,[dict(security_id='13',segment='NSE_EQ')])
            m.audit_dhan(self.c,src,'2026-11-08','2026-11-09')
            self.assertEqual(self.c.execute('select missing,expected from gaps').fetchone(),(3,4))

    def test_gap_record_requires_exact_counts(self):
        for missing,total in ((True,4),(5,4),(-1,4),(0,0),(1,1441),(1,4.0)):
            with self.subTest(missing=missing,total=total),self.assertRaises(ValueError):
                m.record(self.c,'dhan','fixture',self.row['day'],missing,total)
        self.assertEqual(self.c.execute('select count(*) from gaps').fetchone()[0],0)

    def test_missing_membership_invalidates_obsolete_gap_candidates(self):
        self.reviewed()
        m.record(self.c,'yahoo','A',self.row['day'],1,1)
        # A reviewed factory supplies an isolated database without universe history.
        src=m.connect(':memory:')
        try:
            m.audit_equity(self.c,src,'2026-11-01','2026-11-10')
            self.assertEqual(self.c.execute('select count(*) from gaps').fetchone()[0],0)
        finally:src.close()

    def test_reviewed_scope_and_fractional_session_boundary(self):
        for row in (dict(self.row,start='18:00:00.1'),dict(self.row,day='20261108')):
            with self.assertRaises(ValueError):m.import_calendar(self.c,[row])
        for segment,lo,hi in (('UNKNOWN','2026-11-01','2026-11-10'),
                              ('NSE_EQ','2026-11-10','2026-11-01'),
                              ('NSE_EQ','2024-01-01','2026-11-10')):
            with self.assertRaisesRegex(ValueError,'calendar scope'):
                m.reviewed_spans(self.c,segment,lo,hi)


class LiveRepairTests(unittest.TestCase):
    def setUp(self):
        import datetime as dt
        self.dt=dt
        self.day=dt.date(2026,12,9)
        self.one=dt.datetime(2026,12,9,4,0,tzinfo=dt.timezone.utc)
        self.two=self.one+dt.timedelta(minutes=1)
        self.now=self.one+dt.timedelta(minutes=3)
        self.claim=dict(instrument_id='77ec65f4-0fd2-4d6c-bf8a-8dad56fe12e0',provider='upstox',
                        source_key='NSE_FO|12345',kind='option',trade_day=self.day,segment='NSE_FNO',
                        lease_token='ef6c309f-7564-4702-9285-8f82d81e2e42',slots={self.one:1,self.two:2})

    def bar(self,stamp):
        return [stamp.isoformat(),'10','12','9','11',100,500]

    def test_exact_requested_minutes_and_open_bar_ignored(self):
        rows=[self.bar(self.now),self.bar(self.one)]
        repaired=m.validate_live_repair(self.claim,rows,self.now)
        self.assertEqual(set(repaired),{self.one})
        self.assertEqual(repaired[self.one]['oi'],500)
        self.assertEqual(repaired[self.one]['volume'],100)
        self.assertEqual(len(repaired[self.one]['source_digest']),64)
        self.assertEqual(repaired,m.validate_live_repair(self.claim,rows,self.now))
        self.assertEqual(m.validate_live_repair(self.claim,[],self.now),{})

    def test_wrong_scope_and_invalid_prices_counts(self):
        for rows in ([self.bar(self.one),self.bar(self.one)],
                     [self.bar(self.one-self.dt.timedelta(days=1))],
                     [[self.one.isoformat(),10,8,9,11,100,500]],
                     [[self.one.isoformat(),10,12,9,11,1.5,500]],
                     [[self.one.isoformat(),10,12,9,11,100,-1]],
                     [[self.one.isoformat(),10,12,9,'NaN',100,500]]):
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                m.validate_live_repair(self.claim,rows,self.now)
        with self.assertRaises(ValueError):
            m.validate_live_repair(self.claim,[self.bar(self.two)],self.two)

    def test_non_derivative_oi_not_invented(self):
        index=dict(self.claim,kind='index')
        item=m.validate_live_repair(index,[self.bar(self.one)],self.now)[self.one]
        self.assertIsNone(item['oi']);self.assertIsNone(item['volume'])
        equity=dict(index,kind='equity')
        item=m.validate_live_repair(equity,[self.bar(self.one)],self.now)[self.one]
        self.assertIsNone(item['oi']);self.assertEqual(item['volume'],100)

    def test_recovery_immediate_and_partial(self):
        from unittest.mock import patch,Mock
        fetch=Mock(return_value=[self.bar(self.one)])
        with patch.object(m,'claim_live_gaps',return_value=self.claim) as claim, patch.object(m,'settle_live_repair',return_value=dict(requested=2,recovered=1,pending=1)) as settle:
            result=m.recover_live_once(object(),'upstox',fetch,clock=lambda:self.now)
            self.assertEqual(result,dict(state='partial',requested=2,recovered=1,pending=1))
            fetch.assert_called_once_with(self.claim['source_key'],self.day)
            self.assertEqual(claim.call_args.args[2],self.day)
            self.assertEqual(settle.call_args.kwargs['outcome'],'empty')

    def test_rate_limited_does_not_claim_success(self):
        from unittest.mock import patch,Mock
        class Limited(Exception):rate_limited=True
        fetch=Mock(side_effect=Limited())
        with patch.object(m,'claim_live_gaps',return_value=self.claim), patch.object(m,'settle_live_repair',return_value=dict(requested=2,recovered=0,pending=2)) as settle:
            result=m.recover_live_once(object(),'upstox',fetch,clock=lambda:self.now)
            self.assertEqual(result['state'],'rate_limited')
            self.assertEqual(settle.call_args.args[2],[])
            self.assertEqual(settle.call_args.kwargs['outcome'],'rate_limited')

    def test_pause_prevents_provider_access(self):
        from unittest.mock import patch,Mock
        fetch=Mock()
        with patch.object(m,'claim_live_gaps') as claim:
            result=m.recover_live_once(object(),'upstox',fetch,guard=lambda:'paused')
            self.assertEqual(result['state'],'paused')
            claim.assert_not_called();fetch.assert_not_called()

    def test_stale_lease_rejected_before_mutations(self):
        from unittest.mock import MagicMock
        pool=MagicMock(); c=pool.transaction.return_value.__enter__.return_value
        c.execute.return_value.mappings.return_value.all.return_value=[]
        with self.assertRaisesRegex(ValueError,'stale or incomplete'):
            m.settle_live_repair(pool,self.claim,[self.bar(self.one)],self.now)
        self.assertEqual(c.execute.call_count,1)

    def test_normal_capture_stores_only_closed_reviewed_rows(self):
        from unittest.mock import MagicMock,patch
        pool=MagicMock(); c=pool.transaction.return_value.__enter__.return_value
        mapping=dict(instrument_id=self.claim['instrument_id'],segment='NSE_FNO',
                     source_key=self.claim['source_key'],kind='option',spans=[[555,930]])
        c.execute.return_value.mappings.return_value.first.return_value=mapping
        c.execute.return_value.rowcount=1
        fetch=MagicMock(return_value=[self.bar(self.one),self.bar(self.now)])
        cursor,result=m.capture_current_once(pool,'upstox',fetch,clock=lambda:self.now)
        self.assertEqual(cursor,self.claim['instrument_id'])
        self.assertEqual(result,dict(state='captured',observed=1,stored=1))
        fetch.assert_called_once_with(self.claim['source_key'],self.day)
        self.assertEqual(c.execute.call_count,2)
        self.assertEqual(c.execute.call_args.args[1]['slot'],self.one)
        self.assertEqual(c.execute.call_args.args[1]['oi'],500)
        c.execute.return_value.rowcount=0
        _,again=m.capture_current_once(pool,'upstox',fetch,cursor=cursor,clock=lambda:self.now)
        self.assertEqual(again,dict(state='captured',observed=1,stored=0))

    def test_normal_capture_requires_mapping_and_honors_pause(self):
        from unittest.mock import MagicMock
        pool=MagicMock(); c=pool.transaction.return_value.__enter__.return_value
        c.execute.return_value.mappings.return_value.first.return_value=None
        fetch=MagicMock()
        _,result=m.capture_current_once(pool,'upstox',fetch,clock=lambda:self.now)
        self.assertEqual(result['state'],'unmapped')
        fetch.assert_not_called()
        _,result=m.capture_current_once(pool,'upstox',fetch,guard=lambda:'paused',clock=lambda:self.now)
        self.assertEqual(result['state'],'paused')
        fetch.assert_not_called()

    def test_normal_capture_pause_after_fetch_prevents_insert(self):
        from unittest.mock import MagicMock
        pool=MagicMock(); c=pool.transaction.return_value.__enter__.return_value
        c.execute.return_value.mappings.return_value.first.return_value=dict(
            instrument_id=self.claim['instrument_id'],segment='NSE_FNO',
            source_key=self.claim['source_key'],kind='option',spans=[[555,930]])
        guard=MagicMock(side_effect=[None,None,'paused'])
        _,result=m.capture_current_once(pool,'upstox',lambda *a:[self.bar(self.one)],
                                        guard=guard,clock=lambda:self.now)
        self.assertEqual(result['state'],'paused')
        self.assertEqual(c.execute.call_count,1)

    def test_enqueue_refuses_unclosed_or_duplicate_minutes(self):
        from unittest.mock import Mock
        pool=Mock()
        for slots in ([self.now],[self.one,self.one],[self.one-self.dt.timedelta(days=1)]):
            with self.assertRaises(ValueError):
                m.enqueue_live_gaps(pool,self.claim['instrument_id'],'NSE_FNO',self.day,slots,'a'*64,now=self.now)
        pool.transaction.assert_not_called()

class ReferenceGapTests(unittest.TestCase):
    def test_financial_gap_preview_retains_filing_and_does_not_fill_unknown_dates(self):
        import io
        import json
        import tempfile
        from contextlib import closing, redirect_stdout
        from pathlib import Path
        from unittest.mock import patch
        import normalize_data as normalizer
        import reference_ingest as cli

        isin='INE000A01001'
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'facts.db'
            known=dict(index=['Total Assets'],columns=['2025-03-31'],data=[[100]],
                       filings=[dict(period='2025-03-31',published_day='2025-05-02')])
            unknown=dict(index=['Operating Cash Flow'],columns=['2025-03-31'],data=[[0]])
            with closing(normalizer.connect(path)) as db:
                for dataset,payload,version in (('balance_sheet',known,'a'*64),('cashflow',unknown,'b'*64)):
                    rows=normalizer.financial_rows(isin,dataset,'2025-05-03T12:00:00+00:00',json.dumps(payload),version)
                    self.assertTrue(normalizer.store(db,'yahoo',dataset,version,rows))
            capture=io.StringIO()
            with patch('pg_provision.credentials',side_effect=AssertionError('preview opened vault')),redirect_stdout(capture):
                cli.main(['financial','--file',str(path),'--isin',isin,'--from','2025-03-31','--to','2025-03-31'])
            result=json.loads(capture.getvalue())
            self.assertEqual(result['state'],'planned')
            coverage=result['statement_coverage'][isin]
            self.assertEqual(coverage['balance_sheet'],dict(state='available',filing_day_known=1,filing_day_unknown=0))
            self.assertEqual(coverage['cashflow'],dict(state='available',filing_day_known=0,filing_day_unknown=1))
            self.assertEqual(coverage['income_stmt'],dict(state='missing',filing_day_known=0,filing_day_unknown=0))

    def test_event_gap_preflight_rejects_unsupported_coverage_before_any_write(self):
        from unittest.mock import Mock, patch
        import reference_ingest as cli
        from gb_backend.database.reference_event_plans import COVERAGE_KEYS

        first,second='INE000A01001','INE000B01002'
        def source(path,isin,*,now):
            coverage=dict.fromkeys(COVERAGE_KEYS,'missing')
            if isin==second:
                coverage['announcements']='available'
            return dict(version=1,isin=isin,captured_at=now.isoformat(),coverage=coverage,observations=[])
        pool=Mock(service='ingest')
        pool.transaction.side_effect=AssertionError('PostgreSQL opened before event preflight')
        with patch('gb_backend.database.reference_event_plans.event_plan',side_effect=source) as read, \
             patch('gb_backend.database.reference_event_store.apply_event_plan') as publish:
            with self.assertRaisesRegex(ValueError,'unsupported coverage claim'):
                cli.load_equity_events(pool,'fixture.db',[second,first])
            self.assertEqual([call.args[1] for call in read.call_args_list],[first,second])
            pool.transaction.assert_not_called()
            publish.assert_not_called()


if __name__=='__main__': unittest.main()
