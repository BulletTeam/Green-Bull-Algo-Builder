"""Explicit loopback HTTPS launcher for the provisioned PostgreSQL private desk."""
import argparse
import ipaddress
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


def vps_https_origin(value):
    """Validate the identical, canonical HTTPS origin used by the APK and proxy."""
    error = "VPS origin must be https:// plus a lowercase DNS name or public IPv4, without a port or path"
    if not re.fullmatch(r"https://[a-z0-9.-]{1,253}", value):
        raise ValueError(error)
    host = value.removeprefix("https://")
    try:
        address = ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError:
        labels = host.split(".")
        if (len(labels) < 2 or not labels[-1][:1].isalpha()
                or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                       for label in labels)):
            raise ValueError(error) from None
    else:
        if not address.is_global or address.is_multicast or address.is_reserved:
            raise ValueError(error)
    return value


def launch_spec(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cert", required=True, type=Path)
    p.add_argument("--key", required=True, type=Path)
    p.add_argument("--runtime-dir", type=Path,
                   default=Path.home() / "greenbull-private" / "runtime")
    p.add_argument("--pg-port", type=int, default=5433)
    p.add_argument("--port", type=int, default=8443)
    p.add_argument("--vps-origin", help="Canonical HTTPS origin of the same-host TLS reverse proxy; bind stays loopback")
    a = p.parse_args(argv)
    if not 1 <= a.pg_port <= 65535 or not 1 <= a.port <= 65535:
        p.error("Ports must be between 1 and 65535")
    if a.port in (8000, 8001, a.pg_port):
        p.error("HTTPS desk must use a separate port")
    try:
        origin = (f"https://127.0.0.1:{a.port}" if a.vps_origin is None
                  else vps_https_origin(a.vps_origin))
    except ValueError as exc:
        p.error(str(exc))
    cert = a.cert.expanduser().absolute()
    key = a.key.expanduser().absolute()
    runtime = a.runtime_dir.expanduser().absolute()
    try:
        info = key.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1):
            p.error("TLS private key must be a private regular file owned by this user")
        if not cert.is_file() or cert.samefile(key):
            p.error("A separate TLS certificate file is required")
        if not runtime.is_dir():
            p.error("Provision the PostgreSQL runtime before starting the private desk")
    except OSError:
        p.error("TLS certificate, private key or runtime directory unavailable")
    env = dict(os.environ)
    env.update(GB_AUTH_ORIGIN=origin,
               GB_RUNTIME_DIR=str(runtime), GB_PG_PORT=str(a.pg_port))
    command = [sys.executable, "-m", "uvicorn", "pg_identity_api:app_factory",
               "--factory", "--host", "127.0.0.1", "--port", str(a.port),
               "--ssl-certfile", str(cert), "--ssl-keyfile", str(key),
               "--no-proxy-headers", "--no-access-log", "--no-server-header"]
    return command, Path(__file__).resolve().parent, env


def main(argv=None):
    command, cwd, env = launch_spec(argv)
    return subprocess.call(command, cwd=cwd, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
