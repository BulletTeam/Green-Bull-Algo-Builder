"""Bounded read-only decoding of an existing completed Backtest chart archive.

The durable format remains the exact zlib-compressed JSON map written by the
existing report store. Do not decompress/load that entire map for one chart.
Decode bounded UTF-8 chunks, parse and discard each unrelated JSON value, and
validate the entire stream before returning the selected value. This bounds
decompression and avoids retaining all unrelated charts; it does not change
storage or claim a bound on the process RSS or the largest individual chart.
"""
import codecs
import json
import zlib


_JSON_SPACE = " \r\n\t"


def _decoded_chunks(blob, max_bytes, chunk_bytes):
    """Yield decoded text from exactly one complete, bounded zlib member."""
    stream = zlib.decompressobj()
    unicode = codecs.getincrementaldecoder("utf-8")()
    total = 0
    source = memoryview(blob)

    def expand(data):
        nonlocal total
        # max_length is never zero (zlib treats zero as unlimited).
        output = stream.decompress(data, min(chunk_bytes, max_bytes-total+1))
        total += len(output)
        if total > max_bytes:
            raise ValueError("completed chart archive exceeds read limit")
        if stream.unused_data:
            raise ValueError("unexpected trailing completed chart data")
        return output

    for offset in range(0,len(source),chunk_bytes):
        if stream.eof:
            raise ValueError("unexpected trailing completed chart data")
        pending = source[offset:offset+chunk_bytes]
        while pending:
            before=len(pending)
            output=expand(pending)
            pending=stream.unconsumed_tail
            if not output and len(pending)==before and not stream.eof:
                raise ValueError("completed chart archive made no decode progress")
            if output:
                text=unicode.decode(output)
                if text:
                    yield text
            if stream.eof:
                if pending:
                    raise ValueError("unexpected trailing completed chart data")
                break
    # An output-limited inflate may keep buffered output after the last input.
    # Never flush unbounded; require the actual end marker of this member.
    while not stream.eof:
        output=expand(b"")
        if not output and not stream.eof:
            raise ValueError("incomplete completed chart archive")
        if output:
            text=unicode.decode(output)
            if text:
                yield text
    tail=unicode.decode(b"",final=True)
    if tail:
        yield tail


def _reject_constant(_):
    # The existing store writes canonical JSON with allow_nan=False.
    raise ValueError("invalid nonfinite completed chart value")


class _StreamJSON:
    """One buffered complete value at a time; exponential retry on partial JSON."""

    def __init__(self,chunks):
        self.chunks=iter(chunks)
        self.buffer=""
        self.ended=False
        self.decoder=json.JSONDecoder(parse_constant=_reject_constant)

    def _grow(self,target):
        pieces=[self.buffer]
        size=len(self.buffer)
        while size<target and not self.ended:
            try: chunk=next(self.chunks)
            except StopIteration:
                self.ended=True
                break
            pieces.append(chunk)
            size+=len(chunk)
        self.buffer="".join(pieces)

    def peek(self):
        while True:
            self.buffer=self.buffer.lstrip(_JSON_SPACE)
            if self.buffer:
                return self.buffer[0]
            if self.ended:
                return None
            self._grow(1)

    def take(self,expected):
        if self.peek()!=expected:
            raise ValueError("invalid completed chart archive JSON")
        self.buffer=self.buffer[1:]

    def value(self,delimiters):
        if self.peek() is None:
            raise ValueError("incomplete completed chart archive JSON")
        while True:
            try:
                value,end=self.decoder.raw_decode(self.buffer)
            except json.JSONDecodeError:
                if self.ended:
                    raise ValueError("invalid completed chart archive JSON") from None
            else:
                # A delimiter is part of evidence that the value is complete:
                # raw_decode("1") could be only the prefix of "12" or "1e2".
                tail=self.buffer[end:].lstrip(_JSON_SPACE)
                if tail and tail[0] in delimiters:
                    self.buffer=self.buffer[end:]
                    return value
                # Discard parsed prefix before growing/retrying. No other
                # chart remains resident while decoding the next value.
                del value,tail
                if self.ended:
                    raise ValueError("invalid completed chart archive JSON")
            self._grow(max(1,len(self.buffer)*2))

    def finish(self):
        # Do not return early even after finding the selected chart: a
        # truncated stream, another member or invalid trailing JSON must
        # not change an error into a successful chart response.
        if self.peek() is not None:
            raise ValueError("unexpected trailing completed chart JSON")


def read_archived_chart(blob,key,*,max_bytes,chunk_bytes=32*1024):
    """Return one chart, matching a normal JSON map lookup on valid archives.

    Existing key identity and values are preserved, including a missing key
    returning None. JSON object duplicate-key last-wins behavior is preserved;
    the actual existing writer never emits duplicate keys.
    """
    if (type(key) is not str or type(max_bytes) is not int or max_bytes<=0
            or type(chunk_bytes) is not int or not 1<=chunk_bytes<=1024*1024
            or not isinstance(blob,(bytes,bytearray,memoryview))):
        raise ValueError("invalid completed chart read scope")
    try:
        parser=_StreamJSON(_decoded_chunks(blob,max_bytes,chunk_bytes))
        parser.take("{")
        found=None
        if parser.peek()=="}":
            parser.take("}")
        else:
            while True:
                if parser.peek()!='"':
                    raise ValueError("invalid completed chart archive key")
                entry=parser.value(":")
                if type(entry) is not str:
                    raise ValueError("invalid completed chart archive key")
                parser.take(":")
                value=parser.value(",}")
                if entry==key:
                    found=value
                del value
                next_char=parser.peek()
                if next_char=="}":
                    parser.take("}")
                    break
                parser.take(",")
                if parser.peek()=="}":
                    raise ValueError("invalid trailing completed chart comma")
        parser.finish()
        return found
    except (zlib.error,UnicodeError,RecursionError):
        raise ValueError("invalid completed chart archive") from None
