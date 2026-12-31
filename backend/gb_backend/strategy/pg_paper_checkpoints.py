"""PostgreSQL implementation of the existing Builder checkpoint contract.
Trusted server-owned store only; immutable route and paper execution scope.
No broker orders; recovery is version-fenced and uses the original route.
"""
import copy
import json
from datetime import datetime,date,timezone
from hashlib import sha256
from math import isfinite
from threading import Lock
from uuid import UUID
from sqlalchemy import text
from desk_auth import Denied

MAX_CHECKPOINT_BYTES=8*1024*1024
RECOVERY_SECONDS=180
MAX_ACTIVE_PAPER_RUNS=4

def q(c,s,/,**p):return c.execute(text(s),p)

def read_run(c,owner,run_id):
    row=q(c,"""SELECT snapshot,status,version,stop_requested FROM gb_private.strategy_runs
        WHERE owner_id=:u AND run_id=:r""",u=owner,r=run_id).mappings().first()
    if row is None:raise Denied("not_found")
    snapshot={k:v for k,v in row["snapshot"].items() if not k.startswith("_")}
    # A durable checkpoint is not a worker heartbeat. Do not advertise an
    # orphaned running record as a confirmed active process.
    return {"snapshot":snapshot,"checkpoint_status":row["status"],"version":row["version"],
            "stop_requested":row["stop_requested"],"worker_liveness":"not_checked",
            "live_orders_enabled":False}

IST_SHIFT_MS=19800000

def paper_run_capacity(c,owner):
    active=q(c,"""SELECT count(*) FROM gb_private.strategy_runs
        WHERE owner_id=:u AND execution_mode='paper' AND status='running'""",u=owner).scalar_one()
    return dict(active=active,limit=MAX_ACTIVE_PAPER_RUNS,
                available=max(0,MAX_ACTIVE_PAPER_RUNS-active))


def allocate_paper_slot(c,owner):
    """Serialize allocation across server processes; unique index is the fence."""
    q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="paper-slot:"+str(owner))
    slot=q(c,"""SELECT n FROM generate_series(1,:cap) n
        WHERE NOT EXISTS (SELECT 1 FROM gb_private.strategy_runs r
          WHERE r.owner_id=:u AND r.execution_mode='paper' AND r.status='running' AND r.paper_slot=n)
        ORDER BY n LIMIT 1""",u=owner,cap=MAX_ACTIVE_PAPER_RUNS).scalar()
    if slot is None:raise Denied("paper_run_limit_reached")
    return slot


def list_runs(c,owner):
    rows=q(c,"""SELECT run_id,strategy_id,instrument,execution_mode,status,version,updated_at,stop_requested,
                  execution_mode='paper' AND status='running' AND updated_at<=clock_timestamp()-make_interval(secs=>:ttl) AS recovery_candidate,
                  snapshot->>'name' AS name,
                  CASE WHEN execution_mode='paper' AND status='running' AND updated_at<=clock_timestamp()-make_interval(secs=>:ttl)
                    THEN jsonb_build_object('settings',snapshot->'settings','paper_model_revision',snapshot->'paper_model_revision')
                    ELSE NULL END AS recovery_model_snapshot FROM gb_private.strategy_runs WHERE owner_id=:u
                  ORDER BY (status='running') DESC,updated_at DESC,run_id LIMIT 101""",u=owner,ttl=RECOVERY_SECONDS).mappings().all()
    items=[]
    for r in rows[:100]:
        item={"run_id":str(r["run_id"]),"strategy_id":str(r["strategy_id"]),
            "instrument":r["instrument"],"execution_mode":r["execution_mode"],"status":r["status"],
            "version":r["version"],"name":r["name"],"updated_at":r["updated_at"].isoformat(),
            "stop_requested":r["stop_requested"],"recovery_candidate":r["recovery_candidate"]}
        if r["recovery_candidate"]:
            from .setup_scan import engine_module
            if not engine_module().paper_model_revision_matches(r["recovery_model_snapshot"]):
                item["recovery_blocker"]="paper_model_revision_incompatible"
        items.append(item)
    return {"items":items,"truncated":len(rows)>100,"paper_capacity":paper_run_capacity(c,owner),"live_orders_enabled":False}


def next_expired_paper_run(c,owner,session_day,after=None):
    """One expired same-session Paper checkpoint; round-robin cursor wraps."""
    if (not isinstance(owner,UUID) or type(session_day) is not date
            or (after is not None and not isinstance(after,UUID))):
        raise ValueError("invalid recovery scope")
    day=str((session_day-date(1970,1,1)).days)
    row=q(c,"""SELECT run_id,version FROM gb_private.strategy_runs
          WHERE owner_id=:u AND execution_mode='paper' AND status='running'
          AND NOT stop_requested AND snapshot->>'feed_day'=:day
          AND updated_at<=clock_timestamp()-make_interval(secs=>:ttl)
          ORDER BY CASE WHEN CAST(:after AS uuid) IS NULL OR run_id>CAST(:after AS uuid)
                        THEN 0 ELSE 1 END,run_id LIMIT 1""",
          u=owner,day=day,ttl=RECOVERY_SECONDS,after=after).mappings().first()
    return None if row is None else dict(row)


def shutdown_bound_paper_workers(auth,*,timeout=5):
    """Bound the drain without erasing another service's checkpoint or lease."""
    import sys
    from time import monotonic
    if type(timeout) not in (int,float) or not 0<=timeout<=60:
        raise ValueError("invalid paper shutdown timeout")
    engine=sys.modules.get("algo_builder")
    if engine is None:
        return dict(state="not_running",pending_workers=0,live_orders_enabled=False)
    threads=[]
    with engine.PAPER_CONTROL:
        for slot in list(engine.REPLAY_SLOTS.values()):
            sess=slot.get("sess") or {}
            thread=slot.get("thread")
            if (thread is not None and thread.is_alive()
                    and getattr(sess.get("_checkpoint_store"),"auth",None) is auth):
                slot.update(shutdown=True,stop=True)
                sess["_wake"].set()
                threads.append(thread)
    limit=monotonic()+timeout
    for thread in threads:
        thread.join(max(0,limit-monotonic()))
    remaining=sum(t.is_alive() for t in threads)
    return dict(state="shutdown_pending" if remaining else "stopped",pending_workers=remaining,
                live_orders_enabled=False)


def recovery_candidate(c,owner,run_id,version,*,allow_owner_interrupt=False):
    """Read the private candidate; only a later versioned CAS can claim it."""
    if type(version) is not int or not 1<=version<9223372036854775807 or type(allow_owner_interrupt) is not bool:
        raise ValueError("invalid checkpoint version or recovery scope")
    row=q(c,"""SELECT snapshot,route_binding,instrument,strategy_id,strategy_revision,dataset_digest,
               execution_mode,status,stop_requested,version,
               updated_at<=clock_timestamp()-make_interval(secs=>:ttl) AS expired
               FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r""",
          u=owner,r=run_id,ttl=RECOVERY_SECONDS).mappings().first()
    if row is None:raise Denied("not_found")
    if row["version"]!=version or row["status"]!="running" or not row["expired"]:
        raise Denied("recovery_not_available")
    if row["execution_mode"]!="paper" or (row["stop_requested"] and not allow_owner_interrupt):
        raise Denied("recovery_not_available")
    if not allow_owner_interrupt:
        # One canonical Builder predicate before any credential/feed binding
        # or version claim. Explicit owner interruption remains available.
        from .setup_scan import engine_module
        if not engine_module().paper_model_revision_matches(row["snapshot"]):
            raise Denied("paper_model_revision_incompatible")
    return dict(row)

def interrupt_expired(c,owner,run_id,version):
    """Release an orphan only by explicit owner action; preserve all model evidence."""
    row=recovery_candidate(c,owner,run_id,version,allow_owner_interrupt=True)
    s=copy.deepcopy(row["snapshot"])
    s.update(status="interrupted",msg="Expired worker checkpoint retained for review",
             recovery_disposition="owner_interrupted_expired")
    v=q(c,"""UPDATE gb_private.strategy_runs SET snapshot=CAST(:p AS jsonb),
          status='interrupted',version=version+1,updated_at=clock_timestamp()
          WHERE owner_id=:u AND run_id=:r AND status='running' AND version=:v
          AND updated_at<=clock_timestamp()-make_interval(secs=>:ttl) RETURNING version""",
          p=json.dumps(s,allow_nan=False),u=owner,r=run_id,v=version,ttl=RECOVERY_SECONDS).scalar()
    if v is None:raise Denied("recovery_not_available")
    return {"run_id":str(run_id),"checkpoint_status":"interrupted","version":v,
            "live_orders_enabled":False}

def request_stop(c,owner,run_id,*,paper_only=False):
    """Persist an owner-scoped request, optionally refusing every non-Paper run."""
    if type(paper_only) is not bool:
        raise ValueError("invalid checkpoint scope")
    row=q(c,"""SELECT status,stop_requested,snapshot->'stop_observed' AS stop_observed FROM gb_private.strategy_runs
               WHERE owner_id=:u AND run_id=:r AND (NOT :paper_only OR execution_mode='paper')
               FOR UPDATE""",u=owner,r=run_id,paper_only=paper_only).mappings().first()
    if row is None:raise Denied("not_found")
    requested=row["stop_requested"]
    if row["status"]=="running" and not requested:
        q(c,"""UPDATE gb_private.strategy_runs SET stop_requested=true
               WHERE owner_id=:u AND run_id=:r""",u=owner,r=run_id)
        requested=True
    return {"run_id":str(run_id),"checkpoint_status":row["status"],"stop_requested":requested,
            "worker_acknowledged":requested and row["stop_observed"] is True and row["status"] in ("stopped","interrupted"),
            "live_orders_enabled":False}

def builder_signal_projection(receipt,row,run_id,bars):
    """Project only scope-bound Builder observations, never Paper model fills."""
    base=dict(state="unavailable",source="builder_closed_bar_review",events=[],execution_eligible=False)
    snapshot=row["snapshot"]
    obs=receipt if isinstance(receipt,dict) else {}
    binding=snapshot.get("feed_binding")
    chart=snapshot.get("chart_spot")
    if (not isinstance(binding,dict) or binding.get("authority")!="postgresql"
            or binding.get("provider")!="groww" or binding.get("route")!=row["route_binding"]
            or binding.get("instrument")!=row["instrument"] or not isinstance(chart,dict)
            or obs.get("run_id")!=str(run_id) or obs.get("strategy_revision")!=row.get("strategy_revision")
            or obs.get("binding")!=binding or obs.get("chart_spot")!=chart
            or obs.get("observed_minute")!=snapshot.get("now") or not bars):
        return base
    events=obs.get("events")
    if not isinstance(events,list) or len(events)>128:return base
    times={b["start_ms"] for b in bars}
    found={}
    for observation in events:
        if (not isinstance(observation,list) or len(observation)!=4
                or any(type(x) is not int for x in observation)):
            return base
        case,start,end,tf=observation
        if (not 0<=case<32 or not 1<=tf<=375 or end-start!=tf or end>obs["observed_minute"]
                or start//1440!=obs["observed_minute"]//1440 or not 555<=start%1440<930
                or (start%1440-555)%tf or end%1440>930):
            return base
        t=start*60000-IST_SHIFT_MS
        if not all(t+i*60000 in times for i in range(tf)):
            continue
        found[(t,case)]=dict(kind="entry_rule",case_index=case,time_ms=t,
                             bar_close_ms=end*60000-IST_SHIFT_MS,interval_seconds=tf*60)
    return dict(base,state="observed",events=[found[k] for k in sorted(found)])


def checkpoint_chart(row,run_id):
    """Use only persisted sample and model trade evidence. Never query a broker."""
    s=row["snapshot"]
    if row["execution_mode"]!="paper" or s.get("execution_mode")!="paper" or s.get("id")!=str(run_id):
        raise Denied("not_found")
    def numeric(v):
        return type(v) in (int,float) and isfinite(v)
    bars=[]
    now=s.get("now")
    raw=s.get("chart_bars",[])
    if type(now) is int and now>0 and isinstance(raw,list) and len(raw)<=400:
        for r in raw:
            if (not isinstance(r,list) or len(r)!=5 or type(r[0]) is not int or
                    r[0]//1440!=now//1440 or r[0]>=now or
                    any(not numeric(v) or v<=0 for v in r[1:]) or
                    r[3]>min(r[1],r[4]) or r[2]<max(r[1],r[4]) or
                    (bars and r[0]*60000-IST_SHIFT_MS<=bars[-1]["start_ms"])):
                bars=[];break
            bars.append(dict(zip(("start_ms","open","high","low","close"),[r[0]*60000-IST_SHIFT_MS,*r[1:]])))
    markers=[]
    from gb_backend.execution.strategy_model_orders import model_legs
    trades=[]
    for trade in s.get("closed",[])+s.get("today",[]):
        # Older archival basket shapes without structured evidence are not
        # silently converted into order markers.
        try:trades.extend(list(model_legs([trade])))
        except (KeyError,TypeError,ValueError):continue
    truncated=len(trades)>200
    for idx,t in enumerate(trades[-200:]):
        if not isinstance(t,dict):continue
        try:
            day=(date.fromisoformat(t["date"])-date(1970,1,1)).days
            clock=datetime.strptime(t["in"],"%H:%M")
            minute=day*1440+clock.hour*60+clock.minute
            qty=t["qty"];side=t["side"];premium=t["entry"]
            if (type(now) is not int or minute//1440!=now//1440 or minute>now or
                    type(qty) is not int or qty<=0 or not isinstance(side,str) or len(side)>80 or
                    not numeric(premium) or premium<=0):continue
            base=sha256(f"{run_id}:{len(trades)-min(len(trades),200)+idx}:{t['date']}:{t['in']}:{side}".encode()).hexdigest()
            def marker(kind,event,when,quantity,price):
                return {"id":base+":"+str(event),"kind":kind,"time_ms":when*60000-IST_SHIFT_MS,
                    "contract_label":side,"quantity":quantity,"premium":price,"source":"paper_model"}
            markers.append(marker("entry",0,minute,qty,premium))
            exited=0
            for j,e in enumerate(t.get("exit_details",[])[:128],1):
                if e.get("kind")=="mark":continue
                when,quantity,price=e["minute"],e["quantity"],e["price"]
                if (type(when) is not int or not minute<=when<=now or type(quantity) is not int or
                        not 0<quantity<=qty-exited or not numeric(price) or price<=0):continue
                exited+=quantity
                markers.append(marker("exit" if exited==qty else "partial",j,when,quantity,price))
        except (KeyError,TypeError,ValueError,OverflowError):continue
    # New checkpoints carry the same reconciled synthetic fill evidence as
    # open-position payoff. Never supplement it with uncommitted model marks.
    evidence=s.get("execution_evidence")
    marker_source="legacy_model_snapshot"
    if isinstance(evidence,dict) and "committed_markers" in evidence:
        marker_source="unavailable"
        markers=[];truncated=False
        fills=evidence["committed_markers"]
        if (evidence.get("source")=="paper_model_ledger" and evidence.get("synthetic_only") is True
                and evidence.get("live_orders_enabled") is False and isinstance(fills,list)
                and len(fills)<=1000 and evidence.get("committed_orders")==len(fills)):
            seen=set()
            for fill in fills:
                try:
                    ident=fill["id"];when=fill["minute"];qty=fill["quantity"]
                    label=fill["contract_label"];premium=fill["premium"];kind=fill["kind"]
                    if (not isinstance(ident,str) or str(UUID(ident))!=ident or ident in seen
                            or fill["source"]!="paper_model_ledger" or kind not in ("entry","partial","exit")
                            or type(now) is not int or type(when) is not int
                            or not 0<when<now or when//1440!=now//1440
                            or type(qty) is not int or qty<=0 or not isinstance(label,str)
                            or not 0<len(label)<=100 or not numeric(premium) or premium<=0):
                        raise ValueError("invalid committed marker")
                    seen.add(ident)
                    markers.append({"id":ident,"kind":kind,"time_ms":when*60000-IST_SHIFT_MS,
                        "contract_label":label,"quantity":qty,"premium":premium,"source":"paper_model_ledger"})
                except (KeyError,TypeError,ValueError,AttributeError):
                    markers=[];break
            if len(markers)==len(fills):
                marker_source="paper_model_ledger"
    if len(markers)>400:truncated=True;markers=markers[-400:]
    markers.sort(key=lambda m:m["time_ms"])
    from .paper_receipt import project_paper_receipt
    receipt=project_paper_receipt(row,marker_source)
    return {"run_id":str(run_id),"execution_mode":"paper","instrument":row["instrument"],
        "route_binding":row["route_binding"],"checkpoint_status":row["status"],
        "version":row["version"],"observed_minute":now,"bars":bars,"markers":markers,
        "markers_truncated":truncated,"marker_source":marker_source,"source":"checkpoint_completed_spot",
        "execution_evidence":s.get("execution_evidence"),"paper_receipt":receipt,
        "builder_signals":builder_signal_projection(s.get("_builder_entry_rules"),row,run_id,bars),
        "worker_liveness":"not_checked","live_orders_enabled":False}

def read_chart(c,owner,run_id):
    row=q(c,"""SELECT snapshot,execution_mode,instrument,route_binding,status,version,strategy_id,strategy_revision
               FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r""",
          u=owner,r=run_id).mappings().first()
    if row is None:raise Denied("not_found")
    if row["execution_mode"]=="live":
        from gb_backend.execution.pg_order_lifecycle import read_live_run_state,live_chart_spot,live_review_checkpoint_status
        evidence=read_live_run_state(c,owner,run_id)
        spot=live_chart_spot(evidence,row["instrument"])
        grouped={}
        if evidence.get("multicase_observation_only") is True:
            from gb_backend.execution.multicase_coordination_review import safe_coordination_review
            from gb_backend.execution.multicase_review_journal import latest_observation_reviews
            grouped=dict(strategy_revision=row["strategy_revision"],
                         coordination=safe_coordination_review(evidence,datetime.now(timezone.utc)),
                         case_review_journal=latest_observation_reviews(c,owner,run_id,evidence))
        # The observation-only run has no verified spot history. Preserve exact
        # actual timestamps in the marker list; never fabricate candle data.
        fills=evidence["markers"]
        markers=[dict(id=m["binding_id"]+":"+m["fill_id"],kind=m["kind"],
                      time_ms=int(datetime.fromisoformat(m["timestamp"]).timestamp()*1000),
                      contract_label=m["side"].upper()+" "+m["contract"]["symbol"],
                      quantity=m["quantity"],premium=m["premium"],source=m["source"])
                 for m in fills[-400:]]
        return dict(run_id=str(run_id),execution_mode="live",instrument=row["instrument"],
                    route_binding=row["route_binding"],checkpoint_status=row["status"],version=row["version"],
                    observed_minute=None,bars=[],markers=markers,markers_truncated=len(fills)>400,
                    chart_spot_available=spot is not None,chart_spot=spot,
                    observation_only=row["snapshot"].get("chart_only") is True,
                    marker_source="groww_order_trade_observation",source="live_run_broker_evidence",
                    **grouped,
                    execution_evidence=evidence,worker_liveness="not_started",live_orders_enabled=False,
                    server_review=live_review_checkpoint_status(row["snapshot"],evidence))
    chart=checkpoint_chart(row,run_id)
    from .paper_lifecycle import read_paper_lifecycle
    chart["paper_lifecycle"]=read_paper_lifecycle(c,owner,run_id,row,chart["paper_receipt"])
    return chart

def validate_recovery_binding(row,sess,owner,run_id,binding):
    """Fence the immutable persisted identity before a recovery CAS."""
    old=row.get("snapshot")
    if not isinstance(old,dict):
        raise Denied("recovery_not_available")
    feed=old.get("feed_binding")
    saved=old.get("saved_strategy_revision")
    if (not isinstance(feed,dict) or feed.get("owner")!=str(owner)
            or feed.get("route")!=binding or old.get("id")!=str(run_id)
            or old.get("execution_mode")!="paper" or old.get("mode")!="live"
            or old.get("live_orders_enabled") is not False
            or old.get("status")!="running"
            or not isinstance(saved,str) or len(saved)!=64
            or any(ch not in "0123456789abcdef" for ch in saved)
            or sess.get("saved_strategy_revision")!=saved
            or any(old.get(k)!=sess.get(k) for k in
                   ("strategy_id","strategy_revision","inst","replay_data_sha256","now",
                    "execution_started_minute","feed_day"))):
        raise Denied("recovery_not_available")
    return saved


def _checkpoint_inputs(snapshot):
    """Canonical engine input digest must agree with the recorded revision."""
    settings=snapshot.get("settings")
    if not isinstance(settings,dict):
        raise ValueError("paper checkpoint immutable input mismatch")
    try:
        digest=sha256(json.dumps(settings,sort_keys=True,separators=(",",":"),
                                 allow_nan=False).encode()).hexdigest()
    except (TypeError,ValueError):
        raise ValueError("paper checkpoint immutable input mismatch") from None
    if digest!=snapshot.get("strategy_revision"):
        raise ValueError("paper checkpoint immutable input mismatch")
    data=snapshot.get("replay_data_sha256")
    if not isinstance(data,str) or len(data)!=64 or any(ch not in "0123456789abcdef" for ch in data):
        raise ValueError("paper checkpoint immutable input mismatch")
    return digest,data


def _same_json_value(a,b):
    # JSONB normalizes numeric scale and negative zero; those are not an
    # economic change. JSON booleans, however, are not numeric values.
    if type(a) in (int,float) and type(b) in (int,float):
        from decimal import Decimal
        return Decimal(str(a))==Decimal(str(b))
    if type(a) is not type(b):
        return False
    if isinstance(a,list):
        return len(a)==len(b) and all(_same_json_value(x,y) for x,y in zip(a,b))
    if isinstance(a,dict):
        return a.keys()==b.keys() and all(_same_json_value(a[k],b[k]) for k in a)
    return a==b


def _same_checkpoint_value(a,b,key):
    """Compare exact JSON data, not numeric spelling or Python bool/int equality."""
    if (key in a)!=(key in b):
        return False
    return key not in a or _same_json_value(a[key],b[key])


def _validate_initial_paper_state(snapshot):
    """A new bound Paper run has no observed model tick or ledger."""
    if (type(snapshot.get("now")) is not int or snapshot["now"]!=0
            or snapshot.get("closed",[])!=[] or snapshot.get("today",[])!=[]
            or snapshot.get("open") is not None or snapshot.get("mtm",[])!=[]
            or snapshot.get("execution_evidence") is not None
            or snapshot.get("checkpoint_reconciliation") is not None
            or snapshot.get("day_pnl",0)!=0 or snapshot.get("days_done",0)!=0):
        raise ValueError("paper checkpoint uncommitted model state")


def _validate_plain_checkpoint(old,snapshot):
    """A no-model CAS may store diagnostics or a completed-day relocation only."""
    if any(not _same_checkpoint_value(old,snapshot,k) for k in (
            "now","day","day_pnl","mtm","spot","chart_bars","chart_spot","_feed_cache",
            "execution_evidence","checkpoint_reconciliation","capital")):
        raise ValueError("paper checkpoint uncommitted model state")
    if all(_same_checkpoint_value(old,snapshot,k) for k in ("closed","today","open","days_done")):
        return
    # The bound worker's only legitimate economic-structure change outside
    # model_orders is paper_finalize_day, after every modeled leg is closed.
    # Preserve the exact order/content and never synthesize an exit.
    closed,today=old.get("closed"),old.get("today")
    days=old.get("days_done",0)
    if (snapshot.get("status")!="done" or not isinstance(closed,list) or not isinstance(today,list)
            or old.get("open") is not None or type(days) is not int or days<0
            or any(not isinstance(t,dict) or t.get("open") is not False for t in today)
            or snapshot.get("today")!=[] or snapshot.get("open") is not None
            or type(snapshot.get("days_done")) is not int or snapshot["days_done"]!=days+1
            or not _same_checkpoint_value({"closed":closed+today},snapshot,"closed")):
        raise ValueError("paper checkpoint uncommitted model state")


def _validate_checkpoint_trade_cases(snapshot):
    """Fence modeled identities before ledger mutation or checkpoint CAS."""
    from .paper_receipt import validate_trade_case_identity
    cases=snapshot["settings"].get("cases")
    for field in ("closed","today"):
        trades=snapshot.get(field,[])
        if not isinstance(trades,list):
            raise ValueError("invalid trade case identity")
        for trade in trades:
            validate_trade_case_identity(trade,cases)


def _validate_checkpoint_inputs(row,snapshot,saved_revision,binding):
    """Validate both immutable row columns and retained snapshot before any write."""
    old=row.get("snapshot")
    if (not isinstance(old,dict) or not isinstance(saved_revision,str)
            or len(saved_revision)!=64 or any(ch not in "0123456789abcdef" for ch in saved_revision)
            or old.get("saved_strategy_revision")!=saved_revision
            or snapshot.get("saved_strategy_revision")!=saved_revision
            or row.get("route_binding")!=binding or row.get("execution_mode")!="paper"
            or str(row.get("strategy_id"))!=snapshot.get("strategy_id")
            or row.get("instrument")!=snapshot.get("inst")
            or row.get("strategy_revision")!=snapshot.get("strategy_revision")
            or row.get("dataset_digest")!=snapshot.get("replay_data_sha256")
            or any(old.get(k)!=snapshot.get(k) for k in
                   ("id","strategy_id","strategy_revision","inst","replay_data_sha256",
                    "feed_binding","execution_mode","mode","live_orders_enabled",
                    "execution_eligible","paper_model_revision","execution_started_minute","feed_day"))
            or snapshot.get("execution_eligible",False) is not False
            or _checkpoint_inputs(old)!=_checkpoint_inputs(snapshot)):
        raise ValueError("paper checkpoint immutable input mismatch")
    _validate_checkpoint_trade_cases(old)
    _validate_checkpoint_trade_cases(snapshot)
    from .paper_model_trace import validate_paper_model_trace
    validate_paper_model_trace(old)
    validate_paper_model_trace(snapshot)


class PgPaperCheckpoints:
    def __init__(self,auth,owner,binding,*,saved_revision=None,claim_workspace=None):
        if not isinstance(owner,UUID) or binding.get("live_orders_enabled") is not False:
            raise ValueError("invalid paper scope")
        self.auth,self.owner,self.binding=auth,owner,copy.deepcopy(binding)
        self.saved_revision=saved_revision
        if claim_workspace is not None and not callable(claim_workspace):raise ValueError("invalid claim guard")
        self.claim_workspace=claim_workspace
        self.claim_guard_used=False
        self.lock=Lock()
        self.run_id=None
        self.version=None
        self.recovery_pending=False

    def _scope(self,sess):
        if (sess.get("_uid")!=str(self.owner) or sess.get("execution_mode")!="paper"
                or sess.get("mode")!="live" or sess.get("live_orders_enabled") is not False
                or sess.get("feed_binding",{}).get("route")!=self.binding
                or sess.get("feed_binding",{}).get("owner")!=str(self.owner)):
            raise ValueError("paper checkpoint scope mismatch")
        run_id=UUID(sess["id"])
        if self.run_id is not None and run_id!=self.run_id:
            raise ValueError("paper run identity changed")
        return run_id

    def save(self,sess,new=False,*,model_contracts=None,exchange=None):
        with self.lock:
            run_id=self._scope(sess)
            snapshot={k:v for k,v in sess.items() if not k.startswith("_")}
            if "_feed_cache" in sess:snapshot["_feed_cache"]=sess["_feed_cache"]
            evidence=sess.get("_closed_builder_entry_rules")
            if model_contracts is not None and not new and type(evidence) is list and len(evidence)<=128:
                snapshot["_builder_entry_rules"]=dict(run_id=str(run_id),strategy_revision=sess["strategy_revision"],
                    binding=sess["feed_binding"],chart_spot=sess.get("chart_spot"),observed_minute=sess.get("now"),
                    events=evidence)
            # Reuse the Builder's clean conversion for numpy scalar values.
            def default(x):
                if type(x).__module__.split(".")[0]=="numpy" and hasattr(x,"item"):
                    return x.item()
                raise TypeError("unsupported checkpoint value")
            def encode():
                raw=json.dumps(snapshot,default=default,allow_nan=False,separators=(",",":"))
                if len(raw.encode("utf-8"))>MAX_CHECKPOINT_BYTES:
                    raise ValueError("paper checkpoint size exceeded")
                return raw
            raw=encode()
            if new:
                if model_contracts is not None:raise ValueError("invalid initial model tick")
                if self.run_id is not None or sess["status"]!="running":raise ValueError("invalid new run")
                route=self.binding
                with self.auth.paper_worker_workspace(self.owner) as c:
                    if self.saved_revision is None:raise Denied("not_found")
                    from .pg_strategy_library import lock_active_revision
                    selected=lock_active_revision(c,self.owner,UUID(sess["strategy_id"]),self.saved_revision,
                                                  instrument=sess["inst"])
                    snapshot["saved_strategy_revision"]=self.saved_revision
                    engine_digest,_=_checkpoint_inputs(snapshot)
                    # Independently normalize the locked original Library
                    # settings exactly as the bound Paper start does. A
                    # self-consistent but different engine digest must not
                    # be saved under this selected revision's identity.
                    from .setup_scan import engine_module
                    engine=engine_module()
                    with engine.RUN_LOCK:
                        previous=engine.BASE_TF
                        try:
                            engine.BASE_TF=1
                            expected=engine.norm_settings(selected["settings"])
                        finally:engine.BASE_TF=previous
                    expected_digest=sha256(json.dumps(expected,sort_keys=True,separators=(",",":"),
                                                     allow_nan=False).encode()).hexdigest()
                    if engine_digest!=expected_digest:
                        raise ValueError("paper checkpoint selected strategy input mismatch")
                    raw=encode()
                    _validate_checkpoint_trade_cases(json.loads(raw))
                    _validate_initial_paper_state(json.loads(raw))
                    slot=allocate_paper_slot(c,self.owner)
                    q(c,"""INSERT INTO gb_private.strategy_runs(owner_id,run_id,strategy_id,strategy_revision,
                        execution_mode,instrument,data_account_id,backup_account_id,execution_account_id,
                        route_binding,dataset_digest,snapshot,status,paper_slot)
                        VALUES(:u,:r,:s,:rev,'paper',:inst,:data,:backup,:execution,CAST(:route AS jsonb),
                               :digest,CAST(:snapshot AS jsonb),'running',:slot)""",
                      u=self.owner,r=run_id,s=UUID(sess["strategy_id"]),rev=sess["strategy_revision"],
                      inst=sess["inst"],data=UUID(route["data_account_id"]),
                      backup=UUID(route["backup_account_id"]) if route["backup_account_id"] else None,
                      execution=UUID(route["execution_account_id"]),route=json.dumps(route),
                      digest=sess["replay_data_sha256"],snapshot=raw,slot=slot)
                sess["saved_strategy_revision"]=self.saved_revision
                self.run_id,self.version=run_id,1
            else:
                if self.run_id!=run_id:raise ValueError("run not initialized")
                # Permit final state persistence after owner deactivation; the
                # feed itself still requires the active-owner authorization.
                with self.auth.workspaces.workspace(self.owner) as c:
                    row=q(c,"""SELECT snapshot,stop_requested,status,version,route_binding,
                               execution_mode,strategy_id,strategy_revision,instrument,dataset_digest
                        FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r FOR UPDATE""",
                        u=self.owner,r=run_id).mappings().first()
                    if row is None or row["version"]!=self.version or row["status"]!="running":
                        raise RuntimeError("paper checkpoint conflict")
                    _validate_checkpoint_inputs(row,json.loads(raw),self.saved_revision,self.binding)
                    if model_contracts is None:
                        _validate_plain_checkpoint(row["snapshot"],json.loads(raw))
                        if "_builder_entry_rules" in row["snapshot"]:
                            snapshot["_builder_entry_rules"]=row["snapshot"]["_builder_entry_rules"]
                            raw=encode()
                    if model_contracts is not None:
                        from gb_backend.execution.strategy_model_orders import commit_model_orders,verify_model_checkpoint
                        if row["stop_requested"]:
                            raise ValueError("model checkpoint no longer active")
                        account=UUID(self.binding["execution_account_id"])
                        if self.recovery_pending:
                            verify_model_checkpoint(c,self.owner,run_id,account,
                                                    row["snapshot"],model_contracts,exchange)
                        summary=commit_model_orders(c,self.owner,run_id,account,
                            row["snapshot"],json.loads(raw),model_contracts,exchange)
                        snapshot["execution_evidence"]=summary
                        if self.recovery_pending:
                            snapshot["checkpoint_reconciliation"]={"state":"verified_model_ledger",
                                "claimed_version":self.version,"execution_eligible":False}
                        raw=encode()
                    version=q(c,"""UPDATE gb_private.strategy_runs
                        SET snapshot=CAST(:snapshot AS jsonb),status=:status,version=version+1,
                            updated_at=clock_timestamp()
                        WHERE owner_id=:u AND run_id=:r AND version=:v AND status='running'
                        RETURNING version""",u=self.owner,r=run_id,v=self.version,
                        status=sess["status"],snapshot=raw).scalar()
                    if version is None:raise RuntimeError("paper checkpoint conflict")
                self.version=version
                if model_contracts is not None:
                    sess["execution_evidence"]=summary
                    if self.recovery_pending:
                        sess["checkpoint_reconciliation"]=snapshot["checkpoint_reconciliation"]
                    self.recovery_pending=False

    def claim_recovery(self,sess,version):
        with self.lock:
            run_id=self._scope(sess)
            if self.run_id is not None:raise ValueError("paper run already bound")
            # An optional explicitly authorized operator guard is consumed once
            # and only at the exact recovery CAS. Ordinary Paper recovery uses
            # the same existing workspace path and is not policy-gated here.
            if self.claim_guard_used:raise Denied("recovery_not_available")
            workspace=self.claim_workspace or self.auth.paper_worker_workspace
            self.claim_guard_used=self.claim_workspace is not None
            self.claim_workspace=None
            with workspace(self.owner) as c:
                row=recovery_candidate(c,self.owner,run_id,version)
                if (row["stop_requested"] or row["route_binding"]!=self.binding
                        or row["dataset_digest"]!=sess["replay_data_sha256"]
                        or str(row["strategy_id"])!=sess["strategy_id"]
                        or row["strategy_revision"]!=sess["strategy_revision"]
                        or row["instrument"]!=sess["inst"]):
                    raise Denied("recovery_not_available")
                saved=validate_recovery_binding(row,sess,self.owner,run_id,self.binding)
                try:
                    _validate_checkpoint_inputs(row,sess,saved,self.binding)
                except ValueError:
                    raise Denied("recovery_not_available") from None
                new=q(c,"""UPDATE gb_private.strategy_runs SET version=version+1,updated_at=clock_timestamp()
                     WHERE owner_id=:u AND run_id=:r AND version=:v AND status='running'
                     AND NOT stop_requested AND updated_at<=clock_timestamp()-make_interval(secs=>:ttl)
                     RETURNING version""",u=self.owner,r=run_id,v=version,ttl=RECOVERY_SECONDS).scalar()
                if new is None:raise Denied("recovery_not_available")
            self.run_id,self.version=run_id,new
            self.saved_revision=saved
            self.recovery_pending=True

    def stop_requested(self):
        # Every loop boundary is a database-clock heartbeat, with version fencing.
        # A stale process cannot renew after another process has claimed its run.
        with self.lock:
            if self.run_id is None:raise ValueError("paper run not initialized")
            with self.auth.workspaces.workspace(self.owner) as c:
                row=q(c,"""UPDATE gb_private.strategy_runs SET updated_at=clock_timestamp()
                       WHERE owner_id=:u AND run_id=:r AND status='running' AND version=:v
                       RETURNING stop_requested""",u=self.owner,r=self.run_id,v=self.version).mappings().first()
                if row is None:raise RuntimeError("paper checkpoint conflict")
                return row["stop_requested"]

    def cancel(self,owner,sid):
        with self.lock:
            if owner!=str(self.owner) or UUID(sid)!=self.run_id:raise ValueError("paper scope mismatch")
            with self.auth.workspaces.workspace(self.owner) as c:
                if q(c,"""UPDATE gb_private.strategy_runs SET stop_requested=true
                          WHERE owner_id=:u AND run_id=:r AND status='running' AND version=:v""",
                     u=self.owner,r=self.run_id,v=self.version).rowcount!=1:raise RuntimeError("paper stop conflict")

    def archived(self,owner,sid):
        if owner!=str(self.owner) or UUID(sid)!=self.run_id:raise ValueError("paper scope mismatch")
        with self.auth.workspaces.workspace(self.owner) as c:
            row=q(c,"SELECT status FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r",
                  u=self.owner,r=self.run_id).scalar()
            if row not in ("done","stopped","interrupted","error"):
                raise RuntimeError("paper archive not finalized")
