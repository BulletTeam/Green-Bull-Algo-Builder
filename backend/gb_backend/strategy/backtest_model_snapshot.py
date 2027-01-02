"""Pure versioned preprocessed central model artifact; no storage or route.

The caller must obtain an independently authoritative, current source receipt
and owner/strategy/revision/engine binding. Typed model bytes cannot prove the
source digest or current archive freshness. This codec only binds those exact
witnesses, validates the model's own independent engine digest, and stages
bounded frames privately; a future store must verify and commit the seal.
"""
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from hashlib import sha256
import json
import math
import sys
from uuid import UUID
import zlib

import numpy as np


VERSION = 1
MAX_FRAME_ROWS = 2048
MAX_FRAME_PACKED = MAX_FRAME_ROWS * 56 + 1024
MAX_BINDING_BYTES = 4 * 1024 * 1024
MAX_MANIFEST_BYTES = 8 * 1024 * 1024
from .backtest_long_input_policy import MAX_LONG_BACKTEST_CALENDAR_DAYS, MAX_LONG_SERIES_ROWS
MAX_WINDOW_ROWS = MAX_LONG_SERIES_ROWS
_EPOCH = date(1970, 1, 1)
_DTYPES = (np.dtype("int64"),) + (np.dtype("float64"),) * 6


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _hash(value):
    return sha256(value).hexdigest()


def _hash_valid(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _positive(n):
    return type(n) is int and n > 0


def _uuid(value):
    try:
        return type(value) is str and str(UUID(value)) == value
    except (TypeError, ValueError, AttributeError):
        return False


def _day(value):
    if type(value) is not str:
        raise ValueError("invalid snapshot date")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("invalid snapshot date")
    return (parsed-_EPOCH).days


def _bind(receipt, binding):
    # These checks establish exact artifact scope, not receipt authenticity.
    if (type(receipt) is not dict or type(binding) is not dict or
            set(binding) != {"owner_id","strategy_id","snapshot_hash","engine_sha256",
                             "instrument","first","last"} or
            not _uuid(binding["owner_id"]) or not _uuid(binding["strategy_id"]) or
            not _hash_valid(binding["snapshot_hash"]) or not _hash_valid(binding["engine_sha256"]) or
            binding["instrument"] not in ("N50","BN","SEN","FIN") or
            type(receipt.get("scope")) is not dict or receipt.get("state") != "stored_history" or
            receipt.get("calendar_verified") is not True or receipt.get("gaps") != [] or
            receipt.get("source_policy") != "one_complete_spot_archive" or
            receipt.get("execution_eligible") is not False or receipt.get("live") is not False or
            not _hash_valid(receipt.get("dataset_sha256"))):
        raise ValueError("invalid authoritative central source/binding witness")
    scope = receipt["scope"]
    if (any(scope.get(k) != binding[k] for k in ("instrument","first","last")) or
            scope.get("option_archive") != "upstox_option" or
            scope.get("spot_source") not in ("upstox_spot","legacy_gb_spot")):
        raise ValueError("snapshot source scope differs from binding")
    first,last = _day(binding["first"]),_day(binding["last"])
    reviewed = receipt.get("reviewed_open_dates")
    if (not 0 <= last-first < MAX_LONG_BACKTEST_CALENDAR_DAYS or type(reviewed) is not list or not reviewed):
        raise ValueError("invalid snapshot window or reviewed dates")
    days = tuple(_day(value) for value in reviewed)
    if (days != tuple(sorted(set(days))) or not first <= days[0] <= days[-1] <= last or
            type(receipt.get("spot_rows")) is not int or receipt.get("spot_rows") != len(days)*375 or
            not _positive(receipt.get("option_rows")) or not _positive(receipt.get("option_contracts"))):
        raise ValueError("invalid snapshot source observation counts")
    rb,bb = _canonical(receipt),_canonical(binding)
    if len(rb) > MAX_BINDING_BYTES or len(bb) > MAX_BINDING_BYTES:
        raise ValueError("snapshot binding witness exceeds budget")
    return rb,bb,days


@dataclass(frozen=True, slots=True)
class ModelFrame:
    ordinal: int
    offset: int
    rows: int
    columns: int
    raw_bytes: int
    packed_bytes: int
    raw_sha256: str
    packed_sha256: str


@dataclass(frozen=True, slots=True)
class ModelSeries:
    key: tuple
    lot: int
    trade_days: tuple
    rows: int
    frames: tuple


@dataclass(frozen=True, slots=True)
class ModelSnapshot:
    version: int
    byte_order: str
    receipt_json: bytes
    binding_json: bytes
    receipt_sha256: str
    binding_sha256: str
    model_sha256: str
    frame_rows: int
    spot_rows: int
    spot_frames: tuple
    series: tuple
    expiry_lots: tuple
    expiry_ranges: tuple
    payload_bytes: int
    seal_sha256: str


def _seal(manifest):
    metadata = asdict(manifest)
    for key in ("receipt_json","binding_json","seal_sha256"):
        metadata.pop(key)
    return _hash(_canonical(metadata))


def _parts(columns, width):
    if not isinstance(columns, (tuple,list)) or len(columns) != width:
        raise ValueError("invalid snapshot typed columns")
    count = len(columns[0]) if isinstance(columns[0],np.ndarray) and columns[0].ndim == 1 else 0
    if (not 0 < count <= MAX_WINDOW_ROWS or any(not isinstance(a,np.ndarray) or a.ndim != 1 or
            len(a) != count or a.dtype != dtype for a,dtype in zip(columns,_DTYPES))):
        raise ValueError("invalid snapshot typed column shape or dtype")
    times = columns[0]
    if np.any(times[1:] <= times[:-1]):
        raise ValueError("invalid snapshot minute order")
    return count


def _days(times):
    return tuple(int(d) for d in np.unique(times//1440))


def _validate_times(times, reviewed, *, spot=False):
    days = _days(times)
    if not set(days).issubset(reviewed) or np.any((times%1440 < 555)|(times%1440 >= 930)):
        raise ValueError("snapshot rows outside reviewed session")
    if spot and (days != reviewed or len(times) != len(reviewed)*375):
        raise ValueError("snapshot spot session coverage differs")
    return days


def _key_valid(key):
    return (type(key) is tuple and len(key) == 3 and type(key[0]) is int and
            key[1] in ("CE","PE") and type(key[2]) is float and math.isfinite(key[2]) and key[2] > 0)


def _array_digest(digest, array):
    contiguous = np.ascontiguousarray(array)
    digest.update(str((contiguous.shape, contiguous.dtype.str)).encode())
    digest.update(memoryview(contiguous).cast("B"))


def _model_digest(spot, series, read_series, lots, ranges):
    # Exact existing replay_dataset_digest for this central base-1 model;
    # local archive-specific _exact_archive_counts variants are not admitted.
    digest = sha256()
    for a in spot:
        _array_digest(digest,a)
    for descriptor in sorted(series,key=lambda s:s.key):
        digest.update(repr(descriptor.key).encode())
        columns = read_series(descriptor)
        for a in columns[:5]:
            _array_digest(digest,a)
        del columns
    digest.update(b"option-liquidity-v1")
    for descriptor in sorted(series,key=lambda s:s.key):
        digest.update(repr((descriptor.key,1)).encode())
        columns = read_series(descriptor)
        for a in columns[5:]:
            _array_digest(digest,a)
        del columns
    digest.update(repr(sorted((s.key,s.lot) for s in series)).encode())
    digest.update(repr(list(lots)).encode())
    digest.update(repr(list(ranges)).encode())
    return digest.hexdigest()


def stage_model_snapshot(model, receipt, binding, expected_model_sha256,
                         stage_frame, discard_staged, *, max_rows, max_series,
                         max_payload_bytes, frame_rows=MAX_FRAME_ROWS):
    """Stage immutable native typed frames, returning only a complete seal.

    stage_frame must keep bytes private and raise on failures. This helper
    does not publish them; a future authority must verify the staged bytes
    against current receipt/binding before committing the artifact.
    """
    rb,bb,reviewed = _bind(receipt,binding)
    if (not _hash_valid(expected_model_sha256) or not callable(stage_frame) or
            not callable(discard_staged) or not all(_positive(n) for n in
            (max_rows,max_series,max_payload_bytes,frame_rows)) or frame_rows > MAX_FRAME_ROWS):
        raise ValueError("invalid snapshot staging bounds")
    if (getattr(model,"base",None) != 1 or getattr(model,"_exact_archive_counts",False) or
            len(model.opt) != receipt["option_contracts"] or len(model.opt) > max_series or
            set(model.opt) != set(model.opt_liq) or set(model.opt) != set(model.opt_contract_lot)):
        raise ValueError("unsupported central model snapshot")
    spot = (model.t,model.o,model.h,model.l,model.c,model.v)
    spot_rows = _parts(spot,6)
    _validate_times(spot[0],reviewed,spot=True)
    if spot_rows != receipt["spot_rows"]:
        raise ValueError("snapshot spot count differs from source")
    payload_bytes,ordinal,option_rows = 0,0,0
    descriptors,ranges,expiry_lots,grids = [],{},{},{}
    def stage(columns):
        nonlocal payload_bytes,ordinal
        frames = []
        for offset in range(0,len(columns[0]),frame_rows):
            n = min(frame_rows,len(columns[0])-offset)
            raw = b"".join(a[offset:offset+n].tobytes() for a in columns)
            packed = zlib.compress(raw,1)
            if len(packed)>MAX_FRAME_PACKED:
                raise ValueError("snapshot compressed frame exceeds bound")
            payload_bytes += len(packed)
            if payload_bytes > max_payload_bytes:
                raise ValueError("snapshot payload exceeds staging budget")
            frame = ModelFrame(ordinal,offset,n,len(columns),len(raw),len(packed),_hash(raw),_hash(packed))
            stage_frame(frame,packed)
            frames.append(frame)
            ordinal += 1
        return tuple(frames)

    def columns(key):
        volume,oi,interval = model.opt_liq[key]
        if interval != 1:
            raise ValueError("invalid snapshot liquidity interval")
        return (*model.opt[key],volume,oi)

    try:
        spot_frames = stage(spot)
        for key in model.opt:
            if not _key_valid(key):
                raise ValueError("invalid snapshot contract key")
            parts = columns(key)
            rows = _parts(parts,7)
            days = _validate_times(parts[0],reviewed)
            lot = model.opt_contract_lot[key]
            if not _positive(lot) or model.exp_lot.get(key[0]) != lot or key[0]<days[-1]:
                raise ValueError("unknown or inconsistent snapshot lot/expiry")
            option_rows += rows
            if option_rows > max_rows:
                raise ValueError("snapshot option rows exceed staging budget")
            ex,right,strike = key
            expiry_lots[ex] = lot
            grids.setdefault((ex,right),set()).add(strike)
            lo,hi = int(parts[0][0]),int(parts[0][-1])
            old = ranges.get(ex,(lo,hi))
            ranges[ex] = (min(lo,old[0]),max(hi,old[1]))
            descriptors.append(ModelSeries(key,lot,days,rows,stage(parts)))
            del parts
        if (option_rows != receipt["option_rows"] or ranges != model.exp_range or
                expiry_lots != model.exp_lot or sorted(ranges) != model.expiries or
                set(grids) != set(model.strikes) or any(
                    not np.array_equal(np.array(sorted(v),dtype="float64"),model.strikes[k])
                    for k,v in grids.items())):
            raise ValueError("snapshot source counts or expiry metadata differ")
        lots,rs=tuple(sorted(expiry_lots.items())),tuple(sorted(ranges.items()))
        if _model_digest(spot,descriptors,lambda d:columns(d.key),lots,rs) != expected_model_sha256:
            raise ValueError("snapshot model witness differs from actual model")
        m=ModelSnapshot(VERSION,sys.byteorder,rb,bb,_hash(rb),_hash(bb),expected_model_sha256,
                        frame_rows,spot_rows,spot_frames,tuple(descriptors),lots,rs,payload_bytes,"")
        m=replace(m,seal_sha256=_seal(m))
        encode_model_snapshot(m,receipt,binding)
        return m
    except BaseException as exc:
        try:
            discard_staged()
        except BaseException as cleanup:
            exc.add_note("snapshot stage discard failed; no completed seal exists")
            exc.add_note(f"discard error type: {type(cleanup).__name__}")
        raise


def _manifest(m,receipt,binding):
    rb,bb,reviewed = _bind(receipt,binding)
    if (type(m) is not ModelSnapshot or type(m.version) is not int or m.version != VERSION or m.byte_order != sys.byteorder or
            m.receipt_json != rb or m.binding_json != bb or m.receipt_sha256 != _hash(rb) or
            m.binding_sha256 != _hash(bb) or not _hash_valid(m.model_sha256) or
            not _positive(m.frame_rows) or m.frame_rows > MAX_FRAME_ROWS or
            type(m.series) is not tuple or len(m.series) != receipt["option_contracts"] or
            type(m.spot_rows) is not int or m.spot_rows != receipt["spot_rows"] or
            not _positive(m.payload_bytes) or not _hash_valid(m.seal_sha256) or _seal(m) != m.seal_sha256):
        raise ValueError("snapshot seal or authoritative receipt/revision binding mismatch")
    ordinal,total = 0,0
    def frames(items,rows,width):
        nonlocal ordinal,total
        offset = 0
        if type(items) is not tuple or not items:
            raise ValueError("missing snapshot frames")
        for f in items:
            if (type(f) is not ModelFrame or type(f.ordinal) is not int or f.ordinal != ordinal or
                    type(f.offset) is not int or f.offset != offset or
                    not _positive(f.rows) or f.rows > m.frame_rows or type(f.columns) is not int or f.columns != width or
                    type(f.raw_bytes) is not int or f.raw_bytes != f.rows*width*8 or not _positive(f.packed_bytes) or
                    f.packed_bytes > MAX_FRAME_PACKED or not _hash_valid(f.raw_sha256) or
                    not _hash_valid(f.packed_sha256)):
                raise ValueError("invalid snapshot frame descriptor")
            ordinal += 1
            offset += f.rows
            total += f.packed_bytes
        if offset != rows or rows > MAX_WINDOW_ROWS:
            raise ValueError("incomplete snapshot frame rows")
    frames(m.spot_frames,m.spot_rows,6)
    seen,lots,rows = set(),{},0
    for s in m.series:
        if (type(s) is not ModelSeries or not _key_valid(s.key) or s.key in seen or
                not _positive(s.lot) or not _positive(s.rows) or type(s.trade_days) is not tuple or
                not s.trade_days or any(type(day) is not int for day in s.trade_days) or
                tuple(sorted(set(s.trade_days))) != s.trade_days or
                not set(s.trade_days).issubset(reviewed) or s.trade_days[-1] > s.key[0] or
                (s.key[0] in lots and lots[s.key[0]] != s.lot)):
            raise ValueError("invalid snapshot series metadata")
        seen.add(s.key)
        lots[s.key[0]]=s.lot
        rows += s.rows
        frames(s.frames,s.rows,7)
    if (rows != receipt["option_rows"] or total != m.payload_bytes or
            tuple(sorted(lots.items())) != m.expiry_lots or
            tuple(k for k,_ in m.expiry_ranges) != tuple(sorted(lots))):
        raise ValueError("snapshot source or payload totals mismatch")
    return reviewed


def encode_model_snapshot(m,receipt,binding):
    """Canonical versioned manifest bytes; frame payloads stay separate."""
    _manifest(m,receipt,binding)
    metadata=asdict(m)
    metadata["receipt_json"]=m.receipt_json.decode("utf-8")
    metadata["binding_json"]=m.binding_json.decode("utf-8")
    raw=_canonical(metadata)
    if len(raw)>MAX_MANIFEST_BYTES:
        raise ValueError("snapshot serialized manifest exceeds budget")
    return raw


def decode_model_snapshot(raw,receipt,binding):
    """Reopen serialized metadata only against external current witnesses."""
    if type(raw) is not bytes or not 0<len(raw)<=MAX_MANIFEST_BYTES:
        raise ValueError("invalid snapshot serialized manifest bounds")
    try:
        metadata=json.loads(raw)
        if type(metadata) is not dict or _canonical(metadata)!=raw:
            raise ValueError("invalid canonical snapshot manifest")
        metadata["receipt_json"]=metadata["receipt_json"].encode("utf-8")
        metadata["binding_json"]=metadata["binding_json"].encode("utf-8")
        metadata["spot_frames"]=tuple(ModelFrame(**f) for f in metadata["spot_frames"])
        metadata["series"]=tuple(ModelSeries(tuple(s["key"]),s["lot"],tuple(s["trade_days"]),s["rows"],
                                tuple(ModelFrame(**f) for f in s["frames"])) for s in metadata["series"])
        metadata["expiry_lots"]=tuple(tuple(x) for x in metadata["expiry_lots"])
        metadata["expiry_ranges"]=tuple((ex,tuple(span)) for ex,span in metadata["expiry_ranges"])
        m=ModelSnapshot(**metadata)
        _manifest(m,receipt,binding)
        # Reject extra/renamed fields in nested descriptors, noncanonical
        # representations or any lossy transformation across serialization.
        if encode_model_snapshot(m,receipt,binding)!=raw:
            raise ValueError("snapshot manifest roundtrip mismatch")
        return m
    except (AttributeError,KeyError,TypeError,UnicodeError,RecursionError,json.JSONDecodeError) as exc:
        raise ValueError("invalid serialized snapshot manifest") from exc


def _read_frames(frames,rows,width,fetch):
    result=tuple(np.empty(rows,dtype=dtype) for dtype in _DTYPES[:width])
    for f in frames:
        packed=fetch(f.ordinal)
        if (type(packed) is not bytes or len(packed) != f.packed_bytes or _hash(packed) != f.packed_sha256):
            raise ValueError("snapshot frame packed evidence mismatch")
        stream=zlib.decompressobj()
        try:
            raw=stream.decompress(packed,f.raw_bytes+1)
        except zlib.error as exc:
            raise ValueError("invalid snapshot compressed frame") from exc
        if (len(raw) != f.raw_bytes or not stream.eof or stream.unconsumed_tail or
                stream.unused_data or _hash(raw) != f.raw_sha256):
            raise ValueError("snapshot frame raw evidence mismatch")
        for i,array in enumerate(result):
            array[f.offset:f.offset+f.rows]=np.frombuffer(raw,dtype=_DTYPES[i],count=f.rows,
                                                        offset=i*f.rows*8)
    _parts(result,width)
    # Exact immutable views; no mutation after verification.
    return tuple(np.frombuffer(a.tobytes(),dtype=a.dtype) for a in result)


def _read_series(s,reviewed,fetch):
    parts=_read_frames(s.frames,s.rows,7,fetch)
    if _validate_times(parts[0],reviewed) != s.trade_days:
        raise ValueError("snapshot series day witness mismatch")
    return parts


def verify_model_snapshot(m,receipt,binding,fetch_frame):
    """Independently validate current bindings, all frames and engine digest."""
    reviewed=_manifest(m,receipt,binding)
    if not callable(fetch_frame):
        raise ValueError("invalid snapshot frame source")
    spot=_read_frames(m.spot_frames,m.spot_rows,6,fetch_frame)
    _validate_times(spot[0],reviewed,spot=True)
    ranges={}
    def read(s):
        a=_read_series(s,reviewed,fetch_frame)
        ex=s.key[0]
        lo,hi=int(a[0][0]),int(a[0][-1])
        old=ranges.get(ex,(lo,hi))
        ranges[ex]=(min(lo,old[0]),max(hi,old[1]))
        return a
    digest=_model_digest(spot,m.series,read,m.expiry_lots,m.expiry_ranges)
    if digest != m.model_sha256 or tuple(sorted(ranges.items())) != m.expiry_ranges:
        raise ValueError("snapshot engine model or expiry witness mismatch")
    return digest


def read_snapshot_spot(m,receipt,binding,fetch_frame):
    reviewed=_manifest(m,receipt,binding)
    if not callable(fetch_frame):
        raise ValueError("invalid snapshot frame source")
    result=_read_frames(m.spot_frames,m.spot_rows,6,fetch_frame)
    _validate_times(result[0],reviewed,spot=True)
    return result


def read_snapshot_series(m,receipt,binding,key,fetch_frame):
    """Read one series from a trusted fully verified seal; no unrelated frames."""
    reviewed=_manifest(m,receipt,binding)
    if not callable(fetch_frame) or not _key_valid(key):
        raise ValueError("invalid snapshot series read scope")
    for s in m.series:
        if s.key == key:
            return s,_read_series(s,reviewed,fetch_frame)
    return None


def iter_snapshot_series(m,receipt,binding,fetch_frame):
    """Yield exact typed series in original model order, one at a time."""
    reviewed=_manifest(m,receipt,binding)
    if not callable(fetch_frame):
        raise ValueError("invalid snapshot frame source")
    for s in m.series:
        yield s,_read_series(s,reviewed,fetch_frame)
