"""Rehearse owner-private Upstox data on explicit scratch PostgreSQL. Always rolls back."""
import argparse
from collections import Counter
from contextlib import contextmanager
import shutil
import sqlite3
import tempfile
from datetime import date, datetime
from itertools import islice
from functools import lru_cache
from decimal import Decimal
import json
import re
import os
from pathlib import Path
from selectors import DefaultSelector, EVENT_READ
import stat
import subprocess
from time import monotonic
from uuid import UUID

from inspect_private_upstox_dump import MAX_BYTES, MAX_TOC, toc_tables

BASE = ("owner_id", "account_id")
LAYOUT = {
    "upstox_minute_batches": BASE+("instrument","kind","series_key","trade_day","digest","payload","stored_at"),
    "upstox_intake_status": BASE+("state","attempted_at","last_success_at"),
    "upstox_equity_daily": BASE+("isin","trade_day","open","high","low","close","volume","universe_day","universe_digest","stored_at"),
}
KEYS = {
    "upstox_minute_batches": BASE+("instrument","kind","series_key","trade_day"),
    "upstox_intake_status": BASE,
    "upstox_equity_daily": BASE+("isin","trade_day"),
}
MAX_SQL = 256*1024**2
MAX_ROWS = 100_000
HARD_ROWS = 2_000_000
HARD_SQL_MIB = 2_048
HARD_DUP_BYTES = 512 * 1024**2
DEFAULT_CHUNK_ROWS = 24
MAX_CHUNK_ROWS = 32
CHUNK_SECONDS = 8
ESCAPES = {"b":"\b","f":"\f","n":"\n","r":"\r","t":"\t","v":"\v","\\":"\\"}


def copy_text(field):
    if field == r"\N":
        return None
    def escaped(m):
        char=m.group(1)
        if char not in ESCAPES:
            raise ValueError("unsupported COPY escape")
        return ESCAPES[char]
    return re.sub(r"\\(.)",escaped,field)


def typed(column, value):
    if value is None:
        if column != "last_success_at":
            raise ValueError("unexpected null")
        return None
    if column in BASE:
        return UUID(value)
    if column in ("trade_day","universe_day"):
        return date.fromisoformat(value)
    if column.endswith("_at"):
        out=datetime.fromisoformat(value)
        if out.utcoffset() is None:
            raise ValueError("missing timestamp timezone")
        return out
    if column in ("open","high","low","close"):
        if len(value)>96:
            raise ValueError("numeric limit")
        return Decimal(value)
    if column=="volume":
        if not re.fullmatch("[0-9]{1,19}",value):
            raise ValueError("invalid volume")
        return int(value)
    if column=="payload":
        out=json.loads(value)
        if not isinstance(out,dict):
            raise ValueError("invalid payload")
        return out
    return value


def parse(lines, tables, *, remember=None, max_rows=MAX_ROWS, max_bytes=MAX_SQL):
    headers={f"COPY gb_private.{table} ({', '.join(LAYOUT[table])}) FROM stdin;":table for table in tables}
    if remember is None:
        keys=set()
        def remember(key):
            if key in keys:
                return False
            keys.add(key)
            return True
    seen=set(); active=None; size=0; count=0
    for raw in lines:
        size+=len(raw)
        if size>max_bytes or len(raw)>512*1024 or not raw.endswith(b"\n"):
            raise ValueError("archive size limit")
        line=raw[:-1].decode("utf-8")
        if active is None:
            if line.startswith("COPY "):
                active=headers.get(line)
                if active is None or active in seen:
                    raise ValueError("unexpected COPY statement")
                seen.add(active)
            continue  # Never execute anything from the dump.
        if line == r"\.":
            active=None
            continue
        columns=LAYOUT[active]; fields=line.split("\t")
        if len(columns)!=len(fields) or count>=max_rows:
            raise ValueError("invalid archive row count or width")
        row={c:typed(c,copy_text(f)) for c,f in zip(columns,fields)}
        pk=(active,*(row[k] for k in KEYS[active]))
        if not remember(pk):
            raise ValueError("duplicate archive primary key")
        count+=1
        yield active,row
    if active is not None or seen!=tables:
        raise ValueError("incomplete archive")


def output(fd, flags, *, timeout, limit):
    os.lseek(fd,0,os.SEEK_SET)
    deadline=monotonic()+timeout
    with subprocess.Popen(["pg_restore",*flags,f"/proc/self/fd/{fd}"],
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,pass_fds=(fd,),
            env={"PATH":"/usr/bin:/bin","LC_ALL":"C"}) as proc:
        try:
            size=0; remainder=b""
            with DefaultSelector() as sel:
                sel.register(proc.stdout,EVENT_READ)
                while True:
                    remaining=deadline-monotonic()
                    if remaining<=0 or not sel.select(remaining):
                        raise ValueError("archive decoder deadline")
                    chunk=os.read(proc.stdout.fileno(),16384)
                    if not chunk:
                        break
                    size+=len(chunk)
                    if size>limit:
                        raise ValueError("archive decoder limit")
                    *lines,remainder=(remainder+chunk).split(b"\n")
                    if len(remainder)>512*1024:
                        raise ValueError("archive row limit")
                    yield from (line+b"\n" for line in lines)
            if remainder or proc.wait(timeout=max(.01,deadline-monotonic())):
                raise ValueError("archive decoder failed")
        finally:
            if proc.poll() is None:
                proc.kill()


@contextmanager
def disk_keys(path):
    """Disk-backed exact keys; keep PostgreSQL row payloads out of the index."""
    with tempfile.TemporaryDirectory(prefix=".upx-replay-",dir=path) as d:
        index=Path(d)/"keys.sqlite3"
        db=sqlite3.connect(index)
        try:
            db.execute("PRAGMA cache_size=-2048")
            db.execute("PRAGMA journal_mode=OFF")
            db.execute("PRAGMA synchronous=OFF")
            db.execute("CREATE TABLE keys(k TEXT PRIMARY KEY) WITHOUT ROWID")
            count=0
            def remember(key):
                nonlocal count
                count+=1
                if count % 4096 == 1 and (index.stat().st_size>HARD_DUP_BYTES or
                                         shutil.disk_usage(path).free<256*1024**2):
                    raise ValueError("duplicate index storage budget")
                encoded=json.dumps(key,default=str,separators=(",",":"))
                if len(encoded)>1024:
                    raise ValueError("archive key length limit")
                return db.execute("INSERT OR IGNORE INTO keys(k) VALUES(?)",(encoded,)).rowcount==1
            yield remember
        finally:
            db.close()


@contextmanager
def staged(path, *, max_rows=MAX_ROWS, max_bytes=MAX_SQL, timeout=120):
    if not path.is_absolute():
        raise ValueError("absolute archive path required")
    directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        parent=os.fstat(directory)
        if parent.st_uid!=os.getuid() or parent.st_mode&0o077:
            raise ValueError("private directory required")
        fd=os.open(path.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
        try:
            before=os.fstat(fd)
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or before.st_uid!=os.getuid()
                    or before.st_mode&0o077 or not 5<=before.st_size<=MAX_BYTES or os.read(fd,5)!=b"PGDMP"):
                raise ValueError("private custom archive required")
            tables=toc_tables(b"".join(output(fd,["--list"],timeout=15,limit=MAX_TOC)))
            def source(remember):
                decoder=output(fd,["--data-only","--no-owner","--no-privileges","--file=-"],timeout=timeout,limit=max_bytes)
                try:
                    yield from parse(decoder,tables,remember=remember,max_rows=max_rows,max_bytes=max_bytes)
                finally:
                    decoder.close()
                after=os.fstat(fd)
                if (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                    raise ValueError("archive changed")
            with disk_keys(path.parent) as remember:
                stream=source(remember)
                try:
                    yield stream
                finally:
                    stream.close()
        finally:
            os.close(fd)
    finally:
        os.close(directory)


class ChunkBudgetExceeded(ValueError):
    pass


@contextmanager
def rollback_only(connection):
    tx=connection.begin()
    try:
        yield
    finally:
        tx.rollback()


def rehearse_chunk(identity, rows, owner, account, scratch_port, expected_pin):
    deadline=monotonic()+CHUNK_SECONDS
    from sqlalchemy import text
    from gb_backend.database import private_upstox_archive as archive
    from gb_backend.database import private_upstox_replay as rules
    from gb_backend.database.derivative_identity import INDICES
    from gb_backend.database.market_inspector import INDEX_SEGMENTS, calendar_rows
    from gb_backend.market_data.chart_sessions import reviewed_calendar_day

    counts=Counter()
    with identity.identity.transaction() as ids:
        role=ids.execute(text("SELECT role FROM gb_identity.users WHERE uid=:u AND active FOR SHARE"),
                         {"u":owner}).scalar_one_or_none()
        if role!="owner":
            raise ValueError("active owner required")
        with identity.workspaces._engine.connect().execution_options(isolation_level="SERIALIZABLE") as c:
            with rollback_only(c):
                c.exec_driver_sql("SET LOCAL statement_timeout='15s'")
                c.exec_driver_sql("SET LOCAL lock_timeout='3s'")
                c.exec_driver_sql("SET LOCAL idle_in_transaction_session_timeout='15s'")
                c.exec_driver_sql("SET LOCAL search_path=pg_catalog")
                if c.exec_driver_sql("SELECT current_setting('port')::int").scalar_one()!=scratch_port:
                    raise ValueError("scratch port mismatch")
                c.execute(text("SELECT set_config('gb.user_id',:u,true)"),{"u":str(owner)})
                now=c.exec_driver_sql("SELECT clock_timestamp()").scalar_one()
                pin=archive.selected_account(c,owner,account)
                if pin is None or expected_pin is not None and pin!=expected_pin:
                    raise ValueError("pinned Upstox account changed or unavailable")
                with identity.market_reader.transaction() as market:
                    market.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                    @lru_cache(maxsize=2048)
                    def calendar(segment,day):
                        return reviewed_calendar_day(calendar_rows(market,day,day),segment,day)

                    @lru_cache(maxsize=2048)
                    def universe(isin,day):
                        return market.execute(text("""SELECT u.evidence_digest
                            FROM gb_market.universe_observations u
                            JOIN gb_market.instruments i USING(instrument_id)
                            JOIN gb_market.reference_batches b ON b.digest=u.batch_digest
                            WHERE i.exchange='NSE' AND i.isin=:isin AND u.observed_day=:universe_day
                              AND u.active AND b.kind='universe' AND b.source='nse_equity_snapshot'
                              AND u.series IN ('EQ','BE','BZ')"""),
                            dict(isin=isin,universe_day=day)).scalar_one_or_none()
                    for table,row in rows:
                        if monotonic()>=deadline:
                            raise ChunkBudgetExceeded("scratch chunk budget exhausted")
                        counts["rows_checked"]+=1
                        rules.enforce_scope(row,owner,account)
                        if any(row[k] is not None and row[k]>now
                               for k in ("stored_at","attempted_at","last_success_at") if k in row):
                            raise ValueError("future archive receipt")
                        if table=="upstox_minute_batches":
                            day=row["trade_day"].isoformat()
                            idx=row["instrument"]
                            seg=INDEX_SEGMENTS[idx] if row["kind"]=="spot" else INDICES[idx]
                            reviewed=calendar(seg,day)
                            if reviewed["status"]!="open" or not reviewed["source_review"]:
                                raise ValueError("reviewed session unavailable")
                            if (row["kind"]!="spot" and day>="2026-12-07"
                                    and row["payload"]["identity"]["expiry"]==day):
                                raise ValueError("contract timing must be reviewed separately")
                            rules.minute(row,owner,account,archive,reviewed["evidence_digest"],reviewed["spans"])
                        elif table=="upstox_equity_daily":
                            evidence=universe(row["isin"],row["universe_day"])
                            rules.equity(row,owner,account,evidence)
                        names=LAYOUT[table]
                        where=" AND ".join(col+"=:"+col for col in KEYS[table])
                        retained=c.execute(text("SELECT "+",".join(names)+" FROM gb_private."+table+" WHERE "+where+
                            (" FOR UPDATE" if table=="upstox_intake_status" else "")),row).mappings().one_or_none()
                        if table=="upstox_intake_status":
                            merged=rules.merge_status(retained,row)
                            row={**row,**merged}
                            if retained is not None:
                                c.execute(text("UPDATE gb_private.upstox_intake_status SET state=:state, "
                                    "attempted_at=:attempted_at,last_success_at=:last_success_at WHERE "+where),row)
                                counts["status_merged"]+=1
                                continue
                        elif retained is not None:
                            if any(retained[k]!=row[k] for k in names if k!="stored_at"):
                                raise ValueError("immutable archive overlap conflict")
                            counts["identical"]+=1
                            continue
                        values=[("CAST(:payload AS jsonb)" if k=="payload" else ":"+k) for k in names]
                        params={**row,"payload":json.dumps(row["payload"])} if "payload" in row else row
                        c.execute(text("INSERT INTO gb_private."+table+" ("+",".join(names)+") VALUES ("+
                                       ",".join(values)+")"),params)
                        counts["would_insert"]+=1
                if not counts["rows_checked"] or monotonic()>=deadline:
                    raise ChunkBudgetExceeded("scratch chunk empty or budget exhausted")
    return counts,pin


def rehearsal(identity, rows, owner, account, scratch_port, *, chunk_rows=DEFAULT_CHUNK_ROWS,
              batch=rehearse_chunk):
    """Materialize one small typed chunk before taking locks; prove each rollback separately."""
    if not 1<=chunk_rows<=MAX_CHUNK_ROWS:
        raise ValueError("invalid replay chunk size")
    source=iter(rows)
    counts=Counter()
    pin=None
    chunks=0
    while chunk:=tuple(islice(source,chunk_rows)):
        part,observed=batch(identity,chunk,owner,account,scratch_port,pin)
        if observed is None or pin is not None and observed!=pin or part.get("rows_checked")!=len(chunk):
            raise ValueError("invalid scoped rollback receipt")
        pin=observed
        counts.update(part)
        chunks+=1
    if not chunks:
        raise ValueError("no archive rows")
    return dict(state="rehearsed_rollback",counts=dict(counts),rolled_back_chunks=chunks,
                archive_parse_complete=True,database_scope="per_chunk_serializable",
                single_database_snapshot=False,coverage_verified=False)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",type=Path,required=True)
    parser.add_argument("--inspect-only",action="store_true",help="Stream typed COPY rows without connecting to a database")
    parser.add_argument("--scratch-directory",type=Path)
    parser.add_argument("--scratch-port",type=int)
    parser.add_argument("--max-rows",type=int,default=MAX_ROWS)
    parser.add_argument("--max-sql-mib",type=int,default=MAX_SQL//1024**2)
    parser.add_argument("--decoder-seconds",type=int,default=120)
    parser.add_argument("--chunk-rows",type=int,default=DEFAULT_CHUNK_ROWS)
    parser.add_argument("--owner",type=UUID,required=True)
    parser.add_argument("--account",type=UUID,required=True)
    args=parser.parse_args(argv)
    identity=None
    try:
        if not (1<=args.max_rows<=HARD_ROWS and 1<=args.max_sql_mib<=HARD_SQL_MIB
                and 1<=args.decoder_seconds<=1800):
            raise ValueError("inspection bounds exceeded")
        with staged(args.archive,max_rows=args.max_rows,max_bytes=args.max_sql_mib*1024**2,
                    timeout=args.decoder_seconds) as rows:
            if args.inspect_only:
                if args.scratch_directory is not None or args.scratch_port is not None:
                    raise ValueError("inspection does not connect")
                counts=Counter()
                for table,row in rows:
                    if row["owner_id"]!=args.owner or row["account_id"]!=args.account:
                        raise ValueError("archive scope mismatch")
                    counts[table]+=1
                if not counts:
                    raise ValueError("no archive rows")
                report=dict(state="archive_rows_inspected",counts=dict(counts),coverage_verified=False)
            else:
                if (args.scratch_directory is None or args.scratch_port is None or
                        not 1024<=args.scratch_port<=65535 or args.scratch_port in (5432,5433)):
                    raise ValueError("isolated scratch port required")
                from gb_backend.database.pg_identity import from_vault
                identity=from_vault(args.scratch_directory,args.scratch_port)
                report=rehearsal(identity,rows,args.owner,args.account,args.scratch_port,chunk_rows=args.chunk_rows)
    except Exception as exc:
        sqlstate=getattr(getattr(exc,"orig",None),"sqlstate",None)
        reason=("chunk_budget_exhausted" if isinstance(exc,ChunkBudgetExceeded) else
                "idle_transaction_guard" if sqlstate=="25P03" else "rehearsal_unavailable")
        report=dict(state="rehearsal_failed",reason=reason,coverage_verified=False)
    finally:
        if identity is not None:
            try:
                identity.dispose()
            except Exception:
                report=dict(state="rehearsal_failed",coverage_verified=False)
    print(json.dumps(report,sort_keys=True))
    return 0 if report["state"] in ("rehearsed_rollback","archive_rows_inspected") else 1


if __name__=="__main__":
    raise SystemExit(main())
