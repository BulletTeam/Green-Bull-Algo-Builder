import unittest
from datetime import date,timedelta
from decimal import Decimal as D
from gb_ai_structure import structure
from gb_ai_regime import analyze

TODAY=date(2026,1,1)


def rows(n,price=lambda i:100+i,volume=lambda i:1000):
    return [dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),
                 fetched_at='2025-12-31T18:00:00+05:30',open=str(price(i)),high=str(price(i)),
                 low=str(price(i)),close=str(price(i)),volume=volume(i)) for i in range(n)]


class Tests(unittest.TestCase):
    def test_short(self):
        self.assertTrue(all(v is None for v in structure(rows(49),TODAY)['metrics'].values()))

    def test_flat(self):
        m=structure(rows(120,lambda i:100),TODAY)['metrics']
        self.assertEqual(m['amihud60_scaled'],'0.0000')
        self.assertEqual(m['mean_turnover_proxy60'],'100000.0000')
        self.assertEqual(m['volume_ratio5_50'],'1.0000')
        self.assertIsNone(m['ou_beta60']);self.assertIsNone(m['ou_half_life_observations'])

    def test_liquidity_scaling(self):
        a=structure(rows(61),TODAY)['metrics'];b=structure(rows(61,volume=lambda i:2000),TODAY)['metrics']
        self.assertAlmostEqual(float(a['amihud60_scaled']),2*float(b['amihud60_scaled']),places=3)
        self.assertEqual(D(b['mean_turnover_proxy60']),2*D(a['mean_turnover_proxy60']))

    def test_missing_volume(self):
        a=rows(120);a[-1]['volume']=None
        m=structure(a,TODAY)['metrics'];self.assertIsNone(m['amihud60_scaled']);self.assertIsNone(m['volume_ratio5_50'])
        self.assertIsNotNone(m['ou_beta60'])

    def test_dry_up(self):
        m=structure(rows(60,volume=lambda i:0 if i>=55 else 1000),TODAY)['metrics']
        self.assertEqual(m['volume_ratio5_50'],'0.0000')
        self.assertIsNone(structure(rows(61,volume=lambda i:0),TODAY)['metrics']['volume_ratio5_50'])

    def test_ou_geometric(self):
        m=structure(rows(120,lambda i:D(100)*D('1.01')**i),TODAY)['metrics']
        self.assertEqual(m['ou_beta60'],'-0.0392')
        self.assertEqual(m['ou_half_life_observations'],'17.3264')

    def test_cached_regime_cannot_bypass_validation_or_supply_unrelated_quality(self):
        sample=rows(10)
        wrong=analyze(sample[:-1],TODAY)
        with self.assertRaises(ValueError):structure(sample,TODAY,regime=wrong)
        valid=analyze(sample,TODAY)
        sample[-1]['close']='NaN'
        with self.assertRaises(ValueError):structure(sample,TODAY,regime=valid)

    def test_confirmed_pivots_are_anchored_and_do_not_look_beyond_the_sample(self):
        sample=rows(8,lambda i:[98,100,110,104,101,94,102,107][i])
        result=structure(sample,TODAY)
        annotations=result['annotations']
        self.assertEqual([(a['kind'],a['day'],a['confirmed_by'],a['price']) for a in annotations],
            [('swing_high',sample[2]['day'],sample[4]['day'],'110.0000'),
             ('swing_low',sample[5]['day'],sample[7]['day'],'94.0000')])
        self.assertEqual([x['kind'] for x in structure(sample[:-1],TODAY)['annotations']],['swing_high'])
        self.assertFalse(result['execution_eligible'])
        self.assertEqual(structure(rows(8,lambda i:100),TODAY)['annotations'],[])

    def test_invalid(self):
        for a in (rows(121),rows(50,volume=lambda i:-1)):
            with self.assertRaises(ValueError):structure(a,TODAY)
        self.assertFalse(structure(rows(120),TODAY)['execution_eligible'])

if __name__=='__main__':unittest.main()
