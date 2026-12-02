import unittest
from unittest.mock import patch

from starlette.testclient import TestClient

import app as market


class LocalMarketTests(unittest.TestCase):
    def client(self, peer="127.0.0.1"):
        return TestClient(market.app, base_url="http://127.0.0.1:8000", client=(peer, 37200))

    def test_status_and_bounded_update(self):
        with self.client() as c, patch.object(market, "_status_snapshot", return_value={"spot": {}}):
            self.assertEqual(c.get("/status").json(), {"spot": {}})
            with patch.dict(market._state, running=False), patch.object(market.threading, "Thread") as worker:
                self.assertTrue(c.post("/update").json()["started"])
                self.assertFalse(c.post("/update").json()["started"])
                worker.assert_called_once()

    def test_local_origin_required_before_work(self):
        with self.client() as c, self.client("192.0.2.1") as remote:
            for path, method in [("/update", "POST"), ("/status", "GET")]:
                self.assertEqual(c.request(method, path, headers={"Origin": "https://example.org"}).status_code, 403)
                self.assertEqual(c.request(method, path, headers={"Host": "example.org"}).status_code, 400)
                self.assertEqual(remote.request(method, path).status_code, 403)

    def test_worker_start_failure_is_retryable(self):
        with self.client() as c, patch.dict(market._state, running=False), patch.object(market.threading, "Thread") as worker:
            worker.return_value.start.side_effect = RuntimeError("unavailable")
            self.assertEqual(c.post("/update").status_code, 503)
            self.assertFalse(market._state["running"])
