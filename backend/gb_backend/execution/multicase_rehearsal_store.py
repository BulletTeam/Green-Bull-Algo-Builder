"""Isolated PostgreSQL transaction adapter for synthetic multicase rehearsal.

The database and role names are deliberately distinct from every GB runtime
pool; both are required before *any* table access. The DDL is only in the
disposable CI fixture. This adapter has no API, production migration,
broker I/O, live claim or execution authority. The same exact owner/account/
run/revision scope and command version are required on every operation.
"""
from dataclasses import dataclass
from uuid import UUID
import json
from sqlalchemy import text
from .multicase_model_rehearsal import (MulticaseModelRehearsal,MAX_JOURNAL_BYTES,MAX_OPERATIONS,
                                       _canonical,_digest,_uuid)
from .priority_order_worker import SimulationEvent

FIXTURE_DATABASE="gb_rehearsal_fixture"
FIXTURE_ROLE="gb_rehearsal_fixture_runtime"
ZERO="0"*64


class RehearsalConflict(ValueError):
    """Version, command identity, scope or journal integrity conflict."""


@dataclass(frozen=True)
class RehearsalBinding:
    owner: UUID
    account: UUID
    run_id: UUID
    strategy_id: UUID
    revision: str
    scope_sha256: str

    def __post_init__(self):
        if not all(isinstance(v,UUID) for v in (self.owner,self.account,self.run_id,self.strategy_id)):
            raise ValueError("invalid fixture scope")
        for v in (self.revision,self.scope_sha256):
            if not isinstance(v,str) or len(v)!=64 or any(c not in "0123456789abcdef" for c in v):
                raise ValueError("invalid fixture digest")

    @classmethod
    def from_scope(cls,scope):
        MulticaseModelRehearsal(**scope)  # Validate exact immutable input.
        return cls(*(_uuid(scope[k]) for k in ("owner","account","run_id","strategy_id")),
                   scope["revision"],_digest(scope))

    def check(self,scope):
        if self!=self.from_scope(scope):raise RehearsalConflict("fixture scope conflict")

    def restore(self,body,*,recover_pending):
        return MulticaseModelRehearsal.restore(_canonical(dict(body=body,sha256=_digest(body))),
            expected_owner=str(self.owner),expected_account=str(self.account),expected_run=str(self.run_id),
            expected_revision=self.revision,expected_scope_sha256=self.scope_sha256,recover_pending=recover_pending)


def _q(c,sql,**args):return c.execute(text(sql),args)


def _exact_json(raw):
    # PostgreSQL jsonb can normalize signed zero and exponent notation.
    # The fixture journal commits exact canonical JSON text, not re-rendered
    # jsonb, because those byte-level differences invalidate a pinned digest.
    if not isinstance(raw,str):raise RehearsalConflict("fixture canonical evidence unavailable")
    try:value=json.loads(raw)
    except (ValueError,TypeError):raise RehearsalConflict("fixture invalid canonical evidence") from None
    if _canonical(value)!=raw:raise RehearsalConflict("fixture noncanonical evidence")
    return value


class RehearsalStore:
    def __init__(self,binding):
        if not isinstance(binding,RehearsalBinding):raise ValueError("typed fixture binding required")
        self.binding=binding

    def _guard(self,c):
        if not c.in_transaction():raise RehearsalConflict("fixture transaction required")
        row=_q(c,"""SELECT current_database(),current_user,current_setting('gb.rehearsal_owner',true)""").one()
        if tuple(row)!=(FIXTURE_DATABASE,FIXTURE_ROLE,str(self.binding.owner)):
            raise RehearsalConflict("disposable synthetic scope required")

    def _params(self):return dict(owner=self.binding.owner,run=self.binding.run_id)

    def _row(self,c,*,lock=False):
        suffix=" FOR UPDATE" if lock else ""
        row=_q(c,"""SELECT account_id,strategy_id,strategy_revision,scope_sha256,scope,version,op_count,journal_sha256,chain_sha256
                   FROM gb_fixture.rehearsal_runs WHERE owner_id=:owner AND run_id=:run"""+suffix,
                   **self._params()).mappings().first()
        if row is None:raise RehearsalConflict("fixture run unavailable")
        if (row["account_id"]!=self.binding.account or row["strategy_id"]!=self.binding.strategy_id
                or row["strategy_revision"]!=self.binding.revision or row["scope_sha256"]!=self.binding.scope_sha256):
            raise RehearsalConflict("fixture scope conflict")
        row=dict(row);row["scope"]=_exact_json(row["scope"])
        self.binding.check(row["scope"])
        return row

    def create(self,c,scope):
        self._guard(c);self.binding.check(scope)
        body=dict(scope=scope,operations=[])
        _q(c,"""INSERT INTO gb_fixture.rehearsal_runs
              (owner_id,run_id,account_id,strategy_id,strategy_revision,scope_sha256,scope,journal_sha256,chain_sha256)
              VALUES(:owner,:run,:account,:strategy,:revision,:scope_sha,:scope,:journal_sha,:zero)
              ON CONFLICT DO NOTHING""",**self._params(),account=self.binding.account,
              strategy=self.binding.strategy_id,revision=self.binding.revision,scope_sha=self.binding.scope_sha256,
              scope=_canonical(scope),journal_sha=_digest(body),zero=ZERO)
        return self._read(c,self._row(c,lock=True))

    def _body(self,c,row):
        ops=[];chain=ZERO
        count,first,last=_q(c,"""SELECT count(*),min(version),max(version)
              FROM gb_fixture.rehearsal_commands WHERE owner_id=:owner AND run_id=:run""",
              **self._params()).one()
        if count!=row["version"] or (count and (first!=1 or last!=count)):
            raise RehearsalConflict("fixture command version mismatch")
        rows=_q(c,"""SELECT o.ordinal,o.operation,o.operation_sha256,o.prior_chain_sha256,o.chain_sha256,
                          o.intent_ref,o.event_ref,o.command_id,c.command_sha256,c.version AS command_version
                   FROM gb_fixture.rehearsal_operations o
                   JOIN gb_fixture.rehearsal_commands c USING(owner_id,run_id,command_id)
                   WHERE o.owner_id=:owner AND o.run_id=:run ORDER BY o.ordinal LIMIT :limit""",
                   **self._params(),limit=MAX_OPERATIONS+1).mappings().all()
        if len(rows)!=row["op_count"] or len(rows)>MAX_OPERATIONS:
            raise RehearsalConflict("fixture journal count mismatch")
        previous_version=0
        for n,r in enumerate(rows,1):
            op=_exact_json(r["operation"]);op_sha=_digest(op)
            if not isinstance(op,dict) or op.get("kind") not in ("model","reserve","transition","abort"):
                raise RehearsalConflict("fixture invalid operation kind")
            expected=_digest(dict(previous=chain,operation_sha256=op_sha,ordinal=n,
                command_id=str(r["command_id"]),command_sha256=r["command_sha256"],command_version=r["command_version"]))
            intent_ref=_uuid(op["request_id"]) if op["kind"]=="reserve" else None
            event_ref=_uuid(op["event"]["event_id"]) if op["kind"]=="transition" else None
            if (r["ordinal"]!=n or r["operation_sha256"]!=op_sha
                    or r["prior_chain_sha256"]!=chain or r["chain_sha256"]!=expected
                    or r["intent_ref"]!=intent_ref or r["event_ref"]!=event_ref
                    or not max(previous_version,1)<=r["command_version"]<=row["version"]):
                raise RehearsalConflict("fixture journal chain mismatch")
            ops.append(op);chain=expected;previous_version=r["command_version"]
        body=dict(scope=row["scope"],operations=ops)
        if (chain!=row["chain_sha256"] or _digest(body)!=row["journal_sha256"]
                or len(_canonical(body).encode())>MAX_JOURNAL_BYTES):
            raise RehearsalConflict("fixture journal head mismatch")
        return body

    def _receipt(self,inst,version,*,duplicate=False):
        return dict(inst.review(),version=version,duplicate_command=duplicate,
                    durable_fixture_only=True,account_risk_handoff_required=True)

    def _read(self,c,row):
        inst=self.binding.restore(self._body(c,row),recover_pending=False)
        return self._receipt(inst,row["version"])

    def read(self,c):
        self._guard(c)
        # A shared row lock keeps the immutable journal prefix and mutable head
        # at one transaction-visible version during concurrent fixture writes.
        return self._read(c,self._row(c,lock=True))

    def apply(self,c,*,command_id,expected_version,kind,payload):
        self._guard(c)
        if (not isinstance(command_id,UUID) or type(expected_version) is not int
                or not 0<=expected_version<MAX_OPERATIONS or not isinstance(payload,dict)):
            raise ValueError("invalid fixture command")
        cmd=dict(kind=kind,payload=payload,expected_version=expected_version)
        command_sha=_digest(cmd)
        row=self._row(c,lock=True);params=self._params()
        prior=_q(c,"""SELECT command_sha256,receipt,receipt_sha256,version FROM gb_fixture.rehearsal_commands
                     WHERE owner_id=:owner AND run_id=:run AND command_id=:command""",
                     **params,command=command_id).mappings().first()
        if prior is not None:
            if prior["command_sha256"]!=command_sha:raise RehearsalConflict("fixture command identity conflict")
            # Verify current journal integrity even on an idempotent retry.
            self._body(c,row)
            old=_exact_json(prior["receipt"])
            if (not isinstance(old,dict) or _digest(old)!=prior["receipt_sha256"]
                    or type(old.get("version")) is not int or old["version"]!=prior["version"]
                    or old["version"]!=expected_version+1 or old["version"]>row["version"]
                    or old.get("strategy_revision")!=self.binding.revision
                    or old.get("scope_sha256")!=self.binding.scope_sha256
                    or old.get("source")!="canonical_model_synthetic_rehearsal"
                    or old.get("execution_mode")!="paper_rehearsal"
                    or old.get("synthetic_only") is not True
                    or old.get("execution_eligible") is not False or old.get("live_orders_enabled") is not False
                    or old.get("account_risk_verified") is not False
                    or old.get("account_risk_handoff_required") is not True
                    or old.get("durable_fixture_only") is not True or old.get("duplicate_command") is not False):
                raise RehearsalConflict("fixture prior receipt mismatch")
            return dict(old,duplicate_command=True)
        if row["version"]!=expected_version:raise RehearsalConflict("fixture version conflict")
        body=self._body(c,row);inst=self.binding.restore(body,recover_pending=False)
        if kind=="model" and set(payload)=={"snapshot"}:inst.observe_model(payload["snapshot"])
        elif kind=="reserve" and set(payload)=={"request_id"}:inst.reserve_synthetic(payload["request_id"])
        elif kind=="abort" and not payload:inst.abort()
        elif kind=="restart" and not payload:inst=self.binding.restore(body,recover_pending=True)
        elif kind=="event" and set(payload)=={"event"}:
            event=payload["event"]
            inst.record_synthetic(SimulationEvent(**{k:_uuid(v) if k in ("owner","account","request_id","event_id")
                                                    else v for k,v in event.items()}))
        else:raise ValueError("invalid synthetic command")
        updated=json.loads(inst.export_journal())["body"]
        if updated["scope"]!=body["scope"] or updated["operations"][:len(body["operations"])]!=body["operations"]:
            raise RehearsalConflict("fixture journal prefix changed")
        version=expected_version+1
        receipt=self._receipt(inst,version);chain=row["chain_sha256"]
        _q(c,"""INSERT INTO gb_fixture.rehearsal_commands
              (owner_id,run_id,command_id,version,command_sha256,receipt,receipt_sha256)
              VALUES(:owner,:run,:command,:version,:sha,:receipt,:receipt_sha)""",
              **params,command=command_id,version=version,sha=command_sha,receipt=_canonical(receipt),receipt_sha=_digest(receipt))
        for n,op in enumerate(updated["operations"][len(body["operations"]):],len(body["operations"])+1):
            op_sha=_digest(op);new_chain=_digest(dict(previous=chain,operation_sha256=op_sha,ordinal=n,
                command_id=str(command_id),command_sha256=command_sha,command_version=version))
            _q(c,"""INSERT INTO gb_fixture.rehearsal_operations
                  (owner_id,run_id,ordinal,command_id,operation,operation_sha256,prior_chain_sha256,chain_sha256,intent_ref,event_ref)
                  VALUES(:owner,:run,:ordinal,:command,:operation,:op_sha,:prior,:chain,:intent,:event)""",
                  **params,ordinal=n,command=command_id,operation=_canonical(op),op_sha=op_sha,prior=chain,chain=new_chain,
                  intent=_uuid(op["request_id"]) if op["kind"]=="reserve" else None,
                  event=_uuid(op["event"]["event_id"]) if op["kind"]=="transition" else None)
            chain=new_chain
        changed=_q(c,"""UPDATE gb_fixture.rehearsal_runs
                    SET version=:version,op_count=:count,journal_sha256=:journal_sha,chain_sha256=:chain
                    WHERE owner_id=:owner AND run_id=:run AND version=:expected RETURNING version""",
                    **params,version=version,expected=expected_version,count=len(updated["operations"]),
                    journal_sha=_digest(updated),chain=chain).scalar()
        if changed!=version:raise RehearsalConflict("fixture CAS conflict")
        return receipt
