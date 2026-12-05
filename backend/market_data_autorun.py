"""Opt-in Termux supervisor: reuse existing free-source sync and PG import.
No paid-provider requests, broker orders, migrations or credential changes.
A sweep is stored-source import evidence, not market coverage certification.
"""
import argparse
import datetime as dt
import fcntl
import json
import os
import shutil
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

import central_sync as sync

HOME = sync.HOME
RESERVE = 5 * 1024**3
PGDIR = Path.home() / "greenbull-pg/data"
STATE = "pg_auto_sweep.json"
INTERVAL = 900
FULL_INTERVAL = 7 * 86400
DAILY_INTERVAL = 86400


@contextmanager
def try_lock(path):
    with open(path, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def enough_space(home, pgdir, reserve):
    return all(shutil.disk_usage(p).free >= reserve for p in (home, pgdir))


def read_only(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=10)


def spans(path, query, cutoff):
    with closing(read_only(path)) as c:
        return c.execute(query, (cutoff,)).fetchall()


def jobs_for(kind, rows, cutoff, full=True):
    """Build deterministic, bounded annual windows; never infer missing bars."""
    if not rows:
        return []
    end_year = int(cutoff[:4])
    oldest = min(int(x[1][:4]) for x in rows)
    if kind == "daily" and not full:
        oldest = max(oldest, end_year-1)
    jobs = []
    size = 25 if kind == "daily" else 5
    for year in range(end_year, oldest-1, -1):
        first, last = f"{year}-01-01", min(f"{year}-12-31", cutoff)
        ids = sorted(i for i, lo, hi in rows if lo <= last and hi >= first)
        for pos in range(0, len(ids), size):
            jobs.append([kind, ids[pos:pos+size], first, last])
    return jobs


def build_jobs(home, cutoff, full):
    equity = home/"gb_equity.db"
    rows = spans(equity, """SELECT b.isin,min(b.day),max(b.day)
        FROM daily_bars b JOIN universe u ON u.isin=b.isin
        WHERE b.source='yahoo' AND b.day<=? GROUP BY b.isin""", cutoff)
    jobs = [["catalog", [], None, None]] + jobs_for("daily", rows, cutoff, full)
    normal = home/"gb_normalized.db"
    if normal.is_file():
        with closing(read_only(equity)) as c:
            active = {i for i, in c.execute("SELECT isin FROM universe WHERE active=1")}
        facts = spans(normal, """SELECT isin,min(period),max(period)
            FROM facts WHERE period<=? AND context='' GROUP BY isin""", cutoff)
        jobs += jobs_for("financial", [x for x in facts if x[0] in active], cutoff)
    return jobs


def advance(state, run, can_continue, save, limit):
    """Persist after each attempt; errors remain visible, not marked successful."""
    for _ in range(limit):
        if state["cursor"] >= len(state["jobs"]) or not can_continue():
            break
        pos = state["cursor"]
        job = state["jobs"][pos]
        try:
            rows = run(job)
        except Exception as exc:
            state["failures"].append({"position": pos, "error": type(exc).__name__})
            print("PG batch failed", pos, job[0], type(exc).__name__, flush=True)
        else:
            state["verified_rows"] += rows
        state["cursor"] += 1
        save(state)
    return state


def pg_step(home, pgdir, reserve, limit):
    from pg_provision import DEFAULT_DIR, credentials
    from credential_vault import LocalVault
    from pg_runtime import RuntimePool
    from pg_market import read_plan, report, apply_plan

    path = home/STATE
    # Cooperates with the owner's original bulk import command.
    with try_lock(home/".pg_bulk_import.lock") as acquired:
        if not acquired:
            print("PG sweep waiting for existing importer", flush=True)
            return
        state = load(path)
        now = int(time.time())
        cutoff = (dt.datetime.now(sync.IST).date()-dt.timedelta(days=1)).isoformat()
        if state.get("cursor", 0) >= len(state.get("jobs", [])):
            if now-state.get("finished_at", 0) < DAILY_INTERVAL:
                return
            last_full = state.get("last_full", 0)
            full = now-last_full >= FULL_INTERVAL or bool(state.get("failures"))
            state = dict(jobs=build_jobs(home, cutoff, full), cursor=0,
                         failures=[], verified_rows=0, started_at=now,
                         last_full=last_full, full=full, cutoff=cutoff)
            sync.save(path, state)
        if not enough_space(home, pgdir, reserve):
            print("PG sweep paused: low storage", flush=True)
            return
        pw = credentials(LocalVault(DEFAULT_DIR), 5433)
        pool = RuntimePool("ingest", pw["ingest"], port=5433, pool_size=1)
        def run(job):
            kind, ids, lo, hi = job
            source = home/("gb_normalized.db" if kind == "financial" else "gb_equity.db")
            p = read_plan(source, kind, ids, lo, hi)
            info = report(p)
            if kind != "catalog" and not info["observations"]:
                return 0
            result = apply_plan(pool, p, info["sha256"])
            if result["state"] not in ("imported", "already_imported"):
                raise RuntimeError("unexpected import state")
            return info["observations"]
        try:
            advance(state, run,
                    lambda: not (home/".central_sync.pause").exists()
                    and enough_space(home, pgdir, reserve),
                    lambda s: sync.save(path, s), limit)
            if state["cursor"] == len(state["jobs"]):
                state["finished_at"] = int(time.time())
                if state["full"] and not state["failures"]:
                    state["last_full"] = state["finished_at"]
                sync.save(path, state)
            print("PG sweep", state["cursor"], "/", len(state["jobs"]),
                  "verified source observations", state["verified_rows"],
                  "failed batches", len(state["failures"]), flush=True)
        finally:
            pool.dispose()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("loop", "once", "status"))
    p.add_argument("--pg-batches", type=int, default=80)
    p.add_argument("--min-free-gb", type=int, default=5)
    a = p.parse_args()
    if not 1 <= a.pg_batches <= 200 or not 5 <= a.min_free_gb <= 100:
        p.error("invalid batch or storage bound")
    HOME.mkdir(parents=True, exist_ok=True)
    reserve = a.min_free_gb * 1024**3
    if a.command == "status":
        s = load(HOME/STATE)
        print(json.dumps({**{k:v for k,v in s.items() if k not in ("jobs","failures")},
                          "planned_batches":len(s.get("jobs", [])),
                          "failed_batches":len(s.get("failures", [])),
                          "data_jobs":load(HOME/"central_sync_state.json")}, indent=2))
        return
    # Do not run alongside the existing central sync supervisor.
    with try_lock(HOME/".central_sync.lock") as acquired:
        if not acquired:
            raise SystemExit("Central sync already running")
        while True:
            try:
                if not (HOME/".central_sync.pause").exists():
                    env = dict(os.environ, GB_HOME=str(HOME))
                    env.pop("DHAN_ACCESS_TOKEN", None)
                    day = dt.datetime.now(sync.IST).date()
                    jobs = [j for j in sync.plan(HOME, env, day)
                            if j[0] not in ("manifest", "dhan", "queue")]
                    path = HOME/"central_sync_state.json"
                    sync.cycle(jobs, load(path), path,
                               lambda args, timeout: sync.guarded(args, HOME, env, reserve, timeout),
                               paused=lambda: (HOME/".central_sync.pause").exists()
                               or not enough_space(HOME, PGDIR, reserve))
                    pg_step(HOME, PGDIR, reserve, a.pg_batches)
            except Exception as exc:
                print("Supervisor cycle failed:", type(exc).__name__, flush=True)
            if a.command == "once":
                break
            time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
