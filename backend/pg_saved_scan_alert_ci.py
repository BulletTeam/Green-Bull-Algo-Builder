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
        # A stale integrated-shell principal after another account signs in
        # must not read or create a rule under the replacement cookie owner.
        stale={"X-GB-Principal":alice.get("/api/auth/me").json()["uid"]}
        before_stale=owner.get(scope+"/library").json()
        stale_read=owner.get(direct+"/rules",headers=stale)
        stale_write=owner.post(direct+"/create",json=dict(rule,name="Stale principal rule"),headers=stale)
        assert (stale_read.status_code,stale_write.status_code)==(409,409),(
            stale_read.status_code,stale_write.status_code)
        assert owner.get(scope+"/library").json()==before_stale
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


        # Privileged isolated fixture-only event collision; ordinary HTTP
        # routes expose list/acknowledge/delivery, not arbitrary event creation.
        import json
        clock[0]=now
        assert owner.post("/api/workspace/notifications/create",json={"event_id":"scan:arbitrary"}).status_code in (404,405)
        collision=owner.post(scope+"/save",json=dict(name="Collision fixture",criteria=criteria)).json()
        collision_binding=dict(scan_id=collision["scan_id"],digest=collision["digest"],enabled=True)
        assert owner.post(alerts+"/set",json=collision_binding).is_success
        collision_id=uuid.UUID(collision["scan_id"])
        collision_event="scan:"+canonical([collision["scan_id"],collision["digest"],day])[1]
        with pools["workspace"].workspace(uuid.UUID(uid)) as c:
            c.execute(text("""INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,message)
                VALUES(:u,:e,'market','warning','informational','unrelated collision fixture')"""),dict(u=uuid.UUID(uid),e=collision_event))
        def latest(s):
            return next(x["latest"] for x in owner.get(alerts).json()["items"] if x["scan_id"]==s["scan_id"])
        sweep()
        wrong=latest(collision)
        assert wrong["state"]=="match" and wrong["notice_state"]=="conflicting_event" and wrong["notice_event_id"] is None
        assert wrong["receipt_sha256"]==canonical({k:v for k,v in wrong.items() if k!="receipt_sha256"})[1]
        with pools["workspace"].workspace(uuid.UUID(uid)) as c:
            assert c.execute(text("SELECT count(*) FROM gb_private.saved_scan_alert_receipts WHERE scan_id=:s"),dict(s=collision_id)).scalar_one()==0
            n=c.execute(text("SELECT category,severity,execution_mode,message FROM gb_private.notifications WHERE event_id=:e"),dict(e=collision_event)).mappings().one()
            assert n["severity"]=="warning" and n["message"]=="unrelated collision fixture"
            # Simulate the pre-fix already-linked positive receipt. Old
            # immutable data must remain untouched and its notice revalidated.
            legacy={k:v for k,v in wrong.items() if k not in ("notice_state","notice_event_id","receipt_sha256")}
            legacy["receipt_sha256"]=canonical(legacy)[1]
            c.execute(text("""INSERT INTO gb_private.saved_scan_alert_receipts(owner_id,scan_id,event_id,trade_day,receipt)
                VALUES(:u,:s,:e,:d,CAST(:r AS jsonb))"""),dict(u=uuid.UUID(uid),s=collision_id,e=collision_event,d=day,r=json.dumps(legacy)))
        clock[0]+=timedelta(minutes=20);sweep()
        assert latest(collision)["notice_state"]=="conflicting_event"
        with pools["workspace"].workspace(uuid.UUID(uid)) as c:
            assert c.execute(text("SELECT receipt FROM gb_private.saved_scan_alert_receipts WHERE scan_id=:s"),dict(s=collision_id)).scalar_one()==legacy

        # A later acquired correction may change today's match count; its
        # current positive evidence must never rewrite the original notice.
        second=market.instrument("INECOL040012","SCALERTSECOND")
        def second_revision(price,acquired):
            obs=market.daily_observation(second,day,price,price,price,price,500,acquired,price,0,0,"auto_adjust_false",None)
            plan=dict(version=1,kind="daily",instruments=[second],start=day,end=day,observations=[obs])
            assert market.apply_plan(pools["ingest"],plan,market.report(plan)["sha256"])["state"]=="imported"
        second_revision(90,day+"T16:00:00+05:30")
        corrected=owner.post(scope+"/save",json=dict(name="Corrected source fixture",criteria=dict(criteria,symbols=["SCALERTFIXTURE","SCALERTSECOND"]))).json()
        assert owner.post(alerts+"/set",json=dict(scan_id=corrected["scan_id"],digest=corrected["digest"],enabled=True)).is_success
        sweep()
        first=latest(corrected);assert first["notice_state"]=="recorded"
        assert sum(x["state"]=="match" for x in first["items"])==1
        second_revision(130,"2024-10-11T09:00:00+05:30")
        clock[0]+=timedelta(minutes=20);sweep()
        revised=latest(corrected)
        assert revised["notice_state"]=="already_recorded" and revised["notice_event_id"]==first["notice_event_id"]
        assert sum(x["state"]=="match" for x in revised["items"])==2
        with pools["workspace"].workspace(uuid.UUID(uid)) as c:
            assert c.execute(text("SELECT receipt FROM gb_private.saved_scan_alert_receipts WHERE scan_id=:s"),dict(s=uuid.UUID(corrected["scan_id"]))).scalar_one()==first
            assert c.execute(text("SELECT message FROM gb_private.notifications WHERE event_id=:e"),dict(e=first["notice_event_id"])).scalar_one()=="Saved daily scan Corrected source fixture: 1 match(es) on "+day+" (stored observations only)"
        print("SAVED SCAN NOTICE COLLISION GUARD PG PASS: exact notice before trigger receipt, mismatched legacy immutable event preserved and disclosed, later corrected two matches retains first one-match notice, no duplication",flush=True)
    print("CONFIGURED DAILY ALERT PG PASS: atomic owner rule activation, exact condition values, immutable receipt after stale day, foreign denial and quota rollback",flush=True)
    print("SAVED DAILY SCAN ALERT PASS: exact owner opt-in, completed retained session, digest and foreign denial, durable restart dedup, stale abstention and archive",flush=True)
