"""Backend cross-component acceptance over deterministic research fixtures.

This suite covers the stock, portfolio and option data contracts. It does
not certify mobile gestures, authenticated persistence or network consumers.
"""
from copy import deepcopy
from hashlib import sha256
import json
from unittest import TestCase
from uuid import UUID

from gb_backend.ai.lab_layout import validate, portfolio, tool_registry, strategy_references
from gb_backend.ai.research_artifacts import dataset, pinned_results
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.ai.research_replay import Observation, ReplayClock, reopen_checkpoint
from gb_backend.ai.research_scenarios import compare_scenarios, ScenarioVersion
from gb_backend.ai.lab_analytics import model

STAMP='2026-12-01T10:00:00+05:30'
SOURCE=dict(source_as_of=STAMP,evidence_sha256='a'*64)


def ident(n):
    return str(UUID(int=n))


def member(symbol,weight='1'):
    return dict(exchange='NSE',symbol=symbol,weight=weight)


def panel(n,tool,**extra):
    return dict(id=ident(n),tool=tool,wide=False,note='',**extra)


def option_draft():
    leg=dict(expiry='2026-12-31',option_type='CE',strike=26000,quantity=65,
             side='BUY',entry=100,iv_pct=20,exchange_token='2')
    return dict(underlying='NIFTY',spot=26000,valuation_day='2026-12-01',rate_pct=7,
                legs=[leg,dict(leg,option_type='PE',side='SELL',quantity=130,exchange_token='3')])


def layout_fixture():
    stock=dict(id=ident(1),name='Stock',kind='stock',members=[member('ABC')],strategy=None,
               panels=[panel(11,'chart'),panel(12,'metrics'),panel(13,'sheet'),panel(14,'notes')])
    options=dict(id=ident(2),name='Options',kind='options',members=[],strategy=None,draft=option_draft(),
                 panels=[panel(21,'payoff'),panel(22,'greeks'),panel(23,'scenario')])
    basket=dict(id=ident(3),name='Portfolio',kind='portfolio',members=[member('ABC','1'),member('XYZ','3')],
                strategy=None,panels=[panel(31,'allocation'),panel(32,'performance'),panel(33,'correlation')])
    return dict(active=stock['id'],labs=[stock,options,basket])


def bars(prices):
    return [dict(day=f'2026-11-{27+i:02d}',open=str(p),high=str(p+1),low=str(p-1),
                 close=str(p),volume='100',fetched_at=f'2026-11-{27+i:02d}T12:00:00Z')
            for i,p in enumerate(prices)]


class WorkspaceAcceptanceTests(TestCase):
    def test_three_projects_round_trip_and_scope_isolation(self):
        original=layout_fixture()
        saved=validate(original)
        self.assertEqual(validate(json.loads(json.dumps(saved))),saved)
        registry=tool_registry()
        self.assertTrue(all(not r['execution_eligible'] for r in registry.values()))
        for lab in saved['labs']:
            for p in lab['panels']:
                self.assertIn(lab['kind'],registry[p['tool']]['kinds'])
        changed=deepcopy(saved)
        changed['labs'][0]['members']=[member('NEW')]
        changed['labs'][0]['panels'][1]['context']=dict(members=[member('ABC')],strategy=None)
        changed['labs'][0]['panels'].append(panel(15,'trend_engine'))
        restored=validate(changed)
        self.assertEqual(restored['labs'][1:],saved['labs'][1:])
        self.assertEqual(restored['labs'][0]['members'],[member('NEW')])
        self.assertEqual(restored['labs'][0]['panels'][1]['context']['members'],[member('ABC')])
        self.assertEqual(saved['labs'][0]['members'],[member('ABC')])
        changed['labs'][0]['panels'].append(panel(16,'payoff'))
        with self.assertRaises(ValueError):validate(changed)

    def test_stock_report_sheet_and_checkpoint_provenance(self):
        from gb_backend.ai.research_evidence import canonical
        report=dict(exchange='NSE',symbol='ABC',timeframe='daily',bars=bars([100,120]),
                    as_of='2026-11-28',live=False,execution_eligible=False)
        receipt=dict(report_id=ident(40),evidence_sha256=canonical(report)[1],report=report)
        selected=[member('ABC')]
        exported=dataset(receipt,'2026-11-27','2026-11-28')
        results=pinned_results(selected,[receipt])
        cells=dict(exported['cells'],E1='=C2-C1')
        sheet=evaluate_sheet(cells,results)
        self.assertEqual(sheet['cells']['E1']['value'],'20')
        self.assertTrue(all(r['report_id']==receipt['report_id'] and r['evidence_sha256']==receipt['evidence_sha256']
                            for r in sheet['lineage']['E1']))
        self.assertEqual(evaluate_sheet(cells,[])['cells']['C1']['error'],'UNAVAILABLE')
        with self.assertRaises(ValueError):pinned_results([member('OTHER')],[receipt])
        payload=json.dumps(sheet,sort_keys=True).encode()
        row=Observation(STAMP,STAMP,STAMP,payload,sha256(payload).hexdigest(),'calendar','coverage',True)
        clock=ReplayClock((('sheet',(row,)),),STAMP)
        body,digest=clock.checkpoint(inputs={'report':receipt['report_id']},layout=validate(layout_fixture()),
                                     tool_revisions={'sheet':'v1'})
        reopened,meta=reopen_checkpoint(body,digest)
        self.assertEqual(reopened.frame()['sheet']['observation'].payload,payload)
        self.assertEqual(meta['inputs']['report'],receipt['report_id'])
        self.assertEqual(meta['layout']['labs'][0]['kind'],'stock')
        self.assertEqual(meta['tool_revisions'],{'sheet':'v1'})

    def test_option_selection_signed_model_and_scenario_receipt(self):
        draft=option_draft()
        original=deepcopy(draft)
        valued=model(draft)
        self.assertFalse(valued['execution_eligible'])
        self.assertFalse(valued['quotes_available'])
        self.assertEqual([x['signed_units'] for x in valued['legs']],[65,-130])
        base=dict(draft=draft,cost=0)
        shifted=deepcopy(base);shifted['draft']['spot']=26200;shifted['cost']=25
        report=compare_scenarios('options',base,{'spot shock':shifted},**SOURCE)
        branch=report.open()['branches'][0]
        self.assertAlmostEqual(float(branch['delta']),sum(float(x['delta']) for x in branch['waterfall']),places=3)
        self.assertEqual(ScenarioVersion(report.payload,report.version).open(),report.open())
        self.assertEqual(draft,original)
        lab=layout_fixture()['labs'][1]
        lab['panels'].append(panel(24,'strategy',context=dict(members=[],strategy=dict(strategy_id=ident(41),snapshot_hash='c'*64))))
        saved=validate(dict(active=lab['id'],labs=[lab]))
        self.assertEqual(list(strategy_references(saved)),[dict(strategy_id=ident(41),snapshot_hash='c'*64)])

    def test_portfolio_missing_coverage_and_independent_scenario(self):
        members=layout_fixture()['labs'][2]['members']
        results=[dict(bars=bars([100,120])),dict(bars=bars([100,80]))]
        self.assertEqual(portfolio(members,results)['return_pct'],'-10.0000')
        self.assertIsNone(portfolio(members,[results[0],dict(bars=[])])['return_pct'])
        state=dict(capital=100000,members=[
            dict(instrument='NSE:ABC',weight=25,shock_pct=0,volatility_pct=20),
            dict(instrument='NSE:XYZ',weight=75,shock_pct=0,volatility_pct=None)],
            cash_weight=0,cash_shock_pct=0,cost=0,correlations=None,rebalance='none')
        branch=deepcopy(state);branch['members'][0]['shock_pct']=20;branch['members'][1]['shock_pct']=-20
        version=compare_scenarios('portfolio',state,{'observed-shape stress':branch},**SOURCE)
        result=version.open()['branches'][0]['result']
        self.assertEqual(result['return_pct'],'-10.00000000')
        self.assertEqual(result['risk_state'],'unavailable')
        self.assertFalse(version.open()['actual_holdings_mutated'])
        self.assertEqual(state['members'][0]['shock_pct'],0)
