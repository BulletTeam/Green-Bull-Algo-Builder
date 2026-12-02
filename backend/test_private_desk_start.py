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
