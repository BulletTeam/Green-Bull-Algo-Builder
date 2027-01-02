"""Dedicated historical supervisor readiness, never a job or execution RPC.

The web process cannot bootstrap a historical worker: that worker requires a
separate, reduced environment and scoped vault. This local Unix-socket link
only publishes a live dispatcher admission, not credentials or archive data.
The owner-scoped durable queue and exact source checks remain in the existing
HTTP/job/worker pipeline. No listener, worker or quota is enabled on import.
"""
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
from secrets import token_hex
import socket
import stat
import struct
from threading import Event, Thread
from time import monotonic
from uuid import UUID
from .backtest_long_input_policy import MAX_LONG_BACKTEST_CALENDAR_DAYS

VERSION = 1
# A structural maximum never authorizes a job. Only the freshly measured,
# trusted dispatcher can return an admitted full-window policy.
FULL_WINDOWS = frozenset((732, MAX_LONG_BACKTEST_CALENDAR_DAYS))
MAX_PACKET = 4096
IO_SECONDS = 1.0
INSTRUMENTS = frozenset(("BN", "N50", "FIN", "SEN"))
REASONS = frozenset(("worker_unavailable", "capacity_unavailable",
                     "source_authority_unavailable", "full_window_policy_unavailable"))
# Bind the Web and supervisor sides to the same checked-out source contract,
# shared engine, worker admission, and wire code (not just an env assertion).
_BUILD_FILES = (
    "builder/algo_builder.py",
    "backend/gb_backend/strategy/long_backtest_supervisor_link.py",
    "backend/gb_backend/strategy/long_backtest_supervisor_bootstrap.py",
    "backend/gb_backend/strategy/long_backtest_dispatcher.py",
    "backend/gb_backend/strategy/long_backtest_worker.py",
    "backend/gb_backend/strategy/long_backtest_worker_runtime.py",
    "backend/gb_backend/strategy/long_backtest_worker_capacity.py",
    "backend/gb_backend/strategy/backtest_long_input_policy.py",
    "backend/gb_backend/strategy/backtest_long_saved_policy.py",
    "backend/gb_backend/strategy/backtest_source_snapshot.py",
    "backend/gb_backend/strategy/backtest_model_snapshot.py",
    "backend/gb_backend/strategy/pg_backtest_long_jobs.py",
    "backend/gb_backend/database/backtest_source_generation.py",
    "backend/gb_backend/database/builder_history.py",
    "backend/gb_backend/web/desk/long_backtest.py",
    "backend/gb_backend/web/desk_identity_api.py",
    "backend/gb_backend/web/pg_identity_api.py",
)


def _is_hex(value, length):
    return (type(value) is str and len(value) == length
            and all(ch in "0123456789abcdef" for ch in value))


def _port(value):
    if type(value) is not int or not 1 <= value <= 65535:
        raise ValueError("explicit historical database port required")
    return value


def _build_identity():
    root = Path(__file__).resolve().parents[3]
    digest = sha256()
    for name in _BUILD_FILES:
        path = root / name
        with path.open("rb") as stream:
            value = sha256()
            for block in iter(lambda: stream.read(65536), b""):
                value.update(block)
        digest.update(name.encode("ascii") + b"\x00" + value.digest())
    return digest.hexdigest()


def _path(value):
    if type(value) not in (str, type(Path("/"))):
        raise ValueError("explicit absolute historical socket required")
    path = Path(value)
    if (not path.is_absolute() or path.anchor != "/" or str(path) != str(value) or ".." in path.parts
            or len(os.fsencode(path)) > 100 or path.parent == path):
        raise ValueError("explicit absolute historical socket required")
    return path


def _private_directory(path):
    if path.resolve(strict=True) != path:
        raise PermissionError("historical socket directory symlink")
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077):
        raise PermissionError("private local historical socket directory required")
    return info.st_dev, info.st_ino


def _endpoint(path):
    parent = _private_directory(path.parent)
    info = path.lstat()
    if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600):
        raise PermissionError("private local historical socket required")
    return parent, info.st_dev, info.st_ino


def _check_peer(connection):
    # Linux kernel credentials, not claimed JSON identity. The OS account is
    # the trust boundary, the same assumption as the existing scoped vault.
    _, uid, _ = struct.unpack("3i", connection.getsockopt(
        socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
    if uid != os.getuid():
        raise PermissionError("historical readiness peer unavailable")


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate historical readiness field")
        result[key] = value
    return result


def _invalid_constant(_value):
    raise ValueError("invalid historical readiness number")


def _packet(value):
    body = json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(body) > MAX_PACKET:
        raise ValueError("oversize historical readiness packet")
    return body


def _read_packet(connection):
    deadline = monotonic() + IO_SECONDS
    body = bytearray()
    while True:
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("historical readiness packet timeout")
        connection.settimeout(remaining)
        chunk = connection.recv(min(1024, MAX_PACKET + 1 - len(body)))
        if not chunk:
            break
        body.extend(chunk)
        if len(body) > MAX_PACKET:
            raise ValueError("oversize historical readiness packet")
    result = json.loads(bytes(body), object_pairs_hook=_unique_pairs,
                        parse_constant=_invalid_constant)
    if type(result) is not dict:
        raise ValueError("invalid historical readiness packet")
    return result


def _scope(scope, instrument):
    if scope is None:
        return None
    if (type(scope) is not dict or set(scope) != {"instrument", "first", "last"}
            or scope["instrument"] != instrument
            or type(scope["first"]) is not str or type(scope["last"]) is not str):
        raise ValueError("invalid historical readiness scope")
    first, last = date.fromisoformat(scope["first"]), date.fromisoformat(scope["last"])
    if (first.isoformat() != scope["first"] or last.isoformat() != scope["last"]
            or not date(1990, 1, 1) <= first <= last
            or (last - first).days + 1 > MAX_LONG_BACKTEST_CALENDAR_DAYS):
        raise ValueError("invalid historical readiness scope")
    return dict(scope)


def _request(owner, saved, scope, port, build):
    if (type(owner) is not UUID or type(saved) is not dict
            or type(saved.get("instrument")) is not str
            or saved["instrument"] not in INSTRUMENTS
            or not _is_hex(saved.get("snapshot_hash"), 64)):
        raise ValueError("invalid historical readiness identity")
    return dict(version=VERSION, nonce=token_hex(16), port=port, build_sha256=build,
                owner=str(owner), instrument=saved["instrument"],
                snapshot_hash=saved["snapshot_hash"],
                scope=_scope(scope, saved["instrument"]))


def _parse_request(value, port, build):
    fields = {"version", "nonce", "port", "build_sha256", "owner", "instrument",
              "snapshot_hash", "scope"}
    if (set(value) != fields or type(value["version"]) is not int
            or value["version"] != VERSION or _port(value["port"]) != port
            or value["build_sha256"] != build or not _is_hex(value["nonce"], 32)
            or type(value["owner"]) is not str):
        raise ValueError("historical readiness binding changed")
    owner = UUID(value["owner"])
    if str(owner) != value["owner"]:
        raise ValueError("invalid historical readiness owner")
    saved = dict(instrument=value["instrument"], snapshot_hash=value["snapshot_hash"])
    if (type(saved["instrument"]) is not str or saved["instrument"] not in INSTRUMENTS
            or not _is_hex(saved["snapshot_hash"], 64)):
        raise ValueError("invalid historical readiness identity")
    return owner, saved, _scope(value["scope"], saved["instrument"])


def _policy_receipt(policy):
    from .backtest_long_saved_policy import LongSavedBacktestPolicy
    if (type(policy) is not LongSavedBacktestPolicy
            or policy.input.calendar_days not in FULL_WINDOWS
            or policy.wide_chart_fixture_profile is not None):
        raise ValueError("production historical policy unavailable")
    return policy.receipt()


def _decode_policy(value):
    from .backtest_long_input_policy import LongInputPolicy
    from .backtest_long_saved_policy import LongSavedBacktestPolicy
    if type(value) is not dict or "wide_chart_fixture_profile" in value:
        raise ValueError("production historical policy unavailable")
    fields = dict(value)
    fields["input"] = LongInputPolicy(**fields["input"])
    policy = LongSavedBacktestPolicy(**fields)
    if _policy_receipt(policy) != value:
        raise ValueError("historical policy receipt changed")
    return policy


def _within_policy(policy, scope):
    if scope is None:
        return True
    days = (date.fromisoformat(scope["last"]) - date.fromisoformat(scope["first"])).days + 1
    return 1 <= days <= policy.input.calendar_days


def _exchange(path, request):
    exact = _endpoint(path)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(IO_SECONDS)
        connection.connect(str(path))
        _check_peer(connection)
        if _endpoint(path) != exact:
            raise PermissionError("historical socket endpoint changed")
        connection.sendall(_packet(request))
        connection.shutdown(socket.SHUT_WR)
        return _read_packet(connection)


class SupervisorReadiness:
    """Web-side bounded callback. Missing/untrusted supervisor is unavailable."""

    def __init__(self, socket_path, port):
        self.socket_path = _path(socket_path)
        self.port = _port(port)
        self.build = _build_identity()

    def __call__(self, owner, saved, scope):
        try:
            request = _request(owner, saved, scope, self.port, self.build)
            value = _exchange(self.socket_path, request)
            if (set(value) != {"version", "nonce", "port", "build_sha256", "policy", "reason"}
                    or type(value["version"]) is not int or value["version"] != VERSION
                    or value["nonce"] != request["nonce"] or _port(value["port"]) != self.port
                    or value["build_sha256"] != self.build):
                raise ValueError("historical readiness response binding changed")
            if value["policy"] is None:
                return None, value["reason"] if (type(value["reason"]) is str
                                                   and value["reason"] in REASONS) else "worker_unavailable"
            if value["reason"] is not None:
                raise ValueError("ambiguous historical readiness response")
            policy = _decode_policy(value["policy"])
            if not _within_policy(policy, request["scope"]):
                return None, "full_window_policy_unavailable"
            return policy, None
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, RuntimeError):
            return None, "worker_unavailable"


class _ReadinessServer:
    """Only the separately initialized, real dispatcher can create a listener."""

    def __init__(self, dispatcher, socket_path, admitted):
        from .long_backtest_dispatcher import Dispatcher
        if type(dispatcher) is not Dispatcher or type(admitted) is not Event:
            raise ValueError("trusted dedicated historical dispatcher required")
        self.dispatcher = dispatcher
        self.admitted = admitted
        self.path = _path(socket_path)
        self.build = _build_identity()
        self.port = _port(dispatcher.workspace._engine.url.port)
        self.listener = None
        self.endpoint = None
        workspace_url=dispatcher.workspace._engine.url
        identity_url=dispatcher.identity._engine.url
        if ((workspace_url.host,workspace_url.database,workspace_url.username)
                    != ("127.0.0.1","gb_core","gb_workspace_login")
                or (identity_url.host,identity_url.database,identity_url.username,identity_url.port)
                    != ("127.0.0.1","gb_core","gb_identity_login",self.port)):
            raise ValueError("historical supervisor database target mismatch")
        _private_directory(self.path.parent)
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        created = None
        try:
            # An existing socket (even stale) needs explicit operator cleanup.
            # Never replace another worker's endpoint.
            listener.bind(str(self.path))
            info = self.path.lstat()
            created = (info.st_dev, info.st_ino)
            os.chmod(self.path, 0o600)
            self.endpoint = _endpoint(self.path)
            listener.listen(8)
            listener.settimeout(0.25)
            self.listener = listener
        except BaseException:
            listener.close()
            if created is not None:
                try:
                    info = self.path.lstat()
                    if stat.S_ISSOCK(info.st_mode) and (info.st_dev,info.st_ino)==created:
                        self.path.unlink()
                except OSError:
                    pass
            raise

    def _handle(self, connection):
        _check_peer(connection)
        request = _read_packet(connection)
        owner, saved, scope = _parse_request(request, self.port, self.build)
        policy, reason = None, "worker_unavailable"
        if self.admitted.is_set():
            policy, reason = self.dispatcher.readiness(owner, saved, scope)
        if policy is not None:
            # No test fixture chart profile or over-window request may cross
            # production readiness, even if a stale dispatcher regresses.
            if not _within_policy(policy, scope):
                policy, reason = None, "full_window_policy_unavailable"
            else:
                policy = _policy_receipt(policy)
                reason = None
        elif type(reason) is not str or reason not in REASONS:
            reason = "worker_unavailable"
        # A dispatch tick or shutdown may have commenced while checking.
        if not self.admitted.is_set():
            policy, reason = None, "worker_unavailable"
        connection.sendall(_packet(dict(version=VERSION, nonce=request["nonce"],
            port=self.port, build_sha256=self.build, policy=policy, reason=reason)))

    def serve(self, stop):
        while not stop.is_set():
            try:
                connection, _ = self.listener.accept()
            except socket.timeout:
                continue
            with connection:
                try:
                    self._handle(connection)
                except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, RuntimeError):
                    # Invalid/missed readiness never leaks raw exceptions or
                    # gets an admission. The next authenticated call can retry.
                    continue

    def close(self):
        self.admitted.clear()
        if self.listener is not None:
            self.listener.close()
            self.listener = None
        try:
            if self.endpoint is not None and _endpoint(self.path) == self.endpoint:
                self.path.unlink()
        except (OSError, ValueError):
            pass


def run_supervisor(dispatcher, socket_path, stop, *, interval=2.0, before_tick=None):
    """Explicit entry point for an already provisioned dedicated worker process.

    A successful bounded dispatcher tick publishes its genuine short-lived
    readiness. Busy, failed, stopped, or unprovisioned workers admit no new
    job; an existing report remains readable through the Web API. Neither
    web requests nor this link supply the profile, credentials, or policy.
    """
    from .long_backtest_dispatcher import DispatchCursor
    if (type(stop) is not Event or type(interval) not in (int, float) or not 0.25 <= interval <= 5.0
            or (before_tick is not None and not callable(before_tick))):
        raise ValueError("bounded dedicated supervisor interval required")
    admitted = Event()
    server = _ReadinessServer(dispatcher, socket_path, admitted)
    thread = Thread(target=server.serve, args=(stop,), name="gb-historical-readiness", daemon=True)
    cursor = DispatchCursor()
    try:
        thread.start()
        while not stop.is_set():
            if not thread.is_alive():
                raise RuntimeError("historical readiness listener unavailable")
            admitted.clear()
            if before_tick is not None:before_tick()
            cursor, _ = dispatcher.tick(cursor)
            if not stop.is_set() and thread.is_alive():
                admitted.set()
            stop.wait(interval)
    finally:
        admitted.clear()
        stop.set()
        if thread.ident is not None:
            thread.join(IO_SECONDS * 2)
        server.close()
