"""PostgreSQL implementation of the existing Builder checkpoint contract.
Trusted server-owned store only; immutable route and paper execution scope.
No broker orders or automatic recovery.
"""
import copy
import json
from datetime import datetime,date
from hashlib import sha256
from math import isfinite
from threading import Lock
from uuid import UUID
from sqlalchemy import text
from desk_auth import Denied

MAX_CHECKPOINT_BYTES=8*1024*1024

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

def list_runs(c,owner):
    rows=q(c,"""SELECT run_id,strategy_id,instrument,execution_mode,status,version,updated_at,stop_requested,
                  snapshot->>'name' AS name FROM gb_private.strategy_runs WHERE owner_id=:u
                  ORDER BY updated_at DESC,run_id LIMIT 101""",u=owner).mappings().all()
    return {"items":[{"run_id":str(r["run_id"]),"strategy_id":str(r["strategy_id"]),
        "instrument":r["instrument"],"execution_mode":r["execution_mode"],"status":r["status"],
        "version":r["version"],"name":r["name"],"updated_at":r["updated_at"].isoformat(),
        "stop_requested":r["stop_requested"]}
        for r in rows[:100]],"truncated":len(rows)>100,"live_orders_enabled":False}

def request_stop(c,owner,run_id):
    """Persist an idempotent, owner-scoped request, not an execution acknowledgement."""
    row=q(c,"""SELECT status,stop_requested,snapshot->'stop_observed' AS stop_observed FROM gb_private.strategy_runs
               WHERE owner_id=:u AND run_id=:r FOR UPDATE""",u=owner,r=run_id).mappings().first()
    if row is None:raise Denied("not_found")
    requested=row["stop_requested"]
    if row["status"]=="running" and not requested:
        q(c,"""UPDATE gb_private.strategy_runs SET stop_requested=true
               WHERE owner_id=:u AND run_id=:r""",u=owner,r=run_id)
        requested=True
    return {"run_id":str(run_id),"checkpoint_status":row["status"],"stop_requested":requested,
            "worker_acknowledged":requested and row["stop_observed"] is True and row["status"] in ("stopped","interrupted"),
            "live_orders_enabled":False}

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
    trades=s.get("closed",[])+s.get("today",[])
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
                when,quantity,price=e["minute"],e["quantity"],e["price"]
                if (type(when) is not int or not minute<=when<=now or type(quantity) is not int or
                        not 0<quantity<=qty-exited or not numeric(price) or price<=0):continue
                exited+=quantity
                markers.append(marker("exit" if exited==qty else "partial",j,when,quantity,price))
        except (KeyError,TypeError,ValueError,OverflowError):continue
    if len(markers)>400:truncated=True;markers=markers[-400:]
    markers.sort(key=lambda m:m["time_ms"])
    return {"run_id":str(run_id),"execution_mode":"paper","instrument":row["instrument"],
        "route_binding":row["route_binding"],"checkpoint_status":row["status"],
        "version":row["version"],"observed_minute":now,"bars":bars,"markers":markers,
        "markers_truncated":truncated,"source":"checkpoint_completed_spot",
        "worker_liveness":"not_checked","live_orders_enabled":False}

def read_chart(c,owner,run_id):
    row=q(c,"""SELECT snapshot,execution_mode,instrument,route_binding,status,version
               FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r""",
          u=owner,r=run_id).mappings().first()
    if row is None:raise Denied("not_found")
    return checkpoint_chart(row,run_id)

class PgPaperCheckpoints:
    def __init__(self,auth,owner,binding):
        if not isinstance(owner,UUID) or binding.get("live_orders_enabled") is not False:
            raise ValueError("invalid paper scope")
        self.auth,self.owner,self.binding=auth,owner,copy.deepcopy(binding)
        self.lock=Lock()
        self.run_id=None
        self.version=None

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

    def save(self,sess,new=False):
        with self.lock:
            run_id=self._scope(sess)
            snapshot={k:v for k,v in sess.items() if not k.startswith("_")}
            if "_feed_cache" in sess:snapshot["_feed_cache"]=sess["_feed_cache"]
            # Reuse the Builder's clean conversion for numpy scalar values.
            def default(x):
                if type(x).__module__.split(".")[0]=="numpy" and hasattr(x,"item"):
                    return x.item()
                raise TypeError("unsupported checkpoint value")
            raw=json.dumps(snapshot,default=default,allow_nan=False,separators=(",",":"))
            if len(raw.encode("utf-8"))>MAX_CHECKPOINT_BYTES:
                raise ValueError("paper checkpoint size exceeded")
            if new:
                if self.run_id is not None or sess["status"]!="running":raise ValueError("invalid new run")
                route=self.binding
                with self.auth.paper_worker_workspace(self.owner) as c:
                    q(c,"""INSERT INTO gb_private.strategy_runs(owner_id,run_id,strategy_id,strategy_revision,
                        execution_mode,instrument,data_account_id,backup_account_id,execution_account_id,
                        route_binding,dataset_digest,snapshot,status)
                        VALUES(:u,:r,:s,:rev,'paper',:inst,:data,:backup,:execution,CAST(:route AS jsonb),
                               :digest,CAST(:snapshot AS jsonb),'running')""",
                      u=self.owner,r=run_id,s=UUID(sess["strategy_id"]),rev=sess["strategy_revision"],
                      inst=sess["inst"],data=UUID(route["data_account_id"]),
                      backup=UUID(route["backup_account_id"]) if route["backup_account_id"] else None,
                      execution=UUID(route["execution_account_id"]),route=json.dumps(route),
                      digest=sess["replay_data_sha256"],snapshot=raw)
                self.run_id,self.version=run_id,1
            else:
                if self.run_id!=run_id:raise ValueError("run not initialized")
                # Permit final state persistence after owner deactivation; the
                # feed itself still requires the active-owner authorization.
                with self.auth.workspaces.workspace(self.owner) as c:
                    version=q(c,"""UPDATE gb_private.strategy_runs
                        SET snapshot=CAST(:snapshot AS jsonb),status=:status,version=version+1,
                            updated_at=clock_timestamp()
                        WHERE owner_id=:u AND run_id=:r AND version=:v AND status='running'
                        RETURNING version""",u=self.owner,r=run_id,v=self.version,
                        status=sess["status"],snapshot=raw).scalar()
                    if version is None:raise RuntimeError("paper checkpoint conflict")
                self.version=version

    def stop_requested(self):
        with self.lock:
            if self.run_id is None:raise ValueError("paper run not initialized")
            with self.auth.workspaces.workspace(self.owner) as c:
                row=q(c,"""SELECT status,version,stop_requested FROM gb_private.strategy_runs
                          WHERE owner_id=:u AND run_id=:r""",u=self.owner,r=self.run_id).mappings().first()
                if row is None or row["status"]!="running" or row["version"]!=self.version:
                    raise RuntimeError("paper checkpoint conflict")
                return row["stop_requested"]

    def cancel(self,owner,sid):
        with self.lock:
            if owner!=str(self.owner) or UUID(sid)!=self.run_id:raise ValueError("paper scope mismatch")
            with self.auth.workspaces.workspace(self.owner) as c:
                if q(c,"""UPDATE gb_private.strategy_runs SET stop_requested=true
                          WHERE owner_id=:u AND run_id=:r AND status='running'""",
                     u=self.owner,r=self.run_id).rowcount!=1:raise RuntimeError("paper stop conflict")

    def archived(self,owner,sid):
        if owner!=str(self.owner) or UUID(sid)!=self.run_id:raise ValueError("paper scope mismatch")
        with self.auth.workspaces.workspace(self.owner) as c:
            row=q(c,"SELECT status FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r",
                  u=self.owner,r=self.run_id).scalar()
            if row not in ("done","stopped","interrupted","error"):
                raise RuntimeError("paper archive not finalized")
