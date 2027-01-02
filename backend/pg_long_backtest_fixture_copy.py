"""Disposable synthetic benchmark COPY seeder, never a runtime import path.

The benchmark's main entry must first prove a fresh loopback fixture cluster.
Every plan keeps its existing verifier, digest and receipt; COPY replaces only
the per-observation fixture insertion. No privileges or constraints change.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date


MAX_COPY_ROWS = 52500
MAX_COPY_PLANS = 32
OBS = ("ts", "revision_epoch", "trade_day", "open", "high", "low", "close",
       "volume", "oi", "iv", "observed_strike", "spot",
       "volume_zero_ambiguous", "oi_zero_ambiguous")
COPY_SQL = (
    "COPY gb_market.derivative_observations(series_id," + ",".join(OBS) +
    ",batch_digest) FROM STDIN"
)


@dataclass(frozen=True)
class FixtureCluster:
    system_id: str
    started_at: object


def fresh_fixture_cluster(admin):
    """Call only BEFORE database creation, on the benchmark admin connection."""
    from pg_long_backtest_benchmark import guard, seed_mode
    guard()
    if seed_mode() != "fixture-copy":
        raise ValueError("Fixture COPY mode not enabled")
    row = admin.execute("""SELECT host(inet_server_addr()),inet_server_port(),
        current_user,current_database(),current_setting('server_version_num'),
        system_identifier::text,pg_postmaster_start_time(),pg_is_in_recovery()
        FROM pg_control_system()""").fetchone()
    databases = {r[0] for r in admin.execute("SELECT datname FROM pg_database").fetchall()}
    roles = {r[0] for r in admin.execute(
        "SELECT rolname FROM pg_roles WHERE left(rolname,3)<>'pg_'").fetchall()}
    busy = admin.execute("""SELECT 1 FROM pg_stat_activity
        WHERE backend_type='client backend' AND pid<>pg_backend_pid() LIMIT 1""").fetchone()
    if (not row or tuple(row[:4]) != ("127.0.0.1", 5433, "gb_admin", "postgres")
            or not 180000 <= int(row[4]) < 190000 or not row[5]
            or row[6] is None or row[7] is not False
            or databases != {"postgres", "template0", "template1"}
            or roles != {"gb_admin"} or busy):
        raise SystemExit("Fixture COPY requires the exact fresh disposable PG18 cluster")
    return FixtureCluster(str(row[5]), row[6])


def market_witness(admin, cluster):
    # Same physical cluster and freshly created market database; recheck
    # before seeding. The data writer receives no admin connection.
    row = admin.execute("""SELECT host(inet_server_addr()),inet_server_port(),
        current_user,current_database(),system_identifier::text,
        pg_postmaster_start_time(),pg_is_in_recovery(),
        (SELECT oid FROM pg_database WHERE datname=current_database())
        FROM pg_control_system()""").fetchone()
    if (not isinstance(cluster, FixtureCluster) or not row or
            tuple(row[:7]) != ("127.0.0.1", 5433, "gb_admin", "gb_market",
                               cluster.system_id, cluster.started_at, False)):
        raise RuntimeError("Fixture COPY market cluster mismatch")
    return row[7]


def verify_inputs(pairs):
    from gb_backend.database.derivative_plans import verify_plan, MAX_PAGE
    from gb_backend.database.reference_plans import canonical
    if not 1 <= len(pairs) <= MAX_COPY_PLANS:
        raise ValueError("Fixture COPY plan group exceeded")
    total = 0
    digests = set()
    identities = {}
    receipts = []
    rows_by_week = defaultdict(list)
    for plan, expected in pairs:
        info = verify_plan(plan)
        ident = plan["identity"]
        sid = ident["series_id"]
        if (expected != info["sha256"] or expected in digests
                or plan["archive"] != "upstox_option" or plan["jobs"]
                or ident["underlying"] != "N50"
                or not ident["source_key"].startswith("NSE_FO|long_fixture_")
                or ident["metadata"]["trading_symbol"] not in ("SYNTH CE", "SYNTH PE")
                or not 1 <= info["observations"] <= MAX_PAGE):
            raise ValueError("Fixture COPY only accepts verified synthetic option plans")
        digests.add(expected)
        if sid in identities and canonical(identities[sid]) != canonical(ident):
            raise ValueError("Conflicting fixture series identity")
        identities[sid] = ident
        total += info["observations"]
        if total > MAX_COPY_ROWS:
            raise ValueError("Fixture COPY row group exceeded")
        receipts.append(dict(digest=expected, archive=ident["archive"], series_id=sid,
                             first_day=info["first"], last_day=info["last"],
                             observation_count=info["observations"], source_scope=plan["scope"]))
        for r in plan["observations"]:
            # Fixed seven-day buckets, including holidays, with bounded rows.
            week = date.fromisoformat(r["trade_day"]).toordinal() // 7
            rows_by_week[week].append((sid, *(r[k] for k in OBS), expected))
    return list(identities.values()), receipts, rows_by_week


def copy_plans(pool, market_admin, cluster, pairs):
    from gb_backend.database import derivative_store as store
    from gb_backend.database.reference_plans import canonical
    from pg_runtime import RuntimePool
    from pg_long_backtest_benchmark import guard, seed_mode
    local_identity=guard()
    if (seed_mode() != "fixture-copy" or not isinstance(pool, RuntimePool)
            or pool.service != "ingest" or not isinstance(cluster, FixtureCluster)
            or (local_identity is not None and cluster.system_id != local_identity[1])):
        raise ValueError("Fixture COPY requires an explicit scoped ingest fixture")
    expected_oid = market_witness(market_admin, cluster)
    identities, receipts, by_week = verify_inputs(pairs)
    with pool.transaction() as c:
        actual = c.exec_driver_sql("""SELECT host(inet_server_addr()),inet_server_port(),
            current_database(),current_user,session_user,pg_postmaster_start_time(),
            (SELECT oid FROM pg_database WHERE datname=current_database())""").one()
        if tuple(actual) != ("127.0.0.1", 5433, "gb_market", "gb_ingest_login",
                             "gb_ingest_login", cluster.started_at, expected_oid):
            raise RuntimeError("Fixture COPY ingest identity mismatch")
        store.q(c, "SELECT pg_advisory_xact_lock(:lock)", lock=store.LOCK)
        payload = canonical(identities)
        store.q(c, store.SERIES_INSERT, rows=payload)
        if store.q(c, store.SERIES_VERIFY, rows=payload).scalar_one() != len(identities):
            raise ValueError("Conflicting fixture series metadata")
        # Fresh-only inserts. Conflict is an error, never silently dropped.
        store.q(c, """INSERT INTO gb_market.derivative_batches(
            digest,archive,series_id,first_day,last_day,observation_count,source_scope)
            SELECT digest,archive,series_id,first_day,last_day,observation_count,source_scope
            FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS b(
                digest text,archive text,series_id text,first_day date,last_day date,
                observation_count integer,source_scope jsonb)""", rows=canonical(receipts))
        raw = c.connection.driver_connection
        with raw.cursor() as cursor:
            for week in sorted(by_week):
                with cursor.copy(COPY_SQL) as copy:
                    for row in by_week[week]:
                        copy.write_row(row)
        # Only the existing scoped RuntimePool commits the transaction.
    return receipts


def readback_receipts(pool, expected):
    """One bounded read per group; verify every original receipt field."""
    from gb_backend.database import derivative_store as store
    from gb_backend.database.reference_plans import canonical
    if pool.service != "reader" or not 1 <= len(expected) <= MAX_COPY_PLANS:
        raise ValueError("Bounded fixture receipt readback required")
    with pool.transaction() as c:
        rows = store.q(c, """SELECT digest,archive,series_id,first_day::text,last_day::text,
            observation_count,source_scope FROM gb_market.derivative_batches
            WHERE digest=ANY(:digests)""", digests=[x["digest"] for x in expected]).mappings().all()
    key = lambda r: r["digest"]
    if canonical(sorted((dict(r) for r in rows), key=key)) != canonical(sorted(expected, key=key)):
        raise AssertionError("Fixture COPY receipt readback mismatch")


def rollback_probe(pool, reader, market_admin, cluster, plan, digest):
    """Actual duplicate COPY batch must roll back rows, receipts and generations."""
    from psycopg.errors import UniqueViolation
    from gb_backend.database import derivative_plans as plans
    from gb_backend.database.reference_plans import canonical
    from gb_backend.database import derivative_store as store
    import copy
    # Two valid one-row plans with different receipt digests and the same
    # PK observation. COPY must fail, rather than suppressing conflict.
    good = copy.deepcopy(plan)
    good["observations"] = good["observations"][:1]
    day = good["observations"][0]["trade_day"]
    good["scope"].update(first=day, last=day)
    duplicate = copy.deepcopy(good)
    duplicate["scope"]["limit"] = plans.MAX_PAGE - 1
    a, b = plans.report(good)["sha256"], plans.report(duplicate)["sha256"]
    assert a != b and digest == plans.report(plan)["sha256"]
    def witness():
        with reader.transaction() as c:
            counts = store.q(c, """SELECT (SELECT count(*) FROM gb_market.derivative_series),
                (SELECT count(*) FROM gb_market.derivative_batches),
                (SELECT count(*) FROM gb_market.derivative_observations)""").one()
            generations = store.q(c, """SELECT domain,scope,day::text,generation::text
                FROM gb_market.backtest_source_generations ORDER BY domain,scope,day""").all()
        return tuple(counts), canonical([list(r) for r in generations])
    before = witness()
    if before[0] != (0, 0, 0):
        raise RuntimeError("Fixture rollback probe requires empty derivative store")
    try:
        copy_plans(pool, market_admin, cluster, [(good, a), (duplicate, b)])
    except UniqueViolation:
        pass
    else:
        raise AssertionError("Fixture duplicate COPY did not fail")
    assert witness() == before
