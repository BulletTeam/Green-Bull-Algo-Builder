"""Advisor trade-retention and walk-forward evidence use original baseline counts."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import copy
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from builder.tests import test_advisor_apply_parity as parity
gb=parity.gb


class AdvisorTradeRetentionTests(unittest.TestCase):
    def fixture(self,heldout_sparse=False):
        D,raw,_=parity.AdvisorApplyParityTests().fixture()
        ex=D.expiries[0]
        old=D.opt[(ex,'CE',100.)]
        dates=D.du.tolist()
        selected=(dates[:42]+dates[42:44]) if heldout_sparse else [d for i,d in enumerate(dates) if i%3!=0]
        keep=np.isin(old[0]//1440,selected)
        t,o,h,l,c=(a[keep].copy() for a in old)
        high_at=t%1440==561
        h[high_at]=o[high_at]+25
        key=(ex,'CE',101.)
        D.opt[key]=(t,o,h,l,c)
        D.opt_contract_lot[key]=5
        D.strikes[(ex,'CE')]=np.array([100.,101.])
        return D,raw

    def run_advisor(self,D,raw,extra=None,req=None):
        constraints=dict(freeze=['sl','tp','trail','be','ts'])
        constraints.update(extra or {})
        with patch.object(gb,'BASE_TF',1):
            return gb.advise_v4(D,raw,dict(req=req or '',constraints=constraints))

    def test_dont_reduce_trades_rejects_high_profit_sparse_training_candidate(self):
        D,raw=self.fixture()
        unconstrained=self.run_advisor(D,raw)
        self.assertEqual(unconstrained['base']['train']['n'],42)
        self.assertLess(unconstrained['final']['train']['n'],38)
        constrained=self.run_advisor(D,raw,req="don't reduce trades")
        for p in constrained['profiles']:
            self.assertGreaterEqual(p['pack']['train']['n'],38)
        self.assertEqual(constrained['constraints']['keep_trades'],.9)
        self.assertEqual(constrained['constraints']['train_trade_floor'],38)
        self.assertTrue(constrained['wfo']['windows'])
        for w in constrained['wfo']['windows']:
            self.assertGreaterEqual(w['n_train_candidate'],w['train_trade_floor'])

    def test_holdout_shortfall_reported_not_used_to_reselect_training_winner(self):
        D,raw=self.fixture(heldout_sparse=True)
        report=self.run_advisor(D,raw,dict(keep_trades=.9))
        self.assertEqual(report['final']['train']['n'],42)
        self.assertEqual(report['final']['test']['n'],2)
        self.assertEqual(report['trade_retention']['holdout']['floor'],17)
        self.assertFalse(report['trade_retention']['holdout']['met'])
        self.assertIn('keep_trades_holdout',{row['id'] for row in report['promotion_gate']['failed']})

    def test_exact_fraction_and_invalid_ratio_are_explicit(self):
        self.assertEqual(gb.advisor_trade_floor(10,.9,0),9)
        self.assertEqual(gb.advisor_trade_floor(42,.9,0),38)
        D,raw=self.fixture()
        with self.assertRaisesRegex(ValueError,'retention must be a fraction'):
            self.run_advisor(D,raw,dict(keep_trades=90))

    def test_holdout_retention_independently_blocks_otherwise_passing_gate(self):
        A=dict(final=dict(all=dict(n=120),train=dict(n=90),test=dict(n=30,net=500)),
               base=dict(train=dict(n=100),test=dict(n=40)),constraints=dict(keep_trades=.9),
               health=dict(score=80),quant=dict(dsr=dict(dsr=.95)),wfo=dict(oos=dict(net=1000)),
               slip2x_net=500,perturb=dict(runs=30,profitable_pct=80,state='observed'))
        self.assertNotEqual(gb.promotion_gate(A)['status'],'VERIFIED')
        self.assertEqual({row['id'] for row in gb.promotion_gate(A)['failed']},{'keep_trades_holdout'})
        A['final']['test']['n']=36
        self.assertEqual(gb.promotion_gate(A)['status'],'VERIFIED')

    def test_walk_forward_comparison_uses_original_not_forced_candidate(self):
        D,raw,_=parity.AdvisorApplyParityTests().fixture()
        raw['cases'][0]['tp']=dict(mode='pct',val=20.)
        with patch.object(gb,'BASE_TF',1):
            original=gb.backtest(D,raw,light='trades')['trades']
            report=gb.advise_v4(D,raw,dict(constraints=dict(disable=['tp'],freeze=['sl','strike','trail','be','ts'])))
        days=[gb.day_str(d) for d in D.du.tolist()]
        edges=gb._seg_edges(days,report['K'])
        tr_len=report['wfo']['tr_len']
        expected=sum(sum(t['net'] for t in gb._slice(original,edges[w+tr_len],edges[w+tr_len+1]))
                     for w in range(report['K']-tr_len))
        self.assertEqual(len(report['wfo']['windows']),report['K']-tr_len)
        self.assertEqual(report['wfo']['base']['net'],expected)
        self.assertGreater(expected,0)


if __name__=='__main__':
    unittest.main()
