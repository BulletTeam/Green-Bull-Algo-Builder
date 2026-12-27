"""Opening range levels require the exact complete opening interval."""
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from builder.tests import test_model_condition_bar_evidence as conditions
gb=conditions.gb


class OpeningRangeEvidenceTests(unittest.TestCase):
    def data(self,missing=()):
        prices=np.array([100.]*6+[105.]*19)
        return conditions.ModelConditionBarEvidenceTests().fixture(prices,missing=missing)

    def ind(self,minutes=5):
        ind=gb.default_settings()['ind'];ind['orb']['mins']=minutes
        return ind

    def test_missing_opening_bar_does_not_publish_partial_ORH_ORL(self):
        S,B=gb.compute_sources(self.data(missing=[2]),1,self.ind())
        for name in ('orbh','orbl','orbm','orbr'):
            self.assertTrue(np.isnan(S[name]).all(),name)
        valid,B=gb.compute_sources(self.data(),1,self.ind())
        first_after=np.where(B.mod>=560)[0][0]
        self.assertTrue(np.isnan(valid['orbh'][first_after-1]))
        self.assertEqual((valid['orbh'][first_after],valid['orbl'][first_after],valid['orbm'][first_after],valid['orbr'][first_after]),(101.,99.,100.,2.))

    def test_real_default_orh_cross_is_not_generated_from_unknown_range(self):
        model=conditions.ModelConditionBarEvidenceTests()
        raw=model.raw(dict(trigger='cond',entry_start='09:20',entry_end='09:25',entry=[gb.slot('close','cross_above','orbh')]))
        raw['ind']=self.ind()
        self.assertEqual(model.run_model(self.data(missing=[2]),raw),[])
        valid,=model.run_model(self.data(),raw)
        self.assertEqual(valid['in'],'09:22')
        full=self.data();full.h[2]=110.
        self.assertEqual(model.run_model(full,raw),[])

    def native_five(self,missing=False):
        D=self.data();keep=(D.mod-555)%5==0
        if missing:keep &= (D.mod!=560)
        D.t,D.o,D.h,D.l,D.c,D.v=(a[keep] for a in (D.t,D.o,D.h,D.l,D.c,D.v))
        D._bars,D._cache={},{}
        gb._spot_finish(D,lambda *_:None,view=True);D.base=5
        return D

    def test_native_coarse_interval_requires_exact_expected_bars(self):
        full,B=gb.compute_sources(self.native_five(),5,self.ind(15))
        self.assertTrue(np.isfinite(full['orbh'][B.mod>=570]).all())
        missing,_=gb.compute_sources(self.native_five(missing=True),5,self.ind(15))
        self.assertTrue(np.isnan(missing['orbh']).all())

    def test_opening_range_evidence_is_scoped_to_each_date(self):
        a,b=self.data(missing=[2]),self.data()
        D=gb.Data();D._bars,D._cache={},{}
        D.t=np.r_[a.t,b.t+1440]
        for k in ('o','h','l','c','v'):setattr(D,k,np.r_[getattr(a,k),getattr(b,k)])
        gb._spot_finish(D,lambda *_:None,view=True);D.base=1
        S,B=gb.compute_sources(D,1,self.ind())
        self.assertTrue(np.isnan(S['orbh'][B.day==D.du[0]]).all())
        np.testing.assert_array_equal(S['orbh'][(B.day==D.du[1])&(B.mod>=560)],101.)

    def test_preopening_observation_does_not_enter_regular_opening_range(self):
        D=self.data();D.t=np.r_[D.t[0]-1,D.t]
        for k,value in (('o',999.),('h',1000.),('l',998.),('c',999.),('v',100.)):
            setattr(D,k,np.r_[value,getattr(D,k)])
        gb._spot_finish(D,lambda *_:None,view=True);D.base=1
        S,B=gb.compute_sources(D,1,self.ind())
        self.assertTrue(np.all(S['orbh'][B.mod>=560]==101.))

    def test_zero_range_is_observed_but_invalid_opening_price_is_unknown(self):
        D=self.data();D.h[:5]=D.l[:5]=100.
        S,B=gb.compute_sources(D,1,self.ind())
        self.assertTrue(np.all(S['orbr'][B.mod>=560]==0.))
        D=self.data();D.h[2]=np.nan
        S,_=gb.compute_sources(D,1,self.ind())
        self.assertTrue(np.isnan(S['orbh']).all())

    def test_non_divisible_open_range_is_unavailable_not_rounded(self):
        S,_=gb.compute_sources(self.native_five(),5,self.ind(7))
        self.assertTrue(np.isnan(S['orbh']).all())


if __name__=='__main__':
    unittest.main()
