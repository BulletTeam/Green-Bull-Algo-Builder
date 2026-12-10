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
