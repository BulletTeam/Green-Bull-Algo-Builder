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


def read_central_source(reader,scope,*,long_policy=None):
    """Canonical source receipt and generation from one retained archive read."""
    scope=_scope(scope)
    witnessed=_WitnessedReader(reader,scope)
    options={}
    if long_policy is not None:
        from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
        if type(long_policy) is not LongInputPolicy:
            raise ValueError("invalid internal long source policy")
        options=dict(partition_days=long_policy.partition_days,long_policy=long_policy)
    data,receipt=read_partitioned_saved_history(witnessed,scope,typed_source=True,
                                               experimental_stream_typed=True,**options)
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
                            capacity_admitted,max_rows,max_series,payload_budget,frame_budget,long_policy=None):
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
    if long_policy is not None:
        from .backtest_long_saved_policy import LongSavedBacktestPolicy
        if (type(long_policy) is not LongSavedBacktestPolicy or max_rows!=long_policy.input.max_raw_option_rows or
                max_series!=long_policy.input.max_series or payload_budget!=long_policy.max_model_payload_bytes or
                frame_budget!=long_policy.max_model_frames):
            raise ValueError("internal long snapshot budget differs from trusted policy")
    binding=_binding(workspace,owner,strategy_id,snapshot_hash,scope,engine)
    if long_policy is None:
        data,receipt=read_central_source(reader,scope)
    else:
        data,receipt=read_central_source(reader,scope,long_policy=long_policy.input)
        receipt=dict(receipt,long_input_policy=long_policy.receipt()["input"])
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


def snapshot_coverage_contract(owner,saved,prepared,*,archive_end,long_policy=None,explicit_scope=None):
    """Exact metadata-only central source/coverage contract, no evaluator.

    Default warm saved Backtest retains its old derived cutoff and open-edge
    requirement. Only explicitly trusted long-job scope admits fully
    reviewed closed endpoints, without trimming or inventing sessions.
    """
    from datetime import datetime,timedelta
    from desk_auth import Denied
    if type(prepared) is not PreparedSourceSnapshot or type(archive_end) is not str:
        raise ValueError("explicit prepared central Backtest cutoff required")
    today=datetime.now(builder_history.IST).date()
    cutoff=date.fromisoformat(archive_end)
    general=saved["settings"]["general"]
    lower=date.fromisoformat(general["from"]) if general.get("from") else None
    upper=date.fromisoformat(general["to"]) if general.get("to") else None
    if cutoff.isoformat()!=archive_end or cutoff>=today or (lower and cutoff<lower) or (upper and cutoff>upper):
        raise Denied("archive_coverage_changed")
    calendar_cap=builder_history.MAX_DAYS
    max_rows,max_series,max_payload=builder_history.MAX_OPTION_ROWS,builder_history.MAX_CONTRACTS,store.MAX_PAYLOAD
    if long_policy is not None:
        from .backtest_long_saved_policy import LongSavedBacktestPolicy
        if type(long_policy) is not LongSavedBacktestPolicy:
            raise ValueError("internal long saved Backtest policy required")
        calendar_cap=long_policy.input.calendar_days
        max_rows,max_series=long_policy.input.max_raw_option_rows,long_policy.input.max_series
        max_payload=long_policy.max_model_payload_bytes
    if explicit_scope is None:
        first=cutoff-timedelta(days=calendar_cap-1)
        if lower is not None:first=max(first,lower)
        scope=dict(instrument=saved["instrument"],first=first.isoformat(),last=archive_end)
    else:
        if long_policy is None:
            raise ValueError("explicit long window requires trusted long policy")
        scope=_scope(explicit_scope)
        first,last=authority._scope(scope["instrument"],scope["first"],scope["last"])
        if (scope["instrument"]!=saved["instrument"] or last!=cutoff or
                (last-first).days>=calendar_cap or (lower and first<lower) or (upper and last>upper)):
            raise Denied("archive_coverage_changed")
    receipt,binding=prepared.receipt,prepared.binding
    manifest=prepared.published.manifest
    if ((long_policy is None and "long_input_policy" in receipt) or
            (long_policy is not None and (receipt.get("long_input_policy")!=long_policy.receipt()["input"] or
                manifest.payload_bytes>long_policy.max_model_payload_bytes or
                len(manifest.spot_frames)+sum(len(s.frames) for s in manifest.series)>long_policy.max_model_frames))):
        raise Denied("archive_coverage_changed")
    codec.encode_model_snapshot(manifest,receipt,binding)
    generation=_generation(receipt,binding)
    reviewed=receipt["reviewed_open_dates"]
    if explicit_scope is not None:
        # Every calendar date, including reviewed closed endpoints, must
        # carry exact EQ/FNO receipt evidence. Do not silently trim a job.
        evidence=receipt.get("calendar_evidence")
        expected_dates={(first+timedelta(days=i)).isoformat() for i in range((cutoff-first).days+1)}
        authority._validate_expected(generation)
        if (receipt.get("calendar_verified") is not True or receipt.get("gaps")!=[]
                or type(evidence) is not dict or set(evidence)!=expected_dates
                or any(type(v) not in (list,tuple) or len(v)!=2 or
                       not all(codec._hash_valid(x) for x in v) for v in evidence.values())
                or type(reviewed) is not list or not reviewed
                or reviewed!=sorted(set(reviewed)) or not set(reviewed).issubset(expected_dates)
                or any(receipt.get("scope",{}).get(k)!=v for k,v in scope.items())):
            raise Denied("archive_coverage_changed")
    if (any(binding.get(k)!=v for k,v in scope.items()) or
            binding.get("owner_id")!=str(owner) or binding.get("strategy_id")!=saved["strategy_id"] or
            binding.get("snapshot_hash")!=saved["snapshot_hash"] or
            (explicit_scope is None and (reviewed[0]!=scope["first"] or reviewed[-1]!=scope["last"])) or
            not 1<=len(reviewed)<=calendar_cap or
            receipt["option_rows"]>max_rows or receipt["option_contracts"]>max_series):
        raise Denied("archive_coverage_changed")
    coverage=dict(owner_id=str(owner),strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
        instrument=saved["instrument"],engine_calendar_cap=calendar_cap,
        checked_first=scope["first"],checked_last=scope["last"],
        same_day_archive="publication_unverified",execution_eligible=False,live_orders_enabled=False,
        archive_end=archive_end,archive_source="existing_archive",state="verified",reason=None,
        through_date=reviewed[-1],max_days=len(reviewed),covered_dates=list(reversed(reviewed)),
        spot_source=receipt["scope"]["spot_source"],dataset_sha256=receipt["dataset_sha256"],
        source_generation=generation,model_snapshot_sha256=manifest.seal_sha256,
        snapshot_receipt_sha256=manifest.receipt_sha256,snapshot_binding_sha256=manifest.binding_sha256,
        model_sha256=manifest.model_sha256,engine_sha256=binding["engine_sha256"])
    if long_policy is not None:coverage["long_policy"]=long_policy.receipt()
    coverage["coverage_token"]=builder_history.digest(coverage)
    return coverage,scope,reviewed,(max_rows,max_series,max_payload),today


def saved_snapshot_availability(reader,workspace,owner,saved,prepared,*,archive_end,
                                full_window_request=None,retain_completed=None,long_policy=None,
                                explicit_scope=None):
    """Use exact checked metadata, then run the existing evaluator once."""
    from desk_auth import Denied
    import sys
    coverage,scope,reviewed,limits,today=snapshot_coverage_contract(owner,saved,prepared,
        archive_end=archive_end,long_policy=long_policy,explicit_scope=explicit_scope)
    max_rows,max_series,max_payload=limits
    receipt,binding=prepared.receipt,prepared.binding
    generation=_generation(receipt,binding)
    if full_window_request is not None:
        days,token=full_window_request
        if days>len(reviewed):raise Denied("backtest_duration_exceeds_archive")
        if token!=coverage["coverage_token"]:raise Denied("archive_coverage_changed")
        if days!=len(reviewed):raise Denied("paged_full_window_required")
        if not callable(retain_completed):raise ValueError("snapshot completed retention required")
    builder=str(Path(__file__).resolve().parents[3]/"builder")
    if builder not in sys.path:sys.path.insert(0,builder)
    import algo_builder as engine
    required={leg.get("opt",case.get("opt","CE"))
              for case in saved["settings"]["cases"] if case.get("on",True)
              for leg in case.get("legs") or (case,)}
    if not required or not required.issubset({"CE","PE"}):
        raise Denied("archive_coverage_changed")

    def load_model():
        D=load_current_source_snapshot(reader,workspace,owner,receipt,binding,engine,
            max_rows=max_rows,max_series=max_series,max_payload_bytes=max_payload)
        # Exact whole-session option right and expiry-day evidence, derived
        # from the verified model's unique nominal-minute series. Presence of
        # an arbitrary CE/PE observation is not a complete session.
        rights,expiry_dates={},set()
        for key in D.opt:
            days,counts=engine.np.unique(D.opt[key][0]//1440,return_counts=True)
            for day,n in zip(days,counts):
                stamp=engine.day_str(int(day))
                expiry_dates.add((key[0],stamp))
                if n==375:rights.setdefault(stamp,set()).add(key[1])
        if any(not required.issubset(rights.get(day,set())) for day in reviewed):
            raise Denied("archive_coverage_unavailable")
        return D,receipt,expiry_dates

    kwargs=dict(load_verified_snapshot=load_model)
    if long_policy is not None:kwargs["long_policy"]=long_policy
    if full_window_request is not None:
        kwargs.update(capture_report=True,
            retain_completed=lambda result,render:retain_completed(coverage,result,render))
    proof=builder_history.run_saved_backtest(reader,saved,scope,today=today,**kwargs)
    completed=(proof.get("summary") if long_policy is not None and full_window_request is not None else proof)
    if type(completed) is not dict or completed.get("backtest_performed") is not True:
        raise Denied("archive_coverage_unavailable")
    if full_window_request is not None:
        # Publication is guarded by the caller's paged store final commit.
        coverage["_full_window_candidate"]=proof
    else:
        # Preview returns an actual engine-backed proof only if the source
        # and active identity still match after model evaluation.
        with authority.publication_guard(reader,generation):
            if _binding(workspace,owner,saved["strategy_id"],saved["snapshot_hash"],scope,engine)!=binding:
                raise Denied("archive_coverage_changed")
    return coverage
