"""Real disposable PG18 reference import, admin inspector and role isolation."""
import datetime as dt
import json
import sqlite3
import uuid
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from starlette.testclient import TestClient
from pg_identity import PgIdentity
from desk_identity_api import create_app
from equity_ingest import SCHEMA
from gap_recovery import connect
from reference_ingest import actions_connect,import_actions,import_sessions
from gb_backend.database import reference_plans as plans,reference_store as store,market_inspector as inspector

URL="https://www.nseindia.com/market-data/holiday-calendar"
ACTIONS="https://www.nseindia.com/companies-listing/corporate-filings-actions"
ISIN_A="INE000A01001"
ISIN_B="INE000B01002"
DAY="2026-11-26"
NEXT="2026-11-27"
UNKNOWN="2026-11-28"


def check_failure(fn):
    try:fn()
    except ValueError:return
    raise AssertionError("Invalid reference import accepted")


def exercise_reference(pools,root):
    # Uses existing market fixture identities, not a new parallel catalog.
    p=root/"reviewed-calendar.db"
    with connect(p) as c:
        raw=("SEGMENT,DAY,STATUS,START,END,SOURCE\n"
             f"NSE_EQ,{DAY},open,09:15,15:30,{URL}\n"
             f"NSE_EQ,{NEXT},closed,,,{URL}\n"
             f"NSE_EQ,2026-01-05,open,09:15,15:30,{URL}\n"
             f"NSE_EQ,2026-01-06,open,09:15,15:30,{URL}\n").encode()
        assert import_sessions(c,raw)==4
    ingest=pools["ingest"];reader=pools["reader"]
    calendar=plans.calendar_plan(p,DAY,NEXT)
    receipt=plans.report(calendar)
    check_failure(lambda:store.apply_reference(ingest,calendar,"bad"))
    check_failure(lambda:store.apply_reference(reader,calendar,receipt["sha256"]))
    assert store.apply_reference(ingest,calendar,receipt["sha256"])["state"]=="imported"
    assert store.apply_reference(ingest,calendar,receipt["sha256"])["state"]=="already_imported"
    eqcal=plans.calendar_plan(p,"2026-01-05","2026-01-06")
    store.apply_reference(ingest,eqcal,plans.report(eqcal)["sha256"])
    # Explicit conflicting reviewed source causes transaction rollback,
    # including a new otherwise valid row in the same plan.
    conflict=dict(calendar,observations=[
        plans.session_row("NSE_EQ",DAY,"open",URL,[("09:15","15:29",URL)]),
        plans.session_row("BSE_EQ",NEXT,"closed","https://www.bseindia.com/calendar",[])])
    check_failure(lambda:store.apply_reference(ingest,conflict,plans.report(conflict)["sha256"]))
    with reader.transaction() as c:
        assert c.execute(text("SELECT count(*) FROM gb_market.reviewed_session_days")).scalar_one()==4
        assert c.execute(text("SELECT count(*) FROM gb_market.reference_batches")).scalar_one()==2
    # Corporate action events keep report identity and raw payload; repeated
    # overlapping pages do not duplicate the original evidence.
    a=root/"reviewed-actions.db"
    with actions_connect(a) as c:
        import_actions(c,b"SYMBOL,SERIES,PURPOSE,EX-DATE,RECORD DATE\nFIXTUREA,EQ,Dividend,05-Jan-2026,06-Jan-2026\n",ACTIONS)
    ap=plans.actions_plan(a)
    assert store.apply_reference(ingest,ap,plans.report(ap)["sha256"])["state"]=="imported"
    assert store.apply_reference(ingest,ap,plans.report(ap)["sha256"])["state"]=="already_imported"
    # Historical membership rows are exact snapshots, not inferred from today's
    # catalog. An inactive source row does not authorize deleting history.
    u=root/"reviewed-universe.db"
    with sqlite3.connect(u) as c:
        c.executescript(SCHEMA)
        c.executemany("INSERT INTO universe VALUES(?,?,NULL,'EQ',NULL,1,'2026-01-06','{}')",[(ISIN_A,"FIXTUREA"),(ISIN_B,"FIXTUREB")])
        c.executemany("INSERT INTO universe_history VALUES(?,?,?,?,?)",[
            (ISIN_A,"2026-01-05","FIXTUREA","EQ",1),(ISIN_A,"2026-01-06","FIXTUREA","EQ",1),
            (ISIN_B,"2026-01-05","FIXTUREB","EQ",1),(ISIN_B,"2026-01-06","FIXTUREB","EQ",0)])
    up=plans.universe_plan(u)
    assert len(up["observations"])==4
    store.apply_reference(ingest,up,plans.report(up)["sha256"])
    stamp=dt.datetime.now(dt.timezone.utc).isoformat()
    run=dict(run_id=str(uuid.uuid4()),sequence=0,dataset="calendar",
             scope=dict(first=DAY,last=NEXT),state="imported",observations=2,
             source_digest=receipt["sha256"],error_code=None,started_at=stamp,finished_at=stamp)
    store.write_receipt(ingest,run);store.write_receipt(ingest,run)
    check_failure(lambda:store.write_receipt(ingest,dict(run,observations=3)))
    summary=inspector.overview(reader)
    assert summary["actions"]["observations"]==1 and len(summary["sync_receipts"])==1
    assert summary["sync_receipts"][0]["source_digest"]==receipt["sha256"]
    assert {x["active"]:x["instruments"] for x in summary["latest_catalog_snapshots"]}=={True:1,False:1}
    for pool,sql in ((reader,"DELETE FROM gb_market.reviewed_session_days"),
                     (ingest,"DELETE FROM gb_market.action_report_observations"),
                     (ingest,"UPDATE gb_market.universe_observations SET active=false"),
                     (reader,"DELETE FROM gb_market.sync_run_receipts")):
        try:
            with pool.transaction() as c:c.execute(text(sql))
        except DBAPIError:pass
        else:raise AssertionError("Reference evidence mutation privilege granted")
    # Known grid versus one missing minute, reviewed closed day with stored
    # observations, and unknown calendar are three distinct states.
    scope=dict(first=DAY,last=UNKNOWN,isins=[],indices=["N50","BN","SEN"])
    result=inspector.inspect(reader,scope)
    by={x["identity"]["instrument"]:x for x in result["items"]}
    assert by["N50"]["days"][0]["state"]=="grid_observed"
    assert by["BN"]["days"][0]["missing_ranges"]==[[555,556]]
    assert by["N50"]["days"][1]["state"]=="unexpected_observation"
    assert by["SEN"]["days"][0]["expected_minutes"] is None
    assert by["N50"]["days"][2]["state"]=="calendar_unknown"
    assert result["evidence_sha256"]==plans.digest({k:v for k,v in result.items() if k!="evidence_sha256"})
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=reader)
    origin="https://desk.example"
    base="/api/admin/data-center"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        assert c.get(base+"/reference").status_code==401
        assert c.post(base+"/inspect",json=scope).status_code==401
        for name,status in (("alice",403),("owner",200)):
            assert c.post("/api/auth/login",json=dict(username=name,password="ci-fixture-password-123")).status_code==200
            assert c.get(base+"/reference").status_code==status
            r=c.post(base+"/inspect",json=scope)
            assert r.status_code==status,r.text
            aquery=dict(symbol="FIXTUREA",first="2026-01-01",last="2026-01-10",after=None)
            actions=c.post(base+"/actions",json=aquery)
            assert actions.status_code==status,actions.text
            if name=="owner":
                evidence=actions.json()
                assert evidence["items"][0]["purpose"]=="Dividend"
                assert not evidence["identity_verified"] and not evidence["execution_eligible"]
                assert c.post(base+"/inspect",json=dict(scope,owner_id="foreign")).status_code==400
                assert c.post(base+"/actions",json=dict(aquery,after=["bad","bad"])).status_code==400
                eq=c.post(base+"/inspect",json=dict(first="2026-01-05",last="2026-01-06",isins=[ISIN_A,ISIN_B],indices=[])).json()
                assert [d["state"] for d in eq["items"][0]["days"]]==["observed","observed"]
                # Fixture B has 2025 history only; no Jan 2026 observation.
                assert [d["state"] for d in eq["items"][1]["days"]]==["missing_candidate","inactive_snapshot"]
            assert c.post("/api/auth/logout",json={}).status_code==200
    print("MARKET REFERENCE PASS: immutable calendar/actions/membership, actual gap classification, receipts and owner-only reads",flush=True)
