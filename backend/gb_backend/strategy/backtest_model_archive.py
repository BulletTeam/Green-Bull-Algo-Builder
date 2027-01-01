"""Immutable compressed OHLC input prerequisite for a bounded historical model.

This is not a historical reader, route, or a change to an admission limit.
Liquidity and metadata remain the caller's exact existing data. Price bundles
use the engine's existing int64 time and float64 OHLC bytes, without quantizing.
"""
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from threading import RLock
from weakref import WeakValueDictionary
import math
import zlib

import numpy as np


_PRICE_DTYPES = (np.dtype("int64"),) + (np.dtype("float64"),) * 4
_DEFAULT_DECODED_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True, slots=True, weakref_slot=True, eq=False)
class _PriceBundle(Sequence):
    """Stable identity for an active contract, including after LRU eviction."""
    _parts: tuple

    def __len__(self):
        return len(self._parts)

    def __getitem__(self, index):
        return self._parts[index]

    @property
    def nbytes(self):
        return sum(a.nbytes for a in self._parts)


def _pack(parts):
    if type(parts) not in (tuple, list) or len(parts) != 5:
        raise ValueError("exact time and four OHLC columns required")
    length = len(parts[0]) if isinstance(parts[0], np.ndarray) and parts[0].ndim == 1 else 0
    if not length or any(
        not isinstance(array, np.ndarray) or array.ndim != 1 or
        len(array) != length or array.dtype != dtype
        for array, dtype in zip(parts, _PRICE_DTYPES)
    ):
        raise ValueError("option price columns must have equal nonempty native int64/float64 shape")
    if np.any(parts[0][1:] <= parts[0][:-1]):
        raise ValueError("option price minutes must be strictly increasing")
    # Preserve exact bits, including signed zero and NaN payloads.  Work on
    # one owned contract at a time; the source arrays are never modified.
    compressor = zlib.compressobj(level=1)
    chunks = [compressor.compress(memoryview(np.ascontiguousarray(array)).cast("B")) for array in parts]
    chunks.append(compressor.flush())
    return length, b"".join(chunks)


def _unpack(length, packed):
    expected = length * 40
    decompressor = zlib.decompressobj()
    try:
        raw = decompressor.decompress(packed, expected + 1)
    except zlib.error as exc:
        raise ValueError("invalid compressed option price payload") from exc
    if (len(raw) != expected or not decompressor.eof or
            decompressor.unconsumed_tail or decompressor.unused_data):
        raise ValueError("invalid compressed option price size or framing")
    # Immutable bytes own every ndarray view. A retained active bundle does
    # not depend on its presence in the hot cache and cannot be made writable.
    return _PriceBundle(tuple(np.frombuffer(raw, dtype=dtype, count=length, offset=i * length * 8)
                              for i, dtype in enumerate(_PRICE_DTYPES)))


class CompressedOptionPrices(Mapping):
    """Construct from an ordered iterable of (exact engine key, 5 arrays).

    The decoded LRU is byte-bounded; a caller retaining an active bundle pins
    it by reference outside that budget. Weak identity lookup ensures a
    chart/leg lookup of the same key sees that exact bundle while pinned.
    Iteration and membership require no decompression. Retaining all values
    (e.g. list(mapping.values())) is intentionally not a bounded operation.
    This helper does not alter any price, indicator, selection or archive cap.
    """
    def __init__(self, series, *, decoded_budget_bytes=_DEFAULT_DECODED_BYTES):
        if type(decoded_budget_bytes) is not int or decoded_budget_bytes < 0:
            raise ValueError("decoded option cache budget must be a nonnegative integer")
        self._budget = decoded_budget_bytes
        self._packed = {}
        for key, parts in series:
            if (type(key) is not tuple or len(key) != 3 or
                    type(key[0]) is not int or key[1] not in ("CE", "PE") or
                    type(key[2]) is not float or not math.isfinite(key[2]) or key[2] <= 0):
                raise ValueError("exact option contract key required")
            if key in self._packed:
                raise ValueError("duplicate option contract key")
            self._packed[key] = _pack(parts)
        self._backing_bytes = sum(len(payload) for _, payload in self._packed.values())
        self._source_bytes = sum(length * 40 for length, _ in self._packed.values())
        self._weak = WeakValueDictionary()
        self._hot = OrderedDict()
        self._hot_bytes = 0
        self._lock = RLock()

    def __len__(self):
        return len(self._packed)

    def __iter__(self):
        return iter(self._packed)

    def __contains__(self, key):
        return key in self._packed

    def __getitem__(self, key):
        length, packed = self._packed[key]
        with self._lock:
            bundle = self._weak.get(key)
            if bundle is None:
                bundle = _unpack(length, packed)
                self._weak[key] = bundle
            if key in self._hot:
                self._hot.move_to_end(key)
            elif bundle.nbytes <= self._budget:
                while self._hot and self._hot_bytes + bundle.nbytes > self._budget:
                    _, old = self._hot.popitem(last=False)
                    self._hot_bytes -= old.nbytes
                self._hot[key] = bundle
                self._hot_bytes += bundle.nbytes
            return bundle

    def cache_info(self):
        """Byte counts of backing, decoded LRU and externally pinned bundles.

        This is an accounting snapshot, not process memory or a total run
        limit. An externally held array can outlive its bundle as normal.
        """
        with self._lock:
            return dict(source_bytes=self._source_bytes,
                        backing_bytes=self._backing_bytes,
                        decoded_budget_bytes=self._budget,
                        decoded_cache_bytes=self._hot_bytes,
                        cached_contracts=len(self._hot),
                        pinned_contract_bytes=sum(bundle.nbytes for key, bundle in
                                                  self._weak.items() if key not in self._hot))
