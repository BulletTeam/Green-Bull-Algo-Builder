"""Deterministic, fixture-only multicase lifecycle rehearsal.

There is intentionally no HTTP route, broker adapter, Live mode, database
claim or dispatch authority. The source is a completed canonical Builder
model snapshot, not verified market/account evidence. Its replayable journal
is for isolated synthetic acceptance, never the production order ledger.
"""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import UUID, uuid5
from .order_intents import reduce_execution_transition
from .priority_order_worker import SimulationEvent
from .model_order_projection import model_orders

MAX_JOURNAL_BYTES=8*1024*1024
MAX_OPERATIONS=4096
TERMINAL_FAILURES=frozenset({"cancelled","rejected"})
PENDING=frozenset({"accepted","partially_filled","unknown"})


def _canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)


def _digest(value):
    return sha256(_canonical(value).encode()).hexdigest()


def _uuid(value):
    if not isinstance(value,str) or str(UUID(value))!=value:raise ValueError("invalid scope identity")
    return UUID(value)


def _base(state):
    return dict(state=state,source="canonical_model_synthetic_rehearsal",synthetic_only=True,
                execution_mode="paper_rehearsal",execution_eligible=False,live_orders_enabled=False)


class MulticaseModelRehearsal:
    """Trust boundary: only a fixture runner may construct this object.

    One unresolved synthetic reservation holds *all* cases. A rejected,
    cancelled or model-price-divergent fill does not let the theoretical
    model advance. Rehearsal deliberately never assumes account-level risk,
    market depth, broker fill or Live readiness.
    """
    def __init__(self,*,owner,account,run_id,strategy_id,settings,revision,contracts,exchange):
        if not isinstance(settings,dict) or _digest(settings)!=revision:
            raise ValueError("immutable strategy revision required")
        cases=settings.get("cases")
        if (not isinstance(cases,list) or not 2<=len(cases)<=32
                or not all(isinstance(c,dict) and type(c.get("on")) is bool for c in cases)
                or sum(c["on"] for c in cases)<2):raise ValueError("multicase fixture required")
        for v in (owner,account,run_id,strategy_id):_uuid(v)
        if exchange not in ("NSE","BSE"):raise ValueError("invalid fixture exchange")
        self._scope=json.loads(_canonical(dict(owner=owner,account=account,run_id=run_id,
            strategy_id=strategy_id,settings=settings,revision=revision,contracts=contracts,exchange=exchange)))
        if len(_canonical(self._scope).encode())>MAX_JOURNAL_BYTES//2:raise ValueError("fixture scope capacity exceeded")
        self._orders={};self._lineage={};self._records={};self._events={};self._journal=[]
        self._cutoff=None;self._start=None;self._aborted=None
        self._journal_bytes=len(_canonical(dict(scope=self._scope,operations=[])).encode())

    def _entry_id(self,key):return str(uuid5(_uuid(self._scope["run_id"]),key+":0"))

    def _append(self,op):
        op=json.loads(_canonical(op))
        size=len(_canonical(op).encode())+bool(self._journal)
        if len(self._journal)>=MAX_OPERATIONS or self._journal_bytes+size>MAX_JOURNAL_BYTES:
            raise ValueError("fixture journal capacity exceeded")
        self._journal.append(op);self._journal_bytes+=size

    def _model_lineage(self,snapshot,orders):
        """Exact parent from the model's actual append lineage; never token matching."""
        cases=self._scope["settings"]["cases"]
        entries={};groups={}
        for rid,order in orders.items():
            e=order["event"];key=json.loads(e["trade_key"]);ci=key[1]
            if not 0<=ci<len(cases) or cases[ci]["on"] is not True:raise ValueError("model case not enabled")
            if e["event_index"]!=0:continue
            if len(key)==8:
                group=(ci,key[6]);bucket=groups.setdefault(group,{})
                if key[7] in bucket:raise ValueError("ambiguous model leg index")
                bucket[key[7]]=rid
            group_key=(f"basket:{key[6]}" if len(key)==8 else "single:"+e["trade_key"])
            entries[rid]=dict(case_index=ci,parent=None,transition="initial",group=group_key,
                              opened_minute=key[6] if len(key)==8 else key[0])
        for trade in snapshot["closed"]+snapshot["today"]:
            if not trade.get("basket"):continue
            group=(trade["case_index"],trade["entry_minute"]);bucket=groups.pop(group,{})
            legs=trade["legs"]
            if set(bucket)!=set(range(len(legs))):raise ValueError("incomplete model leg identity")
            parents=set()
            for i,leg in enumerate(legs):
                rid=bucket[i];transition=leg.get("model_leg_transition");p=leg.get("model_leg_parent_index")
                if "model_leg_parent_index" not in leg:raise ValueError("exact model lineage unavailable")
                if transition=="initial":
                    if p is not None or leg["entry_minute"]!=trade["entry_minute"]:
                        raise ValueError("invalid initial model lineage")
                    continue
                if (transition not in ("roll","reentry") or type(p) is not int or not 0<=p<i or p in parents):
                    raise ValueError("exact replacement lineage unavailable")
                parents.add(p);parent=legs[p]
                if (parent["exit_is_mark"] is not False or parent["act"]!=leg["act"] or parent["opt"]!=leg["opt"]
                        or parent.get("role")!=leg.get("role")):
                    raise ValueError("model replacement parent conflict")
                old=orders[bucket[p]]["contract"];new=orders[rid]["contract"]
                if transition=="roll":
                    if (parent["why"]!="Adjust (roll)" or parent["exit_minute"]!=leg["entry_minute"]
                            or old["expiry"]!=new["expiry"] or old["strike"]==new["strike"]):
                        raise ValueError("model roll lineage conflict")
                    events=parent.get("exit_details")
                    residual=parent["qty"] if not events else events[-1]["quantity"]
                    if residual!=leg["qty"]:raise ValueError("model roll residual mismatch")
                elif (parent["why"]!="Leg SL" or parent["exit_minute"]>=leg["entry_minute"]
                        or old!=new or parent["qty"]!=leg["qty"]):
                    raise ValueError("model reentry lineage conflict")
                entries[rid].update(parent=bucket[p],transition=transition)
        if groups:raise ValueError("unmatched model basket identity")
        seen={}
        for lineage in entries.values():
            key=(lineage["case_index"],lineage["opened_minute"])
            if key in seen and seen[key]!=lineage["group"]:raise ValueError("competing same-case model entry groups")
            seen[key]=lineage["group"]
        return entries

    def observe_model(self,snapshot):
        """Extend a completed model prefix, never revise already known terms."""
        s=json.loads(_canonical(snapshot))
        if (s.get("strategy_id")!=self._scope["strategy_id"] or s.get("strategy_revision")!=self._scope["revision"]
                or s.get("settings")!=self._scope["settings"]):raise ValueError("model revision mismatch")
        now=s["now"];start=s["execution_started_minute"]
        if self._cutoff is not None and (start!=self._start or now<self._cutoff):raise ValueError("model clock regression")
        orders={str(k):v for k,v in model_orders(_uuid(self._scope["run_id"]),s,
            self._scope["contracts"],self._scope["exchange"]).items()}
        lineage=self._model_lineage(s,orders)
        if (any(orders.get(k)!=v for k,v in self._orders.items()) or
                any(lineage.get(k)!=v for k,v in self._lineage.items())):raise ValueError("immutable model prefix changed")
        if self._cutoff is not None and any(v["event"]["minute"]<self._cutoff for k,v in orders.items() if k not in self._orders):
            raise ValueError("retroactive model event")
        if now==self._cutoff and orders==self._orders:return self.review()
        self._append(dict(kind="model",snapshot=s))
        self._orders=orders;self._lineage=lineage;self._cutoff=now;self._start=start
        return self.review()

    def _complete(self,rid):
        return rid in self._records and self._records[rid]["state"]=="filled"

    def _leg_events(self,entry):
        key=self._orders[entry]["event"]["trade_key"]
        return sorted((k for k,v in self._orders.items() if v["event"]["trade_key"]==key),
                      key=lambda k:self._orders[k]["event"]["event_index"])

    def _ready(self,rid):
        o=self._orders[rid];e=o["event"];entry=self._entry_id(e["trade_key"])
        if e["event_index"]:
            return all(self._complete(k) for k in self._leg_events(entry)[:e["event_index"]])
        parent=self._lineage[entry]["parent"]
        if parent is not None:
            prior=self._leg_events(parent)
            return self._orders[prior[-1]]["event"]["phase"]=="exit" and all(self._complete(k) for k in prior)
        # New case trade group cannot leap over unfinished older groups.
        current=self._lineage[entry]
        for old,lin in self._lineage.items():
            if lin["case_index"]==current["case_index"] and lin["opened_minute"]<current["opened_minute"]:
                prior=self._leg_events(old)
                if self._orders[prior[-1]]["event"]["phase"]!="exit" or not all(self._complete(k) for k in prior):
                    return False
        return True

    def _next(self):
        if self._aborted:return "abort_latched",None
        if any(r["state"] in PENDING for r in self._records.values()):return "pending_synthetic_reconciliation",None
        if any(r["state"] in TERMINAL_FAILURES for r in self._records.values()):return "synthetic_failure_requires_abort",None
        if any(r["filled_notional"]!=Decimal(self._orders[k]["price"])*r["filled_quantity"]
               for k,r in self._records.items()):return "model_price_divergence_requires_review",None
        todo=[k for k in self._orders if k not in self._records]
        if not todo:return "model_prefix_settled" if self._cutoff else "model_snapshot_required",None
        first=min(self._orders[k]["event"]["minute"] for k in todo)
        ready=[k for k in todo if self._orders[k]["event"]["minute"]==first and self._ready(k)]
        if not ready:return "model_dependency_unsettled",None
        def key(k):
            o=self._orders[k];e=o["event"];identity=json.loads(e["trade_key"])
            # Reduce modeled exposure before opening a new leg; buy before
            # sell among same-minute entries. Not an account risk decision.
            return (e["phase"]=="entry",o["side"]!="buy",identity[1],identity[-1] if len(identity)==8 else -1,k)
        return "synthetic_step_available",min(ready,key=key)

    def reserve_synthetic(self,rid):
        if rid in self._records:return self.review()
        state,expected=self._next()
        if rid!=expected or expected is None:raise ValueError("synthetic step unavailable: "+state)
        o=self._orders[rid]
        self._append(dict(kind="reserve",request_id=rid))
        self._records[rid]=dict(state="accepted",version=0,filled_quantity=0,filled_notional=Decimal(0),
            intent=SimpleNamespace(quantity=o["quantity"],limit_price=o["price"],side=o["side"]))
        return self.review()

    def record_synthetic(self,event):
        if (not isinstance(event,SimulationEvent) or str(event.owner)!=self._scope["owner"]
                or str(event.account)!=self._scope["account"]):raise ValueError("synthetic event scope conflict")
        rid=str(event.request_id);eid=str(event.event_id)
        raw=dict(owner=str(event.owner),account=str(event.account),request_id=rid,event_id=eid,
            expected_version=event.expected_version,kind=event.kind,quantity=event.quantity,price=event.price)
        if eid in self._events:
            if self._events[eid]!=raw:raise ValueError("synthetic event identity conflict")
            return self.review()
        rec=self._records.get(rid)
        if rec is None or rec["version"]!=event.expected_version:raise ValueError("synthetic event version conflict")
        if event.quantity and event.quantity%self._orders[rid]["contract"]["lot_size"]:
            raise ValueError("non-whole-lot synthetic fill")
        updated=reduce_execution_transition(rec,event)
        self._append(dict(kind="transition",event=raw));self._events[eid]=raw;self._records[rid]=updated
        return self.review()

    def abort(self):
        if not self._aborted:self._append(dict(kind="abort"));self._aborted=True
        return self.review()

    def review(self):
        state,rid=self._next();out=_base(state);cases={}
        for lid,lineage in self._lineage.items():
            if lid not in self._records:continue
            events=self._leg_events(lid);entry=self._records[lid]["filled_quantity"]
            closed=sum(self._records[k]["filled_quantity"] for k in events[1:] if k in self._records)
            if closed>entry:raise ValueError("synthetic position conservation failed")
            cases.setdefault(lineage["case_index"],[]).append(dict(model_leg_id=lid,
                modeled_parent_leg_id=lineage["parent"],model_transition=lineage["transition"],
                synthetic_entry_quantity=entry,synthetic_closed_quantity=closed,synthetic_remaining_quantity=entry-closed))
        out.update(strategy_revision=self._scope["revision"],scope_sha256=_digest(self._scope),next_synthetic_step_id=rid,
            case_states=[dict(case_index=ci,legs=sorted(rows,key=lambda r:r["model_leg_id"])) for ci,rows in sorted(cases.items())],
            pending_count=sum(r["state"] in PENDING for r in self._records.values()),
            recorded_event_count=len(self._events),recorded_step_count=len(self._records),
            account_risk_verified=False)
        return out

    def export_journal(self):
        # Digest detects accidental corruption; this is not authentication of
        # privileged edits. Restore additionally requires the pinned scope hash.
        body=dict(scope=self._scope,operations=self._journal)
        return _canonical(dict(body=body,sha256=_digest(body)))

    @classmethod
    def restore(cls,serialized,*,expected_owner,expected_account,expected_run,expected_revision,expected_scope_sha256,recover_pending=True):
        if type(recover_pending) is not bool:raise ValueError("invalid synthetic reopen mode")
        if not isinstance(serialized,str) or len(serialized.encode())>MAX_JOURNAL_BYTES+200:
            raise ValueError("fixture journal capacity exceeded")
        envelope=json.loads(serialized);body=envelope["body"];scope=body["scope"]
        if (_digest(body)!=envelope["sha256"] or _digest(scope)!=expected_scope_sha256 or (scope["owner"],scope["account"],scope["run_id"],scope["revision"])
                !=(expected_owner,expected_account,expected_run,expected_revision)):
            raise ValueError("fixture journal scope or digest mismatch")
        inst=cls(**scope)
        for op in body["operations"]:
            kind=op["kind"]
            if kind=="model":inst.observe_model(op["snapshot"])
            elif kind=="reserve":inst.reserve_synthetic(op["request_id"])
            elif kind=="abort":inst.abort()
            elif kind=="transition":
                raw=op["event"];inst.record_synthetic(SimulationEvent(**{k:_uuid(v) if k in
                    ("owner","account","request_id","event_id") else v for k,v in raw.items()}))
            else:raise ValueError("unknown fixture journal operation")
        if inst.export_journal()!=serialized:raise ValueError("noncanonical fixture journal")
        # An interrupted synthetic acceptance may have unknown status; never
        # reserve it again on restart. Reconcile explicitly with fake evidence.
        for rid,r in list(inst._records.items()):
            if recover_pending and r["state"] in ("accepted","partially_filled"):
                inst.record_synthetic(SimulationEvent(_uuid(scope["owner"]),_uuid(scope["account"]),_uuid(rid),
                    uuid5(_uuid(rid),"rehearsal_restart:"+str(r["version"])),r["version"],"unknown"))
        return inst
