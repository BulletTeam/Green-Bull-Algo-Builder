"""Rehearse owner-private Upstox data on explicit scratch PostgreSQL. Always rolls back."""
import argparse
from collections import Counter
from datetime import date, datetime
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


def parse(lines, tables):
    headers={f"COPY gb_private.{table} ({', '.join(LAYOUT[table])}) FROM stdin;":table for table in tables}
    seen=set(); keys=set(); active=None; size=0; count=0
    for raw in lines:
        size+=len(raw)
        if size>MAX_SQL or len(raw)>512*1024 or not raw.endswith(b"\n"):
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
        if len(columns)!=len(fields) or count>=MAX_ROWS:
            raise ValueError("invalid archive row count or width")
        row={c:typed(c,copy_text(f)) for c,f in zip(columns,fields)}
        pk=(active,*(row[k] for k in KEYS[active]))
        if pk in keys:
            raise ValueError("duplicate archive primary key")
        keys.add(pk); count+=1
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


def staged(path):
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
            with_rows=list(parse(output(fd,["--data-only","--no-owner","--no-privileges"],timeout=120,limit=MAX_SQL),tables))
            after=os.fstat(fd)
            if (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                raise ValueError("archive changed")
            return with_rows
        finally:
            os.close(fd)
    finally:
        os.close(directory)


def rehearsal(identity, rows, owner, account, scratch_port):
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
            tx=c.begin()
            try:
                c.exec_driver_sql("SET LOCAL statement_timeout='15s'")
                c.exec_driver_sql("SET LOCAL lock_timeout='3s'")
                c.exec_driver_sql("SET LOCAL search_path=pg_catalog")
                if c.exec_driver_sql("SELECT current_setting('port')::int").scalar_one()!=scratch_port:
                    raise ValueError("scratch port mismatch")
                c.execute(text("SELECT set_config('gb.user_id',:u,true)"),{"u":str(owner)})
                now=c.exec_driver_sql("SELECT clock_timestamp()").scalar_one()
                if archive.selected_account(c,owner,account) is None:
                    raise ValueError("pinned Upstox account unavailable")
                with identity.market_reader.transaction() as market:
                    for table,row in rows:
                        rules.enforce_scope(row,owner,account)
                        if any(row[k] is not None and row[k]>now
                               for k in ("stored_at","attempted_at","last_success_at") if k in row):
                            raise ValueError("future archive receipt")
                        if table=="upstox_minute_batches":
                            day=row["trade_day"].isoformat()
                            idx=row["instrument"]
                            seg=INDEX_SEGMENTS[idx] if row["kind"]=="spot" else INDICES[idx]
                            reviewed=reviewed_calendar_day(calendar_rows(market,day,day),seg,day)
                            if reviewed["status"]!="open" or not reviewed["source_review"]:
                                raise ValueError("reviewed session unavailable")
                            if (row["kind"]!="spot" and day>="2026-12-07"
                                    and row["payload"]["identity"]["expiry"]==day):
                                raise ValueError("contract timing must be reviewed separately")
                            rules.minute(row,owner,account,archive,reviewed["evidence_digest"],reviewed["spans"])
                        elif table=="upstox_equity_daily":
                            evidence=market.execute(text("""SELECT u.evidence_digest
                                FROM gb_market.universe_observations u
                                JOIN gb_market.instruments i USING(instrument_id)
                                JOIN gb_market.reference_batches b ON b.digest=u.batch_digest
                                WHERE i.exchange='NSE' AND i.isin=:isin AND u.observed_day=:universe_day
                                  AND u.active AND b.kind='universe' AND b.source='nse_equity_snapshot'
                                  AND u.series IN ('EQ','BE','BZ')"""),row).scalar_one_or_none()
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
            finally:
                tx.rollback()
    return dict(state="rehearsed_rollback",counts=dict(counts),coverage_verified=False)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",type=Path,required=True)
    parser.add_argument("--scratch-directory",type=Path,required=True)
    parser.add_argument("--scratch-port",type=int,required=True)
    parser.add_argument("--owner",type=UUID,required=True)
    parser.add_argument("--account",type=UUID,required=True)
    args=parser.parse_args(argv)
    identity=None
    try:
        if not 1024<=args.scratch_port<=65535 or args.scratch_port in (5432,5433):
            raise ValueError("isolated scratch port required")
        from gb_backend.database.pg_identity import from_vault
        rows=staged(args.archive)
        if not rows:
            raise ValueError("no archive rows")
        identity=from_vault(args.scratch_directory,args.scratch_port)
        report=rehearsal(identity,rows,args.owner,args.account,args.scratch_port)
    except Exception:
        report=dict(state="rehearsal_failed",coverage_verified=False)
    finally:
        if identity is not None:
            try:
                identity.dispose()
            except Exception:
                report=dict(state="rehearsal_failed",coverage_verified=False)
    print(json.dumps(report,sort_keys=True))
    return 0 if report["state"]=="rehearsed_rollback" else 1


if __name__=="__main__":
    raise SystemExit(main())
