"""Dedicated historical-only local runtime. No service startup or production enable.

A separately provisioned AES-GCM envelope contains exactly two existing PG
roles; never open the all-service runtime vault. OS account is trusted, as
with the existing vault; the supervisor itself must be a dedicated process.
"""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import importlib
import os
import secrets
import stat
import sys

from credential_vault import create_private, private_dir, read_private, seal, unseal
from pg_runtime import RuntimePool
from . import backtest_source_snapshot as pipeline
from ..database import backtest_source_generation as source_authority
from .long_backtest_worker import HistoricalDependencies

SCOPE="historical-backtest-runtime"
ENABLED="GB_HISTORICAL_WORKER_ENABLED"
DIRECTORY="GB_HISTORICAL_WORKER_VAULT"
PORT="GB_HISTORICAL_WORKER_PORT"
# Multiprocessing spawn inherits the environment. Require a dedicated,
# explicitly reduced environment rather than leaking any unrelated secrets
# into the historical child. Never mutate the calling process environment.
_ALLOWED_ENV=frozenset((ENABLED,DIRECTORY,PORT,"PATH","HOME","LANG","LANGUAGE","LC_ALL","LC_CTYPE",
    "TZ","USER","LOGNAME","SHELL","PWD","VIRTUAL_ENV","PYTHONUNBUFFERED",
    "PYTHONDONTWRITEBYTECODE","OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS","VECLIB_MAXIMUM_THREADS",
    # Nonsecret test-origin markers only; neither relaxes any runtime guard.
    "GITHUB_ACTIONS","GB_PG_DISPOSABLE"))


@dataclass(frozen=True,slots=True)
class Bootstrap:
    directory:str
    port:int
    envelope_sha256:str
    engine_sha256:str
    key_identity:tuple[int,int,int,int]


def enabled():
    return os.environ.get(ENABLED)=="1"


def _validate_payload(value,port):
    if (type(port) is not int or not 1<=port<=65535 or type(value) is not dict
            or set(value)!={"version","port","passwords"} or type(value["version"]) is not int
            or value["version"]!=1 or type(value["port"]) is not int or value["port"]!=port):
        raise ValueError("historical vault scope or target mismatch")
    pw=value["passwords"]
    if (type(pw) is not dict or set(pw)!={"workspace","reader"}
            or any(type(v) is not str or not 40<=len(v)<=512 or "\x00" in v for v in pw.values())
            or pw["workspace"]==pw["reader"]):
        raise ValueError("exact distinct historical credentials required")
    return pw


def provision_envelope(directory,port,workspace_password,reader_password):
    """Explicit offline operator setup; no reading any other vault or DB mutation.

    This is deliberately not invoked by preflight, HTTP, or child runtime.
    Existing key/envelope are never overwritten. Use separately supplied,
    existing role credentials, not broker/account/admin credentials.
    """
    data=dict(version=1,port=port,passwords=dict(workspace=workspace_password,reader=reader_password))
    _validate_payload(data,port)
    path=private_dir(directory,True)
    keypath=path/"historical.key"
    target=path/"historical.aes"
    # Fail if an operator accidentally targets the ordinary service vault.
    if any((path/name).exists() or (path/name).is_symlink() for name in ("runtime.aes","master.key")):
        raise ValueError("dedicated historical vault directory required")
    if target.exists() or target.is_symlink():
        raise FileExistsError("historical envelope exists")
    try:key=read_private(keypath)
    except FileNotFoundError:
        key=secrets.token_bytes(32)
        create_private(keypath,key)
    create_private(target,seal(key,SCOPE,data))


def _config():
    # OFF before resolving paths, reading keys or opening DB pools.
    if not enabled():
        raise ValueError("historical worker disabled")
    if set(os.environ)-_ALLOWED_ENV:
        raise ValueError("dedicated historical supervisor environment required")
    raw=os.environ.get(DIRECTORY,"")
    porttext=os.environ.get(PORT,"")
    if not raw or not Path(raw).is_absolute() or not porttext.isascii() or not porttext.isdecimal():
        raise ValueError("explicit historical vault and port required")
    port=int(porttext)
    if not 1<=port<=65535:
        raise ValueError("invalid historical port")
    path=private_dir(raw)
    if any((path/name).exists() or (path/name).is_symlink() for name in ("runtime.aes","master.key")):
        raise ValueError("dedicated historical vault directory required")
    return path.resolve(strict=True),port


def _engine():
    builder=Path(__file__).resolve().parents[3]/"builder"
    expected=(builder/"algo_builder.py").resolve(strict=True)
    # Exact checked-out shared engine, never an externally supplied module.
    sys.path.insert(0,str(builder))
    try:engine=importlib.import_module("algo_builder")
    finally:sys.path.remove(str(builder))
    if Path(engine.__file__).resolve(strict=True)!=expected:
        raise ValueError("historical engine identity mismatch")
    engine.BASE_TF=1
    return engine


def _key_identity(path):
    info=path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid()
            or info.st_mode&0o077 or info.st_nlink!=1 or info.st_size!=32):
        raise PermissionError("invalid historical key file")
    return info.st_dev,info.st_ino,info.st_mtime_ns,info.st_ctime_ns


def _material(expected=None):
    path,port=_config()
    raw=read_private(path/"historical.aes")
    engine=_engine()
    key_path=path/"historical.key"
    key_identity=_key_identity(key_path)
    config=Bootstrap(str(path),port,sha256(raw).hexdigest(),pipeline._engine_sha(engine),key_identity)
    if expected is not None and (type(expected) is not Bootstrap or config!=expected):
        raise ValueError("historical bootstrap changed")
    key=read_private(key_path)
    if _key_identity(key_path)!=key_identity:
        raise ValueError("historical key changed during bootstrap")
    pw=_validate_payload(unseal(key,SCOPE,raw),port)
    return config,pw,engine


def _dependencies(expected=None):
    descriptor,pw,engine=_material(expected)
    workspace=reader=None
    def close():
        if reader is not None:reader.dispose()
        if workspace is not None:workspace.dispose()
    try:
        workspace=RuntimePool("workspace",pw["workspace"],port=descriptor.port,pool_size=1)
        reader=RuntimePool("reader",pw["reader"],port=descriptor.port,pool_size=1)
        if not workspace.check_ready() or not reader.check_ready():
            raise ValueError("historical database unavailable")
        # Exact generation trigger/topology and reader rights, catalog only.
        # This is not a claim of coverage for any requested market range.
        with reader.transaction() as c:
            source_authority._check_contract(c)
        return descriptor,HistoricalDependencies(workspace,reader,engine,close)
    except BaseException:
        close()
        raise


def preflight(expected_engine_sha256):
    """Verify actual scoped pool checkout; return only immutable nonsecret evidence."""
    descriptor,deps=_dependencies()
    try:
        if descriptor.engine_sha256!=expected_engine_sha256:
            raise ValueError("historical engine changed")
        return descriptor
    finally:deps.close()


def verify_supervisor_pool(pool,expected,service):
    """Fence parent pools to the exact loopback target used by the child."""
    targets={"workspace":("gb_core","gb_workspace_login"),
             "identity":("gb_core","gb_identity_login")}
    if service not in targets or type(expected) is not Bootstrap or pool.service!=service:
        raise ValueError("wrong historical supervisor pool")
    try:
        url=pool._engine.url
        if (url.host!="127.0.0.1" or url.port!=expected.port
                or (url.database,url.username)!=targets[service]):
            raise ValueError("historical supervisor target mismatch")
    except AttributeError:
        raise ValueError("historical supervisor target unavailable") from None


def make_historical_dependencies(expected):
    """Only the spawned child invokes this with the preclaim descriptor."""
    if type(expected) is not Bootstrap:
        raise ValueError("exact historical bootstrap required")
    return _dependencies(expected)[1]


def still_enabled(expected):
    """Check mode/path/port/encrypted envelope identity without decrypting."""
    try:
        path,port=_config()
        return (type(expected) is Bootstrap and str(path)==expected.directory and port==expected.port
                and _key_identity(path/"historical.key")==expected.key_identity
                and sha256(read_private(path/"historical.aes")).hexdigest()==expected.envelope_sha256
                and pipeline._engine_sha(_engine())==expected.engine_sha256)
    except (ValueError,OSError,RuntimeError):
        return False
