"""Pure bounded canonical option fragments for retained historical receipts.

This is an input/storage prerequisite, not a historical reader or a new
admission limit. The caller must supply the exact reviewed calendar windows
and independently verified contract identities from one consistent archive
snapshot. A missing partition or reviewed day never produces a receipt.

Only the compressed frame bytes own option rows after each append. Payload
bytes, row and series counts have separate explicit budgets. Python frame
and series metadata also consume memory, and upstream transport rows and
spot/contract/coverage metadata are not bounded by this helper.
"""
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import re
from zoneinfo import ZoneInfo
import zlib

from gb_backend.database.reference_plans import canonical
from gb_backend.database.retained_dataset_digest import canonical_dataset_chunks


_IST = ZoneInfo("Asia/Kolkata")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_FRAME_BYTES = 64 * 1024
_FIELDS = frozenset((
    "series_id", "ts", "trade_day", "revision_epoch", "open", "high",
    "low", "close", "volume", "oi", "volume_zero_ambiguous",
    "oi_zero_ambiguous", "batch_digest",
))
_MAX_EXACT_FLOAT_INT = 2**53


def _valid_id(value):
    return type(value) is str and _DIGEST.fullmatch(value) is not None


def _positive_int(value):
    return type(value) is int and value > 0


def _canonical_row(row):
    # Mirror builder_history._canonical_row exactly: Decimal spelling and
    # date serialization are receipt evidence, never quantize either.
    return {k: (str(v) if isinstance(v, Decimal) else
                v.isoformat() if isinstance(v, date) else v)
            for k, v in row.items()}


def _decode_frame(length, payload, frame_bytes):
    if not _positive_int(length) or length > frame_bytes or type(payload) is not bytes:
        raise ValueError("invalid canonical option frame bounds")
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(payload, length + 1)
    except zlib.error as exc:
        raise ValueError("invalid canonical option frame") from exc
    if (len(raw) != length or not decoder.eof or decoder.unconsumed_tail
            or decoder.unused_data):
        raise ValueError("invalid canonical option frame size or framing")
    return raw


class CanonicalOptionFragments:
    """Accumulate exact option rows from adjacent chronological partitions.

    Each append consumes an iterable in the existing SQL order (series_id,
    ts, revision_epoch); it never owns the iterable or mutates its rows.
    Contract IDs must already be independently verified by the caller, and
    supplied per partition. The global raw row budget includes exclusions.
    The reviewed days require positive option evidence, as in the current
    central partition reader; this does not certify full per-leg coverage.

    seal() is mandatory before exposing bytes or digests. After any append
    failure, the object is permanently invalid, all partial frames discarded.
    No persistence, provider request, SQL or route changes occur here.
    """
    def __init__(self, windows, reviewed_days, *, max_rows, max_series,
                 max_backing_bytes, frame_bytes=_FRAME_BYTES):
        if (not all(_positive_int(n) for n in
                    (max_rows, max_series, max_backing_bytes, frame_bytes))
                or frame_bytes > _FRAME_BYTES):
            raise ValueError("invalid canonical option fragment budgets")
        self._windows = tuple(windows)
        if not self._windows:
            raise ValueError("canonical option windows required")
        before = None
        for first, last in self._windows:
            if (type(first) is not date or type(last) is not date or first > last
                    or (before is not None and (first - before).days != 1)):
                raise ValueError("option windows must be adjacent and chronological")
            before = last
        days = frozenset(reviewed_days)
        if (not days or any(type(day) is not date or
                not self._windows[0][0] <= day <= self._windows[-1][1] for day in days)):
            raise ValueError("reviewed option days required inside windows")
        self._days = days
        self._max_rows = max_rows
        self._max_series = max_series
        self._max_backing = max_backing_bytes
        self._frame_bytes = frame_bytes
        self._frames = {}
        self._known = set()
        self._last_ts = {}
        self._next = 0
        self._rows = 0
        self._raw_rows = 0
        self._bytes = 0
        self._frame_count = 0
        self._state = "collecting"
        self._counts = dict(option_volume_unknown=0, option_oi_unknown=0,
                            option_volume_precision_limited=0,
                            option_oi_precision_limited=0)

    def _invalidate(self):
        self._state = "invalid"
        self._frames.clear()
        self._known.clear()
        self._last_ts.clear()

    def _flush(self, identity, buffer):
        if not buffer:
            return
        payload = zlib.compress(buffer, level=1)
        self._bytes += len(payload)
        if self._bytes > self._max_backing:
            raise ValueError("canonical option compressed payload budget exceeded")
        self._frames.setdefault(identity, []).append((len(buffer), payload))
        self._frame_count += 1
        buffer.clear()

    def append_partition(self, first, last, rows, *, series_ids, excluded=None,
                         deferred_exclusions=False):
        if self._state != "collecting":
            raise ValueError("canonical option fragments not collecting")
        try:
            if (self._next >= len(self._windows) or
                    (first, last) != self._windows[self._next]):
                raise ValueError("missing or inverted canonical option partition")
            days = {day for day in self._days if first <= day <= last}
            allowed = set()
            for identity in series_ids:
                if not _valid_id(identity) or identity in allowed:
                    raise ValueError("invalid or duplicate partition option identity")
                allowed.add(identity)
                self._known.add(identity)
                if len(self._known) > self._max_series:
                    raise ValueError("canonical option identity budget exceeded")
            if (type(deferred_exclusions) is not bool or
                    (deferred_exclusions and type(excluded) is not dict)):
                raise ValueError("invalid deferred exclusions")
            excluded = {} if excluded is None else excluded
            def count_exclusions():
                if type(excluded) is not dict or any(
                        key not in {day.isoformat() for day in days} or
                        not _positive_int(value) for key, value in excluded.items()):
                    raise ValueError("invalid excluded session evidence")
                self._raw_rows += sum(excluded.values())
                if self._raw_rows > self._max_rows:
                    raise ValueError("canonical option raw row budget exceeded")
            if not deferred_exclusions:
                count_exclusions()
            previous = None
            current = None
            present = set()
            buffer = bytearray()
            for row in rows:
                self._raw_rows += 1
                if self._raw_rows > self._max_rows:
                    raise ValueError("canonical option raw row budget exceeded")
                if type(row) is not dict or row.keys() != _FIELDS:
                    raise ValueError("invalid exact archived option row")
                identity, ts, day = row["series_id"], row["ts"], row["trade_day"]
                if (not _valid_id(identity) or identity not in allowed
                        or type(ts) is not int or type(day) is not date
                        or day not in days or type(row["revision_epoch"]) is not int
                        or row["revision_epoch"] != 0
                        or not _valid_id(row["batch_digest"])):
                    raise ValueError("unsupported exact archived option observation")
                at = datetime.fromtimestamp(ts, _IST)
                pair = (identity, ts)
                if (at.date() != day or at.second or at.microsecond
                        or not 555 <= at.hour * 60 + at.minute < 930
                        or (previous is not None and previous >= pair)
                        or (identity in self._last_ts and
                            self._last_ts[identity] >= ts)):
                    raise ValueError("duplicate or inverted archived option observation")
                previous = pair
                self._last_ts[identity] = ts
                present.add(day)
                for name in ("volume", "oi"):
                    value = row[name]
                    ambiguous = row[name + "_zero_ambiguous"]
                    if ((value is not None and
                         (type(value) is not int or value < 0 or value >= 2**63))
                            or type(ambiguous) is not bool):
                        raise ValueError("invalid exact archived option liquidity")
                    self._counts["option_" + name + "_unknown"] += int(
                        value is None or ambiguous)
                    self._counts["option_" + name + "_precision_limited"] += int(
                        value is not None and value > _MAX_EXACT_FLOAT_INT)
                # Decimal NaNs/infinities are strings after canonical conversion.
                # Their invalid source prices should never form a valid frame.
                for name in ("open", "high", "low", "close"):
                    value = row[name]
                    if type(value) is not Decimal or not value.is_finite():
                        raise ValueError("invalid exact archived option price")
                encoded = canonical(_canonical_row(row)).encode("utf-8")
                if len(encoded) > self._frame_bytes:
                    raise ValueError("canonical option row exceeds frame budget")
                if (identity != current or
                        len(buffer) + bool(buffer) + len(encoded) > self._frame_bytes):
                    self._flush(current, buffer)
                    current = identity
                if buffer:
                    buffer.extend(b",")
                buffer.extend(encoded)
                self._rows += 1
            self._flush(current, buffer)
            if deferred_exclusions:
                count_exclusions()
            if present != days:
                raise ValueError("missing exact archived options for reviewed day")
            self._next += 1
        except BaseException:
            self._invalidate()
            raise

    def seal(self):
        if self._state != "collecting":
            raise ValueError("canonical option fragments not collecting")
        if self._next != len(self._windows):
            self._invalidate()
            raise ValueError("missing canonical option partition")
        self._state = "sealed"

    def _require_sealed(self):
        if self._state != "sealed":
            raise ValueError("canonical option fragments not sealed")

    def info(self):
        """Exact counts and payload storage; not total process memory."""
        self._require_sealed()
        return dict(option_rows=self._rows, raw_option_rows=self._raw_rows,
                    retained_series=tuple(sorted(self._frames)),
                    compressed_payload_bytes=self._bytes, frames=self._frame_count,
                    frame_bytes=self._frame_bytes, **self._counts)

    def option_chunks(self):
        """Canonical options list in global SQL order; bounded decoded frames."""
        self._require_sealed()
        yield b"["
        first = True
        for identity in sorted(self._frames):
            for length, payload in self._frames[identity]:
                if not first:
                    yield b","
                first = False
                yield _decode_frame(length, payload, self._frame_bytes)
        yield b"]"

    def dataset_chunks(self, metadata):
        """Exactly canonical(dict(metadata, options=sorted_canonical_rows)).

        The caller owns the already-canonical non-option fields, including
        optional coverage metadata. As with canonical_dataset_chunks,
        callers must not mutate that metadata during iteration.
        """
        self._require_sealed()
        if (type(metadata) is not dict or "options" in metadata or
                any(type(key) is not str for key in metadata)):
            raise ValueError("canonical dataset metadata must exclude options")
        yield b"{"
        for i, key in enumerate(sorted((*metadata, "options"))):
            if i:
                yield b","
            yield from canonical_dataset_chunks(key)
            yield b":"
            if key == "options":
                yield from self.option_chunks()
            else:
                yield from canonical_dataset_chunks(metadata[key])
        yield b"}"

    def digest(self, metadata):
        """Original canonical SHA-256, never a hash of per-series hashes."""
        result = sha256()
        for chunk in self.dataset_chunks(metadata):
            result.update(chunk)
        return result.hexdigest()
