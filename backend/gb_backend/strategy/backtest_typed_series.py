"""Private typed option ingress paired with exact canonical source fragments.

This prerequisite retains no global raw option row list. It feeds a private
typed frame alongside the canonical fragment writer, seals the same source
digest, releases source frames, then transfers one complete typed series at
a time. It neither reads archives nor changes a historical admission limit.
"""
from array import array
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
import math
import zlib
from zoneinfo import ZoneInfo

import numpy as np

from gb_backend.database.derivative_identity import verify_identity
from .backtest_canonical_fragments import CanonicalOptionFragments


_IST = ZoneInfo("Asia/Kolkata")
_WALL_EPOCH = datetime(1970, 1, 1, tzinfo=_IST)
_FRAME_ROWS = 2048
_DTYPES = (np.dtype("int64"),) + (np.dtype("float64"),) * 6
_MAX_EXACT_FLOAT_INT = 2**53
_PRIVATE_PROVIDER = "private_provider_exact"


@dataclass(frozen=True, slots=True)
class TypedSeriesDescriptor:
    series_id: str
    expiry: str
    option_type: str
    strike: str
    lot_size: int | None
    trade_days: tuple
    rows: int


def _positive(value):
    return type(value) is int and value > 0


def _columns():
    result = (array("q"),) + tuple(array("d") for _ in range(6))
    if any(column.itemsize != 8 for column in result):
        raise ValueError("native 64-bit historical model columns required")
    return result


def _engine_count(value, ambiguous):
    # Match builder_history.engine_count exactly, including NaN bits.
    return float("nan") if value is None or ambiguous or value > _MAX_EXACT_FLOAT_INT else float(value)


def _decode(count, packed, frame_rows):
    if not _positive(count) or count > frame_rows or type(packed) is not bytes:
        raise ValueError("invalid typed option frame bounds")
    expected = count * 56
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(packed, expected + 1)
    except zlib.error as exc:
        raise ValueError("invalid typed option frame") from exc
    if (len(raw) != expected or not decoder.eof or
            decoder.unconsumed_tail or decoder.unused_data):
        raise ValueError("invalid typed option frame size or framing")
    return raw


class TypedOptionSeriesSink:
    """One-use private source+typed accumulator for already reviewed partitions.

    The enclosing reader remains responsible for one consistent snapshot,
    calendar/source/contract validation and its existing failure reasons.
    CanonicalOptionFragments performs strict input checks and produces the
    exact canonical source digest. Any unsuccessful append or seal discards
    both private stores; nothing partial may become model input.

    At seal, source frames are released and immutable compact descriptors
    preserve exact retained contract order, lot and per-series date presence.
    consume_series transfers one owned set of seven contiguous arrays at a
    time (wall minute, OHLC, volume, OI); the compressed typed backing for
    that series is released before yield. The caller must consume one
    series at a time and may then compress its price arrays for the model.
    A consumer must construct the entire model privately and publish only
    after successful iterator exhaustion; corrupt frames can fail mid-read.

    Payload budgets are explicit compressed byte limits, not total RSS.
    Frame decode/encode is row bounded. Whole-series output is separately
    row bounded. External references are the caller's responsibility.
    """
    def __init__(self, windows, reviewed_days, *, max_rows, max_series,
                 max_source_payload_bytes, max_typed_payload_bytes,
                 max_series_rows, frame_rows=_FRAME_ROWS, source_family=None):
        if (not all(_positive(n) for n in
                    (max_rows, max_typed_payload_bytes, max_series_rows, frame_rows))
                or frame_rows > _FRAME_ROWS or max_series_rows > max_rows):
            raise ValueError("invalid typed option storage budgets")
        if source_family is not None and (type(source_family) is not str or source_family != _PRIVATE_PROVIDER):
            raise ValueError("unsupported typed source family")
        self._source_family = source_family
        windows, reviewed_days = tuple(windows), frozenset(reviewed_days)
        self._source = CanonicalOptionFragments(
            windows, reviewed_days, max_rows=max_rows, max_series=max_series,
            max_backing_bytes=max_source_payload_bytes)
        self._first, self._last = windows[0][0], windows[-1][1]
        self._reviewed_days = tuple(sorted(day.isoformat() for day in reviewed_days))
        self._max_typed_bytes = max_typed_payload_bytes
        self._max_series_rows = max_series_rows
        self._frame_rows = frame_rows
        self._typed = {}
        self._rows = {}
        self._dates = {}
        self._typed_bytes = 0
        self._total_typed_bytes = 0
        self._frame_count = 0
        self._current = None
        self._columns = _columns()
        self._state = "collecting"
        self._evidence = None
        self._descriptors = ()

    def _discard(self):
        self._source = None
        self._typed.clear()
        self._rows.clear()
        self._dates.clear()
        self._columns = _columns()
        self._typed_bytes = 0
        self._current = None
        self._descriptors = ()
        self._evidence = None
        self._state = "invalid"

    def abort_collection(self):
        """Discard private staging if the reader rejects its enclosing partition."""
        if self._state not in ("collecting","sealed","invalid"):
            raise ValueError("typed option collection cannot be aborted")
        if self._state!="invalid":self._discard()

    def _flush(self):
        count = len(self._columns[0])
        if not count:
            return
        if any(len(column) != count for column in self._columns):
            raise ValueError("inconsistent typed option frame")
        compressor = zlib.compressobj(level=1)
        chunks = [compressor.compress(memoryview(column).cast("B"))
                  for column in self._columns]
        chunks.append(compressor.flush())
        packed = b"".join(chunks)
        self._typed_bytes += len(packed)
        if self._typed_bytes > self._max_typed_bytes:
            raise ValueError("typed option compressed payload budget exceeded")
        self._typed.setdefault(self._current, []).append((count, packed))
        self._frame_count += 1
        self._columns = _columns()

    def _accept(self, row):
        identity = row["series_id"]
        if identity != self._current or len(self._columns[0]) >= self._frame_rows:
            self._flush()
            self._current = identity
        count = self._rows.get(identity, 0) + 1
        if count > self._max_series_rows:
            raise ValueError("typed option series row budget exceeded")
        self._rows[identity] = count
        self._dates.setdefault(identity, set()).add(row["trade_day"].isoformat())
        # Same model minute and exact Decimal-to-string-to-float path used
        # by builder_history.builder_input after canonicalization.
        at = datetime.fromtimestamp(row["ts"], _IST)
        minute = int((at - _WALL_EPOCH).total_seconds() // 60)
        prices = tuple(float(str(row[key])) for key in ("open", "high", "low", "close"))
        if any(not math.isfinite(value) for value in prices):
            raise ValueError("invalid typed option price")
        values = (minute, *prices,
                  _engine_count(row["volume"], row["volume_zero_ambiguous"]),
                  _engine_count(row["oi"], row["oi_zero_ambiguous"]))
        for column, value in zip(self._columns, values):
            column.append(value)

    def append_partition(self, first, last, rows, *, series_ids, excluded=None,
                         deferred_exclusions=False):
        if self._state != "collecting":
            raise ValueError("typed option sink not collecting")

        def transfer():
            # Typed work is strictly private until the canonical side has
            # validated every row and the full source seal succeeds. A
            # later validation error abandons all typed work, including
            # the just-accepted row. No externally visible side effect.
            for row in rows:
                self._accept(row)
                yield row
            self._flush()
            self._current = None

        try:
            if type(deferred_exclusions) is not bool:
                raise ValueError("invalid deferred exclusions")
            self._source.append_partition(first, last, transfer(),
                                          series_ids=series_ids, excluded=excluded,
                                          **({"deferred_exclusions":True} if deferred_exclusions else {}))
        except BaseException:
            self._discard()
            raise

    def seal(self, metadata):
        if self._state != "collecting":
            raise ValueError("typed option sink not collecting")
        try:
            self._source.seal()
            info = self._source.info()
            if type(metadata) is not dict or not {"scope", "coverage", "contracts"} <= metadata.keys():
                raise ValueError("invalid typed option model metadata")
            scope = metadata["scope"]
            coverage = metadata["coverage"]
            contracts = metadata["contracts"]
            if (type(scope) is not dict or scope.get("option_archive") != "upstox_option"
                    or scope.get("first") != self._first.isoformat()
                    or scope.get("last") != self._last.isoformat()
                    or type(coverage) is not dict
                    or coverage.get("calendar_verified") is not True
                    or coverage.get("reviewed_open_dates") != list(self._reviewed_days)
                    or coverage.get("gaps") != []
                    or type(contracts) is not list
                    or not contracts):
                raise ValueError("invalid typed option model metadata")
            if self._source_family is None:
                if scope.get("source_family") is not None:
                    raise ValueError("private source requires explicit typed source family")
            else:
                from gb_backend.database.reference_plans import hash_text
                if (scope.get("source_family") != self._source_family or
                        scope.get("spot_source") != "owner_private_upstox" or
                        coverage.get("source_policy") != "owner_private_upstox_manifest"):
                    raise ValueError("private typed source family mismatch")
                hash_text(coverage.get("private_manifest_sha256"))
                hash_text(coverage.get("full_calendar_sha256"))
            retained = set(info["retained_series"])
            descriptors = []
            previous = None
            seen = set()
            for contract in contracts:
                if self._source_family is None:
                    verify_identity(contract)
                else:
                    from gb_backend.database.private_upstox_archive import _verified_option
                    if (_verified_option(contract)["metadata"]["selection"] != self._source_family):
                        raise ValueError("private typed contract family mismatch")
                identity = contract["series_id"]
                if (identity not in retained or identity in seen or
                        contract["archive"] != "upstox_option" or
                        contract["underlying"] != scope.get("instrument")):
                    raise ValueError("invalid retained typed option contract")
                # Keep canonical contract order from the central reader.
                key = (contract["expiry"], contract["option_type"],
                       Decimal(contract["strike"]), identity)
                if previous is not None and previous >= key:
                    raise ValueError("invalid retained typed option contract order")
                previous = key
                seen.add(identity)
                lot = contract["lot_size"]
                if lot is not None and not _positive(lot):
                    raise ValueError("invalid retained typed option lot")
                descriptors.append(TypedSeriesDescriptor(
                    identity, contract["expiry"], contract["option_type"],
                    contract["strike"], lot, tuple(sorted(self._dates[identity])),
                    self._rows[identity]))
            if (seen != retained or set(self._typed) != retained or
                    sum(self._rows.values()) != info["option_rows"]):
                raise ValueError("incomplete typed option model evidence")
            self._evidence = dict(info, dataset_sha256=self._source.digest(metadata))
            self._descriptors = tuple(descriptors)
            self._total_typed_bytes = self._typed_bytes
            # Source fragments are no longer needed after the exact digest.
            self._source = None
            self._rows.clear()
            self._dates.clear()
            self._state = "sealed"
        except BaseException:
            self._discard()
            raise

    def evidence(self):
        if self._state != "sealed":
            raise ValueError("typed option source not sealed")
        return self._evidence.copy()

    def descriptors(self):
        if self._state != "sealed":
            raise ValueError("typed option source not sealed")
        return self._descriptors

    def storage_info(self):
        """Exact payload accounting, not total process/model memory."""
        return dict(state=self._state, typed_payload_bytes=self._total_typed_bytes,
                    remaining_typed_payload_bytes=self._typed_bytes,
                    frames=self._frame_count, frame_rows=self._frame_rows)

    def consume_series(self):
        if self._state != "sealed":
            raise ValueError("typed option source not sealed")
        self._state = "consuming"
        complete = False
        try:
            for descriptor in self._descriptors:
                frames = self._typed.pop(descriptor.series_id)
                parts = tuple(np.empty(descriptor.rows, dtype=dtype) for dtype in _DTYPES)
                start = 0
                for count, packed in frames:
                    if start + count > descriptor.rows:
                        raise ValueError("typed option frame exceeds series rows")
                    raw = _decode(count, packed, self._frame_rows)
                    for i, array_out in enumerate(parts):
                        array_out[start:start+count] = np.frombuffer(
                            raw, dtype=_DTYPES[i], count=count, offset=i*count*8)
                    start += count
                    self._typed_bytes -= len(packed)
                if start != descriptor.rows:
                    raise ValueError("incomplete typed option series")
                del frames, raw, packed
                yield descriptor, parts
                del parts
            if self._typed or self._typed_bytes != 0:
                raise ValueError("incomplete typed option payload consumption")
            complete = True
        finally:
            self._typed.clear()
            self._typed_bytes = 0
            self._descriptors = ()
            self._evidence = None
            self._state = "consumed" if complete else "invalid"
