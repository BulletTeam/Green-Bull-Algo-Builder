"""Central Backtest source-generation authority; no source rewrite or admission change.

All source tables are ordinary logged relations at market_013. A subsequent
partitioning migration must provide equivalent direct-child mutation coverage
before this authority can be reused.
"""
from alembic import op

revision = "market_014"
down_revision = "market_013"
branch_labels = None
depends_on = None

LOCK = 573418684
DATA = ("index_minute_bars", "derivative_series", "derivative_observations",
        "reviewed_session_days", "reviewed_session_sources")
RECEIPTS = ("import_batches", "derivative_batches", "reference_batches")
TABLES = DATA + RECEIPTS

# One generation per touched scope/date, not per observation. Exact replay
# INSERT ON CONFLICT DO NOTHING leaves an empty transition table.
KEYS = {
    "index_minute_bars": """SELECT 'spot' AS domain, instrument||':'||source AS scope,
                              date '1970-01-01'+(minute/1440)::integer AS day FROM {rows}""",
    "derivative_series": """SELECT 'option_series' AS domain, underlying AS scope,expiry AS day
                             FROM {rows}
                             WHERE archive='upstox_option' AND identity_kind='expired_option'
                               AND interval_minutes=1 AND underlying IN ('N50','BN','SEN','FIN')""",
    # Deliberately broad day-key for observation changes. Joining current
    # series metadata inside a privileged writer's pre-existing snapshot
    # could classify an observation under a stale underlying. A different
    # derivative on the same day conservatively invalidates a receipt;
    # a different day does not. No writer-side series lookup is required.
    "derivative_observations": """SELECT 'option_observation' AS domain,'*' AS scope,trade_day AS day
                                    FROM {rows}""",
    "reviewed_session_days": """SELECT 'calendar' AS domain,segment AS scope,trade_day AS day FROM {rows}""",
    "reviewed_session_sources": """SELECT 'calendar' AS domain,segment AS scope,trade_day AS day FROM {rows}""",
}


def _trigger(table, suffix, operation, reference, function):
    name = "gb_bt_source_" + suffix
    op.execute("CREATE TRIGGER "+name+" "+operation+" ON gb_market."+table+
               reference+" FOR EACH STATEMENT EXECUTE FUNCTION gb_market."+function+"()")
    # Replication-mode writes must not bypass source-generation updates.
    op.execute("ALTER TABLE gb_market."+table+" ENABLE ALWAYS TRIGGER "+name)


def upgrade():
    expected=",".join("'"+name+"'" for name in TABLES)
    # Neither declarative partition direct-child writes nor traditional
    # inheritance direct-child writes hit a parent's statement trigger.
    # Fail the schema upgrade rather than claiming unsupported coverage.
    op.execute("""DO $$ BEGIN IF (
        SELECT count(*) FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='gb_market' AND c.relname IN ("""+expected+""")
          AND c.relkind='r' AND c.relpersistence='p' AND NOT c.relispartition
          AND NOT EXISTS(SELECT 1 FROM pg_catalog.pg_inherits i
                         WHERE i.inhrelid=c.oid OR i.inhparent=c.oid)
        ) <> """+str(len(TABLES))+""" THEN
          RAISE EXCEPTION 'Unsupported Backtest source relation topology';
        END IF; END; $$""")
    op.execute("""CREATE TABLE gb_market.backtest_source_generations (
      domain text NOT NULL CHECK(domain IN ('epoch','receipt_repair','spot','option_series','option_observation','calendar')),
      scope text NOT NULL CHECK(length(scope) BETWEEN 1 AND 64),
      day date NOT NULL CHECK(isfinite(day)),
      generation uuid NOT NULL DEFAULT pg_catalog.gen_random_uuid(),
      PRIMARY KEY(domain,scope,day)
    )""")
    op.execute("""INSERT INTO gb_market.backtest_source_generations(domain,scope,day)
                  VALUES('epoch','*',date '0001-01-01')""")
    op.execute("""REVOKE ALL ON gb_market.backtest_source_generations
        FROM PUBLIC,gb_market_ingest,gb_market_reader""")
    op.execute("GRANT SELECT ON gb_market.backtest_source_generations TO gb_market_reader")
    # Existing index/reference/derivative writers already use this exact
    # transaction lock. Enforce it even for a direct SQL/COPY/correction path.
    op.execute("""CREATE FUNCTION gb_market.backtest_source_write_lock() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN PERFORM pg_catalog.pg_advisory_xact_lock("""+str(LOCK)+"""); RETURN NULL; END; $$""")
    op.execute("""REVOKE ALL ON FUNCTION gb_market.backtest_source_write_lock() FROM PUBLIC""")
    # TRUNCATE takes ACCESS EXCLUSIVE before a statement trigger could wait
    # for the advisory lock, inverting final reader lock order. Destructive
    # reset is not a supported runtime correction: reject it, don't hide it.
    op.execute("""CREATE FUNCTION gb_market.backtest_source_no_truncate() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN RAISE EXCEPTION 'Backtest authoritative source cannot be truncated; restore a verified database instead';
        END; $$""")
    op.execute("REVOKE ALL ON FUNCTION gb_market.backtest_source_no_truncate() FROM PUBLIC")
    for table in TABLES:
        _trigger(table,"lock","BEFORE INSERT OR UPDATE OR DELETE","","backtest_source_write_lock")
        _trigger(table,"truncate","BEFORE TRUNCATE","","backtest_source_no_truncate")
    for table in DATA:
        function = "backtest_source_bump_"+table
        selects = KEYS[table]
        # Transition relations have fixed SQL names internal to the trigger.
        # One function, three independent AFTER single-event statement triggers.
        # UPDATE covers both old and new identities; no dynamic caller SQL.
        statements = []
        for condition, rows, prefix in (("TG_OP='INSERT'", ("bt_new",),""),
                                ("TG_OP='UPDATE'", ("bt_changed_old","bt_changed_new"),
                                 """WITH bt_changed_old AS (SELECT * FROM bt_old EXCEPT SELECT * FROM bt_new),
                                   bt_changed_new AS (SELECT * FROM bt_new EXCEPT SELECT * FROM bt_old) """),
                                ("TG_OP='DELETE'", ("bt_old",),"")):
            union = " UNION ".join(selects.format(rows=row) for row in rows)
            statements.append(("IF " if not statements else "ELSIF ")+condition+""" THEN
                """+prefix+"""INSERT INTO gb_market.backtest_source_generations(domain,scope,day)
                  SELECT DISTINCT domain,scope,day FROM ("""+union+""") AS touched
                  WHERE domain IS NOT NULL AND scope IS NOT NULL AND day IS NOT NULL
                  ON CONFLICT(domain,scope,day) DO UPDATE SET generation=pg_catalog.gen_random_uuid();
            """)
        op.execute("CREATE FUNCTION gb_market."+function+"""() RETURNS trigger
            LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
            BEGIN """+"".join(statements)+""" ELSE RAISE EXCEPTION 'Unsupported source mutation'; END IF;
            RETURN NULL; END; $$""")
        op.execute("REVOKE ALL ON FUNCTION gb_market."+function+"() FROM PUBLIC")
        for suffix,operation,ref in (("ins","AFTER INSERT"," REFERENCING NEW TABLE AS bt_new"),
                                     ("upd","AFTER UPDATE"," REFERENCING OLD TABLE AS bt_old NEW TABLE AS bt_new"),
                                     ("del","AFTER DELETE"," REFERENCING OLD TABLE AS bt_old")):
            _trigger(table,suffix,operation,ref,function)
    # Existing immutable FK receipt metadata may be reviewed/corrected by
    # a privileged migration. New unused receipts cannot alter an existing
    # observation: its FK child insert advances the scoped generation.
    # A receipt correction is conservatively a global invalidation.
    for suffix,ref,changed in (("upd"," REFERENCING OLD TABLE AS bt_old NEW TABLE AS bt_new",
                                "SELECT * FROM bt_old EXCEPT SELECT * FROM bt_new"),
                                ("del"," REFERENCING OLD TABLE AS bt_old","SELECT 1 FROM bt_old")):
        function = "backtest_source_receipt_"+suffix
        op.execute("CREATE FUNCTION gb_market."+function+"""() RETURNS trigger
            LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
            BEGIN
              IF EXISTS("""+changed+""") THEN
                INSERT INTO gb_market.backtest_source_generations(domain,scope,day)
                  VALUES('receipt_repair','*',date '0001-01-01')
                  ON CONFLICT(domain,scope,day) DO UPDATE SET generation=pg_catalog.gen_random_uuid();
              END IF;
              RETURN NULL;
            END; $$""")
        op.execute("REVOKE ALL ON FUNCTION gb_market."+function+"() FROM PUBLIC")
        for table in RECEIPTS:
            _trigger(table,suffix,"AFTER "+("UPDATE" if suffix=="upd" else "DELETE"),ref,function)


def downgrade():
    raise RuntimeError("Destructive downgrade disabled")
