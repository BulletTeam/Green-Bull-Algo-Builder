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

    def test_xray_replay_agrees_with_validated_overlay_without_using_next_observation(self):
        from instrument_research import chart_sma_series
        from gb_backend.ai.research_evidence import chart_xray

        bars=rows(range(100,123))
        for bar in bars:
            bar["volume"]="10"
        # A calendar gap must not insert observations or shift the overlay.
        bars[-1]["day"]="2026-03-01"
        bars[-1]["volume"]="1000"
        prefix=bars[:-1]
        xray=chart_xray(bars)
        self.assertEqual(xray[:-1],chart_xray(prefix))
        self.assertEqual(xray[-2]["relative_volume20"],"1.0000")
        self.assertEqual(xray[-1]["relative_volume20"],"100.0000")
        self.assertEqual([r["day"] for r in xray],[r["day"] for r in chart_sma_series(bars)])
        for malformed in (dict(bars[-1],day=bars[-2]["day"]),dict(bars[-1],low="999")):
            for consumer in (summarize,chart_sma_series,chart_xray):
                with self.subTest(consumer=consumer.__name__,bar=malformed),self.assertRaises(ValueError):
                    consumer(prefix+[malformed])
        for volume in ("NaN","1.5","-1"):
            with self.subTest(volume=volume),self.assertRaisesRegex(ValueError,"invalid research volume"):
                chart_xray(prefix+[dict(bars[-1],volume=volume)])
        self.assertIsNone(chart_xray(prefix+[dict(bars[-1],volume=None)])[-1]["relative_volume20"])

if __name__=='__main__':unittest.main()
