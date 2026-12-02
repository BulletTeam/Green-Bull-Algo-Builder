import contextlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import local_start


class LocalStartTests(unittest.TestCase):
    @patch("local_start.subprocess.call", return_value=0)
    def test_market_loopback(self, call):
        self.assertEqual(local_start.main(["market"]), 0)
        call.assert_called_once_with([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8000"], cwd=local_start.ROOT / "backend")

    @patch("local_start.subprocess.call", return_value=7)
    def test_builder_separate_port_and_default_light_mode(self, call):
        self.assertEqual(local_start.main(["builder", "--db", "data with spaces"]), 7)
        cmd = call.call_args.args[0]
        self.assertEqual(cmd[2:6], ["--host", "127.0.0.1", "--port", "8001"])
        self.assertEqual(cmd[7], str(Path("data with spaces").resolve()))
        self.assertIn("--market-only", cmd)
        self.assertEqual(call.call_args.kwargs["cwd"], local_start.ROOT / "builder")

    @patch("local_start.subprocess.call", return_value=0)
    def test_full_builder_explicit_and_date_bounds(self, call):
        local_start.main(["builder", "--full-builder", "--inst", "BN", "--from", "2026-01-01", "--to", "2026-02-01"])
        cmd = call.call_args.args[0]
        self.assertNotIn("--market-only", cmd)
        self.assertEqual(cmd[-6:], ["--inst", "BN", "--from", "2026-01-01", "--to", "2026-02-01"])

    @patch("local_start.subprocess.call")
    def test_reject_incompatible_options(self, call):
        with contextlib.redirect_stderr(io.StringIO()):
            for argv in (["market", "--full-builder"], ["builder", "--host", "0.0.0.0"], ["market", "--port", "8001"]):
                with self.assertRaises(SystemExit):
                    local_start.main(argv)
        call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
