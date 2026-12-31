"""Advisor profile Apply reconstructs the actual tuned strategy semantics."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class AdvisorApplyParityTests(unittest.TestCase):
    def fixture(self):
        D = gb.Data()
        D._bars, D._cache = {}, {}
        start=gb.day_int('2026-09-01')
        days=[d for d in range(start,start+100) if (d+3)%7<5][:60]
        t = np.concatenate([np.arange(d*1440+555,d*1440+570) for d in days])
        D.t=t
        D.o=D.c=np.full(len(t),100.)
        D.h,D.l,D.v=D.o+1,D.o-1,np.full(len(t),100.)
        gb._spot_finish(D,lambda *_:None,view=True)
        D.base=1
        ex=days[-1]+7
        key=(ex,'CE',100.)
        o=np.full(len(t),50.);h=o+1;l=o-1;c=o.copy()
        for i,d in enumerate(days):
            j=i*15
            base=49.+(i%3)
            o[j:j+15]=base;h[j:j+15]=base+1;l[j:j+15]=base-1;c[j:j+15]=base
            h[j+6]=base+12;c[j+6]=base+10
            o[j+8]=base-8-(i%2);h[j+8]=o[j+8]+1;l[j+8]=o[j+8]-1;c[j+8]=o[j+8]
        D.opt={key:(t,o,h,l,c)}
        D.expiries=[ex];D.exp_range={ex:(int(t[0]),int(t[-1]))};D.exp_lot={ex:5};D.opt_contract_lot={key:5}
        D.strikes={(ex,'CE'):np.array([100.])}
        raw=dict(general=dict(chart='spot',tf=1,win_from='09:15',win_to='09:28',sqoff='09:29',max_dte=200,
                              delay=0,slip=0,brokerage=0,charges_pct=0,max_trades=1,split=70),
                 cases=[dict(trigger='time',entry_time='09:20',time_stop=3,entry=[],exit=[],
                    sl=dict(mode='pct',val=80),tp=dict(mode='pts',val=20))])
        opts=dict(case=0,constraints=dict(freeze=['sl','strike','trail','be','ts']))
        return D,raw,opts

    def test_equal_numeric_target_with_different_unit_applies_exact_profile(self):
        D,raw,opts=self.fixture()
        with patch.object(gb,'BASE_TF',1):
            A=gb.advise_v4(D,raw,opts)
            base=gb.norm_settings(raw)
            trial=copy.deepcopy(base)
            trial['cases'][0]['tp']=dict(mode='pct',val=20.)
            expected=gb.backtest(D,trial,light=True)['stats']['all']['net']
            self.assertEqual(A['final']['all']['net'],expected)
            applied=copy.deepcopy(base)
            for patch_item in A['apply']:
                gb.set_path(applied,patch_item['path'],patch_item['value'])
            actual=gb.backtest(D,applied,light=True)['stats']['all']['net']
            for profile in A['profiles']:
                strategy=copy.deepcopy(base)
                for mutation in profile['apply']:
                    gb.set_path(strategy,mutation['path'],mutation['value'])
                replay=gb.backtest(D,strategy,light=True)['stats']['all']
                for field in ('net','dd','n'):
                    self.assertEqual(replay[field], profile['pack']['all'][field], (profile['key'],field))
                self.assertEqual(strategy['general'],base['general'])
            warm=gb.advise_v4(D,raw,opts)
        self.assertEqual(applied['cases'][0]['tp'],trial['cases'][0]['tp'])
        self.assertEqual(actual,expected)
        self.assertEqual(warm['apply'],A['apply'])
        self.assertEqual(warm['profiles'],A['profiles'])

    def test_fixed_strike_candidates_keep_exact_identity(self):
        D,raw,opts=self.fixture()
        raw["cases"][0]["strike"]={"mode":"fixed","fixed":100}
        opts["constraints"]["freeze"].remove("strike")
        with patch.object(gb,"BASE_TF",1):
            base=gb.norm_settings(raw)
            result=gb.advise_v4(D,raw,opts)
            for profile in result["profiles"]:
                strategy=copy.deepcopy(base)
                for mutation in profile["apply"]:
                    gb.set_path(strategy,mutation["path"],mutation["value"])
                self.assertEqual(strategy["cases"][0]["strike"],base["cases"][0]["strike"])
                self.assertEqual(gb.norm_settings(strategy)["cases"][0]["strike"]["fixed"],100.)

    def test_exact_secondary_leg_and_indicator_reconcile_without_other_case_edits(self):
        multi=dict(legs=[gb.default_leg('BUY','CE'),gb.default_leg('BUY','PE')])
        base=gb.norm_settings(dict(cases=[multi,dict(name='Unrelated')]))
        candidate=copy.deepcopy(base)
        candidate['cases'][0]['legs'][1]['sl']=dict(mode='pts',val=20.)
        candidate['cases'][0]['legs'][1]['tp']=dict(mode='pct',val=25.)
        candidate['ind']['rsi']['len']=9
        candidate['cases'][1]['on']=False  # analysis-only selection
        changes=gb.complete_advisor_profile_changes(base,candidate,0,[])
        applied=copy.deepcopy(base)
        for change in changes:
            for path,value in change['muts']:
                gb.set_path(applied,path,value)
        self.assertEqual(applied['cases'][0],candidate['cases'][0])
        self.assertEqual(applied['ind'],candidate['ind'])
        self.assertEqual(applied['cases'][1],base['cases'][1])
        self.assertEqual(applied['general'],base['general'])
        self.assertEqual(applied['cases'][0]['legs'][0],base['cases'][0]['legs'][0])
        self.assertTrue(any(path=='cases.0.legs.1' for change in changes for path,_ in change['muts']))

    def test_out_of_scope_mutation_fails_instead_of_silent_apply(self):
        base=gb.norm_settings(dict(cases=[dict(name='First'),dict(name='Second')]))
        with self.assertRaisesRegex(ValueError,'outside selected analysis scope'):
            gb.complete_advisor_profile_changes(base,copy.deepcopy(base),0,[dict(muts=[('cases.1.on',False)])])


if __name__=='__main__':
    unittest.main()
