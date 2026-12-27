"""Base-frame stateful indicators cannot carry incomplete bar history."""
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from builder.tests import test_model_condition_bar_evidence as conditions
gb=conditions.gb


class BaseIndicatorGapEvidenceTests(unittest.TestCase):
    def data(self,missing=()):
        return conditions.ModelConditionBarEvidenceTests().fixture(100.+np.arange(25),missing=missing)

    def test_base_five_minute_sma_restarts_after_partial_group(self):
        D=self.data(missing=[7]);ind=gb.default_settings()['ind'];ind['ma1'].update(tf=0,type='sma',len=2)
        S,B=gb.compute_sources(D,5,ind)
        self.assertEqual(B.coverage_complete.tolist(),[True,False,True,True,True])
        np.testing.assert_array_equal(S['ma1'],[np.nan,np.nan,np.nan,116.5,121.5])
        valid,_=gb.compute_sources(self.data(),5,ind)
        np.testing.assert_array_equal(valid['ma1'],[np.nan,106.5,111.5,116.5,121.5])

    def test_base_ema_reinitializes_state_after_absent_minute(self):
        D=self.data(missing=[2]);ind=gb.default_settings()['ind'];ind['ma1'].update(tf=0,type='ema',len=2)
        S,_=gb.compute_sources(D,1,ind)
        self.assertTrue(np.isnan(S['ma1'][2]))
        self.assertAlmostEqual(S['ma1'][3],103.+2./3.)

    def test_base_rsi_and_adx_require_new_observed_warmup(self):
        D=self.data(missing=[7]);ind=gb.default_settings()['ind'];ind['rsi'].update(tf=0,len=3);ind['adx'].update(tf=0,len=3,smooth=3)
        S,_=gb.compute_sources(D,1,ind)
        self.assertAlmostEqual(S['adx'][4],100.)
        self.assertTrue(np.isnan(S['adx'][7:11]).all())
        self.assertAlmostEqual(S['adx'][11],100.)
        self.assertTrue(np.isnan(S['rsi'][7:10]).all())
        self.assertAlmostEqual(S['rsi'][10],100.)

    def test_all_partial_base_groups_never_publish_stateful_indicators(self):
        D=self.data(missing=[0,5,10,15,20]);ind=gb.default_settings()['ind'];ind['ma1'].update(tf=0,type='sma',len=1)
        S,B=gb.compute_sources(D,5,ind)
        self.assertFalse(B.coverage_complete.any())
        self.assertTrue(np.isnan(S['ma1']).all())
        self.assertTrue(np.isnan(S['macd_l']).all())

    def test_base_macd_restarts_and_bollinger_window_cannot_bridge_partial_group(self):
        D=self.data(missing=[7]);ind=gb.default_settings()['ind'];ind['macd'].update(tf=0,fast=3,slow=5,sig=2);ind['bb'].update(tf=0,len=2)
        S,_=gb.compute_sources(D,5,ind)
        self.assertTrue(np.isnan(S['macd_l'][1]))
        self.assertEqual(S['macd_l'][2],0.)
        self.assertTrue(np.isnan(S['bbmid'][2]))
        self.assertEqual(S['bbmid'][3],116.5)

    def test_premium_base_indicator_requires_post_gap_warmup(self):
        model=conditions.ModelConditionBarEvidenceTests()
        raw=model.raw(dict(trigger='cond',entry_start='09:22',entry_end='09:22',time_stop=1,
                           entry=[gb.slot('ma1','above','number',0)]),tf=1)
        raw['general']['chart']='prem'
        raw['ind']=gb.default_settings()['ind'];raw['ind']['ma1'].update(tf=0,type='sma',len=2)
        D=self.data();key=next(iter(D.opt));ct=D.opt[key];keep=(ct[0]%1440!=560);D.opt[key]=tuple(a[keep] for a in ct)
        self.assertEqual(model.run_model(D,raw),[])
        trade,=model.run_model(self.data(),raw)
        self.assertEqual(trade['in'],'09:22')

    def test_actual_backtest_rejects_post_partial_moving_average_signal(self):
        model=conditions.ModelConditionBarEvidenceTests()
        raw=model.raw(dict(trigger='cond',entry_start='09:30',entry_end='09:30',time_stop=1,
                           entry=[gb.slot('ma1','above','number',100)]),tf=5)
        raw['ind']=gb.default_settings()['ind'];raw['ind']['ma1'].update(tf=0,type='sma',len=2)
        self.assertEqual(model.run_model(self.data(missing=[7]),raw),[])
        trade,=model.run_model(self.data(),raw)
        self.assertEqual((trade['in'],trade['out']),('09:30','09:31'))


if __name__=='__main__':
    unittest.main()
