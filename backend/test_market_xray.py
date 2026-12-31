from copy import deepcopy
from datetime import date,timedelta
from contextlib import nullcontext
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch
from desk_auth import Denied
from gb_backend.ai import market_xray
from gb_backend.ai.research_evidence import canonical,chart_xray
from gb_backend.ai.instrument_research import summarize
from gb_backend.ai.research_risk import risk_metrics
from gb_backend.ai.gb_ai_quant import features
from gb_backend.database.pg_market import MarketMixin


def report_fixture(count=90):
    bars=[dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),open=str(100+i),high=str(102+i),low=str(99+i),close=str(101+i),volume='1000',fetched_at='2025-06-01T18:00:00+05:30',price_basis='unadjusted') for i in range(count)]
    return dict(exchange='NSE',symbol='FIXTURE',timeframe='daily',window=120,source='stored_yahoo_daily',live=False,execution_eligible=False,bars=bars,advanced_evidence={'xray':chart_xray(bars)})


def request(report,day,rid=None):
    return dict(selection={k:report[k] for k in ('exchange','symbol','timeframe','window')},evidence_sha256=canonical({k:v for k,v in report.items() if k!='evidence_sha256'})[1],report_id=rid,day=day)


class MarketXrayTests(TestCase):
    def test_exact_single_prefix_30_canonical_metrics_no_future(self):
        report=report_fixture();i=24;body=request(report,report['bars'][i]['day']);prefix=report['bars'][:i+1]
        with patch.object(market_xray,'summarize',wraps=summarize) as one,patch.object(market_xray,'risk_metrics',wraps=risk_metrics) as two,patch.object(market_xray,'features',wraps=features) as three:
            actual=market_xray.selected_prefix(report,body)
            for calculator in (one,two,three):calculator.assert_called_once_with(prefix)
        expected={**summarize(prefix),**risk_metrics(prefix),**features(prefix)}
        self.assertEqual(len(actual['metrics']),30)
        self.assertEqual({m['key']:m['value'] for m in actual['metrics']},{k:expected[k] for _,k,_,_ in market_xray.METRICS})
        self.assertEqual(actual['prefix_observations'],25)
        self.assertEqual(actual['prefix_sha256'],canonical(prefix)[1])
        self.assertEqual(actual['evidence_sha256'],canonical({k:v for k,v in actual.items() if k!='evidence_sha256'})[1])
        self.assertFalse(actual['execution_eligible']);self.assertFalse(actual['live'])
        changed=deepcopy(report);changed['bars'][-1].update(close='500',high='501');changed['advanced_evidence']['xray']=chart_xray(changed['bars'])
        after=market_xray.selected_prefix(changed,request(changed,body['day']))
        self.assertEqual(after['metrics'],actual['metrics']);self.assertEqual(after['prefix_sha256'],actual['prefix_sha256'])
        self.assertNotEqual(after['source_report_sha256'],actual['source_report_sha256'])

    def test_first_observation_unavailable_session_and_wrong_scope(self):
        report=report_fixture(10);body=request(report,report['bars'][0]['day']);one=market_xray.selected_prefix(report,body)
        m={x['key']:x for x in one['metrics']};self.assertEqual(m['sma20']['state'],'unavailable');self.assertIsNone(m['atr14']['value'])
        self.assertEqual(one['session_studies']['reason'],'requires_reviewed_intraday_observations')
        self.assertGreater(one['unavailable'],0);self.assertEqual(one['available']+one['unavailable'],30)
        for bad in ({**body,'day':'2025-12-31'},{**body,'evidence_sha256':'0'*64},{**body,'selection':{**body['selection'],'symbol':'OTHER'}},{**body,'report_id':'not-a-uuid'}):
            with self.assertRaises(ValueError):market_xray.selected_prefix(report,bad)
        damaged=deepcopy(report);damaged['advanced_evidence']['xray'][0]['prefix_observations']=2
        with self.assertRaises(ValueError):market_xray.selected_prefix(damaged,request(damaged,body['day']))
        summary={**report,'advanced_evidence':None,'bars':None}
        with self.assertRaises(market_xray.PrefixUnavailable):market_xray.selected_prefix(summary,request(summary,body['day']))

    def test_current_digest_and_saved_owner_gate_fail_closed(self):
        report=report_fixture(20);body=request(report,report['bars'][3]['day']);report['evidence_sha256']=body['evidence_sha256']
        fixture=SimpleNamespace(identity=SimpleNamespace(transaction=lambda:nullcontext(None)),principal=Mock(return_value={'uid':'alice'}),workspace_research=Mock(return_value=report),read_research=Mock())
        current=MarketMixin.workspace_xray_prefix(fixture,'fixture-token',body)
        self.assertEqual(current['prefix_observations'],4);fixture.workspace_research.assert_called_once_with('fixture-token',body['selection']);fixture.read_research.assert_not_called()
        with self.assertRaises(Denied):MarketMixin.workspace_xray_prefix(fixture,'fixture-token',{**body,'evidence_sha256':'f'*64})
        saved={**body,'report_id':'11111111-1111-1111-1111-111111111111'}
        fixture.read_research=Mock(return_value={'private':True,'evidence_sha256':body['evidence_sha256'],'report':{k:v for k,v in report.items() if k!='evidence_sha256'}})
        fixture.workspace_research.reset_mock()
        retained=MarketMixin.workspace_xray_prefix(fixture,'fixture-token',saved)
        self.assertEqual(retained['metrics'],current['metrics']);fixture.workspace_research.assert_not_called()
        fixture.read_research=Mock(side_effect=Denied('not_found'))
        with self.assertRaises(Denied):MarketMixin.workspace_xray_prefix(fixture,'foreign-token',saved)
        fixture.principal=Mock(side_effect=[{'uid':'alice'},{'uid':'bob'}])
        with self.assertRaises(Denied):MarketMixin.workspace_xray_prefix(fixture,'fixture-token',body)
