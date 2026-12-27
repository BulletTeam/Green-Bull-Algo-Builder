"""Actual Advisor profiles honor hard stop limits, freezes and disabled knobs."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from builder.tests import test_advisor_apply_parity as parity
gb = parity.gb


class AdvisorConstraintEvidenceTests(unittest.TestCase):
    def fixture(self):
        return parity.AdvisorApplyParityTests().fixture()

    def advise(self,D,raw,opts):
        with patch.object(gb,'BASE_TF',1):
            report=gb.advise_v4(D,raw,opts)
            base=gb.norm_settings(raw)
            profiles=[]
            for p in report['profiles']:
                applied=copy.deepcopy(base)
                for m in p['apply']: gb.set_path(applied,m['path'],m['value'])
                profiles.append(applied)
            return report,profiles

    def test_custom_stop_limit_outside_builtin_grid_is_still_hard_limit(self):
        D,raw,_=self.fixture()
        raw['cases'][0]['tp']=dict(mode='pct',val=30)
        opts=dict(constraints=dict(sl_max=5,freeze=['tp','strike','trail','be','ts']))
        _,profiles=self.advise(D,raw,opts)
        for applied in profiles:
            stop=applied['cases'][0]['sl']
            self.assertEqual(stop['mode'],'pct')
            self.assertGreater(stop['val'],0)
            self.assertLessEqual(stop['val'],5.)

    def test_frozen_points_stop_keeps_exact_mode_value_without_setter(self):
        D,raw,opts=self.fixture()
        raw['cases'][0]['sl']=dict(mode='pts',val=30)
        report,profiles=self.advise(D,raw,opts)
        for applied,p in zip(profiles,report['profiles']):
            self.assertEqual(applied['cases'][0]['sl'],dict(mode='pts',val=30))
            self.assertFalse(any(m['path'].startswith('cases.0.sl') for m in p['apply']))

    def test_explicit_disabled_target_cannot_keep_profitable_current_target(self):
        D,raw,_=self.fixture()
        raw['cases'][0]['tp']=dict(mode='pct',val=20)
        opts=dict(constraints=dict(disable=['tp'],freeze=['sl','strike','trail','be','ts']))
        report,profiles=self.advise(D,raw,opts)
        self.assertEqual(report['base']['all']['net'],3000.)
        for applied in profiles:
            self.assertEqual(applied['cases'][0]['tp']['mode'],'none')

    def test_exact_custom_stop_bound_and_warm_repeat(self):
        D,raw,_=self.fixture()
        opts=dict(constraints=dict(sl_min=7.5,sl_max=7.5,freeze=['tp','strike','trail','be','ts']))
        report,profiles=self.advise(D,raw,opts)
        for applied in profiles:
            self.assertEqual(applied['cases'][0]['sl'],dict(mode='pct',val=7.5))
        warm,_=self.advise(D,raw,opts)
        self.assertEqual(warm['profiles'],report['profiles'])

    def test_multileg_freeze_preserves_heterogeneous_leg_stop_and_target(self):
        D,raw,_=self.fixture()
        ex=D.expiries[0]
        key=(ex,'PE',100.)
        D.opt[key]=tuple(a.copy() for a in D.opt[(ex,'CE',100.)])
        D.opt_contract_lot[key]=5
        D.strikes[(ex,'PE')]=D.strikes[(ex,'CE')].copy()
        legs=[gb.default_leg('BUY','CE'),gb.default_leg('BUY','PE')]
        legs[0]['sl']=dict(mode='pct',val=80)
        legs[1]['sl']=dict(mode='pts',val=30)
        legs[0]['tp']=dict(mode='pct',val=30)
        legs[1]['tp']=dict(mode='none',val=20)
        raw['cases'][0]['legs']=legs
        opts=dict(constraints=dict(freeze=['sl','tp','strike','ols','msl','mtp','ts']))
        report,profiles=self.advise(D,raw,opts)
        self.assertEqual(report['base']['all']['n'],60)
        for applied in profiles:
            for actual,original in zip(applied['cases'][0]['legs'],legs):
                self.assertEqual(actual['sl'],original['sl'])
                self.assertEqual(actual['tp'],original['tp'])

    def test_frozen_stop_with_incompatible_bound_fails_explicitly(self):
        D,raw,_=self.fixture()
        raw['cases'][0]['sl']=dict(mode='pts',val=30)
        with self.assertRaisesRegex(ValueError,'frozen stop.loss conflicts'):
            self.advise(D,raw,dict(constraints=dict(sl_max=5,freeze=['sl'])))

    def test_contradictory_stop_bounds_are_not_ignored(self):
        D,raw,_=self.fixture()
        with self.assertRaisesRegex(ValueError,'stop.loss.*bounds|stop.loss.*range'):
            self.advise(D,raw,dict(constraints=dict(sl_min=10,sl_max=5)))


if __name__=='__main__':
    unittest.main()
