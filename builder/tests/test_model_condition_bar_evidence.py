"""Shared rule signals require complete bars and exact observed adjacency."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class ModelConditionBarEvidenceTests(unittest.TestCase):
    def fixture(self,prices=None,missing=()):
        D=gb.Data();D._bars,D._cache={},{}
        d=gb.day_int('2026-12-03')
        full=np.arange(d*1440+555,d*1440+580)
        keep=np.array([i not in missing for i in range(len(full))])
        price=np.array(prices if prices is not None else np.full(len(full),100.),float)
        D.t=full[keep];D.o=D.c=price[keep];D.h=D.o+1;D.l=D.o-1;D.v=np.full(len(D.t),100.)
        gb._spot_finish(D,lambda *_:None,view=True);D.base=1
        ex=d+7;key=(ex,'CE',100.)
        premium=50.+np.arange(len(full))*.1
        D.opt={key:(full,premium,premium,premium,premium)}
        D.expiries=[ex];D.exp_range={ex:(int(full[0]),int(full[-1]))};D.exp_lot={ex:5};D.opt_contract_lot={key:5};D.strikes={(ex,'CE'):np.array([100.])}
        return D

    def raw(self,case,tf=1,fresh=False):
        default=dict(trigger='time',entry_time='09:20',entry=[],exit=[],time_stop=5,sl=dict(mode='none'),tp=dict(mode='none'))
        default.update(case)
        return dict(general=dict(chart='spot',tf=tf,win_from='09:15',win_to='09:30',sqoff='09:34',delay=0,slip=0,brokerage=0,charges_pct=0,max_trades=1,fresh=fresh),cases=[default])

    def run_model(self,D,raw):
        with patch.object(gb,'BASE_TF',1): return gb.backtest(D,raw,light='trades')['trades']

    def test_partial_base_group_cannot_supply_timed_entry(self):
        raw=self.raw({},tf=5)
        self.assertEqual(self.run_model(self.fixture(missing=[2]),raw),[])
        trade,=self.run_model(self.fixture(),raw)
        self.assertEqual(trade['in'],'09:20')

    def test_entire_scheduled_timed_group_missing_cannot_move_entry_later(self):
        raw=self.raw({},tf=5)
        self.assertEqual(self.run_model(self.fixture(missing=range(5)),raw),[])

    def test_multibar_lag_path_requires_every_intervening_edge(self):
        D=self.fixture(missing=[2])
        B=gb.get_bars(D,1)
        complete,adjacent=gb.model_bar_evidence(B)
        actual=gb.eval_cond({'close':B.c},[gb.slot('close','above','number',0,ls=2)],B.n,complete=complete,adjacent=adjacent)
        self.assertEqual(actual[:5].tolist(),[False,False,False,False,True])

    def test_cross_does_not_bridge_a_fully_absent_same_session_bar(self):
        prices=[99.]*6+[101.]*19
        raw=self.raw(dict(trigger='cond',entry_start='09:20',entry_end='09:24',entry=[gb.slot('close','cross_above','number',100)]))
        self.assertEqual(self.run_model(self.fixture(prices,missing=[5]),raw),[])
        trade,=self.run_model(self.fixture(prices),raw)
        self.assertEqual(trade['in'],'09:22')

    def test_exact_lag_never_means_previous_available_candle(self):
        prices=[99.]*25;prices[4]=101.;prices[5]=101.
        raw=self.raw(dict(trigger='cond',entry_start='09:22',entry_end='09:22',entry=[gb.slot('close','above','number',100,ls=1)]))
        self.assertEqual(self.run_model(self.fixture(prices,missing=[5]),raw),[])
        trade,=self.run_model(self.fixture(prices),raw)
        self.assertEqual(trade['in'],'09:22')

    def test_missing_previous_bar_cannot_create_fresh_transition(self):
        prices=[99.]*6+[101.]*19
        raw=self.raw(dict(trigger='cond',entry_start='09:20',entry_end='09:25',entry=[gb.slot('close','above','number',100)]),fresh=True)
        self.assertEqual(self.run_model(self.fixture(prices,missing=[5]),raw),[])
        self.assertEqual(self.run_model(self.fixture(prices),raw)[0]['in'],'09:22')

    def test_premium_cross_requires_identical_exact_contract_adjacency(self):
        raw=self.raw(dict(trigger='cond',entry_start='09:20',entry_end='09:24',entry=[gb.slot('close','cross_above','number',50)]))
        raw['general']['chart']='prem'
        for absent in (True,False):
            D=self.fixture();key=next(iter(D.opt));t=D.opt[key][0]
            p=np.array([49.]*6+[51.]*19)
            keep=np.arange(len(t))!=5 if absent else np.ones(len(t),bool)
            D.opt[key]=(t[keep],p[keep],p[keep],p[keep],p[keep])
            actual=self.run_model(D,raw)
            if absent:self.assertEqual(actual,[])
            else:self.assertEqual(actual[0]['in'],'09:22')

    def test_strict_paper_same_raw_gap_evidence_and_valid_control(self):
        raw=self.raw(dict(trigger='cond',entry_start='09:20',entry_end='09:24',entry=[gb.slot('close','cross_above','number',100)]))
        prices=[99.]*6+[101.]*19
        for absent in (True,False):
            D=self.fixture(prices,missing=[5] if absent else [])
            D._strict_paper=True
            with patch.object(gb,'BASE_TF',1):
                actual=gb.paper_eval(D,raw,gb.day_int('2026-12-03')*1440+564)
            if absent:self.assertEqual(actual,[])
            else:self.assertEqual(actual[0]['in'],'09:22')

    def test_complete_overnight_transition_preserves_existing_rule_semantics(self):
        from types import SimpleNamespace
        d=gb.day_int('2026-12-03')
        B=SimpleNamespace(n=2,day=np.array([d,d+1]),anchor_t=np.array([d*1440+929,(d+1)*1440+555]),
                          anchor_end=np.array([d*1440+930,(d+1)*1440+556]),coverage_complete=np.ones(2,bool))
        complete,adjacent=gb.model_bar_evidence(B)
        actual=gb.eval_cond({'close':np.array([99.,101.])},[gb.slot('close','cross_above','number',100)],2,complete=complete,adjacent=adjacent)
        self.assertEqual(actual.tolist(),[False,True])

    def test_exit_cross_missing_bar_does_not_invent_early_exit(self):
        prices=[99.]*7+[110.]*18
        raw=self.raw(dict(exit=[gb.slot('close','cross_above','number',100)]))
        trade,=self.run_model(self.fixture(prices,missing=[6]),raw)
        self.assertEqual((trade['reason'],trade['out']),('Time Stop','09:25'))
        valid,=self.run_model(self.fixture(prices),raw)
        self.assertEqual((valid['reason'],valid['out']),('Signal Exit','09:23'))


if __name__=='__main__':
    unittest.main()
