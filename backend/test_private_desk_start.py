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
