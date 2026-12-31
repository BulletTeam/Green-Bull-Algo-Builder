"""Disposable PostgreSQL strict Paper ticks honor modeled daily entry cutoff.

Actual saved revision, exact synthetic options and persisted model intents;
no provider feed, external notifications, live claims or real orders.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text
from desk_auth import Denied
from routing_preferences import public
from gb_backend.strategy.pg_strategy_library import save
from gb_backend.strategy.pg_paper_checkpoints import PgPaperCheckpoints,read_run,recovery_candidate,interrupt_expired,list_runs

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from builder.tests import test_daily_portfolio_limits as fixture_module
gb=fixture_module.gb


def exercise_daily_portfolio(pools):
    fixture=fixture_module.DailyPortfolioLimits()
    D,first=fixture.fixture()
    raw=fixture.settings([fixture.basket("Early loss"),dict(on=False),fixture.basket("Later basket","09:24")],
                           **{"from":gb.day_str(first),"to":gb.day_str(first)})
    expected=fixture.run_model(D,raw,light="trades")["trades"]
    assert [(t["case_index"],t["net"]) for t in expected]==[(0,-300)]
    with patch.object(gb,"BASE_TF",1):settings=gb.norm_settings(raw)
    engine_hash=sha256(json.dumps(settings,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    owner,other,account,run=(uuid4() for _ in range(4));w=pools["workspace"]
    for uid,name in ((owner,"ci_daily_portfolio_owner"),(other,"ci_daily_portfolio_other")):
        with pools["identity"].transaction() as c:
            c.execute(text("""INSERT INTO gb_identity.users
               (uid,username,password_hash,password_salt,password_iterations,role)
               VALUES(:u,:n,:z,:z,600000,'trader')"""),dict(u=uid,n=name,z=bytes(32)))
    with pools["account"].transaction() as c:
        c.execute(text("""INSERT INTO gb_private.broker_accounts
              (owner_id,account_id,provider,canonical_account_id,assigned_by,assigned_at)
              VALUES(:u,:a,'groww','CIDAILYPORT',:u,clock_timestamp())"""),dict(u=owner,a=account))
    route=dict(public(dict(data_mode="own",data_account_id=account,backup_account_id=None,
                           execution_account_id=account,revision=1)),source_role="primary",
               scope="saved_default",providers={"data_account_id":"groww","execution_account_id":"groww"})
    with w.workspace(owner) as c:
        selected=save(c,owner,"Daily model cutoff","N50",raw)
        c.execute(text("""INSERT INTO gb_private.execution_safety(owner_id,account_id,max_quantity,max_gross)
              VALUES(:u,:a,1000,1000000)"""),dict(u=owner,a=account))
    auth=SimpleNamespace(paper_worker_workspace=w.workspace,workspaces=w)
    checkpoints=PgPaperCheckpoints(auth,owner,route,saved_revision=selected["snapshot_hash"])
    D._strict_paper=True;D._basket_catalog_strikes=D.strikes.copy()
    sess=dict(id=str(run),name="Daily cutoff model",_uid=str(owner),mode="live",execution_mode="paper",
              execution_eligible=False,live_orders_enabled=False,status="running",now=0,
              settings=settings,closed=[],today=[],open=None,events=[],mtm=[],inst="N50",
              paper_model_revision=gb.PAPER_MODEL_REVISION,
              strategy_id=selected["strategy_id"],strategy_revision=engine_hash,
              replay_data_sha256=gb.replay_dataset_digest(D),
              feed_binding=dict(owner=str(owner),route=route),execution_started_minute=first*1440+560,
              _checkpoint_store=checkpoints)
    contracts=[dict(expiry=gb.day_str(exp),option_type=opt,strike=strike,lot_size=5,tick_size="0.05",
                    groww_symbol="NSE-CIDAILY"+str(i),exchange_token=str(i+10))
               for i,(exp,opt,strike) in enumerate(D.opt)]
    checkpoints.save(sess,new=True)
    with patch.object(gb,"BASE_TF",1),patch.object(gb,"make_feed",side_effect=AssertionError("no provider")), \
         patch.object(gb,"tg_send",side_effect=AssertionError("no notification")), \
         patch.object(gb,"send_alert",side_effect=AssertionError("no notification")):
        for minute in range(561,570):
            gb.paper_tick(sess,D,first*1440+minute)
            checkpoints.save(sess,model_contracts=contracts,exchange="NSE")
    w.dispose()
    with w.workspace(owner) as c:
        retained=read_run(c,owner,run)
        snapshot=retained["snapshot"]
        assert snapshot["saved_strategy_revision"]==selected["snapshot_hash"]
        assert snapshot["strategy_revision"]==engine_hash
        assert [(t["case_index"],t["in"],t["out"],t["net"],t["open"]) for t in snapshot["today"]]==[
            (0,expected[0]["in"],expected[0]["out"],-300,False)]
        evidence=snapshot["execution_evidence"]
        assert evidence["synthetic_only"] and evidence["committed_orders"]==4,evidence
        assert len(evidence["open_legs"])==0 and not retained["live_orders_enabled"]
        intents=c.execute(text("""SELECT model_event FROM gb_private.order_intents
            WHERE owner_id=:u AND strategy_run_id=:r"""),dict(u=owner,r=run)).scalars().all()
        assert len(intents)==4 and all(json.loads(e["trade_key"])[1]==0 for e in intents)
        assert c.execute(text("SELECT count(*) FROM gb_private.broker_run_attempts WHERE owner_id=:u AND run_id=:r"),
                         dict(u=owner,r=run)).scalar_one()==0
        # New marker permits normal expired-candidate selection; simulate
        # only an older version marker in a disposable savepoint. The
        # pre-claim read refuses it and explicit interruption still works.
        nested=c.begin_nested()
        try:
            c.execute(text("""UPDATE gb_private.strategy_runs SET updated_at=clock_timestamp()-interval '10 minutes'
                WHERE owner_id=:u AND run_id=:r"""),dict(u=owner,r=run))
            version=retained["version"]
            assert recovery_candidate(c,owner,run,version)["snapshot"]["paper_model_revision"]==gb.PAPER_MODEL_REVISION
            c.execute(text("""UPDATE gb_private.strategy_runs SET snapshot=snapshot-'paper_model_revision'
                WHERE owner_id=:u AND run_id=:r"""),dict(u=owner,r=run))
            item=next(x for x in list_runs(c,owner)["items"] if x["run_id"]==str(run))
            assert item["recovery_candidate"] and item["recovery_blocker"]=="paper_model_revision_incompatible"
            before=read_run(c,owner,run)
            try:recovery_candidate(c,owner,run,version)
            except Denied as exc:assert str(exc)=="paper_model_revision_incompatible"
            else:raise AssertionError("legacy affected model recovery accepted")
            assert read_run(c,owner,run)==before
            old_candidate=recovery_candidate(c,owner,run,version,allow_owner_interrupt=True)["snapshot"]
            assert {k:v for k,v in old_candidate.items() if not k.startswith("_")}==before["snapshot"]
            interrupt_expired(c,owner,run,version)
            old=read_run(c,owner,run)["snapshot"]
            assert old["status"]=="interrupted"
            for key in ("today","closed","events","execution_evidence","saved_strategy_revision","strategy_revision"):
                assert old[key]==before["snapshot"][key]
        finally:nested.rollback()
        print("PG PAPER MODEL REVISION FENCE PASS: exact new marker compatible, legacy affected denied pre-claim, owner interrupt retains all modeled evidence",flush=True)
    with w.workspace(other) as c:
        try:read_run(c,other,run)
        except Denied:pass
        else:raise AssertionError("cross-owner daily model receipt accepted")
    print("PG DAILY PORTFOLIO LIMIT PASS: selected saved revision; strict modeled loss closed; later case never entered or created a simulated intent; exact owner receipt",flush=True)
