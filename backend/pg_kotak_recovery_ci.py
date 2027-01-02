"""Disposable PostgreSQL + fake Kotak wire acceptance; no broker I/O allowed."""
import datetime as dt
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

from sqlalchemy import text

from desk_auth import Denied
from gb_backend.brokers.common import native_execution as native
from gb_backend.execution.kotak_recovery import recover_saved_kotak_attempt
from gb_backend.execution.live_dispatch import (
    _dispatch_once, claim_dispatch, dispatch_state, live_runtime_available,
    submit_reserved_live_attempt,
)
from gb_backend.execution.pg_order_lifecycle import (
    live_account_risk_scope, read_live_attempt, read_live_run_state,
    read_observed_order, register_live_observation_run, request_active_live_stop,
    stage_live_order_attempt,
)
from gb_backend.security.broker_vault import encrypt_token
from kotak_readonly import NeoError
from kotak_sessions import COOLDOWN, KotakSessions
from routing_preferences import public


def _deny(fn, code=None, kind=Denied):
    try:
        fn()
    except kind as exc:
        if code is not None:
            assert str(exc) == code, (str(exc), code)
    else:
        raise AssertionError("unexpected acceptance: " + str(code or kind))


class _FixtureProcessLost(BaseException):
    """Model process loss after wire call, before the durable outcome write."""


def exercise_kotak_recovery(pools,race_pool):
    """Run real reservations, claims, RLS and reconciliation with fake transport.

    The active-run certificate callback below is deliberately a scoped test
    double. The real public live gate stays closed, even on the CI cluster.
    """
    owner, stranger, data, account, other, run = (uuid4() for _ in range(6))
    attempts = [uuid4(), uuid4()]
    legs = [uuid4(), uuid4()]
    now = dt.datetime(2026, 12, 9, 5, tzinfo=dt.timezone.utc)
    fixture_key = b"\x91" * 32
    envelope = encrypt_token(fixture_key, owner, account, "kotak", "ci-only-fake-token")
    for uid, name in ((owner, "ci_kotak_owner"), (stranger, "ci_kotak_other")):
        with pools["identity"].transaction() as c:
            c.execute(text("""INSERT INTO gb_identity.users
                (uid,username,password_hash,password_salt,password_iterations,role)
                VALUES(:u,:n,:h,:s,600000,'trader')"""),
                dict(u=uid, n=name, h=bytes(32), s=bytes(32)))
    with pools["account"].transaction() as c:
        for uid, aid, provider, label in (
            (owner, data, "groww", "CIKOTAKDATA"),
            (owner, account, "kotak", "CIKOTAKA"),
            (stranger, other, "kotak", "CIKOTAKB"),
        ):
            c.execute(text("""INSERT INTO gb_private.broker_accounts
                (owner_id,account_id,provider,canonical_account_id,assigned_by,assigned_at)
                VALUES(:u,:a,:p,:n,:u,clock_timestamp())"""),
                dict(u=uid, a=aid, p=provider, n=label))
    w = pools["workspace"]
    route = dict(public(dict(data_mode="own", data_account_id=data, backup_account_id=None,
        execution_account_id=account, revision=1)), source_role="primary",
        scope="saved_default", providers={"data_account_id": "groww", "execution_account_id": "kotak"})
    run_args = dict(strategy_id=uuid4(), strategy_revision="a" * 64,
        dataset_digest="b" * 64, instrument="N50", name="CI Kotak two-leg fixture",
        route=route, session_day="2026-12-09", active=True)
    catalog = {
        "NSE-NIFTY": dict(exchange="NSE", segment="CASH", exchange_token="1",
            trading_symbol="NIFTY", groww_symbol="NSE-NIFTY", instrument_type="INDEX"),
    }
    terms, native_symbols, native_tokens = [], ["NATIVE-CE", "NATIVE-PE"], ["321", "322"]
    for i, opt in enumerate(("CE", "PE")):
        symbol = "NIFTYCI" + opt
        catalog["NSE-" + symbol] = dict(exchange="NSE", segment="FNO",
            exchange_token=str(i + 2), trading_symbol=symbol, groww_symbol="NSE-" + symbol,
            instrument_type=opt, underlying_symbol_raw="NIFTY", underlying_exchange_token_raw="1",
            expiry_date_raw="2026-12-15", strike_price_raw="25000", lot_size_raw="50",
            tick_size_raw="0.05")
        terms.append(dict(reference="GB0123456789ABCDEF1" + str(i), symbol=symbol,
            exchange="NSE", segment="FNO", product="MIS", side=("buy" if i == 0 else "sell"),
            quantity=(100 if i == 0 else 50), limit_price="100.05", session_day="2026-12-09"))

    with w.workspace(owner) as c:
        c.execute(text("""INSERT INTO gb_private.broker_credentials(owner_id,account_id,envelope)
            VALUES(:u,:a,:e)"""), dict(u=owner, a=account, e=envelope))
        c.execute(text("""INSERT INTO gb_private.execution_safety(owner_id,account_id,max_quantity,max_gross)
            VALUES(:u,:a,50,20000)"""), dict(u=owner, a=account))
        _deny(lambda: register_live_observation_run(c, owner, run, **run_args),
              "unsupported execution account", ValueError)
        def synthetic_certificate(conn, uid, aid, provider):
            return conn is c and (uid, aid, provider) == (owner, account, "kotak")
        registered = register_live_observation_run(c, owner, run, **run_args,
            verify_active_execution=synthetic_certificate)
        assert registered["live_orders_enabled"] is False
        assert registered["execution_eligible"] is False
        from test_kotak_recovery_grant_pg import exercise_grant_before_attempt
        grant,grant_hashes=exercise_grant_before_attempt(w,c,owner,stranger,account,run,run_args,now)
        stages = [stage_live_order_attempt(c, owner, run, attempts[0], legs[0], 0, terms[0], catalog)]
        assert stages[0]["account_id"] == account
        _deny(lambda: claim_dispatch(c, owner, attempts[0], uuid4(), now), "quantity_limit_exceeded")
        assert dispatch_state(c, owner, attempts[0])["state"] == "not_claimed"
        c.execute(text("""UPDATE gb_private.execution_safety SET max_quantity=100
            WHERE owner_id=:u AND account_id=:a"""), dict(u=owner, a=account))

    def make_auth(pool):
        return SimpleNamespace(broker_key=fixture_key, paper_worker_workspace=w.workspace,
            kotak_sessions=pool, live_execution_enabled=False, kotak_live_execution_enabled=False)

    # Never permit an actual HTTP request, including if a test accidentally
    # bypasses the native wire mock. The session returned here is test-only.
    session_factory = MagicMock()
    session = session_factory.return_value.__enter__.return_value
    session.request.side_effect = AssertionError("external broker I/O forbidden in CI fixture")
    wire_calls = []

    def mapping(i, stage):
        return dict(stage["contract"], provider="kotak", instrument_key=native_tokens[i],
            trading_symbol=native_symbols[i], freeze_quantity=500, tick_size_verified=True,
            master_day=terms[i]["session_day"])

    def once(i, *, crash=False):
        def transport(uid, aid, original, claim):
            assert (uid, aid, original) == (owner, account, terms[i])
            # Observe the durable claim in an independent transaction before
            # allowing even the fake native submit.
            def permit(provider, ucc, action, submitted, contract, order_id, stamp):
                assert (provider, ucc) == ("kotak", "CIKOTAKA")
                assert action == "submit" and submitted == original and order_id is None
                assert stamp == now
                with w.workspace(owner) as c:
                    durable = c.execute(text("""SELECT claim_id FROM gb_private.broker_dispatch_claims
                       WHERE owner_id=:u AND attempt_id=:a"""), dict(u=owner, a=attempts[i])).scalar()
                    return durable == claim and dispatch_state(c, owner, attempts[i])["state"] == "unknown"
            fake = native.NativeExecution("kotak", session, "CIKOTAKA", kotak_base="https://cis.kotaksecurities.com",
                kotak_headers=dict(Auth="fixture-auth", Sid="fixture-sid"),
                kotak_account_proof=lambda client,base,header,ucc: client is session and ucc == "CIKOTAKA",
                clock=lambda: now, authorize=permit)
            contract = native.native_contract("kotak", stages[i]["contract"], mapping(i, stages[i]))
            def lost_ack(client, method, url, headers, **kwargs):
                assert client is session and method == "POST" and url.endswith("/quick/order/rule/ms/place")
                body = json.loads(kwargs["data"]["jData"])
                assert body["ig"] == original["reference"] and body["ts"] == native_symbols[i]
                wire_calls.append((i, method))
                if crash:
                    raise _FixtureProcessLost()
                raise NeoError("response_timeout")
            with patch.object(native, "request", side_effect=lost_ack):
                return fake.submit(original, contract)
        return _dispatch_once(w.workspace, owner, attempts[i], transport, lambda: now, pass_claim=True)

    def fresh_read_session(*, correct=True):
        elapsed = [0]
        sessions = KotakSessions(lambda: elapsed[0])
        aid = account if correct else other
        sessions.put("x" * 43, aid, owner, envelope, "https://cis.kotaksecurities.com",
            {"Auth": "fixture-auth", "Sid": "fixture-sid"}, auto=True, account_verified=True)
        elapsed[0] = COOLDOWN
        return make_auth(sessions)

    def recover(i, auth, status, filled, *, uid=owner, rid=run, mapped=None, ambiguous=False, early=False, conflicting=False):
        original = terms[i]
        oid = "KOTAKOID" + str(i)
        order = dict(GuiOrdId=original["reference"], exSeg="nse_fo", prod="MIS",
            prcTp="L", vldt="DAY", trnsTp=original["side"][0].upper(),
            tok=native_tokens[i], trdSym=native_symbols[i], nOrdNo=oid,
            ordSt=status, qty=original["quantity"], fldQty=filled, prc=original["limit_price"],
            ordDtTm="09-Dec-2026 10:29:00")
        book = {"stat": "Ok", "data": [order] + ([dict(order, nOrdNo="OTHER")] if ambiguous else [])}
        trade_report = {"stat": "Ok", "data": [dict(nOrdNo=oid, exSeg="nse_fo", prod="MIS",
            prcTp="L", trnsTp=original["side"][0].upper(), trdSym=native_symbols[i],
            GuiOrdId=original["reference"], rptTp="fill", flId="KFILL" + str(i),
            exOrdId="KEX" + str(i), fldQty=filled,
            avgPrc=("100.00" if i == 0 else "100.10"), flDt="09-Dec-2026", flTm="10:29:30")]} if filled else {
            "stat": "Not_Ok", "stCode": 5203, "errMsg": "No Data"}
        if early:
            trade_report["data"][0]["flTm"]="10:28:59"
        if conflicting:
            row=trade_report["data"][0]
            row["fldQty"]=filled//2
            trade_report["data"].append(dict(row, flId="KFILL-OTHER", exOrdId="KEX-OTHER"))
        def read_wire(client, method, url, headers, **kwargs):
            assert client is session and method == "GET"
            assert url.endswith(("/quick/user/orders", "/quick/user/trades"))
            wire_calls.append((i, method))
            return trade_report if url.endswith("/trades") else book
        with patch("requests.Session", session_factory), patch.object(native, "request", side_effect=read_wire):
            return recover_saved_kotak_attempt(auth, uid, rid, attempts[i],
                mapping(i, stages[i]) if mapped is None else mapped, clock=lambda: now)

    auth = fresh_read_session()
    assert not live_runtime_available(auth)
    _deny(lambda: submit_reserved_live_attempt(auth, owner, attempts[0]), "live_mutations_disabled")
    assert not wire_calls
    assert once(0)["state"] == "unknown"
    assert wire_calls == [(0, "POST")]
    w.dispose()  # New PG connections, no in-memory outcome needed to fence retry.
    with w.workspace(owner) as c:
        assert dispatch_state(c, owner, attempts[0])["state"] == "unknown"
        _deny(lambda: live_account_risk_scope(c, owner, account, run, terms[0]["session_day"]),
              "account_pending_reconciliation")
    with w.workspace(stranger) as c:
        _deny(lambda: read_live_attempt(c, stranger, attempts[0]), "not_found")
    _deny(lambda: once(0), "dispatch_already_claimed")
    _deny(lambda: recover(0, auth, "cancelled", 50, uid=stranger), "not_found")
    _deny(lambda: recover(0, auth, "cancelled", 50, rid=uuid4()), "not_found")
    _deny(lambda: recover(0, fresh_read_session(correct=False), "cancelled", 50), "kotak_session_required")
    assert wire_calls == [(0, "POST")]
    # Ambiguous orderbook must not invent a binding before the true readback.
    _deny(lambda: recover(0, fresh_read_session(), "cancelled", 50, ambiguous=True),
          "kotak_native_order_reference_unresolved")
    with w.workspace(owner) as c:
        _deny(lambda: read_observed_order(c, owner, attempts[0]), "not_found")
    _deny(lambda: recover(0, fresh_read_session(), "part traded", 50, early=True),
          "kotak_native_fill_before_order")
    _deny(lambda: recover(0, fresh_read_session(), "part traded", 50, conflicting=True),
          "kotak_native_exchange_order_mismatch")
    with w.workspace(owner) as c:
        _deny(lambda: read_observed_order(c, owner, attempts[0]), "not_found")
        assert dispatch_state(c, owner, attempts[0])["state"] == "unknown"
    partial = recover(0, fresh_read_session(), "part traded", 50)
    assert partial["version"] == 1 and partial["observation"]["filled_quantity"] == 50
    assert partial["observation"]["state"] == "partially_filled"
    with w.workspace(owner) as c:
        assert read_live_run_state(c, owner, run)["pending_bindings"] == [str(attempts[0])]
        _deny(lambda: live_account_risk_scope(c, owner, account, run, terms[0]["session_day"]),
              "account_pending_reconciliation")
    now += dt.timedelta(seconds=1)
    first = recover(0, fresh_read_session(), "cancelled", 50)
    assert first["version"] == 2 and first["observation"]["filled_quantity"] == 50
    assert first["observation"]["state"] == "cancelled"
    assert first["observation"]["account_id"] == str(account)
    assert not first["live_orders_enabled"] and not first["execution_eligible"]
    with w.workspace(owner) as c:
        # Retain the actual 50 filled units, not 100 requested, and reject an
        # exit that would over-close this partially cancelled leg.
        state = read_live_run_state(c, owner, run)
        assert state["legs"][0]["remaining_quantity"] == 50
        wrong = dict(terms[0], reference="GB0123456789ABCDEF19", side="sell")
        _deny(lambda: stage_live_order_attempt(c, owner, run, uuid4(), legs[0], 1, wrong, catalog),
              kind=ValueError)
        stages.append(stage_live_order_attempt(c, owner, run, attempts[1], legs[1], 0, terms[1], catalog))
    # Lost process, unlike a handled timeout, leaves no outcome row at all.
    _deny(lambda: once(1, crash=True), kind=_FixtureProcessLost)
    w.dispose()
    with w.workspace(owner) as c:
        assert dispatch_state(c, owner, attempts[1])["state"] == "unknown"
        assert c.execute(text("""SELECT count(*) FROM gb_private.broker_dispatch_outcomes
            WHERE owner_id=:u AND attempt_id=:a"""), dict(u=owner, a=attempts[1])).scalar_one() == 0
        assert read_live_run_state(c, owner, run)["pending_bindings"] == [str(attempts[1])]
    _deny(lambda: once(1), "dispatch_already_claimed")
    second = recover(1, fresh_read_session(), "complete", 50)
    assert second["version"] == 1 and second["observation"]["state"] == "filled"
    assert second["observation"]["filled_quantity"] == 50
    assert second["observation"]["account_id"] == str(account)
    assert wire_calls == [(0, "POST")] + [(0, "GET")] * 12 + [(1, "POST")] + [(1, "GET")] * 3
    session.request.assert_not_called()
    with w.workspace(owner) as c:
        reopened = read_live_run_state(c, owner, run)
        assert reopened["execution_provider"] == "kotak" and reopened["account_id"] == str(account)
        assert reopened["recorded_attempts"] == 2 and not reopened["pending_bindings"]
        assert len(reopened["legs"]) == 2 and len(reopened["markers"]) == 2
        assert {l["entry_side"]: l["remaining_quantity"] for l in reopened["legs"]} == {"buy": 50, "sell": 50}
        assert not reopened["live_orders_enabled"] and not reopened["execution_eligible"]
        risk = live_account_risk_scope(c, owner, account, run, terms[0]["session_day"])
        assert len(risk["observations"]) == 2 and len(risk["canonical_contracts"]) == 2
        assert c.execute(text("""SELECT count(*) FROM gb_private.broker_dispatch_claims
            WHERE owner_id=:u"""), dict(u=owner)).scalar_one() == 2
        assert c.execute(text("""SELECT count(*) FROM gb_private.order_execution_events
            WHERE owner_id=:u"""), dict(u=owner)).scalar_one() == 0  # Never project into Paper.
    from test_kotak_unsubmitted_pg import exercise_unsubmitted_retirement
    exercise_unsubmitted_retirement(pools,race_pool,owner,stranger,account,run,terms,catalog,now,run_args)
    with w.workspace(stranger) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_order_observations")).scalar_one() == 0
    assert not live_runtime_available(make_auth(KotakSessions()))
    print("KOTAK PG FAKE-WIRE PASS: owner/account claim scope, risk rejection, timeout and lost process, "
          "no duplicate POST, impossible fill chronology/exchange identity fenced, read-only reconciliation, "
          "two exact confirmed legs, RLS, live gates closed", flush=True)
    from test_kotak_recovery_grant_pg import exercise_grant_after_exposure
    exercise_grant_after_exposure(w,owner,stranger,run,grant,grant_hashes,now)
    exercise_inactive_native_observations(pools, owner, stranger)
    from test_kotak_recovery_runtime_pg import exercise_kotak_recovery_runtime
    exercise_kotak_recovery_runtime(pools)


def exercise_inactive_native_observations(pools, owner, stranger):
    """Dhan/Upstox wire normalization -> real PG evidence, never active dispatch."""
    from gb_backend.execution.pg_order_lifecycle import bind_observed_order, record_observed_order
    w=pools["workspace"]
    now=dt.datetime(2026,12,9,5,tzinfo=dt.timezone.utc)
    for provider in ("dhan","upstox"):
        account,binding=uuid4(),uuid4()
        ucc="CI"+provider.upper()
        with pools["account"].transaction() as c:
            c.execute(text("""INSERT INTO gb_private.broker_accounts
                (owner_id,account_id,provider,canonical_account_id,assigned_by,assigned_at)
                VALUES(:u,:a,:p,:n,:u,clock_timestamp())"""),
                dict(u=owner,a=account,p=provider,n=ucc))
        terms=dict(reference="GB0123456789ABCDEF20",symbol="NIFTYCI",exchange="NSE",segment="FNO",
            product="MIS",side="buy",quantity=50,limit_price="100.05",session_day="2026-12-09")
        canonical=dict(exchange="NSE",segment="FNO",underlying_symbol="NIFTY",expiry="2026-12-15",
            strike="25000",option_type="CE",lot_size=50,tick_size="0.05")
        key="321" if provider=="dhan" else "NSE_FO|321"
        contract=native.native_contract(provider,canonical,dict(canonical,provider=provider,
            instrument_key=key,trading_symbol="NIFTYCI",freeze_quantity=500))
        session=Mock()
        session.request.side_effect=AssertionError("external broker I/O forbidden")
        permit=Mock(side_effect=AssertionError("inactive provider mutation forbidden"))
        clock=[now]
        adapter=native.NativeExecution(provider,session,ucc,token="ci-only-fake-token",
            clock=lambda:clock[0],authorize=permit)
        if provider=="dhan":
            profile=dict(dhanClientId=ucc)
            order=dict(dhanClientId=ucc,correlationId=terms["reference"],exchangeSegment="NSE_FNO",
                productType="INTRADAY",orderType="LIMIT",validity="DAY",transactionType="BUY",
                securityId=key,orderId="OID",orderStatus="PART_TRADED",quantity=50,filledQty=20,
                price="100.05",createTime="2026-12-09 10:29:00")
            trade=dict(dhanClientId=ucc,orderId="OID",exchangeSegment="NSE_FNO",productType="INTRADAY",
                orderType="LIMIT",transactionType="BUY",securityId=key,exchangeTradeId="TID",
                exchangeOrderId="EID",tradedQuantity=20,tradedPrice="100.00",
                exchangeTime="2026-12-09 10:29:30")
            def responses(terminal=False):
                row=dict(order,orderStatus="CANCELLED") if terminal else order
                return [profile,row,[trade],row,profile]
        else:
            data=lambda v:dict(status="success",data=v)
            profile=data(dict(user_id=ucc,is_active=True,broker="UPSTOX"))
            order=dict(tag=terms["reference"],exchange="NSE",product="I",order_type="LIMIT",
                validity="DAY",transaction_type="BUY",instrument_token=key,is_amo=False,order_id="OID",
                status="open",quantity=50,filled_quantity=20,price="100.05",
                order_timestamp="2026-12-09 10:29:00")
            trade=dict(order_id="OID",exchange="NSE",product="I",transaction_type="BUY",
                instrument_token=key,trade_id="TID",exchange_order_id="EID",quantity=20,
                average_price="100.00",exchange_timestamp="2026-12-09 10:29:30")
            def responses(terminal=False):
                row=dict(order,status="cancelled") if terminal else order
                return [profile,data([row]),data([trade]),data([row]),profile]
        def read(terminal=False):
            with patch.object(native,"request",side_effect=responses(terminal)) as wire:
                observation=adapter.recover(terms,contract,"OID")
                assert [c.args[1] for c in wire.call_args_list]==["GET"]*5
            return dict(observation,account_id=str(account))
        partial=read()
        with w.workspace(owner) as c:
            bind_observed_order(c,owner,account,binding,partial["order_binding"],expected_provider=provider)
            saved=record_observed_order(c,owner,binding,account,partial)
            assert saved["version"]==1 and saved["observation"]["state"]=="partially_filled"
            assert record_observed_order(c,owner,binding,account,partial)==saved
        w.dispose()
        clock[0]+=dt.timedelta(seconds=1)
        terminal=read(True)
        with w.workspace(owner) as c:
            saved=record_observed_order(c,owner,binding,account,terminal)
            assert saved["version"]==2 and saved["observation"]["state"]=="cancelled"
            reopened=read_observed_order(c,owner,binding)
            assert reopened["observation"]["filled_quantity"]==20
            assert reopened["observation"]["remaining_quantity"]==30
            assert not reopened["observation"]["live_orders_enabled"]
            assert not reopened["observation"]["execution_eligible"]
            _deny(lambda:record_observed_order(c,owner,binding,account,partial),kind=ValueError)
        with w.workspace(stranger) as c:
            _deny(lambda:read_observed_order(c,stranger,binding),"not_found")
        session.request.assert_not_called()
        permit.assert_not_called()
        print(provider.upper()+" PG FAKE-NATIVE OBSERVATION PASS: exact account/instrument, partial/cancelled, "
              "durable restart/idempotency, RLS, no mutation/activation",flush=True)
