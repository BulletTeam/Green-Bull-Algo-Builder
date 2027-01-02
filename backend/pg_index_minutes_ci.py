"""Disposable real PostgreSQL import/read regression for index-minute warm-up."""
import hashlib
import sqlite3
from datetime import date,datetime,timedelta
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from pg_index_minutes import read_plan,report,apply_plan,EPOCH
from pg_paper_start import PostgresWarmup
from groww_paper_candles import IST
from desk_auth import Denied

def exercise_minutes(pools,root):
    path=root/"minute-fixture.db"
    today=date(2026,12,3)
    days=[date(2026,11,26),date(2026,11,27),date(2026,11,30),date(2026,12,1),date(2026,12,2)]
    rows=[("N50",(d-EPOCH).days*1440+m,24000,24001,23999,24000,10)
          for d in days for m in range(555,930)]
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE bars(instr text,t integer,o real,h real,l real,c real,v integer,PRIMARY KEY(instr,t))")
        c.executemany("INSERT INTO bars VALUES(?,?,?,?,?,?,?)",rows)
    before=hashlib.sha256(path.read_bytes()).digest()
    plan=read_plan(path,"N50",days[0].isoformat(),days[-1].isoformat(),today=today)
    r=report(plan)
    assert r["observations"]==1875 and not r["provider_verified"]
    try:apply_plan(pools["ingest"],plan,"wrong");raise AssertionError("Unconfirmed import")
    except ValueError:pass
    assert apply_plan(pools["ingest"],plan,r["sha256"])["state"]=="imported"
    assert apply_plan(pools["ingest"],plan,r["sha256"])["state"]=="already_imported"
    assert hashlib.sha256(path.read_bytes()).digest()==before
    loader=PostgresWarmup(pools["reader"],clock=lambda:datetime(2026,12,3,9,17,tzinfo=IST))
    gb,D=loader("N50")
    assert D.base==1 and len(D.t)==1875 and len(D.du)==5 and D.c[-1]==24000
    try:loader("BN");raise AssertionError("Silent substitute")
    except Denied:pass
    with sqlite3.connect(path) as c:c.execute("UPDATE bars SET c=24000.5 WHERE t=?",(rows[0][1],))
    conflict=read_plan(path,"N50",days[0].isoformat(),days[-1].isoformat(),today=today)
    try:apply_plan(pools["ingest"],conflict,report(conflict)["sha256"]);raise AssertionError("Conflicting minute overwritten")
    except ValueError:pass
    with pools["reader"].transaction() as c:
        assert c.execute(text("SELECT count(*) FROM gb_market.index_minute_bars")).scalar_one()==1875
        assert c.execute(text("SELECT close FROM gb_market.index_minute_bars ORDER BY minute LIMIT 1")).scalar_one()==24000
    try:
        with pools["reader"].transaction() as c:c.execute(text("DELETE FROM gb_market.index_minute_bars"))
        raise AssertionError("Reader write accepted")
    except DBAPIError:pass
    # Incomplete observed session is not valid warm-up.
    with sqlite3.connect(path) as c:
        c.execute("UPDATE bars SET instr='BN'")
        c.execute("DELETE FROM bars WHERE t=?",(rows[0][1],))
    incomplete=read_plan(path,"BN",days[0].isoformat(),days[-1].isoformat(),today=today)
    apply_plan(pools["ingest"],incomplete,report(incomplete)["sha256"])
    try:loader("BN");raise AssertionError("Incomplete session accepted")
    except Denied:pass
    from pg_index_minutes import research_minutes
    r=research_minutes(pools["reader"],"N50",5,today)
    warm=research_minutes(pools["reader"],"N50",5,today,study_warmup=True)
    assert "study_minutes" not in r and len(warm["study_minutes"])==1000
    assert warm["study_minutes"][-480:]==r["chart_minutes"]==warm["chart_minutes"]
    assert warm["study_minutes"][0]["start_ms"]<r["chart_minutes"][0]["start_ms"]
    cycles=r["cycle_evidence"]
    assert cycles["observed_minutes"]+cycles["excluded_minutes"]==r["observations"]
    assert sum(x["count"] for x in cycles["buckets"])==cycles["observed_minutes"]
    assert sum(x["count"] for x in cycles["horizons"] if x["lag_minutes"]==1)<cycles["observed_minutes"]
    assert not cycles["live"] and not cycles["execution_eligible"]
    assert len(cycles["horizons"])==10
    print("INTRADAY RESEARCH PASS: full archive buckets, contiguous horizons and reviewed/unknown calendar coverage",flush=True)
    # Same actual canonical archive and authenticated HTTPS entry point the
    # selected chart uses. Inputs are read from disposable PG, never a broker.
    from pg_identity import PgIdentity
    from desk_identity_api import create_app
    from starlette.testclient import TestClient
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],None,pools["reader"])
    origin="https://desk.example"
    path_ai="/api/workspace/research/chart"
    body_ai=dict(source="index_archive",instrument={"symbol":"N50","days":5},generation=None,
                 anchor_ms=r["chart_minutes"][-1]["start_ms"],timeframe_seconds=180,window=20)
    # Other suites deliberately exercise login-throttling in this same disposable DB.
    # Reset only fixture counters before opening a separate browser session here.
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as browser:
        assert browser.post(path_ai,json=body_ai).status_code==401
        signed=browser.post("/api/auth/login",json={"username":"alice","password":"ci-fixture-password-123"})
        assert signed.status_code==200,signed.text
        response=browser.post(path_ai,json=body_ai)
        assert response.status_code==200,response.text
        ai=response.json()
        assert ai["source_detail"]=="legacy_gb_spot" and ai["quality"]["historical"]
        assert len(ai["bars"])==20 and all(i["observed_minutes"]==3 for i in ai["bars"])
        assert ai["bars"][-1]["close"]==r["chart_minutes"][-1]["close"] and ai["engines"]["technical"]["metrics"]["sma20"]=="24000.0000",ai["bars"][-1]
        assert ai["live"] is False and ai["execution_eligible"] is False and ai["live_orders_enabled"] is False
        studies=browser.post(path_ai,json=dict(body_ai,studies=[dict(id="sma",params={"period":20}),dict(id="volume")]))
        assert studies.status_code==200, studies.text
        traces=studies.json()["studies"]
        assert traces["timestamps_ms"]==[i["start_ms"] for i in ai["bars"]]
        assert traces["indicators"][0]["series"]["value"][-1]==24000
        assert traces["indicators"][1]["series"]["value"][-1]==30
        response=browser.post(path_ai,json=dict(body_ai,timeframe_seconds=60,window=120,
            studies=[dict(id="sma",params={"period":200})]))
        assert response.status_code==200,response.text
        warm_research=response.json(); study=warm_research["studies"]
        assert "study_minutes" not in warm_research
        assert study["timestamps_ms"]==[row["start_ms"] for row in warm_research["bars"]]
        assert len(study["timestamps_ms"])==120
        assert study["indicators"][0]["series"]["value"]==[24000]*120
        stale=browser.post(path_ai,json=dict(body_ai,anchor_ms=body_ai["anchor_ms"]-60000)).json()
        assert stale["state"]=="stale" and stale["quality"]["reason"]=="chart_anchor_changed" and stale["bars"]==[]
        assert browser.post(path_ai,json=dict(body_ai,timeframe_seconds=86400)).status_code==400
        # Owner-bound finite seed; the index archive fixture has two contiguous
        # complete sessions on Nov 26 and 27. Prior close is 24000.
        created=browser.post("/api/workspace/strategies/save",json=dict(name="Retained context fixture",instrument="N50",
            settings=dict(general=dict(tf=5,fresh=False,win_from="09:20",win_to="09:30"),ind={},
                          cases=[dict(entry=[dict(l="close",op="above",r="pdc"),dict(l="rsi",op="above",r="number",num=0)])])))
        assert created.status_code==200,created.text
        item=created.json()
        # Close equals pdc so use a separate successful previous-close
        # comparison against another retained known field below.
        request=dict(strategy_id=item["strategy_id"],snapshot_hash=item["snapshot_hash"],start=days[1].isoformat(),end=days[1].isoformat())
        route="/api/workspace/scans/strategy-setup"
        old=browser.post(route,json=request)
        assert old.status_code==200 and old.json()["days"][0]["cases"][0]["state"]=="condition_source_or_operator_unavailable",old.text
        response=browser.post(route,json=dict(request,context_start=days[0].isoformat()))
        assert response.status_code==200,response.text
        receipt=response.json()
        from gb_backend.ai.scan_receipts import seal_page
        assert receipt==seal_page(receipt) and receipt["context_seed_day"]==days[0].isoformat(),receipt
        assert all(d["state"]=="complete_retained_nominal_session" and d["minute_count"]==375 for d in receipt["context_days"])
        assert receipt["days"][0]["cases"][0]["state"]=="no_observed_spot_match",receipt
        assert "pdc" in receipt["supported_sources"] and "rsi" in receipt["supported_sources"]
        assert not receipt["execution_eligible"] and not receipt["acquisition_cutoff_verified"]
        assert browser.post(route,json=dict(request,context_start=days[0].isoformat(),snapshot_hash="0"*64)).status_code==404
        assert browser.post("/api/auth/logout",json={}).status_code==200
        assert browser.post("/api/auth/login",json={"username":"bob","password":"ci-fixture-password-123"}).status_code==200
        assert browser.post(route,json=dict(request,context_start=days[0].isoformat())).status_code==404
        assert browser.post("/api/auth/logout",json={}).status_code==200
        assert browser.post("/api/auth/login",json={"username":"alice","password":"ci-fixture-password-123"}).status_code==200
        assert browser.post("/api/workspace/strategies/archive",json=dict(strategy_id=item["strategy_id"],visibility_revision=item["visibility_revision"])).status_code==200
        assert browser.post("/api/auth/logout",json={}).status_code==200
    print("RETAINED SETUP CONTEXT PG PASS: owner exact revision, atomic source+calendar read, old unsupported and canonical finite prefix",flush=True)
    print("EXACT TIMEFRAME RESEARCH PG PASS: session-bound HTTPS, canonical archive minutes and no daily fallback",flush=True)

    stress=r["stress_replay"]
    assert stress["samples"]==480 and stress["counts"]["normal"]==480
    assert not stress["live"] and not stress["execution_eligible"] and not stress["events"]
    from gb_backend.database.pg_index_minutes import setup_scan_minutes
    from gb_backend.strategy.setup_scan import scan
    saved={"strategy_id":"archive-fixture","snapshot_hash":"a"*64,"instrument":"N50",
           "settings":{"general":{"tf":5,"fresh":False,"win_from":"09:20","win_to":"09:30"},"ind":{},
                       "cases":[{"name":"Observed close","entry":[{"l":"close","op":"above","r":"number","num":23000}]}]}}
    stored=setup_scan_minutes(pools["reader"],"N50",days[0],days[0])
    assert len(stored)==375 and stored[0]["close"] is not None
    result=scan(saved,stored,days[0],days[0],engine=gb)
    assert result["days"][0]["cases"][0]["matches"]==3 and not result["execution_eligible"]
    assert result["days"][0]["cases"][0]["samples"][0]["conditions"][0]["state"]=="match"
    assert result["cases"][0]["entry_conditions"][0]["num"]=="23000.0"
    assert "volume" in result["supported_sources"] and "rsi" not in result["supported_sources"]
    volume_saved=dict(saved,settings={"general":{"tf":5,"fresh":False,"win_from":"09:20","win_to":"09:30"},
         "ind":{},"cases":[{"entry":[{"l":"volume","op":"above","r":"number","num":49}]}]})
    volume_result=scan(volume_saved,stored,days[0],days[0],engine=gb)
    assert volume_result["days"][0]["cases"][0]["matches"]==3
    assert volume_result["days"][0]["cases"][0]["samples"][0]["conditions"][0]["left"]=="50.0"
    incomplete_rows=setup_scan_minutes(pools["reader"],"BN",days[0],days[0])
    assert len(incomplete_rows)==374
    result=scan(dict(saved,instrument="BN"),incomplete_rows,days[0],days[0],engine=gb)
    assert result["days"][0]["cases"][0]["state"]=="missing_or_incomplete_nominal_session"
    assert setup_scan_minutes(pools["reader"],"FIN",days[0],days[0])==[]
    # Store an exceptional/extended source minute without pretending the
    # nominal strategy evaluator has verified a compatible trading calendar.
    special=root/"special-minute.db"
    with sqlite3.connect(special) as c:
        c.execute("CREATE TABLE bars(instr text,t integer,o real,h real,l real,c real,v integer)")
        c.execute("INSERT INTO bars VALUES(?,?,?,?,?,?,?)",("FIN",(days[0]-EPOCH).days*1440+939,100,101,99,100,0))
    p=read_plan(special,"FIN",days[0].isoformat(),days[0].isoformat(),today=today)
    assert apply_plan(pools["ingest"],p,report(p)["sha256"])["state"]=="imported"
    try:setup_scan_minutes(pools["reader"],"FIN",days[0],days[0]);raise AssertionError("Unverified extended strategy session accepted")
    except ValueError:pass
    assert research_minutes(pools["reader"],"FIN",5,today)["observations"]==1
    exercise_index_gap_receipts(pools['reader'],r,today,days[0])
    exercise_immutable_index_snapshot(pools)
    print("INDEX MINUTE PASS: explicit import, idempotence, conflict rollback, reader isolation and complete warm-up",flush=True)



def exercise_index_gap_receipts(pool,nifty,today,extended_day):
    from pg_index_minutes import research_minutes,setup_scan_minutes

    observed=nifty["session_coverage"]
    assert observed["anchor"]=="archived_day"
    assert observed["uncovered_recent_calendar_days"]==0
    days=observed["days"]
    assert len(days)==5 and days[-1]["day"]=="2026-12-02"
    assert sum(d["observed_minutes"] for d in days)==nifty["observations"]
    assert any(d["observed_minutes"]==0 for d in days)

    extended=research_minutes(pool,"FIN",5,today)
    coverage=extended["session_coverage"]
    assert coverage["days"][-1]["day"]==extended_day.isoformat()
    assert coverage["uncovered_recent_calendar_days"]==(today-extended_day).days-1
    assert sum(d["observed_minutes"] for d in coverage["days"])==1
    assert not extended["execution_eligible"]

    absent=research_minutes(pool,"SEN",5,date(2001,1,6))
    assert absent["status"]=="no_history" and absent["bars"]==[]
    coverage=absent["session_coverage"]
    assert coverage["anchor"]=="last_completed_day_no_archive"
    assert all(d["state"]=="calendar_unknown" and d["expected_minutes"] is None
               for d in coverage["days"])

    current=datetime.now(IST).date()
    try:setup_scan_minutes(pool,"N50",current,current)
    except ValueError as exc:assert "closed date window" in str(exc)
    else:raise AssertionError("Uncompleted session accepted")
    print("INDEX GAP RECEIPTS PASS: no synthetic rows, reviewed-day coverage and closed-only cutoff",flush=True)

def exercise_immutable_index_snapshot(pools):
    """Same owner-authenticated archive endpoint/save/read; exact retained snapshot."""
    from gb_backend.ai.research_evidence import canonical
    from pg_identity import PgIdentity
    from desk_identity_api import create_app
    from starlette.testclient import TestClient
    from unittest.mock import patch
    from gb_backend.database import pg_index_minutes
    # Separate old fixture dates, safely outside the 2026 calendar and derivative
    # fixtures. This function runs only on the disposable PG integration cluster.
    day=date(2001,1,8)
    base=(day-EPOCH).days*1440
    observations=[(base+555,100,102,99,101,0)]
    def publish():
        plan=dict(version=1,source=pg_index_minutes.SOURCE,instrument="SEN",
                  first=day.isoformat(),last=day.isoformat(),
                  rows=pg_index_minutes.normalize_rows(observations,base,base+1440))
        assert apply_plan(pools["ingest"],plan,report(plan)["sha256"])["state"]=="imported"
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],None,pools["reader"])
    origin="https://desk.example"
    prefix="/api/workspace/research"
    selection=dict(symbol="SEN",exchange="INDEX",timeframe="intraday",window=5)
    def post(c,path,body,expected=200):
        response=c.post(path,json=body)
        assert response.status_code==expected,response.text
        return response.json()
    with pools["identity"].transaction() as c:c.execute(text("DELETE FROM gb_identity.attempts"))
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as alice, \
         TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as bob:
        post(alice,prefix,selection,401)
        post(alice,"/api/auth/login",dict(username="alice",password="ci-fixture-password-123"))
        empty=post(alice,prefix,selection)
        assert empty["snapshot_kind"]=="index_archive_snapshot_v1" and not empty["snapshot_saveable"]
        assert empty["chart_minutes"]==[] and empty["as_of"] is None
        empty_save=alice.post(prefix+"/save",json=dict(selection=selection,evidence_sha256=empty["evidence_sha256"]))
        assert empty_save.status_code in (400,404),empty_save.text
        publish()
        exact=post(alice,prefix,selection)
        assert exact==post(alice,prefix,selection)
        assert exact["snapshot_saveable"] and not exact["point_in_time_verified"]
        minutes=exact["chart_minutes"]
        assert len(minutes)==1 and minutes[0]["close_ms"]==minutes[0]["start_ms"]+60000
        assert minutes[0]["close"]=="101" or str(float(minutes[0]["close"]))=="101.0"
        assert exact["source_scope"]["source_acquisition_available"] is False
        assert exact["source_snapshot_sha256"]==canonical(dict(scope=exact["source_scope"],rows=minutes))[1]
        assert exact["evidence_sha256"]==canonical({k:v for k,v in exact.items() if k!="evidence_sha256"})[1]
        body=dict(selection=selection,evidence_sha256=exact["evidence_sha256"])
        saved=post(alice,prefix+"/save",body)
        assert saved==post(alice,prefix+"/save",body)
        observations.append((base+556,101,103,100,102,5))
        publish()
        updated=post(alice,prefix,selection)
        assert len(updated["chart_minutes"])==2
        assert updated["source_snapshot_sha256"]!=exact["source_snapshot_sha256"]
        stale=alice.post(prefix+"/save",json=body)
        assert stale.status_code==400 and "research_changed_refresh" in stale.text,stale.text
        fresh=post(alice,prefix+"/save",dict(selection=selection,evidence_sha256=updated["evidence_sha256"]))
        assert fresh["report_id"]!=saved["report_id"]
        with patch.object(pg_index_minutes,"research_minutes",side_effect=AssertionError("latest archive substitution")):
            read=post(alice,prefix+"/read",dict(report_id=saved["report_id"]))
            assert read["private"] and read["evidence_sha256"]==exact["evidence_sha256"]
            assert canonical(read["report"])[0]==read["canonical_json"]
            assert read["report"]=={k:v for k,v in exact.items() if k!="evidence_sha256"}
            listed=alice.get(prefix+"/library").json()["items"]
            item=next(x for x in listed if x["report_id"]==saved["report_id"])
            assert item["exchange"]=="INDEX" and item["symbol"]=="SEN" and item["timeframe"]=="intraday"
            assert item["as_of"]==exact["as_of"]
            post(bob,"/api/auth/login",dict(username="bob",password="ci-fixture-password-123"))
            foreign=bob.post(prefix+"/read",json=dict(report_id=saved["report_id"]))
            assert foreign.status_code==404,foreign.text
            assert not any(x["report_id"]==saved["report_id"] for x in bob.get(prefix+"/library").json()["items"])
    print("INDEX IMMUTABLE SNAPSHOT PASS: exact observed-close scope, owner-only save/read, stale digest rejected, archive-independent reopen",flush=True)

def exercise_exact_spot_repair(pools):
    """Real PG append-only exact repair with a fixture-only metered shared grant."""
    from contextlib import nullcontext
    from decimal import Decimal
    from unittest.mock import Mock,patch
    import downloader
    import upstox
    from gb_backend.database import pg_index_minutes as pg,reference_plans as plans,reference_store
    ingest,reader=pools["ingest"],pools["reader"]
    def reject(fn,reason):
        try:fn()
        except (ValueError,InterruptedError) as exc:
            assert reason in str(exc),str(exc)
        else:raise AssertionError("unsafe exact repair accepted: "+reason)
    for code,label,segment,spans,minutes in (
        ("FIN","2022-02-02","NSE_EQ",[("09:15","09:19")],[555,556,557,558]),
        ("SEN","2022-02-07","BSE_EQ",[("18:15","18:17"),("18:25","18:27")],[1095,1096,1105,1106]),
    ):
        # Independent synthetic reviewed sessions in the disposable DB only.
        target=date.fromisoformat(label);base=(target-EPOCH).days*1440
        source=("https://www.nseindia.com/market-data/holiday-calendar" if segment=="NSE_EQ"
                else "https://www.bseindia.com/static/markets/marketinfo/listholi")
        review=plans.session_row(segment,label,"open",source,[(a,b,source) for a,b in spans])
        review["source_review"]=dict(fetched_at="2022-02-08T00:00:00+00:00",valid_from=label,valid_through=label)
        calendar=dict(version=1,kind="calendar",source="official_exchange_circular",
            scope=dict(first=label,last=label),observations=[review])
        reference_store.apply_reference(ingest,calendar,plans.report(calendar)["sha256"])
        def candle(m,volume=None,close=100):
            return [f"{label}T{m//60:02d}:{m%60:02d}:00+05:30",100,101,99,close,volume]
        def publish(rows):
            p=pg.provider_plan(code,label,label,rows)
            return pg.apply_plan(ingest,p,pg.report(p)["sha256"])
        def snapshot():
            with reader.transaction() as c:
                return c.execute(text("""SELECT source,minute,open,high,low,close,volume
                  FROM gb_market.index_minute_bars WHERE instrument=:i AND minute>=:a AND minute<:b
                  ORDER BY source,minute"""),dict(i=code,a=base,b=base+1440)).all()
        # A legacy value in the missing provider slot must never be copied or overwritten.
        legacy=dict(version=1,source=pg.SOURCE,instrument=code,first=label,last=label,
            rows=pg.normalize_rows([(base+minutes[1],777,778,776,777,12)],base,base+1440))
        pg.apply_plan(ingest,legacy,pg.report(legacy)["sha256"])
        before=snapshot()
        guard=Mock(return_value=None)
        authority=Mock()
        with patch.object(upstox,"get",side_effect=AssertionError("unmetered provider transport")):
            assert downloader.repair_spot_day(code,target,pool=ingest,guard=guard)["state"]=="shared_upstox_budget_unavailable"
            assert downloader.repair_spot_day(code,target,pool=ingest,guard=guard,shared_authority=authority)["state"]=="no_shared_overlap"
            authority.assert_not_called()
            assert snapshot()==before
        assert publish([candle(minutes[0]),candle(minutes[2],0)])["state"]=="imported"
        initial=snapshot()
        assert len(initial)==3
        raw=[candle(m,0 if i==2 else None) for i,m in enumerate(minutes)]
        raw.append(candle(minutes[-1]+1,9)) # non-session extra must not be inserted
        attempts=[]
        def invoke(rows,*,current=lambda:True):
            def authority(request,review):
                def get(url): # fixture only: verifies exact scope and records one charge
                    assert label+"/"+label in url
                    attempts.append(url)
                    return 200,dict(status="success",data=dict(candles=rows))
                return nullcontext(downloader.SharedSpotRepairGrant("upstox","licensed_shared_market_data",
                    "b"*64,downloader.spot_repair_scope_sha256(request,review),get,current))
            return downloader.repair_spot_day(code,target,pool=ingest,guard=guard,shared_authority=authority)
        with patch.object(upstox,"get",side_effect=AssertionError("unmetered fallback")):
            reject(lambda:invoke([raw[0],raw[1],raw[2]]),"misses reviewed")
            assert snapshot()==initial
            changed=list(raw);changed[0]=candle(minutes[0],0) # NULL != zero
            reject(lambda:invoke(changed),"Conflicting minute")
            assert snapshot()==initial
            changed=list(raw);changed[2]=candle(minutes[2],0,101)
            reject(lambda:invoke(changed),"Conflicting minute")
            assert snapshot()==initial
            proof=pg.spot_repair_preflight(ingest,code,label)["review"]
            plan=pg.provider_plan(code,label,label,raw)
            reject(lambda:pg.apply_plan(ingest,plan,pg.report(plan)["sha256"],
                    repair_review=dict(proof,evidence_digest="0"*64)),"calendar changed")
            assert snapshot()==initial
            # Abort after the INSERT but before receipt, and verify transaction rollback.
            calls=0
            def stop_after_insert():
                nonlocal calls
                calls+=1
                if calls==4:raise InterruptedError("fixture grant revoked")
            reject(lambda:pg.apply_plan(ingest,plan,pg.report(plan)["sha256"],
                    repair_review=proof,check=stop_after_insert),"grant revoked")
            assert snapshot()==initial
            result=invoke(raw)
            assert result["state"]=="imported" and result["expected_minutes"]==4
            assert result["inserted_minutes"]==2 and result["overlap_minutes"]==2
            assert result["outside_reviewed_session"]==1 and not result["coverage_verified"]
            final=snapshot()
            up_rows=[r for r in final if r[0]==pg.UPSTOX_SOURCE]
            assert [r[1] for r in up_rows]==[base+m for m in minutes]
            assert all(r[5]==Decimal(100) for r in up_rows)
            assert [r[6] for r in up_rows]==[None,None,0,None]
            assert all(r in final for r in initial) and len(final)==5
            again=invoke(raw)
            assert again["state"]=="already_complete" and again["inserted_minutes"]==0
            assert snapshot()==final and len(attempts)==4
            with reader.transaction() as c:
                assert c.execute(text("SELECT observation_count FROM gb_market.import_batches WHERE digest=:d"),
                    {"d":result["publish_sha256"]}).scalar_one()==4
    print("EXACT CENTRAL SPOT REPAIR PG PASS: regular and split reviewed grids, only missing same-source minutes, "
          "full overlap OHLCV, legacy isolation, incomplete and revoked rollback, no unmetered transport",flush=True)
    exercise_current_capture_closed_grid(pools)


def exercise_current_capture_closed_grid(pools):
    """Disposable PG: exact mapped index/future/option, split session, no overnight replay."""
    from uuid import uuid4
    from gap_recovery import capture_current_once
    from gb_backend.database import reference_plans as plans,reference_store
    ingest,reader=pools["ingest"],pools["reader"]
    day=date(2022,2,9);label=day.isoformat()
    spans=[("09:15","09:17"),("09:21","09:23")]
    source="https://www.nseindia.com/market-data/holiday-calendar"
    for segment in ("NSE_EQ","NSE_FNO"):
        review=plans.session_row(segment,label,"open",source,[(a,b,source) for a,b in spans])
        review["source_review"]=dict(fetched_at="2022-02-10T00:00:00+00:00",valid_from=label,valid_through=label)
        plan=dict(version=1,kind="calendar",source="official_exchange_circular",
                  scope=dict(first=label,last=label),observations=[review])
        reference_store.apply_reference(ingest,plan,plans.report(plan)["sha256"])
    ids={kind:str(uuid4()) for kind in ("index","future","option")}
    keys={kind:"FIXTURE-CLOSED-GRID-"+kind for kind in ids}
    with ingest.transaction() as c:
        for kind,iid in ids.items():
            c.execute(text("""INSERT INTO gb_market.instruments(instrument_id,exchange,canonical_key,symbol)
                VALUES(CAST(:id AS uuid),'NSE',:key,:key)"""),dict(id=iid,key=keys[kind]))
            segment="NSE_EQ" if kind=="index" else "NSE_FNO"
            c.execute(text("""INSERT INTO gb_market.minute_instrument_terms
                (instrument_id,segment,kind,underlying_id,expiry,strike,option_type,identity_digest)
                VALUES(CAST(:id AS uuid),:segment,:kind,CAST(:underlying AS uuid),:expiry,:strike,:side,:digest)"""),
                dict(id=iid,segment=segment,kind=kind,underlying=None if kind=="index" else ids["index"],
                     expiry=None if kind=="index" else day+timedelta(days=10),
                     strike=100 if kind=="option" else None,side="CE" if kind=="option" else None,digest="a"*64))
            c.execute(text("""INSERT INTO gb_market.minute_source_mapping
                (instrument_id,segment,trade_day,provider,source_key,mapping_digest)
                VALUES(CAST(:id AS uuid),:segment,:day,'upstox',:key,:digest)"""),
                dict(id=iid,segment=segment,day=day,key=keys[kind],digest="b"*64))
            # This sampled row must never make the final grid appear complete.
            c.execute(text("""INSERT INTO gb_market.minute_observations
                (instrument_id,segment,trade_day,minute_start,provider,source_key,observed_at,
                 source_digest,finality,open,high,low,close,volume,oi)
                VALUES(CAST(:id AS uuid),:segment,:day,:slot,'upstox',:key,now(),
                       :digest,'sampled',100,101,99,100,:volume,:oi)"""),
                dict(id=iid,segment=segment,day=day,slot=datetime(2022,2,9,9,22,tzinfo=IST),key=keys[kind],digest="c"*64,
                     volume=None if kind=="index" else 10,oi=None if kind=="index" else 5))
    minutes=(555,556,561,562)
    def stamp(minute):return datetime(2022,2,9,minute//60,minute%60,tzinfo=IST)
    def bar(minute):return [stamp(minute).isoformat(),100,101,99,100,10,5]
    calls=[]
    def first(key,asked):
        assert key in keys.values() and asked==day
        calls.append(key)
        # The later reviewed session has not yet opened; never store its bar.
        return [bar(555),bar(561)]
    cursor=None
    for iid in sorted(ids.values()):
        cursor,receipt=capture_current_once(ingest,"upstox",first,cursor=cursor,
            clock=lambda:stamp(557)+timedelta(seconds=5))
        assert cursor==iid and receipt==dict(state="captured",observed=1,stored=1),receipt
    assert len(calls)==3
    with reader.transaction() as c:
        for iid in ids.values():
            assert c.execute(text("""SELECT count(*) FROM gb_market.minute_observations
                WHERE instrument_id=CAST(:id AS uuid) AND finality='provider_final'"""),dict(id=iid)).scalar_one()==1
    def finish(key,asked):
        assert key in keys.values() and asked==day
        calls.append(key)
        return [bar(m) for m in minutes]
    for iid in sorted(ids.values()):
        cursor,receipt=capture_current_once(ingest,"upstox",finish,cursor=cursor,
            clock=lambda:stamp(563)+timedelta(seconds=5))
        assert cursor==iid and receipt==dict(state="captured",observed=4,stored=3),receipt
    assert len(calls)==6
    with reader.transaction() as c:
        for kind,iid in ids.items():
            rows=c.execute(text("""SELECT minute_start,volume,oi FROM gb_market.minute_observations
                WHERE instrument_id=CAST(:id AS uuid) AND provider='upstox' AND finality='provider_final'
                ORDER BY minute_start"""),dict(id=iid)).all()
            assert [r[0] for r in rows]==[stamp(m) for m in minutes],rows
            assert all((r[1],r[2])==((None,None) if kind=="index" else (10,5)) for r in rows)
    def no_repeat(key,asked):
        calls.append(key)
        raise AssertionError("complete reviewed day must not hit provider again")
    for iid in sorted(ids.values()):
        cursor,receipt=capture_current_once(ingest,"upstox",no_repeat,cursor=cursor,
            clock=lambda:stamp(563)+timedelta(hours=3))
        assert cursor==iid and receipt==dict(state="idle",observed=0,stored=0),receipt
    assert len(calls)==6
    print("CURRENT CAPTURE CLOSED GRID PG PASS: mapped spot/future/option, split scope, missing final rows, exact dedup and no overnight provider replay",flush=True)
