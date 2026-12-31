"""Real disposable PG canonical retained Nifty/Bank Nifty diagnostic lanes."""
from datetime import date,datetime,time,timedelta
from contextlib import contextmanager
from decimal import Decimal
from hashlib import sha256
from unittest.mock import patch
from uuid import UUID,uuid4

from sqlalchemy import text
from starlette.testclient import TestClient
from gb_backend.database.pg_identity import PgIdentity
from gb_backend.database.reference_plans import session_row,calendar_source_review,report
from gb_backend.database.reference_store import apply_reference
from gb_backend.database.pg_index_minutes import PROVIDER_INDEX_KEYS
from gb_backend.reliability.retained_index_stress import IST
from gb_backend.web.desk_identity_api import create_app

NOW=datetime(2024,6,3,9,21,10,tzinfo=IST)
DAY=NOW.date()
RANGE_NOW=NOW+timedelta(minutes=16)
LATE_NOW=NOW+timedelta(days=4)
LATE_DAY=LATE_NOW.date()
ORIGIN="https://desk.example"
ROUTE="/api/workspace/charts/stress-bundle"

def seed(pools):
    source="https://www.nseindia.com/calendar"
    for sample_day in (DAY,LATE_DAY):
        day=sample_day.isoformat()
        calendar=session_row("NSE_EQ",day,"open",source,[("09:15","15:30",source)])
        calendar["source_review"]=calendar_source_review(day,dict(fetched_at="2024-05-31T12:00:00+00:00",
                                         valid_from="2024-06-01",valid_through="2024-06-30"))
        plan=dict(version=1,kind="calendar",source="official_exchange_circular",
                  scope=dict(first=day,last=day),observations=[calendar])
        assert apply_reference(pools["ingest"],plan,report(plan)["sha256"])["state"]=="imported"
    with pools["ingest"].transaction() as c:
        for symbol in ("N50","BN"):
            iid=uuid4();key=PROVIDER_INDEX_KEYS[symbol];digest=sha256(key.encode()).hexdigest()
            c.execute(text("""INSERT INTO gb_market.instruments(instrument_id,exchange,canonical_key,symbol)
                VALUES(:i,'NSE',:key,:symbol)"""),dict(i=iid,key="STRESSFIXTURE:"+symbol,symbol="STRESSFIXTURE"+symbol))
            c.execute(text("""INSERT INTO gb_market.minute_instrument_terms(instrument_id,segment,kind,identity_digest)
                VALUES(:i,'NSE_EQ','index',:d)"""),dict(i=iid,d=digest))
            c.execute(text("""INSERT INTO gb_market.minute_source_mapping(instrument_id,segment,trade_day,provider,source_key,mapping_digest)
                VALUES(:i,'NSE_EQ',:day,'upstox',:key,:d)"""),dict(i=iid,day=DAY,key=key,d=digest))
            sql=text("""INSERT INTO gb_market.minute_observations(instrument_id,segment,trade_day,minute_start,provider,source_key,observed_at,
                source_digest,finality,open,high,low,close,volume)
                VALUES(:i,'NSE_EQ',:day,:minute,'upstox',:key,:at,:digest,:finality,:open,:high,:low,:close,0)""")
            def put(n,close,kind,at,tag,high=None,low=None):
                minute=datetime.combine(DAY,time(9,15),IST)+timedelta(minutes=n)
                c.execute(sql,dict(i=iid,day=DAY,minute=minute,key=key,at=at,
                    digest=sha256(f"{symbol}:{n}:{tag}".encode()).hexdigest(),finality=kind,
                    open=100,high=max(100,close) if high is None else high,
                    low=min(100,close) if low is None else low,close=close))
            for n in range(6):
                if symbol=="BN" and n==4:continue
                minute=datetime.combine(DAY,time(9,15),IST)+timedelta(minutes=n)
                put(n,(96 if symbol=="N50" else 101) if n==5 else 100,"provider_final",minute+timedelta(seconds=65),"final")
            # Worse sampled bar and unavailable future final revision must
            # not replace the latest accepted provider-final observation.
            put(5,50,"sampled",NOW,"sampled");put(5,200,"provider_final",NOW+timedelta(seconds=30),"future")
            # At a later cutoff the previous 15 ranges are all 2% except
            # the first has a previous-price discontinuity. The median is
            # still 2%; N50's final observed true range is exactly 12%.
            # BN retains the earlier missing minute and must not claim a
            # complete-session range even though its latest 17 are contiguous.
            for n in range(6,22):
                minute=datetime.combine(DAY,time(9,15),IST)+timedelta(minutes=n)
                spike=symbol=="N50" and n==21
                put(n,100,"provider_final",minute+timedelta(seconds=65),"range",
                    high=106 if spike else 101,low=94 if spike else 99)
            # Separate historical fixture day. The BN final latest minute
            # exists with an acquisition clock 10s later than the first
            # due read, not a fabricated/mutated or backdated source.
            c.execute(text("""INSERT INTO gb_market.minute_source_mapping(instrument_id,segment,trade_day,provider,source_key,mapping_digest)
                VALUES(:i,'NSE_EQ',:day,'upstox',:key,:d)"""),dict(i=iid,day=LATE_DAY,key=key,d=digest))
            for n in range(6):
                minute=datetime.combine(LATE_DAY,time(9,15),IST)+timedelta(minutes=n)
                price=(96 if symbol=="N50" else 101) if n==5 else 100
                acquired=LATE_NOW+timedelta(seconds=10) if symbol=="BN" and n==5 else minute+timedelta(seconds=65)
                c.execute(sql,dict(i=iid,day=LATE_DAY,minute=minute,key=key,at=acquired,
                    digest=sha256(f"{symbol}:{n}:late_day".encode()).hexdigest(),finality="provider_final",
                    open=100,high=max(100,price),low=min(100,price),close=price))


@contextmanager
def fixture_chart_basket(auth,owner,clock):
    """Synthetic pinned Groww diagnostic observations; no provider connection."""
    from dedicated_feed_worker import FeedKey
    owner=UUID(str(owner))
    key_by_token={};leases={};snapshots={}
    stamp=int(clock.timestamp()*1000)//60000*60000
    envelope=b"fixture exact chart basket"
    revision=auth.groww_sessions.revision(envelope)
    for token,close in (("901","100.000001"),("902","99.999999"),("903","100")):
        key=FeedKey(owner,uuid4(),"groww");key_by_token[token]=key
        instrument=("NSE","CASH",token)
        lease=(revision,instrument,60,"bounded_diagnostic");leases[key]=lease
        row=dict(start_ms=stamp,open="100",high=max("100",close,key=Decimal),low=min("100",close,key=Decimal),
                 close=close,source="groww_sdk_snapshot",segment="nse_cm",token=token)
        closed=[dict(row,start_ms=stamp-(4-i)*60000,open="110",high="110",low="100",close="100")
                for i in range(4)] if token=="901" else []
        snapshots[key]=dict(state="receiving",interval_seconds=60,mode="bounded_diagnostic",instrument=list(instrument),
            chart=dict(closed=closed,current=row,generation=1,execution_eligible=False))
    def account(c,uid,mid):
        assert uid==owner and mid in {key.account for key in leases}
        return dict(groww_session=envelope)
    def snapshot(key,actual_revision,*,expected):
        assert actual_revision==revision and expected is leases[key]
        return snapshots[key]
    with patch.object(auth.chart_sessions,"sessions",leases),patch.object(auth.chart_sessions,"snapshot",side_effect=snapshot), \
         patch.object(auth,"_chart_account",side_effect=account):
        yield snapshots[key_by_token["902"]]["chart"]["current"]


def exercise_retained_index_stress(pools):
    seed(pools)
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    def client():return TestClient(create_app(None,ORIGIN,auth=auth),base_url=ORIGIN,headers={"Origin":ORIGIN})
    with patch("gb_backend.reliability.retained_index_stress.stress_clock",return_value=NOW):
        with client() as c:
            assert c.post(ROUTE,json={}).status_code==401
            assert c.post("/api/auth/login",json=dict(username="owner",password="ci-fixture-password-123")).status_code==200
            received=c.post(ROUTE,json={});assert received.status_code==200,received.text
            bundle=received.json();a,b=bundle["benchmarks"][0],bundle["sectors"][0]
            assert a["source_key"]==PROVIDER_INDEX_KEYS["N50"] and a["return_pct"]=="-4.0000" and a["state"]=="critical",a
            assert a["observed_closed_minutes"]==a["expected_closed_minutes"]==6 and a["coverage"]=="observed"
            assert b["source_key"]==PROVIDER_INDEX_KEYS["BN"] and b["return_pct"]=="1.0000" and b["state"]=="warning",b
            assert b["observed_closed_minutes"]==5 and b["missing_closed_minutes"]==1 and b["coverage"]=="partial"
            assert b["windows"][1]["state"]=="unavailable"
            assert bundle["coverage"]["sector"]=="partial" and bundle["coverage"]["breadth"]=="unavailable"
            assert not bundle["market_coverage_verified"] and not bundle["execution_eligible"] and not bundle["retained_index_sources"]["read_snapshots_atomic"]
            assert c.post(ROUTE,json={"now":NOW.isoformat()}).status_code==400
            assert c.post(ROUTE,json={},headers={"Origin":"https://other.example"}).status_code==403
            assert c.post(ROUTE,json={},headers={"X-GB-Principal":str(uuid4())}).status_code==409
            assert a["realized_range"]["reason"]=="insufficient_same_session_minutes"
            assert b["realized_range"]["reason"]=="incomplete_retained_session"
            owner_uid=c.get("/api/auth/me").json()["uid"]
            basket_clock=NOW.replace(second=1)
            with patch("gb_backend.reliability.retained_index_stress.stress_clock",return_value=basket_clock), \
                 fixture_chart_basket(auth,owner_uid,basket_clock) as misalign:
                observed=c.post(ROUTE,json={});assert observed.status_code==200,observed.text
                breadth=observed.json()["breadth"]
                assert (breadth["rising"],breadth["falling"],breadth["flat"])==(1,1,1),breadth
                assert breadth["basis"]=="same_observed_current_minute_close_vs_open"
                assert not observed.json()["market_coverage_verified"] and not observed.json()["execution_eligible"]
                misalign["start_ms"]-=60000
                mismatch=c.post(ROUTE,json={});assert mismatch.status_code==200,mismatch.text
                assert mismatch.json()["breadth"]==dict(state="unavailable",expected=3,observed=3,reason="misaligned_current_minute_buckets")
                print("EXACT OWNER OBSERVED BASKET BREADTH API PASS: same current minute, unrounded direction, mixed bucket abstention",flush=True)
            with patch("gb_backend.reliability.retained_index_stress.stress_clock",return_value=RANGE_NOW):
                ranged=c.post(ROUTE,json={})
                assert ranged.status_code==200,ranged.text
                benchmark,sector=ranged.json()["benchmarks"][0],ranged.json()["sectors"][0]
                observed=benchmark["realized_range"]
                assert benchmark["observed_closed_minutes"]==22 and observed["state"]=="elevated",observed
                assert observed["median_prior_range_pct"]=="2.000000"
                assert observed["current_range_pct"]=="12.000000" and observed["range_ratio"]=="6.000000"
                assert observed["last_closed_minute_start_ms"]==benchmark["last_closed_minute_start_ms"]
                assert observed["execution_eligible"] is False and observed["policy"]=="diagnostic_only"
                assert sector["observed_closed_minutes"]==21 and sector["realized_range"]["reason"]=="incomplete_retained_session"
                print("RETAINED REALIZED RANGE PG PASS: same reviewed complete session 22/22, current true range 12%, prior 15 median 2%, ratio 6x, partial lane unavailable, diagnostic only",flush=True)
        with client() as c:
            assert c.post("/api/auth/login",json=dict(username="alice",password="ci-fixture-password-123")).status_code==200
            assert c.post(ROUTE,json={}).status_code==403
    from gb_backend.reliability.stress import StressObserver
    with auth.identity.transaction() as c:
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE role='owner' AND active AND username='owner'")).scalar_one()
        alice=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='alice'")).scalar_one()
    def retained_events(who):
        with auth.workspaces.workspace(who) as c:
            return c.execute(text("""SELECT event_id,severity,execution_mode,message FROM gb_private.notifications
                WHERE event_id LIKE 'stress_retained_index:%' ORDER BY event_id""")).mappings().all()
    with patch("gb_backend.reliability.retained_index_alerts.stress_clock",return_value=NOW):
        StressObserver(auth).cycle()
        assert not retained_events(owner)
        observer=StressObserver(auth,retained_index_alerts=True)
        observer.cycle();observer.cycle()
        events=retained_events(owner)
        assert len(events)==1 and events[0]["severity"]=="critical" and events[0]["execution_mode"]=="informational",events
        assert "Nifty 50 benchmark" in events[0]["message"] and "6/6 stored closed minutes" in events[0]["message"]
        assert "Upstox provider-final; alert only" in events[0]["message"]
        assert not retained_events(alice)
        StressObserver(auth,retained_index_alerts=True).cycle()
        assert retained_events(owner)==events
        for username,visible in (("owner",True),("alice",False)):
            with client() as c:
                assert c.post("/api/auth/login",json=dict(username=username,password="ci-fixture-password-123")).status_code==200
                answer=c.post("/api/workspace/notifications/list",json={"before":None})
                assert answer.status_code==200,answer.text
                seen=[x for x in answer.json()["items"] if x["event_id"].startswith("stress_retained_index:")]
                assert bool(seen)==visible
                if visible:assert seen[0]["execution_mode"]=="informational" and "alert only" in seen[0]["message"]
    with patch("gb_backend.reliability.retained_index_alerts.stress_clock",return_value=NOW+timedelta(hours=7)):
        StressObserver(auth,retained_index_alerts=True).cycle()
        assert retained_events(owner)==events
    print("RETAINED INDEX ALERT ONLY PG PASS: explicit opt-in, complete lane only, active owner RLS, restart dedup, stale no notice",flush=True)
    # Actual source reader and durable owner inbox on the separate late day.
    # N50 is complete on the first due read; BN's provider-final acquisition
    # becomes visible within that same due bucket. No new provider request.
    from gb_backend.database.pg_index_minutes import provider_final_index_minutes
    from gb_backend.reliability.retained_index_alerts import READ_RECHECK_MS
    previous={row["event_id"] for row in retained_events(owner)}
    clock=LATE_NOW
    observer=StressObserver(auth,retained_index_alerts=True)
    with patch("gb_backend.database.pg_index_minutes.provider_final_index_minutes",wraps=provider_final_index_minutes) as read, \
         patch("gb_backend.reliability.retained_index_alerts.stress_clock",side_effect=lambda:clock):
        observer.cycle()
        first={row["event_id"] for row in retained_events(owner)}-previous
        assert len(first)==1 and all(x.startswith("stress_retained_index:N50:") for x in first),first
        clock=LATE_NOW+timedelta(milliseconds=READ_RECHECK_MS-1)
        observer.cycle();assert read.call_count==2
        clock=LATE_NOW+timedelta(milliseconds=READ_RECHECK_MS)
        observer.cycle()
        late={row["event_id"] for row in retained_events(owner)}-previous
        assert len(late)==2 and len(late-first)==1 and all(x.startswith("stress_retained_index:BN:") for x in late-first),late
        assert [call.args[1] for call in read.call_args_list]==["N50","BN","BN"]
        clock+=timedelta(milliseconds=READ_RECHECK_MS)
        observer.cycle();assert read.call_count==3
        StressObserver(auth,retained_index_alerts=True).cycle()
        assert {row["event_id"] for row in retained_events(owner)}-previous==late
        assert not retained_events(alice)
        for username,visible in (("owner",True),("alice",False)):
            with client() as c:
                assert c.post("/api/auth/login",json=dict(username=username,password="ci-fixture-password-123")).status_code==200
                answer=c.post("/api/workspace/notifications/list",json={"before":None})
                assert answer.status_code==200,answer.text
                seen={x["event_id"] for x in answer.json()["items"] if x["event_id"] in late}
                assert seen==(late if visible else set()),seen
    print("LATE RETAINED INDEX ALERT PG PASS: same due N50 then newly acquired BN, bounded source-only retry, owner notification list and restart dedup, no provider request or trade",flush=True)
    # Reuse the real canonical reader at a later closed-session cutoff. It
    # might contain every stored minute, but cannot claim current stress.
    from gb_backend.reliability.retained_index_stress import collect_retained_index_stress
    late=collect_retained_index_stress(pools["reader"],now=NOW+timedelta(hours=7))
    assert late["benchmarks"][0]["state"]==late["sectors"][0]["state"]=="unavailable"
    print("RETAINED BENCHMARK SECTOR STRESS PG PASS: exact mapped provider-final Nifty/Bank Nifty, sampled/future revision refused, missing window, owner and session guards, no live channel",flush=True)


def exercise_retained_index_stress_browser(pools,directory,root):
    """Normal 390px owner Chart UI over the same disposable retained lanes."""
    import socket,subprocess,threading,time as timer,uvicorn
    from playwright.sync_api import sync_playwright,expect
    from broker_vault import load_key
    from pg_workspace_browser import _open_quant_page
    cert=root/"retained-stress-cert.pem";key=root/"retained-stress-key.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=127.0.0.1",
        "-addext","subjectAltName=IP:127.0.0.1","-keyout",str(key),"-out",str(cert)],
        check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    sock=socket.socket();sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];origin=f"https://127.0.0.1:{port}"
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],load_key(directory),pools["reader"])
    server=uvicorn.Server(uvicorn.Config(create_app(None,origin,auth=auth,quant_test_build=True),host="127.0.0.1",
        port=port,ssl_certfile=str(cert),ssl_keyfile=str(key),log_level="error",access_log=False))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    try:
        deadline=timer.monotonic()+10
        while not server.started and timer.monotonic()<deadline:timer.sleep(.05)
        assert server.started
        with patch("gb_backend.reliability.retained_index_stress.stress_clock",return_value=NOW) as clock,sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            try:
                for user in ("owner","alice"):
                    with browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True) as ctx:
                        p=ctx.new_page();errors=[];requests=[]
                        p.on("pageerror",lambda exc:errors.append(str(exc)));p.on("request",lambda req:requests.append(req.url))
                        p.goto(origin+"/quant-lab")
                        form=p.locator("#login");form.get_by_label("Username").fill(user);form.get_by_label("Password").fill("ci-fixture-password-123")
                        form.get_by_role("button",name="Sign in",exact=True).click()
                        expect(p.locator("#dinfo")).to_contain_text(user,timeout=15000)
                        _open_quant_page(p,"Chart")
                        card=p.locator("#quantRetainedStress")
                        if user=="owner":
                            expect(card).to_be_visible()
                            assert not [url for url in requests if url.endswith(ROUTE)]
                            card.locator("summary").click()
                            with p.expect_response(lambda r:r.url.endswith(ROUTE)) as pending:
                                card.get_by_role("button",name="Review retained stress evidence").click()
                            assert pending.value.ok,pending.value.text()
                            assert pending.value.request.header_value("x-gb-principal")==ctx.request.get(origin+"/api/auth/me").json()["uid"]
                            status=p.locator("#quantRetainedStressStatus")
                            expect(status).to_contain_text("Nifty 50 benchmark critical -4.0000%")
                            expect(status).to_contain_text("Nifty Bank banking sector warning 1.0000%")
                            expect(status).to_contain_text("stored closed minutes 5/6")
                            expect(status).to_contain_text("not market-wide breadth or account risk")
                            expect(status).to_contain_text("realized range unavailable: insufficient same-session minutes")
                            expect(status).to_contain_text("Observed chart basket breadth unavailable (0/0)")
                            owner_uid=ctx.request.get(origin+"/api/auth/me").json()["uid"]
                            basket_clock=NOW.replace(second=1);clock.return_value=basket_clock
                            with fixture_chart_basket(auth,owner_uid,basket_clock) as misalign:
                                with p.expect_response(lambda r:r.url.endswith(ROUTE)) as basket:
                                    card.get_by_role("button",name="Review retained stress evidence").click()
                                assert basket.value.ok,basket.value.text()
                                expect(status).to_contain_text("Observed chart basket breadth 1 rising / 1 falling / 1 flat (3/3)")
                                expect(status).to_contain_text("not exchange-wide breadth")
                                misalign["start_ms"]-=60000
                                with p.expect_response(lambda r:r.url.endswith(ROUTE)) as changed:
                                    card.get_by_role("button",name="Review retained stress evidence").click()
                                assert changed.value.ok,changed.value.text()
                                expect(status).to_contain_text("Observed chart basket breadth unavailable (3/3) · current minute buckets differ")
                            print("EXACT OBSERVED BASKET BREADTH MOBILE PASS: same-minute direction count and misalignment abstention, owner explicit diagnostic only",flush=True)
                            clock.return_value=RANGE_NOW
                            with p.expect_response(lambda r:r.url.endswith(ROUTE)) as ranged:
                                card.get_by_role("button",name="Review retained stress evidence").click()
                            assert ranged.value.ok,ranged.value.text()
                            expect(status).to_contain_text("realized range elevated 6.000000x")
                            expect(status).to_contain_text("current 12.000000% vs median prior 15 minutes 2.000000%; 3x threshold")
                            expect(status).to_contain_text("realized range unavailable: incomplete retained session")
                            expect(status).to_contain_text("not market-wide breadth or account risk")
                            print("RETAINED REALIZED RANGE MOBILE BROWSER PASS: exact ratio and partial/insufficient lane visible, owner explicit diagnostic only",flush=True)
                            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                            _open_quant_page(p,"Home");expect(status).to_be_empty()
                        else:
                            expect(card).to_be_hidden()
                            assert not [url for url in requests if url.endswith(ROUTE)]
                        assert not errors,errors
                        assert not [url for url in requests if url.endswith(("/trading/start","/trading/live-start","/trading/paper/stop","/trading/reconcile"))]
            finally:browser.close()
    finally:
        server.should_exit=True;thread.join(10);sock.close();auth.chart_sessions.close()
    print("RETAINED BENCHMARK SECTOR STRESS MOBILE BROWSER PASS: owner explicit Chart diagnostic, stored five/six count and directions, nonowner hidden, no current broker action",flush=True)
