import unittest
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_UP, localcontext
from gb_ai_quant import features, cost_sensitivity


def rows(n, price=lambda i:100):
    return [dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),
                 open=str(price(i)),high=str(price(i)+1),low=str(price(i)-1),close=str(price(i))) for i in range(n)]


class Tests(unittest.TestCase):
    def test_short(self):
        self.assertTrue(all(v is None for v in features(rows(59)).values()))
        self.assertIsNone(features(rows(60))['variance_ratio5_60'])
        self.assertIsNone(features(rows(89))['trend90_r2'])

    def test_constant(self):
        r=features(rows(90))
        self.assertIsNone(r['variance_ratio5_60'])
        self.assertIsNone(r['trend90_r2'])
        self.assertEqual(r['true_range_ratio10_50'],'1.0000')
        self.assertEqual(r['downside_deviation60_pct'],'0.0000')
        self.assertFalse(r['contracting_ranges30'])

    def test_log_trend(self):
        r=features(rows(90,lambda i:D(100)*D('1.01')**i))
        self.assertEqual(r['trend90_r2'],'1.0000')
        self.assertEqual(r['trend90_log_slope_pct'],'0.9950')
        self.assertEqual(r['downside_deviation60_pct'],'0.0000')

    def test_downside(self):
        r=features(rows(61,lambda i:D(100)*D('0.99')**i))
        self.assertEqual(r['downside_deviation60_pct'],'1.0000')

    def test_variance_ratio(self):
        r=features(rows(61,lambda i:100 if i%2==0 else 110))
        self.assertEqual(r['variance_ratio5_60'],'0.2002')

    def test_contraction(self):
        a=rows(60)
        for i,r in enumerate(a):
            spread=10 if i<30 else (6 if i<40 else (4 if i<50 else 2))
            r.update(high=str(100+spread),low=str(100-spread))
        r=features(a)
        self.assertTrue(r['contracting_ranges30'])
        self.assertEqual(r['true_range_ratio10_50'],'0.3125')

    def test_cost_sensitivity(self):
        r=cost_sensitivity([(True,D(100),D(110)),(False,D(110),D(99))])
        self.assertEqual(r[0]['rule_return_pct'],'10.0000')
        self.assertEqual(r[0]['benchmark_return_pct'],'-1.0000')
        self.assertEqual(r[1]['rule_return_pct'],'9.7802')
        self.assertLess(D(r[-1]['rule_return_pct']),D(r[1]['rule_return_pct']))

    def test_cost_scenarios_require_verified_pairs_and_real_signal_type(self):
        self.assertEqual(cost_sensitivity([]),[])
        for sample in ([(0,D(100),D(110))],[(True,D(100),D(0))],
                       [(True,D('NaN'),D(110))],[(True,D(100))]):
            with self.subTest(sample=sample),self.assertRaises(ValueError):
                cost_sensitivity(sample)

    def test_consistent_features_under_caller_context(self):
        sample=rows(90,lambda i:100+i%7)
        expected=features(sample)
        with localcontext() as ctx:
            ctx.rounding=ROUND_UP
            ctx.Emax=4
            self.assertEqual(features(sample),expected)

    def test_extreme_prices_are_not_used_to_invent_an_indicator(self):
        sample=rows(61)
        sample[-2].update(open='1e-100000',high='1e-100000',low='1e-100000',close='1e-100000')
        with self.assertRaises(ValueError):features(sample)

    def test_cost_sensitivity_rejects_invalid_assumptions(self):
        for invalid in (None,{},[(1,D(100),D(110))],
                        [(True,D(0),D(100))],[(True,D(100),D("NaN"))],
                        [(True,D(100),D("Infinity"))],[(True,D(100),D(-1))],
                        [(True,D(100),D(110))]*1001):
            with self.subTest(invalid=str(invalid)[:100]),self.assertRaises(ValueError):
                cost_sensitivity(invalid)
        self.assertEqual(cost_sensitivity([(True,"100","110")])[0]["rule_return_pct"],"10.0000")
        with self.assertRaises(ValueError):
            cost_sensitivity([(True,"0.00000001","999999999999")]*3)

    def test_quantitative_precision_and_r_squared_bounds(self):
        a=rows(90,lambda i:D(100)*D("1.01")**i)
        score=D(features(a)["trend90_r2"])
        self.assertTrue(0<=score<=1)
        a[0].update(open="1e-20",high="1e-20",low="1e-20",close="1e-20")
        with self.assertRaises(ValueError):features(a)

    def test_incomplete_windows_and_invalid_history_are_not_confidence(self):
        short=features(rows(59))
        self.assertTrue(all(value is None for value in short.values()))
        completed=features(rows(61,lambda i:D(100)+i))
        self.assertIsNotNone(completed["downside_deviation60_pct"])
        self.assertIsNone(completed["trend90_r2"])
        for bad in (None,{"rows":rows(61)},rows(60)+[{}]):
            with self.subTest(kind=type(bad).__name__),self.assertRaises(ValueError):
                features(bad)

    def test_cost_scenarios_preserve_cash_abstention(self):
        periods=[(False,"100","300"),(False,"300","30")]
        for scenario in cost_sensitivity(periods):
            self.assertEqual(scenario["rule_return_pct"],"0.0000")
            self.assertLess(D(scenario["benchmark_return_pct"]),0)
        self.assertEqual(periods,[(False,"100","300"),(False,"300","30")])

    def test_bad_history(self):
        a=rows(90);a[1]['day']=a[0]['day']
        with self.assertRaises(ValueError):features(a)

if __name__=='__main__':unittest.main()
