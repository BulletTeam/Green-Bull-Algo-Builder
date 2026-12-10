"""Private PostgreSQL logical backups and non-destructive restore rehearsal.

Operator-only local CLI. No live service calls, no credentials in arguments or
manifests, no restore over existing databases. Stop writers before taking a
coordinated backup; separate database snapshots are not globally atomic.
Only rehearse backups created by a trusted operator, on a disposable cluster
where possible. Hashes detect corruption, not malicious replacement.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from uuid import uuid4

import psycopg
from psycopg import sql

from pg_migrate import DATABASES, HEADS, config_for
from alembic.script import ScriptDirectory
from .pg_provision import admin_args
from sqlite_snapshot import private_folder, regular, digest, sync_dir

SCHEMAS = {"core": ("gb_identity", "gb_private", "public"),
           "market": ("gb_market", "public")}
MANIFEST = "manifest.json"
MAX_MANIFEST = 16384
MIGRATION_LOCK = 573418681


def check_options(port, timeout):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid local PostgreSQL port")
    if type(timeout) is not int or not 1 <= timeout <= 86400:
        raise ValueError("Invalid backup timeout")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def run_tool(tool, args, password=None, *, stdin=None, stdout=None, timeout=300):
    if tool not in ("pg_dump", "pg_restore"):
        raise ValueError("Invalid PostgreSQL client tool")
    binary = shutil.which(tool)
    if binary is None:
        raise FileNotFoundError("PostgreSQL client required")
    # Do not inherit libpq service files, alternate hosts, startup options or
    # credentials. The password exists only in this child's environment.
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    if password is not None:
        env["PGPASSWORD"] = password
    subprocess.run([binary, *args], env=env, stdin=stdin if stdin is not None else subprocess.DEVNULL,
                   stdout=stdout if stdout is not None else subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=timeout, check=True)


def connection_flags(port, database):
    return ["--host=127.0.0.1", f"--port={port}", "--username=gb_admin",
            "--no-password", f"--dbname={database}"]


def schema_sections(connection, target):
    """Fingerprint catalog definitions, not database contents or secrets.

    Stable across restored database OIDs/names. Include column defaults,
    constraints, indexes, row-level policies, triggers, schema/table/column
    ACLs and function definitions. Ignore planner statistics and storage sizes.
    """
    schemas = list(SCHEMAS[target])
    queries = (
        """SELECT n.nspname, ARRAY(SELECT x::text FROM unnest(n.nspacl) x ORDER BY x::text)
            FROM pg_namespace n WHERE n.nspname=ANY(%s) ORDER BY n.nspname""",
        """SELECT n.nspname,c.relname,c.relkind::text,c.relrowsecurity,c.relforcerowsecurity,
              ARRAY(SELECT x::text FROM unnest(c.relacl) x ORDER BY x::text),
              coalesce(pg_get_partkeydef(c.oid),''),
              CASE WHEN c.relispartition THEN pg_get_expr(c.relpartbound,c.oid) ELSE '' END
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname=ANY(%s) AND c.relkind IN ('r','p','v','m','S','f')
            ORDER BY n.nspname,c.relname""",
        """SELECT n.nspname,c.relname,row_number() OVER (PARTITION BY c.oid ORDER BY a.attnum),a.attname,format_type(a.atttypid,a.atttypmod),
              a.attnotnull,a.attidentity::text,a.attgenerated::text,
              coalesce(pg_get_expr(d.adbin,d.adrelid),''),
              ARRAY(SELECT x::text FROM unnest(a.attacl) x ORDER BY x::text)
            FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace
            LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum
            WHERE n.nspname=ANY(%s) AND c.relkind IN ('r','p','v','m','f')
              AND a.attnum>0 AND NOT a.attisdropped
            ORDER BY n.nspname,c.relname,a.attnum""",
        """SELECT n.nspname,c.relname,k.conname,pg_get_constraintdef(k.oid),k.convalidated
            FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=ANY(%s)
            ORDER BY n.nspname,c.relname,k.conname,pg_get_constraintdef(k.oid),k.convalidated""",
        """SELECT n.nspname,c.relname,i.relname,pg_get_indexdef(i.oid),x.indisvalid,x.indisready
            FROM pg_index x JOIN pg_class c ON c.oid=x.indrelid
            JOIN pg_class i ON i.oid=x.indexrelid JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname=ANY(%s) ORDER BY n.nspname,c.relname,i.relname""",
        """SELECT n.nspname,c.relname,p.polname,p.polcmd::text,p.polpermissive,
              ARRAY(SELECT CASE WHEN r=0 THEN 'PUBLIC' ELSE pg_get_userbyid(r) END
                  FROM unnest(p.polroles) r ORDER BY 1),
              pg_get_expr(p.polqual,p.polrelid),pg_get_expr(p.polwithcheck,p.polrelid)
            FROM pg_policy p JOIN pg_class c ON c.oid=p.polrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=ANY(%s)
            ORDER BY n.nspname,c.relname,p.polname""",
        """SELECT n.nspname,c.relname,t.tgname,t.tgenabled::text,pg_get_triggerdef(t.oid)
            FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=ANY(%s) AND NOT t.tgisinternal
            ORDER BY n.nspname,c.relname,t.tgname""",
        """SELECT n.nspname,p.proname,pg_get_function_identity_arguments(p.oid),
              pg_get_functiondef(p.oid),
              ARRAY(SELECT x::text FROM unnest(p.proacl) x ORDER BY x::text)
            FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            WHERE n.nspname=ANY(%s) AND p.prokind IN ('f','p','w')
            ORDER BY n.nspname,p.proname,pg_get_function_identity_arguments(p.oid)""",
    )
    connection.execute("SET LOCAL search_path=pg_catalog")
    names=("schemas","relations","columns","constraints","indexes","policies","triggers","functions")
    return {name:connection.execute(query,(schemas,)).fetchall() for name,query in zip(names,queries)}


def schema_fingerprint(connection,target):
    sections=schema_sections(connection,target)
    return hashlib.sha256(canonical(list(sections.values())).encode()).hexdigest()


def schema_section_hashes(connection,target):
    return {name:hashlib.sha256(canonical(rows).encode()).hexdigest()
            for name,rows in schema_sections(connection,target).items()}


def inspect_schema(c, target, database, revision=None):
    if c.execute("SELECT current_user,current_database()").fetchone() != ("gb_admin", database):
        raise RuntimeError("Unexpected PostgreSQL connection")
    if c.execute("SELECT version_num FROM public.alembic_version").fetchall() != [(revision or HEADS[target],)]:
        raise RuntimeError("Unexpected PostgreSQL schema revision")
    return schema_fingerprint(c, target)


def archive_info(path):
    path = regular(path, private=True)
    size = path.stat().st_size
    if size <= 0:
        raise ValueError("Empty PostgreSQL archive")
    return {"bytes": size, "sha256": digest(path)}


def unique_manifest_fields(pairs):
    value={}
    for key,item in pairs:
        if key in value:raise ValueError("Duplicate backup manifest field")
        value[key]=item
    return value


@contextmanager
def verified_archive(path,record):
    """Validate the exact private file descriptor handed to pg_restore."""
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as source:
        info=os.fstat(source.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid()
                or info.st_mode&0o077 or info.st_nlink!=1):
            raise PermissionError("Unsafe file")
        def check():
            source.seek(0)
            h=hashlib.sha256();size=0
            for chunk in iter(lambda:source.read(1024*1024),b""):
                size+=len(chunk)
                if size>record["bytes"]:raise ValueError("PostgreSQL archive checksum mismatch")
                h.update(chunk)
            if size!=record["bytes"] or h.hexdigest()!=record["sha256"]:
                raise ValueError("PostgreSQL archive checksum mismatch")
            source.seek(0)
        check()
        yield source
        check()


def read_manifest(destination):
    path = regular(destination / MANIFEST, private=True)
    if path.stat().st_size > MAX_MANIFEST:
        raise ValueError("Oversized PostgreSQL backup manifest")
    value = json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=unique_manifest_fields)
    if (not isinstance(value, dict) or set(value) != {"version","created_at","quiesced_attested","databases"}
            or type(value["version"]) is not int or value["version"] != 1 or value["quiesced_attested"] is not True
            or not isinstance(value["databases"], dict) or set(value["databases"]) != set(DATABASES)):
        raise ValueError("Invalid PostgreSQL backup manifest")
    stamp = datetime.fromisoformat(value["created_at"])
    if stamp.utcoffset() is None or stamp > datetime.now(timezone.utc):
        raise ValueError("Invalid backup timestamp")
    for target, record in value["databases"].items():
        if (not isinstance(record, dict) or set(record) not in ({"revision","schema_sha256","bytes","sha256"},
                   {"revision","schema_sha256","schema_sections","bytes","sha256"})
                or not isinstance(record["revision"],str) or not re.fullmatch(target+r"_[0-9]{3}",record["revision"])
                or type(record["bytes"]) is not int or record["bytes"] <= 0
                or any(not isinstance(record[k],str) or not re.fullmatch("[0-9a-f]{64}",record[k])
                       for k in ("schema_sha256","sha256"))):
            raise ValueError("Invalid backup database entry")
        sections=record.get("schema_sections")
        if "schema_sections" in record and (not isinstance(sections,dict)
                or set(sections)!={"schemas","relations","columns","constraints","indexes","policies","triggers","functions"}
                or any(not isinstance(h,str) or not re.fullmatch("[0-9a-f]{64}",h) for h in sections.values())):
            raise ValueError("Invalid backup schema section hashes")
        # A prior known schema remains a valid backup after an upgrade.
        # Never execute or resolve an arbitrary manifest-supplied revision.
        revisions={x.revision for x in ScriptDirectory.from_config(config_for(target)).walk_revisions()}
        if record["revision"] not in revisions:
            raise ValueError("Unknown backup schema revision")
    return value


def verify(destination, *, timeout=300):
    check_options(5433, timeout)
    destination = private_folder(destination)
    manifest = read_manifest(destination)
    for target, record in manifest["databases"].items():
        path = destination / (target + ".dump")
        if archive_info(path) != {k:record[k] for k in ("bytes","sha256")}:
            raise ValueError("PostgreSQL archive checksum mismatch")
        with verified_archive(path,record) as source:
            run_tool("pg_restore", ["--list"], stdin=source, timeout=timeout)
    return manifest


def create(destination, password, *, port=5433, timeout=1800, confirm_quiesced=False):
    check_options(port, timeout)
    if confirm_quiesced is not True:
        raise ValueError("Stop application writers and explicitly confirm quiescence")
    destination = Path(destination).expanduser().absolute()
    parent = private_folder(destination.parent)
    destination = parent / destination.name
    destination.mkdir(mode=0o700)
    manifest = dict(version=1, created_at=datetime.now(timezone.utc).isoformat(),
                    quiesced_attested=True, databases={})
    for target, database in DATABASES.items():
        path = destination / (target + ".dump")
        with psycopg.connect(dbname=database, **admin_args(password,port)) as c:
            c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            c.execute("SET LOCAL lock_timeout='5s'")
            c.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
            fingerprint = inspect_schema(c,target,database)
            section_hashes = schema_section_hashes(c,target)
            snapshot = c.execute("SELECT pg_export_snapshot()").fetchone()[0]
            fd = os.open(path, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600)
            with os.fdopen(fd,"wb") as out:
                run_tool("pg_dump", [*connection_flags(port,database),"--format=custom",
                         "--lock-wait-timeout=5000",f"--snapshot={snapshot}"], password,
                         stdout=out,timeout=timeout)
                out.flush()
                os.fsync(out.fileno())
        with path.open("rb") as source:
            run_tool("pg_restore", ["--list"], stdin=source, timeout=timeout)
        manifest["databases"][target]=dict(revision=HEADS[target],schema_sha256=fingerprint,schema_sections=section_hashes,**archive_info(path))
    # Publish completion only after both databases have been dumped and checked.
    pending = destination / ".manifest-pending"
    fd = os.open(pending, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as out:
        out.write(canonical(manifest))
        out.flush()
        os.fsync(out.fileno())
    os.replace(pending,destination/MANIFEST)
    sync_dir(destination)
    sync_dir(parent)
    return manifest


@contextmanager
def scratch_database(password,port):
    """Exclusive random name, revoke PUBLIC before allowing any connections."""
    name = "gb_rehearsal_" + uuid4().hex
    with psycopg.connect(dbname="postgres",autocommit=True,**admin_args(password,port)) as admin:
        if admin.execute("SELECT current_user,rolsuper FROM pg_roles WHERE rolname=current_user").fetchone() != ("gb_admin",True):
            raise RuntimeError("Scratch PostgreSQL administrator required")
        admin.execute(sql.SQL("CREATE DATABASE {} WITH TEMPLATE template0 ALLOW_CONNECTIONS false").format(sql.Identifier(name)))
        try:
            admin.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
            admin.execute(sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS true").format(sql.Identifier(name)))
            yield name
        finally:
            # Only our newly reserved name is ever eligible for cleanup.
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def rehearse(destination,password,*,port=5433,timeout=1800,confirm_scratch=False):
    check_options(port,timeout)
    if confirm_scratch is not True:
        raise ValueError("Explicit scratch-cluster confirmation required")
    destination=private_folder(destination)
    expected=verify(destination,timeout=timeout)
    for target,record in expected["databases"].items():
        with scratch_database(password,port) as name:
            with verified_archive(destination/(target+".dump"),record) as source:
                run_tool("pg_restore",[*connection_flags(port,name),"--single-transaction",
                         "--exit-on-error","--no-owner"],password,stdin=source,timeout=timeout)
            with psycopg.connect(dbname=name,**admin_args(password,port)) as c:
                c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                if inspect_schema(c,target,name,record["revision"])!=record["schema_sha256"]:
                    sections=record.get("schema_sections",{})
                    actual=schema_section_hashes(c,target) if sections else {}
                    changed=",".join(k for k,v in sections.items() if actual[k]!=v)
                    raise ValueError("Restored schema fingerprint mismatch: "+target+(" ("+changed+")" if changed else ""))
    if verify(destination,timeout=timeout)!=expected:
        raise ValueError("Backup changed during rehearsal")
    return dict(expected,restore_rehearsal="passed",restored_to_production=False)


def main(argv=None):
    import getpass
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("create","verify","rehearse"))
    p.add_argument("--destination",type=Path,required=True)
    p.add_argument("--port",type=int,default=5433)
    p.add_argument("--timeout",type=int,default=1800)
    p.add_argument("--confirm-quiesced",action="store_true")
    p.add_argument("--confirm-scratch",action="store_true")
    a=p.parse_args(argv)
    try:
        check_options(a.port,a.timeout)
        if a.mode=="verify":result=verify(a.destination,timeout=a.timeout)
        elif a.mode=="create":
            if not a.confirm_quiesced:raise ValueError("Quiescence confirmation required")
            result=create(a.destination,getpass.getpass("PostgreSQL administrator password: "),
                          port=a.port,timeout=a.timeout,confirm_quiesced=True)
        else:
            if not a.confirm_scratch:raise ValueError("Scratch confirmation required")
            result=rehearse(a.destination,getpass.getpass("Scratch PostgreSQL administrator password: "),
                            port=a.port,timeout=a.timeout,confirm_scratch=True)
        print(canonical(result))
        return 0
    except Exception as exc:
        print("POSTGRES BACKUP FAILED:",type(exc).__name__,file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
