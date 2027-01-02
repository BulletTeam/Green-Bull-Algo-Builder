"""Disposable PostgreSQL: actual Paper engine/model fill checkpoint -> normal mobile receipt.

All candles, accounts and contract metadata are synthetic. No feed, broker
mutation, provider credentials or real orders are used.
"""
from copy import deepcopy
from hashlib import sha256,pbkdf2_hmac
import json
import os
from pathlib import Path
from types import SimpleNamespace
from contextlib import nullcontext
from unittest.mock import patch
from uuid import uuid4
from sqlalchemy import text

from desk_auth import Denied
from routing_preferences import public
from gb_backend.strategy.pg_strategy_library import save
from gb_backend.strategy.pg_paper_checkpoints import PgPaperCheckpoints,list_runs,read_chart,read_run
from gb_backend.workspace.trading import TradingMixin
from test_strategy_parity import StrategyParity,gb


def exercise_paper_receipt(pools):
    fixture=StrategyParity();fixture.setUp()
    a=fixture.raw["cases"][0];a["name"]="Same";a["basket"]={}
    a["legs"][0].update(lots=2,tg=dict(on=True,unit="pct",t1=dict(val=1,qty=50)))
    b=deepcopy(a);b["legs"][0].update(exp="next",lots=1,tg={"on":False},action="SELL",role="main")
    b["legs"][1]["action"]="BUY";b["time_stop"]=3
    raw=dict(fixture.raw,ind={},cases=[a,dict(on=False),b])
    settings=gb.norm_settings(raw)
    engine_hash=sha256(json.dumps(settings,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    owner,other,account,run=(uuid4() for _ in range(4))
    w=pools["workspace"]
    for uid,name in ((owner,"ci_paper_receipt_owner"),(other,"ci_paper_receipt_other")):
        with pools["identity"].transaction() as c:
            c.execute(text("""INSERT INTO gb_identity.users
                 (uid,username,password_hash,password_salt,password_iterations,role)
                 VALUES(:u,:n,:h,:z,600000,'trader')"""),dict(u=uid,n=name,z=bytes(32),
                    h=pbkdf2_hmac('sha256',b'ci-paper-alert-fixture-password',bytes(32),600000)))
    with pools["account"].transaction() as c:
        c.execute(text("""INSERT INTO gb_private.broker_accounts
             (owner_id,account_id,provider,canonical_account_id,assigned_by,assigned_at)
             VALUES(:u,:a,'groww','CIPAPERRECEIPT',:u,clock_timestamp())"""),dict(u=owner,a=account))
    route=dict(public(dict(data_mode="own",data_account_id=account,backup_account_id=None,
                           execution_account_id=account,revision=1)),source_role="primary",
               scope="saved_default",providers={"data_account_id":"groww","execution_account_id":"groww"})
    with w.workspace(owner) as c:
        selected=save(c,owner,"Selected A","N50",raw)
        newer=deepcopy(raw);newer["general"]["capital"]=678900
        latest=save(c,owner,"Newer B","N50",newer)
        assert selected["snapshot_hash"]!=latest["snapshot_hash"]
        c.execute(text("""INSERT INTO gb_private.execution_safety(owner_id,account_id,max_quantity,max_gross)
             VALUES(:u,:a,1000,1000000)"""),dict(u=owner,a=account))
    # Exact selected Library hash is bound by PgPaperCheckpoints; the
    # normalized engine digest is separately pinned in the run row.
    auth=SimpleNamespace(paper_worker_workspace=w.workspace,workspaces=w)
    store=PgPaperCheckpoints(auth,owner,route,saved_revision=selected["snapshot_hash"])
    data=fixture.d;data._strict_paper=True;data._basket_catalog_strikes=data.strikes.copy()
    sess=dict(id=str(run),name="Multicase saved A",_uid=str(owner),mode="live",execution_mode="paper",
              execution_eligible=False,live_orders_enabled=False,status="running",now=0,
              settings=settings,closed=[],today=[],open=None,events=[],mtm=[],inst="N50",
              strategy_id=selected["strategy_id"],strategy_revision=engine_hash,replay_data_sha256=gb.replay_dataset_digest(data),
              feed_binding=dict(owner=str(owner),route=route),execution_started_minute=fixture.start+1,
              _checkpoint_store=store)
    contracts=[]
    for i,(expiry,opt,strike) in enumerate(data.opt):
        contracts.append(dict(expiry=gb.day_str(expiry),option_type=opt,strike=strike,lot_size=10,
                              tick_size="0.05",groww_symbol="NSE-PAPERRECEIPT"+str(i),exchange_token=str(i+10)))
    # Correctly self-hashed B settings are still wrong when the selected
    # immutable Library revision is A. Test the actual initial insert.
    bad_run=uuid4()
    wrong_settings=gb.norm_settings(newer)
    wrong_hash=sha256(json.dumps(wrong_settings,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    assert wrong_hash!=engine_hash
    wrong=PgPaperCheckpoints(auth,owner,route,saved_revision=selected["snapshot_hash"])
    bad=dict({k:deepcopy(v) for k,v in sess.items() if not k.startswith("_")},
             id=str(bad_run),_uid=str(owner),settings=wrong_settings,strategy_revision=wrong_hash)
    try:wrong.save(bad,new=True)
    except (ValueError,Denied):pass
    else:raise AssertionError("initial engine settings B accepted for selected Library revision A")
    assert wrong.version is None and wrong.run_id is None
    with w.workspace(owner) as c:
        try:read_run(c,owner,bad_run)
        except Denied:pass
        else:raise AssertionError("mismatched initial Paper run persisted")
    print("PG PAPER INITIAL BINDING PASS: selected A raw revision rejects self-consistent normalized B before run creation",flush=True)
    store.save(sess,new=True)
    with w.workspace(owner) as c:
        initial=read_chart(c,owner,run)["paper_receipt"]
        assert initial["state"]=="not_sampled" and initial["saved_strategy_revision"]==selected["snapshot_hash"]
    # A successful CAS must not let a mutable worker re-bind its saved run.
    # Exercise each changed input independently against the real PostgreSQL row.
    with w.workspace(owner) as c:
        before=read_run(c,owner,run)
    for field,value in (
        ("saved_strategy_revision",latest["snapshot_hash"]),
        ("strategy_id",latest["strategy_id"]),
        ("strategy_revision","9"*64),
        ("replay_data_sha256","a"*64),
        ("settings",gb.norm_settings(newer)),
    ):
        for ledger in (False,True):
            candidate=dict(deepcopy(before["snapshot"]),_uid=str(owner))
            candidate[field]=value
            try:
                store.save(candidate,**({"model_contracts":contracts,"exchange":"NSE"} if ledger else {}))
            except (ValueError,Denied):pass
            else:raise AssertionError(f"immutable {field} mutation accepted (model ledger={ledger})")
            assert store.version==before["version"]
            with w.workspace(owner) as c:
                assert read_run(c,owner,run)==before
                assert c.execute(text("SELECT count(*) FROM gb_private.order_intents WHERE owner_id=:u AND strategy_run_id=:r"),
                                 dict(u=owner,r=run)).scalar_one()==0
    print("PG PAPER IMMUTABLE SAVE PASS: revision ID/hash, normalized settings, dataset digest; both write paths unchanged",flush=True)
    # Actual engine output, then independently corrupt one case identity.
    # Both write boundaries must fail before any ledger or version mutation.
    rejected_fields=set()
    def reject_case_mutations(field):
        with w.workspace(owner) as c:
            previous=read_run(c,owner,run)
            count=c.execute(text("SELECT count(*) FROM gb_private.order_intents WHERE owner_id=:u AND strategy_run_id=:r"),
                            dict(u=owner,r=run)).scalar_one()
        for change in ({"case_index":1},{"case_index":99},{"case_index":True},{"case":"Wrong label"}):
            for ledger in (False,True):
                candidate={k:deepcopy(v) for k,v in sess.items() if not k.startswith("_")}
                candidate["_uid"]=str(owner)
                if field=="closed" and not candidate[field]:
                    # A candidate prior-day ledger can contain a closed trade;
                    # use actual engine close output, not a fabricated trade.
                    candidate[field]=[deepcopy(next(t for t in candidate["today"] if not t["open"]))]
                candidate[field][0].update(change)
                try:
                    store.save(candidate,**({"model_contracts":contracts,"exchange":"NSE"} if ledger else {}))
                except ValueError as exc:
                    assert str(exc)=="invalid trade case identity",exc
                else:raise AssertionError(f"invalid {field} case persisted: {change}, ledger={ledger}")
                assert store.version==previous["version"]
                with w.workspace(owner) as c:
                    assert read_run(c,owner,run)==previous
                    assert c.execute(text("SELECT count(*) FROM gb_private.order_intents WHERE owner_id=:u AND strategy_run_id=:r"),
                                     dict(u=owner,r=run)).scalar_one()==count
        rejected_fields.add(field)
    def ledger_state(rid):
        with w.workspace(owner) as c:
            intents=c.execute(text("""SELECT to_jsonb(i) FROM gb_private.order_intents i
                WHERE owner_id=:u AND strategy_run_id=:r ORDER BY request_id"""),dict(u=owner,r=rid)).scalars().all()
            events=c.execute(text("""SELECT to_jsonb(e) FROM gb_private.order_execution_events e
                JOIN gb_private.order_intents i ON i.owner_id=e.owner_id AND i.request_id=e.request_id
                WHERE i.owner_id=:u AND i.strategy_run_id=:r ORDER BY e.request_id,to_jsonb(e)::text"""),
                dict(u=owner,r=rid)).scalars().all()
            return (read_run(c,owner,rid),(intents,events))
    def reject_plain(candidate,bound=store,rid=run):
        before=ledger_state(rid)
        try:bound.save(candidate)
        except ValueError as exc:
            assert str(exc)=="paper checkpoint uncommitted model state",exc
        else:raise AssertionError("plain CAS accepted an uncommitted model state")
        assert bound.version==before[0]["version"] and ledger_state(rid)==before
    def clone_session(source=sess):
        return dict({k:deepcopy(v) for k,v in source.items() if not k.startswith("_")},_uid=str(owner))
    def plain_mutations():
        from gb_backend.strategy.pg_paper_checkpoints import _same_json_value
        assert _same_json_value({"v":[-0.0,1.0]},{"v":[0.0,1]})
        assert not _same_json_value({"v":[True,1]},{"v":[1,1]})
        assert not _same_json_value({"v":[0.01,1]},{"v":[0,1]})
        assert sess["today"] and sess["execution_evidence"]
        for key,value in (("now",sess["now"]+1),("day_pnl",999999),
                          ("mtm",[[sess["now"],999999]]),("execution_evidence",{}),
                          ("today",[])):
            candidate=clone_session();candidate[key]=value
            reject_plain(candidate)
        for key,value in (("net",999999),("qty",999),("entry",999)):
            candidate=clone_session();candidate["today"][0][key]=value
            reject_plain(candidate)
        # Even if the entire still-open trade is moved unmodified, it has
        # not exited; no-model EOD must never fabricate that disposition.
        candidate=clone_session()
        candidate.update(status="done",closed=candidate["closed"]+candidate["today"],today=[],open=None,
                         days_done=candidate.get("days_done",0)+1)
        reject_plain(candidate)
        prior,n=ledger_state(run)
        sess.update(msg="Feed error: retaining committed model",feed_failures=1)
        store.save(sess)
        current,count=ledger_state(run)
        assert current["version"]==prior["version"]+1 and count==n
        assert current["snapshot"]["today"]==prior["snapshot"]["today"]
        assert current["snapshot"]["execution_evidence"]==prior["snapshot"]["execution_evidence"]
        assert current["snapshot"]["feed_failures"]==1
    def reject_initial_models():
        rid=uuid4()
        for key,value in (("now",fixture.start+2),("execution_evidence",{"synthetic_only":True}),
                          ("mtm",[[fixture.start+2,123]])):
            bound=PgPaperCheckpoints(auth,owner,route,saved_revision=selected["snapshot_hash"])
            candidate=clone_session(before["snapshot"]);candidate.update(id=str(rid),**{key:value})
            try:bound.save(candidate,new=True)
            except ValueError as exc:assert str(exc)=="paper checkpoint uncommitted model state",exc
            else:raise AssertionError("initial Paper run accepted modeled evidence")
            assert bound.version is None and bound.run_id is None
            with w.workspace(owner) as c:
                try:read_run(c,owner,rid)
                except Denied:pass
                else:raise AssertionError("invalid initial Paper state persisted")
    reject_initial_models()
    checked_trace=False
    def reject_terminal_traces():
        prior=ledger_state(run)
        def reject(mutate):
            candidate=clone_session()
            trade=candidate["today"][0]
            leg=next(l for l in trade["legs"] if l.get("exit_details") and l["exit_is_mark"])
            event=leg["exit_details"][-1]
            mutate(trade,leg,event)
            try:store.save(candidate,model_contracts=contracts,exchange="NSE")
            except ValueError as exc:assert str(exc)=="invalid paper model terminal trace",exc
            else:raise AssertionError("contradictory model terminal trace persisted")
            assert store.version==prior[0]["version"] and ledger_state(run)==prior
        for mutate in (
            lambda t,l,e:l.update(exit=l["exit"]+1),
            lambda t,l,e:l.update(out="09:14"),
            lambda t,l,e:l.update(exit_minute=l["exit_minute"]+1),
            lambda t,l,e:l.update(why="Wrong terminal reason"),
            lambda t,l,e:e.update(lots=e["lots"]+1),
            lambda t,l,e:e.update(time="09:14"),
            lambda t,l,e:e.update(kind="exit"),
            lambda t,l,e:(l.update(exit=-1),e.update(price=-1)),
            lambda t,l,e:t.update(credit_state="modeled_closed"),
        ):
            reject(mutate)
    checked_plain=False
    both=None;mixed=None
    with patch.object(gb,"make_feed",side_effect=AssertionError("no provider")), \
         patch.object(gb,"tg_send",side_effect=AssertionError("no external notifications")),patch.object(gb,"send_alert",side_effect=AssertionError("no external notifications")):
        for tick in range(fixture.start+2,fixture.start+7):
            gb.paper_tick(sess,data,tick)
            for field in ("today","closed"):
                if (sess[field] or (field=="closed" and any(not t["open"] for t in sess["today"]))) and field not in rejected_fields:
                    reject_case_mutations(field)
            if (not checked_trace and sess["today"]
                    and any(l.get("exit_details") and l["exit_is_mark"] for l in sess["today"][0]["legs"])):
                reject_terminal_traces()
                checked_trace=True
            store.save(sess,model_contracts=contracts,exchange="NSE")
            if not checked_plain and any(t["open"] for t in sess["today"]):
                plain_mutations()
                checked_plain=True
            with w.workspace(owner) as c:
                host=SimpleNamespace(workspace=lambda token:nullcontext((c,owner)))
                chart=TradingMixin.bound_paper_chart(host,"fixture",{"run_id":str(run)})
                r=chart["paper_receipt"]
                lifecycle=chart["paper_lifecycle"]
                assert lifecycle["state"]=="reconciled",lifecycle
                assert lifecycle["checkpoint_version"]==chart["version"] and lifecycle["observed_minute"]==sess["now"]
                assert {e["id"] for g in lifecycle["cases"] for t in g["trades"] for l in t["legs"] for e in l["events"]}=={m["id"] for m in sess["execution_evidence"]["committed_markers"]}
                assert r["state"]=="reconciled_model_receipt",r
                assert r["saved_strategy_revision"]==selected["snapshot_hash"] and r["engine_settings_sha256"]==engine_hash
                assert r["saved_strategy_revision"]!=latest["snapshot_hash"] and r["strategy_id"]==selected["strategy_id"]
                assert r["total_pnl"]==sess["mtm"][-1][1]
                assert chart["execution_evidence"]["synthetic_only"] and not chart["live_orders_enabled"]
                if r["open_count"]==2 and r["total_pnl"]==20:
                    both=chart
                if r["open_count"]==1 and r["closed_count"]==1 and r["total_pnl"]==20:
                    mixed=chart
        assert both is not None and mixed is not None,(both,mixed)
        assert rejected_fields=={"today","closed"} and checked_plain and checked_trace
        assert sess["today"] and all(t["open"] is False for t in sess["today"])
        original,n=ledger_state(run)
        # Reordering a filled same-day ledger is not a legitimate finalization.
        candidate=clone_session()
        candidate.update(status="done",closed=candidate["closed"]+list(reversed(candidate["today"])),
                         today=[],open=None,days_done=candidate.get("days_done",0)+1)
        reject_plain(candidate)
        # Actual engine finalization preserves the model ledger while moving
        # observed closed trades. Fixture never writes to local storage.
        with patch.object(gb,"paper_save",side_effect=AssertionError("no local persistence")), \
             patch.object(gb,"paper_notify",side_effect=lambda *a,**k:None):
            sess["_slot"]={}
            gb.paper_finalize_day(sess,sess["today"])
            sess["status"]="done"
        store.save(sess)
        final,n2=ledger_state(run)
        assert final["version"]==original["version"]+1 and n==n2
        assert final["snapshot"]["closed"]==original["snapshot"]["closed"]+original["snapshot"]["today"]
        assert final["snapshot"]["mtm"]==original["snapshot"]["mtm"]
        assert final["snapshot"]["execution_evidence"]==original["snapshot"]["execution_evidence"]
        # A distinct bound run demonstrates legitimate stop with an actual
        # simulated open position, no invented close and no more intents.
        stop_id=uuid4()
        stop=PgPaperCheckpoints(auth,owner,route,saved_revision=selected["snapshot_hash"])
        stop_sess=clone_session(before["snapshot"])
        stop_sess.update(id=str(stop_id),_checkpoint_store=stop)
        stop.save(stop_sess,new=True)
        gb.paper_tick(stop_sess,data,fixture.start+2)
        stop.save(stop_sess,model_contracts=contracts,exchange="NSE")
        assert any(t["open"] for t in stop_sess["today"])
        previous,n=ledger_state(stop_id)
        stop_sess.update(status="interrupted",msg="Stop observed; saved position retained",stop_observed=True)
        stop.save(stop_sess)
        retained,n2=ledger_state(stop_id)
        assert retained["checkpoint_status"]=="interrupted" and n==n2
        assert retained["snapshot"]["today"]==previous["snapshot"]["today"]
        assert retained["snapshot"]["execution_evidence"]==previous["snapshot"]["execution_evidence"]
        # Both adverse legs stop together and a pinned re-entry remains
        # pending for the next completed minute. This is not an open mark.
        pending_case=deepcopy(b)
        pending_case.update(time_stop=0,basket=dict(reentry=1,reentry_mode="asap",on_leg_sl="none"))
        for leg in pending_case["legs"]:
            leg.update(sl=dict(mode="pts",val=1),tp=dict(mode="none"),tg=dict(on=False))
        pending_raw=dict(raw,cases=[pending_case])
        pending_settings=gb.norm_settings(pending_raw)
        digest=sha256(json.dumps(pending_settings,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        with w.workspace(owner) as c:
            picked=save(c,owner,"Pending reentry fixture","N50",pending_raw)
        pending_id=uuid4()
        pending_store=PgPaperCheckpoints(auth,owner,route,saved_revision=picked["snapshot_hash"])
        pending_sess=clone_session(before["snapshot"])
        pending_sess.update(id=str(pending_id),settings=pending_settings,strategy_revision=digest,
                            strategy_id=picked["strategy_id"],_checkpoint_store=pending_store)
        pending_store.save(pending_sess,new=True)
        saw_pending=False;saw_reentry=False;pending_chart=None;pending_item=None;pending_keys=None
        for tick in range(fixture.start+2,fixture.start+7):
            gb.paper_tick(pending_sess,data,tick)
            for trade in pending_sess["today"]:
                if trade["credit_state"]=="modeled_pending_reentry":
                    assert trade["open"] and not any(l["exit_is_mark"] for l in trade["legs"])
                    saw_pending=True
                    prior=ledger_state(pending_id)
                    forged=clone_session(pending_sess)
                    forged["today"][0]["credit_state"]="modeled_open_mark"
                    try:pending_store.save(forged,model_contracts=contracts,exchange="NSE")
                    except ValueError as exc:assert str(exc)=="invalid paper model terminal trace",exc
                    else:raise AssertionError("pending reentry falsely admitted as an open mark")
                    assert pending_store.version==prior[0]["version"] and ledger_state(pending_id)==prior
                if saw_pending and len(trade["legs"])>2 and any(l["exit_is_mark"] for l in trade["legs"]):
                    saw_reentry=True
            pending_store.save(pending_sess,model_contracts=contracts,exchange="NSE")
            if any(t["credit_state"]=="modeled_pending_reentry" for t in pending_sess["today"]):
                assert not pending_sess["execution_evidence"]["open_legs"]
                before_read=ledger_state(pending_id)
                with w.workspace(owner) as c:
                    host=SimpleNamespace(workspace=lambda token:nullcontext((c,owner)))
                    pending_chart=TradingMixin.bound_paper_chart(host,"fixture",{"run_id":str(pending_id)})
                    pending_item=next(x for x in list_runs(c,owner)["items"] if x["run_id"]==str(pending_id))
                assert ledger_state(pending_id)==before_read
                t=pending_chart["paper_lifecycle"]["cases"][0]["trades"][0]
                assert t["state"]=="modeled_pending_reentry" and all(not l["remaining_quantity"] for l in t["legs"])
                pending_keys=(t["trade_id"],[l["leg_id"] for l in t["legs"]])
            if saw_reentry:
                with w.workspace(owner) as c:reentered=read_chart(c,owner,pending_id)["paper_lifecycle"]
                t=reentered["cases"][0]["trades"][0]
                assert t["trade_id"]==pending_keys[0] and [l["leg_id"] for l in t["legs"][:2]]==pending_keys[1]
                assert t["state"]=="modeled_open_mark" and len(t["legs"])>2
                break
        assert saw_pending and saw_reentry
    exercise_expired_paper_release(pools,owner,other,pending_id,pending_store,ledger_state)
    print("PG PAPER TERMINAL TRACE PASS: invalid terminal event/mark/credit state unchanged; partial, mixed, closed and actual pending reentry preserved",flush=True)
    print("PG PAPER PLAIN CAS PASS: initial/model/clock/P&L/evidence mutations rejected; valid diagnostics, EOD relocation and open-position stop preserved",flush=True)
    print("PG PAPER CASE IDENTITY PASS: malformed case index/label rejected before synthetic ledger and plain CAS",flush=True)
    assert [(x["case_index"],x["net"]) for x in both["paper_receipt"]["open_trades"]]==[(0,60),(2,-40)]
    assert mixed["paper_receipt"]["closed_trade_pnl"]==-40 and mixed["paper_receipt"]["open_trade_mtm"]==60
    w.dispose()
    with w.workspace(owner) as c:
        reopened=read_chart(c,owner,run)
        assert reopened["paper_receipt"]==chart["paper_receipt"]
        assert reopened["paper_lifecycle"]["cases"]==chart["paper_lifecycle"]["cases"]
        assert reopened["paper_lifecycle"]["checkpoint_version"]==reopened["version"]
        from gb_backend.strategy.paper_lifecycle import read_paper_lifecycle
        row=dict(c.execute(text("""SELECT snapshot,route_binding,version FROM gb_private.strategy_runs
                             WHERE owner_id=:u AND run_id=:r"""),dict(u=owner,r=run)).mappings().one())
        corrupt=deepcopy(row);corrupt["snapshot"]["execution_evidence"]["committed_markers"][0]["quantity"]+=10
        assert read_paper_lifecycle(c,owner,run,corrupt,reopened["paper_receipt"])["state"]=="unavailable"
        stale=dict(row,version=row["version"]+1)
        assert read_paper_lifecycle(c,owner,run,stale,reopened["paper_receipt"])["state"]=="unavailable"
        assert read_chart(c,owner,run)["paper_lifecycle"]==reopened["paper_lifecycle"]
        item=next(x for x in list_runs(c,owner)["items"] if x["run_id"]==str(run))
        # Use the versions paired to each stored receipt for the reviewed UI.
        both_item=dict(item,version=both["version"])
        mixed_item=dict(item,version=mixed["version"])
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_run_attempts WHERE owner_id=:u AND run_id=:r"),
                         dict(u=owner,r=run)).scalar_one()==0
        assert c.execute(text("SELECT count(*) FROM gb_private.order_intents WHERE owner_id=:u AND strategy_run_id=:r"),
                         dict(u=owner,r=run)).scalar_one()>0
    with w.workspace(other) as c:
        try:read_chart(c,other,run)
        except Denied:pass
        else:raise AssertionError("cross-owner Paper receipt accepted")
    exercise_paper_alert(pools,owner,other,run,reopened)
    fixture.doCleanups()
    assert [g["case_index"] for g in both["paper_lifecycle"]["cases"]]==[0,2]
    assert any(e["kind"]=="partial" for g in both["paper_lifecycle"]["cases"] for t in g["trades"] for l in t["legs"] for e in l["events"])
    exercise_mobile_receipt(both_item,both,mixed_item,mixed,pending_item,pending_chart)
    print("PG PAPER CASE LIFECYCLE PASS: exact case/leg/event IDs, partial/mixed/closed, pending/reentry continuity, no read mutation, corrupt/stale/foreign unavailable, actual mobile",flush=True)
    print("PG PAPER MULTICASE RECEIPT PASS: selected older immutable Library hash, exact normalized input hash, all-case persisted model P&L, RLS, simulated-only ledger and actual mobile view",flush=True)


def exercise_expired_paper_release(pools,owner,other,run,former_store,ledger_state):
    """Owner-confirmed expired-slot route uses the existing versioned Paper CAS.

    The fixture is an actual retained synthetic worker ledger with re-entered
    open marks. Neither interruption, stale worker rejection nor reread may
    change economic evidence or insert a modeled exit.
    """
    from starlette.testclient import TestClient
    from pg_identity import PgIdentity
    from desk_identity_api import create_app
    w=pools["workspace"]
    auth=PgIdentity(pools["identity"],w,market_reader=pools["reader"])
    origin="https://desk.example"
    release="/api/workspace/trading/interrupt"
    stop="/api/workspace/trading/paper/stop"
    runs="/api/workspace/trading/runs"
    initial,initial_ledger=ledger_state(run)
    assert initial["checkpoint_status"]=="running" and not initial["stop_requested"]
    assert any(t["open"] for t in initial["snapshot"]["today"]) and initial_ledger[0]
    version=initial["version"]
    body=dict(run_id=str(run),version=version)
    def current_raw():
        with w.workspace(owner) as c:
            return c.execute(text("SELECT snapshot FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r"),
                dict(u=owner,r=run)).scalar_one()
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as client, \
         TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as stranger:
        for cli,name,uid in ((client,"ci_paper_receipt_owner",owner),(stranger,"ci_paper_receipt_other",other)):
            login=cli.post("/api/auth/login",json=dict(username=name,password="ci-paper-alert-fixture-password"))
            assert login.status_code==200,login.text
            cli.headers["X-GB-Principal"]=str(uid)
        fresh=client.post(release,json=body)
        assert fresh.status_code==400 and fresh.json()["error"]=="recovery_not_available",fresh.text
        foreign=stranger.post(release,json=body)
        assert foreign.status_code==404,foreign.text
        switched=stranger.post(release,json=body,headers={"X-GB-Principal":str(owner)})
        assert switched.status_code==409 and switched.json()["error"]=="profile_session_changed",switched.text
        assert ledger_state(run)==(initial,initial_ledger)
        stopped=client.post(stop,json=dict(run_id=str(run)))
        assert stopped.status_code==200 and stopped.json()["stop_requested"] is True,stopped.text
        assert stopped.json()["worker_acknowledged"] is False
        # Age only the disposable synthetic checkpoint clock: the model
        # snapshot, ledger and run version are unchanged.
        with w.workspace(owner) as c:
            assert c.execute(text("""UPDATE gb_private.strategy_runs
                SET updated_at=clock_timestamp()-interval '181 seconds'
                WHERE owner_id=:u AND run_id=:r AND version=:v"""),
                dict(u=owner,r=run,v=version)).rowcount==1
            receipt_before=read_chart(c,owner,run)
        before,ledger_before=ledger_state(run)
        raw_before=current_raw()
        assert before["version"]==version and before["stop_requested"]
        listed=client.get(runs)
        assert listed.status_code==200,listed.text
        listed=listed.json()
        item=next(x for x in listed["items"] if x["run_id"]==str(run))
        assert item["recovery_candidate"] is True and item["stop_requested"] is True and item["version"]==version
        stale=client.post(release,json=dict(body,version=version+1))
        assert stale.status_code==400 and stale.json()["error"]=="recovery_not_available",stale.text
        assert ledger_state(run)==(before,ledger_before) and current_raw()==raw_before
        result=client.post(release,json=body)
        assert result.status_code==200,result.text
        assert result.json()==dict(run_id=str(run),checkpoint_status="interrupted",version=version+1,
                                    live_orders_enabled=False),result.text
        after,ledger_after=ledger_state(run)
        assert after["checkpoint_status"]=="interrupted" and after["version"]==version+1
        assert after["stop_requested"] and ledger_after==ledger_before
        assert current_raw()==dict(raw_before,status="interrupted",
                msg="Expired worker checkpoint retained for review",recovery_disposition="owner_interrupted_expired")
        with w.workspace(owner) as c:
            receipt_after=read_chart(c,owner,run)
        assert receipt_after["paper_receipt"]==receipt_before["paper_receipt"]
        assert receipt_after["paper_lifecycle"]["cases"]==receipt_before["paper_lifecycle"]["cases"]
        refreshed=client.get(runs)
        assert refreshed.status_code==200,refreshed.text
        refreshed=refreshed.json()
        assert refreshed["paper_capacity"]["active"]==listed["paper_capacity"]["active"]-1
        assert refreshed["paper_capacity"]["available"]==listed["paper_capacity"]["available"]+1
        item=next(x for x in refreshed["items"] if x["run_id"]==str(run))
        assert item["status"]=="interrupted" and item["recovery_candidate"] is False
        again=client.post(release,json=body)
        assert again.status_code==400 and again.json()["error"]=="recovery_not_available",again.text
        try:former_store.stop_requested()
        except RuntimeError as exc:assert str(exc)=="paper checkpoint conflict",exc
        else:raise AssertionError("released worker renewed its previous version")
        assert ledger_state(run)==(after,ledger_after)
    print("PG PAPER EXPIRED SLOT RELEASE PASS: real authenticated owner CAS, fresh/foreign/stale rejected, prior ledger unchanged, capacity released",flush=True)


def exercise_paper_alert(pools,owner,other,run,expected):
    """Actual owner API, exact synthetic ledger and mobile form; no live start."""
    from datetime import datetime,timedelta,timezone
    from uuid import UUID
    from starlette.testclient import TestClient
    from pg_identity import PgIdentity
    from desk_identity_api import create_app
    from gb_backend.database.saved_scan_alerts import SavedScanAlertWorker
    from gb_backend.database.paper_alert_evidence import paper_receipt
    from gb_backend.ai.research_evidence import canonical
    from gb_backend.web.desk.configured_alerts import HTML,JS
    from playwright.sync_api import sync_playwright,expect
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    origin="https://desk.example";scope="/api/workspace/alerts";alerts="/api/workspace/scans/alerts"
    live,legacy=uuid4(),uuid4();w=pools["workspace"]
    # Disposable observation-only row is deliberately not a real Live run,
    # and never touches a broker or any order. Legacy Paper lacks ledger.
    with w.workspace(owner) as c:
        c.execute(text("""INSERT INTO gb_private.strategy_runs(owner_id,run_id,strategy_id,strategy_revision,execution_mode,
            instrument,data_account_id,backup_account_id,execution_account_id,route_binding,dataset_digest,snapshot,status,stop_requested)
            SELECT owner_id,:id,strategy_id,strategy_revision,'live',instrument,data_account_id,backup_account_id,execution_account_id,
                route_binding,dataset_digest,jsonb_build_object('execution_mode','live','source','live_observation_only',
                    'live_orders_enabled',false,'id',CAST(:id AS text)),'interrupted',true
            FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r"""),dict(id=live,u=owner,r=run))
        c.execute(text("""INSERT INTO gb_private.strategy_runs(owner_id,run_id,strategy_id,strategy_revision,execution_mode,
            instrument,data_account_id,backup_account_id,execution_account_id,route_binding,dataset_digest,snapshot,status)
            SELECT owner_id,:id,strategy_id,strategy_revision,'paper',instrument,data_account_id,backup_account_id,execution_account_id,
                route_binding,dataset_digest,(snapshot-'execution_evidence')||jsonb_build_object('id',CAST(:id AS text),
                    'status','done'),'done' FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r"""),dict(id=legacy,u=owner,r=run))
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as client, \
         TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as stranger:
        for cli,name in ((client,"ci_paper_receipt_owner"),(stranger,"ci_paper_receipt_other")):
            login=cli.post("/api/auth/login",json=dict(username=name,password="ci-paper-alert-fixture-password"))
            assert login.status_code==200,login.text
        owner_uid=client.get("/api/auth/me").json()["uid"]
        model_total=expected["paper_receipt"]["total_pnl"]
        threshold=f"{model_total:.2f}"
        definition=dict(name="Paper model threshold fixture",run_id=str(run),operator="gte",threshold=threshold,timeframe="paper_run")
        assert stranger.post(scope+"/create",json=definition).status_code==404
        assert stranger.post(scope+"/create",json=definition,headers={"X-GB-Principal":owner_uid}).status_code==409
        assert client.post(scope+"/create",json=dict(definition,run_id=str(live))).status_code==404
        assert client.post(scope+"/create",json=dict(definition,run_id=str(uuid4()))).status_code==404
        assert client.post(scope+"/create",json=dict(definition,run_id=str(legacy))).status_code==400
        assert client.post(scope+"/create",json=dict(definition,operator="cross_above")).status_code==400
        assert client.post(scope+"/create",json=dict(definition,threshold="NaN")).status_code==400
        # This is the actual Alerts UI and owner API. Browser routes only the
        # exact fixture origin to authenticated local TestClient calls; no network.
        executable=os.environ.get("GB_TEST_CHROMIUM")
        markup='<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,">'+HTML
        markup+='<script>window.quantSession={account:()=>'+json.dumps(owner_uid)+',async request(path,body,signal){const r=await fetch(path,{method:body===undefined?"GET":"POST",headers:{"Content-Type":"application/json","X-GB-Principal":'+json.dumps(owner_uid)+'},body:body===undefined?undefined:JSON.stringify(body),signal});const v=await r.json();if(!r.ok)throw Error(v.error||r.status);return v;}};</script><script>'+JS+';quantConfiguredAlerts.show("alerts");</script>'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,**({"executable_path":executable} if executable else {}))
            try:
                ctx=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
                external=[];errors=[];requests=[]
                def route_handler(rt):
                    req=rt.request;url=req.url
                    if url==origin+"/paper-alert-fixture":
                        rt.fulfill(status=200,content_type="text/html",body=markup);return
                    if not url.startswith(origin+"/api/workspace/"):
                        external.append(url);rt.abort();return
                    path=url[len(origin):]
                    if path not in (scope+"/rules",scope+"/create",alerts+"/set","/api/workspace/trading/runs"):
                        external.append(url);rt.abort();return
                    requests.append((path,req.method,req.post_data_json if req.method=="POST" else None))
                    response=client.request(req.method,path,headers={"X-GB-Principal":owner_uid},
                                            **({"json":req.post_data_json} if req.method=="POST" else {}))
                    rt.fulfill(status=response.status_code,content_type="application/json",body=response.text)
                ctx.route("**/*",route_handler)
                page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)));page.goto(origin+"/paper-alert-fixture")
                page.get_by_text("Configure retained market alerts",exact=True).click()
                form=page.locator("#quantPaperAlertForm")
                expect(form.locator('[name=run_id] option[value="'+str(run)+'"]')).to_have_count(1)
                expect(form.locator('[name=run_id] option[value="'+str(live)+'"]')).to_have_count(0)
                form.locator('[name=paper_name]').fill(definition["name"]);form.locator('[name=run_id]').select_option(str(run))
                form.locator('[name=paper_operator]').select_option("gte");form.locator('[name=paper_threshold]').fill(threshold)
                with page.expect_response(lambda r:r.url.endswith(scope+"/create")) as created:
                    form.get_by_role("button",name="Save and enable Paper rule",exact=True).click()
                assert created.value.ok,created.value.text()
                added=created.value.json();assert added["criteria"]["run_id"]==str(run) and added["enabled"]
                assert requests[-1][2]==definition or any(x[2]==definition for x in requests)
                criteria=added["criteria"];assert criteria["saved_strategy_revision"]==expected["paper_receipt"]["saved_strategy_revision"]
                assert criteria["engine_settings_sha256"]==expected["paper_receipt"]["engine_settings_sha256"]
                item=page.locator("#quantConfiguredAlertRows article").filter(has_text=definition["name"])
                expect(item).to_contain_text("Synthetic Paper run "+str(run))
                assert not any(x["scan_id"]==added["scan_id"] for x in stranger.get(scope+"/rules").json()["items"])
                assert stranger.post(alerts+"/set",json=dict(scan_id=added["scan_id"],digest=added["digest"],enabled=False)).status_code==404
                now=datetime.now(timezone.utc)
                worker=SavedScanAlertWorker(auth,clock=lambda:now)
                worker._owner(owner,now)
                def own_rule():
                    return next(x for x in client.get(scope+"/rules").json()["items"] if x["scan_id"]==added["scan_id"])
                result=own_rule();first=result["positive_receipt"]
                assert first==result["latest"] and first["state"]=="match",result
                assert first["version"]==expected["version"] and first["items"][0]["model_total_pnl"]==threshold
                assert first["checkpoint_receipt_sha256"]==canonical(expected["paper_receipt"])[1]
                assert first["dedup_day"]==first["model_day"] and first["synthetic_only"] and not first["live_orders_enabled"]
                with w.workspace(owner) as c:
                    assert paper_receipt(c,owner,dict(criteria,engine_settings_sha256="0"*64),now)["state"]=="unavailable"
                worker._owner(owner,now+timedelta(minutes=20));assert own_rule()["positive_receipt"]==first
                with w.workspace(owner) as c:
                    saved=c.execute(text("""SELECT receipt FROM gb_private.saved_scan_alert_receipts WHERE scan_id=:id"""),
                        dict(id=UUID(added["scan_id"]))).scalars().all()
                    assert saved==[first]
                    assert c.execute(text("""SELECT count(*) FROM gb_private.broker_run_attempts WHERE run_id=:r"""),
                        dict(r=run)).scalar_one()==0
                page.get_by_role("button",name="Refresh rules and evidence",exact=True).click()
                item.get_by_text("Newest immutable positive receipt",exact=True).click()
                expect(item).to_contain_text(first["checkpoint_receipt_sha256"])
                with page.expect_response(lambda r:r.url.endswith(alerts+"/set")) as disabled:
                    item.get_by_role("button",name="Disable rule",exact=True).click()
                assert disabled.value.ok and not disabled.value.json()["enabled"]
                expect(item).to_contain_text("Disabled")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not external and not errors,(external,errors)
                ctx.close()
            finally:browser.close()
        assert client.post("/api/workspace/scans/archive",json={"scan_id":added["scan_id"]}).status_code==200
    print("CONFIGURED PAPER ALERT PG MOBILE PASS: actual reconciled owner model threshold, exact run/revisions/dataset/version, legacy/live/foreign denied, model-day dedup and mobile select/toggle",flush=True)


def exercise_mobile_receipt(item,both,mixed_item,mixed,pending_item,pending_chart):
    from playwright.sync_api import sync_playwright,expect
    from gb_backend.web.desk.quant_lab_shell import PAPER_REVIEW_HTML,PAPER_REVIEW_JS
    ui=Path(__file__).resolve().parents[1]/"builder/ui/js/00_core.js"
    executable=os.environ.get("GB_TEST_CHROMIUM")
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,**({"executable_path":executable} if executable else {}))
        try:
            ctx=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
            external=[];errors=[]
            ctx.route("**/*",lambda route:(external.append(route.request.url),route.abort())[-1])
            page=ctx.new_page();page.on("pageerror",lambda error:errors.append(str(error)))
            page.set_content('<meta name="viewport" content="width=device-width,initial-scale=1">'+PAPER_REVIEW_HTML)
            page.add_script_tag(content=ui.read_text())
            page.evaluate("""([item,chart])=>{
              window.fixtureItem=item;window.fixtureChart=chart;window.fixtureCalls=[];
              window.quantSession={account:()=> 'owner',async request(path,body){
                fixtureCalls.push(path);
                if(path.endsWith('/runs'))return {items:[fixtureItem],live_orders_enabled:false};
                if(path.endsWith('/templates'))return {items:[],live_orders_enabled:false,warmup_configured:false};
                if(path.endsWith('/chart')&&body.run_id===fixtureItem.run_id)return fixtureChart;
                throw Error('Unexpected operation '+path);
              }};
            }""",[item,both])
            page.add_script_tag(content=PAPER_REVIEW_JS)
            page.evaluate("()=>{document.getElementById('t-paper').hidden=false;quantPaper.bind('owner');quantPaper.show('paper');}")
            button=page.get_by_role("button",name="View stored checkpoint")
            button.click()
            marks=page.locator("#quantRunMarks")
            expect(marks).to_contain_text(both["paper_receipt"]["saved_strategy_revision"])
            expect(marks).to_contain_text(both["paper_receipt"]["engine_settings_sha256"])
            expect(marks).to_contain_text("Total model P&L ₹20.00")
            expect(marks).to_contain_text("Case 1 · Same")
            expect(marks).to_contain_text("Case 3 · Same")
            expect(marks).to_contain_text("₹60.00")
            expect(marks).to_contain_text("−₹40.00")
            expect(marks).to_contain_text("Lifecycle · Case 1 · Same")
            expect(marks).to_contain_text("Lifecycle · Case 3 · Same")
            expect(marks).to_contain_text("partial · 10 × ₹")
            expect(marks).to_contain_text("Terminal mark")
            page.evaluate("([i,r])=>{fixtureItem=i;fixtureChart=r;}",[mixed_item,mixed])
            button.click()
            expect(marks).to_contain_text("Closed trade P&L −₹40.00 · Open trade MTM ₹60.00")
            expect(marks).to_contain_text("Closed model trade")
            page.evaluate("()=>{fixtureChart=structuredClone(fixtureChart);fixtureChart.paper_lifecycle.cases[0].trades[0].legs[0].events[0].quantity+=10;}")
            button.click()
            expect(page.locator("#quantRunEvidenceStatus")).to_contain_text("Stored run unavailable")
            expect(marks).not_to_contain_text("Case-level modeled lifecycle")
            page.evaluate("([i,r])=>{fixtureItem=i;fixtureChart=r;}",[mixed_item,mixed])
            page.evaluate("()=>{fixtureChart=structuredClone(fixtureChart);fixtureChart.paper_receipt.total_pnl=60;}")
            button.click()
            expect(page.locator("#quantRunEvidenceStatus")).to_contain_text("Stored run unavailable")
            expect(marks).not_to_contain_text("Total model P&L")
            page.evaluate("([i,r])=>{fixtureItem=i;fixtureChart=r;quantPaper.bind('owner');quantPaper.show('paper');}",[pending_item,pending_chart])
            button.click()
            expect(marks).to_contain_text("Pending re-entry · no open model legs")
            expect(marks).to_contain_text("Remaining 0")
            assert all(p.endswith(("/runs","/templates","/chart")) for p in page.evaluate("fixtureCalls"))
            assert not errors and not external,(errors,external)
            ctx.close()
        finally:browser.close()
