"""Opt-in same-run positive Saved Backtest HTTP and browser acceptance.

Only an exact freshly guarded disposable bounded 732/822-day worker benchmark
may invoke this helper, after its real complete independent SQL/worker/chart proof.
No default admission, synthetic readiness, production provider or Live calls.
"""
import json
from dataclasses import asdict
from datetime import date,timedelta
from hashlib import sha256
import math
import multiprocessing
import os
from pathlib import Path
import secrets
import signal
import socket
import ssl
import subprocess
import threading
import time
from contextlib import contextmanager
from unittest.mock import patch
from uuid import UUID, uuid4

from sqlalchemy import text

from gb_backend.strategy import long_backtest_worker_capacity as capacity
from gb_backend.strategy import long_backtest_worker_runtime as runtime
from gb_backend.strategy import long_backtest_dispatcher as dispatch
from gb_backend.strategy import pg_backtest_long_jobs as jobs
from gb_backend.strategy import pg_backtest_result_views as views
from gb_backend.strategy import pg_backtest_paged as paged
from gb_backend.strategy import pg_strategy_library as library
from gb_backend.strategy.backtest_long_saved_policy import LongSavedBacktestPolicy

MB = 1024 * 1024
FIXTURE_ENABLE = "GB_LONG_WORKER_POSITIVE_FIXTURE"
FIXTURE_MODES = {732:"approved-bounded-732d-single",822:"approved-bounded-822d-single"}
ALICE = "longpositivealice"
BOB = "longpositivebob"
FIXTURE_PASSWORD = "positive-ci-fixture-password-123"
HTTP_LABEL = "Long Backtest positive HTTP fixture"
BROWSER_LABEL = "Long Backtest positive full-window browser fixture"


def _fixture_limits(profile, policy, approved_profile_sha256, local_dir, core_dir):
    """Only this measured synthetic policy, on actual current host resources."""
    if (type(profile) is not capacity.ColdProfile or type(policy) is not LongSavedBacktestPolicy
            or any(type(v) is not int or v <= 0 for v in (profile.peak_rss_bytes,
                profile.core_disk_growth_bytes,profile.wall_millis,profile.cpu_millis))
            or type(profile.local_disk_growth_bytes) is not int or profile.local_disk_growth_bytes < 0
            or profile.digest() != approved_profile_sha256 or profile.fixture_kind != "synthetic"
            or policy.input.calendar_days not in FIXTURE_MODES
            or profile.calendar_days != policy.input.calendar_days
            or (profile.option_rows, profile.series, profile.max_series_rows) !=
               (policy.input.max_raw_option_rows, policy.input.max_series, policy.input.max_series_rows)):
        raise ValueError("exact fixture profile approval required")
    # These are explicit disposable-test operational ceilings with reserve,
    # not a claim that production has these resources or accepts this policy.
    rss = math.ceil(profile.peak_rss_bytes * 1.25) + 16 * MB
    local = math.ceil(profile.local_disk_growth_bytes * 1.5) + 32 * MB
    core = math.ceil(profile.core_disk_growth_bytes * 1.5) + 32 * MB
    wall = math.ceil(profile.wall_millis * 1.75) + 30000
    cpu = math.ceil(profile.cpu_millis * 1.5) + 20000
    cores_milli = max(1000, math.ceil(1000 * profile.cpu_millis / profile.wall_millis))
    limits = capacity.CapacityLimits(approved_profile_sha256, rss, local, core,
        wall, cpu, 256 * MB, 128 * MB, 128 * MB, cores_milli, 100)
    # No fallback, override or mocked probe. A cgroup-hidden or undersized
    # runner must stop BEFORE jobs/quotas or worker are created.
    capacity.admit(profile, limits, capacity.probe_linux(local_dir, core_dir),
                   policy, profile.engine_sha256)
    return limits


def _supervisor(pipe, config_path, config_sha256):
    """Dedicated synthetic process uses the same pinned production preparation."""
    readiness_server = readiness_thread = readiness_stop = admitted = None
    try:
        os.setsid()  # exact disposable supervisor process group for cleanup
        pipe.send(("started", os.getpid()))
        operation, payload = pipe.recv()
        if operation != "init" or payload is not None:
            raise ValueError("fixture supervisor initialization required")
        from gb_backend.strategy.long_backtest_supervisor_bootstrap import (
            prepare_supervisor,_checked_config_bytes,_verify_storage,
        )
        with prepare_supervisor(config_path,config_sha256) as (service,config):
            from gb_backend.strategy.long_backtest_supervisor_link import _ReadinessServer
            admitted=threading.Event()
            readiness_stop=threading.Event()
            readiness_server=_ReadinessServer(service,config.socket_path,admitted)
            readiness_thread=threading.Thread(target=readiness_server.serve,
                                              args=(readiness_stop,),daemon=True)
            readiness_thread.start()
            try:
                pipe.send(("ok", None))
                while True:
                    op, payload = pipe.recv()
                    if op == "close":
                        pipe.send(("ok", None))
                        break
                    try:
                        if op == "readiness":
                            result = service.readiness(*payload)
                        elif op == "tick":
                            # The manual *disposable* pump uses the same
                            # pinned config/storage checks before real dispatch.
                            admitted.clear()
                            _checked_config_bytes(config_path,config_sha256)
                            _verify_storage(service.identity,config.core_data_dir,config.port)
                            result = service.tick(payload)
                            admitted.set()
                        else:
                            raise ValueError("unknown fixture supervisor command")
                    except Exception as exc:
                        pipe.send(("error", type(exc).__name__))
                    else:
                        pipe.send(("ok", result))
            finally:
                admitted.clear()
                readiness_stop.set()
                readiness_thread.join(timeout=3)
                readiness_server.close()
    except EOFError:
        pass
    finally:
        pipe.close()


class _SupervisorClient:
    def __init__(self, policy, profile, limits, pw, local_dir, core_dir, vault):
        self._lock = threading.Lock()
        self._broken = False
        self._group = False
        self._timeout = max(120, math.ceil(limits.wall_millis / 1000) + 90)
        ctx = multiprocessing.get_context("spawn")
        self._pipe, child = ctx.Pipe()
        self.socket_path=Path(local_dir)/"long-ready.sock"
        # Explicit disposable synthetic identity only, separate from the
        # historical child envelope; never pass a real or all-service vault.
        from credential_vault import create_private
        from gb_backend.strategy.long_backtest_supervisor_bootstrap import provision_identity_envelope
        identity_vault=Path(local_dir)/"test-supervisor-identity"
        provision_identity_envelope(identity_vault,5433,pw["identity"])
        config_path=Path(local_dir)/"test-historical-supervisor.json"
        config=dict(version=1,port=5433,engine_sha256=profile.engine_sha256,
                    policy=policy.receipt(),profile=asdict(profile),limits=asdict(limits),
                    identity_vault=str(identity_vault),local_path=str(local_dir),
                    core_data_dir=str(core_dir),socket_path=str(self.socket_path),lease_seconds=300)
        raw=json.dumps(config,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
        create_private(config_path,raw)
        config_sha256=sha256(raw).hexdigest()
        self._proc = ctx.Process(target=_supervisor,
            args=(child, str(config_path), config_sha256),
            name="gb-disposable-positive-supervisor")
        env = {runtime.ENABLED: "1", runtime.DIRECTORY: str(vault),
               runtime.PORT: "5433", "GB_PG_DISPOSABLE": os.environ["GB_PG_DISPOSABLE"],
               "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
               "NUMEXPR_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        if os.environ.get("GITHUB_ACTIONS") == "true":
            env["GITHUB_ACTIONS"] = os.environ["GITHUB_ACTIONS"]
        try:
            # Called before TLS server/browser threads start; no global env
            # changes during actual HTTP or child dispatch.
            with patch.dict(os.environ, env, clear=True):
                self._proc.start()
            child.close()
            if not self._pipe.poll(15):
                raise RuntimeError("fixture supervisor did not start")
            status, pid = self._pipe.recv()
            if status != "started" or pid != self._proc.pid or os.getpgid(pid) != pid:
                raise RuntimeError("fixture supervisor process identity invalid")
            self._group = True
            self._call("init", None, 15)
        except BaseException:
            child.close()
            self.close()
            raise

    def _call_locked(self, op, payload, timeout):
        if self._broken or not self._proc.is_alive():
            raise RuntimeError("fixture supervisor unavailable")
        try:
            self._pipe.send((op, payload))
            if not self._pipe.poll(timeout):
                self._broken = True
                raise RuntimeError("fixture supervisor response timeout")
            state, result = self._pipe.recv()
            if state != "ok":
                raise RuntimeError("fixture supervisor command rejected: " + str(result))
            return result
        except (EOFError, OSError):
            self._broken = True
            raise RuntimeError("fixture supervisor disconnected") from None

    def _call(self, op, payload, timeout):
        with self._lock:
            return self._call_locked(op, payload, timeout)

    def readiness(self, owner, saved, scope):
        # The HTTP thread must never block waiting for a running tick, nor
        # drive a tick itself. Only the authenticated minimal identity crosses
        # this private channel; an unavailable supervisor fails closed.
        if not self._lock.acquire(blocking=False):
            return None, "worker_unavailable"
        try:
            if (type(owner) is not UUID or type(saved) is not dict
                    or "instrument" not in saved or "snapshot_hash" not in saved):
                return None, "worker_unavailable"
            return self._call_locked("readiness", (owner,
                {"instrument": saved["instrument"], "snapshot_hash": saved["snapshot_hash"]}, scope), 3)
        except RuntimeError:
            return None, "worker_unavailable"
        finally:
            self._lock.release()

    def tick(self, cursor):
        return self._call("tick", cursor, self._timeout)

    def _signal(self, sig):
        proc = self._proc
        if not proc.is_alive():
            return
        try:
            if self._group and os.getpgid(proc.pid) == proc.pid:
                os.killpg(proc.pid, sig)
            elif sig == signal.SIGTERM:
                proc.terminate()
            else:
                proc.kill()
        except ProcessLookupError:
            if proc.is_alive():
                raise

    def close(self):
        proc = self._proc
        if proc.pid is not None and proc.is_alive():
            if not self._broken:
                try:
                    self._call("close", None, 5)
                except RuntimeError:
                    pass
            proc.join(timeout=5)
            if proc.is_alive():
                # Only the explicitly-created isolated fixture group.
                self._signal(signal.SIGTERM)
                proc.join(timeout=5)
            if proc.is_alive():
                self._signal(signal.SIGKILL)
                proc.join(timeout=5)
        self._pipe.close()
        if proc.pid is not None:
            if proc.is_alive():
                raise RuntimeError("disposable supervisor did not stop")
            proc.close()


def _guard_and_check_measurement(market, core, pools, core_dir, policy, profile,
                                 approved_profile_sha256, scope, settings, owner, run, evidence, oracle):
    from pg_long_worker_capacity_benchmark import _verify_guarded_target, SCOPE, OPENS, ROWS, SERIES
    if (not __debug__ or type(policy) is not LongSavedBacktestPolicy
            or policy.input.calendar_days not in FIXTURE_MODES
            or os.getenv(FIXTURE_ENABLE) != FIXTURE_MODES[policy.input.calendar_days]):
        raise ValueError("explicit same-run positive fixture opt-in required")
    expected = _verify_guarded_target(market, core_dir)
    with core.connect() as c:
        identity = c.execute(text("""SELECT current_database(),current_user,host(inet_server_addr()),
            inet_server_port(),current_setting('data_directory'),
            (SELECT system_identifier::text FROM pg_control_system())""")).one()
    assert tuple(identity) == ("gb_core", "gb_admin", "127.0.0.1", 5433, expected[0], expected[1])
    assert scope == SCOPE and type(owner) is UUID and type(run) is UUID
    assert (date.fromisoformat(scope['last'])-date.fromisoformat(scope['first'])).days+1==policy.input.calendar_days
    assert type(policy) is LongSavedBacktestPolicy and type(profile) is capacity.ColdProfile
    assert profile.digest() == approved_profile_sha256
    assert profile.actual_disposable_pg is True and profile.completed is True and profile.single_engine_evaluation is True
    assert (profile.option_rows, profile.series) == (ROWS, SERIES)
    for field in ("source_payload_bytes","typed_payload_bytes","model_frames","model_payload_bytes",
                  "report_archive_bytes","report_packed_bytes","peak_rss_bytes","local_disk_growth_bytes",
                  "core_disk_growth_bytes","wall_millis","cpu_millis","single_engine_evaluation"):
        assert getattr(profile, field) == evidence[field]
    assert len(oracle["trades"]) == OPENS and len(oracle["charts"]) == OPENS
    with pools["workspace"].workspace(owner) as c:
        done = jobs.inspect(c, owner, run)
        summary = views.read_result_summary(c, owner, str(run))
        assert done["state"] == "succeeded" and done["scope"] == scope
        assert done["policy"] == policy.receipt() and done["source_hash"]
        measured_saved = library.export_owned(c,owner,done["strategy_id"])
        assert measured_saved["settings"] == settings
        assert summary["report_sha256"] == evidence["report_sha256"]
        assert summary["trade_count"] == summary["chart_count"] == OPENS


def _expand_only_fixture_quotas(core, policy):
    """Two independent owner model/report reservations and three job records."""
    reservation = policy.max_model_payload_bytes + 8*MB + policy.max_model_frames*512
    with core.begin() as c:
        m = c.execute(text("""SELECT used_bytes,used_attempts FROM gb_private.model_snapshot_quota
            WHERE singleton FOR UPDATE""")).one()
        p = c.execute(text("""SELECT used_bytes,used_pending,attempt_bytes,attempt_pages
            FROM gb_private.backtest_paged_quota WHERE singleton FOR UPDATE""")).one()
        j = c.execute(text("""SELECT used_bytes,used_jobs,used_pending FROM gb_private.long_backtest_job_policy
            WHERE singleton FOR UPDATE""")).one()
        assert tuple(m) == (reservation, 1) and p[1] == 0 and p[2] == 128*MB and p[3] >= 1024
        assert j[1] == 1 and j[2] == 0 and p[0] > 0
        c.execute(text("""UPDATE gb_private.model_snapshot_quota SET global_bytes=:gb,
            owner_bytes=:ob,global_attempts=3,owner_attempts=2 WHERE singleton"""),
            {"gb": m[0]+2*reservation, "ob": 2*reservation})
        c.execute(text("""UPDATE gb_private.backtest_paged_quota SET global_bytes=:gb,
            owner_bytes=:ob,global_pending=1,owner_pending=1 WHERE singleton"""),
            {"gb": p[0]+2*p[2], "ob": 2*p[2]})
        c.execute(text("""UPDATE gb_private.long_backtest_job_policy SET enabled=true,
            global_bytes=:gb,owner_bytes=:ob,global_jobs=4,owner_jobs=3,
            global_pending=1,owner_pending=1,max_attempts=1,max_lease_seconds=300 WHERE singleton"""),
            {"gb": j[0]+6*MB, "ob": 6*MB})


@contextmanager
def _tls_server(auth, supervisor, directory, *, browser=False):
    from gb_backend.web.desk_identity_api import create_app
    from gb_backend.web.desk.long_backtest import SupervisorLongBacktestHttp, PATHS
    import uvicorn
    path = Path(directory)
    label = "browser" if browser else "production-http"
    cert, key = path/(label+"-fixture-cert.pem"), path/(label+"-fixture-key.pem")
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1",
        "-subj","/CN=127.0.0.1","-addext","subjectAltName=IP:127.0.0.1",
        "-keyout",str(key),"-out",str(cert)], check=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sock = socket.socket()
    sock.bind(("127.0.0.1",0))
    port = sock.getsockname()[1]
    origin = "https://127.0.0.1:" + str(port)
    # Default app has no long admission. This measured, separately running
    # dispatcher is reached by the explicit production local socket route.
    assert not PATHS.intersection(r.path for r in create_app(None,origin,auth=auth).routes)
    production=SupervisorLongBacktestHttp(supervisor.socket_path,5433)
    assert PATHS.issubset(r.path for r in create_app(None,origin,auth=auth,
                        long_backtest_supervisor_api=production).routes)
    app = create_app(None, origin, auth=auth, quant_test_build=browser,
                     long_backtest_supervisor_api=production)
    assert ("/quant-lab" in {r.path for r in app.routes}) is browser
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
        ssl_certfile=str(cert), ssl_keyfile=str(key), log_level="error", access_log=False))
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    try:
        deadline = time.monotonic()+15
        while not server.started and thread.is_alive() and time.monotonic()<deadline:
            time.sleep(.05)
        assert server.started
        yield origin, ssl.create_default_context(cafile=str(cert))
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        sock.close()
        assert not thread.is_alive(), "fixture TLS server did not stop"


def _login(client, origin, name):
    r = client.post(origin+"/api/auth/login", json={"username":name,"password":FIXTURE_PASSWORD})
    assert r.status_code == 200, r.status_code
    uid = r.json()["uid"]
    client.headers["X-GB-Principal"] = uid
    return UUID(uid)


def _positive_http(origin, tls, owner, other, saved, scope, policy, prepare, drive, workspace, oracle):
    import httpx
    from gb_backend.web.desk.long_backtest import PREFIX, MAX_RESPONSE
    identity = {"strategy_id": saved["strategy_id"], "snapshot_hash": saved["snapshot_hash"]}
    from gb_backend.strategy.backtest_long_input_policy import MAX_LONG_BACKTEST_CALENDAR_DAYS
    days=policy.input.calendar_days
    # 822 approval must exercise the full range through the authenticated
    # production HTTP registration, not merely a one-day route check.
    full=days==822
    first,last=scope["first"],scope["last"] if full else scope["first"]
    body = dict(identity, first=first, last=last, run_id=str(uuid4()))
    def client():
        return httpx.Client(verify=tls, trust_env=False, timeout=15, headers={"Origin":origin})
    def request(c, op, data, code):
        r = c.post(origin+PREFIX+op, json=data)
        assert r.status_code == code, (op, r.status_code)
        assert len(r.content) <= MAX_RESPONSE
        return r.json()
    with client() as a, client() as b, client() as anon:
        request(anon,"capability",identity,401)
        assert _login(a, origin, ALICE) == owner
        assert _login(b, origin, BOB) == other
        request(b,"capability",identity,404)
        request(b,"start",body,404)
        assert a.post(origin+PREFIX+"start",json=body,
            headers={"Origin":"https://foreign.invalid"}).status_code == 403
        assert a.post(origin+PREFIX+"start",json=body,
            headers={"X-GB-Principal":str(other)}).status_code == 409
        oversized_first=(date.fromisoformat(last)-timedelta(days=MAX_LONG_BACKTEST_CALENDAR_DAYS)).isoformat()
        request(a,"start",dict(body,first=oversized_first),400)
        prepare()
        admitted = request(a,"capability",identity,200)
        assert admitted["available"] is True and admitted["max_calendar_days"] == days
        assert admitted["execution_eligible"] is False and admitted["live_orders_enabled"] is False
        queued = request(a,"start",body,202)
        assert queued["state"] == "queued" and (queued["first"],queued["last"]) == (first,last)
        assert queued["run_id"] == body["run_id"] and "lease_id" not in queued and "policy" not in queued
        rid = {"run_id": body["run_id"]}
        assert request(a,"start",body,200)["run_id"] == body["run_id"]
        request(a,"summary",rid,409)
        for op in ("status","cancel","retry","summary"):
            request(b,op,rid,404)
        request(b,"trade-page",dict(rid,page_ordinal=0),404)
        request(b,"chart",dict(rid,trade_index=0,leg_index=0),404)
        drive(owner,UUID(body["run_id"]))
        assert request(a,"status",rid,200)["state"] == "succeeded"
        summary = request(a,"summary",rid,200)
        expected=len(oracle["trades"]) if full else 1
        assert summary["trade_count"] == summary["chart_count"] == expected
        assert summary["paging_available"] and "trades" not in summary["summary"]["result"]
        for ordinal in range(summary["trade_page_count"]):
            page = request(a,"trade-page",dict(rid,page_ordinal=ordinal),200)
            assert page["report_sha256"] == summary["report_sha256"]
        chart = request(a,"chart",dict(rid,trade_index=0,leg_index=0),200)
        assert chart["spot"] and chart["prem"]
        if full:
            from pg_long_worker_capacity_benchmark import _all_stored
            verified=_all_stored(workspace,owner,UUID(body["run_id"]),oracle,{"report_sha256":summary["report_sha256"]})
            assert verified=={"trades_verified":expected,"charts_verified":expected}
        old = a.post(origin+"/api/workspace/backtest/report",json=rid)
        assert old.status_code == 409 and old.json()["error"] == "long_backtest_bounded_read_required"
        assert request(a,"start",body,200)["state"] == "succeeded"
        prepare()
        cancel = dict(body,run_id=str(uuid4()))
        assert request(a,"start",cancel,202)["state"] == "queued"
        cancelled = {"run_id":cancel["run_id"]}
        assert request(a,"cancel",cancelled,200)["state"] == "cancelled"
        request(a,"summary",cancelled,409)
    print(f"LONG BACKTEST POSITIVE HTTP PASS: production registration, actual TLS, owner fence, exact {days if full else 1}-day scope, dispatcher, {expected} retained trades/charts, bounded pages/chart, legacy exclusion and cancel",flush=True)


def _positive_browser(origin, scope, owner, workspace, prepare, drive, oracle, browser_saved):
    from playwright.sync_api import sync_playwright, expect
    from pg_long_worker_capacity_benchmark import _all_stored, OPENS
    from gb_backend.web.desk.long_backtest import PREFIX, MAX_RESPONSE

    def open_library(ctx, name):
        page = ctx.new_page()
        page.goto(origin+"/quant-lab")
        expect(page.locator("#login")).to_be_visible()
        page.locator("#login [name=username]").fill(ALICE)
        page.locator("#login [name=password]").fill(FIXTURE_PASSWORD)
        page.locator("#login button").click()
        expect(page.locator("#auth")).to_be_hidden(timeout=15000)
        # Desktop has a fixed visible sidebar; mobile opens the drawer.
        # Navigate through the actual visible Library control in either.
        navigation = page.locator("#quantNavLibrary")
        if not navigation.is_visible():
            menu = page.locator("#menubtn")
            expect(menu).to_be_visible()
            menu.click()
        expect(navigation).to_be_visible()
        navigation.click()
        entry = page.locator("#libraryItems article").filter(has_text=name)
        expect(entry).to_have_count(1)
        expect(entry).to_be_visible()
        return page,entry

    def open_results(ctx, name):
        page,entry=open_library(ctx,name)
        # Fresh login and Library reopen do not submit a second job/copy.
        requests=[]
        page.on("request",lambda r:requests.append(r.url) if r.method=="POST" else None)
        prepare()
        entry.get_by_role("button",name="Open in Backtest Results",exact=True).click()
        panel = page.locator("#quantResultsReport")
        expect(panel.get_by_label("Start date",exact=True)).to_be_visible()
        expect(panel.get_by_label("End date",exact=True)).to_be_visible()
        expect(panel.get_by_role("button",name="Run historical backtest",exact=True)).not_to_be_visible()
        expect(panel.get_by_text("Compatibility · legacy short-window Backtest",exact=True)).to_be_visible()
        expect(panel).to_contain_text("Ready to queue exact archive verification")
        return page,panel,requests

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        contexts = []
        try:
            # Self-signed loopback cert accepted only by this disposable browser.
            mobile = browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},
                is_mobile=True,has_touch=True,accept_downloads=True)
            contexts.append(mobile)
            with workspace.workspace(owner) as c:
                prior_ids={r["strategy_id"] for r in library.own_items(c,owner)["items"]}
                assert browser_saved["strategy_id"] in prior_ids
            # Use the original visible Strategy Builder Draft entry point.
            # Rename only, making an unsaved draft without changing engine math,
            # and click Backtest exactly once; no follow-up Run click.
            page,entry = open_library(mobile,BROWSER_LABEL)
            entry.get_by_role("link",name="Open in Strategy Builder",exact=True).click()
            expect(page.locator("#builderEditor")).to_be_visible()
            expect(page.locator("#builderName")).to_have_value(BROWSER_LABEL)
            draft_name=BROWSER_LABEL+" Draft"
            page.locator("#builderName").fill(draft_name)
            copy_name=draft_name+" Copy 1"
            draft_posts=[]
            page.on("request",lambda r:draft_posts.append(r.url) if r.method=="POST" else None)
            prepare()
            with page.expect_response(lambda r:r.url.endswith("/api/workspace/strategies/save")) as copied, \
                 page.expect_response(lambda r:r.url.endswith(PREFIX+"start")) as response:
                page.locator("#quantBuilderBacktest").click()
            assert copied.value.status==200 and response.value.status==202
            copy=copied.value.json()
            settings=copied.value.request.post_data_json["settings"]
            assert copy["name"]==copy_name and copy["is_public"] is False
            assert copy["strategy_id"]!=browser_saved["strategy_id"]
            assert (settings["general"]["from"],settings["general"]["to"])==(scope["first"],scope["last"])
            from test_backtest_model_archive import gb
            assert gb.norm_settings(settings)==gb.norm_settings(browser_saved["settings"])
            job = response.value.json()
            assert job["state"] == "queued" and (job["first"],job["last"]) == (scope["first"],scope["last"])
            assert (job["strategy_id"],job["snapshot_hash"])==(copy["strategy_id"],copy["snapshot_hash"])
            assert response.value.request.post_data_json==dict(strategy_id=copy["strategy_id"],
                snapshot_hash=copy["snapshot_hash"],first=scope["first"],last=scope["last"],run_id=job["run_id"])
            panel=page.locator("#builderSavedActions")
            expect(panel.get_by_label("Start date",exact=True)).to_have_value(scope["first"])
            expect(panel.get_by_label("End date",exact=True)).to_have_value(scope["last"])
            rid = UUID(job["run_id"])
            drive(owner,rid)
            expect(panel).to_contain_text("Completed historical Backtest",timeout=45000)
            expect(panel).to_contain_text(str(OPENS)+" retained trades")
            with page.expect_download() as dl:
                panel.get_by_role("button",name="Download exact summary JSON").click()
            download = dl.value
            assert download.suggested_filename == "gb-long-summary-"+str(rid)+".json"
            data = download.path().read_bytes()
            assert len(data) <= MAX_RESPONSE
            exported = json.loads(data)
            with workspace.workspace(owner) as c:
                summary = views.read_result_summary(c,owner,str(rid))
                chart = paged.read_paged_chart(c,owner,str(rid),0,0)
            assert exported == summary
            assert summary["trade_count"] == summary["chart_count"] == OPENS
            first = panel.get_by_role("button",name="Trade 1 · Leg 1 · Chart",exact=True)
            expect(first).to_be_visible()
            first.click()
            expect(panel).to_contain_text("Trade 1 · Leg 1 retained chart")
            with page.expect_download() as dl:
                panel.get_by_role("button",name="Download exact chart JSON").click()
            chart_dl = dl.value
            assert chart_dl.suggested_filename == "gb-long-chart-"+str(rid)+"-0-0.json"
            assert json.loads(chart_dl.path().read_bytes()) == chart
            # Independent same-run measured engine oracle, all trades/charts,
            # applied to the distinct actual browser-started full-window run.
            verified = _all_stored(workspace,owner,rid,oracle,{"report_sha256":summary["report_sha256"]})
            assert verified == {"trades_verified":OPENS,"charts_verified":OPENS}
            days=(date.fromisoformat(scope["last"])-date.fromisoformat(scope["first"])).days+1
            assert sum(url.endswith("/api/workspace/strategies/save") for url in draft_posts)==1
            assert sum(url.endswith(PREFIX+"start") for url in draft_posts)==1
            print(f"LONG BACKTEST POSITIVE 390PX MOBILE PASS: one Draft click, one private copy, one exact {days}-day job, summary/chart exports, all retained trades/charts independently verified",flush=True)
            desktop = browser.new_context(ignore_https_errors=True,viewport={"width":1440,"height":900},
                accept_downloads=True)
            contexts.append(desktop)
            page,panel,reopen_posts = open_results(desktop,copy_name)
            entry = panel.get_by_role("button",name=scope["first"]+" → "+scope["last"]+" · Completed",exact=True)
            expect(entry).to_be_visible(timeout=15000)
            requests = []
            page.on("request",lambda r:requests.append(r.url))
            entry.click()
            expect(panel).to_contain_text("Completed historical Backtest",timeout=10000)
            expect(panel).to_contain_text(str(rid))
            assert not any(x.endswith("/api/workspace/backtest/report") for x in requests)
            assert not any(x.endswith(PREFIX+"start") or x.endswith("/api/workspace/strategies/save") for x in reopen_posts)
            with workspace.workspace(owner) as c:
                after_ids={r["strategy_id"] for r in library.own_items(c,owner)["items"]}
                assert after_ids-prior_ids=={copy["strategy_id"]} and not prior_ids-after_ids
                original=library.export_owned(c,owner,browser_saved["strategy_id"])
                assert original==browser_saved
        finally:
            for ctx in contexts:
                ctx.close()
            browser.close()
    print(f"LONG BACKTEST POSITIVE BROWSER PASS: exact synthetic {days} days, actual queue+dispatcher, 390px touch, {OPENS} trades/charts, stored export and desktop reopen",flush=True)


def exercise_positive_long_backtest(pools, market, core, pw, temp, core_dir, *,
        policy, profile, approved_profile_sha256, scope, settings, measurement_owner,
        measurement_run, measurement_evidence, oracle):
    """Called only after the same fresh fixture's complete measured proof."""
    _guard_and_check_measurement(market, core, pools, core_dir, policy, profile,
        approved_profile_sha256, scope, settings, measurement_owner, measurement_run,
        measurement_evidence, oracle)
    limit = _fixture_limits(profile, policy, approved_profile_sha256, Path(temp),Path(core_dir))
    from pg_identity import PgIdentity
    from pg_runtime import RuntimePool
    # Account table is empty; synthetic key only, no broker/provider configured.
    account = RuntimePool("account",pw["account"],port=5433,pool_size=1)
    supervisor = None
    try:
        assert account.check_ready()
        auth = PgIdentity(pools["identity"],pools["workspace"],account,
                          secrets.token_bytes(32),market_reader=pools["reader"])
        assert getattr(auth,"live_execution_enabled",False) is False
        with auth.mutate() as c:
            owner = UUID(auth.insert_user(c,ALICE,FIXTURE_PASSWORD.encode(),"trader")["uid"])
            other = UUID(auth.insert_user(c,BOB,FIXTURE_PASSWORD.encode(),"trader")["uid"])
        _expand_only_fixture_quotas(core,policy)
        workspace = pools["workspace"]
        with workspace.workspace(owner) as c:
            row = library.save(c,owner,HTTP_LABEL,scope["instrument"],settings)
            http_saved = library.export_owned(c,owner,row["strategy_id"])
            row = library.save(c,owner,BROWSER_LABEL,scope["instrument"],settings)
            browser_saved = library.export_owned(c,owner,row["strategy_id"])
            assert browser_saved["strategy_id"] != http_saved["strategy_id"]
        from pg_long_worker_capacity_benchmark import _verify_guarded_target
        _verify_guarded_target(market,core_dir)
        supervisor = _SupervisorClient(policy,profile,limit,pw,Path(temp),Path(core_dir),Path(temp)/"historical")

        def prepare():
            with core.connect() as c:
                assert c.execute(text("SELECT used_pending FROM gb_private.long_backtest_job_policy WHERE singleton")).scalar_one() == 0
            _, state = supervisor.tick(dispatch.DispatchCursor())
            assert state == "idle"

        def drive(uid,rid):
            assert uid == owner
            with workspace.workspace(uid) as c:
                assert jobs.inspect(c,uid,rid)["state"] == "queued"
            cursor = dispatch.DispatchCursor()
            # Real trusted active-owner scan, no direct job claim or lease bypass.
            for _ in range(12):
                cursor,outcome = supervisor.tick(cursor)
                with workspace.workspace(uid) as c:
                    status = jobs.inspect(c,uid,rid)
                if status["state"] == "succeeded":
                    assert outcome == "succeeded" and status["source_hash"]
                    return
                assert status["state"] == "queued", status["state"]
            raise AssertionError("actual dispatcher did not finish exact fixture run")

        # Real production API registration (not the quant browser-test flag),
        # over disposable loopback TLS, independently of the browser shell.
        with _tls_server(auth,supervisor,temp,browser=False) as (origin,tls):
            _positive_http(origin,tls,owner,other,http_saved,scope,policy,prepare,drive,workspace,oracle)
        with _tls_server(auth,supervisor,temp,browser=True) as (origin,tls):
            # Actual login rate limits are retained; each browser is separate,
            # and concurrent sessions use the same real fixture principal.
            _positive_browser(origin,scope,owner,workspace,prepare,drive,oracle,browser_saved)
        with core.connect() as c:
            assert c.execute(text("SELECT used_pending FROM gb_private.long_backtest_job_policy WHERE singleton")).scalar_one() == 0
        print("LONG BACKTEST SAME-RUN POSITIVE FIXTURE PASS: actual admitted measured synthetic profile "+approved_profile_sha256,flush=True)
    finally:
        try:
            if supervisor is not None:
                supervisor.close()
        finally:
            try:
                account.dispose()
            finally:
                # Never delete/reset the accounting ledger. Reverify exact
                # guarded target before the final disposable job-policy OFF.
                from pg_long_worker_capacity_benchmark import _verify_guarded_target
                _verify_guarded_target(market,core_dir)
                with core.begin() as c:
                    c.execute(text("UPDATE gb_private.long_backtest_job_policy SET enabled=false WHERE singleton"))
