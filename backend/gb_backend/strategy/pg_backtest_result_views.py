"""Bounded internal read views for already retained completed Backtests.

No route, production admission, report retention, coverage or execution
change. Paged data is read only from an authoritative immutable owner/run
seal. Legacy rows keep their existing full-report/chart path.
"""
from dataclasses import asdict
from uuid import UUID

from desk_auth import Denied
from . import pg_backtest_reports as reports
from . import pg_backtest_paged as paged
from . import backtest_trade_pages as trades


def _metadata(c, owner, run_id):
    rid = reports.parse_run_id(run_id) if type(run_id) is str else run_id
    if type(rid) is not UUID:
        raise Denied("invalid_backtest_run")
    # Never select the monolithic legacy report in this metadata query.
    row = reports._q(c, """SELECT strategy_id,revision_hash,storage_format
        FROM gb_private.completed_backtest_reports WHERE owner_id=:u AND run_id=:r""",
        u=owner,r=rid).mappings().first()
    if row is None:
        raise Denied("not_found")
    if row["storage_format"] not in ("legacy_v1", paged.PAGED):
        raise Denied("backtest_persistence_unavailable")
    return rid,row


def _scope(rid, row):
    return dict(run_id=str(rid),strategy_id=str(row["strategy_id"]),
                snapshot_hash=row["revision_hash"],storage_format=row["storage_format"])


def read_result_summary(c, owner, run_id):
    """Read a trade-free result and bounded navigation evidence, no pages."""
    rid,row = _metadata(c,owner,run_id)
    scope = _scope(rid,row)
    if row["storage_format"] == paged.PAGED:
        _,_,staged,chart_manifest,summary = paged._paged(c,owner,rid)
        m=staged.manifest
        return dict(scope,summary=summary,paging_available=True,legacy_fallback=None,
            report_sha256=m.report_sha256,report_bytes=m.report_bytes,
            summary_sha256=m.summary_sha256,summary_bytes=m.summary_bytes,
            trade_count=m.trade_count,trade_page_count=len(m.pages),
            chart_count=chart_manifest.chart_count)

    # JSONB projection is performed in PostgreSQL. Old rows have no sealed
    # UTF-8 summary/trade witnesses and no immutable page ordinals. Do not
    # invent those facts or fetch/reconstruct a full legacy report in Python.
    projected=reports._q(c, """WITH projected AS (
        SELECT report #- '{result,trades}' AS summary,
          CASE WHEN jsonb_typeof(report #> '{result,trades}')='array'
            THEN jsonb_array_length(report #> '{result,trades}') ELSE NULL END AS trade_count
        FROM gb_private.completed_backtest_reports
        WHERE owner_id=:u AND run_id=:r AND storage_format='legacy_v1')
        SELECT CASE WHEN octet_length(summary::text)<=:budget THEN summary ELSE NULL END AS summary,
            trade_count
        FROM projected""",u=owner,r=rid,budget=trades.MAX_SUMMARY_BYTES).mappings().first()
    if projected is None:
        raise Denied("not_found")
    # An over-budget legacy summary has an explicit existing full-read
    # fallback. It is not a successful bounded summary or an empty report.
    return dict(scope,summary=projected["summary"],paging_available=False,
        legacy_fallback="legacy_full_report",report_sha256=None,report_bytes=None,
        summary_sha256=None,summary_bytes=None,trade_count=projected["trade_count"],
        trade_page_count=None,chart_count=None)


def read_result_trade_page(c, owner, run_id, page_ordinal):
    """Read exactly one stored contiguous trade page and its seal evidence."""
    if type(page_ordinal) is not int or page_ordinal<0:
        raise Denied("invalid_backtest_trade_page")
    rid,row=_metadata(c,owner,run_id)
    if row["storage_format"]=="legacy_v1":
        raise Denied("legacy_backtest_paging_unavailable")
    _,parent,staged,_,_=paged._paged(c,owner,rid)
    m=staged.manifest
    if page_ordinal>=len(m.pages):
        raise Denied("not_found")
    desc=m.pages[page_ordinal]
    _,items=trades._decode_page(desc,paged._fetch_page(
        c,owner,rid,parent["attempt_id"],"trade",desc))
    return dict(_scope(rid,row),report_sha256=m.report_sha256,report_bytes=m.report_bytes,
        trade_count=m.trade_count,trade_page_count=len(m.pages),page=asdict(desc),trades=items)


def previous_result_summary(c,owner,run_id,digest,strategy_id,revision):
    """Exact internal paged replay without loading a complete old report."""
    rid=reports.parse_run_id(run_id) if type(run_id) is str else run_id
    if type(rid) is not UUID:raise Denied("invalid_backtest_run")
    row=reports._q(c,"""SELECT strategy_id,revision_hash,request_hash,storage_format
        FROM gb_private.completed_backtest_reports WHERE owner_id=:u AND run_id=:r""",
        u=owner,r=rid).mappings().first()
    if row is None:return None
    if (row["request_hash"]!=digest or str(row["strategy_id"])!=str(strategy_id)
            or row["revision_hash"]!=revision or row["storage_format"]!=paged.PAGED):
        raise Denied("backtest_run_conflict")
    return read_result_summary(c,owner,rid)
