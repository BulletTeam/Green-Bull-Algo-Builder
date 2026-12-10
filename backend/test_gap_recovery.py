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
