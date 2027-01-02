"""Long Backtest HTTP contract test lanes; actual positive worker fixture injected."""
from unittest import TestCase
from uuid import uuid4

from starlette.testclient import TestClient
from desk_auth import Denied
from gb_backend.web.desk.long_backtest import (LongBacktestHttp, SupervisorLongBacktestHttp,
    PREFIX, PATHS, bounded_response)
from gb_backend.web.desk.quant_lab_shell import quant_lab_preview_document
from gb_backend.web.desk_identity_api import create_app


class LongBacktestFlagAndWireTest(TestCase):
    def test_default_shell_no_long_flag_and_test_shell_unified_date_ui(self):
        default,policy=quant_lab_preview_document()
        enabled,policy2=quant_lab_preview_document(True)
        self.assertNotIn("const GB_LONG_BACKTEST_UI_ENABLED=true;",default)
        self.assertIn("const GB_LONG_BACKTEST_UI_ENABLED=true;",enabled)
        self.assertIn("Compatibility · legacy short-window Backtest",enabled)
        self.assertIn("Choose exact start/end",enabled)
        self.assertIn("backtest/long/",enabled)
        self.assertTrue(policy and policy2)

    def test_actual_json_wire_bound(self):
        reply=bounded_response({"ok":True})
        self.assertEqual(reply.status_code,200)
        self.assertEqual(reply.body,b'{"ok":true}')
        self.assertEqual(bounded_response({"payload":"x"*(5*1024*1024)}).status_code,413)


def exercise_long_http_contract(auth,origin,identity,scope,ready_api=None,drive_worker=None):
    """Disposable PG only: positive lane requires actual ready worker fixture.

    The caller supplies real readiness policy and actual worker pump; this
    helper never fabricates capacity, model results, leases or source data.
    The negative lane explicitly returns unavailable and must not queue.
    """
    from gb_backend.strategy import pg_backtest_long_jobs as jobs
    import os
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GB_PG_DISPOSABLE")!="yes":
        raise RuntimeError("disposable CI cluster required")
    def client(app):
        return TestClient(app,base_url=origin,headers={"Origin":origin})
    def login(c,name):
        r=c.post("/api/auth/login",json={"username":name,"password":"ci-fixture-password-123"})
        assert r.status_code==200,r.text
        uid=r.json()["uid"]
        c.headers["X-GB-Principal"]=uid
        return uid
    body=dict(identity,first=scope["first"],last=scope["last"],run_id=str(uuid4()))
    unavailable=LongBacktestHttp(lambda *a:(None,"worker_unavailable"))
    app=create_app(None,origin,auth=auth,quant_test_build=True,long_backtest_test_api=unavailable)
    with client(app) as c:
        assert c.post(PREFIX+"capability",json=identity).status_code==401
        owner=login(c,"alice")
        with client(app) as other:
            login(other,"bob")
            assert other.post(PREFIX+"capability",json=identity).status_code==404
            assert other.post(PREFIX+"start",json=body).status_code==404
        cap=c.post(PREFIX+"capability",json=identity)
        assert cap.status_code==200 and cap.json()["available"] is False,cap.text
        assert cap.json()["reason"]=="worker_unavailable"
        absent=c.post(PREFIX+"start",json=body)
        assert absent.status_code==503 and absent.json()["error"]=="long_backtest_unavailable",absent.text
        assert c.post(PREFIX+"status",json={"run_id":body["run_id"]}).status_code==404
        assert c.post(PREFIX+"start",json=dict(body,policy={})).status_code==400
        assert c.post(PREFIX+"start",headers={"Origin":"https://foreign.invalid"},json=body).status_code==403
        assert c.post(PREFIX+"start",headers={"X-GB-Principal":str(uuid4())},json=body).status_code==409
    # Actual owner-scoped count: no job can have been admitted while unavailable.
    from sqlalchemy import text
    from uuid import UUID
    with auth.workspaces.workspace(UUID(owner)) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.long_backtest_jobs WHERE owner_id=:u AND run_id=:r"),dict(u=UUID(owner),r=UUID(body["run_id"]))).scalar_one()==0
    print("LONG BACKTEST HTTP UNAVAILABLE PG PASS: real HTTPS auth, origin, principal, owner isolation, no queue",flush=True)
    # The production capability is separately registered even without the
    # disposable test-only API flag. A missing real supervisor must refuse
    # admission; callers cannot nominate a profile or readiness callback.
    from tempfile import TemporaryDirectory
    from pathlib import Path
    with TemporaryDirectory() as directory:
        production=SupervisorLongBacktestHttp(Path(directory)/"not-running.sock",5433)
        default=create_app(None,origin,auth=auth)
        assert not PATHS.intersection(r.path for r in default.routes)
        plain=create_app(None,origin,auth=auth,long_backtest_supervisor_api=production)
        assert PATHS.issubset(r.path for r in plain.routes)
        with client(plain) as c:
            assert c.get("/quant-lab").status_code==404
            assert c.post(PREFIX+"capability",json=identity).status_code==401
            owner=login(c,"alice")
            cap=c.post(PREFIX+"capability",json=identity)
            assert cap.status_code==200 and cap.json()["available"] is False,cap.text
            assert cap.json()["reason"]=="worker_unavailable",cap.text
            reply=c.post(PREFIX+"start",json=body)
            assert reply.status_code==503 and reply.json()["reason"]=="worker_unavailable",reply.text
            assert c.post(PREFIX+"status",json={"run_id":body["run_id"]}).status_code==404
            assert c.post(PREFIX+"start",json=dict(body,policy={})).status_code==400
            assert c.post(PREFIX+"start",headers={"Origin":"https://foreign.invalid"},json=body).status_code==403
            assert c.post(PREFIX+"start",headers={"X-GB-Principal":str(uuid4())},json=body).status_code==409
        with client(plain) as other:
            login(other,"bob")
            assert other.post(PREFIX+"capability",json=identity).status_code==404
            assert other.post(PREFIX+"start",json=body).status_code==404
        registered=create_app(None,origin,auth=auth,quant_test_build=True,
                              long_backtest_supervisor_api=production)
        with client(registered) as c:
            shell=c.get("/quant-lab")
            assert shell.status_code==200 and "const GB_LONG_BACKTEST_UI_ENABLED=true;" in shell.text
            assert "Coverage is not certified until the run completes." in shell.text
        # A generic test readiness callback is not a production admission.
        for kwargs in (dict(long_backtest_supervisor_api=unavailable),
                       dict(quant_test_build=True,long_backtest_test_api=unavailable,
                            long_backtest_supervisor_api=production)):
            try:create_app(None,origin,auth=auth,**kwargs)
            except ValueError:pass
            else:raise AssertionError("invalid production Backtest admission accepted")
    with auth.workspaces.workspace(UUID(owner)) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.long_backtest_jobs WHERE owner_id=:u AND run_id=:r"),
                         dict(u=UUID(owner),r=UUID(body["run_id"]))).scalar_one()==0
    print("LONG BACKTEST PRODUCTION REGISTRATION UNAVAILABLE PG PASS: explicit independent route, private owner, exact UI, missing supervisor no queue",flush=True)
    if ready_api is None and drive_worker is None:return
    if ready_api is None or not callable(drive_worker):raise ValueError("actual worker and readiness required together")
    # Positive lane is run only after the real worker/capacity fixture is
    # admitted. Start itself must enqueue, not evaluate synchronously.
    app=create_app(None,origin,auth=auth,quant_test_build=True,long_backtest_test_api=ready_api)
    with client(app) as c:
        owner=login(c,"alice")
        cap=c.post(PREFIX+"capability",json=identity)
        assert cap.status_code==200 and cap.json()["available"] is True and cap.json()["max_calendar_days"]==732,cap.text
        queued=c.post(PREFIX+"start",json=body)
        assert queued.status_code==202 and queued.json()["state"]=="queued",queued.text
        assert queued.json()["first"]==scope["first"] and queued.json()["last"]==scope["last"]
        assert "lease_id" not in queued.json() and "source" not in queued.json() and "policy" not in queued.json()
        assert c.post(PREFIX+"start",json=body).json()["run_id"]==body["run_id"]
        assert c.post(PREFIX+"summary",json={"run_id":body["run_id"]}).status_code==409
        listing=c.post(PREFIX+"list",json=dict(identity,before=None))
        assert listing.status_code==200 and any(x["run_id"]==body["run_id"] for x in listing.json()["items"])
        with client(app) as other:
            login(other,"bob")
            for op in ("status","cancel","retry","summary"):
                assert other.post(PREFIX+op,json={"run_id":body["run_id"]}).status_code==404
            assert other.post(PREFIX+"trade-page",json={"run_id":body["run_id"],"page_ordinal":0}).status_code==404
            assert other.post(PREFIX+"chart",json={"run_id":body["run_id"],"trade_index":0,"leg_index":0}).status_code==404
        drive_worker(owner,body["run_id"])  # actual durable worker, not transport simulation
        done=c.post(PREFIX+"status",json={"run_id":body["run_id"]})
        assert done.status_code==200 and done.json()["state"]=="succeeded",done.text
        summary=c.post(PREFIX+"summary",json={"run_id":body["run_id"]})
        assert summary.status_code==200 and len(summary.content)<=5*1024*1024,summary.text
        r=summary.json()
        assert r["paging_available"] and "trades" not in r["summary"]["result"]
        for ordinal in range(r["trade_page_count"]):
            page=c.post(PREFIX+"trade-page",json={"run_id":body["run_id"],"page_ordinal":ordinal})
            assert page.status_code==200 and len(page.content)<=5*1024*1024,page.text
            assert page.json()["report_sha256"]==r["report_sha256"]
        if r["chart_count"]:
            chart=c.post(PREFIX+"chart",json={"run_id":body["run_id"],"trade_index":0,"leg_index":0})
            assert chart.status_code==200 and len(chart.content)<=5*1024*1024,chart.text
        old=c.post("/api/workspace/backtest/report",json={"run_id":body["run_id"]})
        assert old.status_code==409 and old.json()["error"]=="long_backtest_bounded_read_required"
        assert c.post(PREFIX+"start",json=body).json()["state"]=="succeeded"
        cancelled=dict(body,run_id=str(uuid4()))
        assert c.post(PREFIX+"start",json=cancelled).status_code==202
        answer=c.post(PREFIX+"cancel",json={"run_id":cancelled["run_id"]})
        assert answer.status_code==200 and answer.json()["state"]=="cancelled",answer.text
        assert c.post(PREFIX+"summary",json={"run_id":cancelled["run_id"]}).status_code==409
    print("LONG BACKTEST HTTP CONTRACT PG PASS: exact dates, real durable worker, owner isolation, bounded summary/pages/charts, compatibility full-read guard and explicit cancel",flush=True)
