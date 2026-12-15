"""Read-only directory and TOC validation for custom private Builder archives.

This reports only catalog counts. It does not execute SQL or restore anything.
"""
import argparse
import json
import os
import re
import stat
import subprocess

TABLES = frozenset(("upstox_minute_batches", "upstox_intake_status", "upstox_equity_daily"))
ROW = re.compile(r"([1-9][0-9]{0,8}); [0-9]+ [0-9]+ TABLE DATA gb_private ([a-z_]+) [A-Za-z0-9_][A-Za-z0-9_\-]*$")
MAX_BYTES = 4 * 1024 ** 3
MAX_TOC = 64 * 1024


def toc_tables(raw):
    if len(raw) > MAX_TOC:
        raise ValueError("archive catalog exceeds limit")
    tables, ids = set(), set()
    for line in raw.decode("ascii").splitlines():
        if not line or line.startswith(";"):
            continue
        match = ROW.fullmatch(line)
        if not match:
            raise ValueError("unexpected archive object")
        object_id, table = match.groups()
        if table not in TABLES or table in tables or object_id in ids:
            raise ValueError("invalid archive object")
        tables.add(table)
        ids.add(object_id)
    if not tables:
        raise ValueError("missing private table data")
    return tables


def inspect(path):
    if not os.path.isabs(path):
        raise ValueError("absolute file required")
    directory, name = os.path.split(path)
    fd_dir = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd_dir)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("private backup directory required")
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd_dir)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or
                    info.st_uid != os.getuid() or info.st_nlink != 1 or not 5 <= info.st_size <= MAX_BYTES):
                raise ValueError("private custom dump required")
            if os.read(fd, 5) != b"PGDMP":
                raise ValueError("wrong dump format")
            os.lseek(fd, 0, os.SEEK_SET)
            # No connection flags; stderr can contain a path, so never echo it.
            with subprocess.Popen(["pg_restore", "--list", f"/proc/self/fd/{fd}"],
                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, pass_fds=(fd,),
                     env={"PATH":"/usr/bin:/bin", "LC_ALL":"C"}) as proc:
                from selectors import DefaultSelector, EVENT_READ
                from time import monotonic
                deadline = monotonic() + 15
                raw = bytearray()
                try:
                    with DefaultSelector() as select:
                        select.register(proc.stdout, EVENT_READ)
                        while True:
                            remaining = deadline-monotonic()
                            if remaining <= 0 or not select.select(remaining):
                                raise ValueError("archive catalog timed out")
                            chunk = os.read(proc.stdout.fileno(), 4096)
                            if not chunk:
                                break
                            raw.extend(chunk)
                            if len(raw) > MAX_TOC:
                                raise ValueError("archive catalog exceeds limit")
                    if proc.wait(timeout=max(0.01, deadline-monotonic())):
                        raise ValueError("archive catalog unavailable")
                except BaseException:
                    if proc.poll() is None:
                        proc.kill()
                    raise
            after = os.fstat(fd)
            if (info.st_size,info.st_mtime_ns,info.st_ctime_ns) != (after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                raise ValueError("archive changed during validation")
            return toc_tables(raw)
        finally:
            os.close(fd)
    finally:
        os.close(fd_dir)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True)
    args = parser.parse_args(argv)
    try:
        tables = inspect(args.archive)
    except (ValueError, OSError, subprocess.SubprocessError):
        print(json.dumps({"state":"archive_unavailable"}))
        return 1
    print(json.dumps({"state":"catalog_validated","tables":len(tables),"rows_validated":False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
