"""Create and verify private SQLite snapshots before a manual migration."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import shutil
import stat
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def private_folder(path):
    p = Path(path).expanduser().absolute()
    st = p.lstat()
    if (not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid()
            or st.st_mode & 0o077):
        raise PermissionError("Backup folder must be owned and private")
    p = p.resolve()
    if p == ROOT or ROOT in p.parents:
        raise ValueError("Never store backups inside the repository")
    return p


def regular(path, private=False):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or (private and (info.st_mode & 0o077 or info.st_nlink != 1))):
        raise PermissionError("Unsafe file")
    return path


def digest(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
        return h.hexdigest()


def flush(path):
    with path.open("rb") as f:
        os.fsync(f.fileno())


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def check_database(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        if db.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",):
            raise ValueError("SQLite integrity check failed")


def create(source, destination, timeout=300):
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError("Invalid backup timeout")
    source = regular(Path(source).expanduser().absolute()).resolve()
    destination = Path(destination).expanduser().absolute()
    parent = private_folder(destination.parent)
    destination = parent / destination.name
    destination.mkdir(mode=0o700)  # exclusive reservation, never overwrite
    target = destination / "snapshot.db"
    manifest = destination / "manifest.json"
    deadline = time.monotonic() + timeout

    def progress(status, remaining, total):
        if time.monotonic() > deadline:
            raise TimeoutError("SQLite backup timed out")

    # Reserve a private file before SQLite opens it.
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=5)) as original:
        original.execute("PRAGMA query_only=ON")
        with closing(sqlite3.connect(target, timeout=5)) as snapshot:
            original.backup(snapshot, pages=256, progress=progress, sleep=0.05)
            snapshot.execute("PRAGMA journal_mode=DELETE")
    check_database(target)
    flush(target)
    report = {"version": 1, "bytes": target.stat().st_size, "sha256": digest(target)}
    # A failed backup leaves an incomplete private folder, not a valid manifest.
    pending = destination / ".manifest-pending"
    fd = os.open(pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(report, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(pending, manifest)
    sync_dir(destination)
    sync_dir(parent)
    return report


def _manifest_object(pairs):
    report = {}
    for key, value in pairs:
        if key in report:
            raise ValueError("Duplicate backup manifest field")
        report[key] = value
    return report


def _private_reader(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1):
            raise PermissionError("Unsafe snapshot descriptor")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _unchanged(path, descriptor, expected):
    if (_identity(os.fstat(descriptor.fileno())) != expected
            or _identity(path.lstat()) != expected):
        raise ValueError("Snapshot evidence changed during verification")


def verify(destination):
    destination = private_folder(destination)
    manifest = regular(destination / "manifest.json", private=True)
    target = regular(destination / "snapshot.db", private=True)
    with _private_reader(manifest) as metadata, _private_reader(target) as snapshot:
        manifest_id = _identity(os.fstat(metadata.fileno()))
        snapshot_id = _identity(os.fstat(snapshot.fileno()))
        raw = metadata.read(4097)
        if len(raw) > 4096:
            raise ValueError("Invalid manifest size")
        report = json.loads(raw.decode("utf-8"), object_pairs_hook=_manifest_object)
        if (not isinstance(report, dict) or set(report) != {"version", "bytes", "sha256"}
                or type(report["version"]) is not int or report["version"] != 1
                or type(report["bytes"]) is not int or report["bytes"] <= 0
                or not isinstance(report["sha256"], str) or len(report["sha256"]) != 64
                or any(c not in "0123456789abcdef" for c in report["sha256"])):
            raise ValueError("Invalid backup manifest")
        h = hashlib.sha256()
        for chunk in iter(lambda: snapshot.read(1024 * 1024), b""):
            h.update(chunk)
        actual = {"version": 1, "bytes": snapshot_id[2], "sha256": h.hexdigest()}
        if report != actual:
            raise ValueError("Backup manifest mismatch")
        _unchanged(manifest, metadata, manifest_id)
        _unchanged(target, snapshot, snapshot_id)
        check_database(target)
        _unchanged(target, snapshot, snapshot_id)
        _unchanged(manifest, metadata, manifest_id)
    return actual

def rehearse(destination, scratch_parent):
    """Restore a verified byte-for-byte copy into a fresh disposable directory."""
    import tempfile
    destination = private_folder(destination)
    scratch_parent = private_folder(scratch_parent)
    expected = verify(destination)
    if scratch_parent == destination or destination in scratch_parent.parents:
        raise ValueError("Scratch folder must be outside the backup")
    with tempfile.TemporaryDirectory(prefix="gb-restore-", dir=scratch_parent) as work:
        target = Path(work) / "restored.db"
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as out, (destination / "snapshot.db").open("rb") as source:
            shutil.copyfileobj(source, out, length=1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
        if target.stat().st_size != expected["bytes"] or digest(target) != expected["sha256"]:
            raise ValueError("Restored bytes differ from verified backup")
        check_database(target)
        # Prove that the restored copy can open a writable transaction.
        # Never run this probe against the source or the backup.
        with closing(sqlite3.connect(target, timeout=5)) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS temp.gb_restore_probe (value INTEGER)")
            db.execute("INSERT INTO temp.gb_restore_probe VALUES (1)")
            if db.execute("SELECT value FROM temp.gb_restore_probe").fetchone() != (1,):
                raise ValueError("Restore transaction probe failed")
            db.rollback()
        if digest(target) != expected["sha256"]:
            raise ValueError("Restore probe changed database bytes")
        if verify(destination) != expected:
            raise ValueError("Backup changed during rehearsal")
    return {**expected, "restore_rehearsal": "passed"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    p = commands.add_parser("create")
    p.add_argument("--source", required=True, type=Path)
    p.add_argument("--destination", required=True, type=Path)
    p.add_argument("--timeout", type=int, default=300)
    p = commands.add_parser("verify")
    p.add_argument("--destination", required=True, type=Path)
    p = commands.add_parser("rehearse")
    p.add_argument("--destination", required=True, type=Path)
    p.add_argument("--scratch-parent", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.mode == "create":
            result = create(args.source, args.destination, args.timeout)
        elif args.mode == "verify":
            result = verify(args.destination)
        else:
            result = rehearse(args.destination, args.scratch_parent)
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as exc:
        print("BACKUP FAILED:", type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
