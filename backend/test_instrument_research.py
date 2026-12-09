import unittest
from datetime import date,timedelta
from instrument_research import summarize


def rows(prices):
    return [dict(day=str(date(2026,1,1)+timedelta(days=i)),open=str(p),high=str(p+1),low=str(p-1),close=str(p)) for i,p in enumerate(prices)]


class Tests(unittest.TestCase):
    def test_empty_and_short(self):
        self.assertIsNone(summarize([])['latest_close'])
        r=summarize(rows([100,110]))
        self.assertEqual(r['last_observation_change_pct'],'10.0000')
        self.assertIsNone(r['sma20']);self.assertIsNone(r['rsi14'])
    def test_rising(self):
        r=summarize(rows(range(100,150)))
        self.assertEqual(r['sma20'],'139.5000')
        self.assertEqual(r['sma50'],'124.5000')
        self.assertEqual(r['rsi14'],'100.0000')
        self.assertEqual(r['range20_high'],'150.0000')
        self.assertEqual(r['range20_low'],'129.0000')
    def test_falling_and_flat(self):
        self.assertEqual(summarize(rows(range(150,100,-1)))['rsi14'],'0.0000')
        self.assertIsNone(summarize(rows([100]*20))['rsi14'])
    def test_bad_order_and_values(self):
        for r in (list(reversed(rows([100,101]))),[{**rows([100])[0],'close':'NaN'}],[{**rows([100])[0],'high':'90'}],rows([100]*121)):
            with self.assertRaises(ValueError):summarize(r)
    def test_observation_not_calendar_returns(self):
        r=rows([100,101,102,103,104,105]);r[-1]['day']='2026-03-01'
        self.assertEqual(summarize(r)['change_5_observations_pct'],'5.0000')

    def test_chart_overlay_and_research_share_validated_bar_sequence(self):
        from instrument_research import chart_sma_series

        sample=rows(range(100,155))
        summary=summarize(sample)
        overlay=chart_sma_series(sample)
        self.assertEqual([r['day'] for r in overlay],[r['day'] for r in sample])
        self.assertIsNone(overlay[18]['sma20'])
        self.assertEqual((overlay[-1]['sma20'],overlay[-1]['sma50']),(summary['sma20'],summary['sma50']))
        malformed=(
            list(reversed(sample[:2])),
            [dict(sample[0],day='20260101')],
            [dict(sample[0],high='90')],
            [dict(sample[0],close='NaN')],
        )
        for bad in malformed:
            with self.subTest(bad=bad):
                for consumer in (summarize,chart_sma_series):
                    with self.assertRaises(ValueError):
                        consumer(bad)

if __name__=='__main__':unittest.main()
