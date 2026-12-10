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
