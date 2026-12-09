# Owner live-first amendment — 2026-12-09

Base a3382e002d50fae56c34257bdeb50ea688d2609c. Existing 181 features retained. All prior progress evidence retained; new obligations pending. Reconcile #234 and stacked #238–#242 before overlapping edits; preserve #232 shared execution contract. A350 reserved unique migration label, chain to actual market HEADS. No real order calls or gate changes.

## Existing attempt contract additions

- A001 `backend/central_archive_sync.py` — GB-01-10: Exact receipt/import validation; never advance paused/mismatched cursor; reconcile #234/#242.
- A002 `backend/database_inventory.py` — GB-01-11: Inventory canonical all-instrument minute storage and durable queue.
- A003 `backend/futures.py` — GB-01-10: Exact current futures contract-minute gap recovery; no expiry proxy.
- A004 `backend/gb_backend/brokers/dhan/dhan_ingest.py` — GB-01-10: Separate current from expired contracts; exact recovery scope and quotas.
- A006 `backend/gb_backend/brokers/groww/groww_builder_feed.py` — GB-01-09: Canonical feed integration independent of UI.
- A008 `backend/gb_backend/database/derivative_plans.py` — GB-01-10: Exact provider/contract identity and closed minute scope.
- A009 `backend/gb_backend/database/derivative_quality.py` — GB-01-10: Sampled vs authoritative OHLCV/OI; no-trade/unknown vs missing.
- A011 `backend/gb_backend/database/derivative_store.py` — GB-01-11: Idempotent exact contract-minute storage with revisions/evidence and canonical selection.
- A013 `backend/gb_backend/database/pg_index_minutes.py` — GB-01-10: Current-session completed minutes, calendar, source evidence and reconciliation.
- A014 `backend/gb_backend/database/pg_market.py` — GB-01-11: Canonical generic minute writer/reader, durable claims and coverage; bounded transaction with A350.
- A023 `backend/gb_backend/legacy/async_tick_writer.py` — GB-01-11: Bounded asynchronous canonical batch writer, receipts, backpressure and failed writes explicit.
- A024 `backend/gb_backend/legacy/tick_journal.py` — GB-01-11: Bounded replay journal; ack only after canonical commit.
- A025 `backend/gb_backend/market_data/chart_sessions.py` — GB-01-09: Reviewed segment/session, no false gap on holidays/halt/no-trade; independent of chart.
- A026 `backend/gb_backend/market_data/dedicated_feed_worker.py` — GB-01-09: Service-owned authorized subscriptions, capacity, generation fencing, stable identity and disconnect evidence.
- A027 `backend/gb_backend/market_data/feed_failover.py` — GB-01-10: Authorized exact compatible source fallback, no arbitrary mixing.
- A028 `backend/gb_backend/market_data/live_tick_cache.py` — GB-01-09: Freshness and sequence evidence; cache not durable or execution authority.
- A029 `backend/gb_backend/market_data/observation_gaps.py` — GB-01-10: Closed-minute gaps after grace, immediate durable enqueue; no-trade/unknown explicit.
- A038 `backend/pg_migrate.py` — GB-01-11: Chain A350 migration on actual market HEADS; preserve old revisions.
- A044 `backend/test_async_tick_writer.py` — GB-01-11: Writer crash/replay, backpressure, failed commit and dedupe tests.
- A045 `backend/test_central_archive_sync.py` — GB-01-10: Exact receipt and paused cursor regressions.
- A046 `backend/test_chart_sessions.py` — GB-01-09: Reviewed session and independent acquisition tests.
- A048 `backend/test_dedicated_feed_worker.py` — GB-01-09: Authorized universe, capacity, restart and queue isolation tests.
- A052 `backend/test_feed_failover.py` — GB-01-10: Authorized exact provider fallback and quota tests.
- A053 `backend/test_gap_recovery.py` — GB-01-10: Open-session gap repair, durable retry, closed-minute cutoff, no-trade/unknown.
- A057 `backend/test_live_tick_cache.py` — GB-01-09: Freshness, generation and duplicates.
- A058 `backend/test_market_data_engine.py` — GB-01-10: End-to-end fixture live observation -> candle -> PG -> detect/recover while open.
- A061 `backend/test_observation_gaps.py` — GB-01-10: No-trade, unknown, open minute vs confirmed gap; exact repair range.
- A062 `backend/test_pg_migrate.py` — GB-01-11: Migration head, roles, repeat apply and rollback.
- A154 `backend/gb_backend/market_data/market_data_engine.py` — GB-01-09: Service-owned acquisition independent of APK/chart/run; one fanout; canonical async persistence and immediate recovery trigger.
- A155 `backend/gb_backend/market_data/observation_candles.py` — GB-01-09: Session-aware 1m OHLCV/OI, sampled/provisional/final distinction, cumulative volume delta/reset, no synthetic bars, out-of-order correction.
- A160 `backend/test_data_center.py` — GB-01-12: Admin coverage/recovery evidence tests.
- A246 `backend/local_start.py` — GB-01-09: Single APK-independent service lifecycle, restart and health.
- A275 `backend/gb_backend/brokers/groww/groww_stream.py` — GB-01-09: Groww exact identity and capability; no inferred volume.
- A276 `backend/gb_backend/brokers/kotak/kotak_index_stream.py` — GB-01-09: Kotak exact identity and capability, missing eligibility.
- A282 `backend/gb_backend/brokers/upstox/upstox.py` — GB-01-10: Upstox current-day API adapter, quota and exact scope.
- A308 `backend/gb_backend/database/market_inspector.py` — GB-01-12: Canonical per-instrument/session coverage and recovery latency.
- A310 `backend/gb_backend/reliability/guardian.py` — GB-16-06: Monitor writer and durable recovery queue; bounded restart, never enable orders.

## Acceptance

- Service-owned acquisition across all entitled/authorized instruments; actual feed capacity measured. Stable identity; sampled/provisional/final distinguish; genuine volume/OI only. No-trade/unknown explicit. No synthetic gaps.
- Fixture disconnect while open -> exact missing completed minute -> durable request immediately -> source validation -> canonical PG commit -> chart/research refresh. Duplicate/restart, partial/empty/rate-limit/failed request, paused/storage, stale generation, revoked entitlement, unknown calendar and no-trade tests. Do not mark recovered until committed evidence. EOD reconcile finalized provider values, not initial repair trigger. No changes to execution safety.
- Test actual p95 writer and enqueue targets separately from provider response time. Actual device, provider entitlement and full universe coverage separately verified. Existing baseline generator is historical; don't reset PROGRESS or renumber attempts.
