"""Actual read-only Live preflight contract, with strictly in-memory SQL/session fixtures."""
from contextlib import nullcontext
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from gb_backend.workspace.trading import TradingMixin, Denied
from gb_backend.strategy.pg_strategy_library import _validate


class ReadOnlyResult:
    def __init__(self, value):
        self.value = value
    def mappings(self):
        return self
    def first(self):
        return self.value
    def scalar(self):
        return self.value


class LiveReadinessContractTests(TestCase):
    def setUp(self):
        self.owner, self.data, self.backup, self.execution, self.strategy = [uuid4() for _ in range(5)]
        self.saved_route = dict(data_mode='own', data_account_id=self.data, backup_account_id=self.backup,
                                execution_account_id=self.execution, revision=7)
        self.providers = {self.data:'groww', self.backup:'groww', self.execution:'kotak'}
        self.execution_reread = 'kotak'
        settings = {'general':{},'ind':{},'cases':[{'on':True,'entry':[],'exit':[]}]}
        _,_,digest = _validate('fixture', 'BN', settings)
        self.saved_strategy = dict(strategy_id=self.strategy,name='fixture',instrument='BN',settings=settings,revision_hash=digest)
        self.body = dict(source_id=str(self.strategy),strategy_id=str(self.strategy),snapshot_hash=digest,
                         route={'id':str(self.data),'routing_revision':7})
        self.policy = dict(max_quantity=5,max_gross=Decimal('10000'),max_account_gross=Decimal('20000'),
                           max_daily_loss=Decimal('300'),daily_cost_reserve=Decimal('20'),
                           max_spread_bps=Decimal('50'),emergency_latched=False)
        self.queries=[]
        self.connection=Mock()
        self.connection.execute.side_effect=self.query
        self.host=TradingMixin()
        self.host.workspace=Mock(side_effect=lambda token:nullcontext((self.connection,self.owner)))
        self.host._chart_account=Mock(return_value=dict(canonical_account_id='fixture',envelope=b'fixture',
                                                        groww_session=b'fixture'))
        self.host.groww_sessions=Mock()
        self.host.groww_sessions.read.return_value=object()
        self.host._make_bound_paper_feed=Mock(return_value=Mock(spec=[]))
        self.session=Mock()
        self.patch_runtime=patch('gb_backend.execution.live_dispatch.live_runtime_available',return_value=True)
        self.runtime=self.patch_runtime.start()
        self.addCleanup(self.patch_runtime.stop)
        p=patch('gb_backend.execution.live_dispatch.active_execution_adapter',return_value=self.session)
        self.adapter=p.start();self.addCleanup(p.stop)
        p=patch('gb_backend.execution.live_reconciliation.register_saved_live_supervisor')
        self.launch=p.start();self.addCleanup(p.stop)

    def query(self, statement, params):
        sql=str(statement)
        self.queries.append((sql,params))
        self.assertTrue(sql.lstrip().upper().startswith('SELECT'),sql)
        self.assertEqual(params['u'],self.owner)
        if 'gb_private.routing_preferences' in sql:
            return ReadOnlyResult(self.saved_route)
        if 'gb_private.broker_accounts' in sql:
            if 'i' in params:
                return ReadOnlyResult(self.providers.get(params['i']))
            self.assertEqual(params['a'],self.execution)
            return ReadOnlyResult(self.execution_reread)
        if 'gb_private.strategy_library' in sql:
            if params.get('sid')!=self.strategy or params.get('h')!=self.saved_strategy['revision_hash']:
                return ReadOnlyResult(None)
            return ReadOnlyResult(self.saved_strategy)
        if 'gb_private.execution_safety' in sql:
            self.assertEqual(params['a'],self.execution)
            return ReadOnlyResult(self.policy)
        self.fail('Unexpected query '+sql)

    def check(self, body=None, blocker=None):
        receipt=self.host.live_start_readiness('fixture-token',body or self.body)
        self.assertEqual(receipt['strategy_id'],(body or self.body)['strategy_id'])
        self.assertEqual(receipt['snapshot_hash'],(body or self.body)['snapshot_hash'])
        self.assertFalse(receipt['execution_eligible'])
        self.assertFalse(receipt['live_orders_enabled'])
        self.assertFalse(receipt['broker_sampled'])
        self.launch.assert_not_called()
        if blocker is None:
            self.assertEqual(receipt['state'],'configuration_ready')
            self.assertEqual(receipt['blockers'],[])
        else:
            self.assertEqual(receipt['state'],'blocked')
            self.assertIn(blocker,receipt['blockers'])
        return receipt

    def test_exact_revision_route_six_limits_and_certified_execution_account(self):
        self.check()
        self.session.require_saved_session.assert_called_once_with(self.connection,self.execution)
        self.adapter.assert_called_once_with(self.host,self.owner,'kotak')
        self.host._chart_account.assert_called_once_with(self.connection,self.owner,self.data)
        self.host.groww_sessions.read.assert_called_once_with(self.owner,self.data,b'fixture',b'fixture')
        self.assertEqual(self.runtime.call_args_list[1].kwargs,{'provider':'kotak'})

    def test_unsupported_saved_model_shape_is_not_configuration_ready(self):
        # Readiness used to verify only route/certification/risk and claim
        # "configuration_ready" for a case layout the supervisor then denies.
        for cases,mode,blocker in (
            ([{"on":True},{"on":False},{"on":True}],"fixed","one_case_required"),
            ([{"on":False}],"fixed","one_case_required"),
            ([{"on":True}],"compound","fixed_size_required"),
            ([{"on":True}],"risk","fixed_size_required"),
        ):
            with self.subTest(mode=mode,blocker=blocker,cases=cases):
                settings={"general":{"size_mode":mode},"ind":{},"cases":cases}
                _,_,digest=_validate("fixture","BN",settings)
                self.saved_strategy=dict(self.saved_strategy,settings=settings,revision_hash=digest)
                body=dict(self.body,snapshot_hash=digest)
                self.check(body,blocker)
                self.session.require_saved_session.assert_not_called()
                self.adapter.assert_not_called()
                self.assertEqual(self.host._make_bound_paper_feed.return_value.mock_calls,[])
                # Active startup also takes the exact same configuration gate.
                with self.assertRaisesRegex(Denied,blocker):
                    self.host.start_live_template("fixture-token",dict(body,confirm_live=True))
                self.launch.assert_not_called()

    def test_missing_each_limit_missing_policy_and_latched_stop(self):
        original=self.policy.copy()
        for field in original:
            if field=='emergency_latched':
                continue
            with self.subTest(field=field):
                self.policy={**original,field:None}
                self.check(blocker='account_risk_limits_unconfigured')
                self.session.require_saved_session.assert_not_called()
        self.policy=None
        self.check(blocker='account_risk_limits_unconfigured')
        self.policy={**original,'emergency_latched':True}
        self.check(blocker='emergency_latched')
        self.session.require_saved_session.assert_not_called()

    def test_wrong_saved_strategy_source_hash_and_corrupt_settings(self):
        self.check({**self.body,'source_id':str(uuid4())},'not_found')
        self.check({**self.body,'snapshot_hash':'a'*64},'not_found')
        self.saved_strategy={**self.saved_strategy,'settings':{'general':{'changed':True},'ind':{},'cases':[]}}
        self.check(blocker='strategy_or_route_unavailable')
        self.session.require_saved_session.assert_not_called()

    def test_wrong_route_revision_selected_account_or_provider(self):
        self.check({**self.body,'route':{'id':str(self.data),'routing_revision':6}},'stale_or_missing')
        self.check({**self.body,'route':{'id':str(self.backup),'routing_revision':7}},'select_own_data_account_first')
        self.providers[self.data]='upstox'
        self.check(blocker='paper_feed_probe_unsupported')
        self.providers[self.data]='groww'
        self.providers[self.execution]='upstox'
        self.check(blocker='live_execution_provider_unsupported')
        del self.providers[self.execution]
        self.check(blocker='not_found')
        self.session.require_saved_session.assert_not_called()

    def test_execution_account_reconfirmed_and_host_certificate_required(self):
        self.execution_reread='upstox'
        self.check(blocker='strategy_or_route_unavailable')
        self.execution_reread='kotak'
        self.runtime.side_effect=lambda auth,provider=None: provider is None
        self.check(blocker='live_provider_not_certified')
        self.session.require_saved_session.assert_not_called()

    def test_saved_execution_session_required_and_host_off_remains_blocked(self):
        self.session.require_saved_session.side_effect=Denied('connect_saved_execution_account_first')
        self.check(blocker='connect_saved_execution_account_first')
        self.runtime.side_effect=lambda auth,provider=None: provider=='kotak'
        self.session.require_saved_session.side_effect=None
        self.check(blocker='live_mutations_disabled')

    def test_principal_change_between_route_binding_and_revision_read_fails_closed(self):
        self.host.workspace.side_effect=[nullcontext((self.connection,self.owner)),
                                         nullcontext((self.connection,uuid4()))]
        self.check(blocker='not_found')
        self.assertFalse(any('strategy_library' in sql for sql,_ in self.queries))
        self.session.require_saved_session.assert_not_called()
