"""Disposable real PG + production SQLite schema fixture."""
import hashlib
import sqlite3
from sqlalchemy import text
from starlette.testclient import TestClient
from pg_identity import PgIdentity
from desk_identity_api import create_app
from pg_market import read_plan,report,apply_plan,coverage
from equity_ingest import SCHEMA

def exercise_market(pools,root):
    path=root/"market-source.db"
    with sqlite3.connect(path) as c:
        c.executescript(SCHEMA)
        c.executemany("INSERT INTO universe VALUES(?,?,NULL,'EQ',NULL,1,'2026-01-01','{}')",[("INE000A01001","FIXTUREA"),("INE000B01002","FIXTUREB")])
        c.executemany("INSERT INTO daily_bars VALUES(?,?,'yahoo',100,110,90,105,?,NULL,NULL,NULL,'2026-01-06T18:00:00+05:30')",
                      [("INE000A01001","2026-01-05",1000),("INE000A01001","2026-01-06",None)])
    original=hashlib.sha256(path.read_bytes()).digest()
    pool=pools["ingest"];reader=pools["reader"]
    catalog=read_plan(path,"catalog")
    assert apply_plan(pool,catalog,report(catalog)["sha256"])["state"]=="imported"
    daily=read_plan(path,"daily",["INE000A01001","INE000B01002"],"2026-01-01","2026-01-06")
    r=report(daily)
    assert r["observations"]==2 and r["instruments_with_history"]==1
    try:apply_plan(pool,daily,"wrong");raise AssertionError("Wrong plan accepted")
    except ValueError:pass
    assert apply_plan(pool,daily,r["sha256"])["state"]=="imported"
    assert apply_plan(pool,daily,r["sha256"])["state"]=="already_imported"
    assert hashlib.sha256(path.read_bytes()).digest()==original
    status=coverage(reader)
    assert status["registered_instruments"]==3 and status["history_instruments"]==1 and status["observations"]==2,status
    assert status["last_day"]=="2026-01-06" and status["instruments_on_last_day"]==1 and status["live"] is False
    with sqlite3.connect(path) as c:c.execute("UPDATE daily_bars SET close=106 WHERE day='2026-01-06'")
    conflict=read_plan(path,"daily",["INE000A01001"],"2026-01-01","2026-01-06")
    try:apply_plan(pool,conflict,report(conflict)["sha256"]);raise AssertionError("Conflicting observation overwritten")
    except ValueError:pass
    assert coverage(reader)["observations"]==2 and len(coverage(reader)["batches"])==2
    with reader.transaction() as c:
        assert c.execute(text("SELECT volume FROM gb_market.daily_observations WHERE trade_day='2026-01-06'")).scalar_one() is None
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=reader)
    origin="https://desk.example"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        command="/api/workspace/gb-ai/command"
        assert c.post(command,json={"command":"Hey GB","context":None}).status_code==401
        research="/api/workspace/instrument/research"
        assert c.post(research,json={"symbol":"FIXTUREA","exchange":"NSE"}).status_code==401
        assert c.get("/api/admin/data-center").status_code==401
        for name,code in (("alice",403),("owner",200)):
            assert c.post("/api/auth/login",json={"username":name,"password":"ci-fixture-password-123"}).status_code==200
            assert c.get("/api/admin/data-center").status_code==code
            response=c.post(research,json={"symbol":"FIXTUREA","exchange":"NSE"})
            assert response.status_code==200,response.text
            data=response.json()
            assert data["status"]=="stored_history" and len(data["bars"])==2
            assert data["instrument"]["isin"]=="INE000A01001"
            assert data["bars"][1]["volume"] is None and data["metrics"]["bar_count"]==2
            assert data["live"] is False and data["ai_status"]=="not_connected"
            assert data["metrics"]["sample_max_drawdown_pct"]=="0.0000"
            assert data["metrics"]["atr14"] is None and data["metrics"]["return_volatility20_pct"] is None
            gb=c.post(command,json={"command":"Hey GB risk","context":{"symbol":"FIXTUREA","exchange":"NSE"}})
            assert gb.status_code==200,gb.text
            assert gb.json()["brand"]=="GB AI" and gb.json()["as_of"]=="2026-01-06"
            assert gb.json()["model_connected"] is False and gb.json()["execution_eligible"] is False
            assert gb.json()["evidence"][0]["value"] is None
            bt=c.post(command,json={"command":"Hey GB backtest","context":{"symbol":"FIXTUREA","exchange":"NSE"}})
            assert bt.status_code==200,bt.text
            assert bt.json()["research_version"]=="v5_foundation"
            assert bt.json()["validation"]["status"]=="insufficient_history"
            assert bt.json()["validation"]["metrics"] is None and bt.json()["rule_analysis"] is None
            assert bt.json()["validation"]["execution_eligible"] is False
            assert bt.json()["validation"]["cost_sensitivity"]==[]
            assert len(bt.json()["quant_features"])==6
            assert all(v is None for v in bt.json()["quant_features"].values())
            assert c.post(command,json={"command":"Hey GB buy NSE:FIXTUREA","context":None}).json()["task"]=="unsupported"
            assert c.post(command,json={"command":"Hey GB","context":{"owner_id":"fake"}}).status_code==400
            assert c.post(research,json={"symbol":"FIXTUREB","exchange":"NSE"}).json()["status"]=="no_history"
            assert c.post(research,json={"symbol":"MISSING","exchange":"NSE"}).json()["status"]=="catalog_unavailable"
            assert c.post(research,json={"symbol":"FIXTUREA","exchange":"NSE","owner_id":"fake"}).status_code==400
            assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/admin/data-center",json={}).status_code==405
    print("CENTRAL MARKET PASS: production SQLite schema, append-only OHLCV, exact retry, conflict rollback, coverage, owner-only HTTP",flush=True)
