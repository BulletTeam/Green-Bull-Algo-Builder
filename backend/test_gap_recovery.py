import sqlite3
import unittest
import gap_recovery as m

class Tests(unittest.TestCase):
    def setUp(self):
        self.c=m.connect(':memory:')
        self.row=dict(segment='NSE_EQ',day='2026-11-08',start='18:00',end='19:00',source='exchange circular')
    def tearDown(self): self.c.close()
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
        m.import_calendar(self.c,[self.row])
        with sqlite3.connect(':memory:') as src:
            src.executescript("create table universe(isin,listed_on,active); create table daily_bars(isin,day,source); insert into universe values('A','2026-11-01',1),('B','2026-11-09',1),('C','2026-11-01',0);")
            m.audit_equity(self.c,src,'2026-11-01','2026-11-10')
            self.assertEqual(self.c.execute('select identity,missing from gaps').fetchall(),[('A',1)])
            src.execute("insert into daily_bars values('A','2026-11-08','yahoo')")
            m.audit_equity(self.c,src,'2026-11-01','2026-11-10')
            self.assertEqual(self.c.execute('select status from gaps').fetchone()[0],'covered')
    def test_queue_idempotent(self):
        m.record(self.c,'dhan','x','2026-11-08',1,4)
        with sqlite3.connect(':memory:') as src:
            src.execute('create table jobs(series_id,start,end,primary key(series_id,start,end))')
            self.assertEqual(m.queue_dhan(self.c,src),1)
            self.assertEqual(m.queue_dhan(self.c,src),0)
    def test_no_unverified_calendar(self):
        with self.assertRaises(ValueError): m.import_calendar(self.c,[dict(self.row,source='')])
    def test_index_candidate(self):
        m.import_calendar(self.c,[self.row])
        with sqlite3.connect(':memory:') as src:
            src.executescript('create table series(id,spec,endpoint); create table jobs(series_id,start,end,status); create table bars(series_id,ts);')
            import json
            src.execute('insert into series values(?,?,?)',('x',json.dumps(dict(instrument='INDEX',exchangeSegment='IDX_I',securityId='13',interval='15')),'intraday'))
            src.execute("insert into jobs values('x','2026-11-08','2026-11-09','received')")
            src.execute('insert into bars values(?,?)',('x',min(m.expected('2026-11-08',[('18:00','19:00')],15))))
            m.import_index_map(self.c,[dict(security_id='13',segment='NSE_EQ')])
            m.audit_dhan(self.c,src,'2026-11-08','2026-11-09')
            self.assertEqual(self.c.execute('select missing,expected from gaps').fetchone(),(3,4))

if __name__=='__main__': unittest.main()
