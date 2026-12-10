"""Real SQLite fixtures using production schema SQL, actual PG archive and HTTP."""
import hashlib
import re
import sqlite3
from pathlib import Path
from uuid import uuid4
from sqlalchemy import text
from starlette.testclient import TestClient
from desk_identity_api import create_app,COOKIE
from desk_auth import Denied
from pg_identity import PgIdentity
from legacy_history import read_history,plan_history,apply_history

ROOT=Path(__file__).resolve().parent.parent
def ddl(fragment):
    s=(ROOT/"builder/src_py"/fragment).read_text()
    return re.search(r'executescript\("""(.*?)"""\)',s,re.S).group(1)

def exercise_history(pools,root,old_path,source,a,b,o):
    app=root/"history-app.db";paper=root/"history-paper.db"
    with sqlite3.connect(app) as c:
        c.executescript(ddl("97b_store_sqlite.py"))
        c.execute("INSERT INTO users(user_id,name) VALUES('old_a','A'),('old_b','B')")
        c.execute("INSERT INTO folders(folder_id,user_id,name) VALUES('f1','old_a','Folder')")
        c.execute("INSERT INTO strategies(strategy_id,user_id,folder_id,name,settings_json,tags_json,stats_json,deleted_at) VALUES('s1','old_a','f1','Archived','{}','[]','null','2026-01-01')")
        c.execute("INSERT INTO trade_sessions(session_id,user_id,strategy_id,status,capital,pnl,trades_json,events_json,settings_json) VALUES('t1','old_a','s1','running',1000,18,'[]','[]','{}')")
        c.execute("INSERT INTO ai_memory(mem_id,user_id,summary_json) VALUES('m1','old_a','{}')")
        c.execute("INSERT INTO ai_chat_log(msg_id,user_id,role,content,meta_json) VALUES('c1','old_a','user','private fixture','{}'),('c2','old_b','user','OTHER_PRIVATE','{}')")
    with sqlite3.connect(paper) as c:
        c.executescript(ddl("84e_paper_manual.py"))
        for table in ("mp_positions","mp_trades"):c.execute("ALTER TABLE "+table+" ADD COLUMN entry_fee REAL")
        c.execute("INSERT INTO mp_account VALUES('old_a',1018,1000,0,'2026-01-01')")
        c.execute("INSERT INTO mp_trades(id,user_id,pnl,charges,entry_fee) VALUES('tr1','old_a',18,2,1)")
        c.execute("INSERT INTO mp_orders(id,user_id,status,qty) VALUES('o1','old_a','OPEN',1)")
    auth=PgIdentity(pools["identity"],pools["workspace"])
    saved={}
    for category,path in (("app_history",app),("paper_history",paper)):
        before=hashlib.sha256(path.read_bytes()).digest()
        s=read_history(path,"old_a",source,"alice",category);saved[category]=s
        assert "OTHER_PRIVATE" not in str(s)
        r=plan_history(s)
        if category=="app_history":
            assert r["counts"]=={"folders":1,"strategies":1,"trade_sessions":1,"ai_memory":1,"ai_chat_log":1}
            assert s["records"]["trade_sessions"][0]["status"]=="running"
        else:assert r["reconciliation"]=={"state":"reconciled","difference":0.0}
        for _ in range(2):assert apply_history(auth,s,r["sha256"])["state"]=="verified"
        changed={**s,"target_username":"bob"}
        try:apply_history(auth,changed,plan_history(changed)["sha256"]);raise AssertionError("Foreign mapping accepted")
        except ValueError:pass
        assert hashlib.sha256(path.read_bytes()).digest()==before
        assert auth.history_snapshot(a,str(source),category)==s
        for token in (b,o):
            try:auth.history_snapshot(token,str(source),category);raise AssertionError("Foreign history exposed")
            except Denied:pass
    assert len(auth.history_imports(a)["items"])==2 and auth.history_imports(o)=={"items":[]}
    with sqlite3.connect(paper) as c:c.execute("UPDATE mp_trades SET entry_fee=NULL")
    s=read_history(paper,"old_a",source,"alice","paper_history")
    assert s["reconciliation"]["state"]=="unknown_legacy_basis"
    try:apply_history(auth,s,plan_history(s)["sha256"]);raise AssertionError("Changed snapshot overwritten")
    except ValueError:pass
    with TestClient(create_app(None,"https://desk.example",auth=auth),base_url="https://desk.example") as c:
        c.cookies.set(COOKIE,a)
        assert len(c.get("/api/workspace/history").json()["items"])==2
        assert c.get("/api/workspace/history/snapshot",params={"source_id":str(source),"category":"app_history"}).json()==saved["app_history"]
        c.headers["Origin"]="https://desk.example"
        ai="/api/workspace/gb-ai"
        frozen=c.get("/api/workspace/history/snapshot",params={"source_id":str(source),"category":"app_history"}).json()
        # Legacy review never becomes AI chat, a live run, or a new notice.
        assert c.post(ai+"/history",json={"before":None}).json()=={
            "state":"history","items":[],"next":None,"execution_eligible":False}
        turn=str(uuid4())
        remembered=c.post(ai+"/query",json={"command":"Hey GB help","context":None,"remember_turn":turn})
        assert remembered.status_code==200,remembered.text
        assert remembered.json()["memory"]=={"state":"saved","turn_id":turn}
        assert remembered.json()["execution_eligible"] is False
        saved_memory=c.post(ai+"/history",json={"before":None}).json()["items"]
        assert [entry["question"] for entry in saved_memory]==["Hey GB help"]
        assert "private fixture" not in str(saved_memory) and "OTHER_PRIVATE" not in str(saved_memory)
        c.cookies.set(COOKIE,b)
        assert c.get("/api/workspace/history/snapshot",params={"source_id":str(source),"category":"app_history"}).status_code==404
        assert c.post(ai+"/history",json={"before":None}).json()["items"]==[]
        assert c.post(ai+"/forget",json={}).json()["deleted"]==0
        assert c.post('/api/admin/gb-ai/blind-research',json={"before":None}).status_code==403
        assert c.get('/api/admin/features').status_code==403
        assert c.get('/api/admin/data-center').status_code==403
        c.cookies.set(COOKIE,o)
        assert c.post(ai+"/history",json={"before":None}).json()["items"]==[]
        assert c.post('/api/admin/gb-ai/blind-research',json={"before":None}).json()["items"]==[]
        c.cookies.set(COOKIE,a)
        assert c.post(ai+"/forget",json={}).json()["deleted"]==1
        assert c.get("/api/workspace/history/snapshot",params={"source_id":str(source),"category":"app_history"}).json()==frozen
    with pools["workspace"]._engine.begin() as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.legacy_history")).scalar_one()==0
    print("HISTORY MIGRATION PASS: strategies, sessions, private AI archives, paper reconciliation, immutable retry, RLS HTTP",flush=True)


def exercise_coordinated_import(pools,root):
    """Commit all verified SQLite archives together; fail atomically."""
    import uuid
    from unittest.mock import patch
    from sqlite_snapshot import create,verify
    import migration_preflight as migration
    from legacy_history import write_history
    app=root/"history-app.db";paper=root/"history-paper.db"
    alerts=root/"history-alerts.db"
    with sqlite3.connect(app) as c:
        c.execute("INSERT INTO paper_archive_state VALUES('old_a','t1','{}')")
    with sqlite3.connect(paper) as c:
        c.executescript("""CREATE TABLE mp_risk(user_id TEXT PRIMARY KEY,paused INTEGER,daily_loss_limit REAL);
            CREATE TABLE mp_cost_schedule(user_id TEXT PRIMARY KEY,schedule_json TEXT,updated TEXT);
            CREATE TABLE mp_exec_quality(order_id TEXT PRIMARY KEY,user_id TEXT,ts TEXT,sym TEXT,side TEXT,
                qty INTEGER,ref_price REAL,fill_price REAL,slippage_bps REAL,slippage_amount REAL,explicit_cost REAL,cost_json TEXT);
            CREATE TABLE mp_requests(user_id TEXT,request_id TEXT,fingerprint TEXT,response TEXT);
            INSERT INTO mp_risk VALUES('old_a',1,200),('old_b',0,999);
            INSERT INTO mp_cost_schedule VALUES('old_a','{}','2026-01-01');
            INSERT INTO mp_exec_quality VALUES('o1','old_a','2026-01-01','TEST','BUY',2,10,11,100,2,1,'{}');
            INSERT INTO mp_requests VALUES('old_a','req','fingerprint','NEVER_REPLAY');""")
    with sqlite3.connect(alerts) as c:
        c.executescript(ddl("84d_alerts_engine.py"))
        c.execute("ALTER TABLE alert_events ADD COLUMN evidence TEXT")
        c.execute("INSERT INTO alert_rules(id,user_id,cond,enabled,notify,once) VALUES('rule','old_a','{}',1,0,1)")
        c.execute("INSERT INTO alert_events(user_id,rule_id,read,evidence) VALUES('old_a','rule',0,'{}'),('old_b','foreign',1,'{}')")
    app_backup=root/"coordinated-app";paper_backup=root/"coordinated-paper";alert_backup=root/"coordinated-alerts"
    create(app,app_backup);create(paper,paper_backup);create(alerts,alert_backup)
    before=tuple(verify(x) for x in (app_backup,paper_backup,alert_backup))
    source=uuid.uuid4()
    inputs=(app_backup,paper_backup,"old_a",source,"alice")
    opts={"alerts_backup":alert_backup}
    auth=PgIdentity(pools["identity"],pools["workspace"])
    report=migration.preflight(*inputs,**opts)
    checksum=report["sha256"]
    with pools["identity"].transaction() as c:
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='alice'")).scalar_one()
        other_owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='bob'")).scalar_one()
    def counts(uid=owner):
        with pools["workspace"].workspace(uid) as c:
            return tuple(c.execute(text("SELECT count(*) FROM gb_private."+table+" WHERE source_id=:s"),
                         {"s":source}).scalar_one() for table in ("legacy_imports","legacy_history"))
    assert counts()==(0,0)
    def reject(fn):
        try:fn()
        except (RuntimeError,ValueError):return
        raise AssertionError("Invalid coordinated import accepted")
    reject(lambda:migration.apply(auth,*inputs,checksum,**opts))
    reject(lambda:migration.apply(auth,*inputs,"wrong",confirm_dev=True,**opts))
    reject(lambda:migration.apply(auth,*inputs,checksum,confirm_dev=True))
    assert counts()==(0,0)
    def fail_last(c,uid,snapshot,expected):
        if snapshot["category"]=="alerts_history":
            raise RuntimeError("fixture rollback")
        return write_history(c,uid,snapshot,expected)
    with patch.object(migration,"write_history",side_effect=fail_last):
        reject(lambda:migration.apply(auth,*inputs,checksum,confirm_dev=True,**opts))
    assert counts()==(0,0)
    first=migration.apply(auth,*inputs,checksum,confirm_dev=True,**opts)
    assert first["applied"] and first["postgres_target_checked"] and not first["live_orders_enabled"]
    assert counts()==(1,5) and counts(other_owner)==(0,0)
    assert first["results"]["portfolio_watchlist"]["state"]=="imported"
    retry=migration.apply(auth,*inputs,checksum,confirm_dev=True,**opts)
    assert retry["results"]["portfolio_watchlist"]["state"]=="already_imported"
    assert counts()==(1,5)
    other=(*inputs[:-1],"bob")
    reject(lambda:migration.apply(auth,*other,migration.preflight(*other,**opts)["sha256"],confirm_dev=True,**opts))
    assert counts()==(1,5) and counts(other_owner)==(0,0)
    with pools["workspace"].workspace(owner) as c:
        payloads={category:payload for category,payload in c.execute(text(
            "SELECT category,payload FROM gb_private.legacy_history WHERE source_id=:s"),{"s":source})}
        assert payloads["paper_auxiliary"]["records"]["mp_risk"]==[{"paused":1,"daily_loss_limit":200.0}]
        assert len(payloads["app_auxiliary"]["records"]["paper_archive_state"])==1
        assert len(payloads["alerts_history"]["records"]["alert_events"])==1
        assert "foreign" not in str(payloads["alerts_history"]) and "NEVER_REPLAY" not in str(payloads)
        assert all(not payloads[k]["reconciliation"]["runtime_reactivation"] for k in
                   ("app_auxiliary","paper_auxiliary","alerts_history"))
    assert before==tuple(verify(x) for x in (app_backup,paper_backup,alert_backup))
    print("COORDINATED LEGACY IMPORT PASS: all six archives, review digest, atomic rollback, retry and no remapping",flush=True)
