"""Owner-scoped trading workspace operations."""
from . import shared
from hashlib import sha256
from .shared import (
    re,
    IntegrityError,
    SQLAlchemyError,
    contextmanager,
    Denied,
    NeoError,
    Lock,
    public_routing,
    resolve_probe_route,
    selected_source,
    GrowwPaperFeed,
    q,
    uid,
    revision,
)


class TradingMixin:
    @staticmethod
    @contextmanager
    def _paper_transport_guard():
        # Same process-wide authenticated broker budget as existing read probes.
        if not shared.GROWW_FETCH_LOCK.acquire(timeout=8):
            raise ValueError("Groww paper transport busy")
        try:yield
        finally:shared.GROWW_FETCH_LOCK.release()


    def _paper_route_selection(self,c,owner,mid,rev,role,override):
        saved=q(c,"""SELECT data_mode,data_account_id,backup_account_id,execution_account_id,revision
            FROM gb_private.routing_preferences WHERE owner_id=:u""",u=owner).mappings().first()
        if saved is None:raise Denied("select_own_data_account_first")
        if saved["revision"]!=rev:raise Denied("stale_or_missing")
        route=resolve_probe_route(saved,rev,override)
        try:selected_source(route,mid,role)
        except ValueError:raise Denied("select_own_data_account_first") from None
        # Validate every account in the explicit route, even the accounts
        # not contacted during this read-only preflight.
        providers={}
        for field in ("data_account_id","backup_account_id","execution_account_id"):
            account=route[field]
            if account is None:continue
            provider=q(c,"SELECT provider FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:i",
                u=owner,i=account).scalar()
            if provider is None:raise Denied("not_found")
            providers[field]=provider
        binding={**public_routing(route),"source_role":role,"scope":"temporary_override" if override is not None else "saved_default",
                 "providers":providers}
        provider=providers["data_account_id" if role=="primary" else "backup_account_id"]
        if provider!="groww":raise Denied("paper_feed_probe_unsupported")
        row=self._chart_account(c,owner,mid)
        if row is None:raise Denied("connect_saved_broker_first")
        envelope=bytes(row["envelope"])
        status=self.groww_sessions.read(owner,mid,envelope,row["groww_session"])
        if status is None:raise Denied("connect_saved_broker_first")
        return row["canonical_account_id"],envelope,bytes(row["groww_session"]),status,binding



    def _bound_paper_credentials(self,owner,mid,ucc,envelope,issued):
        """Trusted in-process callback. No browser token or persisted plaintext.
        A replaced/expired/revoked issued session requires explicit rebind;
        never silently switch to another session after a revocation.
        """
        guard=Lock()
        invalid=False
        def credentials():
            nonlocal invalid
            with guard:
                if invalid:raise ValueError("paper credential binding invalidated")
                try:
                    with self.paper_worker_workspace(owner) as c:
                        row=self._chart_account(c,owner,mid)
                        if (row is None or row["canonical_account_id"]!=ucc
                                or bytes(row["envelope"])!=envelope
                                or row["groww_session"] is None
                                or bytes(row["groww_session"])!=issued):
                            raise ValueError("paper credential binding changed")
                        status=self.groww_sessions.read(owner,mid,envelope,row["groww_session"])
                        if status is None:raise ValueError("paper broker session expired")
                        return status.access,ucc
                except (Denied,SQLAlchemyError,ValueError):
                    invalid=True
                    raise ValueError("paper credential binding invalidated; reconcile before rebind") from None
        return credentials


    def _bind_paper_worker(self,token,b):
        """Resolve the authenticated owner and pinned feed together."""
        if not isinstance(b,dict) or not {"id","routing_revision"}<=set(b)<={"id","routing_revision","source_role","route_override"}:
            raise ValueError("invalid paper binding fields")
        mid=uid(b["id"]);rev=revision(b["routing_revision"])
        role=b.get("source_role","primary");override=b.get("route_override")
        if role not in ("primary","backup") or ("route_override" in b and override is None):
            raise Denied("invalid_route_override")
        with self.workspace(token) as (c,owner):
            ucc,envelope,issued,_,binding=self._paper_route_selection(c,owner,mid,rev,role,override)
        credentials=self._bound_paper_credentials(owner,mid,ucc,envelope,issued)
        return owner,binding,self._make_bound_paper_feed(owner,mid,issued,credentials)

    def _make_bound_paper_feed(self,owner,mid,issued,credentials):
        return GrowwPaperFeed(credentials,transport_guard=self._paper_transport_guard,
            minute_cache=shared.GROWW_PAPER_CACHE,cache_scope=(owner,mid,sha256(issued).digest()))


    def bind_paper_worker_feed(self,token,b):
        _,binding,feed=self._bind_paper_worker(token,b)
        return binding,feed


    def start_bound_paper_run(self,token,b,*,engine,dataset,instrument,strategy_id,snapshot_hash,name=None,band=3,
                              clock=None,sleeper=None):
        """Trusted host start, resolving only an active owner-owned saved revision."""
        from pg_paper_start import selected_template
        from pg_paper_checkpoints import PgPaperCheckpoints
        owner,binding,feed=self._bind_paper_worker(token,b)
        with self.workspace(token) as (c,principal):
            if principal!=owner:raise Denied("not_found")
            template=selected_template(c,owner,strategy_id,strategy_id,snapshot_hash)
            if template["instrument"]!=instrument:raise Denied("invalid_instrument")
        store=PgPaperCheckpoints(self,owner,binding,saved_revision=snapshot_hash)
        run_id=engine.start_bound_paper_run(str(owner),binding,feed,store,dataset,instrument,
            str(uid(strategy_id)),template["settings"],name=name or template["name"],band=band,clock=clock,sleeper=sleeper)
        return {"run_id":run_id,"execution_mode":"paper","route_binding":binding,"live_orders_enabled":False}


    def strategy_library(self,token):
        from ..strategy.pg_strategy_library import own_items
        with self.workspace(token) as (c,owner):
            return own_items(c,owner)

    def save_library_strategy(self,token,b):
        from ..strategy.pg_strategy_library import save
        with self.workspace(token) as (c,owner):
            if 'principal_uid' in b and b['principal_uid'] != str(owner):
                raise Denied('authentication_required')
            return save(c,owner,b["name"],b["instrument"],b["settings"])

    def adopt_library_strategy(self,token,b):
        from ..strategy.pg_strategy_library import adopt,own_selected
        from ..strategy.pg_paper_start import archive_selected
        with self.workspace(token) as (c,owner):
            if own_selected(c,owner,b["source_id"],b["strategy_id"],b["snapshot_hash"]):
                raise Denied("already_in_library")
            template=archive_selected(c,owner,b["source_id"],b["strategy_id"],b["snapshot_hash"])
            return adopt(c,owner,b["source_id"],b["strategy_id"],b["snapshot_hash"],template)

    def export_library_strategy(self,token,b):
        from ..strategy.pg_strategy_library import export_owned
        with self.workspace(token) as (c,owner):
            return export_owned(c,owner,b["strategy_id"])

    def set_strategy_visibility(self,token,b):
        from ..strategy.pg_strategy_library import visibility
        with self.workspace(token) as (c,owner):
            return visibility(c,owner,b["strategy_id"],b["is_public"],b["visibility_revision"])

    def archive_library_strategy(self,token,b):
        from ..strategy.pg_strategy_library import archive
        with self.workspace(token) as (c,owner):
            return archive(c,owner,b["strategy_id"],b["visibility_revision"])

    def import_strategy_code(self,token,b):
        from ..strategy.pg_strategy_library import import_code
        with self.workspace(token) as (c,owner):
            return import_code(c,owner,b["code"])

    def backtest_saved_strategy(self,token,b,*,coverage_only=False,paged_limits=None,prepared_snapshot=None,long_policy=None):
        """Only days within the exact saved revision's verified archive window."""
        from ..strategy.revision_review import owned_revision
        from ..database.builder_history import run_saved_backtest,saved_backtest_availability
        from ..database.private_upstox_backtest import route,load_batches
        from ..strategy import pg_backtest_reports as reports
        from uuid import uuid4
        keys={"strategy_id","snapshot_hash"}
        required=keys if coverage_only else keys|{"days","coverage_token"}
        if (not isinstance(b,dict) or not required<=set(b)<=required|{"archive_end","archive_source"}|({"run_id"} if not coverage_only else set()) or
                "archive_end" in b and type(b["archive_end"]) is not str):
            raise ValueError("invalid saved backtest scope")
        source=b.get("archive_source")
        if source not in (None,"existing_archive","private_upstox","private_legacy") or "archive_source" in b and source is None:
            raise ValueError("invalid saved backtest source")
        if long_policy is not None:
            from ..strategy.backtest_long_saved_policy import LongSavedBacktestPolicy
            if (type(long_policy) is not LongSavedBacktestPolicy or
                    source!="existing_archive" or "archive_end" not in b or
                    (prepared_snapshot is None and (coverage_only or "run_id" not in b)) or
                    (not coverage_only and paged_limits!=long_policy.page_limits())):
                raise ValueError("trusted internal long saved Backtest policy required")
        day_limit=31 if long_policy is None else long_policy.input.calendar_days
        if not coverage_only and (type(b["days"]) is not int or not 1<=b["days"]<=day_limit
                or not isinstance(b["coverage_token"],str) or len(b["coverage_token"])!=64):
            raise ValueError("invalid saved backtest duration")
        paged=paged_limits is not None
        snapshot_mode=prepared_snapshot is not None
        if snapshot_mode:
            from ..strategy import backtest_source_snapshot as snapshot_pipeline
            if (type(prepared_snapshot) is not snapshot_pipeline.PreparedSourceSnapshot or
                    source!="existing_archive" or "archive_end" not in b or (not coverage_only and not paged)):
                raise ValueError("internal saved snapshot requires explicit central full window")
        if paged and (coverage_only or type(paged_limits) is not dict or
                set(paged_limits)!={"max_archive_bytes","max_charts","max_legs_per_trade","max_trades"} or
                any(type(v) is not int or v<1 for v in paged_limits.values())):
            raise ValueError("invalid internal paged retention limits")
        run_id=None if coverage_only else reports.parse_run_id(b["run_id"]) if "run_id" in b else uuid4()
        digest=None if coverage_only else reports.request_digest(b)
        with self.workspace(token) as (c,owner):
            if "run_id" in b:
                if long_policy is None:
                    prior=reports.previous(c,owner,run_id,digest,b["strategy_id"],b["snapshot_hash"])
                else:
                    from ..strategy.pg_backtest_result_views import previous_result_summary
                    prior=previous_result_summary(c,owner,run_id,digest,b["strategy_id"],b["snapshot_hash"])
                if prior is not None:return prior
            if long_policy is not None and prepared_snapshot is None:
                raise ValueError("current prepared snapshot required for a new long run")
            saved=owned_revision(c,owner,b["strategy_id"],b["snapshot_hash"])
            # The explicitly selected central retained archive does not
            # depend on a private Upstox account or its routing revision.
            binding=None if source=="existing_archive" else route(c,owner)
        if self.market_reader is None:raise Denied("market_service_unavailable")
        archive_scope={"archive_end":b["archive_end"]} if "archive_end" in b else {}
        private={}
        if source in ("private_upstox","private_legacy") and binding is None:
            raise Denied("private_upstox_account_unavailable")
        if binding is not None and source!="existing_archive":
            family="private_legacy_sqlite_paise" if source=="private_legacy" else "private_provider_exact"
            if source is None:
                private["private_archive"]=lambda *args:load_batches(lambda:self.workspace(token),owner,binding,*args)
            else:
                private["private_archive"]=lambda *args:load_batches(lambda:self.workspace(token),owner,binding,*args,option_family=family)
        def validate_candidate(coverage,candidate,scope):
            dataset=candidate.get("dataset",{}) if isinstance(candidate,dict) else {}
            dataset_scope=dataset.get("scope",{}) if isinstance(dataset,dict) else {}
            dataset_hash=coverage.get("dataset_sha256")
            if (not isinstance(candidate,dict) or candidate.get("backtest_performed") is not True
                    or any(candidate.get(k)!=saved[k] or coverage.get(k)!=saved[k]
                           for k in ("strategy_id","snapshot_hash","instrument"))
                    or not isinstance(dataset,dict) or not isinstance(dataset_scope,dict)
                    or any(dataset_scope.get(k)!=v for k,v in scope.items())
                    or not isinstance(dataset_hash,str) or len(dataset_hash)!=64
                    or dataset.get("dataset_sha256")!=dataset_hash
                    or dataset_scope.get("option_archive")!="upstox_option"
                    or not isinstance(coverage.get("spot_source"),str)
                    or dataset_scope.get("spot_source")!=coverage.get("spot_source")
                    or dataset.get("reviewed_open_dates")!=list(reversed(coverage["covered_dates"]))
                    or dataset.get("state")!="stored_history"):
                raise Denied("archive_coverage_changed")

        if paged or snapshot_mode:
            from contextlib import contextmanager

            @contextmanager
            def transaction():
                with self.workspace(token) as (conn,principal):
                    if principal!=owner:raise Denied("not_found")
                    yield conn

        if snapshot_mode:
            # Every snapshot store/frame read retains the originating
            # authenticated session and verifies the same principal.
            class SnapshotWorkspace:
                @contextmanager
                def workspace(self,principal):
                    if principal!=owner:raise Denied("not_found")
                    with transaction() as conn:yield conn

        if paged:
            # The internal mode retains only a complete freshly evaluated
            # full-window candidate; a subset has no matching full receipt.
            from ..strategy.pg_backtest_paged import retain_paged

            def retain_completed(coverage,candidate,render_trade):
                if coverage.get("state")!="verified" or b["days"]!=coverage.get("max_days") or b["coverage_token"]!=coverage.get("coverage_token"):
                    raise Denied("archive_coverage_changed")
                scope=dict(instrument=saved["instrument"],first=coverage["covered_dates"][-1],
                           last=coverage["through_date"])
                validate_candidate(coverage,candidate,scope)
                if candidate.get("execution_eligible") is not False or candidate.get("live_orders_enabled") is not False:
                    raise Denied("backtest_report_scope_mismatch")
                if snapshot_mode and candidate["dataset"]!=prepared_snapshot.receipt:
                    raise Denied("archive_coverage_changed")
                if source is not None:candidate=dict(candidate,archive_source=source)

                def source_binding(selected):
                    # No credentials: only immutable run/source scope hashes
                    # and selected account's revision, as already verified.
                    selected=None if selected is None else [str(selected[0]),selected[1]]
                    return dict(source=source,routing=selected,
                                coverage_token=coverage["coverage_token"],
                                dataset_sha256=coverage["dataset_sha256"],
                                strategy_id=saved["strategy_id"],
                                revision_hash=saved["snapshot_hash"],scope=dict(candidate["dataset"]["scope"]))

                expected=source_binding(binding)
                guard_kwargs={}
                if snapshot_mode:
                    from ..database import backtest_source_generation as authority
                    witness=prepared_snapshot.receipt["source_generation"]
                    manifest=prepared_snapshot.published.manifest
                    expected["snapshot"]=dict(generation=witness,model_sha256=manifest.model_sha256,
                        seal_sha256=manifest.seal_sha256,receipt_sha256=manifest.receipt_sha256,
                        binding_sha256=manifest.binding_sha256,engine_sha256=prepared_snapshot.binding["engine_sha256"])
                    guard_kwargs["publication_guard"]=lambda:authority.publication_guard(self.market_reader,witness)
                    if long_policy is not None:guard_kwargs["bounded_policy"]=long_policy

                def recheck_binding(conn):
                    owned_revision(conn,owner,b["strategy_id"],b["snapshot_hash"])
                    current=None if source=="existing_archive" else route(conn,owner)
                    result_binding=source_binding(current)
                    if snapshot_mode:
                        import algo_builder as engine
                        result_binding["snapshot"]=dict(expected["snapshot"],
                            engine_sha256=snapshot_pipeline._engine_sha(engine))
                    return result_binding

                # Refuse changed owner/revision/route before staging; the
                # store independently checks again before publishing.
                with transaction() as conn:
                    if recheck_binding(conn)!=expected:
                        raise Denied("archive_coverage_changed")
                return retain_paged(transaction,owner,run_id,digest,saved,candidate,render_trade,
                    binding=expected,recheck_binding=recheck_binding,**paged_limits,**guard_kwargs)
        proof_scope={} if coverage_only else {"full_window_request":(b["days"],b["coverage_token"])}
        if paged:proof_scope["retain_completed"]=retain_completed
        if snapshot_mode:
            if long_policy is not None:proof_scope["long_policy"]=long_policy
            coverage=snapshot_pipeline.saved_snapshot_availability(self.market_reader,SnapshotWorkspace(),
                owner,saved,prepared_snapshot,**archive_scope,**proof_scope)
        else:
            coverage=saved_backtest_availability(self.market_reader,saved,**archive_scope,**private,**proof_scope)
        # This internal candidate must never enter the public coverage JSON.
        candidate=coverage.get("_full_window_candidate")
        if coverage_only:
            result={k:v for k,v in coverage.items() if k!="_full_window_candidate"}
        else:
            if coverage["state"]!="verified":raise Denied("archive_coverage_unavailable")
            if b["days"]>coverage["max_days"]:raise Denied("backtest_duration_exceeds_archive")
            if b["coverage_token"]!=coverage["coverage_token"]:raise Denied("archive_coverage_changed")
            scope=dict(instrument=saved["instrument"],first=coverage["covered_dates"][b["days"]-1],
                       last=coverage["through_date"])
            if paged:
                if b["days"]!=coverage["max_days"]:
                    raise Denied("paged_full_window_required")
                if not isinstance(candidate,dict) or candidate.get("run_id")!=str(run_id):
                    raise Denied("backtest_persistence_unavailable")
                # The callback verified and persisted the exact result before
                # the model was released; no second or legacy retention.
                if long_policy is not None:
                    if (candidate.get("storage_format")!="paged_v1" or candidate.get("paging_available") is not True or
                            type(candidate.get("report_bytes")) is not int or candidate["report_bytes"]>long_policy.max_report_bytes or
                            type(candidate.get("summary_bytes")) is not int or candidate["summary_bytes"]>long_policy.max_summary_bytes or
                            type(candidate.get("trade_count")) is not int or candidate["trade_count"]>long_policy.max_trades or
                            type(candidate.get("chart_count")) is not int or candidate["chart_count"]>long_policy.max_charts):
                        raise Denied("backtest_persistence_unavailable")
                    validate_candidate(coverage,candidate.get("summary"),scope)
                else:validate_candidate(coverage,candidate,scope)
                return candidate
            if b["days"]==coverage["max_days"]:
                # The request token and the retained evaluation must describe
                # the same exact owner revision, source and full-window input.
                validate_candidate(coverage,candidate,scope)
                result=candidate
            else:
                result=run_saved_backtest(self.market_reader,saved,scope,capture_report=True,**private)
        with self.workspace(token) as (c,principal):
            if principal!=owner:raise Denied("not_found")
            owned_revision(c,owner,b["strategy_id"],b["snapshot_hash"])
            if source!="existing_archive" and route(c,owner)!=binding:
                raise Denied("archive_coverage_changed")
            if not coverage_only and result.get("backtest_performed") is True:
                charts=result.pop("_completed_charts",None)
                if charts is None or not isinstance(result.get("result"),dict):
                    raise Denied("backtest_persistence_unavailable")
                if source is not None:result=dict(result,archive_source=source)
                return reports.retain(c,owner,run_id,digest,saved,result,charts)
        return dict(result,archive_source=source) if source is not None else result

    def saved_backtest_reports(self,token,b):
        from ..strategy.pg_backtest_reports import list_owned
        with self.workspace(token) as (c,owner):
            return list_owned(c,owner,b["strategy_id"],b["snapshot_hash"])

    def read_backtest_report(self,token,b):
        from ..strategy.pg_backtest_reports import read_owned
        with self.workspace(token) as (c,owner):
            return read_owned(c,owner,b["run_id"])

    def read_backtest_chart(self,token,b):
        from ..strategy.pg_backtest_reports import read_chart
        with self.workspace(token) as (c,owner):
            return read_chart(c,owner,b["run_id"],b["trade_index"],b["leg_index"])

    def preview_saved_strategy_payoff(self,token,b):
        from ..strategy.revision_review import owned_revision
        from ..database.builder_history import preview_saved_payoff
        with self.workspace(token) as (c,owner):
            saved=owned_revision(c,owner,b['strategy_id'],b['snapshot_hash'])
        if self.market_reader is None:raise Denied('market_service_unavailable')
        result=preview_saved_payoff(self.market_reader,saved,b['day'],b['expiry'],b['case'])
        with self.workspace(token) as (c,principal):
            if principal!=owner:raise Denied('not_found')
            owned_revision(c,owner,b['strategy_id'],b['snapshot_hash'])
        return result


    def paper_strategy_templates(self,token):
        from pg_paper_start import templates
        from gb_backend.execution.live_dispatch import live_runtime_available
        with self.workspace(token) as (c,owner):
            return {**templates(c,owner),"warmup_configured":callable(getattr(self,"paper_warmup",None)),
                    "live_start_available":live_runtime_available(self),
                    "live_orders_enabled":False}


    def paper_primary_readiness(self,token,b):
        """Preflight one immutable strategy and the current saved primary, no feed request."""
        from pg_paper_start import selected_template
        from pg_paper_checkpoints import paper_run_capacity
        with self.workspace(token) as (c,owner):
            item=selected_template(c,owner,b["source_id"],b["strategy_id"],b["snapshot_hash"])
            if not callable(getattr(self,"paper_warmup",None)):raise Denied("warmup_unavailable")
            if paper_run_capacity(c,owner)["available"]==0:raise Denied("paper_run_limit_reached")
            route=q(c,"""SELECT data_account_id,revision FROM gb_private.routing_preferences
                WHERE owner_id=:u AND data_mode='own'""",u=owner).mappings().first()
            if not route or not route["data_account_id"]:raise Denied("select_own_data_account_first")
            mid,rev=route["data_account_id"],route["revision"]
            self._paper_route_selection(c,owner,mid,rev,"primary",None)
            return dict(strategy_id=item["strategy_id"],snapshot_hash=b["snapshot_hash"],
                instrument=item["instrument"],route={"id":str(mid),"routing_revision":rev},
                data_provider="groww",state="prepared",feed_sampled=False,execution_mode="paper",
                live_orders_enabled=False,execution_eligible=False)


    def start_paper_template(self,token,b):
        from pg_paper_start import selected_template
        # Resolve the explicitly selected immutable strategy under owner RLS.
        with self.workspace(token) as (c,owner):
            template=selected_template(c,owner,b["source_id"],b["strategy_id"],b["snapshot_hash"])
            from pg_paper_checkpoints import paper_run_capacity
            if paper_run_capacity(c,owner)["available"]==0:
                raise Denied("paper_run_limit_reached")
        loader=getattr(self,"paper_warmup",None)
        if not callable(loader):raise Denied("warmup_unavailable")
        route=b["route"]
        if not isinstance(route,dict):raise Denied("invalid_route_override")
        # Validate selected broker before loading history; start revalidates it.
        self._bind_paper_worker(token,route)
        engine,dataset=loader(template["instrument"])
        try:
            return self.start_bound_paper_run(token,route,engine=engine,dataset=dataset,
                strategy_id=template["strategy_id"],snapshot_hash=b["snapshot_hash"],instrument=template["instrument"])
        except IntegrityError:
            raise Denied("paper_run_limit_reached") from None


    def _live_start_context(self,token,b):
        """Resolve the exact authorized route and immutable revision without order I/O."""
        if b["source_id"]!=b["strategy_id"]:raise Denied("not_found")
        owner,route,_=self._bind_paper_worker(token,b["route"])
        provider=route.get("providers",{}).get("execution_account_id")
        if provider not in ("groww","kotak"):
            raise Denied("live_execution_provider_unsupported")
        from gb_backend.execution.live_dispatch import live_runtime_available
        if not live_runtime_available(self,provider=provider):
            raise Denied("live_provider_not_certified")
        from gb_backend.execution.execution_safety import LIVE_RISK_FIELDS
        with self.workspace(token) as (c,principal):
            if principal!=owner:raise Denied("not_found")
            from gb_backend.strategy.pg_paper_start import selected_template
            template=selected_template(c,owner,b["source_id"],b["strategy_id"],b["snapshot_hash"])
            # Match the existing active supervisor's supported model shape,
            # without loading candles or asking the broker for anything.
            import sys
            from pathlib import Path
            from gb_backend.execution.pg_order_lifecycle import _normalized_review_settings
            builder=str(Path(__file__).resolve().parents[3]/"builder")
            if builder not in sys.path:sys.path.insert(0,builder)
            import algo_builder as engine
            st,cases=_normalized_review_settings(engine,template["settings"])
            if len(cases)!=1:raise Denied("one_case_required")
            if st["general"]["size_mode"]!="fixed":raise Denied("fixed_size_required")
            mid=uid(route["execution_account_id"])
            policy=q(c,"""SELECT max_quantity,max_gross,emergency_latched,max_account_gross,
                max_daily_loss,daily_cost_reserve,max_spread_bps FROM gb_private.execution_safety
                WHERE owner_id=:u AND account_id=:a""",u=owner,a=mid).mappings().first()
            if policy is None or any(policy[k] is None for k in ("max_quantity","max_gross",*LIVE_RISK_FIELDS)):
                raise Denied("account_risk_limits_unconfigured")
            if policy["emergency_latched"]:raise Denied("emergency_latched")
            if provider=="kotak":
                from gb_backend.execution.live_dispatch import active_execution_adapter
                from gb_backend.execution.live_reconciliation import _active_execution_provider
                selected=_active_execution_provider(c,owner,{"execution_account_id":mid,"route_binding":route})
                if selected!="kotak":raise Denied("live_execution_provider_unsupported")
                adapter=active_execution_adapter(self,owner,selected)
                session_check=getattr(adapter,"require_saved_session",None)
                if not callable(session_check):raise Denied("live_provider_not_certified")
                session_check(c,mid)
            else:
                row=self._chart_account(c,owner,mid)
                if row is None or row["groww_session"] is None or self.groww_sessions.read(
                    owner,mid,bytes(row["envelope"]),row["groww_session"]) is None:
                    raise Denied("connect_saved_execution_account_first")
        return owner,route


    def live_start_readiness(self,token,b):
        """Read-only readiness for the selected strategy, never an order permit."""
        from gb_backend.execution.live_dispatch import live_runtime_available
        blockers=[]
        if not live_runtime_available(self):blockers.append("live_mutations_disabled")
        try:
            self._live_start_context(token,b)
        except Denied as exc:
            reason=str(exc)
            allowed={"not_found","stale_or_missing","select_own_data_account_first",
                     "paper_feed_probe_unsupported","connect_saved_broker_first",
                     "invalid_route_override","live_execution_provider_unsupported",
                     "account_risk_limits_unconfigured","emergency_latched",
                     "connect_saved_execution_account_first","live_provider_not_certified","kotak_executor_not_certified",
                     "one_case_required","fixed_size_required"}
            blockers.append(reason if reason in allowed else "strategy_or_route_unavailable")
        except (ValueError,TypeError,KeyError):
            blockers.append("invalid_strategy_or_route")
        return dict(state="blocked" if blockers else "configuration_ready",blockers=blockers,
                    strategy_id=b["strategy_id"],snapshot_hash=b["snapshot_hash"],
                    live_orders_enabled=False,execution_eligible=False,broker_sampled=False)


    def start_live_template(self,token,b):
        """Explicit authenticated start; never convert a Paper run to Live."""
        from uuid import uuid4
        from gb_backend.execution.live_dispatch import live_runtime_available
        from gb_backend.execution.live_reconciliation import register_saved_live_supervisor
        if b.get("confirm_live") is not True:raise Denied("explicit_live_confirmation_required")
        if not live_runtime_available(self):raise Denied("live_mutations_disabled")
        owner,route=self._live_start_context(token,b)
        rid=uuid4()
        try:
            register_saved_live_supervisor(self,owner,rid,strategy_id=uid(b["strategy_id"]),
                strategy_revision=b["snapshot_hash"],route=route,active=True,session_token=token)
        except IntegrityError:raise Denied("live_account_already_running") from None
        return dict(run_id=str(rid),execution_mode="live",live_orders_enabled=True)


    def recover_bound_paper_run(self,token,b,*,clock=None,sleeper=None,claim_workspace=None):
        from pg_paper_checkpoints import recovery_candidate
        run_id=uid(b["run_id"]);version=b["version"]
        with self.workspace(token) as (c,owner):
            row=recovery_candidate(c,owner,run_id,version)
        return self._resume_paper_candidate(owner,row,version,lambda request:self._bind_paper_worker(token,request),
                                            clock=clock,sleeper=sleeper,claim_workspace=claim_workspace)

    def recover_saved_paper_run(self,owner,run_id,version,*,clock=None,sleeper=None):
        """Trusted server recovery; no browser session or implicit account switch."""
        from pg_paper_checkpoints import recovery_candidate
        with self.paper_worker_workspace(owner) as c:
            row=recovery_candidate(c,owner,run_id,version)
        def bind(request):
            mid=uid(request["id"]);rev=revision(request["routing_revision"])
            with self.paper_worker_workspace(owner) as c:
                ucc,envelope,issued,_,binding=self._paper_route_selection(
                    c,owner,mid,rev,request["source_role"],request.get("route_override"))
            credentials=self._bound_paper_credentials(owner,mid,ucc,envelope,issued)
            return owner,binding,self._make_bound_paper_feed(owner,mid,issued,credentials)
        return self._resume_paper_candidate(owner,row,version,bind,clock=clock,sleeper=sleeper)

    def _resume_paper_candidate(self,owner,row,version,bind,*,clock=None,sleeper=None,claim_workspace=None):
        from pg_paper_checkpoints import PgPaperCheckpoints
        if row["stop_requested"]:raise Denied("recovery_not_available")
        loader=getattr(self,"paper_warmup",None)
        if not callable(loader):raise Denied("warmup_unavailable")
        route=row["route_binding"];role=route["source_role"]
        request={"id":route["data_account_id" if role=="primary" else "backup_account_id"],
                 "routing_revision":route["revision"],"source_role":role}
        if route["scope"]=="temporary_override":
            request["route_override"]={k:route[k] for k in ("data_account_id","backup_account_id","execution_account_id")}
        actual_owner,binding,feed=bind(request)
        if actual_owner!=owner or binding!=route:raise Denied("recovery_not_available")
        engine,dataset=loader(row["instrument"])
        store=PgPaperCheckpoints(self,owner,binding,claim_workspace=claim_workspace)
        sid=engine.recover_bound_paper_run(str(owner),binding,feed,store,dataset,row["snapshot"],version,
                                          clock=clock,sleeper=sleeper)
        return {"run_id":sid,"execution_mode":"paper","live_orders_enabled":False}


    def interrupt_bound_paper_run(self,token,b):
        from pg_paper_checkpoints import interrupt_expired
        with self.workspace(token) as (c,owner):
            return interrupt_expired(c,owner,uid(b["run_id"]),b["version"])


    def bound_paper_runs(self,token):
        from pg_paper_checkpoints import list_runs
        with self.workspace(token) as (c,owner):
            return list_runs(c,owner)


    def stop_only_paper_checkpoint(self,token,b):
        """The native simulation control cannot reach the Live Supervisor."""
        from pg_paper_checkpoints import request_stop
        with self.workspace(token) as (c,owner):
            r=request_stop(c,owner,uid(b["run_id"]),paper_only=True)
        return {**r,"execution_mode":"paper"}


    def stop_bound_paper_run(self,token,b):
        from pg_paper_checkpoints import request_stop
        with self.workspace(token) as (c,owner):
            rid=uid(b["run_id"])
            row=q(c,"""SELECT execution_mode,snapshot->>'source' AS source FROM gb_private.strategy_runs
                WHERE owner_id=:u AND run_id=:r""",u=owner,r=rid).mappings().first()
            if row and row["execution_mode"]=="live" and row["source"]=="live_supervisor":
                from gb_backend.execution.pg_order_lifecycle import request_active_live_stop
                return request_active_live_stop(c,owner,rid,self.groww_sessions.clock())
            return request_stop(c,owner,rid)


    def bound_paper_chart(self,token,b):
        """Return an exact historical run projection; never resolve today's route."""
        from pg_paper_checkpoints import read_chart
        run_id=uid(b["run_id"])
        with self.workspace(token) as (c,owner):
            chart=read_chart(c,owner,run_id)
            route=chart.get("route_binding")
            mode=chart.get("execution_mode")
            if (chart.get("run_id")!=str(run_id) or mode not in ("paper","live")
                    or not isinstance(route,dict) or route.get("source_role") not in ("primary","backup")):
                raise Denied("stale_or_missing")
            role=route["source_role"]
            account=route.get("data_account_id" if role=="primary" else "backup_account_id")
            execution=route.get("execution_account_id")
            try:
                data_id=str(uid(account))
                execution_id=str(uid(execution))
            except (TypeError,ValueError,AttributeError,Denied):
                raise Denied("stale_or_missing") from None
            if mode=="live":
                evidence=chart.get("execution_evidence")
                if (not isinstance(evidence,dict) or evidence.get("account_id")!=execution_id):
                    raise Denied("stale_or_missing")
            return {**chart,"data_account_id":data_id,"execution_account_id":execution_id,
                    "markers_simulated":mode=="paper","execution_eligible":False,
                    "live_orders_enabled":False}


    def lab_execution_quality(self,token,body):
        from gb_backend.ai.market_workbench import execution_quality
        from pg_paper_checkpoints import read_chart
        from .run_diagnostics import read_owner_execution_timing
        run_id=uid(body["run_id"])
        with self.workspace(token) as (c,owner):
            chart=read_chart(c,owner,run_id)
            timing=(read_owner_execution_timing(c,owner,run_id,chart["execution_evidence"],
                                                 review_checkpoint=chart.get("server_review"))
                    if chart["execution_mode"]=="live" else None)
        return execution_quality(chart,body["reference_prices"],timing_receipt=timing)

    def bound_paper_run(self,token,run_id):
        from pg_paper_checkpoints import read_run
        with self.workspace(token) as (c,owner):
            return read_run(c,owner,uid(run_id))


    def paper_feed_probe(self,token,b):
        mid=uid(b["id"])
        rev=revision(b["routing_revision"])
        role=b.get("source_role","primary")
        override=b.get("route_override")
        if role not in ("primary","backup") or ("route_override" in b and override is None):
            raise Denied("invalid_route_override")
        exchange,spot_symbol,spot_token,min_dte=(b[k] for k in ("exchange","spot_symbol","spot_token","min_dte"))
        if (exchange not in ("NSE","BSE") or not isinstance(spot_symbol,str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9&._ -]{0,79}",spot_symbol)
                or not isinstance(spot_token,str) or not re.fullmatch(r"[0-9]{1,20}",spot_token)
                or type(min_dte) is not int or not 0<=min_dte<=365):
            raise Denied("invalid_instrument")
        if self.broker_key is None:raise Denied("broker_vault_unavailable")

        def selected(c,owner):
            return self._paper_route_selection(c,owner,mid,rev,role,override)

        if not shared.GROWW_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            with self.workspace(token) as (c,owner):
                ucc,envelope,issued,status,binding=selected(c,owner)
                now=self.groww_sessions.clock()
            try:
                credentials=self._bound_paper_credentials(owner,mid,ucc,envelope,issued)
                result=shared.groww_paper_probe_once(status.access,ucc,exchange,spot_symbol,spot_token,now,min_dte,
                    credential_reader=credentials)
            except NeoError as exc:
                if str(exc)=="rate_limited":raise Denied("rate_limited") from None
                raise Denied("paper_feed_broker_unavailable") from None
            except ValueError:raise Denied("paper_feed_sample_invalid") from None
            with self.workspace(token) as (c,after):
                if after!=owner:raise Denied("stale_or_missing")
                current=selected(c,after)
                if current[:3]!=(ucc,envelope,issued) or current[4]!=binding:raise Denied("stale_or_missing")
            return {**result,"data_account_id":str(mid),"routing_revision":rev,"route_binding":binding,
                "sample_requested_at":now.isoformat(),"paper_ready":False,"execution_eligible":False,"live_orders_enabled":False}
        finally:shared.GROWW_FETCH_LOCK.release()
