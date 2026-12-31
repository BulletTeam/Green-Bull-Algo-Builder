"""Real HTTP requests against PostgreSQL CI fixture. No broker integration."""
import concurrent.futures
import uuid
from starlette.testclient import TestClient
from sqlalchemy import text
from desk_auth import Denied
from desk_identity_api import create_app,COOKIE
from pg_identity import PgIdentity,token_digest

PW="ci-fixture-password-123"
ORIGIN="https://desk.example"

def exercise(pools):
    auth=PgIdentity(pools["identity"],pools["workspace"])
    owner=auth.bootstrap_owner("owner",PW)
    try:
        auth.bootstrap_owner("second_owner",PW)
        raise AssertionError("second owner accepted")
    except Denied:pass
    app=create_app(None,ORIGIN,auth=auth)
    def client():return TestClient(app,base_url=ORIGIN,headers={"Origin":ORIGIN})
    def login(c,name,pw=PW):
        return c.post("/api/auth/login",json={"username":name,"password":pw})
    def invite(c,name,role="trader"):
        r=c.post("/api/admin/invites",json={"username":name,"role":role})
        assert r.status_code==201,r.text
        return r.json()["invite"]
    def signup(c,name,raw):
        return c.post("/api/auth/signup",json={"username":name,"password":PW,"invite":raw})
    with client() as a,client() as b,client() as d:
        assert b.get("/api/workspace/notes").status_code==401
        r=login(a,"owner")
        assert r.status_code==200 and r.json()==owner,r.text
        assert all(x in r.headers["set-cookie"].lower() for x in ("secure","httponly","samesite=strict","path=/"))
        assert a.cookies[COOKIE] not in r.text
        assert a.post("/api/admin/invites",json={"username":"bad","role":"trader"},headers={"Origin":"https://evil.example"}).status_code==403
        raw=invite(a,"alice")
        replaced=invite(a,"alice")
        assert signup(b,"alice",raw).status_code==400
        assert signup(b,"bob",replaced).status_code==400
        assert signup(b,"alice",replaced).status_code==201
        assert signup(d,"alice",replaced).status_code==400
        assert login(b,"alice").status_code==200
        assert signup(d,"bob",invite(a,"bob","researcher")).status_code==201
        assert login(d,"bob").status_code==200
        assert b.post("/api/admin/invites",json={"username":"third","role":"trader"}).status_code==403
        assert b.post("/api/workspace/notes",json={"text":"forged","owner_id":owner["uid"]}).status_code==400
        r=b.post("/api/workspace/notes",json={"text":"private alice fixture"})
        assert r.status_code==201,r.text
        mid=r.json()["id"]
        assert d.get("/api/workspace/notes").json()=={"items":[]}
        assert a.get("/api/workspace/notes").json()=={"items":[]}
        assert d.post("/api/workspace/notes/delete",json={"id":mid}).status_code==404
        assert b.get("/api/workspace/notes").json()["items"][0]["text"]=="private alice fixture"
        assert b.post("/api/workspace/notes/delete",json={"id":mid}).status_code==200
        assert b.get("/api/workspace/notes").json()=={"items":[]}
        token=b.cookies[COOKIE]
        assert b.post("/api/auth/logout-all",json={}).status_code==200
        assert b.get("/api/auth/me",headers={"Cookie":COOKIE+"="+token}).status_code==401
        assert d.post("/api/admin/deactivate",json={"username":"alice"}).status_code==403
        assert a.post("/api/admin/deactivate",json={"username":"bob"}).status_code==200
        assert d.get("/api/workspace/notes").status_code==401
        assert login(d,"bob").status_code==401
        assert a.post("/api/admin/deactivate",json={"username":"owner"}).status_code==403
        assert d.get("/api/admin/users").status_code==401
        shell=a.get("/")
        assert shell.status_code==200
        assert "frame-ancestors 'none'" in shell.headers["content-security-policy"]
        # The shared shell contains a closed Settings area and a hidden owner panel.
        # Browser tests check authenticated visibility; server API denial is checked here.
        settings=shell.text.index('<details id="deskSettings"')
        workspace=shell.text.index('<div id="deskPanels">',settings)
        settings_html=shell.text[settings:workspace]
        assert '<section id="admin" hidden' in settings_html
        assert 'id="deskAdminTitle">Admin Panel</h2>' in settings_html
        assert a.get("/desk.js").status_code==200
        users=a.get("/api/admin/users").json()["items"]
        assert any(u["username"]=="bob" and not u["active"] for u in users)
        assert all(set(u)=={"username","role","active","created_at"} for u in users)
        old=d.cookies[COOKIE]
        assert a.post("/api/admin/reactivate",json={"username":"bob"}).status_code==200
        assert d.get("/api/auth/me",headers={"Cookie":COOKIE+"="+old}).status_code==401
        assert login(d,"bob").status_code==200
        assert d.get("/api/admin/users").status_code==403
        assert d.post("/api/admin/reactivate",json={"username":"alice"}).status_code==403
        # Effective server capabilities, not APK or broker certification.
        profile="/api/workspace/profile/sharing"
        prefs="/api/workspace/notifications/preferences"
        caps=a.get("/api/admin/features")
        assert caps.status_code==200,caps.text
        methods=caps.json()
        assert methods["community"] is True and methods["blind_research"] is True
        assert methods["execution_eligible"] is False and methods["android_delivery"]=="unverified_device"
        for visitor in (b,d):
            assert visitor.get("/api/admin/features").status_code in (401,403)
        assert d.post("/api/admin/announcements/create",json={
            "message":"disposable fixture", "severity":"info", "expires_hours":1}).status_code==403
        assert d.post("/api/admin/gb-ai/blind-research",json={"before":None}).status_code==403
        assert d.post(profile+"/grant",json={"recipient":"owner","categories":["password_hash"],"revision":0}).status_code==400
        assert d.post(profile+"/toggle",json={"enabled":True,"revision":0,"owner_id":owner["uid"]}).status_code==400
        if methods["profile_sharing"]=="schema_unavailable":
            assert d.get(profile).json()=={"error":"profile_sharing_unavailable"}
            assert d.post(profile+"/toggle",json={"enabled":True,"revision":0}).status_code==503
        else:
            assert d.get(profile).status_code==200
        if methods["notification_settings"]=="schema_unavailable":
            assert d.get(prefs).json()=={"error":"notification_settings_unavailable"}
        else:
            assert d.post(prefs+"/save",json={"category":"market","enabled":False}).status_code==200
            assert all(x["enabled"] for x in a.get(prefs).json()["categories"])
            assert any(x=={"category":"market","enabled":False} for x in d.get(prefs).json()["categories"])
            quiet="/api/workspace/notifications/quiet-hours/save"
            assert d.post(quiet,json={"start_minute":23*60,"end_minute":5*60}).status_code==200
            assert a.get(prefs).json()["quiet_hours"] is None
            assert d.get(prefs).json()["critical_always_delivered"] is True
            created=a.post("/api/admin/announcements/create",json={
                "message":"disposable fixture","severity":"info","expires_hours":1})
            assert created.status_code==200,created.text
            aid=created.json()["id"]
            assert aid in [i["id"] for i in d.get("/api/announcements").json()["items"]]
            assert d.post("/api/admin/announcements/withdraw",json={"announcement_id":aid}).status_code==403
            assert a.post("/api/admin/announcements/withdraw",json={"announcement_id":aid}).status_code==200
            assert aid not in [i["id"] for i in d.get("/api/announcements").json()["items"]]

            # Leave the browser's independent Bob preference fixture at defaults.
            assert d.post(prefs+"/save",json={"category":"market","enabled":True}).status_code==200
            assert d.post(quiet,json={"start_minute":None,"end_minute":None}).json()=={"quiet_hours":None}

        # GB-12-04/05: use the actual canonical authenticated routes with
        # migrated DB pools. The ordinary Profile may read its private settings;
        # it must never reach the central admin data centre, even with an owner UID.
        market_auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
        market_app=create_app(None,ORIGIN,auth=market_auth)
        with TestClient(market_app,base_url=ORIGIN,headers={"Origin":ORIGIN}) as ma, \
             TestClient(market_app,base_url=ORIGIN,headers={"Origin":ORIGIN}) as mt:
            ma.cookies.set(COOKIE,a.cookies[COOKIE])
            mt.cookies.set(COOKIE,d.cookies[COOKIE])
            assert mt.get("/api/auth/me").json()["role"]=="researcher"
            # The slash-style legacy capability route can be schema_unavailable;
            # the actual PgIdentity sharing contract is the hyphenated route.
            personal=mt.get("/api/workspace/profile-sharing")
            assert personal.status_code==200,personal.text
            assert personal.json()["reader_state"]=="ready",personal.text
            for path in ("/api/admin/data-center","/api/admin/data-center/reference",
                         "/api/admin/data-center/archive-dates","/api/admin/data-center/derivatives"):
                allowed=ma.get(path)
                assert allowed.status_code==200,(path,allowed.text)
                assert mt.get(path).status_code==403,path
                denied=mt.get(path,headers={"X-GB-Principal":owner["uid"]})
                assert denied.status_code in (403,409),(path,denied.status_code)
            assert mt.post("/api/admin/data-center/inspect",json={
                "first":"2026-01-05","last":"2026-01-05","isins":[],"indices":[]}).status_code==403
        print("ADMIN DATA CENTRE HTTP PASS: actual owner-only archive/reference/derivatives; researcher Profile allowed and forged owner principal denied",flush=True)
        print("ADMIN HTTP PASS: owner account listing/reactivation, old session denied, secure panel assets",flush=True)
        assert a.get("/api/meta").status_code==404
        assert a.get("/api/pm/status").status_code==404
        raw=invite(a,"concurrent")
        def race(_):
            try:return auth.signup("concurrent",PW,raw)
            except Denied:return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            assert sum(x is not None for x in ex.map(race,range(2)))==1
        expired=invite(a,"expired")
        with pools["identity"].transaction() as c:
            c.execute(text("UPDATE gb_identity.invites SET expires_at=clock_timestamp()-interval '1 second' WHERE digest=:d"),{"d":token_digest(expired)})
        assert signup(b,"expired",expired).status_code==400
        # A fixed five-minute database-clock window can roll over between
        # HTTP requests. Repeat with a fresh name only if the observed DB
        # bucket actually changed; do not relax the same-window assertion.
        def login_bucket():
            with pools["identity"].transaction() as c:
                return c.execute(text("SELECT floor(extract(epoch FROM clock_timestamp())/300)::bigint")).scalar_one()
        for trial in range(2):
            name="missing_user" if trial==0 else "missing_user_next"
            before=login_bucket()
            statuses=[login(b,name,"wrong").status_code for _ in range(9)]
            after=login_bucket()
            assert statuses[:8]==[401]*8,statuses
            if before==after:
                assert statuses[8]==429,statuses
                break
            assert statuses[8] in (401,429),statuses
        else:raise AssertionError("Rate-limit regression crossed two database windows")
        with pools["identity"].transaction() as c:
            c.execute(text("UPDATE gb_identity.sessions SET expires_at=clock_timestamp()-interval '1 second' WHERE digest=:d"),{"d":token_digest(a.cookies[COOKIE])})
        assert a.get("/api/auth/me").status_code==401
    with pools["workspace"]._engine.begin() as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.ai_memory")).scalar_one()==0
    print("PG IDENTITY HTTP PASS: invite races, expiry, throttling, logout, deactivation, secure cookies, private notes, no legacy routes",flush=True)
