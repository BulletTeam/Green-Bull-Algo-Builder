import datetime as dt
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from event_ingest import read_equity_events


class EventIngestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'gb_equity.db'
        self.now = dt.datetime(2026, 11, 28, tzinfo=dt.timezone.utc)
        self.isin = 'INE000A01001'
        with sqlite3.connect(self.path) as c:
            c.executescript('''CREATE TABLE snapshots(isin TEXT,dataset TEXT,observed_on TEXT,
                source TEXT,payload TEXT,fetched_at TEXT,PRIMARY KEY(isin,dataset,observed_on,source));
                CREATE TABLE sync_state(isin TEXT,dataset TEXT,last_success TEXT,last_attempt TEXT,
                status TEXT,detail TEXT,PRIMARY KEY(isin,dataset));''')

    def put(self, dataset, payload, day='2026-11-26', status='ok'):
        stamp = day+'T12:00:00+05:30'
        raw = json.dumps(payload)
        with sqlite3.connect(self.path) as c:
            c.execute('INSERT INTO snapshots VALUES(?,?,?,?,?,?)', (self.isin,dataset,day,'yahoo',raw,stamp))
            c.execute('INSERT OR REPLACE INTO sync_state VALUES(?,?,?,?,?,?)',
                      (self.isin,dataset,stamp,stamp,status,''))
        return raw

    def read(self):
        return read_equity_events(self.path,self.isin,now=self.now)

    def test_dates_raw_payload_and_repeatability(self):
        raw = self.put('earnings_history',dict(index=['2026-09-30T00:00:00.000'],
            columns=['epsActual'],data=[[12.5]]))
        self.put('calendar',{'Earnings Date':['2026-12-10','2026-12-12'],
                            'Ex-Dividend Date':'2026-12-03','Revenue Average':123})
        result = self.read()
        self.assertEqual(result,self.read())
        self.assertEqual(result['coverage'],dict(announcements='missing',earnings_history='available',calendar='available'))
        history, expected, dividend = result['observations']
        self.assertEqual((history['event_day'],history['date_kind'],history['raw_payload']),
                         ('2026-09-30','fiscal_period_end',raw))
        self.assertEqual((expected['event_day'],expected['event_end_day']),('2026-12-10','2026-12-12'))
        self.assertEqual(dividend['date_kind'],'ex_dividend_date')
        self.assertEqual(len({r['evidence_digest'] for r in result['observations']}),3)

    def test_missing_stale_failed_and_malformed(self):
        self.assertEqual(self.read()['coverage']['calendar'],'missing')
        self.put('calendar',{'Dividend Date':'2026-11-30'},day='2026-11-01')
        self.put('earnings_history',{'index':[],'columns':['epsActual'],'data':[]},status='error')
        result = self.read()
        self.assertEqual(result['coverage']['calendar'],'stale')
        self.assertEqual(result['coverage']['earnings_history'],'failed')
        self.assertEqual(len(result['observations']),1)
        self.put('calendar',{'Earnings Date':['2026-12-12','2026-12-10']})
        self.assertEqual(self.read()['coverage']['calendar'],'failed')
        self.assertEqual(self.read()['observations'],[])
        self.assertEqual(read_equity_events(self.path.parent/'missing.db',self.isin,now=self.now)['coverage']['calendar'],'missing')


if __name__ == '__main__':
    unittest.main()
