import unittest
from decimal import Decimal as D, ROUND_UP, localcontext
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

    def test_pair_shape_and_type_are_validated_before_sampling(self):
        for sample in (None, [(D(1),)], [(D(1),D(1),D(1))], [D(1)], [(D(1),1)]):
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                simulate(sample)

    def test_extreme_magnitude_is_an_explicit_unavailable_state(self):
        result=simulate([(D('1e999999'),D(1))]*MIN_PERIODS)
        self.assertEqual(result['status'],'magnitude_unavailable')
        self.assertIsNone(result['metrics'])

    def test_caller_decimal_context_cannot_change_resampling(self):
        sample=[(D('1.000001666666'),D(1))]*MIN_PERIODS
        expected=simulate(sample)
        with localcontext() as ctx:
            ctx.prec=5
            ctx.rounding=ROUND_UP
            ctx.Emax=4
            self.assertEqual(simulate(sample),expected)

    def test_walkforward_uses_test_only(self):
        self.assertIsNone(walkforward(rows(145))['bootstrap'])
        self.assertEqual(walkforward(rows(206))['bootstrap']['status'],'insufficient_sample')
        r=walkforward(rows(266))
        self.assertEqual(r['bootstrap']['sample_periods'],r['metrics']['tested_periods'])
        self.assertEqual(r['bootstrap']['status'],'historical_resampling')
        self.assertEqual(r['bootstrap']['metrics']['excess_p95_pp'],'0.0000')


    def test_distilled_receipt_binds_cutoff_instrument_and_acquisition(self):
        from copy import deepcopy
        from datetime import date
        from unittest.mock import Mock
        from gb_backend.web.desk_gb_ai import _distilled_blind_data
        auth=Mock()
        context={'exchange':'NSE','symbol':'FIXTURE'}
        day=date(2020,1,2)
        sample=rows(2)
        for b in sample:b['fetched_at']=b['day']+'T13:00:00Z'
        data={**context,'source':'stored_yahoo_daily','live':False,'execution_eligible':False,
              'status':'stored_history','instrument':{'id':'immutable-instrument'},'bars':sample,'metrics':{'latest_close':'101'}}
        auth._stored_instrument_research.return_value=data
        a,ident=_distilled_blind_data(auth,context,day)
        auth._stored_instrument_research.assert_called_once_with(context,through_day=day)
        self.assertEqual(ident,'immutable-instrument')
        self.assertEqual(a['brand'],'GB AI')
        self.assertEqual(a['through_day'],'2020-01-02')
        self.assertFalse(a['execution_eligible'])
        other=deepcopy(data)
        other['bars'][0]['fetched_at']='2020-01-01T14:00:00Z'
        auth._stored_instrument_research.return_value=other
        b,_=_distilled_blind_data(auth,context,day)
        self.assertNotEqual(a['evidence_sha256'],b['evidence_sha256'])
        self.assertEqual(a['evidence'],b['evidence'])

    def test_large_bootstrap_outcome_is_explicitly_unavailable(self):
        r=simulate([(D(100),D(1))]*MIN_PERIODS)
        self.assertEqual(r['status'],'magnitude_unavailable')
        self.assertIsNone(r['metrics'])
        self.assertIn('not calibrated',r['limitations'][1])

if __name__=='__main__':unittest.main()
