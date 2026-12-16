"""Package refactor: existing import names must keep the same implementation."""
import ast
import importlib
import inspect
import unittest
from pathlib import Path

MOVED = {
    "gb_ai": "gb_backend.ai.gb_ai",
    "gb_ai_bootstrap": "gb_backend.ai.gb_ai_bootstrap",
    "gb_ai_journal": "gb_backend.ai.gb_ai_journal",
    "gb_ai_quant": "gb_backend.ai.gb_ai_quant",
    "gb_ai_regime": "gb_backend.ai.gb_ai_regime",
    "gb_ai_scorecard": "gb_backend.ai.gb_ai_scorecard",
    "gb_ai_structure": "gb_backend.ai.gb_ai_structure",
    "gb_ai_validation": "gb_backend.ai.gb_ai_validation",
    "gb_ai_walkforward": "gb_backend.ai.gb_ai_walkforward",
    "instrument_research": "gb_backend.ai.instrument_research",
    "research_risk": "gb_backend.ai.research_risk",
    "broker_router": "gb_backend.brokers.common.broker_router",
    "broker_session_policy": "gb_backend.brokers.common.broker_session_policy",
    "routing_preferences": "gb_backend.brokers.common.routing_preferences",
    "groww_auth": "gb_backend.brokers.groww.groww_auth",
    "groww_builder_feed": "gb_backend.brokers.groww.groww_builder_feed",
    "groww_callback": "gb_backend.brokers.groww.groww_callback",
    "groww_chart_transport": "gb_backend.brokers.groww.groww_chart_transport",
    "groww_instruments": "gb_backend.brokers.groww.groww_instruments",
    "groww_market_window": "gb_backend.brokers.groww.groww_market_window",
    "groww_paper_candles": "gb_backend.brokers.groww.groww_paper_candles",
    "groww_paper_mapping": "gb_backend.brokers.groww.groww_paper_mapping",
    "groww_quotes": "gb_backend.brokers.groww.groww_quotes",
    "groww_readonly": "gb_backend.brokers.groww.groww_readonly",
    "groww_sdk_probe": "gb_backend.brokers.groww.groww_sdk_probe",
    "groww_session_cache": "gb_backend.brokers.groww.groww_session_cache",
    "groww_stream": "gb_backend.brokers.groww.groww_stream",
    "kotak_index_stream": "gb_backend.brokers.kotak.kotak_index_stream",
    "kotak_instruments": "gb_backend.brokers.kotak.kotak_instruments",
    "kotak_portfolio_report": "gb_backend.brokers.kotak.kotak_portfolio_report",
    "kotak_quotes": "gb_backend.brokers.kotak.kotak_quotes",
    "kotak_readonly": "gb_backend.brokers.kotak.kotak_readonly",
    "kotak_reconcile": "gb_backend.brokers.kotak.kotak_reconcile",
    "kotak_scrip_packets": "gb_backend.brokers.kotak.kotak_scrip_packets",
    "kotak_sessions": "gb_backend.brokers.kotak.kotak_sessions",
    "dhan_ingest": "gb_backend.brokers.dhan.dhan_ingest",
    "dhan_manifest": "gb_backend.brokers.dhan.dhan_manifest",
    "upstox": "gb_backend.brokers.upstox.upstox",
    "chart_sessions": "gb_backend.market_data.chart_sessions",
    "dedicated_feed_worker": "gb_backend.market_data.dedicated_feed_worker",
    "feed_failover": "gb_backend.market_data.feed_failover",
    "live_tick_cache": "gb_backend.market_data.live_tick_cache",
    "market_data_engine": "gb_backend.market_data.market_data_engine",
    "observation_candles": "gb_backend.market_data.observation_candles",
    "observation_gaps": "gb_backend.market_data.observation_gaps",
    "paper_feed_probe": "gb_backend.market_data.paper_feed_probe",
    "pg_paper_start": "gb_backend.strategy.pg_paper_start",
    "pg_paper_checkpoints": "gb_backend.strategy.pg_paper_checkpoints",
    "strategy_dispatch": "gb_backend.strategy.strategy_dispatch",
    "execution_safety": "gb_backend.execution.execution_safety",
    "order_intents": "gb_backend.execution.order_intents",
    "order_latency": "gb_backend.execution.order_latency",
    "pg_order_lifecycle": "gb_backend.execution.pg_order_lifecycle",
    "priority_order_worker": "gb_backend.execution.priority_order_worker",
    "broker_vault": "gb_backend.security.broker_vault",
    "credential_vault": "gb_backend.security.credential_vault",
    "desk_auth": "gb_backend.security.desk_auth",
    "pg_runtime": "gb_backend.database.pg_runtime",
    "pg_provision": "gb_backend.database.pg_provision",
    "pg_market": "gb_backend.database.pg_market",
    "pg_index_minutes": "gb_backend.database.pg_index_minutes",
    "pg_identity": "gb_backend.database.pg_identity",
    "desk_chart_view": "gb_backend.web.desk_chart_view",
    "desk_gb_ai": "gb_backend.web.desk_gb_ai",
    "desk_instrument_view": "gb_backend.web.desk_instrument_view",
    "desk_identity_api": "gb_backend.web.desk_identity_api",
    "pg_identity_api": "gb_backend.web.pg_identity_api",
    "async_tick_writer": "gb_backend.legacy.async_tick_writer",
    "strategy_recovery": "gb_backend.legacy.strategy_recovery",
    "tick_journal": "gb_backend.legacy.tick_journal",
    "pg_workspace": "gb_backend.workspace.shared",
    "pg_admin_panel": "gb_backend.web.desk.routes"
}

class BackendPackageLayout(unittest.TestCase):
    def test_alias_identity(self):
        for old,new in MOVED.items():
            with self.subTest(old=old):
                self.assertIs(importlib.import_module(old),importlib.import_module(new))

    def test_workspace_composition(self):
        from pg_workspace import WorkspaceMixin
        from gb_backend.workspace import shared
        self.assertIs(WorkspaceMixin,shared.WorkspaceMixin)
        methods=[name for cls in WorkspaceMixin.__bases__ for name,value in vars(cls).items()
                 if not name.startswith("__") and (callable(value) or isinstance(value,staticmethod))]
        self.assertEqual(set(methods),set(["broker_portfolio","native_account_snapshot","holdings","save_holding","remove_holding","watchlist","add_watch","remove_watch","assign_broker","enroll_my_broker","_enroll_hosted_upstox","_register_proven_broker","broker_accounts","routing_preferences","save_routing_preferences","connect_saved_broker","save_broker_profile","set_broker_token","clear_broker_token","stress_policies","save_stress_policy","_stress_decision","safety_policies","save_safety_policy","latch_emergency","preview_order","_preview_order","record_order_intent","order_intents","kotak_snapshot","kotak_session_start","kotak_session_refresh","kotak_session_stop","_kotak_snapshot","review_bound_kotak_candidate","_paper_transport_guard","_paper_route_selection","_bound_paper_credentials","_bind_paper_worker","_make_bound_paper_feed","bind_paper_worker_feed","start_bound_paper_run","strategy_library","organized_strategy_library","browse_comparison_folders","resolve_comparison_selection","bulk_trash_library","search_comparison_revisions","create_library_folder","rename_library_folder","remove_library_folder","organize_library_strategy","duplicate_library_strategy","restore_library_strategy","save_library_strategy","adopt_library_strategy","export_library_strategy","set_strategy_visibility","archive_library_strategy","import_strategy_code","backtest_saved_strategy","preview_saved_strategy_payoff","paper_strategy_templates","paper_primary_readiness","start_paper_template","_live_start_context","live_start_readiness","start_live_template","recover_bound_paper_run","recover_saved_paper_run","_resume_paper_candidate","interrupt_bound_paper_run","bound_paper_runs","stop_only_paper_checkpoint","stop_bound_paper_run","bound_paper_chart","bound_paper_run","paper_feed_probe","_chart_account","_run_observation_scope","create_strategy_chart_observation","start_run_observation","read_run_observation","read_live_run_history","_read_live_run_history","review_saved_live_run","stop_run_observation","start_groww_chart","start_groww_market_chart","_start_groww_chart","groww_chart_snapshot","groww_chart_stream_reader","stop_groww_chart","groww_snapshot","lab_option_depth","_lab_research_groww_binding","_lab_historical_read","_lab_archived_read","lab_historical_expiries","lab_historical_contracts","lab_historical_options","lab_execution_quality","read_bound_groww_order_execution","read_saved_execution_preflight","certified_live_account_risk","bind_groww_order_observation","observe_groww_order","read_groww_leg_state","read_groww_basket_state","recover_groww_order_observation","recover_groww_run_attempt","reconcile_saved_live_attempt","reconcile_live_run_attempt","create_run_share","list_run_shares","import_run_share","revoke_run_share","read_shared_run"]))
        self.assertEqual(len(methods),len(set(methods)))
        self.assertEqual(inspect.getmodule(WorkspaceMixin.review_bound_kotak_candidate).__name__,"gb_backend.workspace.kotak")
        self.assertEqual(inspect.getmodule(WorkspaceMixin.lab_option_depth).__name__,"gb_backend.workspace.groww")
        for name in ("_lab_research_groww_binding", "_lab_historical_read","_lab_archived_read", "lab_historical_expiries", "lab_historical_contracts", "lab_historical_options"):
            self.assertEqual(inspect.getmodule(getattr(WorkspaceMixin,name)).__name__,"gb_backend.workspace.groww")
        self.assertEqual(inspect.getmodule(WorkspaceMixin.lab_execution_quality).__name__,"gb_backend.workspace.trading")
        self.assertEqual(inspect.getmodule(WorkspaceMixin.holdings).__name__,"gb_backend.workspace.portfolio")
        self.assertEqual(inspect.getmodule(WorkspaceMixin.start_paper_template).__name__,"gb_backend.workspace.trading")

    def test_root_paths(self):
        from kotak_portfolio_report import ROOT
        self.assertEqual(ROOT,Path(__file__).resolve().parents[1])
        import pg_paper_start
        self.assertEqual(Path(pg_paper_start.__file__).resolve().parents[3],Path(__file__).resolve().parents[1])

    def test_source_definitions_are_not_silently_shadowed(self):
        """Check canonical Python source, including the concatenated Builder.

        Separate modules may intentionally expose equally named APIs. Detect
        repeated definitions within one actual namespace instead of treating
        import compatibility aliases or generated artifacts as duplicates.
        """
        root=Path(__file__).resolve().parents[1]
        builder=root/"builder"
        units=[]
        for path in sorted((root/"backend").rglob("*.py")):
            if "__pycache__" in path.parts or path.name.startswith("test_"):
                continue
            units.append((str(path.relative_to(root)),path.read_text(encoding="utf-8")))
        parts=sorted((builder/"src_py").glob("*.py"))
        units.append(("builder/src_py (assembled)", "".join(
            p.read_text(encoding="utf-8") for p in parts)))
        for path in sorted(builder.glob("*.py")):
            if path.name not in ("algo_builder.py","algo_builder.tpl.py"):
                units.append((str(path.relative_to(root)),path.read_text(encoding="utf-8")))
        duplicates=[]
        bodies={}
        definitions=(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)
        def check_scope(node,label):
            names={}
            for item in node.body:
                if not isinstance(item,definitions):continue
                if item.name in names:
                    # Python's descriptor setter/deleter intentionally replaces
                    # a property using the same declaration name.
                    descriptor=any(isinstance(d,ast.Attribute) and
                        isinstance(d.value,ast.Name) and d.value.id==item.name and
                        d.attr in ("setter","deleter") for d in getattr(item,"decorator_list",[]))
                    if not descriptor:
                        duplicates.append(f"{label}: {item.name} at {names[item.name]} and {item.lineno}")
                names[item.name]=item.lineno
                if isinstance(item,(ast.FunctionDef,ast.AsyncFunctionDef)):
                    body=item.body
                    if (body and isinstance(body[0],ast.Expr) and
                            isinstance(body[0].value,ast.Constant) and isinstance(body[0].value.value,str)):
                        body=body[1:]
                    # Report substantial exactly repeated executable bodies.
                    # Names/signatures and domain boundaries still need review.
                    if sum(sum(1 for _ in ast.walk(statement)) for statement in body)>=100:
                        key=tuple(ast.dump(statement,include_attributes=False) for statement in body)
                        bodies.setdefault(key,[]).append(f"{label}.{item.name}:{item.lineno}")
                check_scope(item,label+"."+item.name)
        for label,source in units:
            check_scope(ast.parse(source,filename=label),label)
        identical=[locations for locations in bodies.values() if len(locations)>1]
        print(f"Source namespace audit: {len(units)} Python units, {len(parts)} Builder fragments; "
              f"{len(duplicates)} shadowed declarations; {len(identical)} substantial identical bodies.")
        for locations in identical:
            print("IDENTICAL BODY:", " | ".join(locations))
        self.assertFalse(duplicates,"Repeated definitions shadow earlier code:\n"+"\n".join(duplicates))


    def test_saved_paper_start_keeps_independent_route_and_revision(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from uuid import uuid4
        from desk_auth import Denied
        from gb_backend.strategy import pg_strategy_library as library
        from gb_backend.workspace.trading import TradingMixin
        owner,data,backup,execution,sid=(uuid4() for _ in range(5))
        settings={"general":{"tf":1,"lots":2},"ind":{},"cases":[{"trigger":"time"}]}
        _,_,digest=library._validate("Saved","N50",settings)
        row=dict(strategy_id=str(sid),name="Saved",instrument="N50",settings=settings)
        route=dict(data_account_id=str(data),backup_account_id=str(backup),
                   execution_account_id=str(execution),source_role="primary",
                   live_orders_enabled=False,revision=1,scope="temporary_override")
        feed=object();dataset=object();connection=object()
        host=SimpleNamespace(_bind_paper_worker=Mock(return_value=(owner,route,feed)),
                             workspace=Mock(return_value=nullcontext((connection,owner))))
        engine=Mock();engine.start_bound_paper_run.return_value="run-fixture"
        with patch("gb_backend.strategy.pg_paper_start.own_selected",return_value=row) as selected:
            result=TradingMixin.start_bound_paper_run(host,"fixture",{},engine=engine,
                dataset=dataset,instrument="N50",strategy_id=str(sid),snapshot_hash=digest)
            selected.assert_called_once_with(connection,owner,str(sid),str(sid),digest)
            args=engine.start_bound_paper_run.call_args.args
            self.assertEqual(args[:3],(str(owner),route,feed))
            store=args[3]
            self.assertEqual((store.owner,store.saved_revision),(owner,digest))
            self.assertEqual((store.binding["data_account_id"],store.binding["backup_account_id"],
                              store.binding["execution_account_id"]),(str(data),str(backup),str(execution)))
            self.assertIs(args[4],dataset)
            self.assertEqual((args[5],args[6]),("N50",str(sid)))
            self.assertFalse(result["live_orders_enabled"])
            route["execution_account_id"]=str(uuid4())
            self.assertEqual(store.binding["execution_account_id"],str(execution))
            selected.return_value=dict(row,strategy_id=str(uuid4()))
            with self.assertRaises(Denied):
                TradingMixin.start_bound_paper_run(host,"fixture",{},engine=engine,dataset=dataset,
                    instrument="N50",strategy_id=str(sid),snapshot_hash=digest)
            self.assertEqual(engine.start_bound_paper_run.call_count,1)

    def test_broker_portfolio_queries_retain_owner_and_provider_scope(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from uuid import uuid4
        from desk_auth import Denied
        from gb_backend.workspace.groww import GrowwMixin
        from gb_backend.workspace.kotak import KotakMixin
        owner,account=uuid4(),uuid4()
        host=SimpleNamespace(broker_key=object(),workspace=lambda token:nullcontext((object(),owner)))
        for provider,mixin,method in (("groww",GrowwMixin,"groww_snapshot"),
                                     ("kotak",KotakMixin,"_kotak_snapshot")):
            with self.subTest(provider=provider),patch("gb_backend.workspace."+provider+".q") as query:
                query.return_value.mappings.return_value.first.return_value=None
                args=(host,"fixture",{"id":str(account)})
                with self.assertRaises(Denied):
                    getattr(mixin,method)(*args,*(["once"] if provider=="kotak" else []))
                sql=query.call_args.args[1]
                self.assertIn("a.provider='"+provider+"'",sql)
                self.assertEqual(query.call_args.kwargs,{"u":owner,"i":account})


    def test_native_snapshot_denies_missing_owner_account_before_transport(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch
        from uuid import uuid4
        from gb_backend.workspace.accounts import AccountsMixin
        from desk_auth import Denied
        owner,account=uuid4(),uuid4()
        host=SimpleNamespace(broker_key=b"x"*32,workspace=lambda token:nullcontext((object(),owner)))
        with patch("gb_backend.workspace.accounts.q") as query,patch("requests.Session") as transport:
            query.return_value.mappings.return_value.first.return_value=None
            with self.assertRaises(Denied):AccountsMixin.native_account_snapshot(host,"fixture",{"id":str(account)})
            self.assertEqual(query.call_args.kwargs,{"u":owner,"i":account})
            transport.assert_not_called()
