import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import private_desk_start


class PrivateDeskStartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.cert = root / "cert.pem"
        self.key = root / "key.pem"
        self.runtime = root / "runtime"
        self.cert.write_text("fixture")
        self.key.write_text("fixture")
        self.key.chmod(0o600)
        self.runtime.mkdir()
        self.argv = ["--cert", str(self.cert), "--key", str(self.key),
                     "--runtime-dir", str(self.runtime)]

    @patch("private_desk_start.subprocess.call", return_value=0)
    def test_exact_https_origin_and_no_proxy(self, call):
        with patch.dict(os.environ, {"GB_AUTH_ORIGIN": "https://example.org"}):
            self.assertEqual(private_desk_start.main(self.argv), 0)
        cmd = call.call_args.args[0]
        env = call.call_args.kwargs["env"]
        self.assertEqual(cmd[cmd.index("--host") + 1], "127.0.0.1")
        self.assertEqual(cmd[cmd.index("--port") + 1], "8443")
        self.assertEqual(cmd[cmd.index("--ssl-certfile") + 1], str(self.cert))
        self.assertEqual(cmd[cmd.index("--ssl-keyfile") + 1], str(self.key))
        self.assertIn("--no-proxy-headers", cmd)
        self.assertIn("--factory", cmd)
        self.assertEqual(env["GB_AUTH_ORIGIN"], "https://127.0.0.1:8443")
        self.assertEqual(env["GB_PG_PORT"], "5433")
        self.assertEqual(env["GB_RUNTIME_DIR"], str(self.runtime))

    @patch("private_desk_start.subprocess.call")
    def test_reject_bad_ports_and_remote_host(self, call):
        with contextlib.redirect_stderr(io.StringIO()):
            for options in (["--port", "8000"], ["--port", "8001"],
                            ["--port", "5433"], ["--port", "65536"],
                            ["--pg-port", "0"], ["--host", "0.0.0.0"]):
                with self.assertRaises(SystemExit):
                    private_desk_start.main(self.argv + options)
        call.assert_not_called()

    @patch("private_desk_start.subprocess.call", return_value=0)
    def test_vps_https_origin_does_not_publish_listener_or_trust_forwarded_headers(self, call):
        origin = "https://desk.example.test"
        self.assertEqual(private_desk_start.main(self.argv + ["--vps-origin", origin]), 0)
        cmd = call.call_args.args[0]
        self.assertEqual(cmd[cmd.index("--host") + 1], "127.0.0.1")
        self.assertIn("--no-proxy-headers", cmd)
        self.assertEqual(call.call_args.kwargs["env"]["GB_AUTH_ORIGIN"], origin)
        self.assertEqual(private_desk_start.vps_https_origin("https://1.1.1.1"), "https://1.1.1.1")

    @patch("private_desk_start.subprocess.call")
    def test_reject_ambiguous_vps_origins(self, call):
        for origin in ("", "http://desk.example.test", "https://desk.example.test/",
                       "https://desk.example.test:443", "https://desk.example.test?x",
                       "https://desk.example.test#x", "https://user@desk.example.test",
                       "https://desk.example.test%2f", "https://Desk.example.test",
                       "https://desk.example.test\n", "https://desk.example.test.",
                       "https://127.0.0.1", "https://10.0.0.1", "https://224.0.0.1",
                       "https://999.1.1.1", "https://1.2.3.0x8", "https://[::1]"):
            with self.subTest(origin=origin), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    private_desk_start.main(self.argv + ["--vps-origin", origin])
        call.assert_not_called()

    def test_vps_origin_login_remains_https_only_and_same_origin(self):
        from starlette.testclient import TestClient
        from desk_auth import DeskAuth
        from desk_identity_api import create_app

        origin = "https://desk.example.test"
        _, _, env = private_desk_start.launch_spec(self.argv + ["--vps-origin", origin])
        db = self.key.parent / "test-identity.db"
        password = "fixture-only-password"
        DeskAuth(db).bootstrap_owner("owner", password)
        credentials = {"username": "owner", "password": password}
        app = create_app(db, env["GB_AUTH_ORIGIN"])
        with TestClient(app, base_url=origin) as client:
            self.assertEqual(client.get("/api/auth/me").status_code, 401)
            self.assertEqual(client.get("/quant-lab").status_code,404)
            with self.assertRaises(ValueError):
                create_app(db,origin,quant_test_build=True)
            self.assertEqual(client.post("/api/auth/login", json=credentials,
                                        headers={"Origin": "https://127.0.0.1:8443"}).status_code, 403)
            self.assertEqual(client.get("/api/auth/me", headers={"Host": "wrong.example.test",
                             "X-Forwarded-Host": "desk.example.test"}).status_code, 403)
            login = client.post("/api/auth/login", json=credentials, headers={"Origin": origin})
            self.assertEqual(login.status_code, 200)
            self.assertIn("secure", login.headers["set-cookie"].lower())
            self.assertEqual(client.get("/api/auth/me").json()["username"], "owner")
        with TestClient(app, base_url="http://desk.example.test") as client:
            self.assertEqual(client.get("/api/auth/me").status_code, 403)

    def test_browser_test_route_requires_opt_in_and_exact_https_origin(self):
        from unittest.mock import Mock
        from starlette.testclient import TestClient
        from desk_identity_api import create_app
        from pg_identity import PgIdentity

        origin="https://desk.example.test"
        auth=Mock(spec=PgIdentity)
        auth.market_reader=object()
        auth.live_execution_enabled=False
        with TestClient(create_app(None,origin,auth=auth),base_url=origin) as c:
            self.assertEqual(c.get("/quant-lab").status_code,404)
        app=create_app(None,origin,auth=auth,quant_test_build=True)
        with TestClient(app,base_url=origin) as c:
            result=c.get("/quant-lab")
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.headers["x-robots-tag"],"noindex, nofollow")
            self.assertIn("frame-ancestors 'none'",result.headers["content-security-policy"])
            self.assertIn("BROWSER TEST BUILD",result.text)
            self.assertNotIn("Set-Cookie",result.headers)
            self.assertEqual(c.get("/quant-lab",headers={"Host":"wrong.example.test"}).status_code,403)
        with TestClient(app,base_url="http://desk.example.test") as c:
            self.assertEqual(c.get("/quant-lab").status_code,403)
        auth.live_execution_enabled=True
        with self.assertRaises(ValueError):
            create_app(None,origin,auth=auth,quant_test_build=True)

    def test_quant_shell_compresses_and_revalidates_only_static_bytes(self):
        from unittest.mock import Mock
        from starlette.testclient import TestClient
        from desk_identity_api import create_app,accepts_quant_gzip
        from pg_identity import PgIdentity

        assert accepts_quant_gzip("br, gzip;q=0.75")
        assert accepts_quant_gzip("*;q=0.5")
        assert not accepts_quant_gzip("*;q=1,gzip;q=0")
        assert not accepts_quant_gzip("gzip;q=broken")
        auth=Mock(spec=PgIdentity);auth.market_reader=object();auth.live_execution_enabled=False
        auth.me.return_value={"uid":"fixture","username":"sample","role":"trader"}
        origin="https://desk.example.test"
        app=create_app(None,origin,auth=auth,quant_test_build=True)
        with TestClient(app,base_url=origin) as c:
            plain=c.get("/quant-lab",headers={"Accept-Encoding":"identity"})
            packed=c.get("/quant-lab",headers={"Accept-Encoding":"gzip"})
            self.assertEqual(plain.status_code,200)
            self.assertEqual(packed.status_code,200)
            self.assertEqual(packed.headers["content-encoding"],"gzip")
            self.assertEqual(plain.content,packed.content)
            self.assertLess(int(packed.headers["content-length"]),int(plain.headers["content-length"]))
            self.assertEqual(packed.headers["vary"],"Accept-Encoding")
            self.assertEqual(packed.headers["cache-control"],"private, no-cache")
            self.assertEqual(packed.headers["content-security-policy"],plain.headers["content-security-policy"])
            self.assertNotEqual(packed.headers["etag"],plain.headers["etag"])
            stale=c.get("/quant-lab",headers={"Accept-Encoding":"gzip","If-None-Match":plain.headers["etag"]})
            self.assertEqual(stale.status_code,200)
            unchanged=c.get("/quant-lab",headers={"Accept-Encoding":"gzip","If-None-Match":"W/"+packed.headers["etag"]})
            self.assertEqual(unchanged.status_code,304)
            self.assertEqual(unchanged.content,b"")
            self.assertEqual(unchanged.headers["content-security-policy"],packed.headers["content-security-policy"])
            self.assertEqual(c.get("/api/auth/me").headers["cache-control"],"no-store")
        self.assertEqual(auth.me.call_count,1)

    def test_quant_option_history_calls_only_owner_archive_with_current_principal(self):
        from unittest.mock import Mock
        from starlette.testclient import TestClient
        from desk_identity_api import create_app
        from pg_identity import PgIdentity

        origin="https://desk.example.test"
        route="/api/workspace/labs/options/history/expiries"
        uid="c99cb52f-d655-4dbf-b0a6-965b6019d1a6"
        auth=Mock(spec=PgIdentity)
        auth.market_reader=object()
        auth.live_execution_enabled=False
        auth.me.return_value={"uid":uid,"role":"owner"}
        auth.lab_historical_expiries.return_value={"expiries":["2026-12-08"],"archive_source":True}
        body={"account_id":None,"underlying":"NIFTY","year":2026,"month":12}
        headers={"Origin":origin,"X-GB-Principal":uid}
        app=create_app(None,origin,auth=auth,quant_test_build=True)
        with TestClient(app,base_url=origin) as c:
            self.assertEqual(c.post(route,json=body,headers={"Origin":origin}).status_code,409)
            self.assertEqual(c.post(route,json=body,headers={**headers,"X-GB-Principal":"different"}).status_code,409)
            self.assertEqual(c.post(route,json={**body,"account_id":uid},headers=headers).status_code,403)
            auth.me.return_value={"uid":uid,"role":"trader"}
            self.assertEqual(c.post(route,json=body,headers=headers).status_code,403)
            auth.lab_historical_expiries.assert_not_called()
            auth.me.return_value={"uid":uid,"role":"owner"}
            response=c.post(route,json=body,headers=headers)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()["expiries"],["2026-12-08"])
            auth.lab_historical_expiries.assert_called_once_with("",body)

    def test_quant_navigation_checkpoint_requires_principal_and_stores_only_view(self):
        from unittest.mock import Mock
        from starlette.testclient import TestClient
        from desk_identity_api import create_app
        from pg_identity import PgIdentity,quant_view_key,quant_view_value
        from desk_auth import Denied

        origin="https://desk.example.test"
        uid="c99cb52f-d655-4dbf-b0a6-965b6019d1a6"
        device="1678fe09-c695-45cc-bcce-5b25f9e1ab43"
        route="/api/workspace/quant-lab/view-state"
        auth=Mock(spec=PgIdentity)
        auth.market_reader=object()
        auth.live_execution_enabled=False
        view={"revision":0,"page":"mchart","chart":{"exchange":"INDEX","symbol":"N50","frame":"300"}}
        self.assertEqual(str(quant_view_key(device)),device)
        def save(token,expected,key,body):
            if not token:raise Denied("invalid_token")
            if expected!=uid:raise Denied("stale_or_missing")
            quant_view_key(key)
            revision,state=quant_view_value(body)
            return {"revision":revision+1,**state}
        auth.save_quant_view_state.side_effect=save
        h={"Origin":origin,"X-GB-Principal":uid,"X-GB-View-Key":device}
        app=create_app(None,origin,auth=auth,quant_test_build=True)
        with TestClient(app,base_url=origin) as c:
            self.assertEqual(c.post(route,headers=h,json=view).status_code,401)
            c.cookies.set("__Host-gb_session","fixture-only")
            self.assertEqual(c.post(route,headers={"Origin":origin},json=view).status_code,409)
            self.assertEqual(c.post(route,headers={**h,"X-GB-View-Key":"other"},json=view).status_code,400)
            for forbidden in ({**view,"password":"ignored"}, {**view,"chart":{**view["chart"],"draft":"ignored"}},
                              {**view,"revision":True},{**view,"page":"other-app"}):
                self.assertEqual(c.post(route,headers=h,json=forbidden).status_code,400)
            ok=c.post(route,headers=h,json=view)
            self.assertEqual(ok.status_code,200,ok.text)
            self.assertEqual(ok.json(),{**view,"revision":1})
        with TestClient(create_app(None,origin,auth=auth),base_url=origin) as c:
            self.assertEqual(c.post(route,headers=h,json=view).status_code,404)

    def test_quant_preload_is_owned_bounded_and_reports_only_aggregates(self):
        from unittest.mock import Mock
        from starlette.testclient import TestClient
        from desk_identity_api import create_app
        from pg_identity import PgIdentity

        origin="https://desk.example.test"
        uid="c99cb52f-d655-4dbf-b0a6-965b6019d1a6"
        auth=Mock(spec=PgIdentity)
        auth.market_reader=object()
        auth.live_execution_enabled=False
        auth.me.return_value={"uid":uid,"role":"trader"}
        instrument={"exchange":"NSE","symbol":"OWN"}
        auth.watchlist.return_value={"items":[instrument]}
        auth.strategy_library.return_value={"items":[]}
        auth.workspace_research.return_value={"chart_minutes":[[1,101,104,100,103,80]],
            "timeframe":"intraday","symbol":"N50","exchange":"INDEX","live":False,"execution_eligible":False}
        auth.instrument_research.return_value={**instrument,"source":"stored_yahoo_daily",
            "instrument":{"id":"fixture"},"bars":[{"day":"2026-12-10"}],"live":False,"execution_eligible":False}
        app=create_app(None,origin,auth=auth,quant_test_build=True)
        writer="/api/workspace/quant-lab/preload"
        report="/api/admin/quant-lab/preload"
        headers={"X-GB-Principal":uid,"Origin":origin}
        with TestClient(app,base_url=origin) as c:
            self.assertEqual(c.get(report,headers=headers).status_code,403)
            self.assertEqual(c.post(writer,json={"surface":"builder","selection":None},
                                    headers={"Origin":origin}).status_code,409)
            data=c.post(writer,json={"surface":"instrument","selection":instrument},headers=headers)
            self.assertEqual(data.status_code,200,data.text)
            self.assertEqual(data.json()["outcome"],"ready")
            self.assertEqual(c.post(writer,json={"surface":"instrument","selection":instrument},headers=headers).status_code,429)
            self.assertEqual(c.post(writer,json={"surface":"builder","selection":None},headers=headers).status_code,200)
            self.assertEqual(auth.instrument_research.call_count,1)
            self.assertEqual(c.post(writer,json={"surface":"chart","selection":{"exchange":"INDEX","symbol":"BN"}},headers=headers).status_code,400)
            chart={"surface":"chart","selection":{"exchange":"INDEX","symbol":"N50"}}
            warmed=c.post(writer,json=chart,headers=headers)
            self.assertEqual(warmed.status_code,200,warmed.text)
            self.assertEqual(warmed.json()["outcome"],"ready")
            self.assertEqual(c.post(writer,json=chart,headers=headers).status_code,429)
            auth.workspace_research.assert_called_once_with("",dict(chart["selection"],timeframe="intraday",window=5,view="terminal"))
            auth.portfolio_preview.return_value={"items":[],"saved_reports":[],"vault_available":True}
            self.assertEqual(c.get("/api/workspace/quant-lab/portfolio-preview").status_code,409)
            saved=c.get("/api/workspace/quant-lab/portfolio-preview",headers=headers)
            warmed=c.post(writer,json={"surface":"portfolio","selection":None},headers=headers)
            self.assertEqual(saved.status_code,200)
            self.assertEqual(warmed.json()["data"],saved.json())
            auth.broker_portfolio.assert_not_called()
            auth.me.return_value={"uid":uid,"role":"owner"}
            summary=c.get(report,headers=headers)
            self.assertEqual(summary.status_code,200,summary.text)
            out=summary.json()
            self.assertEqual(out["scope"],"this_process_last_hour")
            self.assertTrue(out["preload_inputs_only"])
            self.assertEqual([out["groups"][s]["ready"] for s in ("instrument","chart","builder")],[1,1,1])
            self.assertEqual([out["groups"][s]["not_ready"] for s in ("instrument","chart","builder")],[0,0,0])
            self.assertNotIn(uid,summary.text)
            self.assertNotIn("OWN",summary.text)
            self.assertEqual(c.get(report,headers={**headers,"X-GB-Principal":"another"}).status_code,409)

    def test_browser_test_runtime_refuses_live_before_vault_access(self):
        from gb_backend.web import pg_identity_api
        with patch.dict(os.environ, {"GB_AUTH_ORIGIN":"https://desk.example.test",
                                     "GB_QUANT_LAB_MODE":"browser_test",
                                     "GB_LIVE_EXECUTION":"authorized"}):
            with patch.object(pg_identity_api,"from_vault") as vault:
                with self.assertRaises(ValueError):pg_identity_api.app_factory()
                vault.assert_not_called()

    @patch("private_desk_start.subprocess.call")
    def test_reject_public_key_permissions_and_symlink(self, call):
        with contextlib.redirect_stderr(io.StringIO()):
            self.key.chmod(0o644)
            with self.assertRaises(SystemExit):
                private_desk_start.main(self.argv)
            self.key.unlink()
            self.key.symlink_to(self.cert)
            with self.assertRaises(SystemExit):
                private_desk_start.main(self.argv)
        call.assert_not_called()

    @patch("private_desk_start.subprocess.call")
    def test_require_existing_runtime_and_tls_files(self, call):
        with contextlib.redirect_stderr(io.StringIO()):
            self.runtime.rmdir()
            with self.assertRaises(SystemExit):
                private_desk_start.main(self.argv)
            self.runtime.mkdir()
            self.cert.unlink()
            with self.assertRaises(SystemExit):
                private_desk_start.main(self.argv)
        call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
