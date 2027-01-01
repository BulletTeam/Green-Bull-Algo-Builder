"""Bounded-byte canonical encoding for retained historical dataset receipts.

Keep the exact existing reference_plans.canonical JSON bytes, including
sorted keys, number spellings and UTF-8. Encode large observation lists in
small row batches using the existing C JSON encoder; never construct one
full dataset JSON string or UTF-8 byte copy just to hash it.

This limits transient digest allocations to an encoding batch plus a
hash chunk (not the materialized dataset or the largest individual row).
It does not change the digest, evidence semantics, source or any data cap.
"""
from hashlib import sha256

from .reference_plans import canonical


_BATCH_ROWS=256
_HASH_CHUNK_BYTES=64*1024


def _fragments(value,active,batch_rows):
    # Dataset dictionaries have exact string keys. A nonstandard JSON
    # mapping or scalar uses the original encoder unchanged, including its
    # validation and number/Unicode behavior.
    if type(value) is dict and all(type(key) is str for key in value):
        identity=id(value)
        if identity in active:
            raise ValueError("Circular reference detected")
        active.add(identity)
        try:
            yield b"{"
            for i,key in enumerate(sorted(value)):
                if i:
                    yield b","
                yield canonical(key).encode("utf-8")
                yield b":"
                yield from _fragments(value[key],active,batch_rows)
            yield b"}"
        finally:
            active.remove(identity)
    elif type(value) is list:
        yield b"["
        for start in range(0,len(value),batch_rows):
            if start:
                yield b","
            # JSON's list punctuation is context-independent. Strip only the
            # outer brackets of this exact canonical batch, leaving every
            # nested record, number, escaping and comma unchanged.
            encoded=canonical(value[start:start+batch_rows]).encode("utf-8")
            yield encoded[1:-1]
        yield b"]"
    else:
        yield canonical(value).encode("utf-8")


def canonical_dataset_chunks(value,*,batch_rows=_BATCH_ROWS,chunk_bytes=_HASH_CHUNK_BYTES):
    """Iterate the exact canonical UTF-8 bytes using bounded output chunks."""
    if (type(batch_rows) is not int or not 1<=batch_rows<=_BATCH_ROWS
            or type(chunk_bytes) is not int or not 1<=chunk_bytes<=_HASH_CHUNK_BYTES):
        raise ValueError("invalid receipt digest chunk bounds")
    buffer=bytearray()
    for fragment in _fragments(value,set(),batch_rows):
        view=memoryview(fragment)
        while view:
            count=min(chunk_bytes-len(buffer),len(view))
            buffer.extend(view[:count])
            view=view[count:]
            if len(buffer)==chunk_bytes:
                yield bytes(buffer)
                buffer.clear()
    if buffer:
        yield bytes(buffer)


def streamed_dataset_digest(value):
    """The original canonical SHA-256, without a full serialized data copy."""
    h=sha256()
    for chunk in canonical_dataset_chunks(value):
        h.update(chunk)
    return h.hexdigest()
