"""Read-only run chart evidence; no broker or database calls."""
from contextlib import nullcontext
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
                'revision',None,None,None,None)),
            chart_sessions=SimpleNamespace(snapshot=Mock(return_value={'state':'receiving','chart':None})))
        self.route=dict(source_role='primary',data_account_id=str(self.data),
                        backup_account_id=None,execution_account_id=str(self.execution))
        self.marker=dict(id='m',kind='entry',time_ms=1796200000000,quantity=25,premium='100',
                         source='paper_model_ledger')

    def read(self,evidence):
        with patch('pg_paper_checkpoints.read_chart',return_value=evidence) as read:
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
