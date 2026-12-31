"""Owner-scoped groww workspace operations."""
from . import shared
from .shared import (
    Denied,
    decrypt_profile,
    NeoError,
    portfolio_totals,
    q,
    uid,
    revision,
)


class GrowwMixin:

    def _lab_research_groww_binding(self,token,account):
        """Existing owner-scoped credential/session, never a fallback or login."""
        with self.workspace(token) as (c,owner):
            row=q(c,"""SELECT a.canonical_account_id,v.envelope,v.groww_session
                FROM gb_private.broker_accounts a LEFT JOIN gb_private.broker_credentials v
                ON a.owner_id=v.owner_id AND a.account_id=v.account_id
                WHERE a.owner_id=:u AND a.account_id=:i AND a.provider='groww'""",u=owner,i=account).mappings().first()
            if row is None:raise Denied("not_found")
            if self.broker_key is None or row["envelope"] is None or row["groww_session"] is None:
                raise Denied("connect_saved_broker_first")
            envelope=bytes(row["envelope"]);issued=bytes(row["groww_session"])
            status=self.groww_sessions.read(owner,account,envelope,issued)
            if status is None:raise Denied("connect_saved_broker_first")
            return owner,row["canonical_account_id"],envelope,issued,status

    def _lab_historical_read(self,token,account_id,read):
        """Bounded private read; check authorization and exact session again after I/O."""
        import requests
        from groww_sdk_probe import verify_account
        account=uid(account_id)
        if not shared.GROWW_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            owner,ucc,envelope,issued,status=self._lab_research_groww_binding(token,account)
            now=self.groww_sessions.clock()
            with requests.Session() as session:
                session.trust_env=False
                access=verify_account(session,status.access,ucc)
                result=read(session,access,now)
            if self._lab_research_groww_binding(token,account)[:4]!=(owner,ucc,envelope,issued):raise Denied("stale_or_missing")
            return dict(result,account_id=str(account),acquired_at=self.groww_sessions.clock().isoformat(),live=False,execution_eligible=False)
        except NeoError as exc:raise Denied("groww_"+str(exc)) from None
        finally:shared.GROWW_FETCH_LOCK.release()

    def _lab_archived_read(self,token,read):
        from gb_backend.ai.market_workbench import seal
        from datetime import datetime,timezone
        with self.workspace(token) as (c,owner):pass
        if self.market_reader is None:raise Denied("market_service_unavailable")
        result=read(self.market_reader)
        with self.workspace(token) as (c,after):
            if after!=owner:raise Denied("stale_or_missing")
        return seal(dict(result,account_id=None,archive_source=True,acquired_at=None,
                         central_read_at=datetime.now(timezone.utc).isoformat()))

    def lab_historical_expiries(self,token,body):
        # Explicit null account means the selected shared central archive,
        # never an automatic fallback after an authorized broker failure.
        from gb_backend.ai.market_workbench import seal
        scope=dict(year=body['year'],month=body['month'])
        if body['account_id'] is None:
            from gb_backend.database.derivative_reader import lab_expiries
            return self._lab_archived_read(token,lambda p:dict(lab_expiries(p,body['underlying'],body['year'],body['month']),**scope))
        from gb_backend.brokers.groww.groww_historical_research import expiry_list,IST
        return seal(self._lab_historical_read(token,body['account_id'],lambda s,t,n:dict(underlying=body['underlying'],
            expiries=expiry_list(s,t,body['underlying'],body['year'],body['month'],n.astimezone(IST).date()),source='groww_historical_expiries',**scope)))

    def lab_historical_contracts(self,token,body):
        from gb_backend.ai.market_workbench import seal
        scope=dict(prefix=body['prefix'],after=body['after'])
        if body['account_id'] is None:
            from gb_backend.database.derivative_reader import lab_contracts
            return self._lab_archived_read(token,lambda p:dict(lab_contracts(p,body['underlying'],body['expiry'],body['prefix'],body['after']),**scope))
        from gb_backend.brokers.groww.groww_historical_research import expiry_list,contract_list,IST
        from datetime import date
        from gb_backend.ai.market_workbench import iso_day
        expiry=date.fromisoformat(iso_day(body['expiry']));prefix=body['prefix'];after=body['after']
        if not isinstance(prefix,str) or len(prefix)>20 or any(c not in '0123456789.' for c in prefix) or type(after) is not int or not 0<=after<=10000:
            raise ValueError('invalid contract page')
        def read(s,t,n):
            if body['expiry'] not in expiry_list(s,t,body['underlying'],expiry.year,expiry.month,n.astimezone(IST).date()):raise ValueError('unlisted expiry')
            rows=[r for r in contract_list(s,t,body['underlying'],body['expiry']) if r['strike'].startswith(prefix)]
            return dict(underlying=body['underlying'],expiry=body['expiry'],contracts=rows[after:after+100],next=after+100 if len(rows)>after+100 else None,
                        source='groww_historical_contracts',lot_tick_verified=False,**scope)
        return seal(self._lab_historical_read(token,body['account_id'],read))

    def lab_historical_options(self,token,body):
        from gb_backend.brokers.groww.groww_historical_research import completed_session
        from gb_backend.ai.derivative_research import historical_research,HistoricalReportTooLarge
        from gb_backend.ai.market_workbench import seal,decimal
        a=body['assumptions']
        if not isinstance(a,dict) or set(a)!={'iv_pct','rate_pct'}:raise ValueError('explicit model assumptions required')
        decimal(a['iv_pct'],'.01',500);decimal(a['rate_pct'],-10,30)
        def report(bundle):
            try:return historical_research(bundle,a)
            except HistoricalReportTooLarge:raise Denied('historical_report_size_limit') from None
        if body['account_id'] is None:
            from gb_backend.database.derivative_reader import lab_session
            return self._lab_archived_read(token,lambda p:dict(report=report(
                lab_session(p,body['underlying'],body['expiry'],body['contracts'],body['day']))))
        def read(s,t,n):
            result=completed_session(s,t,body['underlying'],body['expiry'],body['contracts'],body['day'],n)
            return dict(report=report(result))
        result=self._lab_historical_read(token,body['account_id'],read)
        return seal(result)

    def lab_option_archive_snapshot(self,token,body):
        """Exact central archive preview or privately persist the preview hash.
        Never reads a broker account, client-authored market rows, or live feed.
        """
        import re,uuid
        from gb_backend.database.derivative_reader import lab_session
        from gb_backend.ai.option_archive_snapshot import prepare
        from gb_backend.ai.research_evidence import canonical
        expected=body["expected_sha256"]
        if expected is not None and (not isinstance(expected,str) or not re.fullmatch("[0-9a-f]{64}",expected)):
            raise ValueError("invalid archive snapshot digest")
        with self.workspace(token) as (c,owner):pass
        if self.market_reader is None:raise Denied("market_service_unavailable")
        report=prepare(lab_session(self.market_reader,body["underlying"],body["expiry"],body["contracts"],body["day"],include_source_evidence=True))
        raw,digest=canonical(report)
        with self.workspace(token) as (c,after):
            if after!=owner:raise Denied("stale_or_missing")
            if expected is None:return dict(report=report,evidence_sha256=digest,live=False,execution_eligible=False)
            if expected!=digest:raise Denied("research_changed_refresh")
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:u,573418701))",u=str(owner))
            existing=q(c,"SELECT report_id,created_at FROM gb_private.research_library WHERE owner_id=:u AND digest=:d",u=owner,d=digest).mappings().first()
            if existing is None:
                if q(c,"SELECT count(*) FROM gb_private.research_library WHERE owner_id=:u",u=owner).scalar_one()>=100:
                    raise Denied("research_library_full")
                existing=q(c,"""INSERT INTO gb_private.research_library(owner_id,report_id,digest,report)
                    VALUES(:u,:i,:d,:r) RETURNING report_id,created_at""",u=owner,i=uuid.uuid4(),d=digest,r=raw).mappings().one()
        return dict(report_id=str(existing["report_id"]),evidence_sha256=digest,created_at=existing["created_at"].isoformat(),
                    live=False,execution_eligible=False)

    def lab_option_depth(self,token,body):
        """Explicit owner-authorized research quote, never a live execution preflight."""
        from decimal import Decimal,InvalidOperation
        from gb_backend.ai.lab_analytics import INDEXES,catalog_groups,depth_impact
        from groww_chart_transport import read_execution_depth
        from groww_instruments import download,parse
        import requests
        account=uid(body["account_id"]);underlying=body["underlying"]
        expiry,side,strike,exchange_token=body["expiry"],body["option_type"],body["strike"],body["exchange_token"]
        quantity=body["quantity"];direction=body["side"]
        if underlying not in INDEXES or side not in ("CE","PE") or direction not in ("BUY","SELL") or type(quantity) is not int or not 1<=quantity<=1000000:
            raise ValueError("invalid research depth request")
        if not isinstance(strike,(str,int,float)) or isinstance(strike,bool) or not isinstance(exchange_token,str) or not exchange_token.isascii() or not exchange_token.isdigit() or len(exchange_token)>20:
            raise ValueError("invalid research contract")
        from gb_backend.ai.lab_analytics import number
        number(strike,.01,10000000)
        try:strike=Decimal(str(strike))
        except InvalidOperation:raise ValueError("invalid research strike") from None
        from datetime import date
        if not isinstance(expiry,str) or date.fromisoformat(expiry).isoformat()!=expiry:raise ValueError("invalid expiry")
        def binding():return self._lab_research_groww_binding(token,account)
        if not shared.GROWW_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            owner,ucc,envelope,issued,status=binding()
            with requests.Session() as session:
                session.trust_env=False
                catalog,_=parse(download(session))
            now=self.groww_sessions.clock();rows=catalog_groups(underlying,catalog,now).get(expiry,[])
            exact=[r for r in rows if r["option_type"]==side and r["exchange_token"]==exchange_token and Decimal(r["strike"])==strike]
            if len(exact)!=1:raise Denied("research_contract_mapping_unavailable")
            contract=dict(exact[0],exchange=INDEXES[underlying][0],segment="FNO")
            depth=read_execution_depth(status.access,ucc,contract,clock=self.groww_sessions.clock)
            if binding()[:4]!=(owner,ucc,envelope,issued):raise Denied("stale_or_missing")
            result=depth_impact(depth,contract,direction,quantity,self.groww_sessions.clock())
            return dict(result,underlying=underlying,expiry=expiry,strike=contract["strike"],option_type=side,account_id=str(account))
        except NeoError as exc:raise Denied("groww_"+str(exc)) from None
        finally:shared.GROWW_FETCH_LOCK.release()

    def read_bound_groww_order_execution(self,owner,account_id,expected):
        """Trusted host-only read for the independently chosen execution account.

        Caller must obtain expected from an immutable broker-order binding,
        not a historical Paper order or a browser request. Ordinary logout
        is not a worker revocation. Never refresh or substitute a credential.
        """
        from uuid import UUID
        from groww_readonly import read_order_execution
        import requests
        if not isinstance(owner,UUID) or not isinstance(account_id,UUID):
            raise ValueError("trusted execution account required")
        if self.broker_key is None:raise Denied("broker_vault_unavailable")
        if not shared.GROWW_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        def binding():
            with self.paper_worker_workspace(owner) as c:
                row=q(c,"""SELECT a.canonical_account_id,v.envelope,v.groww_session
                    FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
                    ON a.owner_id=v.owner_id AND a.account_id=v.account_id
                    WHERE a.owner_id=:u AND a.account_id=:i AND a.provider='groww'""",
                    u=owner,i=account_id).mappings().first()
                if row is None or row["groww_session"] is None:
                    raise Denied("connect_saved_broker_first")
                envelope=bytes(row["envelope"]);issued=bytes(row["groww_session"])
                status=self.groww_sessions.read(owner,account_id,envelope,issued)
                if status is None:raise Denied("connect_saved_broker_first")
                return row["canonical_account_id"],envelope,issued,status
        try:
            ucc,envelope,issued,status=binding()
            with requests.Session() as session:
                session.trust_env=False
                # The trusted journal may retain a reference before the broker
                # returns its ID. Resolve that reference read-only, never resend.
                if "order_id" not in expected:
                    from groww_readonly import recover_order_execution
                    evidence=recover_order_execution(session,status.access,ucc,expected)
                else:
                    evidence=read_order_execution(session,status.access,ucc,expected)
            after=binding()
            if after[:3]!=(ucc,envelope,issued):
                raise Denied("stale_or_missing")
            return {**evidence,"account_id":str(account_id)}
        except NeoError as exc:
            raise Denied("groww_"+str(exc)) from None
        finally:
            shared.GROWW_FETCH_LOCK.release()

    def read_saved_execution_preflight(self,owner,run_id,candidate):
        """Trusted host: exact saved execution account, never data-account fallback."""
        from uuid import UUID
        from gb_backend.execution.pg_order_lifecycle import _live_run,_run_contract,live_account_risk_scope
        from groww_quotes import read_option_execution_preflight,read_intraday_account_risk,attach_execution_depth
        from gb_backend.execution.execution_safety import LIVE_RISK_FIELDS,evaluate_account_risk
        from groww_instruments import download,parse
        import requests
        if not isinstance(owner,UUID) or not isinstance(run_id,UUID):
            raise ValueError("trusted run required")
        if self.broker_key is None:raise Denied("broker_vault_unavailable")
        if not isinstance(candidate,dict):raise ValueError("candidate required")
        if not shared.GROWW_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        def binding():
            with self.paper_worker_workspace(owner) as c:
                run=_live_run(c,owner,run_id)
                account=run["execution_account_id"]
                row=q(c,"""SELECT a.canonical_account_id,v.envelope,v.groww_session
                    FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
                    ON a.owner_id=v.owner_id AND a.account_id=v.account_id
                    WHERE a.owner_id=:u AND a.account_id=:i AND a.provider='groww'""",
                    u=owner,i=account).mappings().first()
                if row is None or row["groww_session"] is None:raise Denied("connect_saved_broker_first")
                envelope=bytes(row["envelope"]);issued=bytes(row["groww_session"])
                status=self.groww_sessions.read(owner,account,envelope,issued)
                if status is None:raise Denied("connect_saved_broker_first")
                return account,run["instrument"],run["snapshot"]["session_day"],row["canonical_account_id"],envelope,issued,status
        try:
            account,instrument,day,ucc,envelope,issued,status=binding()
            contract=candidate["contract"];qty=candidate["quantity"];side=candidate["side"]
            risk_enabled=(getattr(self,"live_account_risk_check",False) is True or
                getattr(self,"live_execution_enabled",False) is True)
            risk_scope=None
            if risk_enabled:
                with self.paper_worker_workspace(owner) as c:
                    risk_scope=live_account_risk_scope(c,owner,account,run_id,day)
                if any(risk_scope["policy"][k] is None for k in LIVE_RISK_FIELDS):
                    raise Denied("account_risk_limits_unconfigured")
            with requests.Session() as session:
                session.trust_env=False
                catalog,_=parse(download(session))
                exact=_run_contract(instrument,dict(exchange=contract["exchange"],segment="FNO",
                    symbol=contract["trading_symbol"],session_day=day,quantity=qty,
                    limit_price=contract["tick_size"]),catalog)
                if exact!={k:v for k,v in contract.items() if k!="data_provider"}:
                    raise Denied("execution_contract_mapping_changed")
                risk=read_intraday_account_risk(session,status.access,ucc,risk_scope["observations"],
                    catalog,clock=self.groww_sessions.clock) if risk_scope is not None else None
                report=read_option_execution_preflight(session,status.access,ucc,exact,side,qty,
                    clock=self.groww_sessions.clock)
                if getattr(self,"live_depth_check",False) is True or getattr(self,"live_execution_enabled",False) is True:
                    from groww_chart_transport import read_execution_depth
                    depth=read_execution_depth(status.access,ucc,exact,clock=self.groww_sessions.clock)
                    report=attach_execution_depth(report,depth,exact,side,qty,self.groww_sessions.clock())
                if risk is not None:
                    decision=evaluate_account_risk(risk_scope["policy"],risk["basis"],risk["marks"],candidate,report)
                    if not 0<=(self.groww_sessions.clock()-risk["started_at"]).total_seconds()<=5:
                        raise Denied("account_risk_evidence_stale")
                    report["account_risk"]=dict(decision,digest=risk_scope["digest"],
                        started_at=risk["started_at"].isoformat(),observed_at=risk["observed_at"].isoformat())
            if risk_scope is not None:
                with self.paper_worker_workspace(owner) as c:
                    if live_account_risk_scope(c,owner,account,run_id,day)["digest"]!=risk_scope["digest"]:
                        raise Denied("account_risk_evidence_changed")
            if binding()[:6]!=(account,instrument,day,ucc,envelope,issued):
                raise Denied("stale_or_missing")
            from hashlib import sha256
            return dict(report,account_id=str(account),contract=exact,side=side,quantity=qty,
                credential_binding=sha256(envelope+issued).hexdigest())
        except NeoError as exc:
            raise Denied("groww_"+str(exc)) from None
        finally:shared.GROWW_FETCH_LOCK.release()

    def certified_live_account_risk(self,owner,account,run_id,candidate,report):
        """Validate the actual account-risk proof; provider certification is separate."""
        from datetime import datetime
        from gb_backend.execution.pg_order_lifecycle import live_account_risk_scope
        from groww_paper_candles import IST
        risk=report.get("account_risk")
        if (not isinstance(risk,dict) or risk.get("blockers")!=[] or
                report.get("account_id")!=str(account) or report.get("side")!=candidate["side"]
                or report.get("quantity")!=candidate["quantity"]):return False
        try:
            now=self.groww_sessions.clock()
            started=datetime.fromisoformat(risk["started_at"])
            if started.utcoffset() is None or not 0<=(now-started).total_seconds()<=5:return False
            with self.paper_worker_workspace(owner) as c:
                scope=live_account_risk_scope(c,owner,account,run_id,now.astimezone(IST).date().isoformat())
            return scope["digest"]==risk["digest"]
        except (Denied,ValueError,TypeError,KeyError):return False


    def bind_groww_order_observation(self,owner,account_id,binding_id,expected):
        """Trusted host-only registration of an already identified broker order."""
        from gb_backend.execution.pg_order_lifecycle import bind_observed_order
        with self.paper_worker_workspace(owner) as c:
            return bind_observed_order(c,owner,account_id,binding_id,expected)

    def observe_groww_order(self,owner,binding_id):
        """Read persisted immutable terms, observe actual fills, then append.
        Do not hold database transactions during provider I/O.
        """
        from gb_backend.execution.pg_order_lifecycle import read_observed_order,record_observed_order
        with self.paper_worker_workspace(owner) as c:
            bound=read_observed_order(c,owner,binding_id)
        account=bound["account_id"]
        evidence=self.read_bound_groww_order_execution(owner,account,bound["terms"])
        with self.paper_worker_workspace(owner) as c:
            saved=record_observed_order(c,owner,binding_id,account,evidence)
        return {"binding_id":str(binding_id),"version":saved["version"],
                "observation":saved["observation"],"live_orders_enabled":False}

    def recover_groww_order_observation(self,owner,account_id,binding_id,expected):
        """Trusted host-only recovery of an original retained reference.

        No browser input, no new order, no assumption that a missing order
        is safe to retry. Persist recovered identity and evidence atomically.
        """
        from gb_backend.execution.pg_order_lifecycle import bind_observed_order,record_observed_order
        from groww_readonly import execution_binding
        if not isinstance(expected,dict) or "order_id" in expected:
            raise ValueError("original reference terms required")
        evidence=self.read_bound_groww_order_execution(owner,account_id,expected)
        terms=execution_binding(evidence["order_binding"])
        if execution_binding(dict(expected,order_id=terms["order_id"]))!=terms:
            raise ValueError("recovered order terms changed")
        with self.paper_worker_workspace(owner) as c:
            bind_observed_order(c,owner,account_id,binding_id,terms)
            saved=record_observed_order(c,owner,binding_id,account_id,evidence)
        return {"binding_id":str(binding_id),"version":saved["version"],
                "observation":saved["observation"],"live_orders_enabled":False}

    def recover_groww_run_attempt(self,owner,attempt_id):
        """Only persisted run terms can identify the lost order response."""
        from gb_backend.execution.pg_order_lifecycle import read_live_attempt
        with self.paper_worker_workspace(owner) as c:
            attempt=read_live_attempt(c,owner,attempt_id)
        return self.recover_groww_order_observation(owner,attempt["account_id"],attempt_id,attempt["terms"])

    def reconcile_saved_live_attempt(self,owner,run_id,attempt_id):
        """Server-owned exact pending reference lookup, independent of app login."""
        from gb_backend.execution.pg_order_lifecycle import read_live_attempt,read_live_run_state,read_observed_order
        with self.paper_worker_workspace(owner) as c:
            attempt=read_live_attempt(c,owner,attempt_id)
            if attempt["run_id"]!=run_id:raise Denied("not_found")
            state=read_live_run_state(c,owner,run_id)
            if str(attempt_id) not in state["pending_bindings"]:raise Denied("attempt_not_pending")
            try:read_observed_order(c,owner,attempt_id)
            except Denied:known=False
            else:known=True
        if known:self.observe_groww_order(owner,attempt_id)
        else:self.recover_groww_run_attempt(owner,attempt_id)
        with self.paper_worker_workspace(owner) as c:
            state=read_live_run_state(c,owner,run_id)
        return dict(run_id=str(run_id),attempt_id=str(attempt_id),state=state["state"],
                    pending_bindings=state["pending_bindings"],execution_mode="live",
                    source="live_run_broker_evidence",execution_eligible=False,live_orders_enabled=False)

    def reconcile_live_run_attempt(self,token,b):
        """Authenticated read-only broker reconciliation, never a resend.

        Browser chooses only a pending attempt already associated with the
        selected run. Account, order ID and original terms come from storage.
        One observation per request bounds the provider work.
        """
        from gb_backend.execution.pg_order_lifecycle import read_live_attempt
        run_id=uid(b["run_id"]);attempt_id=uid(b["attempt_id"])
        with self.workspace(token) as (c,owner):
            if read_live_attempt(c,owner,attempt_id)["run_id"]!=run_id:raise Denied("not_found")
        result=self.reconcile_saved_live_attempt(owner,run_id,attempt_id)
        with self.workspace(token) as (c,after):
            if after!=owner:raise Denied("stale_or_missing")
        return result

    def read_groww_leg_state(self,owner,account_id,entry_binding,exit_bindings):
        """Trusted host-only selected-order projection, never order authority."""
        from gb_backend.execution.pg_order_lifecycle import read_observed_leg_state
        with self.paper_worker_workspace(owner) as c:
            return read_observed_leg_state(c,owner,account_id,entry_binding,exit_bindings)

    def read_groww_basket_state(self,owner,account_id,legs):
        """Trusted host-only combined actual-fill position and chart evidence."""
        from gb_backend.execution.pg_order_lifecycle import read_observed_basket_state
        with self.paper_worker_workspace(owner) as c:
            return read_observed_basket_state(c,owner,account_id,legs)

    def groww_snapshot(self,token,b):
        mid=uid(b["id"])
        exchange=b.get("valuation_exchange")
        if "valuation_exchange" in b and exchange not in ("NSE","BSE"):raise ValueError("invalid valuation exchange")
        options={"valuation_exchange":exchange} if exchange else {}
        if self.broker_key is None:raise Denied("broker_vault_unavailable")
        def account(c,u):
            return q(c,"""SELECT a.canonical_account_id,v.envelope,v.groww_session
              FROM gb_private.broker_accounts a JOIN gb_private.broker_credentials v
              ON a.owner_id=v.owner_id AND a.account_id=v.account_id
              WHERE a.owner_id=:u AND a.account_id=:i AND a.provider='groww'""",
              u=u,i=mid).mappings().first()
        if not shared.GROWW_FETCH_LOCK.acquire(blocking=False):raise Denied("rate_limited")
        try:
            with self.workspace(token) as (c,owner):
                row=account(c,owner)
                if row is None:raise Denied("not_found")
                envelope=bytes(row["envelope"]);ucc=row["canonical_account_id"]
            try:profile=decrypt_profile(self.broker_key,owner,mid,"groww",envelope)
            except (ValueError,KeyError):raise Denied("broker_vault_unavailable") from None
            saved=profile.get("auto_connect") is True
            prior = row["groww_session"]
            def replace_session(c, value):
                changed = q(c, """UPDATE gb_private.broker_credentials SET groww_session=:v
                    WHERE owner_id=:u AND account_id=:i AND envelope=:e
                    AND groww_session IS NOT DISTINCT FROM CAST(:prior AS bytea)""",
                    v=value, u=owner, i=mid, e=envelope, prior=prior)
                if changed.rowcount != 1:
                    raise Denied("stale_or_missing")
                # Stop the old revision before releasing the credential row lock.
                self.chart_sessions.invalidate(owner=owner,account=mid)
            access=expiry=None
            try:
                if saved:
                    retained=self.groww_sessions.read(owner,mid,envelope,prior)
                    cached=retained.access if retained else None
                    report,access,expiry=shared.groww_saved_fetch_once(profile,ucc,cached,**options)
                else:report=shared.groww_fetch_once(profile["access_token"],ucc,**options)
            except (ValueError,KeyError):
                if prior is not None:
                    with self.workspace(token) as (c,_):replace_session(c,None)
                raise Denied("broker_vault_unavailable") from None
            except NeoError as exc:
                if prior is not None:
                    with self.workspace(token) as (c,_):replace_session(c,None)
                if str(exc)=="rate_limited":raise Denied("rate_limited") from None
                raise Denied("groww_"+str(exc)) from None
            # Never expose a result unless the original owner/session/credential remain valid.
            with self.workspace(token) as (c,after):
                row=account(c,after)
                if after!=owner or row is None or row["canonical_account_id"]!=ucc or bytes(row["envelope"])!=envelope:
                    raise Denied("stale_or_missing")
                if saved:
                    if (report.get("account_ucc_matched") is True and report.get("complete") is True
                            and not report.get("holdings_valuation",{}).get("broker_failure")):
                        if cached is None:
                            replace_session(c,self.groww_sessions.encode(owner,mid,envelope,access,expiry))
                        elif row["groww_session"] != prior:
                            raise Denied("stale_or_missing")
                    else:replace_session(c,None)
            report["account_id"]=str(mid)
            report["portfolio_totals"]=portfolio_totals(report)
            for item in report["reports"].values():
                if item["ok"] and isinstance(item["data"],list):
                    item["count"]=len(item["data"])
                    item["truncated"]=item["count"]>200
                    item["data"]=item["data"][:200]
            return report
        finally:shared.GROWW_FETCH_LOCK.release()
