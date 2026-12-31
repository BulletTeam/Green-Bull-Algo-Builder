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
    eqcal["source"]="official_exchange_circular"
    for row in eqcal["observations"]:
        row["source_review"]=dict(fetched_at="2026-01-03T01:00:00+00:00",
                                  valid_from="2026-01-05",valid_through="2026-01-06")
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
    from gb_backend.database.builder_history import quant_market_intelligence
    intel=quant_market_intelligence(reader,now=dt.datetime(2026,1,7,5,tzinfo=dt.timezone.utc))
    assert not intel["live"] and not intel["execution_eligible"] and len(intel["spot"])==4
    assert intel["breadth"]==dict(state="observed_sample",prior="2026-01-05",day="2026-01-06",
        cohort_day="2026-01-06",catalog_count=1,matched=1,advancing=0,declining=0,unchanged=1,
        missing=0,leaders=[],laggards=[]),intel["breadth"]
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
    # The inspector reads one latest bar per instrument/date, but must also
    # expose retained source revisions instead of reporting them as duplicates
    # or silently discarding their presence. Test a second valid acquisition,
    # exact-key retry and scope isolation in a rollback-only fixture.
    with ingest.transaction() as c:
        nested=c.begin_nested()
        try:
            eqscope=dict(first="2026-01-05",last="2026-01-06",isins=[ISIN_A,ISIN_B])
            before=inspector._read_equities(c,eqscope,{})[0]
            base=before["days"][0]["observation"]
            latest=c.execute(text("""SELECT d.instrument_id,d.trade_day,d.provider,
                d.observed_at,d.open,d.high,d.low,d.close,d.volume
                FROM gb_market.daily_observations d JOIN gb_market.instruments i USING(instrument_id)
                WHERE i.isin=:isin AND d.provider='yahoo' AND d.trade_day='2026-01-05'
                ORDER BY d.observed_at DESC LIMIT 1"""),dict(isin=ISIN_A)).mappings().one()
            revision=dict(latest)
            revision["observed_at"]+=dt.timedelta(minutes=1)
            sql=text("""INSERT INTO gb_market.daily_observations
                (instrument_id,trade_day,provider,observed_at,open,high,low,close,volume)
                VALUES (:instrument_id,:trade_day,:provider,:observed_at,:open,:high,:low,:close,:volume)
                ON CONFLICT DO NOTHING""")
            c.execute(sql,revision);c.execute(sql,revision)
            items=inspector._read_equities(c,eqscope,{})
            after=items[0];updated=after["days"][0]["observation"]
            assert after["observed_days"]==before["observed_days"]==2
            assert updated["retained_revisions"]==base["retained_revisions"]+1
            assert updated["first_observed_at"]==base["first_observed_at"]
            assert dt.datetime.fromisoformat(updated["observed_at"])==revision["observed_at"]
            assert updated["close"]==base["close"]
            assert after["retained_daily_acquisition_rows"]==before["retained_daily_acquisition_rows"]+1
            assert after["multi_revision_days"]==sum(d["retained_revisions"]>1 for d in after["days"])
            assert items[1]["retained_daily_acquisition_rows"]==0 and items[1]["multi_revision_days"]==0
        finally:
            nested.rollback()
    print("EQUITY REVISION VISIBILITY PASS: latest daily bar, distinct acquisition revisions, exact-key retry, bounded instrument scope",flush=True)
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
            replay_body=dict(member=dict(exchange="NSE",symbol="FIXTUREA",weight="1"),include_reviewed_actions=True)
            unrequested=c.post("/api/workspace/labs/financial-history",json={"member":replay_body["member"]})
            assert unrequested.status_code==200 and unrequested.json()["action_history"]["status"]=="not_requested"
            assert c.post("/api/workspace/labs/financial-history",json=dict(replay_body,include_reviewed_actions="yes")).status_code==400
            replay=c.post("/api/workspace/labs/financial-history",json=replay_body)
            assert replay.status_code==200,replay.text
            action_replay=replay.json()["action_history"]
            if name=="owner":
                assert action_replay["status"]=="available" and len(action_replay["events"])==1
                event=action_replay["events"][0]
                assert event["purpose"]=="Dividend" and event["ex_day"]=="2026-01-05" and event["symbol"]=="FIXTUREA"
                assert event["same_day"]["day"]=="2026-01-05" and event["pre_event"] is None
                assert [v["day"] for v in event["after"]]==["2026-01-06"] and event["after"][0]["raw_close_change_pct"] is None
                assert event["references"][0]["report_digest"]==actions.json()["items"][0]["report_digest"]
                assert not action_replay["identity_verified"] and not action_replay["point_in_time_verified"]
                cutoff=c.post("/api/workspace/labs/financial-history",json=dict(replay_body,through_day="2026-01-06"))
                assert cutoff.status_code==200 and not cutoff.json()["action_history"]["events"],cutoff.text
                print("OWNER REVIEWED ACTION REPLAY PASS: actual symbol/EQ event, provenance and strict cutoff; no invented prior/adjusted return",flush=True)
            else:
                assert action_replay["status"]=="owner_scope_required" and not action_replay["events"] and action_replay["retained_observations"]==0
            if name=="owner":
                evidence=actions.json()
                assert evidence["items"][0]["purpose"]=="Dividend"
                assert not evidence["identity_verified"] and not evidence["execution_eligible"]
                assert c.post(base+"/inspect",json=dict(scope,owner_id="foreign")).status_code==400
                assert c.post(base+"/actions",json=dict(aquery,after=["bad","bad"])).status_code==400
                eq=c.post(base+"/inspect",json=dict(first="2026-01-05",last="2026-01-06",isins=[ISIN_A,ISIN_B],indices=[])).json()
                assert [d["state"] for d in eq["items"][0]["days"]]==["observed","observed"]
                assert eq["items"][0]["retained_daily_acquisition_rows"]>=2
                assert eq["items"][0]["multi_revision_days"]==sum(d["retained_revisions"]>1 for d in eq["items"][0]["days"])
                assert eq["items"][1]["retained_daily_acquisition_rows"]==0
                assert eq["evidence_sha256"]==plans.digest({k:v for k,v in eq.items() if k!="evidence_sha256"})
                # Fixture B has 2025 history only; no Jan 2026 observation.
                assert [d["state"] for d in eq["items"][1]["days"]]==["missing_candidate","inactive_snapshot"]
            assert c.post("/api/auth/logout",json={}).status_code==200
    print("MARKET REFERENCE PASS: immutable calendar/actions/membership, actual gap classification, receipts and owner-only reads",flush=True)
    exercise_universe_identity(pools)
    exercise_live_minute_recovery(pools)
    exercise_action_report_pages(pools,root)


def exercise_live_minute_recovery(pools):
    """Real disposable PG: exact gaps, lease fencing and partial repair commits."""
    from contextlib import contextmanager
    from zoneinfo import ZoneInfo
    from gap_recovery import enqueue_live_gaps,claim_live_gaps,settle_live_repair
    from gb_backend.database.pg_market import instrument
    ingest,reader=pools['ingest'],pools['reader']
    iid=instrument(ISIN_A,'FIXTUREA')['instrument_id']
    day=dt.date.fromisoformat(DAY)
    first=dt.datetime.combine(day,dt.time(9,15),ZoneInfo('Asia/Kolkata'))
    second=first+dt.timedelta(minutes=1)
    key='NSE_EQ|'+ISIN_A
    evidence='a'*64
    with reader.transaction() as c:
        assert c.execute(text('SELECT count(*) FROM gb_market.minute_observations')).scalar_one()==0
    for pool,sql in ((reader,'DELETE FROM gb_market.minute_gap_queue WHERE false'),
                     (ingest,'DELETE FROM gb_market.minute_observations WHERE false'),
                     (ingest,'UPDATE gb_market.minute_observations SET close=1 WHERE false')):
        try:
            with pool.transaction() as c:c.execute(text(sql))
        except DBAPIError as exc:assert exc.orig.sqlstate in ('42501','25006')
        else:raise AssertionError('unexpected minute evidence mutation privilege')
    with ingest.transaction() as conn:
        outer=conn.begin_nested()
        class FixturePool:
            @contextmanager
            def transaction(self):
                with conn.begin_nested():
                    yield conn
        scoped=FixturePool()
        def run(sql,**params):return conn.execute(text(sql),params)
        try:
            run("""INSERT INTO gb_market.minute_instrument_terms(instrument_id,segment,kind,identity_digest)
                 VALUES(CAST(:iid AS uuid),'NSE_EQ','equity',:digest)""",iid=iid,digest=evidence)
            run("""INSERT INTO gb_market.minute_source_mapping(instrument_id,segment,trade_day,provider,source_key,mapping_digest)
                 VALUES(CAST(:iid AS uuid),'NSE_EQ',:day,'upstox',:key,:digest)""",iid=iid,day=day,key=key,digest=evidence)
            # The actual connection transaction clock is used for deterministic receipt chronology.
            now=run('SELECT now()').scalar_one()
            assert enqueue_live_gaps(scoped,iid,'NSE_EQ',day,[first,second],evidence,now=now)==2
            assert enqueue_live_gaps(scoped,iid,'NSE_EQ',day,[first,second],evidence,now=now)==0
            try:
                enqueue_live_gaps(scoped,iid,'NSE_EQ',day,[first-dt.timedelta(minutes=1)],evidence,now=now)
            except DBAPIError:pass
            else:raise AssertionError('out-of-session gap accepted')
            claim=claim_live_gaps(scoped,'upstox',day)
            assert claim and set(claim['slots'])=={first,second}
            assert claim_live_gaps(scoped,'upstox',day) is None
            raw=[[first.isoformat(),100,101,99,100,12,0]]
            assert settle_live_repair(scoped,claim,raw,now)==dict(requested=2,recovered=1,pending=1)
            check_failure(lambda:settle_live_repair(scoped,claim,raw,now))
            assert run("SELECT count(*) FROM gb_market.minute_observations WHERE instrument_id=CAST(:iid AS uuid)",iid=iid).scalar_one()==1
            states=run("SELECT state FROM gb_market.minute_gap_queue WHERE instrument_id=CAST(:iid AS uuid) ORDER BY minute_start",iid=iid).scalars().all()
            assert states==['recovered','unavailable'],states
            overview=inspector.live_minute_overview(conn,day)
            assert overview['mappings'][0]['mapped_instruments']==1
            assert overview['observations'][0]['provider_minutes']==1
            assert {x['state']:x['minutes'] for x in overview['gaps']}=={'recovered':1,'unavailable':1}
            assert not overview['coverage_verified']
            assert run("SELECT count(*) FROM gb_market.minute_gap_attempts WHERE instrument_id=CAST(:iid AS uuid)",iid=iid).scalar_one()==2
            assert claim_live_gaps(scoped,'upstox',day) is None
            run("UPDATE gb_market.minute_gap_queue SET next_at=now() WHERE instrument_id=CAST(:iid AS uuid) AND state='unavailable'",iid=iid)
            retry=claim_live_gaps(scoped,'upstox',day)
            assert retry and set(retry['slots'])=={second}
            assert retry['lease_token']!=claim['lease_token']
            assert settle_live_repair(scoped,retry,[],now,outcome='rate_limited')==dict(requested=1,recovered=0,pending=1)
            assert run("SELECT count(*) FROM gb_market.minute_observations WHERE instrument_id=CAST(:iid AS uuid)",iid=iid).scalar_one()==1
            # Real identity policy lock + existing canonical lease, synthetic
            # historical day/transport only. Never hit an upstream provider.
            from downloader import guardian_recover_current_minutes
            from unittest.mock import Mock
            identity=pools['identity']
            with identity.transaction() as c:
                owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE role='owner' AND active")).scalar_one()
                prior=dict(c.execute(text("SELECT enabled,updated_by,updated_at FROM gb_identity.guardian_playbook_policy WHERE playbook='resume_missing_data_fetch'")).mappings().one())
            def set_policy(enabled):
                with identity.transaction() as c:
                    c.execute(text("UPDATE gb_identity.guardian_playbook_policy SET enabled=:enabled,updated_by=:owner,updated_at=clock_timestamp() WHERE playbook='resume_missing_data_fetch'"),dict(enabled=enabled,owner=owner))
            def due():run("UPDATE gb_market.minute_gap_queue SET next_at=now() WHERE instrument_id=CAST(:iid AS uuid) AND state IN ('pending','unavailable')",iid=iid)
            fake_clock=lambda:second+dt.timedelta(hours=1)
            fetch=Mock(return_value=[[second.isoformat(),100,101,99,100,12]])
            def repair():return guardian_recover_current_minutes(scoped,identity,guard=lambda:None,clock=fake_clock,fetch=fetch,option_fetch=fetch)
            try:
                due();set_policy(False)
                assert repair()==dict(state='paused',requested=0,recovered=0,pending=0)
                fetch.assert_not_called()
                set_policy(True)
                def revoke_then_return(*args):
                    assert args==(key,day)
                    set_policy(False)
                    return [[second.isoformat(),100,101,99,100,12]]
                fetch.side_effect=revoke_then_return
                assert repair()==dict(state='paused',requested=1,recovered=0,pending=1)
                assert run("SELECT count(*) FROM gb_market.minute_observations WHERE instrument_id=CAST(:iid AS uuid)",iid=iid).scalar_one()==1
                due();set_policy(True);fetch.side_effect=None;fetch.reset_mock()
                assert repair()==dict(state='recovered',requested=1,recovered=1,pending=0)
                fetch.assert_called_once_with(key,day)
                assert run("SELECT count(*) FROM gb_market.minute_observations WHERE instrument_id=CAST(:iid AS uuid)",iid=iid).scalar_one()==2
                fetch.reset_mock()
                assert repair()==dict(state='idle',requested=0,recovered=0,pending=0)
                fetch.assert_not_called()
            finally:
                with identity.transaction() as c:
                    c.execute(text("UPDATE gb_identity.guardian_playbook_policy SET enabled=:enabled,updated_by=:updated_by,updated_at=:updated_at WHERE playbook='resume_missing_data_fetch'"),prior)
            print('GUARDIAN GAP REPAIR PASS: real identity policy, canonical lease, late revoke discards response, exact data, no duplicate fetch',flush=True)
        finally:
            outer.rollback()
    print('LIVE MINUTE RECOVERY PASS: real PG queue, exact source, leases, partial and rate-limited evidence',flush=True)



def exercise_universe_snapshot(pools,root):
    """Recorded exchange CSV through refresh, PG evidence and inspector."""
    from hashlib import sha256
    from test_reference_coverage import UNIVERSE_FIXTURE,fixture_rows,fixture_csv,refresh_fixture
    ingest,reader=pools["ingest"],pools["reader"]
    rows=fixture_rows()
    isin,original=rows[1][6],rows[1][0]
    renamed="GBFIXTURENEW"
    first,rename_day,absent_day,relist_day=("2025-12-01","2025-12-02","2025-12-03","2025-12-04")
    scope=dict(first=first,last=relist_day,isins=[isin],indices=[])
    def catalog():
        return inspector.inspect(reader,scope)["items"][0]
    path=root/"recorded-universe.db"
    with sqlite3.connect(path) as c:
        c.executescript(SCHEMA)
        raw=UNIVERSE_FIXTURE.read_bytes()
        assert refresh_fixture(c,raw,first,ingest)==150
        initial=catalog()
        stable_id=initial["identity"]["instrument_id"]
        assert initial["instrument_catalog"]["state"]=="listed"
        assert initial["instrument_catalog"]["symbol"]==original
        assert initial["instrument_catalog"]["listing_intervals"]==[dict(
            listed_from=first,absent_from=None,evidence_digest_from=sha256(raw).hexdigest(),
            evidence_digest_to=None)]
        assert initial["instrument_catalog"]["exchange_metadata"]["paid_up_value"]=="5"
        assert initial["instrument_catalog"]["exchange_metadata"]["market_lot"]==1
        assert initial["instrument_catalog"]["exchange_metadata"]["face_value"]=="5"
        assert refresh_fixture(c,raw,first,ingest)==150
        assert catalog()["instrument_catalog"]==initial["instrument_catalog"]

        # Stable identity and exact evidence of the rename.
        rows[1][0]=renamed
        rows[1][4]=rows[1][5]=rows[1][7]=""
        raw_rename=fixture_csv(rows)
        assert refresh_fixture(c,raw_rename,rename_day,ingest)==150
        renamed_item=catalog()
        assert renamed_item["identity"]["instrument_id"]==stable_id
        assert renamed_item["identity"]["symbol"]==renamed
        history=renamed_item["instrument_catalog"]["symbol_history"]
        assert [(r["symbol"],r["valid_from"],r["valid_to"]) for r in history]==[
            (original,first,rename_day),(renamed,rename_day,None)]
        metadata=renamed_item["instrument_catalog"]["exchange_metadata"]
        assert all(metadata[k] is None for k in ("paid_up_value","market_lot","face_value"))
        assert metadata["source_digest"]==sha256(raw_rename).hexdigest()

        # Transport truncation, undersized response and malformed row are
        # rejected before either database can change.
        cache_before=tuple(c.iterdump())
        with reader.transaction() as db:
            def counts():
                return tuple(db.execute(text("SELECT count(*) FROM gb_market."+t)).scalar_one()
                    for t in ("instrument_symbol_history","instrument_listing_intervals",
                              "instrument_exchange_metadata","universe_observations","reference_batches"))
            pg_before=counts()
        for payload,length in ((raw_rename[:-8],None),
                               (fixture_csv(rows[:111]),None),
                               (fixture_csv(rows[:141]),len(raw_rename))):
            check_failure(lambda:refresh_fixture(c,payload,absent_day,ingest,length=length))
            assert tuple(c.iterdump())==cache_before
            assert catalog()["instrument_catalog"]==renamed_item["instrument_catalog"]
        with reader.transaction() as db:
            assert counts()==pg_before

        # An independently stale local cache cannot bypass the central count.
        with sqlite3.connect(":memory:") as empty:
            empty.executescript(SCHEMA)
            check_failure(lambda:refresh_fixture(empty,fixture_csv(rows[:111]),absent_day,ingest))
            assert empty.execute("SELECT count(*) FROM universe").fetchone()[0]==0

        # Delisting is recorded as absence, not deletion or an invented
        # official delisting date; the same ID survives.
        raw_absent=fixture_csv(rows[:1]+rows[2:])
        assert refresh_fixture(c,raw_absent,absent_day,ingest)==149
        absent=catalog()
        assert absent["identity"]["instrument_id"]==stable_id
        assert absent["instrument_catalog"]["state"]=="delisted"
        intervals=absent["instrument_catalog"]["listing_intervals"]
        assert intervals[0]["absent_from"]==absent_day
        assert intervals[0]["evidence_digest_to"]==sha256(raw_absent).hexdigest()
        assert absent["days"][2]["membership"]["active"] is False

        # Relisting opens a second interval, not a second instrument.
        rows[1][4],rows[1][5],rows[1][7]="2","1","2"
        assert refresh_fixture(c,fixture_csv(rows),relist_day,ingest)==150
        relisted=catalog()
        assert relisted["identity"]["instrument_id"]==stable_id
        assert relisted["instrument_catalog"]["state"]=="listed"
        assert [(r["listed_from"],r["absent_from"]) for r in relisted["instrument_catalog"]["listing_intervals"]]==[
            (first,absent_day),(relist_day,None)]
        assert [(r["symbol"],r["valid_from"],r["valid_to"]) for r in relisted["instrument_catalog"]["symbol_history"]]==[
            (original,first,rename_day),(renamed,rename_day,absent_day),(renamed,relist_day,None)]
        assert relisted["instrument_catalog"]["exchange_metadata"]["face_value"]=="2"

    # The existing archive lane can replay daily membership without erasing
    # point-in-time exchange metadata or duplicating stable IDs.
    cursor=None
    while True:
        plan=plans.universe_plan(path,cursor)
        store.apply_reference(ingest,plan,plans.report(plan)["sha256"])
        cursor=plan["next"]
        if cursor is None:break
    assert catalog()["instrument_catalog"]==relisted["instrument_catalog"]
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=reader)
    origin="https://desk.example"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        assert c.post("/api/auth/login",json=dict(username="owner",password="ci-fixture-password-123")).status_code==200
        response=c.post("/api/admin/data-center/inspect",json=scope)
        assert response.status_code==200,response.text
        assert response.json()["items"][0]["instrument_catalog"]==relisted["instrument_catalog"]
        assert c.post("/api/auth/logout",json={}).status_code==200
    print("NSE UNIVERSE PASS: recorded refresh, stable rename, absence/relist, nullable metadata and inspector",flush=True)


def exercise_a02_acquisition(pools,root):
    """Recorded-frame fixture through actual ingest, PostgreSQL and owner API."""
    from pathlib import Path
    from unittest.mock import Mock
    import pandas as pd
    from equity_ingest import save_prices,due_daily_repairs
    from gb_backend.database import pg_market as pg
    ingest,reader=pools['ingest'],pools['reader']
    path=root/'a02-acquisition.db';calendar_path=root/'a02-official-calendar.db'
    isin='INE000C01003';symbol='A02FIXTURE';special='2025-10-21';previous='2025-10-20'
    with connect(calendar_path) as c:
        import_sessions(c,(Path(__file__).parent/'reference_data/nse_reviewed_sessions.csv').read_bytes())
    for first,last in ((special,special),('2026-01-15','2026-01-26')):
        plan=plans.calendar_plan(calendar_path,first,last)
        store.apply_reference(ingest,plan,plans.report(plan)['sha256'])
    def frame(days):
        return pd.DataFrame([dict(Open=100,High=110,Low=90,Close=105,Volume=12,**{'Adj Close':99}) for _ in days],index=pd.to_datetime(days))
    with sqlite3.connect(path) as c:
        c.executescript(SCHEMA)
        c.execute("INSERT INTO universe VALUES(?,?,NULL,'EQ',NULL,1,'2026-01-05','{}')",(isin,symbol))
        c.execute("INSERT INTO universe_history VALUES(?,?,?,'EQ',1)",(isin,special,symbol));c.commit()
        plan=plans.universe_plan(path)
        store.apply_reference(ingest,plan,plans.report(plan)['sha256'])
        assert due_daily_repairs(ingest,[(isin,symbol)],dt.datetime.now(dt.timezone.utc).isoformat(),limit=1)==[(isin,symbol,special)]
        assert due_daily_repairs(ingest,[(isin,'WRONGSYMBOL')],dt.datetime.now(dt.timezone.utc).isoformat(),limit=1)==[]
        ticker=Mock();ticker.history.side_effect=[frame([previous,'2026-01-05']),frame([])]
        assert save_prices(c,isin,ticker,pool=ingest,can_continue=lambda:True)==2
        calls=[x.kwargs for x in ticker.history.call_args_list]
        assert calls[0]['period']=='max' and not calls[0]['auto_adjust']
        assert calls[1]['start']==special and calls[1]['end']=='2025-10-22'
        assert due_daily_repairs(ingest,[(isin,symbol)],dt.datetime.now(dt.timezone.utc).isoformat(),limit=1)==[]
        today=dt.date(2026,12,6)
        assert pg.yahoo_acquisition_state(ingest,isin,symbol,today)==dict(last='2026-01-05',full=True,repair=None)
        # Cache loss or advancement must never set the central watermark.
        c.execute('DELETE FROM daily_bars');c.commit()
        ticker.history.side_effect=None;ticker.history.return_value=frame(['2026-01-06'])
        assert save_prices(c,isin,ticker,pool=ingest,can_continue=lambda:True)==1
        assert ticker.history.call_args.kwargs['start']=='2025-12-22'
        ticker.reset_mock()
        for kwargs in (dict(can_continue=lambda:False),dict(volumes=(root/'unavailable-volume',))):
            try:save_prices(c,isin,ticker,pool=ingest,**kwargs)
            except InterruptedError:pass
            else:raise AssertionError('guard bypass')
        ticker.history.assert_not_called()
    with reader.transaction() as c:
        assert c.execute(text("SELECT count(*) FROM gb_market.daily_observations d JOIN gb_market.instruments i USING(instrument_id) WHERE i.isin=:isin"),dict(isin=isin)).scalar_one()==3
        attempts=c.execute(text("SELECT state FROM gb_market.sync_run_receipts WHERE scope->>'kind'='yahoo_acquisition' AND scope->>'isin'=:isin"),dict(isin=isin)).scalars().all()
        assert sorted(attempts)==sorted(['imported','source_empty','imported','paused','low_storage']),attempts
    auth=PgIdentity(pools['identity'],pools['workspace'],market_reader=reader)
    origin='https://desk.example';route='/api/admin/data-center/inspect'
    scope=dict(first=previous,last='2025-10-22',isins=[isin],indices=['N50'])
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={'Origin':origin}) as c:
        assert c.post(route,json=scope).status_code==401
        for user,status in (('alice',403),('owner',200)):
            assert c.post('/api/auth/login',json=dict(username=user,password='ci-fixture-password-123')).status_code==200
            result=c.post(route,json=scope)
            assert result.status_code==status,result.text
            if user=='owner':
                items=result.json()['items'];eq=next(x for x in items if x['kind']=='equity');index=next(x for x in items if x['kind']=='index_minute')
                first,gap,unknown=eq['days'];obs=first['observation']
                assert obs['close']=='105.00000000' and obs['adjusted_close']=='99.00000000' and obs['price_basis']=='auto_adjust_false'
                assert obs['acquisition_request']['request_window']['period']=='max'
                assert gap['gap']['kind']=='provider_empty' and gap['observation'] is None
                assert gap['repair_attempt']['state']=='source_empty' and eq['latest_acquisition']['state']=='low_storage'
                assert unknown['calendar']['status']=='unknown' and unknown['gap']['kind']=='unknown'
                assert index['days'][1]['expected_minutes']==60
                assert index['days'][1]['missing_ranges']==[[825,885]]
                closed=c.post(route,json=dict(first='2026-01-15',last='2026-01-16',isins=[],indices=['N50'])).json()['items'][0]['days']
                assert closed[0]['expected_minutes']==0 and closed[1]['expected_minutes'] is None
            assert c.post('/api/auth/logout',json={}).status_code==200
    exercise_yahoo_history(pools)
    print('A02 ACQUISITION PASS: canonical ingestion, exact calendar, central watermark, guard and authenticated inspector',flush=True)


def exercise_yahoo_history(pools):
    """Replay a recorded maximum Yahoo response against the full recorded NSE membership."""
    import gzip
    from contextlib import contextmanager
    from pathlib import Path
    from test_reference_coverage import refresh_fixture
    from test_yahoo_history_archive import recording
    from gb_backend.database import pg_market as pg

    data=recording()
    isin,symbol=data["isin"],data["symbol"]
    raw=gzip.decompress((Path(__file__).parent/"fixtures/gb_01_02/EQUITY_L_2026-12-07.csv.gz").read_bytes())
    acquired=dt.datetime.fromisoformat(data["rows"][0][-1])
    day=acquired.astimezone(pg.IST).date()
    with pools["ingest"].transaction() as conn:
        outer=conn.begin_nested()
        try:
            class ArchiveTransaction:
                service="ingest"
                @contextmanager
                def transaction(self):
                    with conn.begin_nested():
                        yield conn
            pool=ArchiveTransaction()
            with sqlite3.connect(":memory:") as cache:
                cache.executescript(SCHEMA)
                assert refresh_fixture(cache,raw,"2026-12-07",pool)==2651
            def publish():
                return pg.publish_yahoo_rows(pool,isin,symbol,data["rows"],json.dumps(data["request"]),lambda:None)
            def status():
                return pg.yahoo_history_coverage(conn,day)
            assert status()["instruments"]==2651
            initial=status()["counts"]["missing_max"]
            interrupted=publish()
            assert next(interrupted)==248
            interrupted.close()
            assert not pg.yahoo_acquisition_state(pool,isin,symbol,day)["full"]
            assert status()["counts"]["missing_max"]==initial
            assert sum(publish())==sum(publish())==len(data["rows"])
            receipts=conn.execute(text("""SELECT scope FROM gb_market.sync_run_receipts
                WHERE scope->>'kind'='yahoo_response' AND scope->>'isin'=:isin"""),dict(isin=isin)).scalars().all()
            assert len(receipts)==1
            manifest=receipts[0]
            batches=conn.execute(text("""SELECT sum(observation_count) FROM gb_market.import_batches
                WHERE digest=ANY(:ids) AND kind='daily'"""),dict(ids=manifest["batch_digests"])).scalar_one()
            assert batches==manifest["rows"]==634 and len(manifest["batch_digests"])==3
            assert (manifest["first"],manifest["last"])==("2024-05-15","2026-12-04")
            assert pg.yahoo_acquisition_state(pool,isin,symbol,day)["last"]=="2026-12-04"
            assert not pg.yahoo_acquisition_state(pool,isin,symbol+"-OTHER",day)["full"]
            assert status()["counts"]["missing_max"]==initial-1 and status()["with_max_response"]>=1
            assert pg.yahoo_history_coverage(conn,day+dt.timedelta(days=1))["counts"]["stale_acquisition"]>=1
            identity=pg.instrument(isin,symbol)["instrument_id"]
            page=pg.instrument_history(pool,identity,daily_limit=250)
            items=page["daily_observations"]
            while page["daily_next"]:
                page=pg.instrument_history(pool,identity,daily_after=page["daily_next"],daily_limit=250)
                items.extend(page["daily_observations"])
            assert len(items)==634
            for item,source in zip(items,data["rows"]):
                assert (item["trade_day"],item["price_basis"])==(source[1],"auto_adjust_false")
                assert item["close"]==str(pg.price(source[6])) and item["volume"]==source[7]
                assert item["adjusted_close"]==str(pg.price(source[8]))
            pg.record_yahoo_attempt(pool,isin,symbol,data["request"],None,dt.datetime.now(dt.timezone.utc),
                                    "failed",0,"TimeoutError")
            assert status()["counts"]["failed"]>=1 and status()["with_max_response"]>=1
        finally:
            outer.rollback()
    print("YAHOO ARCHIVE PASS: 634 recorded days, 3 durable batches, 2651 NSE members",flush=True)


def exercise_spot_acquisition(pools,root):
    """Exact source separated from legacy, real central cursor and reviewed repair."""
    from pathlib import Path
    from unittest.mock import Mock
    from downloader import acquire_spot
    from gb_backend.database import pg_index_minutes as pg
    ingest,reader=pools['ingest'],pools['reader'];special='2025-10-21';first=dt.date.fromisoformat(special)
    calendar=root/'a02-spot-calendar.db'
    with connect(calendar) as c:import_sessions(c,(Path(__file__).parent/'reference_data/nse_reviewed_sessions.csv').read_bytes())
    plan=plans.calendar_plan(calendar,special,special)
    store.apply_reference(ingest,plan,plans.report(plan)['sha256'])
    # N50: empty response is durable evidence, not a synthetic minute; exact reviewed repair remains empty.
    empty=Mock(return_value=[])
    r=acquire_spot('N50',pool=ingest,first=special,max_windows=1,fetch=empty,guard=lambda:None)
    assert r['windows']==2 and r['observations']==0
    assert empty.call_args_list[0].args[1:]==(first,first+dt.timedelta(days=27))
    assert empty.call_args_list[1].args[1:]==(first,first)
    # BN: preserve all source bars in the verified special session, fill one real missing minute.
    rows=[[f'{special}T{m//60:02d}:{m%60:02d}:00+05:30',100,101,99,100,0,0] for m in range(825,885)]
    stray=[[f'{special}T13:44:00+05:30',100,101,99,100,0,0],
           [f'{special}T14:45:00+05:30',100,101,99,100,0,0]]
    fetch=Mock(side_effect=[stray+rows[:-1],stray+rows])
    result=acquire_spot('BN',pool=ingest,first=special,max_windows=1,fetch=fetch,guard=lambda:None)
    assert result['windows']==2 and result['observations']==119
    assert pg.spot_acquisition_state(ingest,'BN',first,dt.date.today())['repair'] is None
    scope=dict(first=special,last=special,isins=[],indices=['N50','BN'],index_source='upstox_spot')
    by={x['identity']['instrument']:x['days'][0] for x in inspector.inspect(reader,scope)['items']}
    assert by['N50']['gap']['kind']=='provider_empty' and by['N50']['missing_ranges']==[[825,885]]
    assert by['BN']['gap']['kind']=='observed' and by['BN']['covered_minutes']==60 and by['BN']['missing_ranges']==[]
    assert by['BN']['repair_attempt']['source_digest'] and by['BN']['repair_attempt']['state']=='imported'
    # The existing legacy archive remains a separate source, not a fallback.
    legacy=inspector.inspect(reader,dict(scope,index_source='legacy_gb_spot'))['items']
    assert all(x['identity']['source']=='legacy_gb_spot' and x['days'][0]['observed_minutes']==0 for x in legacy)
    # Resume the next bounded date window, while empty repair is cooled down.
    nxt=Mock(return_value=[])
    result=acquire_spot('N50',pool=ingest,first=special,max_windows=1,fetch=nxt,guard=lambda:None)
    assert result['windows']==1 and nxt.call_args.args[1]==first+dt.timedelta(days=28)
    for reason in ('paused','low_storage'):
        nxt.reset_mock()
        try:acquire_spot('N50',pool=ingest,first=special,max_windows=1,fetch=nxt,guard=lambda:reason)
        except InterruptedError:pass
        else:raise AssertionError('spot acquisition guard bypass')
        nxt.assert_not_called()
    with reader.transaction() as c:
        assert c.execute(text("SELECT count(*) FROM gb_market.index_minute_bars WHERE source='upstox_spot'")).scalar_one()==60
        assert c.execute(text("SELECT count(*) FROM gb_market.sync_run_receipts WHERE scope->>'kind'='upstox_acquisition' AND state IN ('paused','low_storage')")).scalar_one()==2
    auth=PgIdentity(pools['identity'],pools['workspace'],market_reader=reader)
    origin='https://desk.example';route='/api/admin/data-center/inspect'
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={'Origin':origin}) as client:
        assert client.post(route,json=scope).status_code==401
        for user,status in (('alice',403),('owner',200)):
            assert client.post('/api/auth/login',json=dict(username=user,password='ci-fixture-password-123')).status_code==200
            response=client.post(route,json=scope)
            assert response.status_code==status,response.text
            if user=='owner':
                items=response.json()['items']
                assert all(x['identity']['source']=='upstox_spot' for x in items)
                assert {x['identity']['instrument']:x['days'][0]['covered_minutes'] for x in items}=={'N50':0,'BN':60}
                assert client.post(route,json=dict(scope,index_source='arbitrary')).status_code==400
                assert client.post(route,json=dict(scope,unexpected=True)).status_code==400
            assert client.post('/api/auth/logout',json={}).status_code==200
    print('A02 SPOT PASS: separate source, central cursor, real reviewed repair, empty evidence and guard',flush=True)



def exercise_a03_calendar(pools,root):
    """Official circular -> production loader -> PostgreSQL -> authorized inspector."""
    from pathlib import Path
    from reference_ingest import load_official_calendar
    from gb_backend.market_data.chart_sessions import reviewed_calendar_day
    ingest,reader=pools['ingest'],pools['reader']
    raw=(Path(__file__).parent/'reference_data/nse_reviewed_sessions.csv').read_bytes()
    # This integration suite shares the disposable cluster with the
    # two-date Market Intelligence fixture. Count only this import's delta.
    with reader.transaction() as c:
        before=c.execute(text('SELECT count(*) FROM gb_market.reviewed_session_sources')).scalar_one()
    first=load_official_calendar(ingest,raw)
    second=load_official_calendar(ingest,raw)
    assert len(first)==6 and all(x['state']=='imported' for x in first)
    assert all(x['state']=='already_imported' for x in second)
    with reader.transaction() as c:
        count=c.execute(text('SELECT count(*) FROM gb_market.reviewed_session_sources')).scalar_one()
        assert count-before==sum(x['observations'] for x in first)
        rows=inspector.calendar_rows(c,'2024-03-01','2024-03-03')
        split=reviewed_calendar_day(rows,'NSE_EQ','2024-03-02')
        assert split['spans']==[[555,600],[690,750]] and split['source_url'].endswith('MSD60677.pdf')
        assert split['source_review']['valid_from']==split['source_review']['valid_through']=='2024-03-02'
        assert split['source_review']['fetched_at'] and len(rows)==2
        holiday=reviewed_calendar_day(inspector.calendar_rows(c,'2026-01-15','2026-01-16'),'NSE_EQ','2026-01-15')
        assert holiday['status']=='closed' and holiday['source_review']['valid_through']=='2026-01-15'
        assert reviewed_calendar_day(rows,'NSE_EQ','2024-03-03')['status']=='unknown'
        for segment in ('NSE_EQ','NSE_FNO'):
            for day in ('2021-11-04','2022-10-24','2023-11-12'):
                historical=reviewed_calendar_day(inspector.calendar_rows(c,day,day),segment,day)
                assert historical['status']=='open' and historical['spans']==[[1095,1155]]
                assert historical['source_review']['valid_from']==historical['source_review']['valid_through']==day
                assert historical['source_url'].startswith('https://nsearchives.nseindia.com/content/circulars/')
            for day in ('2022-03-18','2023-03-07'):
                historical=reviewed_calendar_day(inspector.calendar_rows(c,day,day),segment,day)
                assert historical['status']=='closed' and historical['spans']==[]
            for day in ('2020-01-27','2023-06-28','2023-06-29'):
                assert reviewed_calendar_day(inspector.calendar_rows(c,day,day),segment,day)['status']=='unknown'
    for pool in (reader,ingest):
        try:
            with pool.transaction() as c:c.execute(text('DELETE FROM gb_market.reviewed_session_sources'))
        except DBAPIError:pass
        else:raise AssertionError('Calendar source evidence was mutable')
    auth=PgIdentity(pools['identity'],pools['workspace'],market_reader=reader)
    origin='https://desk.example';route='/api/admin/data-center/inspect'
    scope=dict(first='2024-03-02',last='2024-03-03',isins=[],indices=['N50'],index_source='upstox_spot')
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={'Origin':origin}) as client:
        assert client.post(route,json=scope).status_code==401
        for user,status in (('alice',403),('owner',200)):
            assert client.post('/api/auth/login',json=dict(username=user,password='ci-fixture-password-123')).status_code==200
            response=client.post(route,json=scope);assert response.status_code==status,response.text
            if user=='owner':
                days=response.json()['items'][0]['days']
                assert days[0]['calendar']['source_review']==split['source_review']
                assert days[0]['expected_minutes']==105 and days[0]['missing_ranges']==[[555,600],[690,750]]
                assert days[1]['calendar']['source_review'] is None and days[1]['gap']['kind']=='unknown'
            assert client.post('/api/auth/logout',json={}).status_code==200
    print('A03 CALENDAR PASS: official circulars, exact split session, source provenance, idempotency and owner inspection',flush=True)


def exercise_universe_identity(pools):
    """Real PG migration, snapshot events, replay, history, and least privilege.

    A rollback-only fixture uses the already imported market instrument and
    bars. No real exchange snapshot or live provider coverage is claimed.
    """
    from contextlib import contextmanager
    from pg_market_ci import exercise_universe_catalog
    from gb_backend.database.pg_market import instrument,instrument_catalog,instrument_history
    from hashlib import sha256
    ingest,reader=pools['ingest'],pools['reader']
    first,renamed,absent,relisted=('2026-03-02','2026-03-03','2026-03-04','2026-03-05')
    identity=instrument(ISIN_A,'FIXTUREA')['instrument_id']
    fixture=[dict(isin='INEFIX'+f'{n:06d}',symbol=f'GBTEST{n}',name=None,series='EQ',listed_on=None)
             for n in range(101)]
    base=dict(isin=ISIN_A,symbol='FIXTUREA',name='Fixture company',series='EQ',listed_on='2025-01-01',
              paid_up_value='5.00',market_lot='1',face_value=None)
    def plan(day,rows):
        # Digest is of the synthetic recorded fixture serialization, not a claim of live NSE evidence.
        raw=plans.canonical(rows).encode()
        return store.universe_snapshot_plan(rows,day+'T18:00:00+05:30',sha256(raw).hexdigest())
    with reader.transaction() as c:
        from pg_migrate import HEADS
        assert c.execute(text('SELECT version_num FROM public.alembic_version')).scalar_one()==HEADS['market']
        for table in ('instrument_symbol_history','instrument_listing_intervals','instrument_exchange_metadata'):
            assert c.execute(text('SELECT count(*) FROM gb_market.'+table)).scalar_one()==0
    for sql in ('UPDATE gb_market.instrument_symbol_history SET valid_to=NULL WHERE false',
                'UPDATE gb_market.instrument_listing_intervals SET absent_from=NULL WHERE false',
                'DELETE FROM gb_market.instrument_exchange_metadata WHERE false'):
        try:
            with reader.transaction() as c:c.execute(text(sql))
        except DBAPIError as exc:assert exc.orig.sqlstate in ('42501','25006')
        else:raise AssertionError('reader unexpectedly allowed universe write')
    with ingest.transaction() as c:
        outer=c.begin_nested()
        try:
            class TransactionFixture:
                service='ingest'
                @contextmanager
                def transaction(self):
                    with c.begin_nested():yield c
            pool=TransactionFixture()
            def apply(p):return store.apply_reference(pool,p,plans.report(p)['sha256'])
            snapshots=[plan(first,[base,*fixture]),plan(renamed,[dict(base,symbol='FIXTUREA-NEW'),*fixture]),
                       plan(absent,fixture),plan(relisted,[dict(base,symbol='FIXTUREA-NEW',market_lot=2),*fixture])]
            digests=[plans.report(p)['sha256'] for p in snapshots]
            assert apply(snapshots[0])['event_counts']['listed']==102
            assert apply(snapshots[0])['state']=='already_imported'
            assert apply(snapshots[1])['event_counts']['symbol_changed']==1
            # A legacy history page is never interpreted as a complete list.
            legacy=plans.universe_row(ISIN_A,'FIXTUREA-NEW',None,'EQ',None,1,renamed)
            legacy_plan=dict(version=1,kind='universe',source='stored_sqlite_nse_catalog',scope=dict(after=None,limit=250),
                instruments=[instrument(ISIN_A,'FIXTUREA-NEW')],observations=[legacy],next=None)
            assert apply(legacy_plan)['state']=='imported'
            assert len(instrument_catalog(pool,renamed))==102
            assert apply(snapshots[2])['event_counts']['delisted']==1
            assert identity not in {r['instrument_id'] for r in instrument_catalog(pool,absent)}
            assert len(instrument_history(pool,identity)['daily_observations'])==2
            assert apply(snapshots[3])['event_counts']['relisted']==1
            before=instrument_history(pool,identity)
            assert apply(snapshots[3])['state']=='already_imported'
            same_day=dict(snapshots[3],scope=dict(snapshots[3]['scope'],observed_at=relisted+'T13:00:00+00:00'))
            assert apply(same_day)['state']=='already_imported'
            assert instrument_history(pool,identity)==before
            assert c.execute(text('SELECT count(*) FROM gb_market.instruments WHERE exchange=\'NSE\' AND isin=:i'),dict(i=ISIN_A)).scalar_one()==1
            receipts=c.execute(text("""SELECT source_digest,scope FROM gb_market.sync_run_receipts
              WHERE scope->>'kind'='nse_universe_snapshot' ORDER BY scope->>'snapshot_day'""")).mappings().all()
            assert [r['source_digest'] for r in receipts]==digests
            assert [r['scope']['previous_snapshot_digest'] for r in receipts]==[None,*digests[:-1]]
            assert receipts[2]['scope']['events']['delisted']==1
            check_failure(lambda:plan('2026-03-06',fixture[:99]))
            # >=100 rows but below 80% of the last accepted complete universe.
            # First grow the fixture to 152; then a 101-row file must not delist anything.
            extra=[dict(isin='INEFIX'+f'{n:06d}',symbol=f'GBTEST{n}',name=None,series='EQ') for n in range(101,151)]
            grown=plan('2026-03-06',[dict(base,symbol='FIXTUREA-NEW',market_lot=2),*fixture,*extra]);apply(grown)
            after_growth=instrument_history(pool,identity)
            check_failure(lambda:apply(plan('2026-03-07',fixture)))
            assert len(instrument_catalog(pool,'2026-03-07'))==152
            check_failure(lambda:apply(plan(relisted,[base,*fixture])))
            assert instrument_history(pool,identity)==after_growth
            exercise_universe_catalog(pool,identity,first,renamed,absent,relisted,[p["scope"]["raw_digest"] for p in snapshots])
            # Even ingest cannot rewrite a closed interval or alter identity evidence.
            try:
                with c.begin_nested():c.execute(text("UPDATE gb_market.instrument_listing_intervals SET absent_from='2026-03-05' WHERE instrument_id=:i AND listed_from=:d"),dict(i=uuid.UUID(identity),d=dt.date.fromisoformat(first)))
            except DBAPIError:pass
            else:raise AssertionError('closed listing interval rewritten')
        finally:outer.rollback()
    print('GB-01-01 RUN2 PASS: exact snapshot replay, ISIN rename, absence, relisting, metadata, historical prices and reader isolation',flush=True)


def exercise_equity_events(pools,root,auth,owner_token,trader_token):
    """Disposable real-PG fixture: extraction, evidence, replay, owner gate and ACLs."""
    from pathlib import Path
    from zoneinfo import ZoneInfo
    from desk_auth import Denied
    from gb_backend.database.pg_market import instrument
    from gb_backend.database.reference_event_plans import event_plan,validate_event_plan
    from gb_backend.database.reference_event_store import apply_event_plan
    from gb_backend.database.reference_event_reader import owner_event_search
    ingest,reader=pools['ingest'],pools['reader']
    now=dt.datetime.now(dt.timezone.utc)
    stamp=now-dt.timedelta(days=1)
    day=stamp.astimezone(ZoneInfo('Asia/Kolkata')).date()
    fiscal=(day-dt.timedelta(days=40)).isoformat()
    upcoming=(day+dt.timedelta(days=7)).isoformat()
    dividend=(day+dt.timedelta(days=5)).isoformat()
    suffix=uuid.uuid4().hex[:6].upper()
    isin='INEEVT'+suffix
    ident=instrument(isin,'EVT'+suffix)
    instrument_id=uuid.UUID(ident['instrument_id'])
    path=Path(root)/('equity-events-'+suffix+'.db')
    raw=json.dumps({'Earnings Date':[upcoming,upcoming],'Ex-Dividend Date':dividend})
    history=json.dumps(dict(index=[fiscal],columns=['epsActual'],data=[[12.5]]))
    with sqlite3.connect(path) as c:
        c.executescript(SCHEMA)
        for dataset,payload in (('calendar',raw),('earnings_history',history)):
            c.execute('INSERT INTO snapshots VALUES(?,?,?,?,?,?)',
                      (isin,dataset,day.isoformat(),'yahoo',payload,stamp.isoformat()))
            c.execute('INSERT INTO sync_state VALUES(?,?,?,?,?,?)',
                      (isin,dataset,stamp.isoformat(),stamp.isoformat(),'ok',''))
    with ingest.transaction() as c:
        c.execute(text("""INSERT INTO gb_market.instruments
             (instrument_id,exchange,canonical_key,symbol,isin)
             VALUES(:instrument_id,:exchange,:canonical_key,:symbol,:isin)"""),
             dict(ident,instrument_id=instrument_id))
    plan=event_plan(path,isin,now=now)
    digest=validate_event_plan(plan,now=now)
    check_failure(lambda:apply_event_plan(ingest,plan,'0'*64,now=now))
    check_failure(lambda:apply_event_plan(reader,plan,digest,now=now))
    result=apply_event_plan(ingest,plan,digest,now=now)
    assert result['state']=='imported' and result['inserted_observations']==3
    replay=apply_event_plan(ingest,plan,digest,now=now)
    assert replay['state']=='already_imported' and replay['inserted_observations']==0
    query=dict(instrument_id=str(instrument_id),first=fiscal,last=upcoming,category='earnings',limit=1)
    for token in ('not-a-valid-session',trader_token):
        try:owner_event_search(auth,token,query)
        except Denied:pass
        else:raise AssertionError('non-owner obtained event evidence')
    page=owner_event_search(auth,owner_token,query)
    assert page['coverage']==dict(earnings_history='available',calendar='available',announcements='missing')
    assert page['observations'][0]['date_kind']=='fiscal_period_end'
    assert page['observations'][0]['raw_payload']==history and page['next']
    next_page=owner_event_search(auth,owner_token,dict(query,after=page['next']))
    assert next_page['observations'][0]['date_kind']=='expected_earnings_date'
    assert next_page['observations'][0]['raw_payload']==raw and next_page['next'] is None
    events=owner_event_search(auth,owner_token,dict(query,category='event'))
    assert len(events['observations'])==1 and events['observations'][0]['event_day']==dividend
    announcements=owner_event_search(auth,owner_token,dict(query,category='announcement'))
    assert announcements['observations']==[] and announcements['coverage']['announcements']=='missing'
    assert not announcements['exchange_announcements_verified']
    for role,statements in ((reader,("DELETE FROM gb_market.equity_event_observations WHERE false",
                                     "UPDATE gb_market.equity_event_imports SET observation_count=0 WHERE false",
                                     "INSERT INTO gb_market.equity_event_imports SELECT * FROM gb_market.equity_event_imports WHERE false")),
                            (ingest,("UPDATE gb_market.equity_event_observations SET raw_payload='{}' WHERE false",
                                     "DELETE FROM gb_market.equity_event_imports WHERE false",
                                     "TRUNCATE gb_market.equity_event_observations"))):
        for statement in statements:
            try:
                with role.transaction() as c:c.execute(text(statement))
            except DBAPIError as exc:assert exc.orig.sqlstate in ('42501','25006','55000')
            else:raise AssertionError('event evidence mutation allowed')
    with sqlite3.connect(path) as c:
        c.execute("UPDATE sync_state SET status='error' WHERE dataset='calendar'")
    later=dt.datetime.now(dt.timezone.utc)
    failed_plan=event_plan(path,isin,now=later)
    failed=apply_event_plan(ingest,failed_plan,validate_event_plan(failed_plan,now=later),now=later)
    assert failed['inserted_observations']==0 and failed['coverage']['calendar']=='failed'
    current=owner_event_search(auth,owner_token,dict(query,category=None,limit=20))
    assert len(current['observations'])==3 and current['coverage']['calendar']=='failed'
    print('GB-01-08 EVENT PASS: actual PG raw evidence, replay, owner isolation, category/date filters, immutable roles, failure coverage',flush=True)



def exercise_action_report_pages(pools,root):
    """A paged reviewed report cannot be rebound to another source or cursor."""
    from contextlib import closing
    from copy import deepcopy

    path=root/"reviewed-action-page-fixture.db"
    raw=(b"SYMBOL,SERIES,PURPOSE,EX-DATE,RECORD DATE\n"
         b"PAGEDFIX,EQ,Dividend,05-Jan-2026,06-Jan-2026\n"
         b"PAGEDFIX,EQ,Bonus,06-Jan-2026,07-Jan-2026\n")
    with closing(actions_connect(path)) as conn:
        assert import_actions(conn,raw,ACTIONS)==2
    first=plans.actions_plan(path,limit=1)
    last=plans.actions_plan(path,after=first["next"],limit=1)
    ingest,reader=pools["ingest"],pools["reader"]
    def apply(plan):
        return store.apply_reference(ingest,plan,plans.report(plan)["sha256"])
    assert apply(first)["state"]=="imported"
    assert apply(first)["state"]=="already_imported"
    key=first["observations"][0]["report_digest"]
    wrong=deepcopy(last)
    wrong["observations"][0]["source_url"]="https://www.nseindia.com/companies-listing"
    skipped=deepcopy(last)
    selected=last["observations"][0]
    skipped["scope"]["after"]=[selected["report_digest"],selected["event_digest"]]
    for candidate,reason in ((wrong,"action report acquisition conflict"),(skipped,"action page order or cursor mismatch")):
        try:apply(candidate)
        except ValueError as exc:assert reason in str(exc),str(exc)
        else:raise AssertionError("Invalid action page accepted")
        with reader.transaction() as c:
            assert c.execute(text("SELECT count(*) FROM gb_market.action_report_observations WHERE report_digest=:r"),
                             {"r":key}).scalar_one()==1
            assert not c.execute(text("SELECT 1 FROM gb_market.reference_batches WHERE digest=:d"),
                                 {"d":plans.report(candidate)["sha256"]}).scalar()
    assert apply(last)["state"]=="imported"
    with reader.transaction() as c:
        rows=c.execute(text("""SELECT event_digest,source_url,raw_payload
                               FROM gb_market.action_report_observations
                               WHERE report_digest=:r ORDER BY event_digest"""),{"r":key}).all()
    collected=first["observations"]+last["observations"]
    assert [tuple(r) for r in rows]==[(r["event_digest"],ACTIONS,r["raw_payload"]) for r in collected]
    print("REVIEWED ACTION PAGES PASS: provenance conflict rollback, exact keyset and immutable receipts",flush=True)
