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

if __name__=='__main__': unittest.main()
