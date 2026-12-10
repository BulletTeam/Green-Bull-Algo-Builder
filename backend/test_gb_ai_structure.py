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

    def test_regime_receipt_cannot_bypass_source_validation(self):
        from gb_ai_regime import analyze
        sample=rows(61)
        regime=analyze(sample,TODAY)
        self.assertEqual(structure(sample,TODAY,regime=regime),
                         structure(sample,TODAY))
        report=structure(sample,TODAY)
        self.assertEqual(report["observation_sha256"],regime["observation_sha256"])
        self.assertEqual(report["version"],"v5_structure_v1")  # Existing Desk renderer contract.
        self.assertEqual(report["observation_receipt_version"],2)
        changed=[dict(r) for r in sample];changed[-1]["volume"]="2000"
        with self.assertRaisesRegex(ValueError,"does not match"):
            structure(changed,TODAY,regime=regime)
        with self.assertRaises(ValueError):structure(sample,TODAY+timedelta(days=1),regime=regime)
        for invalid in (dict(regime,quality={}),dict(regime,live=True),{},True):
            with self.assertRaises(ValueError):structure(sample,TODAY,regime=invalid)
        changed[-1]["volume"]="-1"
        with self.assertRaises(ValueError):structure(changed,TODAY,regime=regime)

    def test_structure_quality_is_independent(self):
        from gb_ai_regime import analyze
        sample=rows(61);regime=analyze(sample,TODAY)
        result=structure(sample,TODAY,regime=regime)
        result["quality"]["observations"]=0
        self.assertEqual(regime["quality"]["observations"],61)

    def test_revision_and_missing_volume_are_explicit(self):
        from gb_ai_regime import analyze
        sample=rows(61)
        receipt=analyze(sample,TODAY)
        revised=[dict(r) for r in sample]
        revised[-1]["fetched_at"]="2025-12-31T19:00:00+05:30"
        with self.assertRaisesRegex(ValueError,"does not match"):
            structure(revised,TODAY,regime=receipt)
        self.assertNotEqual(structure(revised,TODAY)["observation_sha256"],
                            receipt["observation_sha256"])
        revised[-1]["volume"]=None
        result=structure(revised,TODAY)
        self.assertEqual(result["quality"]["missing_volume"],1)
        self.assertIsNone(result["metrics"]["mean_turnover_proxy60"])
        self.assertIsNone(result["metrics"]["volume_ratio5_50"])
        self.assertFalse(result["execution_eligible"])
        self.assertFalse(result["live"])

    def test_invalid(self):
        for a in (rows(121),rows(50,volume=lambda i:-1)):
            with self.assertRaises(ValueError):structure(a,TODAY)
        self.assertFalse(structure(rows(120),TODAY)['execution_eligible'])

if __name__=='__main__':unittest.main()
