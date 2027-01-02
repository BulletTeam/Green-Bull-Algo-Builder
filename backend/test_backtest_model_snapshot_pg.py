"""Actual disposable PostgreSQL model snapshot retention proof.

The existing derivative suite must have imported its exact reviewed central
N50 2026-10-13 fixture before this helper runs. No provider or public route.
"""
from datetime import date
from hashlib import sha256
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from desk_auth import Denied
from gb_backend.database import builder_history as history
from gb_backend.strategy import backtest_model_snapshot as codec
from gb_backend.strategy import pg_backtest_model_snapshots as store
from gb_backend.strategy.pg_strategy_library import archive, save


def _reject(fn, types=(ValueError,DBAPIError,Denied)):
    try:
        fn()
    except types:
        return
    raise AssertionError("model snapshot invalid operation succeeded")


def exercise_model_snapshot_storage(pools,admin):
    """Run after exercise_derivatives on the same isolated CI cluster only."""
    import sys
    from pathlib import Path
    import os
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GB_PG_DISPOSABLE")!="yes":
        raise RuntimeError("disposable CI cluster required")
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
    import algo_builder as engine
    workspace=pools["workspace"]
    reader=pools["reader"]
    with pools["identity"].transaction() as c:
        users=dict(c.execute(text("SELECT username,uid FROM gb_identity.users WHERE username IN ('alice','bob')")).all())
    owner,other=users["alice"],users["bob"]
    assert isinstance(owner,UUID) and isinstance(other,UUID)
    day="2026-10-13"
    scope=dict(instrument="N50",first=day,last=day)
    clock=date(2026,12,6)
    def source():
        return history._automatic_history(reader,scope,date.fromisoformat(day),date.fromisoformat(day),clock)
    data,receipt=source()
    assert data is not None and receipt["calendar_verified"] and receipt["spot_rows"]==375
    # Real canonical source receipt and actual shared engine model, not
    # model-derived source identity or synthetic transport.
    from gb_backend.database.reference_plans import canonical
    coverage_keys={"calendar_verified","source_policy","reviewed_open_dates","calendar_evidence",
                   "reviewed_spot_minutes","excluded_outside_reviewed_session",
                   "excluded_spot_outside_reviewed_session","gaps"}
    assert receipt["dataset_sha256"]==sha256(canonical(dict(data,coverage={
        k:receipt[k] for k in coverage_keys if k in receipt})).encode()).hexdigest()
    settings={"general":{"from":day,"to":day,"tf":1,"win_from":"09:15","win_to":"09:20","sqoff":"09:25"},
              "ind":{},"cases":[{"trigger":"time","entry_time":"09:16","action":"BUY","opt":"CE",
              "entry":[],"exit":[],"strike":{"mode":"offset","off":0},
              "sl":{"mode":"none"},"tp":{"mode":"none"},"time_stop":1}]}
    with workspace.workspace(owner) as c:
        saved=save(c,owner,"PG model snapshot fixture","N50",settings)
    from pg_identity import PgIdentity
    from test_long_backtest_http import exercise_long_http_contract
    # Disposable fixture only: isolate earlier deliberately throttled login
    # attempts. The test-only capability never admits a job without a worker.
    with pools["identity"].transaction() as c:
        c.execute(text("DELETE FROM gb_identity.attempts"))
    test_auth=PgIdentity(pools["identity"],workspace,pools["account"],bytes(32),market_reader=reader)
    exercise_long_http_contract(test_auth,"https://desk.example",
        dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"]),scope)
    with pools["identity"].transaction() as c:
        c.execute(text("DELETE FROM gb_identity.attempts"))
    binding=dict(owner_id=str(owner),strategy_id=saved["strategy_id"],
                 snapshot_hash=saved["snapshot_hash"],
                 engine_sha256=sha256(Path(engine.__file__).read_bytes()).hexdigest(),**scope)
    previous=engine.BASE_TF
    old_src,old_adv=dict(engine.SRC_CACHE),dict(engine.ADV_CACHE)
    engine.BASE_TF=1
    try:
        model=history.builder_input(data,engine)
        expected=engine.replay_dataset_digest(model)
        assert expected!=receipt["dataset_sha256"]
        options=dict(payload_budget=1024*1024,frame_budget=1024,capacity_admitted=True)
        def begin(b=binding,r=receipt,opts=options):
            return store.begin(workspace,owner,r,b,expected,**opts)
        # Private quota/counter relations have default owner-only ACLs, and
        # are inaccessible to ordinary scoped users. pg_dump restore must
        # preserve this canonical representation without fingerprint changes.
        for table in ("model_snapshot_quota","model_snapshot_owner_usage","model_snapshot_attempt_usage"):
            def read_private():
                with workspace.workspace(owner) as c:
                    c.execute(text(f"SELECT count(*) FROM gb_private.{table}"))
            _reject(read_private,(DBAPIError,))
        with admin.begin() as c:
            assert c.execute(text("""SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname=\'gb_private\' AND c.relname IN (\'model_snapshot_quota\',\'model_snapshot_owner_usage\',\'model_snapshot_attempt_usage\')
                AND c.relacl IS NULL""")).scalar_one()==3
        # Migration cannot allocate storage by default. Explicit test-only
        # quota config uses the disposable admin connection, never runtime.
        _reject(begin,(DBAPIError,))
        _reject(lambda:begin(opts=dict(options,capacity_admitted=False)),(ValueError,))
        with admin.begin() as c:
            c.execute(text("""UPDATE gb_private.model_snapshot_quota SET global_bytes=67108864,
                owner_bytes=67108864,global_attempts=3,owner_attempts=3 WHERE singleton"""))
        attempt=begin()
        assert store.get_published(workspace,owner,receipt,binding) is None
        with workspace.workspace(owner) as c:
            assert c.execute(text('SELECT count(*) FROM gb_private.model_snapshot_attempts')).scalar_one()==0
            store._scope_attempt(c,attempt)
            assert c.execute(text('SELECT count(*) FROM gb_private.model_snapshot_attempts')).scalar_one()==1
        frames=[]
        manifest=codec.stage_model_snapshot(model,receipt,binding,expected,
            lambda f,p:frames.append((f,p)),lambda:frames.clear(),
            max_rows=receipt["option_rows"],max_series=receipt["option_contracts"],
            max_payload_bytes=options["payload_budget"],frame_rows=128)
        assert len(frames)>1 and manifest.payload_bytes>0
        for i in range(0,len(frames),store.PAGE):
            store.append_frames(workspace,owner,attempt,receipt,binding,frames[i:i+store.PAGE])
        _reject(lambda:store.append_frames(workspace,owner,attempt,receipt,binding,frames[:1]),(DBAPIError,))
        # A partial stage cannot freeze or leak into published readers.
        incomplete=begin()
        store.append_frames(workspace,owner,incomplete,receipt,binding,frames[:1])
        _reject(lambda:store.freeze(workspace,owner,incomplete,receipt,binding,manifest),(DBAPIError,))
        _reject(lambda:store.publish(workspace,owner,incomplete,receipt,binding,
            recheck_receipt=lambda:source()[1]))
        # Tamper payload using the raw internal owner role: metadata can only
        # remain private; independent persisted frame verification catches it.
        tampered=begin()
        with workspace.workspace(owner) as c:
            store._scope_attempt(c,tampered)
            f,p=frames[0]
            bad=bytes([p[0]^1])+p[1:]
            c.execute(text("""INSERT INTO gb_private.model_snapshot_frames(owner_id,attempt_id,ordinal,payload,packed_sha256)
                VALUES(:u,:a,:o,:p,:h)"""),dict(u=owner,a=tampered,o=f.ordinal,p=bad,h=sha256(bad).hexdigest()))
        for i in range(1,len(frames),store.PAGE):
            store.append_frames(workspace,owner,tampered,receipt,binding,frames[i:i+store.PAGE])
        store.freeze(workspace,owner,tampered,receipt,binding,manifest)
        _reject(lambda:store.publish(workspace,owner,tampered,receipt,binding,
            recheck_receipt=lambda:source()[1]))
        # Reservations include failed attempts until explicit maintenance.
        _reject(begin,(DBAPIError,))
        assert store.get_published(workspace,owner,receipt,binding) is None
        store.freeze(workspace,owner,attempt,receipt,binding,manifest)
        store.freeze(workspace,owner,attempt,receipt,binding,manifest)
        _reject(lambda:store.append_frames(workspace,owner,attempt,receipt,binding,frames[:1]),(DBAPIError,))
        stale=dict(receipt,dataset_sha256="e"*64)
        _reject(lambda:store.publish(workspace,owner,attempt,receipt,binding,recheck_receipt=lambda:stale))
        assert store.get_published(workspace,owner,receipt,binding) is None
        seen=[]
        def recheck():
            current=source()[1]; seen.append(current)
            return current
        published=store.publish(workspace,owner,attempt,receipt,binding,recheck_receipt=recheck)
        assert seen==[receipt] and published.attempt_id==attempt
        assert published.manifest==manifest
        assert store.publish(workspace,owner,attempt,receipt,binding,recheck_receipt=recheck).attempt_id==attempt
        reopened=store.get_published(workspace,owner,source()[1],binding)
        assert reopened.attempt_id==attempt and reopened.manifest==manifest
        assert codec.verify_model_snapshot(reopened.manifest,receipt,binding,reopened.fetch_frame)==expected
        # Real owner RLS and immutable ACL; no cross-owner payload access.
        for table in ("model_snapshot_attempts","model_snapshot_frames","model_snapshot_frozen","model_snapshot_seals"):
            with workspace.workspace(other) as c:
                assert c.execute(text(f"SELECT count(*) FROM gb_private.{table}")).scalar_one()==0
            def mutate():
                with workspace.workspace(owner) as c:
                    c.execute(text(f"DELETE FROM gb_private.{table} WHERE owner_id=:u"),dict(u=owner))
            _reject(mutate,(DBAPIError,))
        assert store.get_published(workspace,owner,stale,binding) is None
        assert store.get_published(workspace,owner,receipt,dict(binding,engine_sha256="d"*64)) is None
        _reject(lambda:store.get_published(workspace,other,receipt,binding))
        # Existing shared engine reconstruction, exact reports and charts.
        from gb_backend.strategy.backtest_model_archive import CompressedOptionPrices
        rebuilt=engine.Data()
        rebuilt._bars,rebuilt._cache={},{}
        rebuilt.t,rebuilt.o,rebuilt.h,rebuilt.l,rebuilt.c,rebuilt.v=codec.read_snapshot_spot(
            manifest,receipt,binding,reopened.fetch_frame)
        rebuilt.opt_liq,rebuilt.opt_contract_lot,rebuilt.strikes={},{},{}
        rebuilt.exp_lot,rebuilt.exp_range=dict(manifest.expiry_lots),dict(manifest.expiry_ranges)
        def prices():
            for descriptor,parts in codec.iter_snapshot_series(manifest,receipt,binding,reopened.fetch_frame):
                rebuilt.opt_liq[descriptor.key]=(parts[5],parts[6],1)
                rebuilt.opt_contract_lot[descriptor.key]=descriptor.lot
                yield descriptor.key,parts[:5]
        rebuilt.opt=CompressedOptionPrices(prices())
        engine._spot_finish(rebuilt,lambda *a:None,view=True)
        rebuilt.base=1
        engine._opt_finish(rebuilt,lambda *a:None)
        assert engine.replay_dataset_digest(rebuilt)==expected
        a,b=engine.clean(engine.backtest(model,settings)),engine.clean(engine.backtest(rebuilt,settings))
        assert a["trades"] and canonical(a)==canonical(b)
        assert canonical(engine.completed_backtest_charts(model,settings,a))==canonical(
            engine.completed_backtest_charts(rebuilt,settings,b))
        from test_backtest_source_snapshot_pg import exercise_source_snapshot_pipeline
        exercise_source_snapshot_pipeline(pools,admin,owner,saved,settings,scope,engine,model)
    finally:
        engine.BASE_TF=previous
        engine.SRC_CACHE.clear();engine.SRC_CACHE.update(old_src)
        engine.ADV_CACHE.clear();engine.ADV_CACHE.update(old_adv)
        with workspace.workspace(owner) as c:
            archive(c,owner,saved["strategy_id"],saved["visibility_revision"])
    _reject(lambda:store.get_published(workspace,owner,receipt,binding),(Denied,))
    print("PRIVATE MODEL SNAPSHOT PG PASS: canonical central source, persisted frames, freeze, independent digest, exact publication, owner RLS, actual shared engine/chart parity",flush=True)
