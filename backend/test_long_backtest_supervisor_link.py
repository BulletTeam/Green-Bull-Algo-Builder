"""Local readiness wire tests. Only the disposable DB fixture certifies readiness."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
import os
import socket

from gb_backend.strategy import long_backtest_supervisor_link as link

BUILD = "a" * 64
PORT = 5433
SAVED = {"instrument": "BN", "snapshot_hash": "b" * 64}
SCOPE = {"instrument": "BN", "first": "2025-01-01", "last": "2026-12-31"}


class HistoricalSupervisorWireTest(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "ready.sock"
        self.owner = uuid4()
        # The wire tests do not claim an actual deployment build or worker.
        with patch.object(link, "_build_identity", return_value=BUILD):
            self.client = link.SupervisorReadiness(self.path, PORT)

    def peer(self, reply, *, mode=0o600):
        """A single local test peer. No job, source or credential is opened."""
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(self.path))
        os.chmod(self.path, mode)
        server.listen(1)
        server.settimeout(2)
        observed = []
        def run():
            try:
                connection, _ = server.accept()
                with connection:
                    request = link._read_packet(connection)
                    observed.append(request)
                    connection.sendall(reply(request))
            except (OSError, ValueError):
                pass
            finally:
                server.close()
        thread = Thread(target=run, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.close)
        return thread, observed

    @staticmethod
    def response(request, **fields):
        value = dict(version=link.VERSION, nonce=request["nonce"], port=PORT,
                     build_sha256=BUILD, policy=None, reason="worker_unavailable")
        value.update(fields)
        return link._packet(value)

    def test_missing_and_symlink_endpoint_do_not_admit(self):
        self.assertEqual(self.client(self.owner, SAVED, None), (None,"worker_unavailable"))
        target = Path(self.directory.name) / "ordinary"
        target.write_text("not a listener")
        self.path.symlink_to(target)
        self.assertEqual(self.client(self.owner, SAVED, SCOPE), (None,"worker_unavailable"))

    def test_private_same_uid_peer_unavailable_and_minimal_scope(self):
        thread, observed = self.peer(lambda request: self.response(
            request, reason="source_authority_unavailable"))
        saved = dict(SAVED, secret_not_for_wire="no", settings={"broker": "private"})
        self.assertEqual(self.client(self.owner, saved, SCOPE), (None,"source_authority_unavailable"))
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(observed), 1)
        request = observed[0]
        self.assertEqual(set(request), {"version","nonce","port","build_sha256","owner",
                                        "instrument","snapshot_hash","scope"})
        self.assertEqual(link._parse_request(request, PORT, BUILD), (self.owner,SAVED,SCOPE))

    def test_bound_reply_rejected_on_nonce_mismatch(self):
        self.peer(lambda request: self.response(request, nonce="0"*32,
                                               reason="source_authority_unavailable"))
        self.assertEqual(self.client(self.owner,SAVED,SCOPE), (None,"worker_unavailable"))

    def test_bound_reply_rejected_on_port_mismatch(self):
        self.peer(lambda request: self.response(request, port=15433,
                                               reason="source_authority_unavailable"))
        self.assertEqual(self.client(self.owner,SAVED,SCOPE), (None,"worker_unavailable"))

    def test_bound_reply_rejected_on_build_mismatch(self):
        self.peer(lambda request: self.response(request, build_sha256="0"*64,
                                               reason="source_authority_unavailable"))
        self.assertEqual(self.client(self.owner,SAVED,SCOPE), (None,"worker_unavailable"))

    def test_peer_socket_permissions_are_not_ignored(self):
        thread, seen = self.peer(lambda request: self.response(
            request, reason="source_authority_unavailable"), mode=0o666)
        self.assertEqual(self.client(self.owner,SAVED,SCOPE), (None,"worker_unavailable"))
        self.assertEqual(seen, [])

    def test_duplicate_packets_rejected(self):
        self.peer(lambda request: b'{"version":1,"version":1}')
        self.assertEqual(self.client(self.owner,SAVED,SCOPE), (None,"worker_unavailable"))

    def test_oversized_packet_rejected(self):
        self.peer(lambda request: b'{"blob":"'+b'x'*link.MAX_PACKET+b'"}')
        self.assertEqual(self.client(self.owner,SAVED,SCOPE), (None,"worker_unavailable"))

    def test_invalid_exact_scope_cannot_reach_socket(self):
        for scope in (dict(SCOPE, first="2024-01-01"), dict(SCOPE,instrument="SEN"),
                      dict(SCOPE,first="2025-1-01"), dict(SCOPE,extra=True)):
            self.assertEqual(self.client(self.owner,SAVED,scope), (None,"worker_unavailable"))
        with self.assertRaises(ValueError):
            link._parse_request(dict(link._request(self.owner,SAVED,SCOPE,PORT,BUILD),
                                     owner="invalid"), PORT, BUILD)

    def test_unbounded_or_remote_path_rejected_at_configuration(self):
        for path in ("relative.sock","https://server.invalid/capability","/tmp/../tmp/ready.sock",
                     "/tmp/"+"x"*101):
            with self.assertRaises(ValueError):
                link.SupervisorReadiness(path, PORT)
        with self.assertRaises(ValueError):
            link.SupervisorReadiness(self.path, False)

    def test_malformed_or_fixture_policy_cannot_be_decoded(self):
        # Deliberately malformed wire input is rejected before any admission.
        self.peer(lambda request: self.response(request,policy={"wide_chart_fixture_profile":"synthetic"},
                                               reason=None))
        with patch.object(link,"_decode_policy",side_effect=ValueError("not a production policy")):
            self.assertEqual(self.client(self.owner,SAVED,SCOPE),(None,"worker_unavailable"))

    def test_real_policy_codec_rejects_fixture_and_short_window(self):
        # CI has the full strategy dependencies; this proves the production
        # wire accepts only exact non-fixture full-window server policy shapes.
        from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
        from gb_backend.strategy.backtest_long_saved_policy import LongSavedBacktestPolicy
        input_policy=LongInputPolicy(732,28,1000,10,1000000,1000000,400)
        policy=LongSavedBacktestPolicy(input_policy,1000000,100000,500,1000000,
                                       500,1,1000000,100)
        self.assertEqual(link._decode_policy(policy.receipt()), policy)
        with self.assertRaises(ValueError):
            link._decode_policy(dict(policy.receipt(),wide_chart_fixture_profile=None))
        with self.assertRaises(ValueError):
            link._decode_policy(dict(policy.receipt(),input=dict(policy.receipt()["input"],calendar_days=31)))

    def test_exact_822_request_cannot_reuse_732_readiness(self):
        from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
        from gb_backend.strategy.backtest_long_saved_policy import LongSavedBacktestPolicy
        scope=dict(SCOPE,first="2024-10-01")
        observed=[]
        for days in (732,822):
            policy=LongSavedBacktestPolicy(LongInputPolicy(days,28,1000,10,1000000,1000000,400),
                                           1000000,100000,500,1000000,500,1,1000000,100)
            def response(_path,request):
                observed.append(request["scope"])
                return dict(version=link.VERSION,nonce=request["nonce"],port=PORT,
                            build_sha256=BUILD,policy=policy.receipt(),reason=None)
            with patch.object(link,"_exchange",side_effect=response):
                expected=(None,"full_window_policy_unavailable") if days==732 else (policy,None)
                self.assertEqual(self.client(self.owner,SAVED,scope),expected)
        self.assertEqual(observed,[scope,scope])
        with patch.object(link,"_exchange") as transport:
            self.assertEqual(self.client(self.owner,SAVED,dict(scope,first="2024-09-30")),
                             (None,"worker_unavailable"))
            transport.assert_not_called()

    def test_pure_response_binding_and_protocol_denial(self):
        # Exercise the validation even on a local runner that disallows
        # AF_UNIX sockets. The Linux peer tests above exercise real transport.
        def response(_path, request):
            self.assertEqual(set(request), {"version","nonce","port","build_sha256","owner",
                                            "instrument","snapshot_hash","scope"})
            return dict(version=link.VERSION, nonce=request["nonce"], port=PORT,
                        build_sha256=BUILD, policy=None, reason="capacity_unavailable")
        with patch.object(link,"_exchange",side_effect=response):
            self.assertEqual(self.client(self.owner,SAVED,SCOPE),(None,"capacity_unavailable"))
        for bad in ({"nonce":"0"*32},{"port":15433},{"build_sha256":"0"*64},
                    {"version":True},{"extra":True},{"reason":None}):
            def malformed(path,request):
                return dict(response(path,request),**bad)
            with patch.object(link,"_exchange",side_effect=malformed):
                self.assertEqual(self.client(self.owner,SAVED,SCOPE),(None,"worker_unavailable"))

    def test_pure_wrong_peer_uid_denied(self):
        from unittest.mock import Mock
        import struct
        connection=Mock()
        connection.getsockopt.return_value=struct.pack("3i",123,os.getuid()+1,123)
        with self.assertRaises(PermissionError):
            link._check_peer(connection)
