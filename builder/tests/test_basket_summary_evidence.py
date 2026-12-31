"""Basket credit/quantity summary reconciles exact modeled partial exit parts."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from builder.tests import test_model_condition_bar_evidence as conditions
gb=conditions.gb


class BasketSummaryEvidenceTests(unittest.TestCase):
    def fixture(self,second_action='BUY'):
        D=conditions.ModelConditionBarEvidenceTests().fixture()
        ex=D.expiries[0];ce=(ex,'CE',100.);pe=(ex,'PE',100.);t=D.opt[ce][0]
        c=np.full(len(t),100.);high=c.copy();low=c.copy();high[t%1440==561]=120.
        c[t%1440>=565]=90.;high[t%1440>=565]=90.;low[t%1440>=565]=90.
        D.opt[ce]=(t,c.copy(),high,low,c.copy())
        p=np.full(len(t),50.);p[t%1440>=565]=55.
        D.opt[pe]=(t,p.copy(),p.copy(),p.copy(),p.copy())
        D.exp_lot[ex]=5;D.opt_contract_lot[pe]=5;D.strikes[(ex,'PE')]=np.array([100.])
        legs=[gb.default_leg('BUY','CE',lots=2),gb.default_leg(second_action,'PE',lots=1)]
        for leg in legs:leg.update(sl=dict(mode='none'),tp=dict(mode='none'))
        legs[0]['tg'].update(on=True,unit='pts',t1=dict(val=10,qty=50),a1=dict(mode='none'),t2=dict(on=False))
        raw=conditions.ModelConditionBarEvidenceTests().raw(dict(legs=legs,time_stop=5))
        return D,raw

    def run_model(self,D,raw,now=None):
        with patch.object(gb,'BASE_TF',1):
            return gb.backtest(D,raw,light='trades',now=now)['trades'][0]

    def test_partial_exit_summary_reconciles_exact_gross(self):
        D,raw=self.fixture()
        trade=self.run_model(D,raw)
        ce=trade['legs'][0]
        self.assertEqual([x['price'] for x in ce['exit_details']],[110.,90.])
        self.assertEqual((ce['exit'],ce['pnl']),(90.,0.))
        self.assertEqual(trade['gross'],25.)
        units=sum(x['qty'] for x in trade['legs'])
        self.assertAlmostEqual((trade['entry']-trade['exit'])*units,trade['gross'],delta=.2)
        self.assertEqual(ce['exit_avg'],100.)
        self.assertEqual(trade['modeled_entry_credit']-trade['modeled_exit_credit'],trade['gross'])

    def test_all_buy_basket_reports_nonzero_initial_leg_units(self):
        D,raw=self.fixture()
        trade=self.run_model(D,raw)
        self.assertEqual(trade['qty'],15)
        self.assertEqual(trade['initial_buy_qty'],15)
        self.assertEqual(trade['initial_sell_qty'],0)
        self.assertEqual(trade['modeled_leg_units'],15)

    def test_mixed_basket_uses_signed_summary_and_both_leg_quantities(self):
        D,raw=self.fixture(second_action='SELL')
        trade=self.run_model(D,raw)
        self.assertEqual(trade['gross'],-25.)
        self.assertEqual(trade['qty'],15)
        self.assertEqual((trade['initial_buy_qty'],trade['initial_sell_qty']),(10,5))
        self.assertEqual(trade['modeled_entry_credit']-trade['modeled_exit_credit'],trade['gross'])
        self.assertEqual(trade['credit_basis'],'modeled_signed_leg_notional')

    def test_slippage_fees_and_weighted_exit_do_not_change_gross_net_arithmetic(self):
        D,raw=self.fixture()
        raw['general'].update(slip=.5,brokerage=2,charges_pct=.15)
        trade=self.run_model(D,raw)
        self.assertEqual(trade['gross'],10.)
        self.assertEqual(trade['legs'][0]['exit'],89.5)
        self.assertEqual(trade['legs'][0]['exit_avg'],99.5)
        self.assertAlmostEqual(trade['modeled_entry_credit']-trade['modeled_exit_credit'],trade['gross'])
        self.assertAlmostEqual(trade['gross']-trade['costs'],trade['net'],places=2)
        self.assertEqual(trade['credit_state'],'modeled_closed')

    def test_reentry_units_are_separate_from_initial_basket_quantity(self):
        D,raw=self.fixture()
        ex=D.expiries[0];key=(ex,'CE',100.);t,o,h,l,c=D.opt[key]
        l=l.copy();l[t%1440==561]=85.
        D.opt[key]=(t,o,h,l,c)
        raw['cases'][0]['legs'][0]['tg']['on']=False
        raw['cases'][0]['legs'][0]['sl']=dict(mode='pts',val=10.)
        raw['cases'][0]['basket']=dict(reentry=1,reentry_mode='asap')
        trade=self.run_model(D,raw)
        self.assertEqual(len(trade['legs']),3)
        self.assertEqual(trade['qty'],15)
        self.assertEqual(trade['modeled_leg_units'],25)
        self.assertEqual(trade['qty_basis'],'initial_leg_units')
        self.assertEqual(trade['modeled_entry_credit']-trade['modeled_exit_credit'],trade['gross'])

    def test_all_buy_actual_no_margin_has_no_margin_relative_percent(self):
        D,raw=self.fixture()
        raw["general"].update(margin_naked=0,margin_hedged=0)
        trade=self.run_model(D,raw)
        # This model's sell-margin estimator has no short position basis.
        self.assertEqual(trade["margin"],0)
        self.assertEqual(trade["gross"],25.)
        self.assertIsNone(trade["mae"]);self.assertIsNone(trade["mfe"])
        self.assertEqual(gb.excursion_summary([trade])["unknown"],1)

    def test_actual_model_missing_margin_withholds_excursions_without_changing_trade(self):
        D,raw=self.fixture(second_action="SELL")
        raw["general"].update(margin_naked=0,margin_hedged=0)
        known=self.run_model(D,raw)
        self.assertGreater(known["margin"],0)
        self.assertEqual((known["mae"],known["mfe"]),gb.basket_excursion_values(known))
        with patch.object(gb,"sell_margin",return_value=0):
            unknown=self.run_model(D,raw)
        self.assertEqual(unknown["margin"],0)
        self.assertIsNone(unknown["mae"]);self.assertIsNone(unknown["mfe"])
        self.assertIsNone(unknown["ret"]);self.assertIsNone(unknown["rret"])
        for key in ("gross","costs","net","legs","in","out"):
            self.assertEqual(known[key],unknown[key],key)
        self.assertEqual(gb.excursion_summary([unknown])["unknown"],1)

    def test_open_basket_summary_remains_mark_only_and_reconciled(self):
        D,raw=self.fixture()
        trade=self.run_model(D,raw,now=gb.day_int('2026-12-03')*1440+562)
        self.assertTrue(trade['open'])
        self.assertEqual(trade['credit_state'],'modeled_open_mark')
        self.assertEqual(trade['modeled_entry_credit']-trade['modeled_exit_credit'],trade['gross'])
        self.assertTrue(any(leg['exit_is_mark'] for leg in trade['legs']))


if __name__=='__main__':
    unittest.main()
