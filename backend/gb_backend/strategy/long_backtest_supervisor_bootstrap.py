"""Explicit, separately provisioned historical dispatcher entry point.

The Web service never imports a normal runtime/broker vault for this worker.
An operator pins a completed capacity/config receipt, supplies a separate
identity-only envelope and existing historical-only vault, and invokes this
entry point with the already supported reduced environment. No defaults,
service installation, quota change or provider action occurs here.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import secrets
import signal
import stat
from threading import Event

from credential_vault import create_private, private_dir, read_private, seal, unseal
from . import long_backtest_worker_capacity as capacity
from .long_backtest_supervisor_link import (
    _decode_policy, _is_hex, _invalid_constant, _path, _port, _private_directory,
    _unique_pairs, run_supervisor,
)

IDENTITY_SCOPE = "historical-supervisor-identity"
IDENTITY_KEY = "supervisor-identity.key"
IDENTITY_ENVELOPE = "supervisor-identity.aes"
UNRELATED = ("runtime.aes", "master.key", "historical.aes", "historical.key")


def _directory(value, *, private=False, create=False):
    raw = Path(value)
    if not raw.is_absolute() or ".." in raw.parts or raw.anchor != "/":
        raise ValueError("explicit local supervisor directory required")
    if create:
        if raw.parent.resolve(strict=True)!=raw.parent:
            raise ValueError("canonical supervisor directory parent required")
        private_dir(raw, True)
    if raw.resolve(strict=True) != raw or not raw.is_dir():
        raise ValueError("canonical local supervisor directory required")
    if private:
        private_dir(raw)
    return raw


def _identity_dir(value, *, create=False):
    root = _directory(value, private=True, create=create)
    if (any((root/name).exists() or (root/name).is_symlink() for name in UNRELATED)
            or any(item.name not in (IDENTITY_KEY,IDENTITY_ENVELOPE) for item in root.iterdir())):
        raise ValueError("separate supervisor identity vault required")
    return root


def _identity_password(value, port):
    if (type(value) is not dict or set(value) != {"version", "port", "identity_password"}
            or type(value["version"]) is not int or value["version"] != 1
            or _port(value["port"]) != port or type(value["identity_password"]) is not str
            or not 40 <= len(value["identity_password"]) <= 512 or "\x00" in value["identity_password"]):
        raise ValueError("exact scoped historical identity credentials required")
    return value["identity_password"]


def provision_identity_envelope(directory, port, identity_password):
    """Explicit offline setup of an existing scoped role; never read another vault.

    The password is passed by a trusted provisioner, never argv or environment.
    No database, broker, account, or admin credential grants are performed.
    """
    value = dict(version=1, port=_port(port), identity_password=identity_password)
    _identity_password(value, port)
    root = _identity_dir(directory, create=True)
    target = root/IDENTITY_ENVELOPE
    if target.exists() or target.is_symlink():
        raise FileExistsError("supervisor identity envelope already exists")
    try:
        key = read_private(root/IDENTITY_KEY)
    except FileNotFoundError:
        key = secrets.token_bytes(32)
        create_private(root/IDENTITY_KEY, key)
    create_private(target, seal(key, IDENTITY_SCOPE, value))


def _load_identity(root, port):
    path = _identity_dir(root)
    return _identity_password(unseal(read_private(path/IDENTITY_KEY), IDENTITY_SCOPE,
                                    read_private(path/IDENTITY_ENVELOPE)), port)


@dataclass(frozen=True, slots=True)
class ReviewedConfig:
    port: int
    engine_sha256: str
    policy: object
    profile: capacity.ColdProfile
    limits: capacity.CapacityLimits
    identity_vault: Path
    local_path: Path
    core_data_dir: Path
    socket_path: Path
    lease_seconds: int


def _config_fields(value):
    expected = {"version","port","engine_sha256","policy","profile","limits",
                "identity_vault","local_path","core_data_dir","socket_path","lease_seconds"}
    if (type(value) is not dict or set(value) != expected
            or type(value["version"]) is not int or value["version"] != 1
            or not _is_hex(value["engine_sha256"],64)
            or type(value["lease_seconds"]) is not int or not 3<=value["lease_seconds"]<=300):
        raise ValueError("exact reviewed supervisor configuration required")
    port = _port(value["port"])
    paths = ("identity_vault","local_path","core_data_dir","socket_path")
    if any(type(value[k]) is not str for k in paths):
        raise ValueError("explicit reviewed local paths required")
    profile = capacity.ColdProfile(**value["profile"])
    limits = capacity.CapacityLimits(**value["limits"])
    policy = _decode_policy(value["policy"])
    if (profile.engine_sha256 != value["engine_sha256"]
            or profile.digest() != limits.approved_profile_sha256
            or profile.policy_sha256 != sha256(capacity._canonical(policy.receipt())).hexdigest()):
        raise ValueError("reviewed capacity/config identity mismatch")
    identity = _identity_dir(value["identity_vault"])
    local = _directory(value["local_path"],private=True)
    core = _directory(value["core_data_dir"])
    sock = _path(value["socket_path"])
    _private_directory(sock.parent)
    if local == core or identity in (local,core,sock.parent):
        raise ValueError("separate local worker storage and credential directory required")
    return ReviewedConfig(port,value["engine_sha256"],policy,profile,limits,
                          identity,local,core,sock,value["lease_seconds"])


def _checked_config_bytes(path, expected_sha256):
    if not _is_hex(expected_sha256,64):
        raise ValueError("reviewed supervisor configuration hash required")
    path = Path(path)
    if not path.is_absolute() or path.anchor != "/" or ".." in path.parts:
        raise ValueError("explicit private supervisor config required")
    _directory(path.parent,private=True)
    raw = read_private(path)
    if sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("reviewed supervisor configuration changed")
    return raw


def read_reviewed_config(path, expected_sha256):
    """The operator pins the exact private configuration, including the limits."""
    raw=_checked_config_bytes(path,expected_sha256)
    try:
        value = json.loads(raw,object_pairs_hook=_unique_pairs,
                           parse_constant=_invalid_constant)
        return _config_fields(value)
    except (KeyError,TypeError,AttributeError,OverflowError,RecursionError) as exc:
        raise ValueError("invalid reviewed supervisor configuration") from exc


def _postmaster_identity(core_data_dir, port):
    """Corroborate the actual readable *local* cluster, not an arbitrary disk."""
    path = core_data_dir/"postmaster.pid"
    fd = os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_size>4096
                or info.st_uid!=core_data_dir.stat().st_uid):
            raise ValueError("unverified PostgreSQL postmaster identity")
        with os.fdopen(fd,"rb",closefd=False) as src:
            raw=src.read(4097)
        if len(raw)>4096:
            raise ValueError("unverified PostgreSQL postmaster identity")
    finally:
        os.close(fd)
    rows=raw.decode("utf-8").splitlines()
    if len(rows)<4:
        raise ValueError("unverified PostgreSQL postmaster identity")
    pid,started,actual_port = int(rows[0]),int(rows[2]),int(rows[3])
    if (pid<=1 or started<=0 or actual_port!=port or rows[1]!=str(core_data_dir)
            or Path(f"/proc/{pid}/comm").read_text().strip() not in ("postgres","postmaster")):
        raise ValueError("local PostgreSQL postmaster identity changed")
    return pid,started


def _verify_storage(identity_pool, core_data_dir, port):
    """Read-only target proof before capacity admission and before any job claim."""
    before=_postmaster_identity(core_data_dir,port)
    if identity_pool.service!="identity":
        raise ValueError("trusted identity pool required")
    with identity_pool.transaction() as connection:
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        current=connection.exec_driver_sql("""SELECT current_database(),inet_server_port(),
            floor(extract(epoch from pg_postmaster_start_time()))::bigint""").one()
        external=connection.exec_driver_sql("""SELECT count(*) FROM pg_catalog.pg_tablespace
            WHERE spcname NOT IN ('pg_default','pg_global')""").scalar_one()
    # The postmaster PID file and database must describe the same local
    # target. External tablespaces are outside this single-path capacity proof.
    if tuple(current[:2])!=("gb_core",port) or abs(current[2]-before[1])>1 or external!=0:
        raise ValueError("local PostgreSQL storage target unavailable")
    if _postmaster_identity(core_data_dir,port)!=before:
        raise ValueError("local PostgreSQL storage target changed")


@contextmanager
def prepare_supervisor(config_path, expected_sha256):
    """No configuration writes, job claims, quota changes or listener in preflight."""
    from . import long_backtest_worker_runtime as runtime
    if not runtime.enabled():
        raise ValueError("historical worker disabled")
    config=read_reviewed_config(config_path,expected_sha256)
    # Reads only the existing narrowly scoped historical envelope. The
    # isolated child receives neither the separate identity credential nor
    # a normal all-service vault.
    bootstrap,passwords,_engine=runtime._material()
    if (bootstrap.port!=config.port or bootstrap.engine_sha256!=config.engine_sha256
            or runtime.preflight(config.engine_sha256)!=bootstrap):
        raise ValueError("reviewed historical bootstrap changed")
    historical=Path(bootstrap.directory)
    identity_path=config.identity_vault
    if (identity_path==historical or identity_path in historical.parents
            or historical in identity_path.parents):
        raise ValueError("separate historical identity scope required")
    identity_password=_load_identity(identity_path,config.port)
    if identity_password in (passwords["workspace"],passwords["reader"]):
        raise ValueError("distinct historical identity scope required")
    from pg_runtime import RuntimePool
    from .long_backtest_dispatcher import Dispatcher
    identity=workspace=None
    try:
        identity=RuntimePool("identity",identity_password,port=config.port,pool_size=1)
        workspace=RuntimePool("workspace",passwords["workspace"],port=config.port,pool_size=1)
        del identity_password,passwords
        runtime.verify_supervisor_pool(identity,bootstrap,"identity")
        runtime.verify_supervisor_pool(workspace,bootstrap,"workspace")
        if not identity.check_ready() or not workspace.check_ready():
            raise ValueError("historical supervisor pools unavailable")
        _verify_storage(identity,config.core_data_dir,config.port)
        capacity.admit(config.profile,config.limits,
                       capacity.probe_linux(config.local_path,config.core_data_dir),
                       config.policy,config.engine_sha256)
        if not runtime.still_enabled(bootstrap):
            raise ValueError("historical bootstrap changed")
        dispatcher=Dispatcher(identity,workspace,config.policy,config.engine_sha256,
            config.profile,config.limits,local_path=config.local_path,
            core_path=config.core_data_dir,slot_path=config.local_path/"long_backtest.slot",
            lease_seconds=config.lease_seconds)
        yield dispatcher,config
    finally:
        if workspace is not None:workspace.dispose()
        if identity is not None:identity.dispose()


def main(argv=None):
    parser=argparse.ArgumentParser(description="Dedicated, reviewed historical Backtest supervisor")
    parser.add_argument("--config",required=True,help="existing private reviewed config path")
    parser.add_argument("--config-sha256",required=True,help="exact independently reviewed config SHA-256")
    parser.add_argument("--preflight",action="store_true",help="verify only; never listen or dispatch")
    args=parser.parse_args(argv)
    try:
        with prepare_supervisor(args.config,args.config_sha256) as (dispatcher,config):
            if args.preflight:
                print("Historical supervisor preflight verified; no worker or listener started.")
                return 0
            stop=Event()
            previous={sig:signal.signal(sig,lambda *_:stop.set())
                      for sig in (signal.SIGINT,signal.SIGTERM)}
            try:
                # Existing dispatcher capacity, queue, immutable source and
                # publication guards are always rechecked by the actual job.
                def before_tick():
                    _checked_config_bytes(args.config,args.config_sha256)
                    _verify_storage(dispatcher.identity,config.core_data_dir,config.port)
                run_supervisor(dispatcher,config.socket_path,stop,before_tick=before_tick)
            finally:
                for sig,handler in previous.items():signal.signal(sig,handler)
        return 0
    except Exception as exc:
        # Raw exception strings can include credential paths or DB identifiers.
        print("Historical supervisor unavailable ("+type(exc).__name__+").")
        return 1


if __name__=="__main__":
    raise SystemExit(main())
