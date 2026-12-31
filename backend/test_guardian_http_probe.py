"""Fixed Guardian HTTP liveness must require an exact, unambiguous boolean."""
from unittest import TestCase
from unittest.mock import Mock,patch
from gb_backend.reliability.guardian import market_http_probe


class GuardianHttpProbeTests(TestCase):
    def _probe(self,body,status=200,latency=.1):
        connection=Mock()
        connection.getresponse.return_value=Mock(status=status)
        connection.getresponse.return_value.read.return_value=body
        with patch("http.client.HTTPConnection",return_value=connection) as factory, \
             patch("time.monotonic",side_effect=[100,100+latency]):
            result=market_http_probe()
        factory.assert_called_once_with("127.0.0.1",8000,timeout=2)
        connection.request.assert_called_once_with("GET","/health",headers={"Connection":"close"})
        connection.getresponse.return_value.read.assert_called_once_with(1025)
        connection.close.assert_called_once()
        return result

    def test_exact_boolean_only_never_coerces_or_overwrites_duplicate_keys(self):
        for body in (b'{"ok":1}',b'{"ok":1.0}',b'{"ok":false,"ok":true}',b'{"ok":true,"ok":true}',
                     b'{"ok":true,"other":1}',b'[["ok",true]]',b'{"ok":{"ok":true}}',
                     b'{"ok":false}',b'{"ok":"true"}'):
            with self.subTest(body=body):
                self.assertEqual(self._probe(body),dict(state="critical",evidence=dict(
                    kind="http_liveness",reason="unexpected_health_response")))

    def test_exact_shape_latency_status_and_bounded_invalid_body(self):
        self.assertEqual(self._probe(b' { "ok": true } ')["state"],"healthy")
        self.assertEqual(self._probe(b'{"ok":true}',latency=1.1)["state"],"warning")
        self.assertEqual(self._probe(b'{"ok":true}',status=503)["state"],"critical")
        self.assertEqual(self._probe(b'{"ok":true}'+b' '*1025)["state"],"critical")
        self.assertEqual(self._probe(b'not-json')["state"],"critical")
