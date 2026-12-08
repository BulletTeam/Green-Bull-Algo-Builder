import unittest
from decimal import Decimal as D
from gb_ai_bootstrap import simulate, MIN_PERIODS, MAX_PERIODS
from gb_ai_walkforward import walkforward
from test_gb_ai_walkforward import rows


class Tests(unittest.TestCase):
    def test_insufficient(self):
        self.assertIsNone(simulate([(D(1),D(1))]*(MIN_PERIODS-1))['metrics'])

    def test_flat(self):
        r=simulate([(D(1),D(1))]*30)
        self.assertEqual(r['status'],'historical_resampling')
        self.assertTrue(all(v=='0.0000' for v in r['metrics'].values()))

    def test_constant_loss(self):
        r=simulate([(D('0.99'),D(1))]*30)['metrics']
        expected=format(((D('0.99')**30-1)*100).quantize(D('0.0001')),'f')
        self.assertEqual(r['return_p05_pct'],expected)
        self.assertEqual(r['return_p95_pct'],expected)
        self.assertEqual(r['loss_path_pct'],'100.0000')
        self.assertEqual(r['drawdown_p95_pct'],str(-D(expected)))

    def test_paired_and_reproducible(self):
        p=[(D('1.02'),D('1.02')),(D('0.99'),D('0.99'))]*15
        a=simulate(p);self.assertEqual(a,simulate(p))
        m=a['metrics'];self.assertEqual(m['excess_p05_pp'],'0.0000')
        self.assertEqual(m['excess_p95_pp'],'0.0000')
        self.assertLessEqual(D(m['return_p05_pct']),D(m['return_p50_pct']))
        self.assertLessEqual(D(m['return_p50_pct']),D(m['return_p95_pct']))

    def test_invalid(self):
        for p in ([(D(0),D(1))],[(D('NaN'),D(1))],[(D(1),D(1))]*(MAX_PERIODS+1)):
            with self.assertRaises(ValueError):simulate(p)

    def test_exact_pair_shape_and_magnitude(self):
        for invalid in (None,{},[D(1)],[(D(1),)],[(D(1),D(1),D(1))],
                        [(1,D(1))],[(D("1e100"),D(1))],[(D("1e-100"),D(1))]):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                simulate(invalid)
        r=simulate([(D("100"),D(1))]*30)
        self.assertEqual(r["status"],"magnitude_unavailable")
        self.assertIsNone(r["metrics"])

    def test_sample_hash_covers_order_and_both_factors(self):
        p=[(D("1.01"),D(1)),(D("0.99"),D(1))]
        a=simulate(p)
        self.assertEqual(len(a["sample_sha256"]),64)
        self.assertEqual(a,simulate(tuple(p)))
        self.assertNotEqual(a["sample_sha256"],simulate(p[::-1])["sample_sha256"])
        self.assertNotEqual(a["sample_sha256"],simulate([p[0],(D("0.99"),D("1.01"))])["sample_sha256"])
        self.assertFalse(a["execution_eligible"])

    def test_walkforward_uses_test_only(self):
        self.assertIsNone(walkforward(rows(145))['bootstrap'])
        self.assertEqual(walkforward(rows(206))['bootstrap']['status'],'insufficient_sample')
        r=walkforward(rows(266))
        self.assertEqual(r['bootstrap']['sample_periods'],r['metrics']['tested_periods'])
        self.assertEqual(r['bootstrap']['status'],'historical_resampling')
        self.assertEqual(r['bootstrap']['metrics']['excess_p95_pp'],'0.0000')

if __name__=='__main__':unittest.main()
