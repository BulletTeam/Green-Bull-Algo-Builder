"""Canonical, bounded research context resolver and session-local revision bus.

Persisted layouts are validated by lab_layout; this layer does not create a
second schema, trade engine, global cache, or user session store. A caller
must bind a trusted owner and supply a live authorization check on each read.
"""
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import RLock
from uuid import UUID, uuid4

from .lab_layout import context, ident, validate
from .research_evidence import canonical

_CONTEXT_FIELDS=("members","strategy","draft","engine_scope","benchmark","book")


def validate_reference(value):
    """Explicit immutable evidence reference, never a strategy/order instruction."""
    if not isinstance(value,dict) or set(value)!={"kind","id","sha256"}:
        raise ValueError("Invalid research reference")
    if value["kind"] not in ("report","scenario","checkpoint","dataset"):
        raise ValueError("Invalid reference kind")
    ident(value["id"])
    digest=value["sha256"]
    if not isinstance(digest,str) or len(digest)!=64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Invalid evidence digest")
    return dict(value)


def _clock(value):
    if value is None:
        return None
    if not isinstance(value,str) or len(value)>40:
        raise ValueError("Invalid research clock")
    try:
        stamp=datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid research clock") from None
    if stamp.utcoffset() is None or stamp>datetime.now(timezone.utc):
        raise ValueError("Historical timezone-aware clock required")
    return stamp.astimezone(timezone.utc).isoformat()


def _selection(kind,value):
    return context(kind,{k:value[k] for k in _CONTEXT_FIELDS if k in value})


def all_contexts(layout):
    """Yield every master, group and pin; validate unused references on restore."""
    state=validate(layout)
    for lab in state["labs"]:
        yield _selection(lab["kind"],lab)
        for group in lab.get("groups",[]):
            yield _selection(lab["kind"],group["context"])
        for panel in lab["panels"]:
            if "context" in panel:
                yield _selection(lab["kind"],panel["context"])


def _resolve_validated(layout,lab_id,panel_id,as_of=None,scenario=None):
    ident(lab_id)
    ident(panel_id)
    lab=next((x for x in layout["labs"] if x["id"]==lab_id),None)
    if lab is None:
        raise ValueError("Unknown Lab")
    panel=next((x for x in lab["panels"] if x["id"]==panel_id),None)
    if panel is None:
        raise ValueError("Unknown panel in Lab")
    source="master"
    selection=lab
    if panel["tool"]=="notes":
        if as_of is not None or scenario is not None:
            raise ValueError("Notebook requires explicit evidence references")
        source="explicit_only"
        selection={"members":[],"strategy":None}
    elif "context" in panel:
        source="pinned"
        selection=panel["context"]
    elif "group_id" in panel:
        source=panel["group_id"]
        selection=next(x["context"] for x in lab["groups"] if x["id"]==source)
    result=dict(lab_id=lab_id,panel_id=panel_id,tool=panel["tool"],kind=lab["kind"],
                source=source,selection=_selection(lab["kind"],selection),
                as_of=_clock(as_of),scenario=None if scenario is None else validate_reference(scenario),
                execution_eligible=False)
    if result["scenario"] is not None and result["scenario"]["kind"]!="scenario":
        raise ValueError("Scenario reference required")
    return dict(result,context_sha256=canonical(result)[1])


def resolve_context(layout,lab_id,panel_id,*,authorize,as_of=None,scenario=None):
    """Authorize the exact resolved selection and optional immutable references."""
    if not callable(authorize):
        raise ValueError("Authorization callback required")
    result=_resolve_validated(validate(layout),lab_id,panel_id,as_of,scenario)
    if authorize(deepcopy(result)) is not True:
        raise PermissionError("Research context unavailable")
    return result


@dataclass(frozen=True)
class ContextTicket:
    session_id: str
    owner_id: UUID
    lab_id: str
    panel_id: str
    generation: int
    digest: str


class ContextBus:
    """One trusted authenticated session, at most 32 panels, no worker threads.

    A subscriber receives a ticket to bind an async result to its exact context.
    Reads reauthorize; closing, invalidation, permission loss or a new revision
    makes old tickets unusable. Dependencies are explicit same-Lab DAG edges;
    no tool may publish a new master selection as a side effect of reading.
    """
    def __init__(self,owner_id,layout,authorize):
        if not isinstance(owner_id,UUID) or not callable(authorize):
            raise ValueError("Trusted owner and authorizer required")
        self._owner=owner_id
        self._session=str(uuid4())
        self._authorize=authorize
        self._layout=validate(layout)
        self._generation=1
        self._clocks={}
        self._scenarios={}
        self._edges={}
        self._closed=False
        self._lock=RLock()

    def _check(self):
        if self._closed:
            raise PermissionError("Research session closed")

    def _resolve(self,lab_id,panel_id):
        key=(lab_id,panel_id)
        result=_resolve_validated(self._layout,lab_id,panel_id,self._clocks.get(key),self._scenarios.get(key))
        if self._authorize(self._owner,deepcopy(result)) is not True:
            raise PermissionError("Research context unavailable")
        return result

    def subscribe(self,lab_id,panel_id):
        with self._lock:
            self._check()
            result=self._resolve(lab_id,panel_id)
            return ContextTicket(self._session,self._owner,lab_id,panel_id,self._generation,result["context_sha256"])

    def read(self,ticket):
        with self._lock:
            self._check()
            if (not isinstance(ticket,ContextTicket) or ticket.session_id!=self._session
                    or ticket.owner_id!=self._owner or ticket.generation!=self._generation):
                raise PermissionError("Stale research context")
            result=self._resolve(ticket.lab_id,ticket.panel_id)
            if result["context_sha256"]!=ticket.digest:
                raise PermissionError("Stale research context")
            return result

    def publish(self,layout):
        """Only the trusted caller supplies a fully validated master layout."""
        state=validate(layout)
        with self._lock:
            self._check()
            self._layout=state
            self._clocks.clear()
            self._scenarios.clear()
            self._edges.clear()
            self._generation+=1
            return self._generation

    def set_research_view(self,lab_id,panel_id,*,as_of=None,scenario=None):
        with self._lock:
            self._check()
            key=(lab_id,panel_id)
            result=_resolve_validated(self._layout,lab_id,panel_id,as_of,scenario)
            if self._authorize(self._owner,deepcopy(result)) is not True:
                raise PermissionError("Research view unavailable")
            self._clocks[key]=result["as_of"]
            self._scenarios[key]=result["scenario"]
            self._generation+=1
            return self.subscribe(lab_id,panel_id)

    def link_dependency(self,lab_id,consumer,producer):
        """A consumer may reference a producer in the same Lab, never itself."""
        with self._lock:
            self._check()
            a=self._resolve(lab_id,consumer)
            b=self._resolve(lab_id,producer)
            if a["source"]=="explicit_only" or b["source"]=="explicit_only":
                raise ValueError("Notebook requires explicit immutable references")
            if consumer==producer:
                raise ValueError("Cyclic research dependency")
            edges={k:set(v) for k,v in self._edges.items()}
            key=(lab_id,consumer)
            edges.setdefault(key,set()).add((lab_id,producer))
            def reaches(current,target,seen):
                if current==target:return True
                if current in seen:return False
                seen.add(current)
                return any(reaches(x,target,seen) for x in edges.get(current,()))
            if reaches((lab_id,producer),key,set()):
                raise ValueError("Cyclic research dependency")
            self._edges=edges
            self._generation+=1

    def dependency(self,consumer_ticket,producer):
        with self._lock:
            self.read(consumer_ticket)
            key=(consumer_ticket.lab_id,consumer_ticket.panel_id)
            if (consumer_ticket.lab_id,producer) not in self._edges.get(key,()):
                raise PermissionError("Explicit dependency required")
            return self.subscribe(consumer_ticket.lab_id,producer)

    def invalidate(self):
        with self._lock:
            self._check()
            self._generation+=1

    def close(self):
        with self._lock:
            self._closed=True
            self._generation+=1
            self._layout=None
            self._clocks.clear()
            self._scenarios.clear()
            self._edges.clear()
