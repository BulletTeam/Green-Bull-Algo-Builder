"""Changing one indicator knob must not recalculate every unrelated group."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import copy
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from builder.tests import test_indicator_price_action_cache as price_action
gb=price_action.gb
NAMES=('ma1','ma2','ma3','rsi','adx','dip','dim','atr','st1','st1dir','st2','st2dir',
       'macd_l','macd_s','macd_h','bbup','bbmid','bblow','bbw')


class IndicatorGroupCacheTests(unittest.TestCase):
    def test_rsi_only_change_reuses_all_unchanged_exact_group_outputs(self):
        D=price_action.fixture()
        ind=gb.default_settings()['ind']
        with patch.object(gb,'tf_apply',wraps=gb.tf_apply) as calls:
            a,B=gb.compute_sources(D,1,ind)
            changed=copy.deepcopy(ind);changed['rsi']['len']=7
            b,C=gb.compute_sources(D,1,changed)
        self.assertEqual(calls.call_count,11)
        self.assertIs(B,C)
        fresh,_=gb.compute_sources(price_action.fixture(),1,changed)
        for key in NAMES:
            np.testing.assert_array_equal(b[key],fresh[key],err_msg=key)
            self.assertFalse(b[key].flags.writeable,key)
            if key!='rsi':self.assertIs(a[key],b[key],key)
            else:self.assertIsNot(a[key],b[key],key)

    def test_per_group_key_includes_timeframe_and_source_and_is_bounded(self):
        D=price_action.fixture();ind=gb.default_settings()['ind']
        original,B=gb.compute_sources(D,1,ind)
        change=copy.deepcopy(ind);change['ma1'].update(tf=5,src='high')
        with patch.object(gb,'tf_apply',wraps=gb.tf_apply) as calls:
            shifted,_=gb.compute_sources(D,1,change)
        self.assertEqual(calls.call_count,1)
        self.assertFalse(np.array_equal(original['ma1'],shifted['ma1'],equal_nan=True))
        for i in range(6,17):
            change['rsi']['len']=i
            last,_=gb.compute_sources(D,1,change)
        self.assertEqual(len(B._indicator_group_cache),10)
        self.assertIs(shifted['ma1'],last['ma1'])
        self.assertLessEqual(len(D._cache),6)

    def test_incomplete_higher_timeframe_cache_preserves_exact_unknown_evidence(self):
        from builder.tests import test_model_condition_bar_evidence as conditions
        make=lambda: conditions.ModelConditionBarEvidenceTests().fixture(missing=[7])
        D=make();ind=gb.default_settings()['ind'];ind['ma1'].update(tf=5,type='sma',len=2)
        before,_=gb.compute_sources(D,1,ind)
        changed=copy.deepcopy(ind);changed['rsi']['len']=7
        after,_=gb.compute_sources(D,1,changed)
        fresh,_=gb.compute_sources(make(),1,changed)
        self.assertIs(before['ma1'],after['ma1'])
        self.assertTrue(np.isnan(after['ma1']).any())
        for key in NAMES:np.testing.assert_array_equal(after[key],fresh[key],err_msg=key)

    def test_new_data_or_chart_timeframe_never_reuses_previous_group_arrays(self):
        D=price_action.fixture();ind=gb.default_settings()['ind']
        a,_=gb.compute_sources(D,1,ind)
        b,_=gb.compute_sources(D,5,ind)
        c,_=gb.compute_sources(price_action.fixture(),1,ind)
        for key in NAMES:
            self.assertIsNot(a[key],b[key])
            self.assertIsNot(a[key],c[key])


if __name__=='__main__':
    unittest.main()
