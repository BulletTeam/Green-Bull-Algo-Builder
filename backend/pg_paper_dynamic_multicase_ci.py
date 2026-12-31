"""Real disposable PgPaperCheckpoints dynamic model receipt; no broker."""
from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import patch
from sqlalchemy import text
from desk_auth import Denied
from routing_preferences import public
from gb_backend.strategy.pg_strategy_library import save
from gb_backend.strategy.pg_paper_checkpoints import (PgPaperCheckpoints,read_run,read_chart,recovery_candidate)
from gb_backend.execution.model_order_projection import model_orders
from test_multicase_model_rehearsal import MulticaseModelRehearsalTests,gb


def exercise_dynamic_paper_multicase(pools):
    fixture=MulticaseModelRehearsalTests();fixture.setUp()
    data,settings=fixture.D,fixture.settings
    with patch.object(gb,"BASE_TF",1):
        assert gb.norm_settings(settings)==settings
    engine_hash=sha256(json.dumps(settings,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    owner,other,account,run=(uuid4() for _ in range(4));w=pools["workspace"]
    for uid,name in ((owner,"ci_paper_dynamic_owner"),(other,"ci_paper_dynamic_other")):
        with pools["identity"].transaction() as c:
            c.execute(text("""INSERT INTO gb_identity.users(uid,username,password_hash,password_salt,password_iterations,role)
             VALUES(:u,:n,:z,:z,600000,'trader')"""),dict(u=uid,n=name,z=bytes(32)))
    with pools["account"].transaction() as c:
        c.execute(text("""INSERT INTO gb_private.broker_accounts(owner_id,account_id,provider,canonical_account_id,assigned_by,assigned_at)
             VALUES(:u,:a,'groww','CIPAPERDYNAMIC',:u,clock_timestamp())"""),dict(u=owner,a=account))
    route=dict(public(dict(data_mode="own",data_account_id=account,backup_account_id=None,execution_account_id=account,revision=1)),
        source_role="primary",scope="saved_default",providers={"data_account_id":"groww","execution_account_id":"groww"})
    with w.workspace(owner) as c:
        selected=save(c,owner,"Dynamic selected revision","N50",settings)
        c.execute(text("""INSERT INTO gb_private.execution_safety(owner_id,account_id,max_quantity,max_gross)
              VALUES(:u,:a,1000,100000000)"""),dict(u=owner,a=account))
    auth=SimpleNamespace(paper_worker_workspace=w.workspace,workspaces=w)
    store=PgPaperCheckpoints(auth,owner,route,saved_revision=selected["snapshot_hash"])
    sess=dict(id=str(run),name="Dynamic saved Paper",_uid=str(owner),mode="live",execution_mode="paper",
        execution_eligible=False,live_orders_enabled=False,status="running",now=0,
        settings=deepcopy(settings),closed=[],today=[],open=None,events=[],mtm=[],inst="N50",
        strategy_id=selected["strategy_id"],strategy_revision=engine_hash,replay_data_sha256=gb.replay_dataset_digest(data),
        feed_binding=dict(owner=str(owner),route=route),execution_started_minute=fixture.te,
        feed_day=fixture.te//1440,paper_model_revision=gb.PAPER_MODEL_REVISION,_checkpoint_store=store)
    contracts=fixture.scope["contracts"]
    store.save(sess,new=True)
    previous_ids=set();counts=[]
    with patch.object(gb,"make_feed",side_effect=AssertionError("no broker feed")), \
         patch.object(gb,"tg_send",side_effect=AssertionError("no external notification")), \
         patch.object(gb,"send_alert",side_effect=AssertionError("no external notification")):
        for offset in range(1,5):
            now=fixture.te+offset
            gb.paper_tick(sess,data,now)
            expected=fixture.snapshot(offset)
            assert sess["today"]==expected["today"],(offset,sess["today"],expected["today"])
            store.save(sess,model_contracts=contracts,exchange="NSE")
            canonical=model_orders(run,dict(now=now,execution_started_minute=fixture.te,
                          closed=[],today=expected["today"]),contracts,"NSE")
            with w.workspace(owner) as c:
                persisted=read_run(c,owner,run)
                chart=read_chart(c,owner,run);receipt=chart["paper_receipt"]
                ids=set(c.execute(text("""SELECT request_id FROM gb_private.order_intents
                    WHERE owner_id=:u AND strategy_run_id=:r"""),dict(u=owner,r=run)).scalars().all())
                assert ids==set(canonical) and previous_ids<=ids,(offset,ids,set(canonical))
                assert receipt["state"]=="reconciled_model_receipt",receipt
                assert receipt["total_pnl"]==sess["mtm"][-1][1]
                assert receipt["saved_strategy_revision"]==selected["snapshot_hash"] and receipt["engine_settings_sha256"]==engine_hash
                assert persisted["snapshot"]["today"]==expected["today"]
                assert persisted["snapshot"]["execution_evidence"]["synthetic_only"] and not chart["live_orders_enabled"]
                assert c.execute(text("SELECT count(*) FROM gb_private.broker_run_attempts WHERE owner_id=:u AND run_id=:r"),
                                 dict(u=owner,r=run)).scalar_one()==0
            counts.append(len(ids));previous_ids=ids
            if offset==2:
                # Reopen the exact retained DB checkpoint using a fresh store
                # and pool. The first postclaim model tick must reconcile the
                # preceding persisted synthetic events before committing new.
                with w.workspace(owner) as c:
                    c.execute(text("UPDATE gb_private.strategy_runs SET updated_at=clock_timestamp()-interval '10 minutes' WHERE owner_id=:u AND run_id=:r"),
                              dict(u=owner,r=run))
                    row=recovery_candidate(c,owner,run,persisted["version"])
                w.dispose()
                store=PgPaperCheckpoints(auth,owner,route)
                sess=dict(row["snapshot"],_uid=str(owner),_checkpoint_store=store)
                sess["_prev"]={gb._tkey(t):(bool(t["open"]),gb.paper_progress_count(t)) for t in sess["today"]}
                store.claim_recovery(sess,row["version"])
                assert store.recovery_pending
            elif offset==3:
                assert not store.recovery_pending and sess["checkpoint_reconciliation"]["state"]=="verified_model_ledger"
    assert counts==[8,11,12,12],counts
    with w.workspace(owner) as c:
        final=read_run(c,owner,run)["snapshot"]
        trades={t["case_index"]:t for t in final["today"]}
        for ci,transition in ((0,"roll"),(2,"reentry")):
            legs=trades[ci]["legs"]
            child=next(l for l in legs if l["model_leg_transition"]==transition)
            parent=legs[child["model_leg_parent_index"]]
            assert not parent["exit_is_mark"] and child["entry_minute"]>=parent["exit_minute"]
    with w.workspace(other) as c:
        try:read_run(c,other,run)
        except Denied:pass
        else:raise AssertionError("foreign dynamic Paper receipt accessible")
    print("PG DYNAMIC MULTICASE PAPER PASS: exact selected revision, actual canonical roll/hedge/partial/reentry events 8→11→12→12, recovered prefix no duplicate, all-case P&L, RLS, zero broker attempts",flush=True)
