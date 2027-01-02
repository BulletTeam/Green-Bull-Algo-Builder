"""Actual PG + isolated fake Kotak wire for recovery-only grant continuity.

No real broker credentials, network or order. The executor flags below are
only this disposable trusted test object, never an application/environment enable.
"""
import datetime as dt
from decimal import Decimal
from hashlib import sha256
from dataclasses import replace
from ipaddress import IPv4Address
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType,SimpleNamespace
from unittest.mock import Mock,patch
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from desk_auth import Denied
from gb_backend.brokers.common import native_execution as native
from gb_backend.brokers.kotak import kotak_egress, kotak_instruments
from gb_backend.database import reference_plans,reference_store
from gb_backend.execution import kotak_runtime
from gb_backend.execution.kotak_recovery_grant import mapping_fingerprint,read_recovery_grant,close_recovery_grant
from gb_backend.execution.kotak_recovery_policy import exact_recovery_candidate,pin_reviewed_horizon
from gb_backend.execution import kotak_recovery_policy
from gb_backend.execution.live_reconciliation import reserve_next_saved_live_action
from gb_backend.execution.kotak_readiness import review_flat_limit_candidate,BOOKS
from gb_backend.execution.live_dispatch import (claim_dispatch,claim_cancel,dispatch_state,
    record_dispatch_outcome,record_cancel_outcome,read_cancel_state)
from gb_backend.execution.pg_order_lifecycle import (register_live_observation_run,_run_provider_contract,
    stage_live_order_attempt,read_live_run_state,live_account_risk_scope,bind_observed_order,
    record_observed_order,request_active_live_stop,retire_unsubmitted_entry)
from gb_backend.security.broker_vault import encrypt_token
from gb_backend.workspace.kotak import submit_claimed_kotak_order,cancel_claimed_kotak_order
from routing_preferences import public
from kotak_readonly import NeoError


def _denied(fn,code):
    try:fn()
    except Denied as exc:assert str(exc)==code,(str(exc),code)
    else:raise AssertionError("unexpected recovery acceptance: "+code)

 
def _native_denied(fn,code):
    try:fn()
    except NeoError as exc:assert str(exc)==code,(str(exc),code)
    else:raise AssertionError("unexpected native acceptance: "+code)


def exercise_kotak_recovery_runtime(pools):
    w=pools["workspace"]
    owner,data,account,run,strategy,entry,leg=(uuid4() for _ in range(7))
    day="2026-12-16"
    expiry="2026-12-24"
    now=[dt.datetime(2026,12,16,4,30,tzinfo=dt.timezone.utc)]  # fixture 10:00 IST
    clock=lambda:now[0]
    IST=kotak_runtime.IST
    initial=now[0];until=initial+dt.timedelta(minutes=15)
    cutoff=dt.datetime(2026,12,16,10,15,tzinfo=dt.timezone.utc)  # 15:45 IST
    consumer,ucc="CIRECOVERYTOKEN","CIRECOVERYUCC"
    key=b"\x93"*32
    envelope=encrypt_token(key,owner,account,"kotak",consumer)
    with pools["identity"].transaction() as c:
        c.execute(text("""INSERT INTO gb_identity.users
          (uid,username,password_hash,password_salt,password_iterations,role)
          VALUES(:u,'ci_kotak_runtime_exit',:h,:s,600000,'trader')"""),dict(u=owner,h=bytes(32),s=bytes(32)))
    with pools["account"].transaction() as c:
        for aid,provider,label in ((data,"groww","CIRECOVERYDATA"),(account,"kotak",ucc)):
            c.execute(text("""INSERT INTO gb_private.broker_accounts(owner_id,account_id,provider,canonical_account_id,assigned_by,assigned_at)
              VALUES(:u,:a,:p,:n,:u,clock_timestamp())"""),dict(u=owner,a=aid,p=provider,n=label))
    # Reviewed calendar ingestion runs only in the disposable test database.
    # This synthetic exact provenance is NOT a real exchange certification.
    url="https://www.nseindia.com/market-data/holiday-calendar"
    calendar_row=reference_plans.session_row("NSE_FNO",day,"open",url,[("09:15","15:45",url)])
    calendar_row["source_review"]=dict(fetched_at="2026-12-15T05:00:00+00:00",valid_from=day,valid_through=day)
    plan=dict(version=1,kind="calendar",source="official_exchange_circular",scope=dict(first=day,last=day),observations=[calendar_row])
    assert reference_store.apply_reference(pools["ingest"],plan,reference_plans.report(plan)["sha256"])["state"]=="imported"
    symbol="NIFTYCIRECOVERYCE";native_symbol="CIRECOVERYCE"
    catalog={
        "NSE-NIFTY":dict(exchange="NSE",segment="CASH",exchange_token="1",trading_symbol="NIFTY",
                         groww_symbol="NSE-NIFTY",instrument_type="INDEX"),
        "NSE-"+symbol:dict(exchange="NSE",segment="FNO",exchange_token="2",trading_symbol=symbol,
            groww_symbol="NSE-"+symbol,instrument_type="CE",underlying_symbol_raw="NIFTY",
            underlying_exchange_token_raw="1",expiry_date_raw=expiry,strike_price_raw="25000",
            lot_size_raw="50",tick_size_raw="0.05")
    }
    entry_cap=dict(reference="GB0123456789ABCDEF10",symbol=symbol,exchange="NSE",segment="FNO",
        product="MIS",side="buy",quantity=150,limit_price="100.1",session_day=day)
    canonical=_run_provider_contract("N50",entry_cap,catalog,provider="kotak",certified_kotak=True)
    master_rows={"321":dict(segment="nse_fo",instrument_type="OPTIDX",underlying_raw="NIFTY",
        option_type="CE",expiry_epoch_raw=str(int(dt.datetime.combine(dt.date.fromisoformat(expiry),dt.time(),tzinfo=dt.timezone.utc).timestamp())),
        strike_paise_raw="2500000",lot_raw="50",freeze_raw="500",tick_raw="5",precision_raw="2",
        token="321",trading_symbol=native_symbol)}
    master_source=dict(segment="nse_fo",master_day=day,same_day=True,rows=1,
        sha256=sha256(json.dumps(master_rows,sort_keys=True).encode()).hexdigest())
    with patch.object(kotak_instruments,"fetch",return_value=(master_rows,master_source)):
        mappings=kotak_instruments.read_strategy_contract_mappings(Mock(),"https://cis.kotaksecurities.com",
            consumer,[canonical],today=dt.date.fromisoformat(day))
    mapping=mappings[("NSE",symbol)]
    route=dict(public(dict(data_mode="own",data_account_id=data,backup_account_id=None,
        execution_account_id=account,revision=1)),source_role="primary",scope="saved_default",
        providers={"data_account_id":"groww","execution_account_id":"kotak"})
    with w.workspace(owner) as c:
        c.execute(text("""INSERT INTO gb_private.broker_credentials(owner_id,account_id,envelope)
            VALUES(:u,:a,:e)"""),dict(u=owner,a=account,e=envelope))
        c.execute(text("""INSERT INTO gb_private.execution_safety(owner_id,account_id,max_quantity,max_gross,
            max_account_gross,max_daily_loss,daily_cost_reserve,max_spread_bps)
            VALUES(:u,:a,150,30000,100000,10000,100,100)"""),dict(u=owner,a=account))
        register_live_observation_run(c,owner,run,strategy_id=strategy,strategy_revision="a"*64,
            dataset_digest="b"*64,instrument="N50",name="CI recovery runtime",
            route=route,session_day=day,active=True,
            verify_active_execution=lambda conn,actor,aid,provider:conn is c and (actor,aid,provider)==(owner,account,"kotak"))

    with TemporaryDirectory() as directory:
        root=Path(directory);build="b"*40
        original=dict(owner_id=str(owner),account_id=str(account),strategy_id=str(strategy),strategy_revision="a"*64,
            registered_ip="8.8.8.8",approval_source="operator_verified_broker_allowlist",
            broker_whitelist_verified=True,operator_approved=True,approved_at=initial.isoformat(),expires_at=until.isoformat(),
            position_lifecycle=dict(source="operator_verified_same_release",build_revision=build,
                verified_at=initial.isoformat(),proofs=sorted(kotak_runtime.RELEASE_PROOFS)),
            orders=[{"option":{k:canonical[k] for k in kotak_runtime.OPTION_FIELDS},"terms":entry_cap}])
        raw=json.dumps(original).encode()
        approval_file=root/kotak_runtime.FILENAME
        approval_file.write_bytes(raw);approval_file.chmod(0o600)
        grant_doc=dict(grant_id=str(uuid4()),owner_id=str(owner),account_id=str(account),strategy_id=str(strategy),
            strategy_revision="a"*64,build_revision=build,entry_hash=sha256(raw).hexdigest(),
            mapping_hash=mapping_fingerprint(mappings),issued_at=initial.isoformat(),entry_until=until.isoformat(),
            recover_until=cutoff.isoformat(),source="operator_verified_exit_cancel_only",
            broker_session=dict(source="operator_verified_same_account_session",cutoff=cutoff.isoformat(),
                verified_at=initial.isoformat(),evidence_sha256="c"*64))
        grant_file=root/"kotak-recovery-grant.json"
        grant_file.write_text(json.dumps(grant_doc));grant_file.chmod(0o600)
        auth=SimpleNamespace(paper_worker_workspace=w.workspace,broker_key=key,market_reader=pools["reader"],
            live_execution_enabled=True,kotak_live_execution_enabled=True,kotak_execution_certified=True,
            paper_warmup=lambda *a:None)
        all_sessions=[]
        broker_orders=[];broker_trades=[];posts=[];gets=[]
        def date_fields(stamp):
            local=stamp.astimezone(IST)
            return local.strftime("%d-%b-%Y"),local.strftime("%H:%M:%S")
        def order_book():
            return dict(stat="Ok",stCode=200,data=[dict(row) for row in broker_orders]) if broker_orders else dict(stat="Not_Ok",stCode=5203)
        def trade_book():
            return dict(stat="Ok",stCode=200,data=[dict(row) for row in broker_trades]) if broker_trades else dict(stat="Not_Ok",stCode=5203)
        def positions_book():
            buys=sum(row["fldQty"] for row in broker_trades if row["trnsTp"]=="B")
            sells=sum(row["fldQty"] for row in broker_trades if row["trnsTp"]=="S")
            return dict(stat="Ok",stCode=200,data=[dict(trdSym=native_symbol,exSeg="nse_fo",prod="MIS",
                flBuyQty=str(buys),flSellQty=str(sells),cfBuyQty="0",cfSellQty="0")]) if buys or sells else dict(stat="Not_Ok",stCode=5203)
        def fill(oid,status,qty):
            row=next(r for r in broker_orders if r["nOrdNo"]==oid)
            prior=row["fldQty"];row["fldQty"]=qty;row["ordSt"]=status
            if qty>prior:
                d,t=date_fields(clock());n=len(broker_trades)+1
                broker_trades.append(dict(nOrdNo=oid,GuiOrdId=row["GuiOrdId"],exSeg="nse_fo",prod="MIS",
                    prcTp="L",trnsTp=row["trnsTp"],trdSym=native_symbol,tok="",rptTp="fill",
                    flId="RF"+str(n),exOrdId="RE"+str(n),fldQty=qty-prior,avgPrc=row["prc"],flDt=d,flTm=t))
        def wire(client,method,url,headers,**kwargs):
            assert client in all_sessions
            if method=="GET":
                gets.append(url)
                if url==kotak_egress.CLIENT_IP_URL:
                    return dict(data=[dict(ip="8.8.8.8",time=clock().astimezone(IST).strftime("%Y-%m-%d %H:%M:%S"))],status="success",stCode=1000)
                if url.endswith("/quick/user/orders"):return order_book()
                if url.endswith("/quick/user/trades"):return trade_book()
                if url.endswith("/quick/user/positions"):return positions_book()
                return [dict(exchange="nse_fo",exchange_token="321",display_symbol=native_symbol,
                    lstup_time=str(int(clock().timestamp())),depth={"buy":[dict(price="100",quantity="500")],
                                                        "sell":[dict(price="100.05",quantity="500")]})]
            assert method=="POST"
            if url.endswith("/quick/user/check-margin"):
                return dict(stat="Ok",stCode=200,rmsVldtd="OK",reqdMrgn="20",avlMrgn="100000",insufFund="0")
            payload=json.loads(kwargs["data"]["jData"])
            if url.endswith("/quick/order/rule/ms/place"):
                oid="RUNTIMEORDER"+str(len(broker_orders)+1);d,t=date_fields(clock())
                assert payload["ts"]==native_symbol
                posts.append(("place",payload["ig"],payload["tt"],int(payload["qt"])))
                broker_orders.append(dict(nOrdNo=oid,GuiOrdId=payload["ig"],trdSym=native_symbol,exSeg="nse_fo",
                    prod="MIS",tok="321",ordSt="open",ordDtTm=d+" "+t,trnsTp=payload["tt"],
                    vldt="DAY",prcTp="L",prc=payload["pr"],qty=int(payload["qt"]),fldQty=0))
                return dict(stat="Ok",nOrdNo=oid)
            assert url.endswith("/quick/order/cancel")
            posts.append(("cancel",payload["on"]))
            # ACK deliberately leaves actual order open until a later readback.
            return dict(stat="Ok",nOrdNo=payload["on"])
        def new_runtime():
            session=Mock(trust_env=False,proxies={})
            session.request.side_effect=AssertionError("NO REAL BROKER HTTP")
            all_sessions.append(session)
            lease=kotak_egress.ExecutorSession("https://cis.kotaksecurities.com",
                MappingProxyType({"Auth":"FIXTUREAUTH","Sid":"FIXTURESID"}),session,
                IPv4Address("8.8.8.8"),clock().astimezone(IST).date(),
                sha256(consumer.encode("ascii")).digest(),sha256(ucc.encode("ascii")).digest())
            rt=kotak_runtime.KotakExecutorRuntime(auth,root,clock=clock,session_factory=lambda:session)
            rt.configure_recovery_authority(build);rt.require_position_release_proof(build)
            with patch("broker_vault.decrypt_profile",return_value=dict(access_token=consumer,mobile="fixture",totp_secret="fixture",mpin="fixture",auto_connect=True)), \
                 patch("gb_backend.brokers.groww.groww_auth.totp_code",return_value="111111"), \
                 patch.object(kotak_egress,"open_executor_session",return_value=lease), \
                 patch.object(kotak_instruments,"fetch",return_value=(master_rows,master_source)):
                rt.prime()
            rt.require_position_release_proof(build,primed=True)
            for name,method in (("certified_kotak_executor_context","context"),("read_approved_kotak_strategy_terms","approved_terms"),
                ("read_certified_kotak_exit_catalog","canonical_exit_catalog"),("certify_kotak_live_attempt","certify"),
                ("pin_kotak_recovery_grant","pin_entry_grant"),("check_kotak_recovery_grant","check_bound_grant"),
                ("certified_kotak_recovery_context","recovery_context"),("read_kotak_recovery_terms","recovery_terms"),
                ("read_certified_kotak_recovery_exit_catalog","recovery_exit_catalog"),("permit_kotak_recovery_claim","permit_recovery_claim"),
                ("permit_kotak_recovery_cancel","permit_recovery_cancel"),("finish_kotak_verified_flat","finish_verified_flat")):
                setattr(auth,name,getattr(rt,method))
            return rt,session,lease
        rt,session,lease=new_runtime()
        template={"settings":{"general":{"sqoff":"15:15"}}}
        grant=read_recovery_grant(root,clock())
        with w.workspace(owner) as c:
            _denied(lambda:pin_reviewed_horizon(c,pools["reader"],owner,run,grant,template,[{"expiry":day},{"expiry":expiry}],clock()),"kotak_recovery_horizon_insufficient")
            _denied(lambda:pin_reviewed_horizon(c,pools["reader"],owner,run,grant,template,[{}],clock()),"kotak_recovery_contract_horizon_unavailable")
            _denied(lambda:pin_reviewed_horizon(c,pools["reader"],owner,run,replace(grant,broker_cutoff=None),template,[{"expiry":expiry}],clock()),"kotak_recovery_broker_cutoff_unverified")
            rt.pin_entry_grant(c,owner,run,template)
            assert rt.check_bound_grant(c,owner,run,entry_action=True)["entry_window_open"]
            current=kotak_recovery_policy._reviewed_span(pools["reader"],initial.astimezone(IST).date())
            with patch.object(kotak_recovery_policy,"_reviewed_span",return_value=dict(current,source_digest="e"*64)):
                _denied(lambda:rt.check_bound_grant(c,owner,run,entry_action=True),"kotak_entry_horizon_unavailable")
        grant_file.write_text(json.dumps(dict(grant_doc,broker_session=dict(grant_doc["broker_session"],evidence_sha256="e"*64))))
        _denied(lambda:rt.context(owner,account),"kotak_recovery_grant_scope_changed")
        grant_file.write_text(json.dumps(grant_doc))
        def report_for(terms,*,recovery,ignore=None):
            with w.workspace(owner) as c:
                basis=live_account_risk_scope(c,owner,account,run,day,ignore_attempt=ignore)
            with patch("gb_backend.execution.kotak_readiness.request",side_effect=wire), \
                 patch("gb_backend.brokers.kotak.kotak_preflight.request",side_effect=wire):
                report=review_flat_limit_candidate(session,lease.base,consumer,dict(lease.headers),
                    account_id=account,account_ucc=ucc,observations=basis["observations"],catalog=mappings,
                    terms=terms,policy=basis["policy"],verify_account=lambda cli,base,header,identity:cli is session and identity==ucc,
                    clock=clock,allow_position_risk=True,select_bounded_limit=not recovery,recovery_only=recovery)
            assert report["state"]=="review_passed"
            return dict(report,run_id=str(run),account_risk_digest=basis["digest"],account_risk_verified=True)
        def actual_terms(report,reference,side,quantity):
            price=format(Decimal(report["preflight"]["limit_price"]).normalize(),"f")
            return dict(entry_cap,reference=reference,side=side,quantity=quantity,limit_price=price)
        def synthetic_claim(c,attempt):
            # Native freshness tests use the fixed fixture clock. Real claim policy
            # is tested separately, actual immutable SQL claim row is read by the
            # full workspace/native final boundary; no production timestamp change.
            claim=uuid4()
            c.execute(text("""INSERT INTO gb_private.broker_dispatch_claims(owner_id,attempt_id,claim_id,claimed_at)
                VALUES(:u,:a,:claim,:at)"""),dict(u=owner,a=attempt,claim=claim,at=clock()))
            return claim
        def submit( attempt,terms,report,claim):
            with patch.object(native,"request",side_effect=wire),patch.object(kotak_egress,"request",side_effect=wire):
                ack=submit_claimed_kotak_order(auth,owner,run,attempt,account,terms,report,claim,
                    session=session,lease=lease,registered_ip="8.8.8.8",clock=clock)
            with w.workspace(owner) as c:record_dispatch_outcome(c,owner,attempt,claim,ack)
            return ack["order_id"]
        def observe(attempt,terms,oid):
            adapter=native.NativeExecution("kotak",session,ucc,kotak_base=lease.base,kotak_headers=dict(lease.headers),
                kotak_account_proof=lambda cli,*args:cli is session,clock=clock)
            with patch.object(native,"request",side_effect=wire):
                obs=adapter.recover(terms,native.native_contract("kotak",canonical,mapping),oid)
            with w.workspace(owner) as c:
                bind_observed_order(c,owner,account,attempt,obs["order_binding"],expected_provider="kotak")
                return record_observed_order(c,owner,attempt,account,dict(obs,account_id=str(account)))

        # The original entry approval contains NO exit price/order at all.
        entry_quote=rt.approved_terms(owner,account,run,dict(contract=canonical,side="buy",quantity=150))
        report=report_for(entry_quote,recovery=False)
        entry_terms=actual_terms(report,entry_cap["reference"],"buy",150)
        with w.workspace(owner) as c:
            stage_live_order_attempt(c,owner,run,entry,leg,0,entry_terms,catalog)
            claim=synthetic_claim(c,entry)
        oid=submit(entry,entry_terms,report,claim)
        fill(oid,"complete",150);observe(entry,entry_terms,oid)
        # Ordinary active strategy target exit BEFORE the stop latch/entry
        # expiry is risk-reducing through the same exact grant/claim/wire path.
        normal=uuid4()
        candidate=dict(leg_id=str(leg),contract=canonical,side="sell",quantity=50)
        _denied(lambda:rt.recovery_terms(owner,account,run,dict(candidate,quantity=200)),
                "kotak_recovery_not_confirmed_residual")
        normal_evidence=report_for(rt.recovery_terms(owner,account,run,candidate),recovery=True)
        normal_terms=actual_terms(normal_evidence,"GB0123456789ABCDEF19","sell",50)
        with w.workspace(owner) as c:
            state=read_live_run_state(c,owner,run)
            assert state["checkpoint_status"]=="running" and not state["stop_requested"]
            stage_live_order_attempt(c,owner,run,normal,leg,1,normal_terms,catalog,target_tag="T1",target_quantity=50)
            proof=rt.permit_recovery_claim(c,owner,run,normal,normal_evidence,clock())
            nested=c.begin_nested()
            try:claim_dispatch(c,owner,normal,uuid4(),clock(),recovery_proof=proof)
            finally:nested.rollback()
            normal_claim=synthetic_claim(c,normal)
        normal_oid=submit(normal,normal_terms,normal_evidence,normal_claim)
        fill(normal_oid,"complete",50);observe(normal,normal_terms,normal_oid)
        with w.workspace(owner) as c:
            state=read_live_run_state(c,owner,run)
            assert state["legs"][0]["remaining_quantity"]==100 and not state["stop_requested"]
        # A second entry is reserved before expiry but never dispatched.
        unsubmitted=uuid4()
        with w.workspace(owner) as c:
            stage_live_order_attempt(c,owner,run,unsubmitted,uuid4(),0,
                dict(entry_terms,reference="GB0123456789ABCDEF11"),catalog)
        now[0]=until
        _denied(lambda:rt.approved_terms(owner,account,run,dict(contract=canonical,side="buy",quantity=100)),
                "kotak_operator_approval_invalid")
        with w.workspace(owner) as c:
            _denied(lambda:rt.check_bound_grant(c,owner,run,entry_action=True),"kotak_entry_approval_expired")
            assert dispatch_state(c,owner,unsubmitted)["state"]=="not_claimed"
            request_active_live_stop(c,owner,run,clock(),reason="entry_approval_expired")
            retire_unsubmitted_entry(c,owner,unsubmitted,clock())
            c.execute(text("UPDATE gb_private.execution_safety SET emergency_latched=true WHERE owner_id=:u AND account_id=:a"),dict(u=owner,a=account))
        # Even a pre-existing immutable claim cannot acquire entry authority at expiry.
        common=dict(owner=owner,account=account,run_id=run,attempt_id=entry,claim_id=claim,action="submit",
            contract=native.native_contract("kotak",canonical,mapping),terms=entry_terms,evidence=report,
            egress=dict(configured_ip_matches=True,session_opened_by_this_executor=True),now=clock())
        _denied(lambda:rt.certify(**common),"kotak_operator_approval_invalid")
        assert len(posts)==2
        rt.close();w.dispose()
        rt,session,lease=new_runtime()  # actual durable existing grant, no renewed entry
        _denied(lambda:rt.context(owner,account),"kotak_operator_approval_invalid")
        assert rt.recovery_context(owner,account,run)["session"] is session
        _denied(lambda:rt.recovery_context(owner,uuid4(),run),"kotak_recovery_grant_scope_changed")
        old_mapping=rt._mapping
        rt._mapping={("NSE",symbol):dict(mapping,instrument_key="322")}
        _denied(lambda:rt.recovery_context(owner,account,run),"kotak_recovery_grant_scope_changed")
        rt._mapping=old_mapping
        with w.workspace(owner) as c:
            nested=c.begin_nested()
            try:
                close_recovery_grant(c,owner,run,clock(),reason="revoked")
                _denied(lambda:rt.check_bound_grant(c,owner,run,recovery_action=True),"kotak_recovery_grant_unavailable")
            finally:nested.rollback()
        def closing_candidate(qty):
            return dict(leg_id=str(leg),contract=canonical,side="sell",quantity=qty)
        _denied(lambda:rt.recovery_terms(owner,account,run,closing_candidate(150)),"kotak_recovery_not_confirmed_residual")
        _denied(lambda:rt.recovery_terms(owner,account,run,dict(closing_candidate(100),side="buy")),"kotak_recovery_not_confirmed_residual")
        def reserve_exit(qty,index,ref):
            candidate=closing_candidate(qty)
            recovered_terms=rt.recovery_terms(owner,account,run,candidate)
            assert "limit_price" not in recovered_terms
            evidence=report_for(recovered_terms,recovery=True)
            assert evidence["risk"]["risk_reducing"] is True and evidence["risk"]["new_exposure_quantity"]==0
            with w.workspace(owner) as c:
                reservation=reserve_next_saved_live_action(c,owner,run,engine=None,route=route,now=clock(),catalog=catalog,samples={},
                    limit_evidence=dict(account_id=str(account),contract=canonical,side="sell",quantity=qty,
                        limit_price=evidence["preflight"]["limit_price"],observed_at=dt.datetime.fromisoformat(evidence["observed_at"])))
                assert reservation["state"]=="reserved_for_review" and reservation["event_index"]==index,reservation
                from uuid import UUID
                attempt=UUID(reservation["attempt_id"]);actual=reservation["terms"]
                # Prove real claim policy permits only this exact recovery despite
                # emergency latch, then rollback this local synthetic timestamp
                # test claim to exercise actual native freshness deterministically.
                _denied(lambda:rt.permit_recovery_claim(c,owner,run,attempt,dict(evidence,account_risk_digest="d"*64),clock()),
                        "kotak_recovery_claim_basis_changed")
                _denied(lambda:rt.permit_recovery_claim(c,owner,run,attempt,dict(evidence,risk=dict(evidence["risk"],risk_reducing=False)),clock()),
                        "kotak_recovery_claim_proof_invalid")
                proof=rt.permit_recovery_claim(c,owner,run,attempt,evidence,clock())
                nested=c.begin_nested()
                try:claim_dispatch(c,owner,attempt,uuid4(),clock(),recovery_proof=proof)
                finally:nested.rollback()
                claim=synthetic_claim(c,attempt)
            return attempt,actual,evidence,claim
        exit1,exit_terms,exit_report,exit_claim=reserve_exit(100,2,"GB0123456789ABCDEF12")
        exit_oid=submit(exit1,exit_terms,exit_report,exit_claim)
        observe(exit1,exit_terms,exit_oid)
        with w.workspace(owner) as c:
            rt.permit_recovery_cancel(c,owner,run,exit1,clock())
            cancel_id=uuid4()
            bound=claim_cancel(c,owner,exit1,cancel_id,clock(),purpose="replace_exit")
        with patch.object(native,"request",side_effect=wire),patch.object(kotak_egress,"request",side_effect=wire):
            ack=cancel_claimed_kotak_order(auth,owner,run,exit1,account,bound["terms"],cancel_id,
                session=session,lease=lease,registered_ip="8.8.8.8",mapping=mapping,clock=clock)
            _denied(lambda:cancel_claimed_kotak_order(auth,owner,run,exit1,account,bound["terms"],cancel_id,
                session=session,lease=lease,registered_ip="8.8.8.8",mapping=mapping,clock=clock),"kotak_wire_claim_already_consumed")
        with w.workspace(owner) as c:
            record_cancel_outcome(c,owner,exit1,cancel_id,ack)
            assert read_live_run_state(c,owner,run)["pending_bindings"]==[str(exit1)]
            assert not read_cancel_state(c,owner,exit1)["replacement_review_allowed"]
            _denied(lambda:claim_cancel(c,owner,exit1,uuid4(),clock(),purpose="replace_exit"),"cancel_already_claimed")
        now[0]+=dt.timedelta(seconds=1)
        fill(exit_oid,"cancelled",50);observe(exit1,exit_terms,exit_oid)
        with w.workspace(owner) as c:
            state=read_live_run_state(c,owner,run)
            assert state["legs"][0]["remaining_quantity"]==50 and not state["pending_bindings"]
            assert read_cancel_state(c,owner,exit1)["replacement_review_allowed"]
        _denied(lambda:rt.recovery_terms(owner,account,run,closing_candidate(100)),"kotak_recovery_not_confirmed_residual")
        # Nonexpiring exact reviewed session and explicit broker cutoff allow
        # recovery-only after 15:30. The entry window still cannot be reopened.
        now[0]=dt.datetime(2026,12,16,10,1,tzinfo=dt.timezone.utc)
        _denied(lambda:rt.context(owner,account),"kotak_operator_approval_invalid")
        exit2,residual_terms,residual_report,residual_claim=reserve_exit(50,3,"GB0123456789ABCDEF13")
        # The actual core runtime marker cannot be directly inserted for a
        # foreign account/run or nonexistent claim, even under this owner.
        with w.workspace(owner) as c:
            for bad_run,bad_account,bad_claim in ((uuid4(),account,residual_claim),
                    (run,uuid4(),residual_claim),(run,account,uuid4())):
                try:
                    with c.begin_nested():
                        c.execute(text("""INSERT INTO gb_private.kotak_wire_consumptions
                            (owner_id,run_id,account_id,attempt_id,claim_id,action,recovery_only,consumed_at)
                            VALUES(:u,:r,:a,:attempt,:claim,'submit',true,:stamp)"""),
                            dict(u=owner,r=bad_run,a=bad_account,attempt=exit2,claim=bad_claim,stamp=clock()))
                    raise AssertionError("foreign/replayed marker accepted")
                except DBAPIError:pass
            assert c.execute(text("SELECT count(*) FROM gb_private.kotak_wire_consumptions WHERE owner_id=:u AND attempt_id=:a"),
                             dict(u=owner,a=exit2)).scalar_one()==0
        # Generic callbacks cannot extend the session, even with an arbitrary
        # object/dict that claims recovery. A direct Boolean crossing the 15:30
        # boundary while its callback runs likewise never reaches transport.
        contract=native.native_contract("kotak",canonical,mapping)
        direct=native.NativeExecution("kotak",session,ucc,kotak_base=lease.base,kotak_headers=dict(lease.headers),
            kotak_account_proof=lambda *args:True,authorize=lambda *args:True,clock=clock)
        pre_posts=list(posts)
        forged=dict(authority="recovery",claim_id="anything",broker_whitelist_verified=True,
                    operator_approved=True,permit_until=(clock()+dt.timedelta(minutes=1)).isoformat())
        class FakePermit:
            def consume(self,*args):return True
        with patch.object(native,"request",side_effect=AssertionError("invalid permit reached fake wire")) as denied_wire:
            for proof in (True,False,None,forged,FakePermit()):
                direct.authorize=lambda *args:proof
                _native_denied(lambda:direct.submit(residual_terms,contract),"outside_regular_session")
            _native_denied(lambda:direct._permit("submit",residual_terms,dict(contract,expiry=day)),"outside_regular_session")
            alternate=native.NativeExecution("dhan",session,"synthetic_account",token="fake-token",
                authorize=lambda *args:True,clock=clock)
            _native_denied(lambda:alternate._permit("submit",residual_terms,contract),"outside_regular_session")
            before=dt.datetime(2026,12,16,9,59,59,tzinfo=dt.timezone.utc)
            after=before+dt.timedelta(seconds=2)
            direct.clock=iter((before,after)).__next__;direct.authorize=lambda *args:True
            _native_denied(lambda:direct._permit("submit",residual_terms,contract),"outside_regular_session")
            denied_wire.assert_not_called()
        assert posts==pre_posts
        # A fake callable with spoofed bound-method attributes does not become
        # a host runtime, even while actual durable scope exists.
        def direct_send():
            return submit_claimed_kotak_order(auth,owner,run,exit2,account,residual_terms,residual_report,residual_claim,
                 session=session,lease=lease,registered_ip="8.8.8.8",clock=clock)
        real_cert=auth.certify_kotak_live_attempt
        class Spoof:
            __self__=rt
            __func__=kotak_runtime.KotakExecutorRuntime.certify
            def __call__(self,**kw):return dict(forged,claim_id=residual_claim)
        auth.certify_kotak_live_attempt=Spoof()
        with patch.object(native,"request",side_effect=AssertionError("forged host reached wire")) as denied_wire:
            _native_denied(direct_send,"outside_regular_session")
            denied_wire.assert_not_called()
        auth.certify_kotak_live_attempt=real_cert
        # Two independent genuine workspace transactions attempt the same
        # already committed claim before any outcome is persisted. One actual
        # marker wins and one loses; fake transport sees exactly one POST.
        ready=Barrier(2)
        def race_send():
            ready.wait(timeout=5)
            try:return ("ack",direct_send())
            except Denied as exc:return ("denied",str(exc))
        with patch.object(native,"request",side_effect=wire),patch.object(kotak_egress,"request",side_effect=wire):
            with ThreadPoolExecutor(max_workers=2) as runners:
                tasks=[runners.submit(race_send) for _ in range(2)]
                replies=[task.result(timeout=15) for task in tasks]
            assert sorted(kind for kind,_ in replies)==["ack","denied"],replies
            assert next(value for kind,value in replies if kind=="denied")=="kotak_wire_claim_already_consumed"
            ack=next(value for kind,value in replies if kind=="ack")
            residual_oid=ack["order_id"]
            assert len(posts)==len(pre_posts)+1
            # No outcome yet: process restart cannot resend consumed claim.
            rt.close();rt,session,lease=new_runtime()
            _denied(direct_send,"kotak_wire_claim_already_consumed")
            assert len(posts)==len(pre_posts)+1
        with w.workspace(owner) as c:
            assert c.execute(text("SELECT count(*) FROM gb_private.kotak_wire_consumptions WHERE owner_id=:u AND attempt_id=:a AND action='submit'"),
                             dict(u=owner,a=exit2)).scalar_one()==1
            record_dispatch_outcome(c,owner,exit2,residual_claim,ack)
        with w.workspace(uuid4()) as c:
            assert c.execute(text("SELECT count(*) FROM gb_private.kotak_wire_consumptions WHERE owner_id=:u"),dict(u=owner)).scalar_one()==0
        fill(residual_oid,"complete",50);observe(exit2,residual_terms,residual_oid)
        with w.workspace(owner) as c:
            state=read_live_run_state(c,owner,run)
            assert state["checkpoint_status"]=="running" and state["stop_requested"]
            assert state["legs"][0]["remaining_quantity"]==0
        with patch("gb_backend.execution.kotak_readiness.request",side_effect=wire),patch.object(kotak_egress,"request",side_effect=wire):
            assert rt.finish_verified_flat(owner,run)
        with w.workspace(owner) as c:
            assert read_live_run_state(c,owner,run)["checkpoint_status"]=="stopped"
            assert c.execute(text("SELECT reason FROM gb_private.kotak_recovery_grant_terminal WHERE owner_id=:u AND run_id=:r"),
                             dict(u=owner,r=run)).scalar_one()=="verified_flat"
            assert c.execute(text("SELECT count(*) FROM gb_private.kotak_wire_consumptions WHERE owner_id=:u AND run_id=:r"),
                             dict(u=owner,r=run)).scalar_one()==5
            assert c.execute(text("SELECT count(*) FROM gb_private.kotak_recovery_flat_evidence WHERE owner_id=:u AND run_id=:r"),
                             dict(u=owner,r=run)).scalar_one()==1
        assert posts==[("place",entry_terms["reference"],"B",150),("place",normal_terms["reference"],"S",50),
                       ("place",exit_terms["reference"],"S",100),
                       ("cancel",exit_oid),("place",residual_terms["reference"],"S",50)]
        for s in all_sessions:s.request.assert_not_called()
        rt.close()
    print("KOTAK EXIT RECOVERY RUNTIME PG PASS: exact grant/horizon, expired entry no send, durable restart, "
          "active T1 target exit, actual fake native emergency residual/cancel, late fill 100→50, 15:31 recovery only, durable one-wire concurrent/restart fence, independent broker-flat proof",flush=True)
