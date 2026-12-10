"""Resume bounded existing-archive imports into the canonical market database.

Opt-in local worker: no provider request, no second market database, no deletion
or compaction of source archives. Uses existing append-only canonical import
adapters, not a new ingestion implementation. Checkpoints are small private JSON.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import date,datetime,timedelta,timezone
import fcntl
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import time
import uuid
from zoneinfo import ZoneInfo

from gb_backend.database import pg_market,pg_index_minutes,reference_plans,reference_store
from gb_backend.database.financial_facts import DATASETS
from gb_backend.database import derivative_plans,derivative_store
from gb_backend.reliability.guardian import ingestion_guard

IST=ZoneInfo("Asia/Kolkata")
BASE_LANES=("catalog","daily_recent","daily_history","financial","index_minute","calendar","actions","universe")
DERIVATIVE_LANES=tuple(derivative_plans.LANE_ARCHIVE)
LANES=BASE_LANES+DERIVATIVE_LANES
MAX_CHECKPOINT=32768
MIN_FREE=1_000_000_000
DEFAULT_RESERVE=5_000_000_000
MAX_RETRY=21600
IMPORTED=("imported","already_imported")
RETRY_CURRENT=("failed","source_unavailable","paused","low_storage")
RECEIPT_STATES=(*IMPORTED,"source_empty",*RETRY_CURRENT)


def now():
    return datetime.now(timezone.utc)


def iso(v):
    return pg_market.iso_day(v)


def bounded_int(v,lo,hi):
    if type(v) is not int or not lo<=v<=hi:raise ValueError("invalid configuration integer")
    return v


def _unique_fields(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError("duplicate worker state field")
        result[key]=value
    return result


def _reject_constant(value):
    raise ValueError("non-finite worker state value")


def read_private(path,default=None):
    path=Path(path)
    try:fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    except FileNotFoundError:return default
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise PermissionError("unsafe worker state file")
        with os.fdopen(fd,"rb") as f:
            fd=-1
            raw=f.read(MAX_CHECKPOINT+1)
        if len(raw)>MAX_CHECKPOINT:raise ValueError("oversized worker state")
        result=json.loads(raw,object_pairs_hook=_unique_fields,parse_constant=_reject_constant)
        if not isinstance(result,dict):raise ValueError("invalid worker state")
        return result
    finally:
        if fd>=0:os.close(fd)


def atomic_write(path,record):
    path=Path(path)
    data=json.dumps(record,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    if len(data)>MAX_CHECKPOINT:raise ValueError("checkpoint size limit")
    if path.exists() or path.is_symlink():
        # Verify ownership/mode, do not follow or replace arbitrary shared files.
        read_private(path)
    fd,tmp=tempfile.mkstemp(prefix=".pg-archive-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        dfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


@contextmanager
def worker_lock(path,*,legacy_readable=False):
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&(0o022 if legacy_readable else 0o077) or st.st_nlink!=1:
            raise PermissionError("unsafe worker lock")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:os.close(fd)


def config(raw,today):
    if (not isinstance(raw,dict) or set(raw)!={"version","first","datasets","reserve_bytes","steps_per_cycle"}
            or type(raw["version"]) is not int or raw["version"]!=1):
        raise ValueError("invalid archive sync configuration")
    first=iso(raw["first"])
    if first>=today or first<date(1990,1,1):
        raise ValueError("invalid archive start")
    enabled=raw["datasets"]
    if not isinstance(enabled,list) or not enabled or any(x not in LANES for x in enabled) or len(enabled)!=len(set(enabled)):
        raise ValueError("invalid archive datasets")
    if any(x in enabled for x in ("daily_recent","daily_history","financial")) and "catalog" not in enabled:
        raise ValueError("catalog lane is required for equity imports")
    return dict(version=1,first=first.isoformat(),datasets=[x for x in LANES if x in enabled],
                reserve_bytes=bounded_int(raw["reserve_bytes"],MIN_FREE,1000*10**9),
                steps_per_cycle=bounded_int(raw["steps_per_cycle"],1,64))


def initial_state(settings):
    return dict(version=1,settings_digest=reference_plans.digest(settings),next_lane=0,lanes={})


def previous_settings(settings):
    """Only the explicitly supported base-to-all-derivatives extension."""
    base=[x for x in settings["datasets"] if x in BASE_LANES]
    if base and all(x in settings["datasets"] for x in DERIVATIVE_LANES):
        return dict(settings,datasets=base)
    return None


def validate_state(state,settings):
    if state is None:return initial_state(settings)
    if (not isinstance(state,dict) or set(state)!={"version","settings_digest","next_lane","lanes"}
            or type(state["version"]) is not int or state["version"]!=1):
        raise ValueError("invalid checkpoint")
    if state["settings_digest"]!=reference_plans.digest(settings):
        # The one supported configuration extension retains all old lane
        # cursors and is recoverable if the process stops after config rename.
        old_settings=previous_settings(settings)
        if (old_settings is None
                or state["settings_digest"]!=reference_plans.digest(old_settings)
                or not isinstance(state["lanes"],dict)
                or not set(state["lanes"])<=set(old_settings["datasets"])):
            raise ValueError("configuration changed; explicit checkpoint reset required")
        state=dict(state,settings_digest=reference_plans.digest(settings))
    bounded_int(state["next_lane"],0,len(settings["datasets"])-1)
    if not isinstance(state["lanes"],dict) or not set(state["lanes"])<=set(settings["datasets"]):
        raise ValueError("invalid checkpoint lanes")
    for lane,item in state["lanes"].items():
        if not isinstance(item,dict) or set(item)!={"cursor","next_at","failures","last_state"}:
            raise ValueError("invalid lane checkpoint")
        bounded_int(item["failures"],0,100)
        bounded_int(item["next_at"],0,2**63-1)
        if item["last_state"] is not None and item["last_state"] not in RECEIPT_STATES:
            raise ValueError("invalid lane checkpoint state")
        if item["cursor"] is not None and not isinstance(item["cursor"],dict):
            raise ValueError("invalid lane cursor")
    return state


def source_path(home,lane):
    names={"catalog":"gb_equity.db","daily_recent":"gb_equity.db","daily_history":"gb_equity.db",
           "financial":"gb_normalized.db","index_minute":"gb.db","calendar":"gb_gaps.db",
           "actions":"gb_actions.db","universe":"gb_equity.db"}
    if lane in DERIVATIVE_LANES:
        archive=derivative_plans.LANE_ARCHIVE[lane]
        return home/{"dhan":"gb_dhan.db","upstox_option":"gb_opt.db","upstox_future_proxy":"gb.db"}[archive]
    return home/names[lane]


def available(path):
    return path.is_file() and not path.is_symlink()


def first_cursor(lane,settings,today):
    first=iso(settings["first"])
    last=today-timedelta(days=1)
    recent=max(first,last-timedelta(days=29))
    if lane=="daily_recent" or lane in DERIVATIVE_LANES and lane.endswith("_recent"):first=recent
    elif lane=="daily_history" or lane in DERIVATIVE_LANES:last=recent-timedelta(days=1)
    elif lane=="financial":last=today
    if lane=="catalog":return {}
    if lane in ("actions","universe"):return dict(after=None)
    if first>last:return None
    result=dict(first=first.isoformat(),end=last.isoformat(),after=None)
    if lane=="index_minute":result["index"]=0
    return result


def validate_cursor(lane,cursor,settings,today):
    if lane=="catalog":
        if cursor!={}:raise ValueError("invalid catalog cursor")
        return
    if lane in ("actions","universe"):
        if set(cursor)!={"after"}:raise ValueError("invalid reference cursor")
        if lane=="actions":reference_plans.action_cursor(cursor["after"])
        else:reference_plans.universe_cursor(cursor["after"])
        return
    keys={"first","end","after"}|({"index"} if lane=="index_minute" else set())
    if set(cursor)!=keys:raise ValueError("invalid date cursor")
    first,end=iso(cursor["first"]),iso(cursor["end"])
    if not iso(settings["first"])<=first<=end<=today or (lane!="financial" and end>=today):
        raise ValueError("checkpoint dates out of bounds")
    if lane in DERIVATIVE_LANES:
        derivative_plans.cursor_value(derivative_plans.LANE_ARCHIVE[lane],cursor["after"])
    elif cursor["after"] is not None:pg_market.isin_valid(cursor["after"])
    if lane=="index_minute":bounded_int(cursor["index"],0,len(pg_index_minutes.INSTRUMENTS)-1)


def advance_window(cursor,last):
    next_day=last+timedelta(days=1)
    return dict(cursor,first=next_day.isoformat(),after=None) if next_day<=iso(cursor["end"]) else None


def page_isins(path,lane,cursor,last):
    size=5 if lane=="financial" else 25
    with reference_plans.source(path) as c:
        if lane=="financial":
            marks=",".join("?" for _ in DATASETS)
            rows=c.execute(f"""SELECT DISTINCT isin FROM facts WHERE isin>? AND period BETWEEN ? AND ?
                AND dataset IN ({marks}) AND context='' ORDER BY isin LIMIT ?""",
                (cursor["after"] or "",cursor["first"],last.isoformat(),*DATASETS,size+1)).fetchall()
        else:
            # Query only identities with stored bars in this window. Inactive
            # historical instruments are included, not just today's universe.
            rows=c.execute("""SELECT DISTINCT d.isin FROM daily_bars d JOIN universe u ON d.isin=u.isin
                WHERE d.isin>? AND d.day BETWEEN ? AND ? AND d.source='yahoo'
                ORDER BY d.isin LIMIT ?""",(cursor["after"] or "",cursor["first"],last.isoformat(),size+1)).fetchall()
    ids=[pg_market.isin_valid(r[0]) for r in rows[:size]]
    return ids,len(rows)>size


def derivative_archive_evidence(archive,plan):
    """Describe exactly what this archive page proves, independently of its window."""
    evidence=dict(provider="dhan" if archive=="dhan" else "upstox",identity_kind=None,
                  contract_mapping="unavailable",expiry=None,strike=None,lot_size=None,
                  coverage="no_observations",coverage_verified=False,observed_through=None)
    if plan is None:return evidence
    identity=plan["identity"]
    kind=identity["identity_kind"]
    future=plan["scope"].get("future_contract_evidence")
    terms=future[-1]["evidence"] if future else identity
    evidence.update(identity_kind=kind,expiry=terms.get("expiry"),
                    strike=identity["strike"],lot_size=terms.get("lot_size"),
                    contract_mapping="provider_future_evidence" if future else {
                        "rolling_relative":"rolling_relative_only",
                        "provider_security":"provider_security_only",
                        "expired_option":"archived_contract_only",
                        "continuous_future_proxy":"continuous_proxy_only",
                    }[kind])
    if plan["observations"]:
        evidence.update(coverage="observed_page_only",
                        observed_through=max(row["trade_day"] for row in plan["observations"]))
    return evidence


class ArchiveCursorStalled(ValueError):
    """A would-be derivative checkpoint does not move strictly forward."""


def validate_derivative_advance(lane,cursor,nxt,settings,today):
    if nxt is None:return
    validate_cursor(lane,nxt,settings,today)
    if nxt["end"]!=cursor["end"] or nxt["first"]<cursor["first"]:
        raise ArchiveCursorStalled("archive cursor moved outside its original window")
    if nxt["first"]>cursor["first"]:
        if nxt["after"] is not None:
            raise ArchiveCursorStalled("new archive window retains the old page key")
        return
    old,new=cursor["after"],nxt["after"]
    if new is not None:
        if old is None or new["key"]>old["key"]:return
        if (new["key"]==old["key"] and old["time"] is not None
                and (new["time"] is None or new["time"]>old["time"])):
            return
    raise ArchiveCursorStalled("archive page did not advance")


def step_plan(home,lane,cursor,settings,today):
    """Return exact immutable source plan, scope and next cursor; no mutation."""
    validate_cursor(lane,cursor,settings,today)
    path=source_path(home,lane)
    if not available(path):raise FileNotFoundError("configured archive unavailable")
    if lane=="catalog":
        plan=pg_market.read_plan(path,"catalog")
        return plan,dict(scope="active_catalog"),None
    if lane=="actions":
        plan=reference_plans.actions_plan(path,cursor["after"])
        return plan,plan["scope"],dict(after=plan["next"]) if plan["next"] else None
    if lane=="universe":
        plan=reference_plans.universe_plan(path,cursor["after"])
        return plan,plan["scope"],dict(after=plan["next"]) if plan["next"] else None
    first,end=iso(cursor["first"]),iso(cursor["end"])
    width=90 if lane=="financial" else 30 if lane in ("daily_recent","index_minute") or lane.endswith("_recent") else 366
    last=min(end,first+timedelta(days=width-1))
    scope=dict(first=first.isoformat(),last=last.isoformat())
    if lane in DERIVATIVE_LANES:
        archive=derivative_plans.LANE_ARCHIVE[lane]
        plan,next_key=derivative_plans.read_page(path,archive,scope["first"],scope["last"],cursor["after"],today=today)
        scope.update(archive=archive,after=cursor["after"],archive_evidence=derivative_archive_evidence(archive,plan))
        if plan is not None:scope["series_id"]=plan["identity"]["series_id"]
        nxt=dict(cursor,after=next_key) if next_key is not None else advance_window(cursor,last)
        return plan,scope,nxt
    if lane=="calendar":
        plan=reference_plans.calendar_plan(path,scope["first"],scope["last"],today=today)
        return plan,scope,advance_window(cursor,last)
    if lane=="index_minute":
        inst=pg_index_minutes.INSTRUMENTS[cursor["index"]]
        scope["instrument"]=inst
        # Existing canonical adapter rejects empty plans; inspect source presence
        # explicitly and never convert invalid data errors into empty success.
        lo=(first-pg_index_minutes.EPOCH).days*1440
        hi=((last-pg_index_minutes.EPOCH).days+1)*1440
        with reference_plans.source(path) as c:
            exists=c.execute("SELECT 1 FROM bars WHERE instr=? AND t>=? AND t<? LIMIT 1",(inst,lo,hi)).fetchone()
        plan=pg_index_minutes.read_plan(path,inst,scope["first"],scope["last"],today=today) if exists else None
        nxt=dict(cursor,index=cursor["index"]+1) if cursor["index"]+1<len(pg_index_minutes.INSTRUMENTS) else advance_window(dict(cursor,index=0),last)
        return plan,scope,nxt
    ids,more=page_isins(path,lane,cursor,last)
    scope["isins"]=ids
    kind="financial" if lane=="financial" else "daily"
    plan=pg_market.read_plan(path,kind,ids,scope["first"],scope["last"]) if ids else None
    nxt=dict(cursor,after=ids[-1]) if more else advance_window(cursor,last)
    return plan,scope,nxt


def dataset(lane):
    if lane in DERIVATIVE_LANES:return derivative_plans.ARCHIVE_LANE[derivative_plans.LANE_ARCHIVE[lane]]
    return "daily" if lane.startswith("daily_") else lane


def checked_result(result):
    """Only a validated success or empty-source receipt may certify a page."""
    if (not isinstance(result,dict) or result.get("state") not in RECEIPT_STATES
            or not {"state","observations","sha256"}<=set(result)):
        raise ValueError("invalid archive import receipt")
    count=bounded_int(result["observations"],0,2**63-1)
    checksum=result["sha256"]
    if checksum is not None:reference_plans.hash_text(checksum)
    if result["state"] in IMPORTED:
        if checksum is None:raise ValueError("import receipt requires digest")
    elif count:
        raise ValueError("non-successful receipt cannot certify observations")
    return result


def apply(pool,lane,plan):
    if plan is None:return dict(state="source_empty",observations=0,sha256=None)
    if lane in DERIVATIVE_LANES:
        info=derivative_plans.report(plan)
        result=derivative_store.apply_plan(pool,plan,info["sha256"])
        if (result["state"] not in ("imported","already_imported") or result["sha256"]!=info["sha256"]
                or type(result["observations"]) is not int or result["observations"]!=info["observations"]):
            raise ValueError("derivative receipt mismatch")
        # The importer can persist series/job metadata without any market bars.
        # Keep the durable digest, but never report it as observed market data.
        if not result["observations"]:return dict(result,state="source_empty")
        return result
    if lane=="index_minute":adapter=pg_index_minutes
    elif lane in ("calendar","actions","universe"):adapter=reference_plans
    else:adapter=pg_market
    info=adapter.report(plan)
    if not info["observations"] and lane!="catalog":
        return dict(state="source_empty",observations=0,sha256=info["sha256"])
    run=reference_store.apply_reference if adapter is reference_plans else adapter.apply_plan
    result=run(pool,plan,info["sha256"])
    if (not isinstance(result,dict) or result.get("state") not in IMPORTED
            or result.get("sha256")!=info["sha256"] or type(result.get("observations")) is not int
            or result["observations"]!=info["observations"]):
        raise ValueError("canonical importer receipt mismatch")
    return result


def retry_delay(failures):
    return min(MAX_RETRY,60*2**min(failures,9))


def finished_delay(lane):
    if lane in DERIVATIVE_LANES:return 900 if lane.endswith("_recent") else 86400
    return {"catalog":86400,"daily_recent":900,"daily_history":86400,
            "financial":86400,"index_minute":3600,"calendar":86400,
            "actions":3600,"universe":86400}[lane]


def restore_checkpoint(pool,settings):
    """PostgreSQL receipt is authoritative; legacy/local state is a replay hint only."""
    from sqlalchemy import text
    statement=text("""SELECT scope->'checkpoint' FROM gb_market.sync_run_receipts
            WHERE scope->>'checkpoint_settings'=:digest AND scope ? 'checkpoint'
            ORDER BY finished_at DESC,run_id DESC,sequence DESC LIMIT 1""")
    with pool.transaction() as c:
        checkpoint=c.execute(statement,{"digest":reference_plans.digest(settings)}).scalar_one_or_none()
        if checkpoint is None:
            previous=previous_settings(settings)
            if previous is not None:
                # Enabling derivatives changes the configuration digest.
                # Recover the prior durable cursor, not a possibly stale local
                # hint. Once a new-config receipt exists it always wins, even
                # if that receipt is an explicit manual reset.
                checkpoint=c.execute(statement,{"digest":reference_plans.digest(previous)}).scalar_one_or_none()
                if checkpoint is not None:
                    checkpoint=validate_state(checkpoint,previous)
    return validate_state(checkpoint,settings)


def cycle(home,pool,settings,state,path,*,clock=now,free=None,paused=None,
          plan_fn=step_plan,apply_fn=apply,receipt_fn=reference_store.write_receipt):
    """Round-robin lanes, bounded steps, cursor advanced only after receipt commit."""
    free=free or (lambda:shutil.disk_usage(home).free)
    paused=paused or (lambda:(home/".central_sync.pause").exists() or (home/".pg_archive_sync.pause").exists())
    run_id=str(uuid.uuid4())
    states=state["lanes"];names=settings["datasets"];results=[]
    for sequence in range(settings["steps_per_cycle"]):
        reason=ingestion_guard(home,settings["reserve_bytes"],free=free,paused=paused)
        if reason:
            print("Archive sync stopped:",reason,flush=True)
            break
        started=clock();epoch=int(started.timestamp());today=started.astimezone(IST).date()
        eligible=[]
        for offset in range(len(names)):
            i=(state["next_lane"]+offset)%len(names);lane=names[i]
            item=states.get(lane)
            if item and item["next_at"]>epoch:continue
            if lane in ("daily_recent","daily_history","financial"):
                # A failed/paused catalog attempt is not a registered catalog.
                # Independent calendar/derivative lanes can still make progress.
                if states.get("catalog",{}).get("last_state") not in ("imported","already_imported"):
                    continue
            eligible.append((i,lane));break
        if not eligible:break
        i,lane=eligible[0]
        old=states.get(lane,dict(cursor=None,next_at=0,failures=0,last_state=None))
        cursor=old["cursor"] if old["cursor"] is not None else first_cursor(lane,settings,today)
        scope=dict(lane=lane,cursor=cursor)
        nxt=cursor;error=None;phase="plan"
        try:
            if cursor is None:
                result=dict(state="source_empty",observations=0,sha256=None);nxt=None
            else:
                plan,details,nxt=plan_fn(home,lane,cursor,settings,today)
                scope.update(details)
                if lane in DERIVATIVE_LANES:validate_derivative_advance(lane,cursor,nxt,settings,today)
                stop=ingestion_guard(home,settings["reserve_bytes"],free=free,paused=paused)
                if stop:
                    result=dict(state=stop,observations=0,sha256=None);nxt=cursor
                else:
                    phase="apply"
                    result=checked_result(apply_fn(pool,lane,plan))
                    if result["state"] in RETRY_CURRENT:nxt=cursor
        except FileNotFoundError:
            if phase=="plan":
                result=dict(state="source_unavailable",observations=0,sha256=None);error="source_missing"
            else:
                result=dict(state="failed",observations=0,sha256=None);error="apply_input_missing"
            nxt=cursor
        except ArchiveCursorStalled:
            result=dict(state="failed",observations=0,sha256=None);error="cursor_stalled";nxt=cursor
        except TimeoutError:
            result=dict(state="failed",observations=0,sha256=None);error=phase+"_timeout";nxt=cursor
        except Exception as exc:
            result=dict(state="failed",observations=0,sha256=None);error=type(exc).__name__;nxt=cursor
        if error:scope["failure_phase"]=phase
        finished=clock()
        receipt=dict(run_id=run_id,sequence=sequence,dataset=dataset(lane),scope=scope,
                     state=result["state"],observations=result["observations"],source_digest=result["sha256"],
                     error_code=error,started_at=started.isoformat(),finished_at=max(started,finished).isoformat())
        failed=result["state"] in ("failed","source_unavailable")
        stopped=result["state"] in ("paused","low_storage")
        failures=min(100,old["failures"]+1) if failed else old["failures"] if stopped else 0
        due=int(finished.timestamp())+(retry_delay(failures) if failed else 60 if stopped else finished_delay(lane) if nxt is None else 0)
        candidate=dict(state,lanes={**states,lane:dict(cursor=nxt,next_at=due,failures=failures,last_state=result["state"])},next_lane=(i+1)%len(names))
        receipt["scope"].update(checkpoint_settings=state["settings_digest"],checkpoint=candidate)
        # Commit the exact next cursor in PostgreSQL before updating the local hint.
        receipt_fn(pool,receipt)
        state.update(candidate);states=state["lanes"]
        atomic_write(path,state)
        results.append(receipt)
        if stopped:break
    return results


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=("sync","status","init","reset-checkpoint","enable-derivatives"))
    p.add_argument("--home",type=Path,default=Path(os.environ.get("GB_HOME",str(Path.home()/"greenbull-data"))))
    p.add_argument("--directory",type=Path,default=os.environ.get("GB_RUNTIME_DIR") or None)
    p.add_argument("--port",type=int,default=os.environ.get("GB_PG_PORT") or 5433)
    p.add_argument("--pg-data-dir",type=Path,default=Path(os.environ.get("GB_PG_DATA",str(Path.home()/"greenbull-pg/data"))))
    p.add_argument("--first")
    p.add_argument("--include-derivatives",action="store_true",help="explicitly enable large derivative archive lanes on init")
    p.add_argument("--confirm-local",action="store_true")
    a=p.parse_args(argv)
    if not 1<=a.port<=65535:p.error("PostgreSQL port must be between 1 and 65535")
    home=a.home.expanduser()
    config_path=home/".pg_archive_sync.enabled";path=home/"pg_archive_checkpoint.json"
    pool=None
    try:
        today=datetime.now(IST).date()
        if a.command=="init":
            if not a.confirm_local or not a.first:raise ValueError("explicit first date and local confirmation required")
            home.mkdir(parents=True,exist_ok=True)
            if config_path.exists() or config_path.is_symlink():raise ValueError("existing configuration preserved")
            settings=config(dict(version=1,first=a.first,datasets=list(LANES if a.include_derivatives else BASE_LANES),reserve_bytes=DEFAULT_RESERVE,steps_per_cycle=16),today)
            atomic_write(config_path,settings)
            print(json.dumps(dict(state="configured",settings=settings),sort_keys=True));return 0
        settings=config(read_private(config_path),today)
        if a.command=="status":
            print(json.dumps(dict(settings=settings,checkpoint=validate_state(read_private(path),settings),
                                  checkpoint_authority="local_hint_only",
                                  paused=(home/".pg_archive_sync.pause").exists() or (home/".central_sync.pause").exists()),sort_keys=True))
            return 0
        with worker_lock(home/".pg_archive_sync.lock"):
            if a.command=="enable-derivatives":
                if not a.confirm_local:raise ValueError("explicit derivative archive opt-in required")
                # Validate old settings and checkpoint before extending. A crash
                # between these writes is handled by validate_state above.
                current=config(read_private(config_path),today)
                state=validate_state(read_private(path),current)
                updated=config(dict(current,datasets=list(dict.fromkeys(current["datasets"]+list(DERIVATIVE_LANES)))),today)
                state["settings_digest"]=reference_plans.digest(updated)
                atomic_write(config_path,updated)
                atomic_write(path,state)
                print(json.dumps(dict(state="derivatives_enabled",settings=updated,live=False),sort_keys=True))
                return 0
            from pg_provision import DEFAULT_DIR,credentials
            from credential_vault import LocalVault
            from pg_runtime import RuntimePool
            pw=credentials(LocalVault((a.directory or DEFAULT_DIR).expanduser()),a.port)
            pool=RuntimePool("ingest",pw["ingest"],port=a.port,pool_size=1)
            if a.command=="reset-checkpoint":
                if not a.confirm_local:raise ValueError("explicit checkpoint reset required")
                state=initial_state(settings);stamp=now().isoformat()
                reference_store.write_receipt(pool,dict(run_id=str(uuid.uuid4()),sequence=0,dataset=dataset(settings["datasets"][0]),
                    scope=dict(kind="manual_checkpoint_reset",checkpoint_settings=state["settings_digest"],checkpoint=state),
                    state="paused",observations=0,source_digest=None,error_code="manual_reset",started_at=stamp,finished_at=stamp))
                atomic_write(path,state)
                print("Checkpoint reset; historical observations unchanged");return 0
            state=restore_checkpoint(pool,settings)
            # The prior supervisor branch correctly guarded both source and
            # database volumes. Integrate that protection here instead of
            # creating a second scheduler. Existing bulk-import lock is shared.
            def free():
                return min(shutil.disk_usage(home).free,shutil.disk_usage(a.pg_data_dir.expanduser()).free)
            with worker_lock(home/".pg_bulk_import.lock",legacy_readable=True):
                # The bundled calendar is official, bounded data, not a second scheduler.
                # Use the existing bulk lock and shared pause/storage decision.
                if "calendar" in settings["datasets"] and not ingestion_guard(home,settings["reserve_bytes"],free=free):
                    from reference_ingest import load_official_calendar,read_file
                    def check_calendar():
                        reason=ingestion_guard(home,settings["reserve_bytes"],free=free)
                        if reason:raise InterruptedError(reason)
                    try:
                        load_official_calendar(pool,read_file(Path(__file__).resolve().parent/"reference_data/nse_reviewed_sessions.csv"),today=today,check=check_calendar)
                    except InterruptedError:
                        # The normal cycle below records its guard decision without advancing the cursor.
                        if not ingestion_guard(home,settings["reserve_bytes"],free=free):raise
                receipts=cycle(home,pool,settings,state,path,free=free)
            counts=Counter(r["state"] for r in receipts)
            print(json.dumps(dict(state="bounded_cycle",steps=len(receipts),counts=dict(counts),
                                  coverage_verified=False,live=False),sort_keys=True))
            return 1 if counts.get("failed") or counts.get("source_unavailable") else 0
    except Exception as exc:
        print("ARCHIVE SYNC FAILED:",type(exc).__name__,file=sys.stderr)
        return 1
    finally:
        if pool:pool.dispose()


if __name__=="__main__":raise SystemExit(main())
