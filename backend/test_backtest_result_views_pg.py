"""Disposable PostgreSQL checks of internal bounded completed-report views."""
from hashlib import sha256
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import event
from desk_auth import Denied
from gb_backend.strategy import pg_backtest_reports as reports
from gb_backend.strategy import pg_backtest_paged as paged
from gb_backend.strategy import pg_backtest_result_views as views


def _canonical(value):
    return reports.canonical(value).encode("utf-8")


def _deny(fn,code):
    try:
        fn()
    except Denied as exc:
        assert exc.code==code,exc.code
    else:
        raise AssertionError("forbidden bounded report operation succeeded")


def exercise_backtest_result_views(auth,owner,foreign,paged_run,legacy_run,
                                   exact_report,old_report,private_run):
    """Reuse the actual sealed multi-page and legacy records from PG CI."""
    def call(principal,fn,run,*args,expected_page_queries):
        with auth.workspaces.workspace(principal) as c:
            sql=[]
            def observe(conn,cursor,statement,parameters,context,executemany):
                statement=statement.lower()
                if "select" in statement and "backtest_paged_pages" in statement and "payload" in statement:
                    sql.append(statement)
            event.listen(c,"before_cursor_execute",observe)
            try:
                return fn(c,principal,str(run),*args)
            finally:
                event.remove(c,"before_cursor_execute",observe)
                assert len(sql)==expected_page_queries,sql
                if sql:
                    assert "kind=:k" in sql[0] or "kind=" in sql[0],sql
                    assert "ordinal=" in sql[0],sql

    def no_full_report(*args,**kwargs):
        raise AssertionError("bounded result view reconstructed a full report")

    with patch.object(paged,"read_paged_report",side_effect=no_full_report), \
         patch.object(reports,"read_owned",side_effect=no_full_report):
        summary=call(owner,views.read_result_summary,paged_run,expected_page_queries=0)
        expected=dict(exact_report,result={k:v for k,v in exact_report["result"].items() if k!="trades"})
        assert summary["run_id"]==str(paged_run)
        assert summary["storage_format"]=="paged_v1" and summary["paging_available"] is True
        assert summary["legacy_fallback"] is None and summary["trade_count"]==len(exact_report["result"]["trades"])
        assert summary["trade_page_count"]>1 and summary["chart_count"]>=summary["trade_count"]
        assert "trades" not in summary["summary"]["result"]
        assert _canonical(summary["summary"])==_canonical(expected)
        assert summary["report_sha256"]==sha256(_canonical(exact_report)).hexdigest()
        assert summary["report_bytes"]==len(_canonical(exact_report))
        assert summary["summary_sha256"]==sha256(_canonical(expected)).hexdigest()
        assert summary["summary_bytes"]==len(_canonical(expected))

        first=0
        restored=[]
        for ordinal in range(summary["trade_page_count"]):
            result=call(owner,views.read_result_trade_page,paged_run,ordinal,expected_page_queries=1)
            desc=result["page"]
            assert result["run_id"]==summary["run_id"] and result["report_sha256"]==summary["report_sha256"]
            assert result["trade_page_count"]==summary["trade_page_count"]
            assert result["trade_count"]==summary["trade_count"]
            assert desc["ordinal"]==ordinal and desc["first_trade"]==first
            assert desc["trade_count"]==len(result["trades"])
            raw=_canonical(result["trades"])
            assert len(raw)==desc["raw_bytes"] and sha256(raw).hexdigest()==desc["raw_sha256"]
            restored.extend(result["trades"])
            first+=desc["trade_count"]
        assert _canonical(restored)==_canonical(exact_report["result"]["trades"])

        legacy=call(owner,views.read_result_summary,legacy_run,expected_page_queries=0)
        expected_old=dict(old_report,result={k:v for k,v in old_report["result"].items() if k!="trades"})
        assert legacy["storage_format"]=="legacy_v1" and legacy["paging_available"] is False
        assert legacy["legacy_fallback"]=="legacy_full_report"
        assert legacy["summary"]==expected_old and legacy["trade_count"]==len(old_report["result"]["trades"])
        assert all(legacy[k] is None for k in ("report_sha256","report_bytes","summary_sha256","summary_bytes",
                                                "trade_page_count","chart_count"))
        _deny(lambda:call(owner,views.read_result_trade_page,legacy_run,0,expected_page_queries=0),
              "legacy_backtest_paging_unavailable")

        # Reopened bounded access is owner/run-bound, not a source rerun.
        for run,principal in ((paged_run,foreign),(legacy_run,foreign),(private_run,owner),(uuid4(),owner)):
            _deny(lambda:call(principal,views.read_result_summary,run,expected_page_queries=0),"not_found")
            _deny(lambda:call(principal,views.read_result_trade_page,run,0,expected_page_queries=0),"not_found")
        _deny(lambda:call(owner,views.read_result_trade_page,paged_run,summary["trade_page_count"],
                          expected_page_queries=0),"not_found")
        for ordinal in (-1,True,0.0,"0"):
            _deny(lambda:call(owner,views.read_result_trade_page,paged_run,ordinal,expected_page_queries=0),
                  "invalid_backtest_trade_page")

    # Existing public legacy/full/chart paths remain unchanged; earlier
    # fixture already verifies their exact read and chart compatibility.
    print("BOUNDED BACKTEST RESULT PG PASS: zero-page summary, one-page trade batch, "
          "exact immutable witness, legacy explicit fallback and owner isolation",flush=True)
