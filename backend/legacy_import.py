"""Explicit development-only import of one legacy user's holdings and watchlists.
Read-only SQLite snapshot; immutable PostgreSQL archive, not live portfolio state.
No credentials, passwords, profile rows, AI messages or market candles are read.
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
from desk_auth import Denied, username

LIMIT=1000
MAX_BYTES=2*1024*1024
COLUMNS={
 "portfolios":("holding_id","portfolio_name","symbol","exchange","asset_type","qty","avg_price","target","sl","buy_date","thesis","tags_json","status","updated_at"),
 "watchlists":("list_id","folder_id","name","symbols_json","updated_at")
}

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def strict_list(value):
    if not isinstance(value,str):raise ValueError("Expected stored JSON list")
    def reject(_):raise ValueError("Nonfinite JSON")
    items=json.loads(value,parse_constant=reject)
    if not isinstance(items,list):raise ValueError("Expected stored JSON list")
    return items

def _legacy_user(value):
    if not isinstance(value,str) or not 1<=len(value)<=128 or "\x00" in value:
        raise ValueError("Invalid legacy user")
    return value


def _validate_record(table,row,seen):
    cols=COLUMNS[table]
    if not isinstance(row,dict) or set(row)!=set(cols):
        raise ValueError("Invalid legacy record fields")
    ident=row[cols[0]]
    if not isinstance(ident,str) or not ident or ident in seen:
        raise ValueError("Missing or duplicate legacy ID")
    if any((v is not None and type(v) not in (str,int,float))
           or isinstance(v,str) and "\x00" in v
           or type(v) is float and not math.isfinite(v) for v in row.values()):
        raise ValueError("Invalid legacy record value")
    if table=="portfolios":
        for col in ("qty","avg_price","target","sl"):
            if type(row[col]) not in (int,float):raise ValueError("Invalid holding number")
        if not isinstance(row["symbol"],str) or not row["symbol"].strip():raise ValueError("Invalid symbol")
        strict_list(row["tags_json"])
    else:
        strict_list(row["symbols_json"])
        if not isinstance(row["name"],str) or not row["name"].strip():raise ValueError("Invalid watchlist name")
    seen.add(ident)


def read_snapshot(path,legacy_user,source_id,target):
    path=Path(path).expanduser()
    source_id=str(uuid.UUID(str(source_id)))
    target=username(target)
    _legacy_user(legacy_user)
    if path.is_symlink() or not path.is_file():raise ValueError("Unsafe or missing source")
    result={"version":1,"source_id":source_id,"legacy_user":legacy_user,"target_username":target,"records":{}}
    size=0
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)) as c:
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")
        if c.execute("SELECT count(*) FROM users WHERE user_id=?",(legacy_user,)).fetchone()[0]!=1:
            raise ValueError("Unknown legacy user")
        for table,cols in COLUMNS.items():
            rows=c.execute("SELECT "+",".join(cols)+" FROM "+table+" WHERE user_id=? ORDER BY "+cols[0]+" LIMIT ?",(legacy_user,LIMIT+1))
            out=[];seen=set()
            for row in rows:
                if len(out)>=LIMIT:raise ValueError("Snapshot record limit exceeded")
                r=dict(row)
                _validate_record(table,r,seen)
                size+=len(canonical(r))
                if size>MAX_BYTES:raise ValueError("Snapshot byte limit exceeded")
                out.append(r)
            result["records"][table]=out
    return result

def plan(snapshot):
    fields={"version","source_id","legacy_user","target_username","records"}
    if (not isinstance(snapshot,dict) or set(snapshot)!=fields
            or type(snapshot["version"]) is not int or snapshot["version"]!=1):
        raise ValueError("Invalid legacy snapshot")
    source,target=snapshot["source_id"],snapshot["target_username"]
    if not isinstance(source,str) or str(uuid.UUID(source))!=source:
        raise ValueError("Invalid legacy source identity")
    if not isinstance(target,str):raise ValueError("Invalid import target")
    try:normalized=username(target)
    except Denied as exc:raise ValueError("Invalid import target") from exc
    if normalized!=target:raise ValueError("Invalid import target")
    _legacy_user(snapshot["legacy_user"])
    records=snapshot["records"]
    if not isinstance(records,dict) or set(records)!=set(COLUMNS):
        raise ValueError("Invalid legacy record tables")
    for table,rows in records.items():
        if not isinstance(rows,list) or len(rows)>LIMIT:raise ValueError("Snapshot record limit exceeded")
        seen=set()
        for row in rows:_validate_record(table,row,seen)
    raw=canonical(snapshot)
    if len(raw)>MAX_BYTES:raise ValueError("Snapshot byte limit exceeded")
    return {"sha256":hashlib.sha256(raw).hexdigest(),"counts":{k:len(v) for k,v in snapshot["records"].items()},"target_username":snapshot["target_username"],"source_id":snapshot["source_id"]}

def resolve_owner(connection,target):
    uid=connection.execute(text("SELECT uid FROM gb_identity.users WHERE username=:n AND active FOR SHARE"),{"n":target}).scalar()
    if uid is None:raise ValueError("Target account unavailable")
    return uid


def write_snapshot(c,uid,snapshot,expected):
    """Write and reconcile in a caller-owned PostgreSQL transaction."""
    report=plan(snapshot)
    if not isinstance(expected,str) or expected!=report["sha256"]:
        raise ValueError("Snapshot changed or confirmation mismatch")
    args={"s":uuid.UUID(snapshot["source_id"]),"l":snapshot["legacy_user"],"u":uid,"h":report["sha256"],"p":canonical(snapshot).decode()}
    # INSERT conflict handling makes simultaneous exact retries idempotent.
    inserted=c.execute(text("""INSERT INTO gb_private.legacy_imports(source_id,legacy_user,owner_id,snapshot_hash,payload)
        VALUES(:s,:l,:u,:h,CAST(:p AS jsonb))
        ON CONFLICT(source_id,legacy_user) DO NOTHING RETURNING source_id"""),args).scalar()
    stored=c.execute(text("""SELECT snapshot_hash,payload FROM gb_private.legacy_imports
        WHERE source_id=:s AND legacy_user=:l AND owner_id=:u"""),args).mappings().first()
    if stored is None or stored["snapshot_hash"]!=report["sha256"] or canonical(stored["payload"])!=canonical(snapshot):
        raise ValueError("Existing snapshot differs or mapping conflict; no overwrite")
    return dict(report,state="imported" if inserted is not None else "already_imported")


def apply_snapshot(auth,snapshot,expected):
    if not isinstance(expected,str) or expected!=plan(snapshot)["sha256"]:
        raise ValueError("Snapshot changed or confirmation mismatch")
    # Offline operator explicitly maps a legacy ID to an existing active user.
    with auth.identity.transaction() as i:
        uid=resolve_owner(i,snapshot["target_username"])
        try:
            with auth.workspaces.workspace(uid) as c:
                return write_snapshot(c,uid,snapshot,expected)
        except IntegrityError:
            raise ValueError("Source mapping or snapshot conflict; no changes applied") from None


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=["plan","apply"])
    p.add_argument("--app-db",type=Path,required=True)
    p.add_argument("--legacy-user",required=True)
    p.add_argument("--source-id",required=True,help="Stable UUID for this source database; reuse on retries")
    p.add_argument("--target-username",required=True)
    p.add_argument("--expected-sha256")
    p.add_argument("--confirm-dev",action="store_true")
    p.add_argument("--directory",type=Path)
    p.add_argument("--port",type=int,default=5433)
    a=p.parse_args()
    if a.mode=="apply" and not(a.confirm_dev and a.expected_sha256):p.error("apply requires --confirm-dev and --expected-sha256 from plan")
    auth=None
    try:
        snapshot=read_snapshot(a.app_db,a.legacy_user,a.source_id,a.target_username)
        if a.mode=="plan":r=plan(snapshot)
        else:
            from pg_identity import from_vault
            from pg_provision import DEFAULT_DIR
            auth=from_vault(a.directory or DEFAULT_DIR,a.port)
            r=apply_snapshot(auth,snapshot,a.expected_sha256)
        print(json.dumps(r,sort_keys=True))
    except Exception as exc:
        print("IMPORT FAILED:",type(exc).__name__,file=sys.stderr);return 1
    finally:
        if auth:auth.dispose()
    return 0

if __name__=="__main__":raise SystemExit(main())
