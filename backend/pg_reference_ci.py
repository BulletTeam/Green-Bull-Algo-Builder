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


def exercise_a02_acquisition(pools,root):
    """Recorded-frame fixture through actual ingest, PostgreSQL and owner API."""
    from pathlib import Path
    from unittest.mock import Mock
    import pandas as pd
    from equity_ingest import save_prices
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
        ticker=Mock();ticker.history.side_effect=[frame([previous,'2026-01-05']),frame([])]
        assert save_prices(c,isin,ticker,pool=ingest,can_continue=lambda:True)==2
        calls=[x.kwargs for x in ticker.history.call_args_list]
        assert calls[0]['period']=='max' and not calls[0]['auto_adjust']
        assert calls[1]['start']==special and calls[1]['end']=='2025-10-22'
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
    print('A02 ACQUISITION PASS: canonical ingestion, exact calendar, central watermark, guard and authenticated inspector',flush=True)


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
    fetch=Mock(side_effect=[rows[:-1],rows])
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
    first=load_official_calendar(ingest,raw)
    second=load_official_calendar(ingest,raw)
    assert len(first)==3 and all(x['state']=='imported' for x in first)
    assert all(x['state']=='already_imported' for x in second)
    with reader.transaction() as c:
        count=c.execute(text('SELECT count(*) FROM gb_market.reviewed_session_sources')).scalar_one()
        assert count==sum(x['observations'] for x in first)
        rows=inspector.calendar_rows(c,'2024-03-01','2024-03-03')
        split=reviewed_calendar_day(rows,'NSE_EQ','2024-03-02')
        assert split['spans']==[[555,600],[690,750]] and split['source_url'].endswith('MSD60677.pdf')
        assert split['source_review']['valid_from']==split['source_review']['valid_through']=='2024-03-02'
        assert split['source_review']['fetched_at'] and len(rows)==2
        holiday=reviewed_calendar_day(inspector.calendar_rows(c,'2026-01-15','2026-01-16'),'NSE_EQ','2026-01-15')
        assert holiday['status']=='closed' and holiday['source_review']['valid_through']=='2026-01-15'
        assert reviewed_calendar_day(rows,'NSE_EQ','2024-03-03')['status']=='unknown'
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
