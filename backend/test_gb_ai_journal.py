import unittest
from datetime import date,timedelta
from gb_ai_journal import snapshot,evaluate


def rows(n,start=date(2025,1,1)):
    return [dict(day=(start+timedelta(days=i)).isoformat(),fetched_at='2025-04-01T00:00:00+00:00',
                 open=str(100+i),high=str(100+i),low=str(100+i),close=str(100+i)) for i in range(n)]


def data(n=50):
    return dict(live=False,execution_eligible=False,source='stored_yahoo_daily',
                instrument={'id':'fixture','isin':'fixture'},bars=rows(n))


class Tests(unittest.TestCase):
    def test_frozen_snapshot(self):
        d=data();p,h=snapshot(d);self.assertEqual(p['rule']['signal'],'long')
        self.assertEqual(len(h),64);self.assertEqual(snapshot(d),(p,h))
        d['bars'][-1]['fetched_at']='2025-04-01T00:01:00+00:00'
        self.assertNotEqual(snapshot(d)[1],h)
        self.assertEqual(p['evidence'][-1]['fetched_at'],'2025-04-01T00:00:00+00:00')

    def test_insufficient_or_unsafe(self):
        for d in (data(49),{**data(),'live':True},{**data(),'instrument':None}):
            with self.assertRaises(ValueError):snapshot(d)

    def test_snapshot_never_copies_account_or_mutable_instrument_extras(self):
        d=data()
        d['instrument'].update(private_account='never persist', credentials={'fixture':'not market evidence'})
        d['bars'][-1]['user_note']='not market evidence'
        p,h=snapshot(d)
        self.assertEqual(p['instrument'],{'id':'fixture','isin':'fixture'})
        self.assertNotIn('user_note',p['evidence'][-1])
        d['instrument']['isin']='later'
        self.assertEqual(p['instrument']['isin'],'fixture')
        self.assertNotEqual(snapshot(d)[1],h)

    def test_rejects_missing_provenance_and_non_research_contract(self):
        d=data()
        d['bars'][-1]['fetched_at']='2025-04-01T00:00:00'
        with self.assertRaises(ValueError):snapshot(d)
        p,_=snapshot(data())
        for change in ({'execution_eligible':True},{'source':'live'},{'rule':{'rule':'unknown','signal':'long'}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                evaluate(dict(p,**change),date(2025,4,1),[])
        with self.assertRaises(ValueError):
            evaluate(p,date(2025,1,1),[])

    def test_pending(self):
        p,_=snapshot(data());r=evaluate(p,date(2025,4,1),rows(5,date(2025,4,2)))
        self.assertEqual(r['status'],'awaiting_observations');self.assertIsNone(r['metrics'])

    def test_long(self):
        p,_=snapshot(data());r=evaluate(p,date(2025,4,1),rows(6,date(2025,4,2)))
        self.assertEqual(r['metrics']['rule_return_pct'],'4.7902')
        self.assertEqual(r['metrics']['excess_return_pp'],'0.0000')
        self.assertTrue(r['metrics']['active_profitable'])

    def test_cash_abstention(self):
        p,_=snapshot(data());p['rule']['signal']='cash';r=evaluate(p,date(2025,4,1),rows(6,date(2025,4,2)))
        self.assertEqual(r['metrics']['rule_return_pct'],'0.0000');self.assertIsNone(r['metrics']['active_profitable'])

    def test_no_retroactive_outcome(self):
        p,_=snapshot(data())
        for a in (rows(6,date(2025,4,1)),rows(7,date(2025,4,2))):
            with self.assertRaises(ValueError):evaluate(p,date(2025,4,1),a)

if __name__=='__main__':unittest.main()
