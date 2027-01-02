"""GB-09-09 real PostgreSQL workspace acceptance; no broker or live data."""
from datetime import date,timedelta
import hashlib
import json
from uuid import uuid4
from unittest.mock import patch
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from gb_backend.database import builder_history as h
from gb_backend.database import private_upstox_backtest
from gb_backend.database.derivative_plans import wall_timestamp


def exercise_completed_backtest(auth,reader,post,alice,bob,client):
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
    import algo_builder as engine
    day="2025-10-01";expiry="2025-10-02"
    minute=engine.day_int(day)*1440+555
    ts,_=wall_timestamp(minute)
    col=lambda x:str(x)
    spot=[dict(minute=minute+i,open="24000",high="24002",low="23998",close="24001",volume=100)
          for i in range(375)]
    # PG loader explicitly withholds >2**53 source counts rather than
    # converting to a rounded model float or falsely observed zero.
    spot[4]["volume"]=2**53+1
    options=[]
    for i in range(375):
        px=100 if i<20 else 102
        options.append(dict(series_id="a"*64,ts=ts+i*60,trade_day=day,open=col(px),
            high=col(px+1),low=col(px-1),close=col(px),volume=2**53+1 if i==4 else 1000,oi=2**53+1 if i==4 else 1000,
            volume_zero_ambiguous=False,oi_zero_ambiguous=False))
    data=dict(scope={"instrument":"N50","first":day,"last":day,"spot_source":"legacy_gb_spot","option_archive":"upstox_option"},
        spot=spot,contracts=[dict(series_id="a"*64,expiry=expiry,option_type="CE",strike="24000",lot_size=65)],
        options=options)
    data,receipt=h._dataset_receipt(data["scope"],spot,data["contracts"],options,reviewed_open_dates=[day])
    settings=dict(general=dict(tf=1,win_from="09:20",sqoff="09:35",max_trades=1,slip=0.0,brokerage=0,charges_pct=0),
        ind={},cases=[dict(on=True,trigger="time",entry_time="09:20",entry=[],exit=[],action="BUY",opt="CE",
                         sl={"mode":"none","val":0},tp={"mode":"none","val":0})])
    saved=post(alice,"/api/workspace/strategies/save",dict(name="Persist completed run fixture",instrument="N50",settings=settings))
    scope={k:saved[k] for k in ("strategy_id","snapshot_hash")}
    request_scope=dict(scope,archive_source="existing_archive",archive_end=day)
    base="/api/workspace/backtest/"
    # Synthetic observations, actual pricing/evaluation/receipt/chart code,
    # actual authenticated API + migrated PostgreSQL. No provider requests.
    def eligibility(*args,**kwargs):
        assert kwargs["eligibility_counts"] is True
        assert kwargs["expiry_scope"]==(date.fromisoformat(day)-timedelta(days=h.MAX_DAYS-1),date.fromisoformat(day))
        return data["contracts"],{(date.fromisoformat(day),data["contracts"][0]["series_id"]):375}
    with patch.object(auth,"market_reader",reader),patch.object(private_upstox_backtest,"route",return_value=None), \
         patch("gb_backend.database.market_inspector.calendar_rows",return_value={}), \
         patch("gb_backend.market_data.chart_sessions.reviewed_calendar_day",
               side_effect=lambda _,segment,d:dict(status="open",spans=[[555,930]]) if d==day else dict(status="closed",spans=[])), \
         patch.object(h,"_option_rows",side_effect=eligibility), \
         patch.object(h,"_spot_rows",return_value=spot), \
         patch.object(h,"_automatic_history",return_value=(data,receipt)) as read, \
         patch.object(engine,"backtest",wraps=engine.backtest) as evaluate:
        assert post(alice,base+"reports",scope)["items"]==[]
        coverage=post(alice,base+"coverage",request_scope)
        assert coverage["state"]=="verified" and coverage["max_days"]==1,coverage
        assert "_full_window_candidate" not in coverage
        assert read.call_count==evaluate.call_count==1
        request=dict(request_scope,days=1,coverage_token=coverage["coverage_token"],run_id=str(uuid4()))
        first=post(alice,base+"saved",request)
        assert read.call_count==evaluate.call_count==2,(read.call_count,evaluate.call_count)
        assert first["dataset"]["dataset_sha256"]==coverage["dataset_sha256"]
        assert "_full_window_candidate" not in first and "_completed_charts" not in first
        assert post(alice,base+"saved",request)==first
        assert read.call_count==evaluate.call_count==2
        post(bob,base+"saved",dict(request,run_id=str(uuid4())),404)
        assert read.call_count==evaluate.call_count==2
        assert first["backtest_performed"] and first["run_id"]==request["run_id"],first
        a=first["result"]["stats"]["all"]
        assert a["net"]==130,a
        assert first["result"]["trades"][0]["liquidity"]["volume"] is None
        assert first["result"]["trades"][0]["liquidity"]["oi"] is None
        assert first["input_snapshot"]==settings
        saved_raw=first["input_snapshot_canonical_json"]
        assert hashlib.sha256(saved_raw.encode()).hexdigest()==saved["snapshot_hash"]
        assert type(json.loads(saved_raw)["general"]["slip"]) is float
        assert first["result"]["report"]["coverage_certified"] is False
        exact=first["result"]["report"]
        raw=exact["settings_canonical_json"]
        assert hashlib.sha256(raw.encode("utf-8")).hexdigest()==exact["settings_sha256"]
        assert json.loads(raw)==exact["settings"] and type(json.loads(raw)["general"]["slip"]) is float
        assert first["execution_eligible"] is False and first["live_orders_enabled"] is False
        charts=post(alice,base+"report/chart",dict(run_id=request["run_id"],trade_index=0,leg_index=0))
        assert charts["spot"] and charts["prem"] and charts["marks"]["prem"]
        assert any(v["v"] is None for v in charts["vol"])
        # A distinct completion ID cannot overwrite the earlier report.
        second=post(alice,base+"saved",dict(request,run_id=str(uuid4())))
        assert second["run_id"]!=first["run_id"]
        assert read.call_count==evaluate.call_count==3
        assert len(post(alice,base+"reports",scope)["items"])==2
        print("FRESH FULL-WINDOW BACKTEST REUSE PG PASS: preview + Run two actual shared evaluations, identical digest, persisted replay without recompute",flush=True)
    # New authenticated HTTP session, no recompute, private even if revision shared.
    with client() as reopened,patch.object(engine,"backtest",side_effect=AssertionError("must not rerun")), \
         patch.object(h,"saved_backtest_availability",side_effect=AssertionError("must not re-read archive")):
        assert reopened.post("/api/auth/login",json={"username":"alice","password":"ci-fixture-password-123"}).status_code==200
        restored=post(reopened,base+"report",{"run_id":first["run_id"]})
        assert restored==first, (restored.keys(),first.keys())
        restored_receipt=restored["result"]["report"]
        assert restored_receipt["settings_canonical_json"]==raw
        assert hashlib.sha256(restored_receipt["settings_canonical_json"].encode()).hexdigest()==restored_receipt["settings_sha256"]
        assert post(reopened,base+"report/chart",dict(run_id=first["run_id"],trade_index=0,leg_index=0))==charts
        assert post(reopened,base+"saved",request)==first
        post(reopened,base+"saved",dict(request,days=2),400)
        post(bob,base+"report",{"run_id":first["run_id"]},404)
        post(bob,base+"report/chart",dict(run_id=first["run_id"],trade_index=0,leg_index=0),404)
        assert post(bob,base+"reports",scope)["items"]==[]
    # Independently rebuild the synthetic supplied archive, not from the retained
    # result/chart, and verify the exact receipt after actual PostgreSQL reopen.
    rr=restored["result"]
    assert restored["input_snapshot_canonical_json"]==saved_raw
    independent=h.builder_input(data,engine)
    rerun=engine.reproduce_backtest_export(independent,restored,instrument="N50")
    assert rerun["stats"]["all"]["net"]==130 and rerun["trades"]==rr["trades"]
    with patch.object(engine,"BASE_TF",independent.base):
        replay_charts=engine.completed_backtest_charts(independent,json.loads(raw),rerun)
    assert replay_charts["0:0"]==charts
    print("CANONICAL BACKTEST PG PASS: exact producer settings bytes survived persisted report, fresh owner session, and independent supplied-archive model replay",flush=True)
    # The real owner RLS, role grants and no-update contract, independently of HTTP.
    from uuid import UUID
    owner=UUID(alice.get("/api/auth/me").json()["uid"])
    stranger=UUID(bob.get("/api/auth/me").json()["uid"])
    with auth.workspaces.workspace(owner) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.completed_backtest_reports WHERE strategy_id=:s"),{"s":UUID(scope["strategy_id"])}).scalar_one()==2
    with auth.workspaces.workspace(stranger) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.completed_backtest_reports WHERE strategy_id=:s"),{"s":UUID(scope["strategy_id"])}).scalar_one()==0
    # Leave the pre-existing CI Library fixture's active list unchanged.
    post(alice,"/api/workspace/strategies/archive",{"strategy_id":saved["strategy_id"],"visibility_revision":saved["visibility_revision"]})
    print("COMPLETED BACKTEST PASS: actual engine P/L 130, immutable report/input/chart, retry, separate runs, new owner session, RLS and no rerun",flush=True)


def exercise_core_100_upgrade(engine):
    """Rollback-only test at the actual predecessor with a populated Library."""
    from alembic.migration import MigrationContext
    from gb_backend.strategy.pg_strategy_library import save, export_owned
    from gb_backend.strategy.pg_backtest_reports import list_owned,read_owned,read_chart
    from pg_migrate import config_for,migrate
    from alembic import command
    from gb_backend.database.chart_drawing_history import list_owned as drawing_refs,inspect as inspect_drawing,retain as retain_drawing
    from desk_auth import Denied

    owner=uuid4();instrument=uuid4();stranger=uuid4()
    settings=dict(general={"tf":5},ind={},cases=[])
    with engine.connect() as c:
        tx=c.begin()
        try:
            assert MigrationContext.configure(c).get_current_revision()=="core_100"
            c.execute(text("""INSERT INTO gb_identity.users
                (uid,username,password_hash,password_salt,password_iterations,role)
                VALUES(:u,'upgrade_fixture',:z,:z,600000,'trader')"""),
                dict(u=owner,z=bytes(32)))
            c.execute(text("SET LOCAL ROLE gb_core_runtime"))
            c.execute(text("SELECT set_config('gb.user_id',:u,true)"),dict(u=str(owner)))
            saved=save(c,owner,"Before 101","N50",settings)
            before=export_owned(c,owner,saved["strategy_id"])
            # Upgrade the disposable rollback-only DB through the real
            # Core106 multicase-journal predecessor before adding chart history.
            c.execute(text("RESET ROLE"))
            command.upgrade(config_for("core",connection=c),"core_106")
            assert MigrationContext.configure(c).get_current_revision()=="core_106"
            c.execute(text("SET LOCAL ROLE gb_core_runtime"))
            c.execute(text("SELECT set_config('gb.user_id',:u,true)"),dict(u=str(owner)))
            c.execute(text("""INSERT INTO gb_private.chart_drawings(owner_id,instrument_id,revision,drawings)
                VALUES(:u,:i,3,CAST(:d AS jsonb))"""),dict(u=owner,i=instrument,d=json.dumps([dict(kind="horizontal",anchors=[dict(time_ms=1767225600000,price=123)])])))
            c.execute(text("RESET ROLE"))
            command.upgrade(config_for("core",connection=c),"core_107")
            assert MigrationContext.configure(c).get_current_revision()=="core_107"
            c.execute(text("SET LOCAL ROLE gb_core_runtime"))
            c.execute(text("SELECT set_config('gb.user_id',:u,true)"),dict(u=str(owner)))
            assert export_owned(c,owner,saved["strategy_id"])==before
            assert before["settings"]==settings
            assert list_owned(c,owner,saved["strategy_id"],saved["snapshot_hash"])=={"items":[],"truncated":False}
            # Legacy current chart stays readable, but revision 1/2 never
            # becomes invented history; the new table starts empty.
            assert c.execute(text("SELECT count(*) FROM gb_private.chart_drawing_revisions")).scalar_one()==0
            refs=drawing_refs(c,owner);assert len(refs)==1 and refs[0]["instrument_id"]==str(instrument) and refs[0]["revision"]==3
            original=inspect_drawing(c,owner,refs[0])
            assert original["drawings"][0]["anchors"][0]["price"]==123
            try:inspect_drawing(c,owner,dict(refs[0],revision=2));raise AssertionError("Invented prior chart revision")
            except Denied:pass
            legacy=c.execute(text("""SELECT revision,drawings,updated_at FROM gb_private.chart_drawings
                WHERE owner_id=:u AND instrument_id=:i"""),dict(u=owner,i=instrument)).mappings().one()
            retain_drawing(c,owner,instrument,legacy)
            assert c.execute(text("SELECT count(*) FROM gb_private.chart_drawing_revisions")).scalar_one()==1
            assert inspect_drawing(c,owner,refs[0])==original
            for sql in ("UPDATE gb_private.chart_drawing_revisions SET drawings='[]'::jsonb WHERE false",
                        "DELETE FROM gb_private.chart_drawing_revisions WHERE false"):
                try:
                    with c.begin_nested():c.execute(text(sql))
                    raise AssertionError("Chart history mutation permitted")
                except DBAPIError:pass
            # Real populated core107 -> core108 upgrade, in this rollback-only
            # transaction: preserve old parent report and zlib chart bytes.
            import zlib
            run=uuid4()
            legacy_report=dict(backtest_performed=True,execution_eligible=False,
                live_orders_enabled=False,result=dict(trades=[dict(net=130)],
                stats=dict(all=dict(net=130)),meta=dict(fixture=True)))
            legacy_charts=zlib.compress(b'{"0:0":{"fixture":true}}')
            c.execute(text("""INSERT INTO gb_private.completed_backtest_reports
                (owner_id,run_id,strategy_id,revision_hash,request_hash,input_snapshot,report,charts)
                VALUES(:u,:r,:s,:h,:d,CAST(:i AS jsonb),CAST(:p AS jsonb),:charts)"""),
                dict(u=owner,r=run,s=saved["strategy_id"],h=saved["snapshot_hash"],d="d"*64,
                i=json.dumps(settings),p=json.dumps(legacy_report),charts=legacy_charts))
            legacy_bytes=c.execute(text("""SELECT report,input_snapshot,charts,created_at
                FROM gb_private.completed_backtest_reports WHERE owner_id=:u AND run_id=:r"""),
                dict(u=owner,r=run)).one()
            c.execute(text("RESET ROLE"))
            command.upgrade(config_for("core",connection=c),"core_109")
            assert MigrationContext.configure(c).get_current_revision()=="core_109"
            c.execute(text("SET LOCAL ROLE gb_core_runtime"))
            c.execute(text("SELECT set_config('gb.user_id',:u,true)"),dict(u=str(owner)))
            after=c.execute(text("""SELECT report,input_snapshot,charts,created_at,storage_format,attempt_id
                FROM gb_private.completed_backtest_reports WHERE owner_id=:u AND run_id=:r"""),
                dict(u=owner,r=run)).one()
            assert tuple(after[:4])==tuple(legacy_bytes)
            assert tuple(after[4:])==("legacy_v1",None)
            assert read_owned(c,owner,str(run))["result"]==legacy_report["result"]
            assert read_chart(c,owner,str(run),0,0)=={"fixture":True}
            assert list_owned(c,owner,saved["strategy_id"],saved["snapshot_hash"])["items"][0]["run_id"]==str(run)
            for table in ("backtest_paged_attempts","backtest_paged_pages","backtest_paged_freezes"):
                assert c.execute(text("SELECT count(*) FROM gb_private."+table)).scalar_one()==0
            for table in ("model_snapshot_attempts","model_snapshot_frames","model_snapshot_frozen","model_snapshot_seals"):
                assert c.execute(text("SELECT count(*) FROM gb_private."+table)).scalar_one()==0
            # Populate real predecessor pages as the unchanged runtime
            # role, then audit them under Core110 without touching bytes.
            from contextlib import contextmanager
            from uuid import UUID
            from gb_backend.strategy.pg_backtest_paged import retain_paged
            @contextmanager
            def same_rollback_transaction():
                yield c
            selected=uuid4()
            report=dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                backtest_performed=True,execution_eligible=False,live_orders_enabled=False,
                result=dict(trades=[dict(net=130)],stats=dict(all=dict(net=130)),meta=dict(fixture=True)))
            retained=retain_paged(same_rollback_transaction,owner,selected,"a"*64,before,
                report,lambda t:{"0:0":{"fixture":True}},binding={"source":"b"*64},
                recheck_binding=lambda c:{"source":"b"*64},max_archive_bytes=1024*1024,
                max_charts=1,max_legs_per_trade=1,max_trades=1)
            selected_header=c.execute(text("""SELECT storage_format,attempt_id
                FROM gb_private.completed_backtest_reports WHERE run_id=:r"""),dict(r=selected)).one()
            selected_attempt=selected_header[1]
            assert selected_header[0]=="paged_v1" and selected_attempt is not None, tuple(selected_header)
            c.execute(text("SELECT set_config('gb.backtest_attempt_id',:a,true)"),dict(a=str(selected_attempt)))
            selected_page_counts=tuple(tuple(x) for x in c.execute(text("""SELECT kind,count(*)
                FROM gb_private.backtest_paged_pages WHERE owner_id=:u AND run_id=:r AND attempt_id=:a
                GROUP BY kind ORDER BY kind"""),dict(u=owner,r=selected,a=selected_attempt)).all())
            assert selected_page_counts==(("chart",1),("trade",1)), selected_page_counts
            selected_freeze=c.execute(text("""SELECT count(*) FROM gb_private.backtest_paged_freezes
                WHERE owner_id=:u AND run_id=:r AND attempt_id=:a"""),
                dict(u=owner,r=selected,a=selected_attempt)).scalar_one()
            assert selected_freeze==1, selected_freeze
            abandoned_run,abandoned_attempt=uuid4(),uuid4()
            c.execute(text("SELECT set_config('gb.backtest_attempt_id',:a,true)"),dict(a=str(abandoned_attempt)))
            c.execute(text("""INSERT INTO gb_private.backtest_paged_attempts
                (owner_id,run_id,attempt_id,strategy_id,revision_hash,request_hash,input_snapshot,source_hash)
                VALUES(:u,:r,:a,:s,:h,:d,CAST(:i AS jsonb),:source)"""),
                dict(u=owner,r=abandoned_run,a=abandoned_attempt,s=UUID(saved["strategy_id"]),
                  h=saved["snapshot_hash"],d="a"*64,i=json.dumps(settings),source="b"*64))
            c.execute(text("RESET ROLE"))
            command.upgrade(config_for("core",connection=c),"core_110")
            assert MigrationContext.configure(c).get_current_revision()=="core_110"
            selected_usage=c.execute(text("""SELECT reserved_bytes,charged_bytes,pages,pending,admitted
                FROM gb_private.backtest_paged_attempt_usage WHERE attempt_id=:a"""),
                dict(a=selected_attempt)).one()
            abandoned_usage=c.execute(text("""SELECT reserved_bytes,charged_bytes,pages,pending,admitted
                FROM gb_private.backtest_paged_attempt_usage WHERE attempt_id=:a"""),
                dict(a=abandoned_attempt)).one()
            print("CORE110 UPGRADE ACCOUNTING DIAGNOSTICS",dict(
                predecessor_format=selected_header[0],predecessor_pages=selected_page_counts,
                predecessor_freeze=selected_freeze,selected_usage=tuple(selected_usage),
                abandoned_usage=tuple(abandoned_usage)),flush=True)
            assert selected_usage[0]==selected_usage[1]>0 and tuple(selected_usage[2:])==(2,False,False), (
                selected_page_counts,tuple(selected_usage))
            assert abandoned_usage[0]==128*1024*1024 and abandoned_usage[1]>0 and tuple(abandoned_usage[2:])==(0,True,False), tuple(abandoned_usage)
            assert tuple(c.execute(text("""SELECT global_bytes,owner_bytes,attempt_bytes,used_bytes,used_pending
                FROM gb_private.backtest_paged_quota""")).one())==(0,0,0,selected_usage[0]+abandoned_usage[0],1)
            c.execute(text("SET LOCAL ROLE gb_core_runtime"))
            c.execute(text("SELECT set_config('gb.backtest_attempt_id','',true)"))
            c.execute(text("SELECT set_config('gb.user_id',:u,true)"),dict(u=str(owner)))
            assert read_owned(c,owner,str(selected))==retained
            assert read_chart(c,owner,str(selected),0,0)=={"fixture":True}
            assert read_owned(c,owner,str(run))["result"]==legacy_report["result"]
            assert c.execute(text("""SELECT count(*) FROM gb_private.backtest_paged_attempts
                WHERE run_id=:r"""),dict(r=abandoned_run)).scalar_one()==0
            # Independent new job registry must not invent jobs from old
            # completed reports or change their owner-private readback.
            c.execute(text("RESET ROLE"))
            assert migrate(c,"core")=="core_117"
            assert c.execute(text("SELECT count(*) FROM gb_private.kotak_recovery_horizons")).scalar_one()==0
            assert c.execute(text("SELECT count(*) FROM gb_private.kotak_recovery_flat_evidence")).scalar_one()==0
            assert c.execute(text("SELECT count(*) FROM gb_private.broker_unsubmitted_attempts")).scalar_one()==0
            assert c.execute(text("SELECT count(*) FROM gb_private.kotak_recovery_grants")).scalar_one()==0
            assert c.execute(text("SELECT count(*) FROM gb_private.kotak_recovery_grant_terminal")).scalar_one()==0
            assert tuple(c.execute(text("""SELECT enabled,used_jobs,used_bytes,used_pending
                FROM gb_private.long_backtest_job_policy""")).one())==(False,0,0,0)
            c.execute(text("SET LOCAL ROLE gb_core_runtime"))
            c.execute(text("SELECT set_config('gb.user_id',:u,true)"),dict(u=str(owner)))
            assert c.execute(text("SELECT count(*) FROM gb_private.long_backtest_jobs")).scalar_one()==0
            assert c.execute(text("SELECT count(*) FROM gb_private.long_backtest_job_sources")).scalar_one()==0
            assert read_owned(c,owner,str(selected))==retained
            assert read_chart(c,owner,str(selected),0,0)=={"fixture":True}
            assert read_owned(c,owner,str(run))["result"]==legacy_report["result"]
            print("CORE110 TO 111 UPGRADE PASS: existing reports unchanged, no invented long jobs or sources, default disabled",flush=True)
            c.execute(text("SELECT set_config('gb.user_id',:u,true)"),dict(u=str(stranger)))
            assert c.execute(text("SELECT count(*) FROM gb_private.completed_backtest_reports")).scalar_one()==0
            assert drawing_refs(c,stranger)==[]
            try:inspect_drawing(c,stranger,refs[0]);raise AssertionError("Foreign chart history")
            except Denied:pass
        finally:
            tx.rollback()
    print("CORE 100 THROUGH 109 TO 110 UPGRADE PASS: saved revision, legacy charts and populated legacy/paged reports preserved; abandoned attempt reserved; disabled quota and owner isolation",flush=True)
