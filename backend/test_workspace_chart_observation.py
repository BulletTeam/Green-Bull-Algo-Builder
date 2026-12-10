"""Read-only run chart evidence; no broker or database calls."""
from contextlib import nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from gb_backend.workspace.charts import ChartsMixin, Denied


class RunObservationTests(TestCase):
    def setUp(self):
        self.owner,self.run,self.data,self.execution=map(lambda _:uuid4(),range(4))
        self.host=SimpleNamespace(workspace=lambda token:nullcontext((None,self.owner)),
            _run_observation_scope=Mock(return_value=(SimpleNamespace(account=self.data),
                'revision',('NSE','CASH','26000'),None,None,datetime(2026,12,4,4,tzinfo=timezone.utc))),
            _stress_decision=Mock(return_value={'state':'unavailable','blockers':[]}),
            chart_sessions=SimpleNamespace(snapshot=Mock(return_value={'state':'receiving','chart':None})))
        self.route=dict(source_role='primary',data_account_id=str(self.data),
                        backup_account_id=None,execution_account_id=str(self.execution))
        self.marker=dict(id='m',kind='entry',time_ms=1796200000000,quantity=25,premium='100',
                         source='paper_model_ledger')

    def read(self,evidence,locked_route=None):
        with patch('pg_paper_checkpoints.read_chart',return_value=evidence) as read, \
             patch('gb_backend.workspace.charts.q') as query:
            query.return_value.mappings.return_value.first.return_value=dict(
                execution_mode=evidence['execution_mode'],route_binding=self.route if locked_route is None else locked_route)
            result=ChartsMixin.read_run_observation(self.host,'token',{'run_id':str(self.run)})
            read.assert_called_once_with(None,self.owner,self.run)
            return result

    def evidence(self,mode='paper'):
        return dict(run_id=str(self.run),execution_mode=mode,route_binding=self.route,
                    markers=[self.marker],markers_truncated=False,
                    marker_source='paper_model_ledger' if mode=='paper' else 'groww_order_trade_observation',
                    execution_evidence={'account_id':str(self.execution)})

    def test_paper_markers_are_returned_without_live_authority(self):
        response=self.read(self.evidence())
        self.assertEqual(response['markers'],[self.marker])
        self.assertEqual(response['marker_state'],'available')
        self.assertEqual(response['execution_account_id'],str(self.execution))
        self.assertTrue(response['markers_simulated'])
        self.assertFalse(response['execution_eligible'])
        self.assertFalse(response['live_orders_enabled'])

    def test_unavailable_paper_markers_are_explicit(self):
        evidence=self.evidence()
        evidence.update(markers=[],marker_source='unavailable')
        self.assertEqual(self.read(evidence)['marker_state'],'unavailable')

    def test_live_wrong_execution_account_is_denied(self):
        evidence=self.evidence('live')
        evidence['execution_evidence']['account_id']=str(uuid4())
        with self.assertRaises(Denied):self.read(evidence)

    def test_wrong_data_account_is_denied(self):
        self.route['data_account_id']=str(uuid4())
        with self.assertRaises(Denied):self.read(self.evidence())


    def test_changed_persisted_route_cannot_supply_markers_or_stress(self):
        locked=dict(self.route,execution_account_id=str(uuid4()))
        with self.assertRaises(Denied):
            self.read(self.evidence(),locked_route=locked)
        self.host._stress_decision.assert_not_called()

    def test_builder_receipt_requires_matching_chart_and_never_replaces_markers(self):
        evidence=self.evidence()
        signals=dict(state="observed",source="builder_closed_bar_review",execution_eligible=False,
                     events=[dict(kind="entry_rule",time_ms=1796200000000,bar_close_ms=1796200060000,
                                  interval_seconds=60,case_index=0)])
        evidence["builder_signals"]=signals
        self.host.chart_sessions.snapshot.return_value["instrument"]=["NSE","CASH","26000"]
        observed=self.read(evidence)
        self.assertEqual(observed["builder_signals"],signals)
        self.assertEqual(observed["markers"],[self.marker])
        self.host.chart_sessions.snapshot.return_value["instrument"]=["NSE","CASH","other"]
        self.assertEqual(self.read(evidence)["builder_signals"]["state"],"unavailable")

    def test_checkpoint_rule_requires_exact_revision_and_observed_closed_data(self):
        from gb_backend.strategy.pg_paper_checkpoints import IST_SHIFT_MS,builder_signal_projection
        start=19999*1440+555
        binding=dict(authority="postgresql",provider="groww",owner=str(self.owner),
                     route=self.route,instrument="N50")
        spot=dict(exchange="NSE",segment="CASH",exchange_token="26000")
        snapshot=dict(feed_binding=binding,chart_spot=spot,now=start+3)
        row=dict(snapshot=snapshot,instrument="N50",route_binding=self.route,strategy_revision="a"*64)
        receipt=dict(run_id=str(self.run),strategy_revision=row["strategy_revision"],binding=binding,
                     chart_spot=spot,observed_minute=start+3,events=[[0,start,start+3,3]])
        bars=[dict(start_ms=(start+i)*60000-IST_SHIFT_MS) for i in range(3)]
        projection=builder_signal_projection(receipt,row,self.run,bars)
        self.assertEqual(projection["events"],[dict(kind="entry_rule",case_index=0,time_ms=bars[0]["start_ms"],
                               bar_close_ms=bars[-1]["start_ms"]+60000,interval_seconds=180)])
        self.assertEqual(builder_signal_projection(receipt,row,self.run,bars[:-1])["events"],[])
        self.assertEqual(builder_signal_projection(dict(receipt,strategy_revision="b"*64),row,self.run,bars)["state"],
                         "unavailable")
        self.assertEqual(builder_signal_projection(dict(receipt,events=[[0,start,start+4,4]]),row,self.run,bars)["state"],
                         "unavailable")
