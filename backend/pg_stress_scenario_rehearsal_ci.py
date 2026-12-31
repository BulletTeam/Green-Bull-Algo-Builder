"""Actual PG notice dedup for fixed synthetic scoped chart-observer scenarios.

Real identity active-user lock and RLS workspace/notification writes; only the
existing provider-account and chart-lease boundaries are injected with synthetic
values. No actual provider/account credential reads or background thread.
"""
from collections import namedtuple
from hashlib import sha256
from threading import RLock
from unittest.mock import patch
from uuid import uuid4
from sqlalchemy import text

from gb_backend.database.pg_identity import PgIdentity
from gb_backend.reliability.stress import StressObserver,diagnostic_event_id
from gb_backend.reliability.stress_scenarios import scenarios,INSTRUMENT,CURRENT

Key=namedtuple("FixtureChartKey",["owner","account"])

class FixtureRegistry:
    def __init__(self,key,lease,snapshot):
        self.lock=RLock();self.sessions={key:lease};self.key=key;self.lease=lease;self.value=snapshot
        self.reads=0
    def snapshot(self,key,revision,*,expected):
        assert key==self.key and revision==self.lease[0] and expected==self.lease
        self.reads+=1
        return self.value


def exercise_stress_scenario_notices(pools):
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    with auth.identity.transaction() as c:
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE role='owner' AND active")).scalar_one()
        other=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='alice'")).scalar_one()
    key=Key(owner,uuid4())
    def events(uid,scope):
        with auth.workspaces.workspace(uid) as c:
            return c.execute(text("""SELECT event_id,category,severity,execution_mode,message,run_id
                FROM gb_private.notifications WHERE event_id LIKE :scope ORDER BY event_id"""),
                dict(scope="stress_diagnostic:%:"+scope+":%")).mappings().all()
    all_count=0
    for case in scenarios():
        envelope=("synthetic stress rehearsal "+case.name).encode()
        revision=auth.groww_sessions.revision(envelope)
        lease=(revision,INSTRUMENT,60,"bounded_diagnostic")
        scope=sha256(repr((owner,key.account,INSTRUMENT,revision)).encode()).hexdigest()
        fixture=FixtureRegistry(key,lease,case.snapshot)
        def account(c,expected_owner,expected_account):
            assert expected_owner==owner and expected_account==key.account
            return dict(groww_session=envelope)
        wanted={diagnostic_event_id(scope,kind,case.label_bucket_ms//300000,direction,state):state
                for kind,direction,state in case.expected_alerts}
        assert not events(owner,scope)
        with patch.object(auth,"chart_sessions",fixture),patch.object(auth,"_chart_account",side_effect=account), \
             patch("gb_backend.reliability.stress.time_ns",return_value=case.now_ms*1000000):
            observer=StressObserver(auth)
            observer.cycle()
            first=events(owner,scope)
            assert {r["event_id"]:r["severity"] for r in first}==wanted,(case.name,first)
            assert all(r["category"]=="market" and r["execution_mode"]=="informational" and r["run_id"] is None
                       and "Groww diagnostic; alert only" in r["message"] for r in first)
            observer.cycle()
            StressObserver(auth).cycle()
            assert events(owner,scope)==first,(case.name,"replay duplicated or changed immutable notice")
            assert fixture.reads==3
            assert not events(other,scope),(case.name,"foreign notice leaked")
        all_count+=len(first)
        # A critical chart case with a strategy-run-bound lease must still
        # be skipped before any provider/account observation is invoked.
        if case.name=="flash_fall_recovered_close":
            bound=FixtureRegistry(key,(revision,INSTRUMENT,60,"strategy_run_observation"),case.snapshot)
            with patch.object(auth,"chart_sessions",bound),patch.object(auth,"_chart_account") as account_read:
                StressObserver(auth).cycle()
                account_read.assert_not_called()
                assert not bound.reads
            assert events(owner,scope)==first
    assert all_count==7,all_count
    auth.chart_sessions.close()
    print("SYNTHETIC STRESS NOTICE REHEARSAL PG PASS: 14 hand-labelled scenarios, 7 exact informational notices, missing/stale/halt/outage hypotheses unknown, owner RLS, repeated cycles/new observer dedup, run-bound lease denied, no real provider or execution",flush=True)
