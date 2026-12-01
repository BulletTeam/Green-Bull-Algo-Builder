import sqlite3
import unittest
import gap_recovery as g
import reference_ingest as m

SRC='https://www.nseindia.com/companies-listing/corporate-filings-actions'
CAL='https://nsearchives.nseindia.com/content/circulars/test.pdf'
AH='SYMBOL,SERIES,PURPOSE,EX-DATE,RECORD DATE\n'
CH='segment,day,status,start,end,source\n'

def actions(rows): return (AH+rows).encode()
def calendar(rows): return (CH+rows).encode()

class Tests(unittest.TestCase):
    def setUp(self): self.a=m.actions_connect(':memory:'); self.c=g.connect(':memory:')
    def tearDown(self): self.a.close(); self.c.close()
    def test_actions_preserve_raw_and_null(self):
        self.assertEqual(m.import_actions(self.a,actions('ABC,EQ,Dividend and Bonus,30-Nov-2026,-\n'),SRC),1)
        r=self.a.execute('select ex_day,record_day,purpose,categories from action_events').fetchone()
        self.assertEqual(r,('2026-11-30',None,'Dividend and Bonus','["dividend", "bonus"]'))
    def test_duplicate_report(self):
        raw=actions('ABC,EQ,Split,2026-11-30,2026-11-30\n')
        self.assertEqual(m.import_actions(self.a,raw,SRC),1); self.assertEqual(m.import_actions(self.a,raw,SRC),0)
    def test_new_observation_no_overwrite(self):
        for purpose in ('Split','Split corrected'):
            m.import_actions(self.a,actions(f'ABC,EQ,{purpose},2026-11-30,-\n'),SRC)
        self.assertEqual(self.a.execute('select count(*) from action_events').fetchone()[0],2)
    def test_action_invalid_atomic(self):
        with self.assertRaises(ValueError): m.import_actions(self.a,actions('ABC,EQ,Bonus,2026-11-30,-\nXYZ,EQ,Split,bad,-\n'),SRC)
        self.assertEqual(self.a.execute('select count(*) from action_events').fetchone()[0],0)
    def test_invalid_source(self):
        for source in ('http://www.nseindia.com/a','https://www.nseindia.com.evil/a','https://x@www.nseindia.com/a'):
            with self.assertRaises(ValueError): m.source_url(source,'NSE')
    def test_special_and_closed(self):
        raw=calendar(f'NSE_EQ,2026-11-08,open,18:00,19:00,{CAL}\nNSE_EQ,2026-11-09,closed,,,{CAL}\n')
        self.assertEqual(m.import_sessions(self.c,raw),2); self.assertEqual(m.import_sessions(self.c,raw),2)
        self.assertEqual(self.c.execute('select day,start,end from sessions').fetchall(),[('2026-11-08','18:00:00','19:00:00')])
        self.assertEqual(self.c.execute('select status from reviewed_days order by day').fetchall(),[('open',),('closed',)])
    def test_calendar_revision(self):
        m.import_sessions(self.c,calendar(f'NSE_EQ,2026-11-08,open,18:00,19:00,{CAL}\n'))
        with self.assertRaises(ValueError): m.import_sessions(self.c,calendar(f'NSE_EQ,2026-11-08,closed,,,{CAL}\n'))
        self.assertEqual(self.c.execute('select count(*) from sessions').fetchone()[0],1)
    def test_overlap(self):
        with self.assertRaises(ValueError): m.import_sessions(self.c,calendar(f'NSE_EQ,2026-11-08,open,09:15,12:00,{CAL}\nNSE_EQ,2026-11-08,open,11:00,13:00,{CAL}\n'))
    def test_legacy_conflict(self):
        g.import_calendar(self.c,[dict(segment='NSE_EQ',day='2026-11-08',start='09:15',end='15:30',source='old')])
        with self.assertRaises(ValueError): m.import_sessions(self.c,calendar(f'NSE_EQ,2026-11-08,closed,,,{CAL}\n'))
    def test_wrong_exchange(self):
        with self.assertRaises(ValueError): m.import_sessions(self.c,calendar(f'BSE_EQ,2026-11-08,open,09:15,15:30,{CAL}\n'))
    def test_extra_csv_column(self):
        with self.assertRaises(ValueError): m.import_actions(self.a,actions('ABC,EQ,Bonus,2026-11-30,-,extra\n'),SRC)

if __name__=='__main__': unittest.main()
