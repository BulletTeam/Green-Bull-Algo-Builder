"""Authoritative paginated Backtest report/chart store (PostgreSQL only).

Pages are staged privately by short, separate transactions (never while a
chart is generated), bound to owner/run/revision/request, and become a result
only through one atomic seal insert whose trigger re-verifies every page.
Legacy core_101 rows stay readable through pg_backtest_reports.
"""
import json
from uuid import UUID
from sqlalchemy import text
from desk_auth import Denied
from .backtest_chart_pages import (ChartPage, ChartPageManifest, read_staged_chart,
                                   stage_chart_pages)
from .backtest_trade_pages import (StagedTradeResult, TradePage, TradeResultManifest,
                                   _decode_page as _decode_trade_page,
                                   stage_trade_result, verify_staged_trade_result)

MAX_TRADES = 100_000
MAX_CHARTS_COUNT = 100_000
MAX_LEGS_PER_TRADE = 1024
MAX_STAGED_BYTES = 96 * 1024 * 1024        # one owner's never-sealed staging
MAX_OWNER_STORED = 1024 * 1024 * 1024      # one owner's sealed paginated reports
STALE_STAGING = "1 hour"


def _q(c, sql, **params):
    return c.execute(text(sql), params)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sealed(c, owner, run_id):
    return _q(c, """SELECT strategy_id,revision_hash,request_hash,input_snapshot,input_snapshot_json,
        summary_json,report_sha256,report_bytes,trade_manifest,chart_manifest
        FROM gb_private.backtest_report_seals WHERE owner_id=:u AND run_id=:r""",
              u=owner, r=run_id).mappings().first()


def _fetch(c, owner, run_id, kind):
    def fetch_page(ordinal):
        row = _q(c, """SELECT payload FROM gb_private.backtest_report_pages
            WHERE owner_id=:u AND run_id=:r AND kind=:k AND ordinal=:o""",
                 u=owner, r=run_id, k=kind, o=ordinal).first()
        if row is None:
            raise ValueError("sealed page missing")
        return bytes(row[0])
    return fetch_page


def _trade_manifest(value):
    pages = tuple(TradePage(**p) for p in value["pages"])
    return TradeResultManifest(**dict(value, pages=pages))


def _chart_manifest(value):
    pages = tuple(ChartPage(**dict(p, keys=tuple(p["keys"]))) for p in value["pages"])
    return ChartPageManifest(**dict(value, pages=pages))


def _staged(row):
    return StagedTradeResult(bytes(row["summary_json"]), _trade_manifest(row["trade_manifest"]))


def _sealed_response(c, owner, run_id, row):
    """Rebuild the exact report from verified pages; no engine rerun."""
    try:
        staged = _staged(row)
        fetch = _fetch(c, owner, run_id, "trade")
        verify_staged_trade_result(staged, fetch)
        report = json.loads(staged.summary_json)
        trades = []
        for page in staged.manifest.pages:
            trades.extend(_decode_trade_page(page, fetch(page.ordinal))[1])
        report["result"]["trades"] = trades
    except (ValueError, KeyError, TypeError):
        raise Denied("backtest_report_unavailable") from None
    return dict(report, run_id=str(run_id), input_snapshot=row["input_snapshot"],
                input_snapshot_canonical_json=row["input_snapshot_json"])


def _sealed_chart(c, owner, run_id, row, trade_index, leg_index):
    try:
        chart = read_staged_chart(_chart_manifest(row["chart_manifest"]), row["report_sha256"],
                                  trade_index, leg_index, _fetch(c, owner, run_id, "chart"))
    except (ValueError, KeyError, TypeError):
        raise Denied("backtest_report_unavailable") from None
    if chart is None:
        raise Denied("not_found")
    return chart


def _stage_sink(workspace, owner, run_id, kind, revision, digest):
    def stage_page(desc, payload):
        with workspace() as (c, principal):
            if principal != owner:
                raise Denied("not_found")
            _q(c, """INSERT INTO gb_private.backtest_report_pages
                (owner_id,run_id,kind,ordinal,revision_hash,request_hash,raw_bytes,raw_sha256,compressed_sha256,payload)
                VALUES(:u,:r,:k,:o,:h,:d,:rb,:rs,:cs,:p) ON CONFLICT (owner_id,run_id,kind,ordinal) DO NOTHING""",
               u=owner, r=run_id, k=kind, o=desc.ordinal, h=revision, d=digest, rb=desc.raw_bytes,
               rs=desc.raw_sha256, cs=desc.compressed_sha256, p=payload)
            stored = _q(c, """SELECT revision_hash,request_hash,raw_sha256,compressed_sha256
                FROM gb_private.backtest_report_pages
                WHERE owner_id=:u AND run_id=:r AND kind=:k AND ordinal=:o""",
                        u=owner, r=run_id, k=kind, o=desc.ordinal).first()
            if tuple(stored) != (revision, digest, desc.raw_sha256, desc.compressed_sha256):
                raise Denied("backtest_run_conflict")
    return stage_page


def _discard(workspace, owner, run_id):
    def discard():
        with workspace() as (c, principal):
            if principal != owner:
                raise Denied("not_found")
            # RLS permits deleting only never-sealed staging.
            _q(c, "DELETE FROM gb_private.backtest_report_pages WHERE owner_id=:u AND run_id=:r", u=owner, r=run_id)
    return discard


def retain_paged(workspace, owner, run_id, digest, saved, result, charts):
    """First successful seal wins; an identical replay returns the original report."""
    from .pg_backtest_reports import MAX_CHARTS, previous
    sid = UUID(saved["strategy_id"])
    revision = saved["snapshot_hash"]
    with workspace() as (c, principal):
        if principal != owner:
            raise Denied("not_found")
        existing = previous(c, owner, run_id, digest, sid, revision)
        if existing is not None:
            return existing
        if (result.get("backtest_performed") is not True or result.get("live_orders_enabled") is not False
                or result.get("strategy_id") != str(sid) or result.get("snapshot_hash") != revision
                or result.get("execution_eligible") is not False):
            raise Denied("backtest_report_scope_mismatch")
        dataset = result.get("dataset")
        dataset_sha = dataset.get("dataset_sha256") if isinstance(dataset, dict) else None
        if (not isinstance(dataset_sha, str) or len(dataset_sha) != 64
                or not isinstance(dataset.get("scope"), dict)):
            raise Denied("backtest_report_scope_mismatch")
        # Abandoned staging never accumulates; then bound this owner's live footprint.
        _q(c, """DELETE FROM gb_private.backtest_report_pages WHERE owner_id=:u
            AND staged_at<now()-CAST(:age AS interval) AND run_id<>:r""", u=owner, age=STALE_STAGING, r=run_id)
        staged_bytes = _q(c, """SELECT coalesce(sum(octet_length(payload)),0) FROM gb_private.backtest_report_pages p
            WHERE owner_id=:u AND NOT EXISTS(SELECT 1 FROM gb_private.backtest_report_seals s
            WHERE s.owner_id=p.owner_id AND s.run_id=p.run_id)""", u=owner).scalar()
        stored_bytes = _q(c, "SELECT coalesce(sum(stored_bytes),0) FROM gb_private.backtest_report_seals WHERE owner_id=:u",
                          u=owner).scalar()
        if staged_bytes > MAX_STAGED_BYTES or stored_bytes > MAX_OWNER_STORED:
            raise ValueError("Backtest report storage quota reached")
    report = result
    snapshot = saved["settings"]
    snapshot_json = canonical(snapshot)
    trade_sink = _stage_sink(workspace, owner, run_id, "trade", revision, digest)
    chart_sink = _stage_sink(workspace, owner, run_id, "chart", revision, digest)
    discard = _discard(workspace, owner, run_id)
    try:
        staged = stage_trade_result(report, trade_sink, discard, max_trades=MAX_TRADES)
        order = iter(sorted(range(len(report["result"]["trades"])), key=lambda i: f"{i}:"))

        def render_trade(trade):
            index = next(order)
            prefix = f"{index}:"
            local = {}
            for key, chart in charts.items():
                if key.startswith(prefix) and key[len(prefix):].isdigit():
                    local["0:" + key[len(prefix):]] = chart
            return local
        chart_manifest = stage_chart_pages(report, render_trade, chart_sink, discard,
                                           max_archive_bytes=MAX_CHARTS, max_charts=MAX_CHARTS_COUNT,
                                           max_legs_per_trade=MAX_LEGS_PER_TRADE)
        if chart_manifest.report_sha256 != staged.manifest.report_sha256:
            raise ValueError("report witness differs between trade and chart staging")
        trade_pages = [p for p in staged.manifest.pages]
        stored = (sum(p.compressed_bytes for p in trade_pages) +
                  sum(p.compressed_bytes for p in chart_manifest.pages) + len(staged.summary_json))
        summary = json.loads(staged.summary_json)
        source_binding = dict(scope=dataset["scope"], reviewed_open_dates=dataset.get("reviewed_open_dates"),
                              spot_source=result.get("spot_source"))
        with workspace() as (c, principal):
            if principal != owner:
                raise Denied("not_found")
            from .pg_strategy_library import lock_active_revision
            lock_active_revision(c, owner, sid, revision, instrument=saved["instrument"])
            existing = previous(c, owner, run_id, digest, sid, revision)
            if existing is not None:
                return existing
            _q(c, """INSERT INTO gb_private.backtest_report_seals
                (owner_id,run_id,strategy_id,revision_hash,request_hash,input_snapshot,input_snapshot_json,
                 dataset_sha256,source_binding,summary,summary_json,report_sha256,report_bytes,
                 trade_manifest,chart_manifest,stored_bytes)
                VALUES(:u,:r,:s,:h,:d,CAST(:i AS jsonb),:ij,:ds,CAST(:sb AS jsonb),CAST(:sm AS jsonb),:sj,
                 :rs,:rb,CAST(:tm AS jsonb),CAST(:cm AS jsonb),:sz) ON CONFLICT (owner_id,run_id) DO NOTHING""",
               u=owner, r=run_id, s=sid, h=revision, d=digest, i=snapshot_json, ij=snapshot_json, ds=dataset_sha,
               sb=canonical(source_binding), sm=canonical(summary), sj=staged.summary_json,
               rs=staged.manifest.report_sha256, rb=staged.manifest.report_bytes,
               tm=canonical(staged.manifest.as_dict()), cm=canonical(chart_manifest.as_dict()), sz=stored)
            sealed = previous(c, owner, run_id, digest, sid, revision)
            if sealed is None:
                raise Denied("backtest_persistence_unavailable")
            return sealed
    except BaseException:
        try:
            discard()
        except BaseException:
            pass  # a stale sweep removes it; an unsealed page is never readable
        raise
