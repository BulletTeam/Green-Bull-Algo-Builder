"""Actual PostgreSQL recovery grant foundation; no transport or authorization hook."""
import datetime as dt
from dataclasses import replace
import json
from unittest.mock import Mock,patch
from hashlib import sha256
from types import MappingProxyType
from ipaddress import IPv4Address
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from desk_auth import Denied
from gb_backend.execution.kotak_recovery_grant import (
    read_recovery_grant,mapping_fingerprint,pin_recovery_grant,read_bound_recovery_grant,
    close_recovery_grant)
from gb_backend.execution.pg_order_lifecycle import register_live_observation_run, request_active_live_stop


def _deny(fn,code):
    try:fn()
    except Denied as exc:assert str(exc)==code,(str(exc),code)
    else:raise AssertionError("unexpected recovery grant acceptance")


def exercise_grant_before_attempt(w,c,owner,stranger,account,run,args,now):
    mapping={("NSE","CI"):{"provider":"kotak","instrument_key":"321","trading_symbol":"CI"}}
    hashes=dict(entry_hash="a"*64,mapping_hash=mapping_fingerprint(mapping),build_revision="b"*40)
    raw=dict(grant_id=str(uuid4()),owner_id=str(owner),account_id=str(account),
             strategy_id=str(args["strategy_id"]),strategy_revision=args["strategy_revision"],
             **hashes,issued_at=now.isoformat(),entry_until=(now+dt.timedelta(minutes=15)).isoformat(),
             recover_until=(now+dt.timedelta(hours=5)).isoformat(),source="operator_verified_exit_cancel_only")
    def parse(doc,clock=now):
        with patch("gb_backend.execution.kotak_recovery_grant._read_private",return_value=json.dumps(doc).encode()):
            return read_recovery_grant("/fixture-not-opened",clock)
    grant=parse(raw)
    _deny(lambda:parse(dict(raw,source="not-certified")),"kotak_recovery_grant_invalid")
    _deny(lambda:parse(dict(raw,entry_until=(now+dt.timedelta(minutes=30)).isoformat())),
          "kotak_recovery_grant_invalid")
    _deny(lambda:parse(raw,grant.recover_until),"kotak_recovery_grant_invalid")
    pin_recovery_grant(c,owner,run,grant,now,**hashes)
    pin_recovery_grant(c,owner,run,grant,now,**hashes)
    _deny(lambda:pin_recovery_grant(c,owner,run,replace(grant,grant_id=uuid4()),now,**hashes),
          "kotak_recovery_grant_conflict")
    _deny(lambda:pin_recovery_grant(c,owner,run,grant,grant.entry_until,**hashes),
          "kotak_recovery_grant_scope_changed")
    got=read_bound_recovery_grant(c,owner,run,grant,now,**hashes)
    assert got==dict(entry_window_open=True,recovery_window_open=True,execution_eligible=False,live_orders_enabled=False)
    got=read_bound_recovery_grant(c,owner,run,grant,grant.entry_until,**hashes)
    assert got==dict(entry_window_open=False,recovery_window_open=True,execution_eligible=False,live_orders_enabled=False)
    _deny(lambda:read_bound_recovery_grant(c,owner,run,grant,grant.recover_until,**hashes),
          "kotak_recovery_grant_unavailable")
    _deny(lambda:read_bound_recovery_grant(c,owner,run,grant,now,**dict(hashes,mapping_hash="c"*64)),
          "kotak_recovery_grant_unavailable")
    _deny(lambda:read_bound_recovery_grant(c,owner,run,replace(grant,permit_hash="c"*64),now,**hashes),
          "kotak_recovery_grant_unavailable")
    _deny(lambda:read_bound_recovery_grant(c,owner,run,replace(grant,account_id=uuid4()),now,**hashes),
          "kotak_recovery_grant_scope_changed")
    _deny(lambda:close_recovery_grant(c,owner,run,now,reason="verified_flat"),
          "kotak_recovery_grant_not_flat")
    # In a real savepoint, stop this empty run and try to reuse the grant
    # for a second run. No broker-flat evidence can be fabricated from zero
    # local rows, and a single-use grant cannot roll forward. Roll back only
    # this fixture scenario so the original fake-wire test can proceed.
    nested=c.begin_nested()
    try:
        assert request_active_live_stop(c,owner,run,now)["checkpoint_status"]=="running"
        _deny(lambda:close_recovery_grant(c,owner,run,now,reason="verified_flat"),
              "kotak_recovery_grant_not_flat")
        # Actual fake-wire direct account/session/IP and independent double book
        # parser. Documented empty broker books are accepted only with no known fills.
        from gb_backend.brokers.kotak.kotak_egress import ExecutorSession,CLIENT_IP_URL
        from gb_backend.execution.kotak_readiness import review_executor_flat,BOOKS
        from gb_backend.execution.kotak_recovery_policy import commit_verified_flat
        from gb_backend.execution.pg_order_lifecycle import live_account_risk_scope
        sess=Mock(trust_env=False,proxies={})
        sess.request.side_effect=AssertionError("real broker I/O forbidden")
        consumer,ucc="CONSUMERFIXTURE","CIRACE"
        lease=ExecutorSession("https://cis.kotaksecurities.com",
            MappingProxyType({"Auth":"AUTHFIXTURE","Sid":"SIDFIXTURE"}),sess,IPv4Address("8.8.8.8"),
            now.astimezone(dt.timezone(dt.timedelta(hours=5,minutes=30))).date(),
            sha256(consumer.encode("ascii")).digest(),sha256(ucc.encode("ascii")).digest())
        calls=[]
        def wire(client,method,url,headers,**kwargs):
            assert client is sess and method=="GET"
            calls.append(url)
            if url==CLIENT_IP_URL:
                return {"data":[{"ip":"8.8.8.8","time":"2026-12-09 10:30:00"}],"status":"success","stCode":1000}
            assert url in [lease.base+path for path in BOOKS.values()]
            return {"stat":"Not_Ok","stCode":5203}
        with patch("gb_backend.brokers.kotak.kotak_egress.request",side_effect=wire), \
             patch("gb_backend.execution.kotak_readiness.request",side_effect=wire):
            proof=review_executor_flat(lease,sess,consumer,"8.8.8.8",account_id=account,account_ucc=ucc,
                                       observations=[],catalog={},clock=lambda:now)
        assert len(calls)==8 and calls.count(CLIENT_IP_URL)==2
        sess.request.assert_not_called()
        basis=live_account_risk_scope(c,owner,account,run,args["session_day"])
        proof=dict(proof,run_id=str(run),basis_digest=basis["digest"])
        _deny(lambda:commit_verified_flat(c,owner,run,dict(proof,basis_digest="a"*64),now),
              "kotak_broker_flat_evidence_changed")
        assert commit_verified_flat(c,owner,run,proof,now)
        next_run=uuid4()
        register_live_observation_run(c,owner,next_run,**args,
            verify_active_execution=lambda conn,actor,aid,provider: (conn is c and (actor,aid,provider)==(owner,account,"kotak")))
        _deny(lambda:pin_recovery_grant(c,owner,next_run,grant,now,**hashes),
              "kotak_recovery_grant_conflict")
    finally:
        nested.rollback()
    # Direct update/delete under actual core role are denied. Savepoint limits
    # each intentional privilege error to this test transaction.
    for statement in ("UPDATE gb_private.kotak_recovery_grants SET permit_hash='x'",
                      "DELETE FROM gb_private.kotak_recovery_grants"):
        try:
            with c.begin_nested():c.execute(text(statement))
        except DBAPIError as exc:assert getattr(exc.orig,"sqlstate",getattr(exc.orig,"pgcode",None))=="42501"
        else:raise AssertionError("grant mutation was accepted")
    return grant,hashes


def exercise_grant_after_exposure(w,owner,stranger,run,grant,hashes,now):
    with w.workspace(stranger) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.kotak_recovery_grants")).scalar_one()==0
        _deny(lambda:read_bound_recovery_grant(c,stranger,run,grant,now,**hashes),
              "kotak_recovery_grant_scope_changed")
    w.dispose()
    with w.workspace(owner) as c:
        _deny(lambda:close_recovery_grant(c,owner,run,now,reason="verified_flat"),
              "kotak_recovery_grant_not_flat")
        got=read_bound_recovery_grant(c,owner,run,grant,grant.entry_until,**hashes)
        assert got["recovery_window_open"] and not got["entry_window_open"]
        close_recovery_grant(c,owner,run,grant.entry_until,reason="revoked")
        _deny(lambda:read_bound_recovery_grant(c,owner,run,grant,grant.entry_until,**hashes),
              "kotak_recovery_grant_unavailable")
        _deny(lambda:close_recovery_grant(c,owner,run,grant.entry_until,reason="revoked"),
              "kotak_recovery_grant_unavailable")
    with w.workspace(owner) as c:
        assert c.execute(text("SELECT reason FROM gb_private.kotak_recovery_grant_terminal WHERE run_id=:r"),
                         dict(r=run)).scalar_one()=="revoked"
    print("KOTAK RECOVERY GRANT PG PASS: immutable single run binding, expiry independent of entry, "
          "same-account mapping, exposure not flat, restart, revocation, cross-owner RLS; no send authority",flush=True)
