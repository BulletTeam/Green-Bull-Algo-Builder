import unittest
from datetime import date,timedelta
from decimal import ROUND_UP,localcontext
from gb_ai_regime import analyze,MAX_REGIME_BARS

TODAY=date(2026,1,1)


def rows(n,price=lambda i:100+i):
    return [dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),
                 fetched_at='2025-12-31T18:00:00+05:30',open=str(price(i)),high=str(price(i)),
                 low=str(price(i)),close=str(price(i)),volume='1000') for i in range(n)]


class Tests(unittest.TestCase):
    def test_insufficient(self):
        for n in (0,119):
            r=analyze(rows(n),TODAY);self.assertIsNone(r['regime']);self.assertIsNone(r['metrics'])

    def test_uptrend(self):
        r=analyze(rows(252),TODAY)
        self.assertEqual(r['regime'],'BULL_CALM');self.assertEqual(r['metrics']['ma_window'],200)
        self.assertEqual(r['metrics']['drawdown_from_sample_peak_pct'],'0.0000')
        self.assertFalse(r['execution_eligible'])

    def test_downtrend(self):
        r=analyze(rows(120,lambda i:300-i),TODAY)
        self.assertEqual(r['regime'],'BEAR_VOLATILE');self.assertEqual(r['metrics']['ma_window'],120)
        self.assertEqual(r['metrics']['drawdown_from_sample_peak_pct'],'-39.6667')

    def test_flat(self):
        r=analyze(rows(120,lambda i:100),TODAY)
        self.assertEqual(r['regime'],'CONSOLIDATION');self.assertEqual(r['metrics']['log_vol20_pct'],'0.0000')

    def test_quality_flags(self):
        a=rows(2,lambda i:100 if i==0 else 125)
        a[1].update(day='2025-01-15',volume='0');a[0]['volume']=None
        q=analyze(a,TODAY)['quality']
        self.assertEqual(q['gaps_over_7_calendar_days'],1);self.assertEqual(q['close_jumps_ge_20_pct'],1)
        self.assertEqual(q['missing_volume'],1);self.assertEqual(q['zero_volume'],1)
        self.assertTrue(q['review_required']);self.assertFalse(q['session_coverage_verified'])

    def test_explicit_archive_freshness_never_implies_execution_readiness(self):
        history=rows(120)
        stale=analyze(history,TODAY)
        self.assertEqual(stale['quality']['evidence_state'],'stale_archive')
        self.assertFalse(stale['execution_eligible'])
        fresh=rows(2)
        fresh[0]['day']='2025-12-29';fresh[1]['day']='2025-12-30'
        self.assertEqual(analyze(fresh,TODAY)['quality']['evidence_state'],'historical_only')
        fresh[1]['volume']=None
        self.assertEqual(analyze(fresh,TODAY)['quality']['evidence_state'],'review_required')

    def test_no_future_receipt_or_nonnumeric_observation(self):
        for change in ({'fetched_at':'2026-01-02T00:01:00+05:30'}, {'close':'not-a-price'}, {'volume':'1e40'}):
            sample=rows(2);sample[-1].update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):analyze(sample,TODAY)

    def test_regime_is_independent_of_caller_rounding(self):
        sample=rows(120,lambda i:300-i)
        expected=analyze(sample,TODAY)
        with localcontext() as ctx:
            ctx.rounding=ROUND_UP
            self.assertEqual(analyze(sample,TODAY),expected)

    def test_reject_invalid(self):
        for change in ({'day':'2026-01-01'},{'day':'2025-01-01'},{'volume':'-1'},
                       {'fetched_at':'2024-12-31T18:00:00+05:30'},{'low':'1000'},{'close':'NaN'}):
            a=rows(2);a[-1].update(change)
            with self.assertRaises(ValueError):analyze(a,TODAY)
        with self.assertRaises(ValueError):analyze(rows(MAX_REGIME_BARS+1),TODAY)

if __name__=='__main__':unittest.main()
