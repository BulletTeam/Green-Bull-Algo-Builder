"""Disposable PostgreSQL exact owner scan rule, stored closed session and dedup."""
from datetime import datetime, timedelta, timezone
from starlette.testclient import TestClient
from sqlalchemy import text
from pg_identity import PgIdentity
from desk_identity_api import create_app
from gb_backend.database import pg_market as market
from gb_backend.database.reference_plans import session_row,report as reference_report
from gb_backend.database.reference_store import apply_reference
from gb_backend.database.saved_scan_alerts import SavedScanAlertWorker
from gb_backend.ai.research_evidence import canonical

def exercise_saved_scan_alerts(pools):
    day="2024-10-10"
    ins=market.instrument("INESCA010013","SCALERTFIXTURE")
    obs=market.daily_observation(ins,day,120,120,120,120,500,day+"T16:00:00+05:30",120,0,0,"auto_adjust_false",None)
    plan=dict(version=1,kind="daily",instruments=[ins],start=day,end=day,observations=[obs])
    assert market.apply_plan(pools["ingest"],plan,market.report(plan)["sha256"])["state"]=="imported"
    cal=dict(version=1,kind="calendar",source="reviewed_sqlite_sessions",scope=dict(first=day,last=day),
        observations=[session_row("NSE_EQ",day,"open","https://www.nseindia.com/market-data/holiday-calendar",
                     [("09:15","15:30","https://www.nseindia.com/market-data/holiday-calendar")])])
    assert apply_reference(pools["ingest"],cal,reference_report(cal)["sha256"])["state"]=="imported"
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    base="https://desk.example";scope="/api/workspace/scans";alerts=scope+"/alerts"
    criteria=dict(exchange="NSE",as_of=None,timeframe="daily",symbols=["SCALERTFIXTURE"],
        filters=dict(group="all",children=[dict(left=dict(field="close",offset=0),op="gt",right=dict(number="100"))]))
    now=datetime(2024,10,11,8,tzinfo=timezone.utc);clock=[now]
    def sweep():
        # A cycle intentionally visits only a bounded active-owner keyset
        # page. The full ordered runtime fixture creates many more users than
        # the minimal standalone fixture; a single cycle cannot assert that
        # an arbitrary UUID owner was visited.
        worker=SavedScanAlertWorker(auth,clock=lambda:clock[0])
        for _ in range(128):
            worker.cycle()
            if worker.after is None:return
        raise AssertionError("disposable alert owner sweep did not complete")
    with TestClient(create_app(None,base,auth=auth),base_url=base,headers={"Origin":base}) as owner, \
         TestClient(create_app(None,base,auth=auth),base_url=base,headers={"Origin":base}) as alice:
        assert owner.get(alerts).status_code==401
        for client,name in ((owner,"owner"),(alice,"alice")):
            response=client.post("/api/auth/login",json={"username":name,"password":"ci-fixture-password-123"})
            assert response.status_code==200,response.text
        saved=owner.post(scope+"/save",json=dict(name="Exact daily fixture",criteria=criteria))
        assert saved.status_code==200,saved.text
        saved=saved.json();binding=dict(scan_id=saved["scan_id"],digest=saved["digest"],enabled=True)
        def own_rule(client):
            return [r for r in client.get(alerts).json()["items"] if r["scan_id"]==saved["scan_id"]]
        assert own_rule(owner)==[]
        sweep()
        assert own_rule(owner)==[]
        assert alice.post(alerts+"/set",json=binding).status_code==404
        assert owner.post(alerts+"/set",json=dict(binding,digest="0"*64)).status_code==400
        broad=owner.post(scope+"/save",json=dict(name="No symbols fixture",criteria=dict(criteria,symbols=[]))).json()
        assert owner.post(alerts+"/set",json=dict(scan_id=broad["scan_id"],digest=broad["digest"],enabled=True)).status_code==400
        set_result=owner.post(alerts+"/set",json=binding);assert set_result.status_code==200,set_result.text
        assert set_result.json()["revision"]==1 and set_result.json()["enabled"]
        assert owner.post(alerts+"/set",json=binding).json()["revision"]==1
        sweep()
        result,=own_rule(owner);receipt=result["latest"]
        assert receipt["state"]=="match",receipt
        assert receipt["observed_day"]==day and receipt["scan_digest"]==saved["digest"]
        assert receipt["receipt_sha256"]==canonical({k:v for k,v in receipt.items() if k!="receipt_sha256"})[1]
        assert receipt["items"][0]["symbol"]=="SCALERTFIXTURE" and not receipt["execution_eligible"]
        assert own_rule(alice)==[]
        # Restart and later due scan of same historical day must not duplicate
        # or overwrite its exact first positive receipt.
        event="scan:"+canonical([saved["scan_id"],saved["digest"],day])[1]
        for _ in range(2):
            clock[0]+=timedelta(minutes=20)
            sweep()
        def notice(client):
            r=client.post("/api/workspace/notifications/list",json={"before":None})
            assert r.status_code==200,r.text
            return [x for x in r.json()["items"] if x["event_id"]==event]
        assert len(notice(owner))==1 and notice(alice)==[]
        uid=owner.get("/api/auth/me").json()["uid"]
        import uuid
        with pools["workspace"].workspace(uuid.UUID(uid)) as c:
            rows=c.execute(text("""SELECT receipt FROM gb_private.saved_scan_alert_receipts
                WHERE scan_id=:s"""),dict(s=uuid.UUID(saved["scan_id"]))).scalars().all()
            assert rows==[receipt]
        # Unknown current session produces explicit unavailable, never a new
        # notification based on stale closes from the previous session.
        clock[0]+=timedelta(days=1)
        sweep()
        assert own_rule(owner)[0]["latest"]["state"]=="unavailable"
        assert len(notice(owner))==1
        off=owner.post(alerts+"/set",json=dict(binding,enabled=False)).json();assert off["revision"]==2 and not off["enabled"]
        clock[0]+=timedelta(minutes=20);sweep()
        assert own_rule(owner)[0]["latest"] is None
        assert owner.post(scope+"/archive",json={"scan_id":saved["scan_id"]}).status_code==200
        assert own_rule(owner)==[]
        assert owner.post(alerts+"/set",json=binding).status_code==404
        # First-class Alert Center uses the same canonical evaluator and store.
        direct="/api/workspace/alerts"
        rule=dict(name="Configured close fixture",exchange="NSE",symbol="SCALERTFIXTURE",
                  field="close",operator="gt",threshold="100",params={})
        assert owner.post(direct+"/create",json=dict(rule,params={"period":14})).status_code==400
        owner_uid=owner.get("/api/auth/me").json()["uid"]
        wrong_principal={"X-GB-Principal":owner_uid}
        assert alice.get(direct+"/rules",headers=wrong_principal).status_code==409
        assert alice.post(direct+"/create",headers=wrong_principal,json=rule).status_code==409
        assert not any(v["name"]==rule["name"] for v in alice.get(direct+"/rules").json()["items"])
        added=owner.post(direct+"/create",json=rule);assert added.status_code==200,added.text
        created=added.json();assert created["enabled"] and created["revision"]==1
        assert owner.post(direct+"/create",json=rule).json()["scan_id"]==created["scan_id"]
        def direct_rows(client):
            r=client.get(direct+"/rules");assert r.status_code==200,r.text
            return [v for v in r.json()["items"] if v["scan_id"]==created["scan_id"]]
        assert direct_rows(alice)==[]
        assert alice.post(alerts+"/set",json=dict(scan_id=created["scan_id"],digest=created["digest"],enabled=False)).status_code==404
        clock[0]=now;sweep()
        direct_record,=direct_rows(owner)
        assert direct_record["latest"]["state"]=="match",direct_record
        positive=direct_record["positive_receipt"]
        assert positive==direct_record["latest"]
        condition,=positive["items"][0]["conditions"]
        assert float(condition["left"])==120 and float(condition["right"])==100 and condition["matched"] is True
        assert positive["receipt_sha256"]==canonical({k:v for k,v in positive.items() if k!="receipt_sha256"})[1]
        clock[0]+=timedelta(days=1);sweep()
        stale,=direct_rows(owner)
        assert stale["latest"]["state"]=="unavailable" and stale["positive_receipt"]==positive
        # Rule quota denial rolls back the scan insertion too.
        additional=[]
        for i in range(3):
            result=owner.post(direct+"/create",json=dict(rule,name="Rule quota fixture "+str(i)))
            assert result.status_code==200,result.text
            additional.append(result.json())
        before=owner.get(scope+"/library").json()
        denied=owner.post(direct+"/create",json=dict(rule,name="Rejected quota fixture"))
        assert denied.status_code==400,denied.text
        assert owner.get(scope+"/library").json()==before
        for selected in [created,*additional]:
            binding2=dict(scan_id=selected["scan_id"],digest=selected["digest"],enabled=False)
            assert owner.post(alerts+"/set",json=binding2).status_code==200
            assert owner.post(scope+"/archive",json={"scan_id":selected["scan_id"]}).status_code==200
        # exercise_calendar_chart seeded this exact disposable BSE reviewed
        # source, including the complete March 25–31 week and a missing prior
        # week. The latter must not be used by a cross/indicator lookback.
        weekly=dict(name="Configured weekly fixture",exchange="BSE",symbol="PERIODFIXTURE",
            field="close",operator="gt",threshold="100",params={},timeframe="weekly")
        clock[0]=datetime(2024,4,1,8,tzinfo=timezone.utc)
        assert alice.post(direct+"/create",json=weekly,headers=wrong_principal).status_code==409
        w=owner.post(direct+"/create",json=weekly);assert w.status_code==200,w.text
        chosen=w.json();assert chosen["criteria"]["timeframe"]=="weekly" and chosen["enabled"]
        weekly_binding=dict(scan_id=chosen["scan_id"],digest=chosen["digest"],enabled=True)
        assert alice.post(alerts+"/set",json=weekly_binding).status_code==404
        def weekly_row(client):
            rows=client.get(direct+"/rules");assert rows.status_code==200,rows.text
            return [x for x in rows.json()["items"] if x["scan_id"]==chosen["scan_id"]]
        assert weekly_row(alice)==[]
        sweep()
        row,=weekly_row(owner);fired=row["positive_receipt"]
        assert fired==row["latest"] and fired["state"]=="match",row
        assert (fired["week_start"],fired["week_end_exclusive"],fired["observed_day"],fired["dedup_day"])==(
            "2024-03-25","2024-04-01","2024-03-29","2024-03-25")
        assert fired["calendar"]["expected_sessions"]==5 and fired["verified_periods"]==1
        assert len(fired["calendar"]["reviewed_days"])==7
        assert fired["calendar"]["calendar_evidence_sha256"]==canonical(fired["calendar"]["reviewed_days"])[1]
        condition,=fired["items"][0]["conditions"]
        assert float(condition["left"])==110 and float(condition["right"])==100 and condition["matched"] is True
        assert fired["receipt_sha256"]==canonical({k:v for k,v in fired.items() if k!="receipt_sha256"})[1]
        event_week="scan:"+canonical([chosen["scan_id"],chosen["digest"],"2024-03-25"])[1]
        for _ in range(2):
            clock[0]+=timedelta(minutes=20);sweep()
        assert weekly_row(owner)[0]["positive_receipt"]==fired
        def weekly_notices(client):
            r=client.post("/api/workspace/notifications/list",json={"before":None})
            assert r.status_code==200,r.text
            return [x for x in r.json()["items"] if x["event_id"]==event_week]
        assert len(weekly_notices(owner))==1 and weekly_notices(alice)==[]
        with pools["workspace"].workspace(uuid.UUID(uid)) as c:
            records=c.execute(text("""SELECT trade_day,receipt FROM gb_private.saved_scan_alert_receipts
                WHERE scan_id=:i"""),dict(i=uuid.UUID(chosen["scan_id"]))).mappings().all()
            assert len(records)==1 and records[0]["trade_day"].isoformat()=="2024-03-25" and records[0]["receipt"]==fired
        clock[0]+=timedelta(days=7);sweep()
        stale,=weekly_row(owner)
        assert stale["latest"]["state"]=="unavailable" and stale["positive_receipt"]==fired
        assert len(weekly_notices(owner))==1
        assert owner.post(alerts+"/set",json=dict(weekly_binding,enabled=False)).status_code==200
        assert owner.post(scope+"/archive",json={"scan_id":chosen["scan_id"]}).status_code==200
        # Exact current-day retained equity minutes, not index chart/spot,
        # private archive, sampled transport or any provider call.
        from gb_backend.database.reference_plans import calendar_source_review
        minute_day="2024-07-09";minute_id=uuid.uuid4();minute_symbol="SCAMINUTEFIXTURE";isin="INE456Z01005"
        source="https://www.bseindia.com/calendar"
        cal=session_row("BSE_EQ",minute_day,"open",source,[("09:15","15:30",source)])
        cal["source_review"]=calendar_source_review(minute_day,dict(fetched_at=minute_day+"T08:00:00+05:30",
                valid_from=minute_day,valid_through=minute_day))
        plan=dict(version=1,kind="calendar",source="official_exchange_circular",scope=dict(first=minute_day,last=minute_day),observations=[cal])
        assert apply_reference(pools["ingest"],plan,reference_report(plan)["sha256"])["state"]=="imported"
        start=datetime.fromisoformat(minute_day+"T09:15:00+05:30")
        with pools["ingest"].transaction() as c:
            c.execute(text("""INSERT INTO gb_market.instruments(instrument_id,exchange,canonical_key,symbol,isin)
                VALUES(:i,'BSE',:key,:s,:isin)"""),dict(i=minute_id,key="BSE:"+isin,s=minute_symbol,isin=isin))
            c.execute(text("""INSERT INTO gb_market.minute_instrument_terms(instrument_id,segment,kind,identity_digest)
                VALUES(:i,'BSE_EQ','equity',:d)"""),dict(i=minute_id,d="1"*64))
            c.execute(text("""INSERT INTO gb_market.minute_source_mapping(instrument_id,segment,trade_day,provider,source_key,mapping_digest)
                VALUES(:i,'BSE_EQ',:day,'upstox',:key,:d)"""),dict(i=minute_id,day=minute_day,key="BSE_EQ|"+isin,d="2"*64))
        def add_minutes(first,last):
            with pools["ingest"].transaction() as c:
                for m in range(first,last):
                    slot=start+timedelta(minutes=m)
                    c.execute(text("""INSERT INTO gb_market.minute_observations(instrument_id,segment,trade_day,minute_start,
                        provider,source_key,observed_at,source_digest,finality,open,high,low,close,volume)
                        VALUES(:i,'BSE_EQ',:day,:slot,'upstox',:key,:at,:d,'provider_final',110,120,100,115,500)"""),
                        dict(i=minute_id,day=minute_day,slot=slot,key="BSE_EQ|"+isin,at=slot+timedelta(seconds=62),
                             d=canonical(["synthetic-minute",m])[1]))
        intraday=dict(name="Configured equity minute fixture",exchange="BSE",symbol=minute_symbol,
                      field="close",operator="gt",threshold="100",params={},timeframe="intraday")
        assert owner.post(direct+"/create",json=dict(intraday,field="rsi",params={"period":14})).status_code==400
        assert alice.post(direct+"/create",json=intraday,headers=wrong_principal).status_code==409
        r=owner.post(direct+"/create",json=intraday);assert r.status_code==200,r.text
        chosen=r.json();assert chosen["criteria"]["timeframe"]=="intraday"
        minute_binding=dict(scan_id=chosen["scan_id"],digest=chosen["digest"],enabled=True)
        assert alice.post(alerts+"/set",json=minute_binding).status_code==404
        def minute_row(client):
            r=client.get(direct+"/rules");assert r.status_code==200,r.text
            return [x for x in r.json()["items"] if x["scan_id"]==chosen["scan_id"]]
        assert minute_row(alice)==[]
        add_minutes(0,2)
        clock[0]=start+timedelta(minutes=2,seconds=5)
        sweep()
        row,=minute_row(owner);first_minute=row["positive_receipt"]
        assert first_minute==row["latest"] and first_minute["state"]=="match",row
        assert (first_minute["observed_day"],first_minute["dedup_day"],first_minute["observed_minute"])==(
            minute_day,minute_day,(start+timedelta(minutes=1)).isoformat())
        assert first_minute["expected_minutes"]==first_minute["observed_minutes"]==2
        assert first_minute["items"][0]["instrument_id"]==str(minute_id)
        assert first_minute["items"][0]["fetched_at"]==(start+timedelta(minutes=2,seconds=2)).isoformat()
        assert first_minute["items"][0]["mapping_digest"]=="2"*64
        assert float(first_minute["items"][0]["conditions"][0]["left"])==115
        event_minute="scan:"+canonical([chosen["scan_id"],chosen["digest"],minute_day])[1]
        add_minutes(2,22);clock[0]+=timedelta(minutes=20);sweep()
        latest,=minute_row(owner)
        assert latest["latest"]["state"]=="match" and latest["latest"]["observed_minutes"]==22
        assert latest["positive_receipt"]==first_minute and latest["latest"]["observed_minute"]!=first_minute["observed_minute"]
        clock[0]+=timedelta(minutes=20);sweep()
        stale,=minute_row(owner)
        assert stale["latest"]["state"]=="unavailable" and stale["positive_receipt"]==first_minute
        for client,expected in ((owner,1),(alice,0)):
            notices=client.post("/api/workspace/notifications/list",json={"before":None}).json()["items"]
            assert sum(x["event_id"]==event_minute for x in notices)==expected
        with pools["workspace"].workspace(uuid.UUID(uid)) as c:
            records=c.execute(text("""SELECT trade_day,receipt FROM gb_private.saved_scan_alert_receipts
                WHERE scan_id=:i"""),dict(i=uuid.UUID(chosen["scan_id"]))).mappings().all()
            assert len(records)==1 and records[0]["trade_day"].isoformat()==minute_day and records[0]["receipt"]==first_minute
        assert owner.post(alerts+"/set",json=dict(minute_binding,enabled=False)).status_code==200
        assert owner.post(scope+"/archive",json={"scan_id":chosen["scan_id"]}).status_code==200
    print("CONFIGURED INTRADAY EQUITY ALERT PG PASS: exact day/identity/provider-final minute grid, actual literal condition, stable day dedup, retained receipt, gap abstention and owner isolation",flush=True)
    print("CONFIGURED WEEKLY ALERT PG PASS: exact reviewed prior week, contiguous history, owner isolation, stable week dedup, immutable positive receipt, unknown next week abstention",flush=True)
    print("CONFIGURED DAILY ALERT PG PASS: atomic owner rule activation, exact condition values, immutable receipt after stale day, foreign denial and quota rollback",flush=True)
    print("SAVED DAILY SCAN ALERT PASS: exact owner opt-in, completed retained session, digest and foreign denial, durable restart dedup, stale abstention and archive",flush=True)
