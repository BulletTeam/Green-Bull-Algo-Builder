"""Opt-in PostgreSQL store for immutable, privately staged Backtest pages.

The caller supplies an authenticated workspace transaction factory and exact
source/receipt binding recheck. No provider call, rendering, or archive scan
is performed in a database transaction. Only a verified frozen attempt can
become an authoritative completed report; failed attempts remain private.
"""
from dataclasses import asdict
from contextlib import nullcontext
from functools import wraps
from hashlib import sha256
import json
from uuid import UUID, uuid4
from sqlalchemy.exc import DBAPIError

from desk_auth import Denied
from . import pg_backtest_reports as reports
from .pg_strategy_library import lock_active_revision, revision_hash_valid
from . import backtest_chart_pages as charts
from . import backtest_trade_pages as trades

PAGED = "paged_v1"


def _q(c, sql, **params):
    return reports._q(c, sql, **params)


def _canonical(value):
    return reports.canonical(value).encode("utf-8")


def _binding_hash(binding):
    if type(binding) is not dict or not binding or any(type(k) is not str for k in binding):
        raise ValueError("exact source and coverage binding required")
    return sha256(_canonical(binding)).hexdigest()


def _identity(owner, run_id, attempt_id):
    return dict(u=owner, r=run_id, a=attempt_id)


def _private(c, owner, run_id, attempt_id):
    # Workspace already determines owner from authentication. This local
    # attempt capability dies at transaction end; there is no public route.
    _q(c, "SELECT set_config('gb.backtest_attempt_id',:a,true)", a=str(attempt_id))
    return _identity(owner, run_id, attempt_id)


def _winner(c, owner, run_id, digest, strategy_id, revision, source_hash):
    row = reports._record(c, owner, run_id)
    if row is None:
        return None
    if (row["request_hash"] != digest or str(row["strategy_id"]) != str(strategy_id)
            or row["revision_hash"] != revision):
        raise Denied("backtest_run_conflict")
    if row["storage_format"] == PAGED:
        attempt = _q(c, """SELECT source_hash FROM gb_private.backtest_paged_attempts
            WHERE owner_id=:u AND run_id=:r AND attempt_id=:a""",
            **_identity(owner, run_id, row["attempt_id"])).mappings().first()
        if attempt is None:
            raise Denied("backtest_persistence_unavailable")
        if attempt["source_hash"] != source_hash:
            raise Denied("backtest_run_conflict")
    elif row["storage_format"] != "legacy_v1":
        raise Denied("backtest_persistence_unavailable")
    return row


def previous_paged(c, owner, run_id, digest, strategy_id, revision, binding):
    rid = reports.parse_run_id(run_id) if isinstance(run_id, str) else run_id
    row = _winner(c, owner, rid, digest, strategy_id, revision, _binding_hash(binding))
    return None if row is None else reports._response(row, rid, c=c, owner=owner)


def _descriptor(desc):
    # JSON normalization is necessary since tuples round-trip as arrays.
    return json.loads(_canonical(asdict(desc)))


def _stage_page(transaction, owner, run_id, attempt_id, kind, desc, payload):
    if (not isinstance(payload, bytes) or len(payload) != desc.compressed_bytes
            or sha256(payload).hexdigest() != desc.compressed_sha256):
        raise ValueError("staging payload differs from descriptor")
    with transaction() as c:
        args = _private(c, owner, run_id, attempt_id)
        _q(c, """INSERT INTO gb_private.backtest_paged_pages
            (owner_id,run_id,attempt_id,kind,ordinal,descriptor,raw_bytes,compressed_bytes,
             raw_sha256,compressed_sha256,payload)
            VALUES(:u,:r,:a,:kind,:ordinal,CAST(:descriptor AS jsonb),
                   :raw,:compressed,:rh,:ch,:payload)""", **args,
            kind=kind, ordinal=desc.ordinal, descriptor=reports.canonical(_descriptor(desc)),
            raw=desc.raw_bytes, compressed=desc.compressed_bytes,
            rh=desc.raw_sha256, ch=desc.compressed_sha256, payload=payload)


def _manifest_dict(manifest):
    return reports.canonical(asdict(manifest))


def _chart_manifest(value):
    if type(value) is not dict or type(value.get("pages")) is not list:
        raise ValueError("invalid stored chart manifest")
    try:
        pages = tuple(charts.ChartPage(**dict(p, keys=tuple(p["keys"]))) for p in value["pages"])
        manifest = charts.ChartPageManifest(**dict(value, pages=pages))
        charts._validate_manifest(manifest)
        return manifest
    except (KeyError, TypeError) as exc:
        raise ValueError("invalid stored chart manifest") from exc


def _trade_manifest(value, summary_json):
    if type(value) is not dict or type(value.get("pages")) is not list:
        raise ValueError("invalid stored trade manifest")
    try:
        pages = tuple(trades.TradePage(**p) for p in value["pages"])
        staged = trades.StagedTradeResult(bytes(summary_json),
                trades.TradeResultManifest(**dict(value, pages=pages)))
        trades._manifest(staged)
        return staged
    except (KeyError, TypeError) as exc:
        raise ValueError("invalid stored trade manifest") from exc


def _fetch_seal(c, owner, run_id, attempt_id):
    row = _q(c, """SELECT report_sha256,report_bytes,summary_json,trade_manifest,chart_manifest
          FROM gb_private.backtest_paged_freezes
          WHERE owner_id=:u AND run_id=:r AND attempt_id=:a""",
          **_identity(owner, run_id, attempt_id)).mappings().first()
    if row is None:
        raise Denied("backtest_persistence_unavailable")
    tm = _trade_manifest(row["trade_manifest"], row["summary_json"])
    cm = _chart_manifest(row["chart_manifest"])
    if ((tm.manifest.report_sha256, tm.manifest.report_bytes) !=
            (row["report_sha256"], row["report_bytes"]) or
            (cm.report_sha256, cm.report_bytes) !=
            (row["report_sha256"], row["report_bytes"])):
        raise ValueError("frozen report witness mismatch")
    return tm, cm


def _fetch_page(c, owner, run_id, attempt_id, kind, desc):
    row = _q(c, """SELECT descriptor,raw_bytes,compressed_bytes,raw_sha256,compressed_sha256,payload
          FROM gb_private.backtest_paged_pages
          WHERE owner_id=:u AND run_id=:r AND attempt_id=:a AND kind=:k AND ordinal=:o""",
          **_identity(owner, run_id, attempt_id), k=kind, o=desc.ordinal).mappings().first()
    if row is None:
        raise ValueError("frozen Backtest page missing")
    if (row["descriptor"] != _descriptor(desc) or row["raw_bytes"] != desc.raw_bytes or
            row["compressed_bytes"] != desc.compressed_bytes or row["raw_sha256"] != desc.raw_sha256 or
            row["compressed_sha256"] != desc.compressed_sha256):
        raise ValueError("frozen Backtest page descriptor mismatch")
    return bytes(row["payload"])


def _verify_charts(manifest, report, fetch_page, max_charts, max_legs_per_trade):
    # Independently check staged key identities against the original completed
    # trade list, then recompute the *whole* canonical map hash in lexical
    # order. The individual page decoder bounds decompression/canonicalization.
    charts._validate_manifest(manifest)
    _, counts, count = charts._scope(report, max_charts, max_legs_per_trade)
    expected = sorted(f"{i}:{j}" for i, n in enumerate(counts) for j in range(n))
    if manifest.chart_count != count:
        raise ValueError("frozen chart count differs from report")
    actual = [key for page in manifest.pages for key in page.keys]
    if actual != expected:
        raise ValueError("frozen chart keys differ from report")
    digest, size = sha256(b"{"), 1
    for n, desc in enumerate(manifest.pages):
        data = charts._decode_page(desc, fetch_page(desc.ordinal))
        raw = _canonical(data)
        if n:
            digest.update(b",")
            size += 1
        digest.update(memoryview(raw)[1:-1])
        size += len(raw) - 2
    digest.update(b"}")
    if (digest.hexdigest(), size+1) != (manifest.chart_map_sha256, manifest.chart_map_bytes):
        raise ValueError("frozen chart map witness mismatch")


def _quota_errors(fn):
    @wraps(fn)
    def invoke(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except DBAPIError as exc:
            if getattr(exc.orig,"sqlstate",getattr(exc.orig,"pgcode",None))=="GB001":
                raise Denied("backtest_staging_quota_unavailable") from None
            raise
    return invoke


@_quota_errors
def retain_paged(transaction, owner, run_id, digest, saved, result, render_trade, *,
                 binding, recheck_binding, max_archive_bytes, max_charts,
                 max_legs_per_trade, max_trades, publication_guard=None,bounded_policy=None):
    """Stage, freeze, verify and atomically select one complete private attempt.

    transaction: zero-argument context factory for a fresh authenticated
    workspace connection. recheck_binding(c): fresh exact trusted binding
    (including source/receipt/run scope) in the final short transaction.
    publication_guard is an optional trusted context factory entered only after
    frozen verification, before the final core transaction (market lock first).
    A trusted bounded_policy opts into the existing trade-free summary read
    after sealing, and exact report/summary budgets. Legacy callers still
    receive the original fully reconstructed report.
    Limits are mandatory internal budgets, not changes to the legacy API.
    On interruption there is deliberately no runtime DELETE; unselected
    attempts are unobservable through completed-report readers.
    """
    if (not callable(transaction) or not callable(recheck_binding) or not callable(render_trade)
            or (publication_guard is not None and not callable(publication_guard))):
        raise ValueError("invalid paged Backtest transaction or renderer")
    if bounded_policy is not None:
        from .backtest_long_saved_policy import LongSavedBacktestPolicy
        if (type(bounded_policy) is not LongSavedBacktestPolicy or publication_guard is None or
                bounded_policy.page_limits()!=dict(max_archive_bytes=max_archive_bytes,max_charts=max_charts,
                    max_legs_per_trade=max_legs_per_trade,max_trades=max_trades)):
            raise ValueError("invalid bounded long Backtest retention policy")
        bounded_policy.validate_report(result)

    def response(c,row,rid):
        if bounded_policy is not None:
            from .pg_backtest_result_views import read_result_summary
            return read_result_summary(c,owner,rid)
        return reports._response(row,rid,c=c,owner=owner)

    rid = reports.parse_run_id(run_id) if isinstance(run_id, str) else run_id
    if type(rid) is not UUID or not revision_hash_valid(digest):
        raise Denied("invalid_backtest_run")
    sid = reports.parse_run_id(saved["strategy_id"])
    revision, snapshot = saved["snapshot_hash"], saved["settings"]
    if (not revision_hash_valid(revision) or sha256(_canonical(snapshot)).hexdigest() != revision
            or type(result) is not dict or result.get("backtest_performed") is not True
            or result.get("live_orders_enabled") is not False or result.get("execution_eligible") is not False
            or result.get("strategy_id") != str(sid) or result.get("snapshot_hash") != revision
            or ("instrument" in result and result["instrument"] != saved["instrument"])):
        raise Denied("backtest_report_scope_mismatch")
    source_hash = _binding_hash(binding)
    attempt_id = uuid4()
    with transaction() as c:
        existing = _winner(c, owner, rid, digest, sid, revision, source_hash)
        if existing is not None:
            return response(c,existing,rid)
        lock_active_revision(c, owner, sid, revision, instrument=saved["instrument"])
        _q(c, """INSERT INTO gb_private.backtest_paged_attempts
           (owner_id,run_id,attempt_id,strategy_id,revision_hash,request_hash,input_snapshot,source_hash)
           VALUES(:u,:r,:a,:s,:h,:d,CAST(:i AS jsonb),:source)""",
           **_private(c, owner, rid, attempt_id), s=sid,h=revision,d=digest,
           i=reports.canonical(snapshot),source=source_hash)

    def stage(kind):
        return lambda desc, payload: _stage_page(transaction, owner, rid, attempt_id, kind, desc, payload)

    def discard():
        # No privileged deletion. The immutable attempt is unpublished.
        pass

    report_limits={} if bounded_policy is None else dict(max_report_bytes=bounded_policy.max_report_bytes,
                                                         max_summary_bytes=bounded_policy.max_summary_bytes)
    staged = trades.stage_trade_result(result, stage("trade"), discard, max_trades=max_trades, **report_limits)
    chart_limits={} if bounded_policy is None else bounded_policy.chart_stage_limits()
    manifest = charts.stage_chart_pages(result, render_trade, stage("chart"), discard,
               max_archive_bytes=max_archive_bytes, max_charts=max_charts,
               max_legs_per_trade=max_legs_per_trade, **chart_limits)
    if ((staged.manifest.report_sha256, staged.manifest.report_bytes) !=
            (manifest.report_sha256, manifest.report_bytes)):
        raise ValueError("chart and trade report witnesses differ")
    # Freeze triggers serialize against page insertion. Verify DB-resident
    # frozen bytes afterwards, with one short read transaction per page.
    with transaction() as c:
        _q(c, """INSERT INTO gb_private.backtest_paged_freezes
           (owner_id,run_id,attempt_id,report_sha256,report_bytes,summary_json,trade_manifest,chart_manifest)
           VALUES(:u,:r,:a,:hash,:size,:summary,CAST(:trade AS jsonb),CAST(:chart AS jsonb))""",
           **_private(c, owner, rid, attempt_id), hash=manifest.report_sha256,
           size=manifest.report_bytes,summary=staged.summary_json,
           trade=_manifest_dict(staged.manifest),chart=_manifest_dict(manifest))
    with transaction() as c:
        _private(c, owner, rid, attempt_id)
        frozen, frozen_chart = _fetch_seal(c, owner, rid, attempt_id)
    if frozen != staged or frozen_chart != manifest:
        raise ValueError("frozen manifest differs from staging witness")
    charts.validate_chart_archive_budget(frozen_chart,max_archive_bytes=max_archive_bytes,**chart_limits)

    def from_frozen(kind, descriptors):
        def fetch(ordinal):
            with transaction() as c:
                _private(c, owner, rid, attempt_id)
                return _fetch_page(c, owner, rid, attempt_id, kind, descriptors[ordinal])
        return fetch

    trades.verify_staged_trade_result(frozen, from_frozen("trade", frozen.manifest.pages))
    _verify_charts(frozen_chart, result, from_frozen("chart", frozen_chart.pages),
                   max_charts, max_legs_per_trade)
    guard=publication_guard or nullcontext
    with guard(), transaction() as c:
        # A prior same-request winner is immutable and can be replayed even
        # after archival; a new publication must recheck active identity and
        # current source/receipt binding. No render/decompression here.
        won = _winner(c, owner, rid, digest, sid, revision, source_hash)
        if won is None:
            lock_active_revision(c, owner, sid, revision, instrument=saved["instrument"])
            if _binding_hash(recheck_binding(c)) != source_hash:
                raise Denied("backtest_report_scope_mismatch")
            if sha256(_canonical(snapshot)).hexdigest() != revision:
                raise Denied("backtest_report_scope_mismatch")
            _q(c, """INSERT INTO gb_private.completed_backtest_reports
              (owner_id,run_id,strategy_id,revision_hash,request_hash,input_snapshot,report,charts,
               storage_format,attempt_id)
              VALUES(:u,:r,:s,:h,:d,CAST(:i AS jsonb),CAST(:p AS jsonb),:charts,:fmt,:a)
              ON CONFLICT(owner_id,run_id) DO NOTHING""",
              **_private(c, owner, rid, attempt_id),s=sid,h=revision,d=digest,
              i=reports.canonical(snapshot),p=frozen.summary_json.decode("utf-8"),
              charts=b"",fmt=PAGED)
            if _winner(c, owner, rid, digest, sid, revision, source_hash) is None:
                raise Denied("backtest_persistence_unavailable")
    # Read the winning attempt after the short selection transaction commits.
    with transaction() as c:
        winner = _winner(c, owner, rid, digest, sid, revision, source_hash)
        if winner is None:
            raise Denied("backtest_persistence_unavailable")
        return response(c,winner,rid)


def _paged(c, owner, run_id, row=None):
    rid = reports.parse_run_id(run_id) if isinstance(run_id, str) else run_id
    row = reports._record(c, owner, rid) if row is None else row
    if row is None or row["storage_format"] != PAGED:
        raise Denied("not_found")
    if row["attempt_id"] is None:
        raise Denied("backtest_persistence_unavailable")
    staged, chart_manifest = _fetch_seal(c, owner, rid, row["attempt_id"])
    summary = trades._decode_summary(staged)
    # Compare in PostgreSQL's JSONB domain (scientific notation may not
    # round-trip through Python's integer/float types). The authoritative
    # report/digest always comes from frozen canonical UTF-8 bytes instead.
    parent_matches = _q(c, """SELECT report=CAST(:summary AS jsonb)
        FROM gb_private.completed_backtest_reports WHERE owner_id=:u AND run_id=:r""",
        u=owner,r=rid,summary=staged.summary_json.decode("utf-8")).scalar_one()
    if (not parent_matches or summary.get("strategy_id") != str(row["strategy_id"])
            or summary.get("snapshot_hash") != row["revision_hash"]):
        raise ValueError("frozen report scope differs from parent")
    return rid, row, staged, chart_manifest, summary


def read_paged_report(c, owner, run_id, row=None):
    rid, row, staged, _, summary = _paged(c, owner, run_id, row)
    restored = []
    for page in staged.manifest.pages:
        _, items = trades._decode_page(page,
                _fetch_page(c, owner, rid, row["attempt_id"], "trade", page))
        restored.extend(items)
    result = dict(summary, result=dict(summary["result"], trades=restored))
    # Preserve original UTF-8 and JSON number spellings independent of PG JSONB.
    if (trades._witness(result, trades.MAX_REPORT_BYTES) !=
            (staged.manifest.report_sha256, staged.manifest.report_bytes) or
        trades._witness(restored, trades.MAX_REPORT_BYTES) !=
            (staged.manifest.trade_list_sha256, staged.manifest.trade_list_bytes) or
            len(restored) != staged.manifest.trade_count):
        raise ValueError("reconstructed paged report witness mismatch")
    return result


def read_paged_chart(c, owner, run_id, trade_index, leg_index, row=None):
    rid, row, staged, manifest, _ = _paged(c, owner, run_id, row)
    chart = charts.read_staged_chart(manifest, staged.manifest.report_sha256,
        trade_index, leg_index, lambda ordinal: _fetch_page(c, owner, rid, row["attempt_id"],
        "chart", manifest.pages[ordinal]))
    if chart is None:
        raise Denied("not_found")
    return chart


def read_paged_trade(c, owner, run_id, trade_ordinal):
    rid, row, staged, _, _ = _paged(c, owner, run_id)
    trade = trades.read_staged_trade(staged, staged.manifest.report_sha256, trade_ordinal,
        lambda ordinal: _fetch_page(c, owner, rid, row["attempt_id"],
        "trade", staged.manifest.pages[ordinal]))
    if trade is None:
        raise Denied("not_found")
    return trade
