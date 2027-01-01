"""Internal central-source snapshot pipeline with point-in-time freshness.

No public Backtest selector, cap change, actual provider, private archive
fallback or production admission. Caller must explicitly supply a trusted
owner identity and independently admitted storage capacity/budgets.
"""
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path

from ..database import backtest_source_generation as authority, builder_history
from . import backtest_model_snapshot as codec, pg_backtest_model_snapshots as store
from .backtest_partition_input import read_partitioned_saved_history
from .backtest_model_rebuild import rebuild_verified_model
from .revision_review import owned_revision


class _WitnessedReader:
    """Capture generation before the existing exact reader transaction returns.

    The actual reader opens and owns the repeatable snapshot; this wrapper
    neither issues a separate archive query nor changes reader privileges.
    A second transaction would make this witness ambiguous and is refused.
    """
    service="reader"

    def __init__(self,pool,scope):
        if pool is None or pool.service!="reader":
            raise ValueError("central market reader required")
        self.pool,self.scope=pool,dict(scope)
        self.started=False
        self.witness=None

    @contextmanager
    def transaction(self):
        if self.started:raise ValueError("multiple transactions in central source proof")
        self.started=True
        with self.pool.transaction() as c:
            yield c
            self.witness=authority.capture(c,**self.scope)


def _engine_sha(engine):
    try:return sha256(Path(engine.__file__).read_bytes()).hexdigest()
    except (OSError,TypeError,AttributeError):
        raise ValueError("engine identity unavailable") from None


def _binding(workspace,owner,strategy_id,snapshot_hash,scope,engine):
    with workspace.workspace(owner) as c:
        saved=owned_revision(c,owner,strategy_id,snapshot_hash)
    if saved["instrument"]!=scope["instrument"]:
        raise ValueError("central source instrument differs from saved strategy")
    general=saved["settings"]["general"]
    if general.get("secondary_index"):
        raise ValueError("secondary index is research only")
    first,last=date.fromisoformat(scope["first"]),date.fromisoformat(scope["last"])
    if ((general.get("from") and first<date.fromisoformat(general["from"])) or
            (general.get("to") and last>date.fromisoformat(general["to"]))):
        raise ValueError("central source window outside saved revision")
    return dict(owner_id=str(owner),strategy_id=saved["strategy_id"],
                snapshot_hash=saved["snapshot_hash"],engine_sha256=_engine_sha(engine),**scope)


def _scope(body):
    if type(body) is not dict or set(body)!={"instrument","first","last"}:
        raise ValueError("exact central source window required")
    return dict(body)


def read_central_source(reader,scope):
    """Canonical source receipt and generation from one retained archive read."""
    scope=_scope(scope)
    witnessed=_WitnessedReader(reader,scope)
    data,receipt=read_partitioned_saved_history(witnessed,scope,typed_source=True,
                                               experimental_stream_typed=True)
    if (data is None or witnessed.witness is None or receipt.get("state")!="stored_history" or
            receipt.get("calendar_verified") is not True or receipt.get("gaps")!=[]):
        raise ValueError("exact central source history unavailable")
    # Generation is stored alongside, never substituted for the original
    # authoritative dataset SHA. Both are covered by the exact receipt hash.
    return data,dict(receipt,source_generation=witnessed.witness)


def _generation(receipt,binding):
    witness=receipt.get("source_generation")
    if type(witness) is not dict or any(witness.get(k)!=binding[k] for k in
                                       ("instrument","first","last")):
        raise ValueError("snapshot central generation witness missing")
    return witness


@dataclass(frozen=True)
class PreparedSourceSnapshot:
    receipt:dict
    binding:dict
    published:store.PublishedModel


def prepare_source_snapshot(reader,workspace,owner,strategy_id,snapshot_hash,scope,engine,*,
                            capacity_admitted,max_rows,max_series,payload_budget,frame_budget):
    """Build/store exact central model, publish under short source guard.

    A point-in-time guarded core commit is not a distributed crash-atomic
    transaction. Interrupted/unpublished attempts remain private and charged
    to the existing explicit quota until authorized maintenance.
    """
    scope=_scope(scope)
    if (capacity_admitted is not True or
            any(type(n) is not int or n<1 for n in
                (max_rows,max_series,payload_budget,frame_budget)) or
            payload_budget>store.MAX_PAYLOAD or frame_budget>store.MAX_FRAMES):
        raise ValueError("model snapshot admission unavailable")
    binding=_binding(workspace,owner,strategy_id,snapshot_hash,scope,engine)
    data,receipt=read_central_source(reader,scope)
    generation=_generation(receipt,binding)
    if receipt["option_rows"]>max_rows or receipt["option_contracts"]>max_series:
        raise ValueError("model exceeds admitted rebuild budget")
    # Uses the existing typed central model. No alternate evaluator.
    model=builder_history.builder_input(data,engine,compressed_prices=True,
                                        typed_series=data["_typed_series"])
    expected=engine.replay_dataset_digest(model)
    with authority.publication_guard(reader,generation):
        existing=store.get_published(workspace,owner,receipt,binding)
    if existing is not None:
        if existing.manifest.model_sha256!=expected:
            raise ValueError("existing snapshot differs from independently built model")
        return PreparedSourceSnapshot(receipt,binding,existing)
    attempt=store.begin(workspace,owner,receipt,binding,expected,payload_budget=payload_budget,
                        frame_budget=frame_budget,capacity_admitted=capacity_admitted)
    pending=[]
    def flush():
        if pending:
            store.append_frames(workspace,owner,attempt,receipt,binding,pending)
            pending.clear()
    def stage(frame,payload):
        if frame.ordinal>=frame_budget:raise ValueError("model frame budget exceeded")
        pending.append((frame,payload))
        if len(pending)==store.PAGE:flush()
    manifest=codec.stage_model_snapshot(model,receipt,binding,expected,stage,pending.clear,
                max_rows=max_rows,max_series=max_series,max_payload_bytes=payload_budget)
    flush()
    store.freeze(workspace,owner,attempt,receipt,binding,manifest)
    # Existing store verifies frozen frames before calling recheck_receipt.
    # Acquire the market guard there (not during model build/frame verification)
    # and hold it until the short core publication transaction returns/commits.
    with ExitStack() as guards:
        def recheck():
            guards.enter_context(authority.publication_guard(reader,generation))
            if binding!=_binding(workspace,owner,strategy_id,snapshot_hash,scope,engine):
                raise ValueError("snapshot saved/engine binding changed")
            return receipt
        published=store.publish(workspace,owner,attempt,receipt,binding,recheck_receipt=recheck)
    return PreparedSourceSnapshot(receipt,binding,published)


def load_current_source_snapshot(reader,workspace,owner,receipt,binding,engine,*,
                                 max_rows,max_series,max_payload_bytes):
    """Bounded no-archive-rescan reuse; recheck generation before and after.

    The caller supplies a retained authoritative receipt, never client flags.
    Store exact lookup prevents arbitrary receipts from matching a seal.
    The returned model is not an execution grant or perpetual freshness proof:
    final report publication must obtain its own current guarded commit.
    """
    generation=_generation(receipt,binding)
    scope={k:binding[k] for k in ("instrument","first","last")}
    def current_witness():
        with authority.publication_guard(reader,generation):
            current=_binding(workspace,owner,binding["strategy_id"],binding["snapshot_hash"],scope,engine)
            if current!=binding:
                raise ValueError("snapshot saved/engine binding changed")
            return receipt,current
    with authority.publication_guard(reader,generation):
        current=_binding(workspace,owner,binding["strategy_id"],binding["snapshot_hash"],scope,engine)
        if current!=binding:
            raise ValueError("snapshot saved/engine binding changed")
        published=store.get_published(workspace,owner,receipt,binding)
    if published is None:raise ValueError("current central model snapshot not published")
    return rebuild_verified_model(engine,published.manifest,published.fetch_frame,
        current_witness=current_witness,expected_model_sha256=published.manifest.model_sha256,
        max_rows=max_rows,max_series=max_series,max_payload_bytes=max_payload_bytes)
