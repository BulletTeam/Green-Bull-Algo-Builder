"""Pure staged chart pages for a completed historical model report.

A prerequisite only: no route, storage, schema, writer, or admission limit is
changed. The caller supplies the unchanged one-trade chart renderer and a
private staging sink. No page is an authoritative result until a separately
authorized store commits a complete manifest and report together.
"""
from bisect import bisect_left
from copy import deepcopy
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import zlib

from gb_backend.database.retained_dataset_digest import canonical_dataset_chunks


MAX_PAGE_BYTES = 4 * 1024 * 1024
MAX_COMPRESSED_PAGE_BYTES = MAX_PAGE_BYTES + 64 * 1024
MAX_REPORT_BYTES = 16 * 1024 * 1024


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _report_witness(report):
    digest, length = sha256(), 0
    for chunk in canonical_dataset_chunks(report):
        length += len(chunk)
        if length > MAX_REPORT_BYTES:
            raise ValueError("report exceeds witness budget")
        digest.update(chunk)
    return digest.hexdigest(), length


@dataclass(frozen=True, slots=True)
class ChartPage:
    ordinal: int
    keys: tuple
    raw_bytes: int
    compressed_bytes: int
    raw_sha256: str
    compressed_sha256: str


@dataclass(frozen=True, slots=True)
class ChartPageManifest:
    report_sha256: str
    report_bytes: int
    chart_map_sha256: str
    chart_map_bytes: int
    chart_count: int
    pages: tuple

    def as_dict(self):
        return asdict(self)


def _scope(report, max_charts, max_legs_per_trade):
    if (type(report) is not dict or report.get("backtest_performed") is not True or
            report.get("execution_eligible") is not False or report.get("live_orders_enabled") is not False or
            type(report.get("result")) is not dict or
            type(report["result"].get("trades")) is not list):
        raise ValueError("completed historical report required")
    trades = report["result"]["trades"]
    if len(trades) > max_charts:
        raise ValueError("chart count exceeds staging budget")
    counts, total = [], 0
    for trade in trades:
        if type(trade) is not dict:
            raise ValueError("invalid completed trade")
        if trade.get("basket"):
            legs = trade.get("legs")
            if type(legs) is not list or not legs or any(type(leg) is not dict for leg in legs):
                raise ValueError("invalid completed basket legs")
            count = len(legs)
        else:
            count = 1
        if count > max_legs_per_trade:
            raise ValueError("individual trade exceeds leg staging budget")
        total += count
        if total > max_charts:
            raise ValueError("chart count exceeds staging budget")
        counts.append(count)
    return trades, counts, total


def stage_chart_pages(report, render_trade, stage_page, discard_staged, *,
                      max_archive_bytes, max_charts, max_legs_per_trade,
                      max_page_bytes=MAX_PAGE_BYTES, max_packed_bytes=None, max_pages=None):
    """Build a complete manifest without retaining all rendered charts/pages.

    render_trade receives one copied trade and returns the existing local
    chart map (keys 0:0, 0:1, ...). stage_page receives each independent
    compressed page and immutable descriptor. It MUST stage privately;
    neither this helper nor stage_page may publish a partial result. On any
    failure discard_staged is called and no manifest is returned. Only the
    caller's future atomic commit can make a completed report readable.

    Aggregate/count/leg bounds are explicit caller budgets for this isolated
    helper, not changes to the current saved Backtest route or store limits.
    Optional packed-byte and page-count budgets are independent of raw bytes.
    One renderer's returned trade map and one encoded page are resident.
    """
    if (not all(callable(x) for x in (render_trade, stage_page, discard_staged)) or
            type(max_archive_bytes) is not int or max_archive_bytes < 2 or
            type(max_charts) is not int or max_charts < 0 or
            type(max_legs_per_trade) is not int or max_legs_per_trade <= 0 or
            type(max_page_bytes) is not int or not 2 <= max_page_bytes <= MAX_PAGE_BYTES or
            (max_packed_bytes is not None and (type(max_packed_bytes) is not int or max_packed_bytes<1)) or
            (max_pages is not None and (type(max_pages) is not int or max_pages<1))):
        raise ValueError("invalid chart staging budgets or sink")
    trades, counts, expected_count = _scope(report, max_charts, max_legs_per_trade)
    report_sha, report_len = _report_witness(report)
    whole = sha256(b"{")
    whole_len, count = 1, 0
    entries, keys, pages = [], [], []
    page_len, packed_total = 2, 0

    def flush():
        nonlocal entries, keys, page_len, packed_total
        if not entries:
            return
        raw = b"{" + b",".join(entries) + b"}"
        if len(raw) != page_len or len(raw) > max_page_bytes:
            raise ValueError("invalid chart page size")
        payload = zlib.compress(raw)
        if len(payload) > MAX_COMPRESSED_PAGE_BYTES:
            raise ValueError("compressed chart page exceeds staging budget")
        if max_pages is not None and len(pages)>=max_pages:
            raise ValueError("chart page count exceeds staging budget")
        if max_packed_bytes is not None and packed_total+len(payload)>max_packed_bytes:
            raise ValueError("packed chart archive exceeds staging budget")
        desc = ChartPage(len(pages), tuple(keys), len(raw), len(payload),
                         sha256(raw).hexdigest(), sha256(payload).hexdigest())
        stage_page(desc, payload)
        pages.append(desc)
        packed_total += len(payload)
        entries, keys, page_len = [], [], 2

    try:
        # Canonical JSON sorts the *string* keys, not numeric ordinals.
        # Sorting by prefix with its colon preserves exactly "10:" < "1:".
        for index in sorted(range(len(trades)), key=lambda i: f"{i}:"):
            rendered = render_trade(deepcopy(trades[index]))
            expected_local = {f"0:{j}" for j in range(counts[index])}
            if type(rendered) is not dict or set(rendered) != expected_local:
                raise ValueError("rendered trade chart identities differ from report")
            for leg in sorted(range(counts[index]), key=lambda j: str(j)):
                key = f"{index}:{leg}"
                chart = rendered[f"0:{leg}"]
                if type(chart) is not dict:
                    raise ValueError("invalid rendered chart")
                entry = _canonical(key) + b":" + _canonical(chart)
                if len(entry) + 2 > max_page_bytes:
                    raise ValueError("individual chart exceeds staging page budget")
                extra = len(entry) + (1 if count else 0)
                if whole_len + extra + 1 > max_archive_bytes:
                    raise ValueError("chart archive exceeds staging aggregate budget")
                if entries and page_len + 1 + len(entry) > max_page_bytes:
                    flush()
                page_len += len(entry) + (1 if entries else 0)
                entries.append(entry)
                keys.append(key)
                if count:
                    whole.update(b",")
                whole.update(entry)
                whole_len += extra
                count += 1
            del rendered
        flush()
        if count != expected_count or _report_witness(report) != (report_sha, report_len):
            raise ValueError("completed report changed during chart staging")
        whole.update(b"}")
        return ChartPageManifest(report_sha, report_len, whole.hexdigest(),
                                 whole_len + 1, count, tuple(pages))
    except BaseException as exc:
        try:
            discard_staged()
        except BaseException as cleanup:
            exc.add_note("chart staging discard failed; no complete manifest exists")
            exc.add_note(f"discard error type: {type(cleanup).__name__}")
        raise


def _decode_page(desc, payload):
    if (not isinstance(payload, bytes) or len(payload) != desc.compressed_bytes or
            sha256(payload).hexdigest() != desc.compressed_sha256 or
            type(desc.raw_bytes) is not int or not 2 <= desc.raw_bytes <= MAX_PAGE_BYTES):
        raise ValueError("chart page compressed evidence mismatch")
    stream = zlib.decompressobj()
    try:
        raw = stream.decompress(payload, desc.raw_bytes + 1)
    except zlib.error as exc:
        raise ValueError("invalid compressed chart page") from exc
    if (len(raw) != desc.raw_bytes or not stream.eof or stream.unused_data or
            stream.unconsumed_tail or sha256(raw).hexdigest() != desc.raw_sha256):
        raise ValueError("chart page raw evidence mismatch")
    try:
        data = json.loads(raw)
        if (type(data) is not dict or tuple(data) != desc.keys or
                any(type(v) is not dict for v in data.values()) or _canonical(data) != raw):
            raise ValueError("chart page keys or canonical bytes mismatch")
    except (UnicodeError, RecursionError, json.JSONDecodeError) as exc:
        raise ValueError("invalid chart page JSON") from exc
    return data


def _hash_valid(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _validate_manifest(manifest):
    if (not _hash_valid(manifest.report_sha256) or not _hash_valid(manifest.chart_map_sha256)):
        raise ValueError("invalid staged chart manifest hash")
    if (type(manifest.report_bytes) is not int or not 0 < manifest.report_bytes <= MAX_REPORT_BYTES or
            type(manifest.chart_count) is not int or manifest.chart_count < 0 or
            type(manifest.chart_map_bytes) is not int or manifest.chart_map_bytes < 2 or
            type(manifest.pages) is not tuple):
        raise ValueError("invalid staged chart manifest")
    count, total, previous = 0, 0, None
    for ordinal, page in enumerate(manifest.pages):
        if (type(page) is not ChartPage or type(page.ordinal) is not int or page.ordinal != ordinal or
                type(page.keys) is not tuple or not page.keys or
                type(page.raw_bytes) is not int or not 2 <= page.raw_bytes <= MAX_PAGE_BYTES or
                type(page.compressed_bytes) is not int or not 0 < page.compressed_bytes <= MAX_COMPRESSED_PAGE_BYTES or
                not _hash_valid(page.raw_sha256) or not _hash_valid(page.compressed_sha256)):
            raise ValueError("invalid staged chart page descriptor")
        for key in page.keys:
            if type(key) is not str or (previous is not None and previous >= key):
                raise ValueError("invalid staged chart key ordering")
            parts = key.split(":")
            if len(parts) != 2 or any(not x.isascii() or not x.isdigit() or
                                      (len(x) > 1 and x[0] == "0") for x in parts):
                raise ValueError("invalid staged chart key identity")
            previous = key
            count += 1
        total += page.raw_bytes
    if (count != manifest.chart_count or
            manifest.chart_map_bytes != (total - len(manifest.pages) + 1 if manifest.pages else 2) or
            (not manifest.pages and manifest.chart_map_sha256 != sha256(b"{}").hexdigest())):
        raise ValueError("invalid staged chart manifest totals")


def validate_chart_archive_budget(manifest, *, max_archive_bytes, max_packed_bytes=None, max_pages=None):
    """Independent check against the frozen manifest before fetching pages.

    Page decoding additionally verifies actual compressed lengths/checksums.
    A manifest cannot substitute a packed total for raw canonical map size.
    """
    _validate_manifest(manifest)
    if (type(max_archive_bytes) is not int or max_archive_bytes<2 or
            (max_packed_bytes is not None and (type(max_packed_bytes) is not int or max_packed_bytes<1)) or
            (max_pages is not None and (type(max_pages) is not int or max_pages<1))):
        raise ValueError("invalid chart archive verification budgets")
    if manifest.chart_map_bytes>max_archive_bytes:
        raise ValueError("frozen raw chart archive exceeds budget")
    if max_packed_bytes is not None and sum(page.compressed_bytes for page in manifest.pages)>max_packed_bytes:
        raise ValueError("frozen packed chart archive exceeds budget")
    if max_pages is not None and len(manifest.pages)>max_pages:
        raise ValueError("frozen chart page count exceeds budget")


def read_staged_chart(manifest, report_sha256, trade_index, leg_index, fetch_page):
    """Check exactly one page from a trusted, complete manifest.

    No access control or publication is implemented here; the future store
    must establish authoritative owner/revision/report binding before use.
    """
    if (type(manifest) is not ChartPageManifest or manifest.report_sha256 != report_sha256 or
            not callable(fetch_page) or type(trade_index) is not int or type(leg_index) is not int or
            min(trade_index, leg_index) < 0):
        raise ValueError("invalid staged chart read scope")
    _validate_manifest(manifest)
    key = f"{trade_index}:{leg_index}"
    if not manifest.pages:
        return None
    end_keys = [p.keys[-1] for p in manifest.pages]
    index = bisect_left(end_keys, key)
    if index == len(manifest.pages):
        return None
    page = manifest.pages[index]
    if key not in page.keys:
        return None
    return _decode_page(page, fetch_page(page.ordinal))[key]
