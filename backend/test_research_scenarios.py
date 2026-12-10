"""Pure scenario regression: exact versions, bounded assumptions and no mutation."""
from copy import deepcopy
from dataclasses import FrozenInstanceError
from decimal import Decimal
import unittest
from unittest.mock import Mock

from gb_backend.ai.research_scenarios import compare_scenarios, ScenarioVersion

SOURCE=dict(source_as_of='2026-12-01T12:00:00+05:30',evidence_sha256='a'*64)


class ResearchScenarioTests(unittest.TestCase):
    def test_equity_independent_branches_and_immutable_version(self):
        base=dict(instrument='NSE:TEST',price=100,eps=5,multiple=20,volume=1000)
        bull=dict(base,price=120,eps=6,multiple=25,volume=2000)
        unknown=dict(base,eps=None,volume=None)
        scenarios={'bull':bull,'unknown':unknown}
        result=compare_scenarios('stock',base,scenarios,**SOURCE)
        data=result.open();by={b['name']:b for b in data['branches']}
        self.assertEqual(data['source_as_of'],'2026-12-01T06:30:00+00:00')
        self.assertEqual(by['bull']['result']['valuation'],'150.00000000')
        self.assertEqual(by['bull']['change_pct'],'20.00000000')
        self.assertEqual([x['delta'] for x in by['bull']['waterfall']],['20.00000000','20.00000000','30.00000000'])
        self.assertEqual(by['unknown']['result']['valuation_state'],'unavailable')
        self.assertIsNone(by['unknown']['result']['volume'])
        self.assertEqual(result,compare_scenarios('stock',base,dict(reversed(list(scenarios.items()))),**SOURCE))
        self.assertFalse(data['live']);self.assertFalse(data['execution_eligible']);self.assertFalse(data['actual_holdings_mutated'])
        base['price']=999;bull['eps']=99;data['branches'].clear()
        self.assertEqual(result.open()['baseline_inputs']['price'],100)
        self.assertEqual(len(result.open()['branches']),2)
        with self.assertRaises(FrozenInstanceError):result.version='bad'
        with self.assertRaises(ValueError):ScenarioVersion(result.payload+b' ',result.version)

    def test_explicit_scope_and_missing_evidence(self):
        base=dict(instrument='NSE:TEST',price=100,eps=5,multiple=20,volume=1000)
        for changed in (dict(base,instrument='NSE:OTHER'),dict(base,price='NaN'),dict(base,volume=1.25),dict(base,price=True)):
            with self.assertRaises(ValueError):compare_scenarios('stock',base,{'x':changed},**SOURCE)
        with self.assertRaises(ValueError):compare_scenarios('stock',base,{'x':base},source_as_of='2026-12-01T12:00:00',evidence_sha256='a'*64)
        with self.assertRaises(ValueError):compare_scenarios('stock',base,{'x':base},source_as_of=SOURCE['source_as_of'],evidence_sha256='')

    def portfolio(self):
        return dict(capital=100000,members=[dict(instrument='NSE:A',weight=50,shock_pct=0,volatility_pct=20),
                    dict(instrument='NSE:B',weight=30,shock_pct=0,volatility_pct=10)],cash_weight=20,
                    cash_shock_pct=0,cost=0,correlations=[[1,0],[0,1]],rebalance='none')

    def test_portfolio_signed_waterfall_cash_cost_correlation(self):
        base=self.portfolio();branch=deepcopy(base)
        branch['members'][0]['shock_pct']=10;branch['members'][1]['shock_pct']=-5
        branch['cash_shock_pct']=1;branch['cost']=100
        result=compare_scenarios('portfolio',base,{'stress':branch},**SOURCE).open()
        scenario=result['branches'][0];value=scenario['result']
        self.assertEqual(value['pnl'],'3600.00000000')
        self.assertEqual(value['return_pct'],'3.60000000')
        self.assertEqual(sum(Decimal(x['delta']) for x in scenario['waterfall']),Decimal(scenario['delta']))
        self.assertAlmostEqual(float(value['assumed_volatility_pct']),109**.5,places=7)
        self.assertEqual(base['members'][0]['shock_pct'],0)
        branch['correlations']=None
        value=compare_scenarios('portfolio',base,{'unknown':branch},**SOURCE).open()['branches'][0]['result']
        self.assertEqual(value['risk_state'],'unavailable');self.assertIsNone(value['assumed_volatility_pct'])

    def test_portfolio_rebalance_and_impossible_correlations(self):
        base=self.portfolio();branch=deepcopy(base)
        branch['members'][0]['weight']=40;branch['members'][1]['weight']=40
        with self.assertRaisesRegex(ValueError,'rebalancing'):compare_scenarios('portfolio',base,{'changed':branch},**SOURCE)
        branch['rebalance']='hypothetical_initial'
        compare_scenarios('portfolio',base,{'changed':branch},**SOURCE)
        branch['correlations']=[[1,.5],[0,1]]
        with self.assertRaises(ValueError):compare_scenarios('portfolio',base,{'changed':branch},**SOURCE)
        bad=deepcopy(base);bad['members'][0]['weight']=40;bad['members'][1]['weight']=20
        bad['members'].append(dict(instrument='NSE:C',weight=20,shock_pct=0,volatility_pct=15))
        bad['correlations']=[[1,1,1],[1,1,-1],[1,-1,1]]
        with self.assertRaisesRegex(ValueError,'positive semidefinite'):compare_scenarios('portfolio',bad,{'changed':bad},**SOURCE)

    def test_options_delegate_to_existing_model_signed_leg_cost_and_scope(self):
        base=dict(draft=dict(underlying='N50',spot=100,valuation_day='2026-12-01',rate_pct=6,
                            legs=[dict(expiry='2026-12-31',option_type='CE',strike=100,quantity=10,side='BUY',entry=4,iv_pct=20,exchange_token='123')]),cost=0)
        changed=deepcopy(base);changed['draft']['spot']=110;changed['draft']['legs'][0]['strike']=105
        changed['draft']['legs'][0]['exchange_token']=None;changed['cost']=2
        def model(draft):
            pnl=(draft['spot']-100)*draft['legs'][0]['quantity']
            return dict(model_pnl=pnl,legs=[dict(model_pnl=pnl)],greeks={},curve=[],iv_scenarios=[],time_scenarios=[],
                        assumptions='fixture model',execution_eligible=False,model_only=True)
        adapter=Mock(side_effect=model)
        result=compare_scenarios('options',base,{'strike shock':changed},option_model=adapter,**SOURCE).open()
        branch=result['branches'][0]
        self.assertEqual(branch['delta'],'98.00000000')
        self.assertEqual(branch['waterfall'],[dict(component='leg_0',delta='100.00000000'),dict(component='cost',delta='-2.00000000')])
        self.assertEqual(adapter.call_count,2);self.assertEqual(adapter.call_args_list[1].args[0],changed['draft'])
        self.assertEqual(base['draft']['legs'][0]['strike'],100)
        changed['draft']['legs'][0]['exchange_token']='123'
        with self.assertRaisesRegex(ValueError,'broker token'):compare_scenarios('options',base,{'changed':changed},option_model=adapter,**SOURCE)
        with self.assertRaisesRegex(ValueError,'non-research'):compare_scenarios('options',base,{'changed':base},option_model=lambda _:dict(execution_eligible=True),**SOURCE)


if __name__=='__main__':unittest.main()
