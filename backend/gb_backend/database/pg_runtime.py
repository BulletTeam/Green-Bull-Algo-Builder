"""Bounded PostgreSQL service pools with strict schema and role contracts.
Only server-trusted authenticated UUIDs may be passed to workspace(). Never expose
these connections or SQL execution directly to a client.
"""
import re
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import URL, create_engine, event, text
from sqlalchemy.exc import DisconnectionError
from pg_migrate import HEADS

SERVICES={
    "identity":("gb_core","gb_identity_login","gb_identity_runtime"),
    "workspace":("gb_core","gb_workspace_login","gb_core_runtime"),
    "account":("gb_core","gb_account_login","gb_account_admin"),
    "ingest":("gb_market","gb_ingest_login","gb_market_ingest"),
    "reader":("gb_market","gb_reader_login","gb_market_reader"),
}

class RuntimeSchemaRevisionError(RuntimeError):
    """The connected database was not migrated to this runtime's exact head."""


def _revision_label(rows):
    if not rows:
        return "<missing>"
    if len(rows) != 1:
        return "<multiple>"
    revision = rows[0][0]
    if not isinstance(revision, str) or not re.fullmatch(r"(?:core|market)_[0-9]{3}", revision):
        return "<invalid>"
    return revision


class RuntimePool:
    def __init__(self,service,password,*,port=5433,pool_size=2):
        if service not in SERVICES or not isinstance(password,str) or not password:
            raise ValueError("Invalid runtime configuration")
        if type(pool_size) is not int or type(port) is not int or not 1<=pool_size<=4 or not 1<=port<=65535:
            raise ValueError("Invalid pool bounds")
        self.service=service
        db,login,group=SERVICES[service]
        self._engine=create_engine(URL.create("postgresql+psycopg",username=login,
                    password=password,host="127.0.0.1",port=port,database=db),
                    pool_size=pool_size,max_overflow=0,pool_timeout=5,pool_pre_ping=True,
                    pool_reset_on_return="rollback",hide_parameters=True,
                    connect_args={"connect_timeout":5})
        @event.listens_for(self._engine,"checkout")
        def check(conn,record,proxy):
            try:
                with conn.cursor() as cur:
                    cur.execute("""SELECT current_database(),current_user,session_user,
                        current_setting('gb.user_id',true),
                        rolcanlogin,rolinherit,rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls
                        FROM pg_roles WHERE rolname=current_user""")
                    row=cur.fetchone()
                    if not row or tuple(row[:3])!=(db,login,login) or row[3] not in (None,"") or tuple(row[4:])!=(True,True,False,False,False,False,False):
                        raise DisconnectionError("Unexpected runtime identity or leaked scope")
                    cur.execute("""SELECT rolname,rolcanlogin,rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls
                        FROM pg_roles WHERE rolname<>current_user AND pg_has_role(current_user,oid,'MEMBER')""")
                    if cur.fetchall()!=[(group,False,False,False,False,False,False)]:
                        raise DisconnectionError("Unexpected runtime role membership")
                    # Membership alone does not prove inherited rights. A changed
                    # database/table ACL must be fenced before returning a connection.
                    other="gb_market" if db=="gb_core" else "gb_core"
                    cur.execute("""SELECT
                        pg_catalog.pg_has_role(current_user,CAST(%s AS name),'USAGE'),
                        pg_catalog.has_database_privilege(current_user,current_database(),'CONNECT'),
                        pg_catalog.has_database_privilege(current_user,current_database(),'CREATE'),
                        pg_catalog.has_database_privilege(current_user,current_database(),'TEMP'),
                        pg_catalog.has_database_privilege(current_user,CAST(%s AS name),'CONNECT'),
                        pg_catalog.has_schema_privilege(current_user,'public','CREATE'),
                        pg_catalog.has_table_privilege(current_user,'public.alembic_version',
                            'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')""",(group,other))
                    privileges=cur.fetchone()
                    if privileges is None or tuple(privileges)!=(True,True,False,False,False,False,False):
                        raise DisconnectionError("Unexpected runtime privilege")
                    # The runtime can read (never write) the migration revision.
                    # Refuse a partially upgraded or mismatched database.
                    cur.execute("SELECT version_num FROM public.alembic_version")
                    expected = HEADS["core" if db == "gb_core" else "market"]
                    revisions = cur.fetchall()
                    if revisions != [(expected,)]:
                        # DisconnectionError makes SQLAlchemy retry and replace the
                        # deterministic mismatch with "This connection is closed".
                        # A normal exception rejects and invalidates this checkout.
                        raise RuntimeSchemaRevisionError(
                            f"Unexpected runtime schema revision: db={_revision_label(revisions)} expected={expected}"
                        )
                conn.rollback()
            except Exception:
                conn.rollback()
                raise

    @contextmanager
    def _transaction(self,uid=None,*,read_snapshot=False):
        with self._engine.begin() as conn:
            if read_snapshot:
                conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            conn.exec_driver_sql("SET LOCAL statement_timeout='15s'")
            conn.exec_driver_sql("SET LOCAL lock_timeout='3s'")
            conn.exec_driver_sql("SET LOCAL idle_in_transaction_session_timeout='15s'")
            conn.exec_driver_sql("SET LOCAL search_path=pg_catalog")
            if self.service=="reader":
                conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            if uid is not None:
                conn.execute(text("SELECT set_config('gb.user_id',:uid,true)"),{"uid":str(uid)})
            yield conn

    def transaction(self):
        if self.service=="workspace":
            raise ValueError("Workspace requires trusted user scope")
        return self._transaction()

    def workspace(self,trusted_uid):
        if self.service!="workspace" or not isinstance(trusted_uid,UUID):
            raise ValueError("Workspace requires a server-authenticated UUID")
        return self._transaction(trusted_uid)

    def archive_read_snapshot(self,trusted_uid=None):
        """Pin one read-only archive snapshot; owner scope is server-trusted."""
        if self.service=="reader" and trusted_uid is None:
            return self._transaction(read_snapshot=True)
        if self.service=="workspace" and isinstance(trusted_uid,UUID):
            return self._transaction(trusted_uid,read_snapshot=True)
        raise ValueError("Read snapshot requires market reader or trusted workspace owner")

    def check_ready(self):
        """Force the real checkout identity/schema guard without user data or writes."""
        with self._engine.connect() as conn:
            if conn.exec_driver_sql("SELECT 1").scalar_one()!=1:
                raise RuntimeError("Runtime database readiness failed")
        return True

    def dispose(self):
        self._engine.dispose()
