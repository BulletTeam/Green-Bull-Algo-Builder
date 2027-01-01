"""Private PostgreSQL backing for version-1 central Backtest model snapshots.

No public route/default/cap change. Only trusted server callers may supply the
current independently authoritative raw archive receipt and engine binding.
Only trusted server code can access these SQL tables through the workspace pool;\nRLS enforces owner and attempt boundaries, not arbitrary SQL-level model verification.\nThis store does not establish freshness across gb_market and gb_core; callers
must re-prove current receipt before every reuse. Default quota is disabled.
"""
from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import text

from . import backtest_model_snapshot as codec
from .pg_strategy_library import lock_active_revision

MAX_PAYLOAD = 128 * 1024 * 1024
MAX_FRAMES = 8192
PAGE = 32
_MAX_BATCH_BYTES = PAGE * codec.MAX_FRAME_PACKED

_ATTEMPTS = "gb_private.model_snapshot_attempts"
_FRAMES = "gb_private.model_snapshot_frames"
_FROZEN = "gb_private.model_snapshot_frozen"
_SEALS = "gb_private.model_snapshot_seals"


def _q(c, sql, **params):
    return c.execute(text(sql), params)


def _hash(value):
    return sha256(value).hexdigest()


def _identity(owner, receipt, binding, expected=None):
    if not isinstance(owner, UUID) or type(binding) is not dict or binding.get("owner_id") != str(owner):
        raise ValueError("model snapshot owner scope mismatch")
    rb, bb, _ = codec._bind(receipt, binding)
    if expected is not None and not codec._hash_valid(expected):
        raise ValueError("invalid independent model digest")
    return dict(u=owner, sid=UUID(binding["strategy_id"]),
                rev=binding["snapshot_hash"], eng=binding["engine_sha256"],
                src=receipt["dataset_sha256"], rh=_hash(rb), bh=_hash(bb),
                inst=binding["instrument"], first=binding["first"], last=binding["last"],
                ver=codec.VERSION, model=expected)


def _key(alias="s"):
    return f"""{alias}.owner_id=:u AND {alias}.strategy_id=:sid
        AND {alias}.revision_hash=:rev AND {alias}.engine_hash=:eng
        AND {alias}.source_hash=:src AND {alias}.receipt_hash=:rh
        AND {alias}.instrument=:inst AND {alias}.first_day=CAST(:first AS date)
        AND {alias}.last_day=CAST(:last AS date) AND {alias}.codec_version=:ver"""


def _lock_revision(c, p):
    lock_active_revision(c, p["u"], p["sid"], p["rev"], instrument=p["inst"])


def _scope_attempt(c, attempt):
    if not isinstance(attempt, UUID):
        raise ValueError("invalid snapshot attempt")
    _q(c,"SELECT set_config('gb.model_snapshot_attempt_id',:attempt,true)",attempt=str(attempt))


def _attempt(c, p, attempt):
    if not isinstance(attempt, UUID):
        raise ValueError("invalid snapshot attempt")
    row = _q(c, f"""SELECT attempt_id,model_hash,binding_hash,payload_budget,frame_budget
            FROM {_ATTEMPTS} s WHERE s.attempt_id=:a AND {_key()}""",
            a=attempt, **p).mappings().first()
    if row is None or row["binding_hash"] != p["bh"] or (
            p["model"] is not None and row["model_hash"] != p["model"]):
        raise ValueError("snapshot attempt witness mismatch")
    return row


def _sealed(c,p):
    row = _q(c, f"""SELECT s.attempt_id,s.seal_hash,a.binding_hash,a.model_hash,f.manifest
        FROM {_SEALS} s JOIN {_ATTEMPTS} a USING(owner_id,attempt_id)
        JOIN {_FROZEN} f USING(owner_id,attempt_id)
        WHERE {_key()}""", **p).mappings().first()
    if row is not None and (row["binding_hash"] != p["bh"] or
            (p["model"] is not None and row["model_hash"] != p["model"])):
        raise ValueError("snapshot publication conflict")
    return row


def begin(pool, owner, receipt, binding, expected_model_sha256, *,
          payload_budget, frame_budget, capacity_admitted):
    """Reserve an unpublished attempt; admission must be independently checked.

    Database quota protects aggregate reservation even under concurrency.
    Capacity admission is a trusted server preflight, never a client flag.
    No default automatic staging or capacity increase is performed here.
    """
    p = _identity(owner, receipt, binding, expected_model_sha256)
    if (not codec._hash_valid(expected_model_sha256) or capacity_admitted is not True
            or type(payload_budget) is not int or not 1 <= payload_budget <= MAX_PAYLOAD
            or type(frame_budget) is not int or not 1 <= frame_budget <= MAX_FRAMES):
        raise ValueError("model storage admission or budget unavailable")
    attempt = uuid4()
    with pool.workspace(owner) as c:
        _lock_revision(c,p)
        if _sealed(c,p) is not None:
            raise ValueError("snapshot already published; use exact lookup")
        _scope_attempt(c,attempt)
        _q(c, f"""INSERT INTO {_ATTEMPTS}(owner_id,attempt_id,strategy_id,revision_hash,engine_hash,
            source_hash,receipt_hash,binding_hash,model_hash,codec_version,instrument,
            first_day,last_day,payload_budget,frame_budget)
            VALUES(:u,:a,:sid,:rev,:eng,:src,:rh,:bh,:model,:ver,:inst,
            CAST(:first AS date),CAST(:last AS date),:budget,:frames)""",
            a=attempt,budget=payload_budget,frames=frame_budget,**p)
    return attempt


def append_frames(pool, owner, attempt, receipt, binding, frames):
    """Append a bounded, contiguous batch; no overwrite or duplicate append."""
    p = _identity(owner, receipt, binding)
    if (type(frames) not in (tuple,list) or not 1 <= len(frames) <= PAGE):
        raise ValueError("snapshot frame batch exceeds bound")
    rows=[]
    total=0
    for frame, payload in frames:
        if (not isinstance(frame,codec.ModelFrame) or type(frame.ordinal) is not int or
                not 0<=frame.ordinal<MAX_FRAMES or type(payload) is not bytes or
                not 0<len(payload)<=codec.MAX_FRAME_PACKED or
                len(payload)!=frame.packed_bytes or _hash(payload)!=frame.packed_sha256):
            raise ValueError("invalid packed model frame")
        if rows and frame.ordinal!=rows[-1]["ordinal"]+1:
            raise ValueError("noncontiguous snapshot frame batch")
        total+=len(payload)
        rows.append(dict(u=owner,a=attempt,ordinal=frame.ordinal,payload=payload,h=frame.packed_sha256))
    if total>_MAX_BATCH_BYTES:
        raise ValueError("snapshot frame batch exceeds byte budget")
    with pool.workspace(owner) as c:
        _scope_attempt(c,attempt)
        _attempt(c,p,attempt)
        c.execute(text(f"""INSERT INTO {_FRAMES}(owner_id,attempt_id,ordinal,payload,packed_sha256)
            VALUES(:u,:a,:ordinal,:payload,:h)"""),rows)


def freeze(pool, owner, attempt, receipt, binding, manifest):
    """Persist canonical metadata and permanently close frame appends.

    This is not publication or independent verification yet.
    """
    p = _identity(owner, receipt, binding, manifest.model_sha256)
    raw=codec.encode_model_snapshot(manifest,receipt,binding)
    count=len(manifest.spot_frames)+sum(len(s.frames) for s in manifest.series)
    if count>MAX_FRAMES or manifest.payload_bytes>MAX_PAYLOAD:
        raise ValueError("snapshot manifest storage budget exceeded")
    with pool.workspace(owner) as c:
        _scope_attempt(c,attempt)
        row=_attempt(c,p,attempt)
        if count>row["frame_budget"] or manifest.payload_bytes>row["payload_budget"]:
            raise ValueError("snapshot exceeds admitted attempt budget")
        previous=_q(c,f"""SELECT manifest FROM {_FROZEN}
            WHERE owner_id=:u AND attempt_id=:a""",u=owner,a=attempt).scalar_one_or_none()
        if previous is not None:
            if bytes(previous)!=raw:
                raise ValueError("conflicting snapshot freeze")
            return
        _q(c,f"""INSERT INTO {_FROZEN}(owner_id,attempt_id,manifest,manifest_sha256,seal_hash,payload_bytes,frame_count)
            VALUES(:u,:a,:m,:h,:seal,:n,:count)""",u=owner,a=attempt,m=raw,h=_hash(raw),
            seal=manifest.seal_sha256,n=manifest.payload_bytes,count=count)


class _PageReader:
    """One fixed, bounded frame page resident, each read a short transaction."""
    def __init__(self,pool,owner,attempt,*,published):
        self.pool,self.owner,self.attempt=pool,owner,attempt
        self.published=published
        self.page={}
        self.start=None

    def __call__(self,ordinal):
        if type(ordinal) is not int or not 0<=ordinal<MAX_FRAMES:
            raise ValueError("invalid snapshot frame ordinal")
        start=(ordinal//PAGE)*PAGE
        if start!=self.start:
            seal=_SEALS if self.published else _FROZEN
            with self.pool.workspace(self.owner) as c:
                if not self.published:
                    _scope_attempt(c,self.attempt)
                rows=_q(c,f"""SELECT f.ordinal,f.payload FROM {_FRAMES} f
                    JOIN {seal} s USING(owner_id,attempt_id)
                    WHERE f.owner_id=:u AND f.attempt_id=:a AND f.ordinal>=:lo AND f.ordinal<:hi
                    ORDER BY f.ordinal LIMIT {PAGE}""",
                    u=self.owner,a=self.attempt,lo=start,hi=start+PAGE).all()
            page={k:bytes(v) for k,v in rows}
            if len(page)!=len(rows) or len(page)>PAGE or sum(map(len,page.values()))>_MAX_BATCH_BYTES:
                raise ValueError("invalid stored model frame page")
            self.page,self.start=page,start
        try:
            return self.page[ordinal]
        except KeyError as exc:
            raise ValueError("stored model frame missing") from exc


def _decode(row, receipt, binding):
    manifest=codec.decode_model_snapshot(bytes(row["manifest"]),receipt,binding)
    if row["seal_hash"]!=manifest.seal_sha256 or row["model_hash"]!=manifest.model_sha256:
        raise ValueError("stored model manifest evidence mismatch")
    return manifest


@dataclass(frozen=True)
class PublishedModel:
    attempt_id: UUID
    manifest: codec.ModelSnapshot
    fetch_frame: object


def publish(pool,owner,attempt,receipt,binding,*,recheck_receipt):
    """Verify frozen stored payload independently, then atomically publish.

    recheck_receipt MUST return a new authoritative receipt from the central
    raw archive path (or equivalent independently proved immutable witness).
    Never derive it from typed frames; separate database snapshots cannot be
    linearized by this core transaction. This proves only that exact witness.
    """
    if not callable(recheck_receipt):
        raise ValueError("independent current archive verification required")
    p=_identity(owner,receipt,binding)
    with pool.workspace(owner) as c:
        _scope_attempt(c,attempt)
        a=_attempt(c,p,attempt)
        _lock_revision(c,p)
        row=_q(c,f"""SELECT f.manifest,f.seal_hash,a.model_hash FROM {_FROZEN} f
            JOIN {_ATTEMPTS} a USING(owner_id,attempt_id)
            WHERE f.owner_id=:u AND f.attempt_id=:a""",u=owner,a=attempt).mappings().first()
        if row is None:
            raise ValueError("unfrozen model attempt")
        manifest=_decode(row,receipt,binding)
    # No long owner transaction or full payload in memory.
    actual=codec.verify_model_snapshot(manifest,receipt,binding,
            _PageReader(pool,owner,attempt,published=False))
    if actual!=a["model_hash"]:
        raise ValueError("independent stored model digest mismatch")
    current=recheck_receipt()
    fresh=_identity(owner,current,binding,actual)
    if fresh["rh"]!=p["rh"] or fresh["src"]!=p["src"]:
        raise ValueError("current central archive receipt changed")
    with pool.workspace(owner) as c:
        _scope_attempt(c,attempt)
        _lock_revision(c,fresh)
        _attempt(c,fresh,attempt)
        _q(c,f"""INSERT INTO {_SEALS}(owner_id,attempt_id,strategy_id,revision_hash,instrument,
            first_day,last_day,source_hash,receipt_hash,engine_hash,codec_version,seal_hash)
            VALUES(:u,:a,:sid,:rev,:inst,CAST(:first AS date),CAST(:last AS date),
            :src,:rh,:eng,:ver,:seal) ON CONFLICT DO NOTHING""",
            a=attempt,seal=manifest.seal_sha256,**fresh)
        row=_sealed(c,fresh)
        if row is None or row["seal_hash"]!=manifest.seal_sha256:
            raise ValueError("snapshot publication conflict")
        persisted=_decode(row,current,binding)
        winner=row["attempt_id"]
    return PublishedModel(winner,persisted,_PageReader(pool,owner,winner,published=True))


def get_published(pool,owner,current_receipt,binding):
    """Exact lookup after fresh external source proof. No stale fallback."""
    p=_identity(owner,current_receipt,binding)
    with pool.workspace(owner) as c:
        _lock_revision(c,p)
        row=_sealed(c,p)
        if row is None:
            return None
        manifest=_decode(row,current_receipt,binding)
        attempt=row["attempt_id"]
    return PublishedModel(attempt,manifest,_PageReader(pool,owner,attempt,published=True))
