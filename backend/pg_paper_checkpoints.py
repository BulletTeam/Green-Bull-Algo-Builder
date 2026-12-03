"""PostgreSQL implementation of the existing Builder checkpoint contract.
Trusted server-owned store only; immutable route and paper execution scope.
No broker orders or automatic recovery.
"""
import copy
import json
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
