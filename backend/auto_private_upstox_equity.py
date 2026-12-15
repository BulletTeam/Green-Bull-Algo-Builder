"""One-shot owner-private NSE daily gap acquisition for a VPS timer."""
import argparse
from datetime import date, datetime, timedelta
from functools import partial
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import time
from uuid import UUID

from sqlalchemy import text
from gb_backend.database.derivative_plans import IST
from gb_backend.database.market_inspector import calendar_rows
from gb_backend.market_data.chart_sessions import reviewed_calendar_day

MIN_LIMIT=1
DEFAULT_LIMIT=48
MAX_LIMIT=80
LOCK="upstox-nse-daily.lock"
CURSOR="upstox-nse-daily.json"


def protected(path):
    flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
    fd=os.open(path,flags)
    meta=os.fstat(fd)
    if meta.st_uid!=os.getuid() or meta.st_mode&0o077:
        os.close(fd)
        raise ValueError("private state directory required")
    return fd


def read_progress(fd, owner, account):
    try:
        handle=os.open(CURSOR,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
    except FileNotFoundError:
        return None
    with os.fdopen(handle,"rb") as f:
        meta=os.fstat(f.fileno())
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid!=os.getuid() or meta.st_mode&0o077
                or meta.st_nlink!=1 or meta.st_size>1024):
            raise ValueError("unsafe intake receipt")
        value=json.loads(f.read(1025))
    fields={"owner","account","day","universe_day","after"}
    if (not isinstance(value,dict) or not fields <= set(value)
            or set(value)-fields-{"finished","retried"}):
        raise ValueError("malformed intake receipt")
    after=value["after"]
    if not isinstance(after,str) or not re.fullmatch(r"(?:|IN[A-Z0-9]{9}[0-9])",after):
        raise ValueError("malformed intake cursor")
    if (value["owner"],value["account"])!=(str(owner),str(account)):
        return None
    finished=value.get("finished",False)
    retried=value.get("retried",False)
    if type(finished) is not bool or type(retried) is not bool:
        raise ValueError("malformed completion marker")
    return dict(day=date.fromisoformat(value["day"]),universe_day=date.fromisoformat(value["universe_day"]),
                after=after,finished=finished,retried=retried)


def read_cursor(fd, owner, account, day, universe_day):
    value=read_progress(fd,owner,account)
    return value["after"] if value and (value["day"],value["universe_day"])==(day,universe_day) else ""


def store_cursor(fd, owner, account, day, universe_day, after, *, finished=False,retried=False):
    local=f"/proc/self/fd/{fd}"
    out,name=tempfile.mkstemp(prefix=".upx-cursor-",dir=local)
    try:
        with os.fdopen(out,"w") as f:
            json.dump(dict(owner=str(owner),account=str(account),day=day.isoformat(),universe_day=universe_day.isoformat(),after=after,finished=finished),f)
            f.flush();os.fsync(f.fileno())
        os.replace(os.path.basename(name),CURSOR,src_dir_fd=fd,dst_dir_fd=fd)
        os.fsync(fd)
    finally:
        try:os.unlink(os.path.basename(name),dir_fd=fd)
        except FileNotFoundError:pass


def calendar_state(reader,day):
    with reader.transaction() as conn:
        row=reviewed_calendar_day(calendar_rows(conn,day.isoformat(),day.isoformat()),"NSE_EQ",day.isoformat())
    if row["source_review"] and row["status"] in ("open","closed"):
        return row["status"],row["evidence_digest"]
    return "unknown",None


def witness(reader,day):
    state,digest=calendar_state(reader,day)
    return digest if state=="open" else None


def scope(reader,today,explicit):
    if explicit is not None and not today-timedelta(days=7)<=explicit<today:
        raise ValueError("day is outside current completed window")
    days=[explicit] if explicit is not None else [today-timedelta(days=i) for i in range(1,8)]
    for day in days:
        digest=witness(reader,day)
        if digest:
            break
    else:
        return None
    with reader.transaction() as conn:
        catalog=conn.execute(text("""SELECT MAX(u.observed_day)
            FROM gb_market.universe_observations u
            JOIN gb_market.reference_batches b ON b.digest=u.batch_digest
            JOIN gb_market.instruments i USING(instrument_id)
            WHERE u.observed_day BETWEEN :first AND :last AND u.active AND u.series IN ('EQ','BE','BZ')
              AND b.kind='universe' AND b.source='nse_equity_snapshot' AND i.exchange='NSE'
        """),dict(first=today-timedelta(days=7),last=today)).scalar_one()
    return (day,catalog,digest) if catalog else None


def choose_day(today, explicit, progress, reviewed):
    """Finish the active day before walking newer reviewed days oldest first."""
    floor=today-timedelta(days=7)
    if progress and not progress["finished"]:
        day=progress["day"]
        if not floor<=day<today or progress["universe_day"]<floor:
            return None,"backlog_stale"
        if explicit is not None and explicit!=day:
            return None,"unfinished_prior_day"
        return (day,"selected") if reviewed(day)=="open" else (None,"reviewed_scope_unavailable")
    if explicit is not None:
        if not floor<=explicit<today:
            raise ValueError("day is outside current completed window")
        if progress and explicit<=progress["day"]:
            return None,"reviewed_queue_idle"
        return (explicit,"selected") if reviewed(explicit)=="open" else (None,"reviewed_scope_unavailable")
    if progress:
        offset=(today-progress["day"]).days
        if offset>8 or offset<1:
            return None,"backlog_stale"
        days=(progress["day"]+timedelta(days=i) for i in range(1,offset))
    else:
        days=(today-timedelta(days=i) for i in range(1,8))
    for day in days:
        state=reviewed(day)
        if state=="open":
            return day,"selected"
        if progress and state!="closed":
            return None,"reviewed_scope_unavailable"
    return None,"reviewed_queue_idle" if progress else "reviewed_scope_unavailable"


def selected_id(identity,owner):
    with identity.identity.transaction() as conn:
        if conn.execute(text("SELECT role FROM gb_identity.users WHERE uid=:u AND active"),
                        {"u":owner}).scalar_one_or_none()!="owner":
            return None
    with identity.workspaces.workspace(owner) as conn:
        return conn.execute(text("""SELECT a.account_id
            FROM gb_private.routing_preferences r JOIN gb_private.broker_accounts a
              ON (a.owner_id,a.account_id)=(r.owner_id,r.data_account_id)
            JOIN gb_private.broker_credentials v ON (v.owner_id,v.account_id)=(a.owner_id,a.account_id)
            WHERE r.owner_id=:u AND r.data_mode='own' AND a.provider='upstox'"""),{"u":owner}).scalar_one_or_none()


def decision(after, receipt, *, retried=False):
    """Persist an acknowledged cursor only; an outage must not skip failed work."""
    if receipt["state"]=="deferred_retry":
        return "", "sweep_finished_deferred" if retried else "deferred_retry"
    if receipt["state"]=="sweep_finished":
        return "", "sweep_finished"
    current=receipt.get("resume_after")
    if (isinstance(current,str) and re.fullmatch(r"IN[A-Z0-9]{9}[0-9]",current)
            and current>after):
        return current, receipt["state"]
    return after, receipt["state"]


def main(argv=None):
    from gb_backend.database.pg_identity import from_vault
    from gb_backend.database.pg_provision import DEFAULT_DIR
    from private_upstox_equity import acquire
    from private_upstox_equity_store import publish

    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--owner",type=UUID,required=True)
    p.add_argument("--state-directory",type=Path,required=True)
    p.add_argument("--pg-data-directory",type=Path,required=True)
    p.add_argument("--directory",type=Path,default=DEFAULT_DIR)
    p.add_argument("--day",type=date.fromisoformat)
    p.add_argument("--limit",type=int,default=DEFAULT_LIMIT)
    p.add_argument("--max-runtime-seconds",type=int,default=120)
    args=p.parse_args(argv)
    fd=lock=None;identity=None
    report=dict(state="private_archive_unavailable",coverage_verified=False)
    try:
        fd=protected(args.state_directory)
        lock=os.open(LOCK,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600,dir_fd=fd)
        meta=os.fstat(lock)
        if not stat.S_ISREG(meta.st_mode) or meta.st_uid!=os.getuid() or meta.st_mode&0o077 or meta.st_nlink!=1:
            raise ValueError("unsafe intake lock")
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps(dict(state="cycle_already_running",coverage_verified=False)))
            return 0
        if not MIN_LIMIT<=args.limit<=MAX_LIMIT:
            raise ValueError("invalid one-shot symbol limit")
        if not 30<=args.max_runtime_seconds<=600:
            raise ValueError("invalid one-shot budget")
        deadline=time.monotonic()+args.max_runtime_seconds
        identity=from_vault(args.directory,5433)
        today=datetime.now(IST).date()
        account=selected_id(identity,args.owner)
        progress=read_progress(fd,args.owner,account) if account is not None else None
        day,state=choose_day(today,args.day,progress,lambda d:calendar_state(identity.market_reader,d)[0]) if account else (
            None,"account_unavailable")
        if day is None:
            report["state"]=state
        elif progress and not progress["finished"]:
            catalog,after=progress["universe_day"],progress["after"]
            digest=witness(identity.market_reader,day)
            if not digest:
                raise ValueError("review changed")
        else:
            selected=scope(identity.market_reader,today,day)
            if selected is None:
                report["state"]="reviewed_scope_unavailable"
                day=None
            else:
                day,catalog,digest=selected
                after=""
                store_cursor(fd,args.owner,account,day,catalog,after)
        if day is not None:
            def guard():
                if time.monotonic()>=deadline:
                    return "cycle_budget_exhausted"
                if not (args.pg_data_directory/"PG_VERSION").is_file():
                    return "storage_unavailable"
                return None if shutil.disk_usage(args.pg_data_directory).free>=5_000_000_000 else "low_storage"
            def validated_publish(*values):
                if witness(identity.market_reader,day)!=digest:
                    return "calendar_changed"
                return partial(publish,guard=guard)(*values)
            result=acquire(identity,args.owner,day,day,catalog,validated_publish,after=after,
                           limit=args.limit,today=today,missing_only=True,storage_guard=guard,pinned_account=account)
            retried=bool(progress and not progress["finished"] and progress.get("retried"))
            next_,state=decision(after,result,retried=retried)
            finished=state in ("sweep_finished","sweep_finished_deferred")
            if next_!=after or finished or state=="deferred_retry":
                store_cursor(fd,args.owner,account,day,catalog,next_,finished=finished,
                             retried=retried or state=="deferred_retry")
            report=dict(state=state,trade_day=day.isoformat(),universe_day=catalog.isoformat(),
                        processed_symbols=result.get("processed_symbols",0),empty_symbols=result.get("empty_symbols",0),
                        stored_rows=result.get("stored_rows",0),checked=result.get("checked",0),
                        missing=result.get("missing",0),skipped=result.get("skipped",0),
                        planned=result.get("planned",0),
                        deferred=result.get("missing",0) if state in ("deferred_retry","sweep_finished_deferred") else 0,
                        coverage_verified=False)
    except Exception:
        report=dict(state="private_archive_unavailable",coverage_verified=False)
    finally:
        if identity is not None:
            try:identity.dispose()
            except Exception:report=dict(state="private_archive_unavailable",coverage_verified=False)
        if lock is not None:os.close(lock)
        if fd is not None:os.close(fd)
    print(json.dumps(report,sort_keys=True))
    return 0 if report["state"] in ("batch_finished","sweep_finished","reviewed_queue_idle","deferred_retry","sweep_finished_deferred") else 1


if __name__=="__main__":
    raise SystemExit(main())
