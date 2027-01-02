"""Bounded VPS owner-private Upstox scheduler. Executors verify DB gaps before HTTP."""
from argparse import ArgumentParser
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import time
from uuid import UUID

BASE = Path(__file__).resolve().parent
MAX_RECEIPT = 8192
PHASE_STATES = {
    "stored", "already_present", "already_stored", "batch_finished", "cycle_finished",
    "cycle_complete", "completed", "partial", "no_eligible_gap", "no_reviewed_days",
    "no_reviewed_session", "reviewed_sessions_unavailable", "universe_unavailable",
    "account_unavailable", "account_changed", "account_missing", "account_unselected",
    "reviewed_scope_unavailable", "backlog_stale", "sweep_waiting_for_review",
    "upstox_token_expired", "upstox_token_rejected", "provider_rejected", "provider_empty",
    "provider_unavailable", "provider_identity_unavailable", "rate_limited",
    "coverage_unavailable", "calendar_unavailable", "calendar_changed", "archive_conflict",
    "low_storage", "deadline", "paused", "busy", "finished", "ingested",
    "equity_auto_unavailable", "auto_equity_unavailable", "preview",
    "cycle_bounded", "completed_bounded_cycle", "spot_gap_loader_unavailable",
    "spot_gap_fetch_incomplete", "spot_gap_repair_required", "cycle_already_running", "sweep_finished",
    "failed", "deadline_reached", "candidate_days_unavailable",
    "target_complete", "reconciliation_unavailable", "private_archive_unavailable",
    "already_running", "state_unavailable", "calendar_stale", "scheduler_unavailable",
    "runtime_configuration_unavailable", "shared_upstox_budget_unavailable",
}
COUNTS = {
    "stored", "stored_rows", "skipped", "skipped_rows", "checked", "planned",
    "attempted", "missing", "processed_symbols", "empty_symbols", "fetched",
    "eligible", "stale", "unknown", "candidate_days", "minutes_stored",
    "already_stored", "full_days", "reviewed_days", "repair_blockers",
    "backlog_checked", "backlog_eligible", "backlog_attempted", "backlog_wraps",
}


def secure_directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("unsafe scheduler state directory")
    return path


def commands(owner, vault, data, state, scheduler_home):
    common = ["--owner", str(owner), "--directory", str(vault)]
    return (
        ("spot", [sys.executable, str(BASE/"private_upstox_auto_spot.py"), *common,
                  "--port", "5433", "--lookback", "14", "--limit", "4",
                  "--backlog-first", "2024-10-01", "--state-directory", str(state/"spot"),
                  "--pg-data-directory", str(data), "--scheduler-home", str(scheduler_home)], 95),
        ("options", [sys.executable, str(BASE/"private_upstox_auto_options.py"), *common,
                     "--port", "5433", "--pg-data-directory", str(data),
                     "--state-directory", str(state/"options"), "--scheduler-home", str(scheduler_home),
                     "--lookback", "220", "--limit", "4"], 110),
        ("stock_daily", [sys.executable, str(BASE/"auto_private_upstox_equity.py"), *common,
                         "--pg-data-directory", str(data), "--state-directory", str(state/"stock-daily"),
                         "--max-runtime-seconds", "105","--limit","48"], 125),
    )


def safe_receipt(raw, returncode):
    if len(raw) > MAX_RECEIPT:
        return {"state":"phase_receipt_invalid", "exit_code":returncode}
    try:
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise ValueError("receipt is not an object")
        state = obj.get("state", obj.get("status"))
        if not isinstance(state, str) or state not in PHASE_STATES:
            state = "phase_receipt_unrecognized"
        counts = {k:v for k,v in obj.items()
                  if k in COUNTS and type(v) is int and 0 <= v <= 1_000_000}
        blockers=obj.get("repair_blockers")
        if isinstance(blockers,list) and len(blockers)<=500 and all(isinstance(x,dict) for x in blockers):
            counts["repair_blockers"]=len(blockers)
        return dict(state=state,exit_code=returncode,counts=counts)
    except (ValueError, RecursionError, UnicodeError):
        return {"state":"phase_receipt_invalid", "exit_code":returncode}


def run_one(argv, timeout):
    with tempfile.TemporaryFile() as out:
        try:
            with subprocess.Popen(argv, cwd=BASE, stdin=subprocess.DEVNULL, stdout=out,
                                  stderr=subprocess.DEVNULL, start_new_session=True) as child:
                try:
                    child.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.wait()
                    return dict(state="phase_timeout")
                out.seek(0)
                return safe_receipt(out.read(MAX_RECEIPT+1),child.returncode)
        except OSError:
            return dict(state="phase_could_not_start")


def receipt(state, phases=None):
    return dict(state=state, checked_at=datetime.now(timezone.utc).isoformat(),
                coverage_verified=False, live=False, phases=phases or {})


def save(state, report):
    fd,name=tempfile.mkstemp(prefix=".receipt-",dir=state)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out:
            json.dump(report,out,sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name,state/"last-cycle.json")
    finally:
        Path(name).unlink(missing_ok=True)


def cycle(owner, vault, data, state, scheduler_home, *, runner=run_one, clock=time.monotonic):
    state=secure_directory(state)
    path=state/"cycle.lock"
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        info=os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid()
                or info.st_mode&0o077 or info.st_nlink!=1):
            raise ValueError("unsafe cycle lock")
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return receipt("already_running")
        if not scheduler_home.is_dir() or not vault.is_dir() or not data.is_dir():
            result=receipt("runtime_configuration_unavailable")
        elif os.path.lexists(scheduler_home/".central_sync.pause"):
            result=receipt("paused")
        else:
            phases={}
            until=clock()+330
            for label,argv,cap in commands(owner,vault,data,state,scheduler_home):
                if os.path.lexists(scheduler_home/".central_sync.pause"):
                    phases[label]=dict(state="paused")
                    continue
                budget=min(cap,until-clock())
                phases[label]=runner(argv,budget) if budget>0 else dict(state="cycle_deadline")
            result=receipt("cycle_checked",phases)
        save(state,result)
        return result
    finally:
        os.close(fd)


def main(argv=None):
    p=ArgumentParser(description=__doc__)
    p.add_argument("--owner",required=True,type=UUID)
    p.add_argument("--directory",required=True,type=Path)
    p.add_argument("--pg-data-directory",required=True,type=Path)
    p.add_argument("--state-directory",required=True,type=Path)
    p.add_argument("--scheduler-home",required=True,type=Path)
    a=p.parse_args(argv)
    try:
        if not all(x.is_absolute() for x in (a.directory,a.pg_data_directory,a.state_directory,a.scheduler_home)):
            raise ValueError("absolute runtime paths required")
        result=cycle(a.owner,a.directory,a.pg_data_directory,a.state_directory,a.scheduler_home)
    except (OSError,ValueError):
        print(json.dumps(receipt("scheduler_state_unavailable"),sort_keys=True))
        return 1
    print(json.dumps(result,sort_keys=True))
    if result["state"]=="runtime_configuration_unavailable":
        return 1
    if any(x["state"] in ("phase_could_not_start","phase_receipt_invalid","phase_receipt_unrecognized","phase_timeout")
           for x in result["phases"].values()):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
