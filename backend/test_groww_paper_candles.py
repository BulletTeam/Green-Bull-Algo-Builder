import unittest
from unittest.mock import patch
from datetime import datetime, timedelta
from groww_paper_candles import bounds, normalize, IST


class Tests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026,12,3,9,18,15,tzinfo=IST)
        self.start,self.end = bounds(self.now)

    def row(self, minute=0, volume=10):
        return [(self.start+timedelta(minutes=minute)).isoformat(),100,102,99,101,volume,None]

    def norm(self, rows, segment='FNO', interval=1):
        return normalize({'candles':rows,'interval_in_minutes':interval},self.start,self.end,segment=segment)

    def test_complete_and_boundary(self):
        result=self.norm([self.row(i) for i in range(4)])
        self.assertEqual(len(result['rows']),3)
        self.assertEqual(result['missing_minutes'],0)
        self.assertFalse(result['execution_eligible'])
        self.assertFalse(result['continuity_verified'])

    def test_gap_and_empty(self):
        self.assertEqual(self.norm([self.row(1)])['missing_minutes'],2)
        self.assertEqual(self.norm([])['missing_minutes'],3)

    def test_missing_volume(self):
        self.assertIsNone(self.norm([self.row(volume=None)],'CASH')['rows'][0][-1])
        for v in (None,-1,True,1.5):
            with self.assertRaises(ValueError):self.norm([self.row(volume=v)])

    def test_bad_time_or_order(self):
        for rows in ([self.row(-1)],[self.row(4)],[self.row(1),self.row(0)],[self.row(0)]*2):
            with self.assertRaises(ValueError):self.norm(rows)

    def test_invalid_price_and_interval(self):
        for value in (float('nan'),True,-1,200):
            row=self.row();row[1]=value
            with self.assertRaises(ValueError):self.norm([row])
        for interval in (5,True,None):
            with self.assertRaises(ValueError):self.norm([],interval=interval)

    def test_bounds(self):
        self.assertEqual(bounds(self.now.replace(hour=17))[1].hour,15)
        for now in (self.now.replace(hour=8),self.now+timedelta(days=2),self.now.replace(tzinfo=None)):
            with self.assertRaises(ValueError):bounds(now)

    def test_aware_timestamp(self):
        row=self.row();row[0]='2026-12-03T03:45:00+00:00'
        self.assertEqual(self.norm([row])['rows'][0][0],self.norm([self.row()])['rows'][0][0])

    def test_standalone_probe_still_verifies_every_request(self):
        from groww_paper_candles import fetch
        args=dict(exchange='NSE',segment='CASH',groww_symbol='NSE-NIFTY',now=self.now)
        with patch('groww_sdk_probe.verify_account',return_value='token') as verify, \
             patch('groww_readonly.payload',return_value={'candles':[],'interval_in_minutes':1}) as read:
            fetch(None,'token','FIXTURE',**args)
            fetch(None,'token','FIXTURE',**args)
            self.assertEqual(verify.call_count,2)
            self.assertEqual(read.call_count,2)
            with self.assertRaises(ValueError):fetch(None,'token','FIXTURE',**{**args,'exchange':'BAD'})
            self.assertEqual(verify.call_count,2)


    def test_invalid_window_never_reports_negative_or_fabricated_coverage(self):
        body={'candles':[],'interval_in_minutes':1}
        for start,end in ((self.end,self.start),(self.start,self.start),
                          (self.start,self.end+timedelta(days=1)),
                          (self.start.replace(hour=8),self.end),
                          (self.start,self.end.replace(hour=16)),
                          (self.start.replace(second=1),self.end),
                          (self.start.replace(tzinfo=IST),self.end.replace(tzinfo=IST)),
                          (self.start+timedelta(days=2),self.end+timedelta(days=2))):
            with self.subTest(start=start,end=end),self.assertRaisesRegex(ValueError,"invalid_completed_candle_window"):
                normalize(body,start,end,segment="CASH")
        with self.assertRaises(ValueError):
            normalize(body,self.start,self.end,segment="CASH",include_oi=1)


if __name__=='__main__':unittest.main()
