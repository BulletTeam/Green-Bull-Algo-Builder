"""Explicit local PostgreSQL development service provisioning; no live orders.
Creates five fixed LOGIN roles only after the versioned schemas exist.
Never prints passwords, never resets an existing role, never overwrites a vault.
A staged encrypted credential file is retained if DB creation rolls back.
"""
import argparse
import contextlib
import fcntl
import getpass
import json
import os
import secrets
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from sqlalchemy import text
from pg_runtime import RuntimePool,SERVICES
from pg_migrate import DATABASES as MIGRATION_DATABASES, HEADS
from credential_vault import LocalVault,private_dir

DEFAULT_DIR=Path.home()/"greenbull-private"/"runtime"
LOCK_ID=573418682
DATABASES={database:HEADS[name] for name,database in MIGRATION_DATABASES.items()}

@contextlib.contextmanager
def locked(directory):
    fd=os.open(directory/".provision.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        st=os.fstat(fd)
        import stat
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise PermissionError("Invalid provisioning lock")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:os.close(fd)

def credentials(vault,port):
    data=vault.load()
    if not isinstance(data,dict) or data.get("version")!=1 or data.get("port")!=port:
        raise ValueError("Vault target mismatch")
    pw=data.get("passwords")
    if not isinstance(pw,dict) or set(pw)!=set(SERVICES) or any(not isinstance(v,str) or len(v)<40 for v in pw.values()):
        raise ValueError("Incomplete service credentials")
    return pw

def admin_args(password,port):
    return dict(host="127.0.0.1",port=port,user="gb_admin",password=password,connect_timeout=5)

def verify(directory,port=5433):
    pw=credentials(LocalVault(directory),port)
    for service,(db,login,group) in SERVICES.items():
        pool=RuntimePool(service,pw[service],port=port,pool_size=1)
        try:
            ctx=pool.workspace(__import__("uuid").uuid4()) if service=="workspace" else pool.transaction()
            with ctx as c:
                if c.execute(text("SELECT current_user")).scalar_one()!=login:raise RuntimeError("Wrong service login")
                # Database ACLs: own DB only, no CREATE or TEMP.
                own=c.execute(text("SELECT has_database_privilege(current_user,current_database(),'CONNECT'),has_database_privilege(current_user,current_database(),'CREATE'),has_database_privilege(current_user,current_database(),'TEMP')")).one()
                if tuple(own)!=(True,False,False):raise RuntimeError("Unexpected database privileges")
                other="gb_market" if db=="gb_core" else "gb_core"
                if c.execute(text("SELECT has_database_privilege(current_user,:db,'CONNECT')"),{"db":other}).scalar_one():
                    raise RuntimeError("Cross-database access granted")
                if c.execute(text("SELECT has_schema_privilege(current_user,'public','CREATE')")).scalar_one():
                    raise RuntimeError("Unexpected public schema create privilege")
                revision=c.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one()
                if revision!=DATABASES[db]:raise RuntimeError("Unexpected schema revision")
                # Runtime roles must never have migration metadata write access.
                for privilege in ("INSERT","UPDATE","DELETE","TRUNCATE","REFERENCES","TRIGGER"):
                    if c.execute(text("SELECT has_table_privilege(current_user,'public.alembic_version',:p)"),{"p":privilege}).scalar_one():
                        raise RuntimeError("Unexpected migration write privilege")
            try:
                with psycopg.connect(host="127.0.0.1",port=port,user=login,password=pw[service],dbname=other,connect_timeout=5):
                    pass
            except psycopg.OperationalError as exc:
                if exc.sqlstate not in (None,"42501"):raise
            else:raise RuntimeError("Cross-database login accepted")
        finally:pool.dispose()

def provision(directory,password,port=5433):
    directory=private_dir(directory,True)
    args=admin_args(password,port)
    with locked(directory):
        # Do not initialize credentials or roles against the wrong schema.
        for db,revision in DATABASES.items():
            with psycopg.connect(dbname=db,**args) as c:
                if c.execute("SELECT current_user,current_database()").fetchone()!=("gb_admin",db):
                    raise RuntimeError("Wrong bootstrap identity")
                if c.execute("SELECT version_num FROM public.alembic_version").fetchall()!=[(revision,)]:
                    raise RuntimeError("Unexpected schema revision")
        with psycopg.connect(dbname="postgres",**args) as c:
            c.execute("SELECT pg_advisory_xact_lock(%s)",(LOCK_ID,))
            c.execute("SET LOCAL lock_timeout='5s'")
            c.execute("SET LOCAL password_encryption='scram-sha-256'")
            if not c.execute("SELECT rolsuper FROM pg_roles WHERE rolname=current_user").fetchone()[0]:
                raise RuntimeError("Bootstrap administrator required")
            logins=[v[1] for v in SERVICES.values()]
            present=c.execute("SELECT rolname FROM pg_roles WHERE rolname=ANY(%s)",(logins,)).fetchall()
            if present and len(present)!=len(logins):
                raise RuntimeError("Partial service role state; manual inspection required")
            if present and not (directory/"runtime.aes").is_file():
                raise RuntimeError("Existing roles have no matching vault; no passwords changed")
            vault=LocalVault(directory,create=not bool(present))
            if not vault.data_path.exists():
                vault.save_new({"version":1,"port":port,"passwords":{s:secrets.token_urlsafe(48) for s in SERVICES}})
            pw=credentials(vault,port)
            if not present:
                for service,(db,login,group) in SERVICES.items():
                    row=c.execute("SELECT rolcanlogin,rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls FROM pg_roles WHERE rolname=%s",(group,)).fetchone()
                    if row!=(False,False,False,False,False,False):raise RuntimeError("Unexpected group role")
                    c.execute(sql.SQL("CREATE ROLE {} LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}").format(sql.Identifier(login),sql.Literal(pw[service])))
                    c.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(group),sql.Identifier(login)))
                for db in DATABASES:
                    c.execute(sql.SQL("REVOKE CONNECT,TEMPORARY,CREATE ON DATABASE {} FROM PUBLIC").format(sql.Identifier(db)))
                    for target,login,group in SERVICES.values():
                        if target==db:
                            c.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(db),sql.Identifier(group)))
            # Vault was durably staged before the DB transaction; retry is safe.
        verify(directory,port)

def reconcile(directory,port=5433):
    """Read-only schema and import-receipt audit; not a coverage certification."""
    verify(directory,port)
    pw=credentials(LocalVault(directory),port)
    pool=RuntimePool("reader",pw["reader"],port=port,pool_size=1)
    try:
        with pool.transaction() as c:
            c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            rows=c.execute(text("""SELECT kind,count(*) AS batches,
                coalesce(sum(observation_count),0) AS reported_rows
                FROM gb_market.import_batches GROUP BY kind ORDER BY kind""")).mappings().all()
            return dict(schema=dict(DATABASES),roles_verified=True,
                        import_receipts=[dict(kind=r["kind"],batches=int(r["batches"]),
                                              reported_rows=int(r["reported_rows"])) for r in rows],
                        coverage_verified=False,read_only=True)
    finally:pool.dispose()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=["create","check","reconcile"])
    p.add_argument("--directory",type=Path,default=DEFAULT_DIR)
    p.add_argument("--port",type=int,default=5433)
    p.add_argument("--confirm-dev",action="store_true")
    a=p.parse_args()
    if not 1<=a.port<=65535:p.error("Invalid port")
    if a.mode=="create" and not a.confirm_dev:p.error("create requires --confirm-dev (restricts PUBLIC database access)")
    try:
        if a.mode=="create":provision(a.directory,getpass.getpass("PostgreSQL bootstrap password: "),a.port)
        elif a.mode=="reconcile":
            print(json.dumps(reconcile(a.directory,a.port),sort_keys=True));return 0
        else:verify(a.directory,a.port)
    except Exception as exc:
        print("SERVICE PROVISION FAILED:",type(exc).__name__,file=sys.stderr)
        return 1
    print("SERVICE PROVISION PASS: five restricted logins; vault authenticated")
    return 0

if __name__=="__main__":raise SystemExit(main())
