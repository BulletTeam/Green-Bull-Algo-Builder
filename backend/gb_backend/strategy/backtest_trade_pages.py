"""Pure ordered trade-result staging prerequisite for a completed Backtest.

The existing response/report limits, routes, DB, and writer are unchanged. A
future authorized store must privately stage pages and verify the complete
witness before atomically publishing the exact report/revision association.
"""
from bisect import bisect_right
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import zlib

from gb_backend.database.retained_dataset_digest import canonical_dataset_chunks


MAX_REPORT_BYTES = 16 * 1024 * 1024
MAX_SUMMARY_BYTES = 4_000_000
MAX_PAGE_BYTES = 4 * 1024 * 1024
MAX_COMPRESSED_PAGE_BYTES = MAX_PAGE_BYTES + 64 * 1024


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _witness(value, budget):
    digest, size = sha256(), 0
    for chunk in canonical_dataset_chunks(value):
        size += len(chunk)
        if size > budget:
            raise ValueError("completed report exceeds witness budget")
        digest.update(chunk)
    return digest.hexdigest(), size


def _summary_bytes(value, budget):
    result = bytearray()
    for chunk in canonical_dataset_chunks(value):
        if len(result) + len(chunk) > budget:
            raise ValueError("trade-free report summary exceeds budget")
        result.extend(chunk)
    return bytes(result)


def _hash_valid(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


@dataclass(frozen=True, slots=True)
class TradePage:
    ordinal: int
    first_trade: int
    trade_count: int
    raw_bytes: int
    compressed_bytes: int
    raw_sha256: str
    compressed_sha256: str


@dataclass(frozen=True, slots=True)
class TradeResultManifest:
    report_sha256: str
    report_bytes: int
    summary_sha256: str
    summary_bytes: int
    trade_list_sha256: str
    trade_list_bytes: int
    trade_count: int
    pages: tuple

    def as_dict(self):
        return asdict(self)


@dataclass(frozen=True, slots=True)
class StagedTradeResult:
    summary_json: bytes
    manifest: TradeResultManifest


def _valid_scope(report):
    return (type(report) is dict and all(type(k) is str for k in report) and
            report.get("backtest_performed") is True and report.get("execution_eligible") is False and
            report.get("live_orders_enabled") is False and type(report.get("result")) is dict and
            all(type(k) is str for k in report["result"]))


def stage_trade_result(report, stage_page, discard_staged, *, max_trades,
                       max_page_bytes=MAX_PAGE_BYTES, max_report_bytes=MAX_REPORT_BYTES,
                       max_summary_bytes=MAX_SUMMARY_BYTES):
    """Stage exact contiguous trade arrays; return only a complete witness.

    The caller MUST keep all pages private until a future authoritative
    transaction verifies and commits the report. stage_page receives a
    descriptor and compressed bytes; it must raise on any staging failure.
    On failure discard_staged is attempted and no complete result is returned.
    The report is already materialized by the shared engine; this bounds
    additional serialization by the summary, one trade, and one page.
    """
    if (not callable(stage_page) or not callable(discard_staged) or
            type(max_trades) is not int or max_trades < 0 or
            type(max_page_bytes) is not int or not 2 <= max_page_bytes <= MAX_PAGE_BYTES or
            type(max_report_bytes) is not int or not 2 <= max_report_bytes <= MAX_REPORT_BYTES or
            type(max_summary_bytes) is not int or not 2 <= max_summary_bytes <= MAX_SUMMARY_BYTES):
        raise ValueError("invalid trade staging budgets or sink")
    if not _valid_scope(report) or type(report["result"].get("trades")) is not list:
        raise ValueError("completed historical report required")
    trades = report["result"]["trades"]
    if len(trades) > max_trades or any(type(trade) is not dict for trade in trades):
        raise ValueError("invalid or over-budget completed trade list")
    original_count = len(trades)
    report_sha, report_len = _witness(report, max_report_bytes)
    # Copy only the two map envelopes. Every other field is preserved,
    # including a different nested "trades", missing/null fields and lists.
    summary = dict(report, result={k: v for k, v in report["result"].items() if k != "trades"})
    summary_json = _summary_bytes(summary, max_summary_bytes)
    summary_sha = sha256(summary_json).hexdigest()

    pages, entries = [], []
    page_len, count = 2, 0
    trade_digest, trade_bytes = sha256(b"["), 1

    def flush():
        nonlocal entries, page_len
        if not entries:
            return
        raw = b"[" + b",".join(entries) + b"]"
        if len(raw) != page_len or len(raw) > max_page_bytes:
            raise ValueError("invalid trade page size")
        payload = zlib.compress(raw)
        if len(payload) > MAX_COMPRESSED_PAGE_BYTES:
            raise ValueError("compressed trade page exceeds budget")
        desc = TradePage(len(pages), count-len(entries), len(entries), len(raw), len(payload),
                         sha256(raw).hexdigest(), sha256(payload).hexdigest())
        stage_page(desc, payload)
        pages.append(desc)
        entries, page_len = [], 2

    try:
        # List order is the actual model's global trade ordinal. Never sort
        # by date, P/L, trade ID or locale, or flatten basket leg records.
        for trade in trades:
            encoded = _canonical(trade)
            if len(encoded) + 2 > max_page_bytes:
                raise ValueError("individual trade exceeds staging page budget")
            if entries and page_len + 1 + len(encoded) > max_page_bytes:
                flush()
            page_len += len(encoded) + (1 if entries else 0)
            entries.append(encoded)
            if count:
                trade_digest.update(b",")
                trade_bytes += 1
            trade_digest.update(encoded)
            trade_bytes += len(encoded)
            count += 1
            if count > original_count:
                raise ValueError("completed trade list changed during staging")
        flush()
        if count != original_count or _witness(report, max_report_bytes) != (report_sha, report_len):
            raise ValueError("completed report changed during trade staging")
        trade_digest.update(b"]")
        manifest = TradeResultManifest(report_sha, report_len, summary_sha, len(summary_json),
                                       trade_digest.hexdigest(), trade_bytes+1, count, tuple(pages))
        return StagedTradeResult(summary_json, manifest)
    except BaseException as exc:
        try:
            discard_staged()
        except BaseException as cleanup:
            exc.add_note("trade staging discard failed; no complete result exists")
            exc.add_note(f"discard error type: {type(cleanup).__name__}")
        raise


def _manifest(staged):
    if type(staged) is not StagedTradeResult or type(staged.manifest) is not TradeResultManifest:
        raise ValueError("complete staged trade result required")
    m = staged.manifest
    if (not all(_hash_valid(x) for x in (m.report_sha256, m.summary_sha256, m.trade_list_sha256)) or
            type(m.report_bytes) is not int or not 2 <= m.report_bytes <= MAX_REPORT_BYTES or
            type(m.summary_bytes) is not int or not 2 <= m.summary_bytes <= MAX_SUMMARY_BYTES or
            type(m.trade_list_bytes) is not int or not 2 <= m.trade_list_bytes <= m.report_bytes or
            type(m.trade_count) is not int or m.trade_count < 0 or type(m.pages) is not tuple):
        raise ValueError("invalid trade result manifest")
    first, raw_total = 0, 0
    for ordinal, p in enumerate(m.pages):
        if (type(p) is not TradePage or type(p.ordinal) is not int or p.ordinal != ordinal or
                type(p.first_trade) is not int or p.first_trade != first or
                type(p.trade_count) is not int or p.trade_count <= 0 or
                type(p.raw_bytes) is not int or not 2 <= p.raw_bytes <= MAX_PAGE_BYTES or
                type(p.compressed_bytes) is not int or not 0 < p.compressed_bytes <= MAX_COMPRESSED_PAGE_BYTES or
                not _hash_valid(p.raw_sha256) or not _hash_valid(p.compressed_sha256)):
            raise ValueError("invalid trade page ordinal or descriptor")
        first += p.trade_count
        raw_total += p.raw_bytes
    if (first != m.trade_count or
            m.trade_list_bytes != (raw_total - len(m.pages)+1 if m.pages else 2) or
            (not m.pages and m.trade_list_sha256 != sha256(b"[]").hexdigest())):
        raise ValueError("invalid trade result manifest totals")
    if (not isinstance(staged.summary_json, bytes) or len(staged.summary_json) != m.summary_bytes or
            sha256(staged.summary_json).hexdigest() != m.summary_sha256):
        raise ValueError("trade result summary evidence mismatch")
    return m


def _decode_summary(staged):
    try:
        summary = json.loads(staged.summary_json)
        if (not _valid_scope(summary) or "trades" in summary["result"] or
                _canonical(summary) != staged.summary_json):
            raise ValueError("invalid canonical trade-free summary")
    except (UnicodeError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError("invalid trade-free report summary") from exc
    return summary


def _decode_page(desc, payload):
    if (not isinstance(payload, bytes) or len(payload) != desc.compressed_bytes or
            sha256(payload).hexdigest() != desc.compressed_sha256):
        raise ValueError("trade page compressed evidence mismatch")
    stream = zlib.decompressobj()
    try:
        raw = stream.decompress(payload, desc.raw_bytes+1)
    except zlib.error as exc:
        raise ValueError("invalid compressed trade page") from exc
    if (len(raw) != desc.raw_bytes or not stream.eof or stream.unused_data or
            stream.unconsumed_tail or sha256(raw).hexdigest() != desc.raw_sha256):
        raise ValueError("trade page raw evidence mismatch")
    try:
        data = json.loads(raw)
        if (type(data) is not list or len(data) != desc.trade_count or
                any(type(trade) is not dict for trade in data) or _canonical(data) != raw):
            raise ValueError("trade page count or canonical bytes mismatch")
    except (UnicodeError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError("invalid trade page JSON") from exc
    return raw, data


def verify_staged_trade_result(staged, fetch_page):
    """Rebuild the exact canonical report witness, one private page at a time.

    A future store must perform this verification on its staged bytes before
    authoritative publication. No full reconstructed report is retained.
    """
    m = _manifest(staged)
    if not callable(fetch_page):
        raise ValueError("invalid trade page source")
    summary = _decode_summary(staged)
    report_hash, trade_hash = sha256(), sha256()
    report_len, trade_len = 0, 0

    def emit(chunk, *, trade=False):
        nonlocal report_len, trade_len
        report_hash.update(chunk)
        report_len += len(chunk)
        if report_len > m.report_bytes:
            raise ValueError("reconstructed report exceeds witness")
        if trade:
            trade_hash.update(chunk)
            trade_len += len(chunk)

    def value(item):
        for chunk in canonical_dataset_chunks(item):
            emit(chunk)

    def trade_list():
        emit(b"[", trade=True)
        for index, page in enumerate(m.pages):
            raw, parsed = _decode_page(page, fetch_page(page.ordinal))
            del parsed
            if index:
                emit(b",", trade=True)
            emit(memoryview(raw)[1:-1], trade=True)
        emit(b"]", trade=True)

    def result_map():
        emit(b"{")
        for index, key in enumerate(sorted((*summary["result"], "trades"))):
            if index:
                emit(b",")
            emit(_canonical(key) + b":")
            if key == "trades":
                trade_list()
            else:
                value(summary["result"][key])
        emit(b"}")

    emit(b"{")
    for index, key in enumerate(sorted(summary)):
        if index:
            emit(b",")
        emit(_canonical(key) + b":")
        if key == "result":
            result_map()
        else:
            value(summary[key])
    emit(b"}")
    if (report_hash.hexdigest(), report_len, trade_hash.hexdigest(), trade_len) != (
            m.report_sha256, m.report_bytes, m.trade_list_sha256, m.trade_list_bytes):
        raise ValueError("reconstructed report or trade list witness mismatch")
    return m.report_sha256


def read_staged_trade(staged, report_sha256, trade_ordinal, fetch_page):
    """Read one exact ordinal from a trusted and fully verified report seal."""
    m = _manifest(staged)
    if (m.report_sha256 != report_sha256 or type(trade_ordinal) is not int or
            trade_ordinal < 0 or not callable(fetch_page)):
        raise ValueError("invalid staged trade read scope")
    if trade_ordinal >= m.trade_count:
        return None
    index = bisect_right([p.first_trade for p in m.pages], trade_ordinal)-1
    p = m.pages[index]
    _, trades = _decode_page(p, fetch_page(p.ordinal))
    return trades[trade_ordinal-p.first_trade]
