"""Session price levels and opening gap use the exact observed scope."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from builder.tests import test_model_condition_bar_evidence as conditions
gb=conditions.gb


class SessionLevelEvidenceTests(unittest.TestCase):
    def fixture(self,missing_prior=(),missing_open=False,extra=False,opening=104.,base=1):
        D=gb.Data();D._bars,D._cache={},{}
        day=gb.day_int('2026-12-03');prior=day-1
        pmin=np.arange(0,375,base);t1=prior*1440+555+pmin
        o1=np.full(len(t1),100.);h1=o1+1;l1=o1-1;c1=o1.copy()
        h1[pmin==120]=120.;c1[pmin==375-2*base]=99.
        keep=~np.isin(pmin,list(missing_prior));t1,o1,h1,l1,c1=(a[keep] for a in (t1,o1,h1,l1,c1))
        if extra:
            t1=np.r_[prior*1440+554,t1,prior*1440+930]
            o1=np.r_[999.,o1,999.];h1=np.r_[1000.,h1,1000.];l1=np.r_[998.,l1,998.];c1=np.r_[999.,c1,999.]
        full=np.arange(day*1440+555,day*1440+580);t2=full[::base]
        o2=np.full(len(t2),110.);o2[0]=opening;h2=o2+1;l2=o2-1;c2=o2.copy()
        if missing_open:t2,o2,h2,l2,c2=(a[1:] for a in (t2,o2,h2,l2,c2))
        D.t=np.r_[t1,t2];D.o=np.r_[o1,o2];D.h=np.r_[h1,h2];D.l=np.r_[l1,l2];D.c=np.r_[c1,c2];D.v=np.full(len(D.t),100.)
        gb._spot_finish(D,lambda *_:None,view=True);D.base=base
        ex=day+7;key=(ex,'CE',100.);p=50.+np.arange(len(full))*.1
        D.opt={key:(full,p,p,p,p)};D.expiries=[ex];D.exp_range={ex:(int(full[0]),int(full[-1]))};D.exp_lot={ex:5};D.opt_contract_lot={key:5};D.strikes={(ex,'CE'):np.array([100.])}
        return D,day

    def sources(self,D,day):
        S,B=gb.compute_sources(D,D.base,gb.default_settings()['ind'])
        return {k:S[k][B.day==day] for k in ('pdh','pdl','pdc','dayo','gap','pivp','cprw')}

    def test_prior_interior_gap_keeps_exact_close_only(self):
        D,d=self.fixture(missing_prior=[120]);S=self.sources(D,d)
        self.assertTrue(np.isnan(S['pdh']).all());self.assertTrue(np.isnan(S['pdl']).all())
        self.assertTrue(np.isnan(S['pivp']).all());self.assertTrue(np.isnan(S['cprw']).all())
        np.testing.assert_array_equal(S['pdc'],100.)
        np.testing.assert_allclose(S['gap'],4.)

    def test_missing_exact_previous_close_is_not_stale_last_observed_row(self):
        D,d=self.fixture(missing_prior=[374]);S=self.sources(D,d)
        self.assertTrue(np.isnan(S['pdc']).all());self.assertTrue(np.isnan(S['gap']).all())
        self.assertTrue(np.isnan(S['pdh']).all())

    def test_pre_post_session_rows_do_not_pollute_regular_previous_levels(self):
        D,d=self.fixture(extra=True);S=self.sources(D,d)
        np.testing.assert_array_equal(S['pdh'],120.);np.testing.assert_array_equal(S['pdl'],99.)
        np.testing.assert_array_equal(S['pdc'],100.);np.testing.assert_allclose(S['gap'],4.)

    def test_missing_current_open_does_not_generate_false_gap_entry(self):
        model=conditions.ModelConditionBarEvidenceTests();D,d=self.fixture(missing_open=True)
        raw=model.raw(dict(trigger='cond',entry_start='09:20',entry_end='09:24',entry=[gb.slot('gap','above','number',5)]))
        self.assertEqual(model.run_model(D,raw),[])
        S=self.sources(D,d);self.assertTrue(np.isnan(S['dayo']).all());self.assertTrue(np.isnan(S['gap']).all())
        valid,_=self.fixture(opening=110.)
        self.assertEqual(model.run_model(valid,raw)[0]['in'],'09:20')

    def test_enabled_gap_limit_requires_same_exact_evidence_in_both_model_paths(self):
        D,d=self.fixture(missing_open=True)
        raw=conditions.ModelConditionBarEvidenceTests().raw({})
        raw['general']['gap_max']=20.
        with patch.object(gb,'BASE_TF',1): result=gb.backtest(D,raw,light='trades')
        self.assertEqual(result['trades'],[])
        self.assertEqual(result['meta']['skipped']['Exact session gap unavailable'],1)
        ex=D.expiries[0];key=(ex,'PE',100.)
        D.opt[key]=tuple(a.copy() for a in D.opt[(ex,'CE',100.)]);D.opt_contract_lot[key]=5;D.strikes[(ex,'PE')]=np.array([100.])
        sell=gb.sell_defaults();sell['entry'].update(time='09:20',gap_max=20.);sell['exit']['time']='09:25'
        for leg in sell['legs']:leg.update(sl=0,tp=0)
        result=gb.sell_backtest(D,sell)
        self.assertEqual(result['trades'],[])
        self.assertEqual(result['meta']['skipped']['Exact session gap unavailable'],1)
        valid,_=self.fixture();raw['general']['gap_max']=5.
        self.assertEqual(len(conditions.ModelConditionBarEvidenceTests().run_model(valid,raw)),1)

    def test_zero_gap_is_observed_and_missing_prior_close_cannot_use_post_session(self):
        D,d=self.fixture(opening=100.)
        self.assertEqual(gb.observed_session_gap(D,d),0.)
        S=self.sources(D,d);np.testing.assert_array_equal(S['gap'],0.)
        D,d=self.fixture(missing_prior=[374],extra=True)
        self.assertIsNone(gb.observed_session_gap(D,d))
        self.assertTrue(np.isnan(self.sources(D,d)['pdc']).all())

    def test_gap_filter_does_not_require_unrelated_prior_high_low_or_invent_first_day(self):
        D,d=self.fixture(missing_prior=[120])
        raw=conditions.ModelConditionBarEvidenceTests().raw({});raw['general']['gap_max']=5.
        self.assertEqual(len(conditions.ModelConditionBarEvidenceTests().run_model(D,raw)),1)
        self.assertAlmostEqual(gb.observed_session_gap(D,d),4.)
        only=conditions.ModelConditionBarEvidenceTests().fixture()
        with patch.object(gb,'BASE_TF',1): result=gb.backtest(only,raw,light='trades')
        self.assertEqual(result['trades'],[])
        self.assertEqual(result['meta']['skipped']['Exact session gap unavailable'],1)

    def test_complete_native_five_minute_regular_identity(self):
        D,d=self.fixture(base=5);S=self.sources(D,d)
        np.testing.assert_array_equal(S['pdh'],120.);np.testing.assert_array_equal(S['pdc'],100.)
        np.testing.assert_allclose(S['gap'],4.)


if __name__=='__main__':
    unittest.main()
