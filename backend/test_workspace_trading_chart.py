from contextlib import nullcontext
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from gb_backend.workspace.trading import TradingMixin, Denied


class TradingChartTests(TestCase):
    def setUp(self):
        self.owner,self.run,self.data,self.backup,self.execution=[uuid4() for _ in range(5)]
        self.host=SimpleNamespace(workspace=lambda token:nullcontext((None,self.owner)))
        self.chart=dict(run_id=str(self.run),execution_mode='paper',
            route_binding=dict(source_role='backup',data_account_id=str(self.data),
                backup_account_id=str(self.backup),execution_account_id=str(self.execution)),
            markers=[],execution_evidence=None)

    def read(self):
        with patch('pg_paper_checkpoints.read_chart',return_value=self.chart) as read:
            result=TradingMixin.bound_paper_chart(self.host,'token',{'run_id':str(self.run)})
            read.assert_called_once_with(None,self.owner,self.run)
            return result

    def test_pinned_backup_does_not_switch_to_primary(self):
        result=self.read()
        self.assertEqual(result['data_account_id'],str(self.backup))
        self.assertEqual(result['execution_account_id'],str(self.execution))
        self.assertTrue(result['markers_simulated'])
        self.assertFalse(result['execution_eligible'])
        self.assertFalse(result['live_orders_enabled'])
        self.assertNotIn('data_account_id',self.chart)

    def test_missing_backup_fails_closed(self):
        self.chart['route_binding']['backup_account_id']=None
        with self.assertRaises(Denied):self.read()

    def test_wrong_run_or_live_account_fails_closed(self):
        self.chart['run_id']=str(uuid4())
        with self.assertRaises(Denied):self.read()
        self.chart.update(run_id=str(self.run),execution_mode='live',
            execution_evidence={'account_id':str(uuid4())})
        with self.assertRaises(Denied):self.read()
        self.chart['execution_evidence']['account_id']=str(self.execution)
        self.assertFalse(self.read()['markers_simulated'])

class LiveReadinessTests(TestCase):
    def setUp(self):
        self.strategy=str(uuid4())
        self.body=dict(source_id=self.strategy,strategy_id=self.strategy,
                       snapshot_hash='a'*64,route={'id':str(uuid4()),'routing_revision':1})
        self.host=TradingMixin()

    def test_read_only_preflight_reports_runtime_and_provider_blockers(self):
        with patch('gb_backend.execution.live_dispatch.live_runtime_available',return_value=False), \
             patch.object(self.host,'_live_start_context',side_effect=Denied('live_execution_provider_unsupported')) as validate, \
             patch('gb_backend.execution.live_reconciliation.register_saved_live_supervisor') as launch:
            r=self.host.live_start_readiness('token',self.body)
            validate.assert_called_once_with('token',self.body)
            launch.assert_not_called()
        self.assertEqual(r['state'],'blocked')
        self.assertEqual(r['blockers'],['live_mutations_disabled','live_execution_provider_unsupported'])
        self.assertFalse(r['live_orders_enabled'])
        self.assertFalse(r['execution_eligible'])
        self.assertFalse(r['broker_sampled'])

    def test_ready_configuration_is_not_an_order_permit(self):
        with patch('gb_backend.execution.live_dispatch.live_runtime_available',return_value=True), \
             patch.object(self.host,'_live_start_context',return_value=(uuid4(),{})), \
             patch('gb_backend.execution.live_reconciliation.register_saved_live_supervisor') as launch:
            r=self.host.live_start_readiness('token',self.body)
            self.assertEqual(r['state'],'configuration_ready')
            self.assertEqual(r['blockers'],[])
            self.assertEqual(r['snapshot_hash'],self.body['snapshot_hash'])
            self.assertFalse(r['execution_eligible'])
            with self.assertRaises(Denied):
                self.host.start_live_template('token',self.body)
            launch.assert_not_called()

    def test_unsupported_execution_route_fails_before_broker_io(self):
        with patch.object(self.host,'_bind_paper_worker',create=True,
                          return_value=(uuid4(),{'providers':{'execution_account_id':'upstox'}},None)):
            with self.assertRaisesRegex(Denied,'live_execution_provider_unsupported'):
                self.host._live_start_context('token',self.body)

    def test_kotak_requires_its_own_runtime_certification(self):
        owner=uuid4()
        route={'providers':{'execution_account_id':'kotak'}}
        with patch.object(self.host,'_bind_paper_worker',return_value=(owner,route,None)), \
             patch('gb_backend.execution.live_dispatch.live_runtime_available',
                   side_effect=lambda auth,provider=None: provider=='groww'), \
             patch.object(self.host,'workspace',create=True) as workspace:
            with self.assertRaisesRegex(Denied,'live_provider_not_certified'):
                self.host._live_start_context('token',self.body)
            workspace.assert_not_called()
