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
    # Exact source and completed cutoff: a shorter historical cutoff must
    # exclude every later observation without changing stored data.
    prior=research_minutes(pools["reader"],"N50",5,days[-1])
    assert prior["last"].startswith(days[-2].isoformat())
    assert prior["last"]<r["last"] and prior["observations"]<r["observations"]
    assert prior["source"]==r["source"] and not prior["execution_eligible"]
    for bad_pool in (pools["ingest"],):
        try:research_minutes(bad_pool,"N50",5,today);raise AssertionError("Research accepted ingest service")
        except ValueError:pass
    cycles=r["cycle_evidence"]
    assert cycles["observed_minutes"]+cycles["excluded_minutes"]==r["observations"]
    assert sum(x["count"] for x in cycles["buckets"])==cycles["observed_minutes"]
    assert sum(x["count"] for x in cycles["horizons"] if x["lag_minutes"]==1)<cycles["observed_minutes"]
    assert not cycles["live"] and not cycles["execution_eligible"]
    assert len(cycles["horizons"])==10
    print("INTRADAY RESEARCH PASS: full archive buckets, contiguous horizons and reviewed/unknown calendar coverage",flush=True)
    stress=r["stress_replay"]
    assert stress["samples"]==480 and stress["counts"]["normal"]==480
    assert not stress["live"] and not stress["execution_eligible"] and not stress["events"]
    from gb_backend.database.pg_index_minutes import setup_scan_minutes
    from gb_backend.strategy.setup_scan import scan
    saved={"strategy_id":"archive-fixture","snapshot_hash":"a"*64,"instrument":"N50",
           "settings":{"general":{"tf":5,"fresh":False,"win_from":"09:20","win_to":"09:30"},"ind":{},
                       "cases":[{"name":"Observed close","entry":[{"l":"close","op":"above","r":"number","num":23000}]}]}}
    actual_today=datetime.now(IST).date()
    try:setup_scan_minutes(pools["reader"],"N50",actual_today,actual_today);raise AssertionError("Incomplete date accepted")
    except ValueError:pass
    try:setup_scan_minutes(pools["ingest"],"N50",days[0],days[0]);raise AssertionError("Setup research accepted ingest service")
    except ValueError:pass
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
    print("INDEX MINUTE PASS: explicit import, idempotence, conflict rollback, reader isolation and complete warm-up",flush=True)
