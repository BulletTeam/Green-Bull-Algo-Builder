"""Actual read-only SQLite to PostgreSQL archive integration in disposable CI."""
from copy import deepcopy
import hashlib
import sqlite3
import uuid
from sqlalchemy import text
from pg_identity import PgIdentity
from desk_auth import Denied
from legacy_import import read_snapshot,plan,apply_snapshot,canonical

def exercise_import(pools,root):
    path=root/"legacy.db"
    with sqlite3.connect(path) as c:
        c.executescript("""CREATE TABLE users(user_id TEXT PRIMARY KEY);
          CREATE TABLE portfolios(holding_id TEXT PRIMARY KEY,user_id TEXT,portfolio_name TEXT,symbol TEXT,exchange TEXT,asset_type TEXT,qty REAL,avg_price REAL,target REAL,sl REAL,buy_date TEXT,thesis TEXT,tags_json TEXT,status TEXT,updated_at TEXT);
          CREATE TABLE watchlists(list_id TEXT PRIMARY KEY,user_id TEXT,folder_id TEXT,name TEXT,symbols_json TEXT,updated_at TEXT);
          CREATE TABLE profiles(user_id TEXT,brokers_enc TEXT);
          INSERT INTO users VALUES('old_a'),('old_b');
          INSERT INTO profiles VALUES('old_a','secret-fixture');
          INSERT INTO portfolios VALUES('h1','old_a','Main','TEST','NSE','EQ',2,100,120,90,'2026-01-01','note','[]','OPEN','2026-01-02');
          INSERT INTO portfolios VALUES('h2','old_b','Main','OTHER','NSE','EQ',1,200,220,190,'2026-01-01','','[]','OPEN','2026-01-02');
          INSERT INTO watchlists VALUES('w1','old_a',NULL,'Watch','[{"symbol":"TEST","exchange":"NSE"}]','2026-01-02');
        """)
    before=hashlib.sha256(path.read_bytes()).digest()
    auth=PgIdentity(pools["identity"],pools["workspace"])
    source=uuid.uuid4()
    s=read_snapshot(path,"old_a",source,"alice")
    r=plan(s)
    assert r["counts"]=={"portfolios":1,"watchlists":1}
    assert "secret-fixture" not in str(s) and "OTHER" not in str(s)
    # Even a correctly calculated hash must not authorize an archive shape
    # outside the holdings/watchlist allowlist.
    unexpected=deepcopy(s)
    unexpected["records"]["watchlists"][0]["unreviewed_fixture_field"]="excluded"
    unchecked_hash=hashlib.sha256(canonical(unexpected)).hexdigest()
    try:apply_snapshot(auth,unexpected,unchecked_hash)
    except ValueError as exc:assert "Invalid legacy record fields" in str(exc)
    else:raise AssertionError("Unreviewed archive field accepted")
    try:apply_snapshot(auth,s,"wrong");raise AssertionError("Bad confirmation accepted")
    except ValueError:pass
    assert apply_snapshot(auth,s,r["sha256"])["state"]=="imported"
    assert apply_snapshot(auth,s,r["sha256"])["state"]=="already_imported"
    changed=read_snapshot(path,"old_a",source,"bob")
    try:apply_snapshot(auth,changed,plan(changed)["sha256"]);raise AssertionError("Remapped source accepted")
    except ValueError:pass
    other=read_snapshot(path,"old_b",source,"alice")
    try:apply_snapshot(auth,other,plan(other)["sha256"]);raise AssertionError("Second legacy profile merged")
    except ValueError:pass
    a=auth.login("alice","ci-fixture-password-123","migration-alice")
    b=auth.login("bob","ci-fixture-password-123","migration-bob")
    o=auth.login("owner","ci-fixture-password-123","migration-owner")
    assert len(auth.imports(a)["items"])==1
    assert auth.import_snapshot(a,str(source))==s
    for token in (b,o):
        assert auth.imports(token)=={"items":[]}
        try:auth.import_snapshot(token,str(source));raise AssertionError("Foreign archive visible")
        except Denied:pass
    assert hashlib.sha256(path.read_bytes()).digest()==before
    from starlette.testclient import TestClient
    from desk_identity_api import create_app,COOKIE
    with TestClient(create_app(None,"https://desk.example",auth=auth),base_url="https://desk.example") as c:
        c.cookies.set(COOKIE,a)
        assert c.get("/api/workspace/imports").json()["items"][0]["holdings"]==1
        assert c.get("/api/workspace/imports/snapshot",params={"source_id":str(source)}).json()==s
        request=dict(source_id=str(source),snapshot_hash=r["sha256"],holding_ids=["h1"],watchlist_ids=["w1"])
        endpoint="/api/workspace/imports/adopt"
        headers={"Origin":"https://desk.example"}
        assert c.post(endpoint,json=dict(request,snapshot_hash="0"*64),headers=headers).status_code==400
        c.cookies.set(COOKIE,b)
        assert c.post(endpoint,json=request,headers=headers).status_code==404
        c.cookies.set(COOKIE,a)
        missing=dict(request,holding_ids=["h1","h2"])
        assert c.post(endpoint,json=missing,headers=headers).status_code==404
        with auth.workspace(a) as (db,owner):
            assert db.execute(text("SELECT count(*) FROM gb_private.manual_holdings WHERE owner_id=:u"),
                              {"u":owner}).scalar_one()==0
            assert db.execute(text("SELECT count(*) FROM gb_private.watch_items WHERE owner_id=:u"),
                              {"u":owner}).scalar_one()==0
        result=c.post(endpoint,json=request,headers=headers)
        assert result.status_code==200,result.text
        adopted=result.json()
        assert adopted["holdings"][0]["state"]=="adopted" and adopted["watchlist"][0]["state"]=="adopted"
        assert adopted["original_archive_preserved"] and not adopted["execution_eligible"]
        again=c.post(endpoint,json=request,headers=headers)
        assert again.status_code==200,again.text
        assert again.json()["holdings"][0]["state"]=="already_adopted"
        assert again.json()["watchlist"][0]["state"]=="already_present"
        assert c.get("/api/workspace/imports/snapshot",params={"source_id":str(source)}).json()==s
        holding=adopted["holdings"][0]["id"];watch=adopted["watchlist"][0]["id"]
        with auth.workspace(a) as (db,owner):
            rows=db.execute(text("SELECT symbol,quantity,average_price FROM gb_private.manual_holdings WHERE id=:i"),{"i":uuid.UUID(holding)}).fetchall()
            assert rows==[("TEST",2,100)]
            assert db.execute(text("SELECT symbol FROM gb_private.watch_items WHERE id=:i"),{"i":uuid.UUID(watch)}).scalar_one()=="TEST"
        # Restore the disposable baseline for subsequent workspace suites.
        assert c.post("/api/workspace/holdings/delete",json={"id":holding,"revision":1},headers=headers).status_code==200
        assert c.post("/api/workspace/watchlist/delete",json={"id":watch},headers=headers).status_code==200
    with pools["workspace"]._engine.begin() as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.legacy_imports")).scalar_one()==0
    from legacy_history_ci import exercise_history
    exercise_history(pools,root,path,source,a,b,o)
    print("LEGACY IMPORT PASS: exact snapshot reconciliation, retry, mapping conflict, read-only source, private archive HTTP",flush=True)
