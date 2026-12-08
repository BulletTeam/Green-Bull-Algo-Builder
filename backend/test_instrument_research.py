import unittest
from datetime import date,timedelta
from instrument_research import summarize,chart_sma_series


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
    def test_chart_overlay_matches_summary_prefix(self):
        data=rows(range(100,160))
        overlay=chart_sma_series(data)
        self.assertEqual(chart_sma_series([]),[])
        for index,item in enumerate(overlay):
            summary=summarize(data[:index+1])
            self.assertEqual(item['day'],data[index]['day'])
            for key in ('sma20','sma50'):
                self.assertEqual(item[key],summary[key])

    def test_chart_overlay_rejects_invalid_history(self):
        data=rows(range(100,150))
        for malformed in (data[::-1],data+[data[-1]],rows([100]*121),
                          [dict(data[0],day='20260101')],
                          [dict(data[0],low='110')],
                          [dict(data[0],close='NaN')],
                          [dict(data[0],close=None)],
                          [{'day':'2026-01-01','close':'100'}]):
            for calculate in (summarize,chart_sma_series):
                with self.subTest(calculate=calculate.__name__,size=len(malformed)),self.assertRaises(ValueError):
                    calculate(malformed)

    def test_observation_not_calendar_returns(self):
        r=rows([100,101,102,103,104,105]);r[-1]['day']='2026-03-01'
        self.assertEqual(summarize(r)['change_5_observations_pct'],'5.0000')

if __name__=='__main__':unittest.main()
