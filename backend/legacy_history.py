"""Offline archive import. History is never resumed, executed, or sent to an AI.
Uses the previously established legacy_imports mapping. No credential/profile
tables or request replay records are selected. Free text may contain sensitive data.
"""
import argparse
import hashlib
import json
import math
import sqlite3
import sys
import uuid
from contextlib import closing
from pathlib import Path
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from desk_auth import username
from legacy_import import canonical,MAX_BYTES,LIMIT,resolve_owner

APP={
"folders":("folder_id","name","kind","sort_order","created_at"),
"strategies":("strategy_id","folder_id","schema_ver","name","note","inst","tags_json","pinned","settings_json","stats_json","created_at","updated_at","deleted_at"),
"trade_sessions":("session_id","strategy_id","name","mode","inst","status","capital","pnl","from_date","to_date","trades_json","events_json","settings_json","started_at","ended_at"),
"ai_memory":("mem_id","kind","symbol","regime_tag","summary_json","keywords","created_at"),
"ai_chat_log":("msg_id","thread_key","tab","role","content","meta_json","created_at")
}
PAPER={
"mp_account":("cash","capital","allow_demo","created"),
"mp_orders":("id","ts","sym","side","otype","product","qty","price","trigger_p","sl","target","status","fill_price","fill_ts","note","demo"),
"mp_positions":("sym","product","qty","avg","sl","target","opened","demo","entry_fee"),
"mp_trades":("id","sym","side","qty","entry","exit_p","entry_ts","exit_ts","pnl","charges","reason","product","note","tags","rating","demo","entry_fee")
}
KEYS={"mp_account":(),"mp_positions":("sym","product")}
JSON_TYPES={"tags_json":(list,),"settings_json":(dict,),"stats_json":(dict,type(None)),
"trades_json":(list,),"events_json":(list,),"summary_json":(dict,),"meta_json":(dict,type(None))}
NUMBERS={"cash","capital","qty","avg","price","trigger_p","sl","target","fill_price","entry","exit_p","pnl","charges","entry_fee"}

def reject(_):raise ValueError("Nonfinite JSON")

def validate(row):
    for k,v in row.items():
        if v is None:continue # preserve historical unknowns; never invent values
        if k in NUMBERS and (type(v) not in (int,float) or not math.isfinite(v)):
            raise ValueError("Invalid historical number")
        if isinstance(v,str) and "\x00" in v:raise ValueError("Invalid stored text")
        if k in JSON_TYPES:
            if not isinstance(v,str):raise ValueError("Invalid stored JSON")
            parsed=json.loads(v,parse_constant=reject)
            if not isinstance(parsed,JSON_TYPES[k]):raise ValueError("Unexpected stored JSON shape")
            canonical(parsed)
    canonical(row)

def paper_reconcile(records):
    accounts=records["mp_account"]; positions=records["mp_positions"];trades=records["mp_trades"]
    if not accounts:
        return {"state":"missing_account" if any(records[t] for t in ("mp_orders","mp_positions","mp_trades")) else "empty","difference":None}
    a=accounts[0]
    values=[a["cash"],a["capital"]]+[t["pnl"] for t in trades]+[r["entry_fee"] for r in positions]+[r["entry_fee"] for r in trades]
    if any(v is None for v in values):return {"state":"unknown_legacy_basis","difference":None}
    delta=math.fsum([a["cash"],-a["capital"]]+[-t["pnl"] for t in trades]+[r["entry_fee"] for r in positions])
    return {"state":"reconciled" if abs(delta)<.005 else "mismatch","difference":delta}

def read_history(path,legacy_user,source_id,target,category):
    path=Path(path).expanduser()
    if category not in ("app_history","paper_history"):raise ValueError("Invalid category")
    if not isinstance(legacy_user,str) or not 1<=len(legacy_user)<=128 or "\x00" in legacy_user:raise ValueError("Invalid legacy user")
    if path.is_symlink() or not path.is_file():raise ValueError("Unsafe or missing source")
    result={"version":1,"source_id":str(uuid.UUID(str(source_id))),"legacy_user":legacy_user,
            "target_username":username(target),"category":category,"records":{}}
    spec=APP if category=="app_history" else PAPER
    size=0
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)) as c:
        c.row_factory=sqlite3.Row;c.execute("PRAGMA query_only=ON");c.execute("BEGIN")
        if category=="app_history" and c.execute("SELECT count(*) FROM users WHERE user_id=?",(legacy_user,)).fetchone()[0]!=1:
            raise ValueError("Unknown legacy user")
        for table,cols in spec.items():
            keys=KEYS.get(table,(cols[0],))
            found={r[1] for r in c.execute("PRAGMA table_info("+table+")")}
            missing=set(cols)-found
            if missing-{"entry_fee"} or "user_id" not in found:raise ValueError("Unsupported source schema")
            selected=",".join(k if k in found else "NULL AS "+k for k in cols)
            order=" ORDER BY "+",".join(keys) if keys else ""
            rows=c.execute("SELECT "+selected+" FROM "+table+" WHERE user_id=?"+order+" LIMIT ?",(legacy_user,LIMIT+1))
            out=[];seen=set()
            for row in rows:
                if len(out)>=LIMIT:raise ValueError("History row limit exceeded")
                r=dict(row);key=tuple(r[k] for k in keys)
                if any(not isinstance(v,str) or not v for v in key) or key in seen:raise ValueError("Invalid/duplicate historical ID")
                seen.add(key);validate(r)
                size+=len(canonical(r))
                if size>MAX_BYTES:raise ValueError("History byte limit exceeded")
                out.append(r)
            result["records"][table]=out
    if category=="paper_history":result["reconciliation"]=paper_reconcile(result["records"])
    else:
        folders={r["folder_id"] for r in result["records"]["folders"]}
        strategies={r["strategy_id"] for r in result["records"]["strategies"]}
        result["reconciliation"]={"state":"archived_not_executed",
          "missing_folder_references":sum(bool(r["folder_id"] and r["folder_id"] not in folders) for r in result["records"]["strategies"]),
          "missing_strategy_references":sum(bool(r["strategy_id"] and r["strategy_id"] not in strategies) for r in result["records"]["trade_sessions"])}
    return result

def plan_history(snapshot):
    raw=canonical(snapshot)
    if len(raw)>MAX_BYTES:raise ValueError("History byte limit exceeded")
    return {"sha256":hashlib.sha256(raw).hexdigest(),"source_id":snapshot["source_id"],"target_username":snapshot["target_username"],
        "category":snapshot["category"],"counts":{k:len(v) for k,v in snapshot["records"].items()},"reconciliation":snapshot["reconciliation"]}

def write_history(c,uid,snapshot,expected):
    """Use the same owner-scoped transaction as the portfolio mapping."""
    report=plan_history(snapshot)
    if expected!=report["sha256"]:raise ValueError("Confirmation mismatch")
    args={"s":uuid.UUID(snapshot["source_id"]),"l":snapshot["legacy_user"],"u":uid,"k":snapshot["category"],"h":report["sha256"],"p":canonical(snapshot).decode()}
    if c.execute(text("SELECT 1 FROM gb_private.legacy_imports WHERE source_id=:s AND legacy_user=:l AND owner_id=:u"),args).scalar() is None:
        raise ValueError("Import portfolio/watchlist mapping first; no remapping")
    c.execute(text("""INSERT INTO gb_private.legacy_history(source_id,legacy_user,owner_id,category,snapshot_hash,payload)
        VALUES(:s,:l,:u,:k,:h,CAST(:p AS jsonb)) ON CONFLICT(source_id,legacy_user,category) DO NOTHING"""),args)
    stored=c.execute(text("""SELECT snapshot_hash,payload FROM gb_private.legacy_history
        WHERE source_id=:s AND legacy_user=:l AND category=:k AND owner_id=:u"""),args).mappings().first()
    if stored is None or stored["snapshot_hash"]!=report["sha256"] or canonical(stored["payload"])!=canonical(snapshot):
        raise ValueError("Existing history differs; no overwrite")
    return dict(report,state="verified")


def apply_history(auth,snapshot,expected):
    if expected!=plan_history(snapshot)["sha256"]:raise ValueError("Confirmation mismatch")
    with auth.identity.transaction() as i:
        uid=resolve_owner(i,snapshot["target_username"])
        try:
            with auth.workspaces.workspace(uid) as c:
                return write_history(c,uid,snapshot,expected)
        except IntegrityError:
            raise ValueError("History mapping conflict") from None


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=["plan","apply"])
    p.add_argument("--category",required=True,choices=["app_history","paper_history"])
    p.add_argument("--db",type=Path,required=True)
    p.add_argument("--legacy-user",required=True);p.add_argument("--source-id",required=True);p.add_argument("--target-username",required=True)
    p.add_argument("--expected-sha256");p.add_argument("--confirm-dev",action="store_true")
    p.add_argument("--directory",type=Path);p.add_argument("--port",type=int,default=5433)
    a=p.parse_args()
    if a.mode=="apply" and not(a.confirm_dev and a.expected_sha256):p.error("apply requires --confirm-dev and --expected-sha256")
    auth=None
    try:
        s=read_history(a.db,a.legacy_user,a.source_id,a.target_username,a.category)
        if a.mode=="plan":r=plan_history(s)
        else:
            from pg_identity import from_vault
            from pg_provision import DEFAULT_DIR
            auth=from_vault(a.directory or DEFAULT_DIR,a.port)
            r=apply_history(auth,s,a.expected_sha256)
        print(json.dumps(r,sort_keys=True,allow_nan=False))
    except Exception as exc:
        print("HISTORY IMPORT FAILED:",type(exc).__name__,file=sys.stderr);return 1
    finally:
        if auth:auth.dispose()
    return 0

if __name__=="__main__":raise SystemExit(main())
