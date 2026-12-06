"""Real SQLite fixtures using production schema SQL, actual PG archive and HTTP."""
import hashlib
import re
import sqlite3
from pathlib import Path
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
        c.cookies.set(COOKIE,b)
        assert c.get("/api/workspace/history/snapshot",params={"source_id":str(source),"category":"app_history"}).status_code==404
    with pools["workspace"]._engine.begin() as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.legacy_history")).scalar_one()==0
    print("HISTORY MIGRATION PASS: strategies, sessions, private AI archives, paper reconciliation, immutable retry, RLS HTTP",flush=True)


def exercise_coordinated_import(pools,root):
    """Commit all three verified SQLite archives together; fail atomically."""
    import uuid
    from unittest.mock import patch
    from sqlite_snapshot import create,verify
    import migration_preflight as migration
    from legacy_history import write_history
    app=root/"history-app.db";paper=root/"history-paper.db"
    app_backup=root/"coordinated-app";paper_backup=root/"coordinated-paper"
    create(app,app_backup);create(paper,paper_backup)
    before=(verify(app_backup),verify(paper_backup))
    source=uuid.uuid4()
    inputs=(app_backup,paper_backup,"old_a",source,"alice")
    auth=PgIdentity(pools["identity"],pools["workspace"])
    report=migration.preflight(*inputs)
    checksum=report["sha256"]
    with pools["identity"].transaction() as c:
        owner=c.execute(text("SELECT uid FROM gb_identity.users WHERE username='alice'")).scalar_one()
    def counts():
        with pools["workspace"].workspace(owner) as c:
            return tuple(c.execute(text("SELECT count(*) FROM gb_private."+table+" WHERE source_id=:s"),
                         {"s":source}).scalar_one() for table in ("legacy_imports","legacy_history"))
    assert counts()==(0,0)
    def reject(fn):
        try:fn()
        except (RuntimeError,ValueError):return
        raise AssertionError("Invalid coordinated import accepted")
    reject(lambda:migration.apply(auth,*inputs,checksum))
    reject(lambda:migration.apply(auth,*inputs,"wrong",confirm_dev=True))
    assert counts()==(0,0)
    def fail_last(c,uid,snapshot,expected):
        if snapshot["category"]=="paper_history":
            raise RuntimeError("fixture rollback")
        return write_history(c,uid,snapshot,expected)
    with patch.object(migration,"write_history",side_effect=fail_last):
        reject(lambda:migration.apply(auth,*inputs,checksum,confirm_dev=True))
    assert counts()==(0,0)
    first=migration.apply(auth,*inputs,checksum,confirm_dev=True)
    assert first["applied"] and first["postgres_target_checked"] and not first["live_orders_enabled"]
    assert counts()==(1,2)
    assert first["results"]["portfolio_watchlist"]["state"]=="imported"
    retry=migration.apply(auth,*inputs,checksum,confirm_dev=True)
    assert retry["results"]["portfolio_watchlist"]["state"]=="already_imported"
    assert counts()==(1,2)
    other=(*inputs[:-1],"bob")
    reject(lambda:migration.apply(auth,*other,migration.preflight(*other)["sha256"],confirm_dev=True))
    assert counts()==(1,2)
    assert before==(verify(app_backup),verify(paper_backup))
    print("COORDINATED LEGACY IMPORT PASS: review digest, all-or-nothing archives, retry and no remapping",flush=True)
