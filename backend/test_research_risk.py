import unittest
from research_risk import risk_metrics


def rows(values):
    return [dict(close=str(p), high=str(p+1), low=str(p-1)) for p in values]


class Tests(unittest.TestCase):
    def test_empty_and_short(self):
        self.assertTrue(all(v is None for v in risk_metrics([]).values()))
        self.assertIsNone(risk_metrics(rows([100]))['sample_max_drawdown_pct'])

    def test_flat(self):
        r=risk_metrics(rows([100]*21))
        self.assertEqual(r['atr14'],'2.0000')
        self.assertEqual(r['return_volatility20_pct'],'0.0000')
        self.assertEqual(r['bollinger20_upper'],'100.0000')
        self.assertEqual(r['bollinger20_lower'],'100.0000')

    def test_drawdown(self):
        self.assertEqual(risk_metrics(rows([100,120,90,110,80]))['sample_max_drawdown_pct'],'33.3333')
        self.assertEqual(risk_metrics(rows([100,110,120]))['sample_max_drawdown_pct'],'0.0000')

    def test_gap_true_range(self):
        self.assertEqual(risk_metrics(rows([100,120]+[120]*13))['atr14'],'3.3571')

    def test_bollinger_population(self):
        r=risk_metrics(rows([90,110]*10))
        self.assertEqual(r['bollinger20_mid'],'100.0000')
        self.assertEqual(r['bollinger20_upper'],'120.0000')
        self.assertEqual(r['bollinger20_lower'],'80.0000')
        self.assertIsNone(r['return_volatility20_pct'])

    def test_volatility_sample(self):
        r=risk_metrics(rows([100,110]*10+[100]))
        self.assertEqual(r['return_volatility20_pct'],'9.7934')

    def test_invalid_hlc_rejected_before_risk_calculation(self):
        row=rows([100])[0]
        for data in (None,{},[None],rows([100]*121),[dict(row,close="NaN")],
                     [dict(row,close="0")],[dict(row,low="101")],
                     [dict(row,high="99")],[dict(row,low="-1")],
                     [{"close":"100","high":"101"}]):
            with self.subTest(data=str(data)[:100]),self.assertRaises(ValueError):
                risk_metrics(data)

    def test_full_daily_scope_uses_chronology_and_ohlc_validation(self):
        full=[dict(row,day=f"2026-12-{i+1:02}",open=row["close"])
              for i,row in enumerate(rows([100,102,101]))]
        self.assertEqual(risk_metrics(full),risk_metrics(rows([100,102,101])))
        for data in (full[::-1],full+[full[-1]],[dict(full[0],open="200")],
                     [dict(full[0],day="20261201")],[full[0],rows([101])[0]]):
            with self.subTest(data=data),self.assertRaises(ValueError):
                risk_metrics(data)

    def test_completed_chart_scope_uses_chronology_and_ohlc_validation(self):
        start=1796259600000
        chart=[dict(row,start_ms=start+60_000*i,open=row["close"])
               for i,row in enumerate(rows([100,102,101]))]
        self.assertEqual(risk_metrics(chart),risk_metrics(rows([100,102,101])))
        for data in (chart[::-1],chart+[chart[-1]],[dict(chart[0],start_ms=start+1)],
                     [dict(chart[0],day="2026-12-01")],[chart[0],rows([101])[0]]):
            with self.subTest(data=data),self.assertRaises(ValueError):
                risk_metrics(data)

    def test_drawdown_duration_recovery_and_ulcer(self):
        r=risk_metrics(rows([100,80,90,100,95,97]))
        self.assertEqual(r["sample_max_drawdown_pct"],"20.0000")
        self.assertEqual(r["current_drawdown_pct"],"3.0000")
        self.assertEqual(r["current_underwater_observations"],2)
        self.assertEqual(r["longest_underwater_observations"],2)
        self.assertEqual(r["ulcer_index_pct"],"9.4340")
        self.assertEqual(risk_metrics(rows([100,90,100]))["current_underwater_observations"],0)

    def test_empirical_lower_tail_requires_twenty_observed_returns(self):
        self.assertIsNone(risk_metrics(rows([100]*20))["lower_tail_observations"])
        r=risk_metrics(rows([100]*20+[80]))
        self.assertEqual(r["lower_tail_observations"],1)
        self.assertEqual(r["lower_tail_5pct_boundary_return_pct"],"-20.0000")
        self.assertEqual(r["lower_tail_5pct_mean_return_pct"],"-20.0000")
        self.assertEqual(r["downside_deviation_pct"],"4.4721")
        self.assertEqual(r["return_observations"],20)
        r=risk_metrics(rows([100]*20+[90]+[90]*19+[72]))
        self.assertEqual(r["lower_tail_observations"],2)
        self.assertEqual(r["lower_tail_5pct_mean_return_pct"],"-15.0000")
        self.assertEqual(risk_metrics(rows([100]*21))["lower_tail_5pct_mean_return_pct"],"0.0000")

if __name__=='__main__':unittest.main()
