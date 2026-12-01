# ADR 001 — Production database architecture

Status: accepted architecture; implementation and migration not yet approved for production use.
Decision date: 2026-12-02.

## Decision

Use PostgreSQL 18 as the production database family, on a supported patched release.
Start with two logical databases: gb_core and gb_market. Separate credentials,
connection pools and workload limits. Do not assume logical databases provide
physical CPU, disk or failure isolation. SQLite remains a legacy migration source
and local single-user store. No mandatory MongoDB, Redis or time-series extension.
Use Psycopg 3, SQLAlchemy 2 and independent Alembic revision histories per database.
Pin tested dependency versions when implementing the database layer.

## Core schema contract (design, not executable DDL)

- Identity: immutable UUID, unique canonical username, password hash plus algorithm
  parameters, account status and role; owner bootstrap out of band. Invite tokens
  and sessions stored as digests, expiry and revocation, transactional invite use.
  Do not infer identity mappings from a name or email during migration.
- Broker accounts: unique provider + verified canonical broker account identity,
  exactly one assigned user per account; one user may have multiple accounts.
  Keep encrypted secrets separate from account metadata; keys outside the database.
  Admin market-data credentials are separate from trader account credentials.
- Account state: per-account holdings, positions, funds and margins with timestamps,
  source and freshness. Orders, executions, external references and request
  idempotency keys have explicit account scope and unique constraints.
  Unknown execution outcome requires reconciliation before retry.
- Strategies, backtests, watchlists, private journal and AI memory: owner UUID
  mandatory, owner-scoped foreign keys and indexes. No shared global active user.
- Sharing: off by default, explicit owner/recipient/dataset/object permissions,
  expiry and revocation; server-projected allowlisted outputs. No grants for
  credentials, password hashes, tokens or arbitrary raw records.
- Community: invite-only identities, posts, group memberships, messages,
  explicit audiences. Keep private chat and memory inaccessible to other users.
- Audit: append-only application privileges, actor, action, target, time and outcome;
  no raw secrets. Separate privileged retention and backup policy.

## Market schema contract

- Exchanges, instrument identities, aliases, ISIN and validity periods;
  contracts identified by exchange, underlying, expiry, strike, option type
  and contract identity. Preserve contract lots and expiry history.
- Separate raw provider provenance from canonical validated candles.
  Keep actual dated contracts separate from rolling relative-strike series.
  Use exchange session calendars and timestamp/interval identity.
- Date-range partition candidates: spot/equity/derivatives bars and large event
  tables. Partition keys included in uniqueness constraints. Benchmark before
  selecting partition granularity; no promise of a specific storage size.
- Preserve integer paise or exact decimal precision and quantity/volume integers;
  use timezone-aware timestamps. Validate legacy IST epoch-minute interpretation
  and paise conversions explicitly. Never convert through binary float for money.
- Financial facts, corporate actions and shareholding preserve original reporting
  period, observed time, publication time where known, source and revision.
- Download jobs, retry state, provider health and missing coverage are admin-only.
  Raw broker data and close prices are not automatically entitled for redistribution.
  Only permitted research outputs are exposed by the application.

## Access boundaries

Separate migration owner, application runtime, ingestion and backup roles.
Application roles must not own protected tables or have superuser/BYPASSRLS.
Enable and force RLS for user-scoped tables; use trusted server-established
transaction-local identity and fail closed if missing. Connection-pool reset and
cross-user request tests are mandatory. RLS alone is not authentication; untrusted
clients never receive database credentials or arbitrary SQL access.
Sharing and owner desk oversight require explicit authorization and audited
projections. The owner does not automatically receive private messages or AI memory.
Capital allocation and multi-trader broker-account sharing remain out of scope.
Live order execution stays disabled until isolated account routing, idempotency,
risk checks, reconciliation, recovery and broker permissions are verified.

## Migration sequence and release gates

1. Read-only inventory with database_inventory.py; missing sources are not proof of
   completeness. Row counts are independent snapshots, not a consistent backup.
2. Provision a real isolated PostgreSQL test instance. Apply versioned migrations
   using a dedicated migrator; verify constraints, RLS under non-owner runtime roles,
   rollback/restore procedures, and pooling/concurrency with at least two identities.
3. Stop writers for consistent SQLite backups. Keep encrypted credentials private;
   migrate only verified identity mappings; never print secrets.
4. Stage imports using explicit column/unit mappings and resumable transactions.
   Verify counts, deterministic checksums, samples, timezones, precision, referential
   integrity, duplicates, account attribution and source coverage.
5. Rehearse cutover and rollback. Revoke old sessions, disable legacy unauthenticated
   endpoints and verify real HTTPS. Keep original databases until owner approval.
6. Test PostgreSQL backup and point-in-time recovery on an isolated instance.
   Benchmark ingestion/backtests concurrently with account workloads.

No executable PostgreSQL schema, data copy, credential migration or production
cutover is included in this decision. A live database test is required before
claiming that PostgreSQL migrations or RLS work.
