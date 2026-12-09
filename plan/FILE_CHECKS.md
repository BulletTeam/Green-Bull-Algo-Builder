# FILE_CHECKS — per-file feature check (generated; do not hand-edit)

A file is DONE only when every check under it is proven. Universal clauses:
- U: every item below proven by a test that FAILS on baseline main and PASSES on the new head
- U: end-to-end path works (UI/API -> logic -> storage -> back), not a stub
- U: missing / stale / failed states are explicit, never silent defaults
- U: no secrets in code/logs; live gates stay closed (fail-closed fixture tests only)
- U: exact-head CI green (pg-runtime-integration, offline-tests, mongo-paper-recovery, android)

## A001 `backend/central_archive_sync.py` — PARTIAL
- GB-01-04: Historical futures price, volume and OI.
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.

## A002 `backend/database_inventory.py` — PARTIAL
- GB-01-11: PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.

## A003 `backend/futures.py` — PARTIAL
- GB-01-04: Historical futures price, volume and OI.

## A004 `backend/gb_backend/brokers/dhan/dhan_ingest.py` — PARTIAL
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-11-05: Dhan account/catalog/feed/portfolio and certified order adapter integration.

## A005 `backend/gb_backend/brokers/dhan/dhan_manifest.py` — PARTIAL
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-11-05: Dhan account/catalog/feed/portfolio and certified order adapter integration.

## A006 `backend/gb_backend/brokers/groww/groww_builder_feed.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.

## A007 `backend/gb_backend/database/derivative_identity.py` — PARTIAL
- GB-01-04: Historical futures price, volume and OI.
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-05-01: Options chain and futures analytics with exact contract identity, expiry, lot, tick and source time.

## A008 `backend/gb_backend/database/derivative_plans.py` — PARTIAL
- GB-01-04: Historical futures price, volume and OI.
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-05-01: Options chain and futures analytics with exact contract identity, expiry, lot, tick and source time.
- GB-05-04: Dynamic OI and OI Timeflow.

## A009 `backend/gb_backend/database/derivative_quality.py` — PARTIAL
- GB-01-04: Historical futures price, volume and OI.
- GB-05-03: Options-derived support/resistance and conditional reversal research.
- GB-05-04: Dynamic OI and OI Timeflow.
- GB-05-07: Historical LTP Replay and calculation-versus-observed accuracy research.

## A010 `backend/gb_backend/database/derivative_reader.py` — PARTIAL
- GB-01-04: Historical futures price, volume and OI.
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-04-08: Options Exposure Map and Put-Call Parity Monitor.
- GB-05-01: Options chain and futures analytics with exact contract identity, expiry, lot, tick and source time.
- GB-05-03: Options-derived support/resistance and conditional reversal research.
- GB-05-04: Dynamic OI and OI Timeflow.
- GB-05-07: Historical LTP Replay and calculation-versus-observed accuracy research.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.

## A011 `backend/gb_backend/database/derivative_store.py` — PARTIAL
- GB-01-04: Historical futures price, volume and OI.
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-05-01: Options chain and futures analytics with exact contract identity, expiry, lot, tick and source time.
- GB-05-04: Dynamic OI and OI Timeflow.

## A012 `backend/gb_backend/database/financial_facts.py` — PARTIAL
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.

## A013 `backend/gb_backend/database/pg_index_minutes.py` — PARTIAL
- GB-01-03: Historical spot/index candles with verified session calendar and gaps.

## A014 `backend/gb_backend/database/pg_market.py` — PARTIAL
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.
- GB-01-08: Corporate actions, earnings, announcements and events.
- GB-02-01: Market overview: indices, breadth, sectors, watchlists and verified market status.
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.

## A015 `backend/gb_backend/database/pg_provision.py` — PARTIAL
- GB-01-11: PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A016 `backend/gb_backend/database/pg_runtime.py` — PARTIAL
- GB-01-11: PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A017 `backend/gb_backend/database/reference_event_plans.py` — PARTIAL
- GB-01-08: Corporate actions, earnings, announcements and events.

## A018 `backend/gb_backend/database/reference_event_reader.py` — PARTIAL
- GB-01-08: Corporate actions, earnings, announcements and events.

## A019 `backend/gb_backend/database/reference_event_schema.py` — PARTIAL
- GB-01-08: Corporate actions, earnings, announcements and events.

## A020 `backend/gb_backend/database/reference_event_store.py` — PARTIAL
- GB-01-08: Corporate actions, earnings, announcements and events.

## A021 `backend/gb_backend/database/reference_plans.py` — PARTIAL
- GB-01-08: Corporate actions, earnings, announcements and events.

## A022 `backend/gb_backend/database/reference_store.py` — PARTIAL
- GB-01-03: Historical spot/index candles with verified session calendar and gaps.
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.
- GB-01-08: Corporate actions, earnings, announcements and events.

## A023 `backend/gb_backend/legacy/async_tick_writer.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.

## A024 `backend/gb_backend/legacy/tick_journal.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.

## A025 `backend/gb_backend/market_data/chart_sessions.py` — PARTIAL
- GB-01-03: Historical spot/index candles with verified session calendar and gaps.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.

## A026 `backend/gb_backend/market_data/dedicated_feed_worker.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.

## A027 `backend/gb_backend/market_data/feed_failover.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.

## A028 `backend/gb_backend/market_data/live_tick_cache.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.

## A029 `backend/gb_backend/market_data/observation_gaps.py` — PARTIAL
- GB-01-03: Historical spot/index candles with verified session calendar and gaps.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.

## A030 `backend/gb_backend/workspace/groww.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.

## A031 `backend/legacy_import.py` — PARTIAL
- GB-01-11: PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.

## A032 `backend/legacy_import_ci.py` — PARTIAL
- GB-01-11: PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.

## A033 `backend/migration_preflight.py` — PARTIAL
- GB-01-11: PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A034 `backend/normalize_data.py` — PARTIAL
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.

## A035 `backend/pg_derivative_ci.py` — PARTIAL
- GB-01-03: Historical spot/index candles with verified session calendar and gaps.
- GB-01-04: Historical futures price, volume and OI.
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.
- GB-01-08: Corporate actions, earnings, announcements and events.
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-04-08: Options Exposure Map and Put-Call Parity Monitor.
- GB-05-01: Options chain and futures analytics with exact contract identity, expiry, lot, tick and source time.
- GB-05-03: Options-derived support/resistance and conditional reversal research.
- GB-05-04: Dynamic OI and OI Timeflow.
- GB-05-07: Historical LTP Replay and calculation-versus-observed accuracy research.
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-06-03: Comparative and synthetic charts, option straddle charts.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.

## A036 `backend/pg_index_minutes_ci.py` — PARTIAL
- GB-01-03: Historical spot/index candles with verified session calendar and gaps.
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A037 `backend/pg_market_ci.py` — PARTIAL
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.
- GB-01-08: Corporate actions, earnings, announcements and events.
- GB-02-01: Market overview: indices, breadth, sectors, watchlists and verified market status.
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.

## A038 `backend/pg_migrate.py` — PARTIAL
- GB-01-11: PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.

## A039 `backend/pg_reference_ci.py` — PARTIAL
- GB-01-03: Historical spot/index candles with verified session calendar and gaps.
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.
- GB-01-08: Corporate actions, earnings, announcements and events.
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.

## A040 `backend/pg_runtime_ci.py` — PARTIAL
- GB-01-03: Historical spot/index candles with verified session calendar and gaps.
- GB-01-04: Historical futures price, volume and OI.
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.
- GB-01-08: Corporate actions, earnings, announcements and events.
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-01-11: PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.
- GB-02-01: Market overview: indices, breadth, sectors, watchlists and verified market status.
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-04-08: Options Exposure Map and Put-Call Parity Monitor.
- GB-05-01: Options chain and futures analytics with exact contract identity, expiry, lot, tick and source time.
- GB-05-03: Options-derived support/resistance and conditional reversal research.
- GB-05-04: Dynamic OI and OI Timeflow.
- GB-05-07: Historical LTP Replay and calculation-versus-observed accuracy research.
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-03: Comparative and synthetic charts, option straddle charts.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-11-02: Owner-authorized independent account selection with per-strategy overrides; no hardcoded pairing or silent fallback.
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.
- GB-11-10: Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-02: Detect both sudden falls and adverse upside spikes relevant to short exposure; distinguish market-wide, sector, instrument and account-specific risks; label data gaps/staleness separately from genuine market events.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-15-04: Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- GB-15-06: Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.
- GB-16-13: Fault-injection and integration acceptance: crashed worker, blocked scheduler, database outage, stale feed, disk pressure, token expiry, broker timeout/unknown order, duplicate event, supervisor death and failed recovery; verify safe actions, bounded retries, no order duplication, permissions and admin delivery.

## A041 `backend/pg_workspace_browser.py` — PARTIAL
- GB-01-08: Corporate actions, earnings, announcements and events.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-11-01: Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.

## A042 `backend/reference_ingest.py` — PARTIAL
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-08: Corporate actions, earnings, announcements and events.

## A043 `backend/shareholding_ingest.py` — PARTIAL
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.

## A044 `backend/test_async_tick_writer.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.

## A045 `backend/test_central_archive_sync.py` — PARTIAL
- GB-01-04: Historical futures price, volume and OI.
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.

## A046 `backend/test_chart_sessions.py` — PARTIAL
- GB-01-03: Historical spot/index candles with verified session calendar and gaps.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

## A047 `backend/test_database_inventory.py` — PARTIAL
- GB-01-11: PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.

## A048 `backend/test_dedicated_feed_worker.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

## A049 `backend/test_derivative_archive.py` — PARTIAL
- GB-01-04: Historical futures price, volume and OI.
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-01-08: Corporate actions, earnings, announcements and events.
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-04-08: Options Exposure Map and Put-Call Parity Monitor.
- GB-05-01: Options chain and futures analytics with exact contract identity, expiry, lot, tick and source time.
- GB-05-03: Options-derived support/resistance and conditional reversal research.
- GB-05-04: Dynamic OI and OI Timeflow.
- GB-05-07: Historical LTP Replay and calculation-versus-observed accuracy research.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-11-05: Dhan account/catalog/feed/portfolio and certified order adapter integration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.

## A050 `backend/test_dhan_ingest.py` — PARTIAL
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-11-05: Dhan account/catalog/feed/portfolio and certified order adapter integration.

## A051 `backend/test_dhan_manifest.py` — PARTIAL
- GB-01-05: Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.
- GB-11-05: Dhan account/catalog/feed/portfolio and certified order adapter integration.

## A052 `backend/test_feed_failover.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

## A053 `backend/test_gap_recovery.py` — PARTIAL
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-08: Corporate actions, earnings, announcements and events.

## A054 `backend/test_groww_callback.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.

## A055 `backend/test_groww_readonly.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.
- GB-11-10: Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.

## A056 `backend/test_kotak_index_stream.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.

## A057 `backend/test_live_tick_cache.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.

## A058 `backend/test_market_data_engine.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.

## A059 `backend/test_migration_preflight.py` — PARTIAL
- GB-01-11: PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A060 `backend/test_normalize_data.py` — PARTIAL
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.

## A061 `backend/test_observation_gaps.py` — PARTIAL
- GB-01-03: Historical spot/index candles with verified session calendar and gaps.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.

## A062 `backend/test_pg_migrate.py` — PARTIAL
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-11: PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.

## A063 `backend/test_reference_coverage.py` — PARTIAL
- GB-01-03: Historical spot/index candles with verified session calendar and gaps.
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.
- GB-01-08: Corporate actions, earnings, announcements and events.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.

## A064 `backend/test_reference_ingest.py` — PARTIAL
- GB-01-06: Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-08: Corporate actions, earnings, announcements and events.

## A065 `backend/test_shareholding_ingest.py` — PARTIAL
- GB-01-07: Fundamentals, valuation ratios and historical shareholding filings.

## A066 `backend/test_strategy_dispatch.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

## A067 `backend/test_tick_journal.py` — PARTIAL
- GB-01-09: Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.

## A068 `backend/dashboard_browser.py` — PARTIAL
- GB-02-01: Market overview: indices, breadth, sectors, watchlists and verified market status.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-07-05: Chart Vision: accept a clean raw candlestick screenshot without user drawings or indicators.
- GB-07-06: Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.
- GB-09-09: Reproducible report/export, input snapshots and coverage limitations.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-13-01: Canonical navigation: Market Home, Instrument Home, Screener, Derivatives Analytics, Workspace, GB AI, Research Library, Strategy Studio, Strategy Vault, Backtest Analytics, Trading Terminal, Portfolio, Profile, Admin Control Centre. Consistent top contextual quick navigation: 4–5 relevant destination shortcuts per page, not a fixed global list; direct Backtest ↔ Builder roundtrip retains draft and result; Chart ↔ Workspace/GB AI retains authorized instrument context; responsive touch/desktop, no hidden or unauthorized destinations, no implicit execution.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.

## A069 `backend/gb_backend/ai/advanced_scan.py` — PARTIAL
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.

## A070 `backend/gb_backend/ai/instrument_research.py` — PARTIAL
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.

## A071 `backend/gb_backend/ai/market_workbench.py` — PARTIAL
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.

## A072 `backend/gb_backend/ai/research_evidence.py` — PARTIAL
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.

## A073 `backend/gb_backend/ai/scan_receipts.py` — PARTIAL
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.

## A074 `backend/gb_backend/ai/workspace_research.py` — PARTIAL
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.

## A075 `backend/gb_backend/strategy/pg_strategy_library.py` — PARTIAL
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.

## A076 `backend/gb_backend/strategy/setup_evidence.py` — PARTIAL
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.

## A077 `backend/gb_backend/strategy/setup_scan.py` — PARTIAL
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.

## A078 `backend/gb_backend/strategy/setup_sources.py` — PARTIAL
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.

## A079 `backend/gb_backend/web/desk/research.py` — PARTIAL
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.

## A080 `backend/gb_backend/web/desk/setup_scan_view.py` — PARTIAL
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.

## A081 `backend/gb_backend/web/desk_instrument_view.py` — PARTIAL
- GB-02-01: Market overview: indices, breadth, sectors, watchlists and verified market status.
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-05-01: Options chain and futures analytics with exact contract identity, expiry, lot, tick and source time.
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-07-03: GB AI Home and contextual access inside Workspace, Instrument Home, chart and strategy analysis.
- GB-13-04: Loading, empty, stale, unauthorized, partial and error states; source and evidence labels.

## A082 `backend/lab_artifacts_browser.py` — PARTIAL
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-03-20: Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-03-29: Premium responsive Workspace design system: consistent existing Green Bull theme, compact financial tables, contextual tool headers/menus, command palette and keyboard shortcuts, mobile tap-to-add and focus mode, accessible contrast/touch targets, skeleton/loading/empty/stale/error states, lightweight meaningful motion and reduced-motion support; chart/table virtualization, lazy mounting, bounded cache, deduplicated subscriptions and disposal of inactive tools. Measure real desktop/mobile frame time, memory and interaction latency; no fabricated performance claims.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-07-03: GB AI Home and contextual access inside Workspace, Instrument Home, chart and strategy analysis.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.

## A083 `backend/lab_market_workbench_browser.py` — PARTIAL
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-03-20: Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-03-29: Premium responsive Workspace design system: consistent existing Green Bull theme, compact financial tables, contextual tool headers/menus, command palette and keyboard shortcuts, mobile tap-to-add and focus mode, accessible contrast/touch targets, skeleton/loading/empty/stale/error states, lightweight meaningful motion and reduced-motion support; chart/table virtualization, lazy mounting, bounded cache, deduplicated subscriptions and disposal of inactive tools. Measure real desktop/mobile frame time, memory and interaction latency; no fabricated performance claims.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-04-08: Options Exposure Map and Put-Call Parity Monitor.
- GB-05-03: Options-derived support/resistance and conditional reversal research.
- GB-05-04: Dynamic OI and OI Timeflow.
- GB-05-07: Historical LTP Replay and calculation-versus-observed accuracy research.
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-03: Comparative and synthetic charts, option straddle charts.
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-07-03: GB AI Home and contextual access inside Workspace, Instrument Home, chart and strategy analysis.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A084 `backend/pg_workspace_ci.py` — PARTIAL
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-11-01: Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.
- GB-11-02: Owner-authorized independent account selection with per-strategy overrides; no hardcoded pairing or silent fallback.
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-02: Detect both sudden falls and adverse upside spikes relevant to short exposure; distinguish market-wide, sector, instrument and account-specific risks; label data gaps/staleness separately from genuine market events.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- GB-15-06: Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.
- GB-16-01: One server-owned independent supervisory service, intended to observe the whole running system 24x7, across app close/logout and trading/non-trading hours; register service heartbeat, liveness/readiness, schedule and dependencies. Detect absent supervisor via independent watchdog and external heartbeat where configured; no promise of uptime when device/network/power is unavailable.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.
- GB-16-09: Never automatically rewrite production source, deploy unreviewed patches, alter security permissions, delete data, reset ledgers or run destructive migrations. Code defects and uncertain repairs produce an admin incident with proposed patch/evidence for reviewed tests and deployment.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.
- GB-16-12: Retain observation and incident state across process restarts; use resource-bounded sampling, retention and independent watchdog; test Termux/Android background, Doze, reboot, power/network loss, and external monitor if needed for genuine continuous observation.
- GB-16-13: Fault-injection and integration acceptance: crashed worker, blocked scheduler, database outage, stale feed, disk pressure, token expiry, broker timeout/unknown order, duplicate event, supervisor death and failed recovery; verify safe actions, bounded retries, no order duplication, permissions and admin delivery.

## A085 `backend/test_advanced_scan.py` — PARTIAL
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.
- GB-07-06: Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.

## A086 `backend/test_alert_evidence.py` — PARTIAL
- GB-02-01: Market overview: indices, breadth, sectors, watchlists and verified market status.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.

## A087 `backend/test_instrument_research.py` — PARTIAL
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.

## A088 `backend/test_market_workbench.py` — PARTIAL
- GB-02-03: Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-04-08: Options Exposure Map and Put-Call Parity Monitor.
- GB-05-03: Options-derived support/resistance and conditional reversal research.
- GB-05-04: Dynamic OI and OI Timeflow.
- GB-05-07: Historical LTP Replay and calculation-versus-observed accuracy research.
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-06-03: Comparative and synthetic charts, option straddle charts.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A089 `backend/test_portfolio_benchmark.py` — PARTIAL
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.

## A090 `backend/test_portfolio_positions.py` — PARTIAL
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-03-20: Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-09-08: Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.
- GB-09-09: Reproducible report/export, input snapshots and coverage limitations.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A091 `backend/test_research_evidence.py` — PARTIAL
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.

## A092 `backend/test_scan_receipts.py` — PARTIAL
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.

## A093 `backend/test_setup_evidence.py` — PARTIAL
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.

## A094 `backend/test_setup_scan.py` — PARTIAL
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.

## A095 `backend/test_setup_sources.py` — PARTIAL
- GB-02-11: Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12: Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.

## A096 `backend/test_workspace_research.py` — PARTIAL
- GB-02-08: Relative Strength Matrix and comparative instrument/sector analysis.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-09-08: Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.
- GB-09-09: Reproducible report/export, input snapshots and coverage limitations.

## A097 `builder/src_py/84a_mdata_core.py` — PARTIAL
- GB-02-01: Market overview: indices, breadth, sectors, watchlists and verified market status.

## A098 `builder/src_py/84c_mkt_api.py` — PARTIAL
- GB-02-01: Market overview: indices, breadth, sectors, watchlists and verified market status.

## A099 `builder/src_py/84d_alerts_engine.py` — PARTIAL
- GB-02-13: Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.

## A100 `builder/ui/js/85_home.js` — PARTIAL
- GB-02-01: Market overview: indices, breadth, sectors, watchlists and verified market status.

## A101 `backend/gb_backend/ai/research_replay.py` — NOT_STARTED
- CREATE: shared historical clock and checkpoint snapshot logic
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.

## A102 `backend/gb_backend/ai/research_scenarios.py` — NOT_STARTED
- CREATE: pure scenario branch/what-if engine (equity, options, portfolio)
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.

## A103 `backend/test_research_replay.py` — NOT_STARTED
- CREATE: replay clock and checkpoint tests
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.

## A104 `backend/test_research_scenarios.py` — NOT_STARTED
- CREATE: scenario determinism and no-mutation tests
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.

## A105 `backend/test_workspace_acceptance.py` — NOT_STARTED
- CREATE: end-to-end stock, options and portfolio project acceptance
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.

## A106 `backend/gb_backend/ai/derivative_research.py` — PARTIAL
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-04-08: Options Exposure Map and Put-Call Parity Monitor.
- GB-05-03: Options-derived support/resistance and conditional reversal research.
- GB-05-04: Dynamic OI and OI Timeflow.
- GB-05-07: Historical LTP Replay and calculation-versus-observed accuracy research.
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-06-03: Comparative and synthetic charts, option straddle charts.

## A107 `backend/gb_backend/ai/gb_ai.py` — PARTIAL
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-07-01: One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.
- GB-07-09: LLM/Hey GB interface with owner context and no unauthorized execution or data disclosure.

## A108 `backend/gb_backend/ai/gb_ai_answer_contract.py` — PARTIAL
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-07-07: Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.
- GB-07-09: LLM/Hey GB interface with owner context and no unauthorized execution or data disclosure.

## A109 `backend/gb_backend/ai/gb_ai_validation.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-07-07: Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.
- GB-09-08: Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.

## A110 `backend/gb_backend/ai/gb_ai_walkforward.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-09-08: Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.

## A111 `backend/gb_backend/ai/lab_analytics.py` — PARTIAL
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-04-08: Options Exposure Map and Put-Call Parity Monitor.
- GB-06-03: Comparative and synthetic charts, option straddle charts.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.

## A112 `backend/gb_backend/ai/lab_layout.py` — PARTIAL
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-03-20: Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.

## A113 `backend/gb_backend/ai/portfolio_benchmark.py` — PARTIAL
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.

## A114 `backend/gb_backend/ai/portfolio_book.py` — PARTIAL
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.

## A115 `backend/gb_backend/ai/portfolio_positions.py` — PARTIAL
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A116 `backend/gb_backend/ai/prepared_math.py` — PARTIAL
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-29: Premium responsive Workspace design system: consistent existing Green Bull theme, compact financial tables, contextual tool headers/menus, command palette and keyboard shortcuts, mobile tap-to-add and focus mode, accessible contrast/touch targets, skeleton/loading/empty/stale/error states, lightweight meaningful motion and reduced-motion support; chart/table virtualization, lazy mounting, bounded cache, deduplicated subscriptions and disposal of inactive tools. Measure real desktop/mobile frame time, memory and interaction latency; no fabricated performance claims.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.

## A117 `backend/gb_backend/ai/research_artifacts.py` — PARTIAL
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.

## A118 `backend/gb_backend/ai/research_engine_views.py` — PARTIAL
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.

## A119 `backend/gb_backend/ai/research_monitor.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.

## A120 `backend/gb_backend/ai/research_sheet.py` — PARTIAL
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.

## A121 `backend/gb_backend/ai/research_workbook.py` — PARTIAL
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.

## A122 `backend/gb_backend/database/pg_identity.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.

## A123 `backend/gb_backend/web/desk/client.py` — PARTIAL
- GB-03-20: Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-29: Premium responsive Workspace design system: consistent existing Green Bull theme, compact financial tables, contextual tool headers/menus, command palette and keyboard shortcuts, mobile tap-to-add and focus mode, accessible contrast/touch targets, skeleton/loading/empty/stale/error states, lightweight meaningful motion and reduced-motion support; chart/table virtualization, lazy mounting, bounded cache, deduplicated subscriptions and disposal of inactive tools. Measure real desktop/mobile frame time, memory and interaction latency; no fabricated performance claims.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-13-01: Canonical navigation: Market Home, Instrument Home, Screener, Derivatives Analytics, Workspace, GB AI, Research Library, Strategy Studio, Strategy Vault, Backtest Analytics, Trading Terminal, Portfolio, Profile, Admin Control Centre. Consistent top contextual quick navigation: 4–5 relevant destination shortcuts per page, not a fixed global list; direct Backtest ↔ Builder roundtrip retains draft and result; Chart ↔ Workspace/GB AI retains authorized instrument context; responsive touch/desktop, no hidden or unauthorized destinations, no implicit execution.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-13-03: Institutional dark/emerald visual system, responsive mobile/desktop, purposeful animation, accessible charts and states.
- GB-13-04: Loading, empty, stale, unauthorized, partial and error states; source and evidence labels.
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.

## A124 `backend/gb_backend/web/desk/lab_artifacts.py` — PARTIAL
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-20: Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.

## A125 `backend/gb_backend/web/desk/lab_dock.py` — PARTIAL
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-03-20: Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-03-29: Premium responsive Workspace design system: consistent existing Green Bull theme, compact financial tables, contextual tool headers/menus, command palette and keyboard shortcuts, mobile tap-to-add and focus mode, accessible contrast/touch targets, skeleton/loading/empty/stale/error states, lightweight meaningful motion and reduced-motion support; chart/table virtualization, lazy mounting, bounded cache, deduplicated subscriptions and disposal of inactive tools. Measure real desktop/mobile frame time, memory and interaction latency; no fabricated performance claims.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-07-03: GB AI Home and contextual access inside Workspace, Instrument Home, chart and strategy analysis.

## A126 `backend/gb_backend/web/desk/lab_engine_views.py` — PARTIAL
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.

## A127 `backend/gb_backend/web/desk/lab_market_workbench.py` — PARTIAL
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-04-08: Options Exposure Map and Put-Call Parity Monitor.
- GB-05-07: Historical LTP Replay and calculation-versus-observed accuracy research.
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.

## A128 `backend/gb_backend/web/desk/lab_tools.py` — PARTIAL
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-29: Premium responsive Workspace design system: consistent existing Green Bull theme, compact financial tables, contextual tool headers/menus, command palette and keyboard shortcuts, mobile tap-to-add and focus mode, accessible contrast/touch targets, skeleton/loading/empty/stale/error states, lightweight meaningful motion and reduced-motion support; chart/table virtualization, lazy mounting, bounded cache, deduplicated subscriptions and disposal of inactive tools. Measure real desktop/mobile frame time, memory and interaction latency; no fabricated performance claims.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-04-08: Options Exposure Map and Put-Call Parity Monitor.
- GB-05-03: Options-derived support/resistance and conditional reversal research.

## A129 `backend/gb_backend/web/desk/portfolio_book_view.py` — PARTIAL
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.

## A130 `backend/gb_backend/web/desk/styles.py` — PARTIAL
- GB-03-20: Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-29: Premium responsive Workspace design system: consistent existing Green Bull theme, compact financial tables, contextual tool headers/menus, command palette and keyboard shortcuts, mobile tap-to-add and focus mode, accessible contrast/touch targets, skeleton/loading/empty/stale/error states, lightweight meaningful motion and reduced-motion support; chart/table virtualization, lazy mounting, bounded cache, deduplicated subscriptions and disposal of inactive tools. Measure real desktop/mobile frame time, memory and interaction latency; no fabricated performance claims.
- GB-13-03: Institutional dark/emerald visual system, responsive mobile/desktop, purposeful animation, accessible charts and states.
- GB-13-04: Loading, empty, stale, unauthorized, partial and error states; source and evidence labels.

## A131 `backend/gb_backend/web/desk_chart_view.py` — PARTIAL
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-03: Comparative and synthetic charts, option straddle charts.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.

## A132 `backend/gb_backend/web/desk_gb_ai.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-07-01: One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.
- GB-07-03: GB AI Home and contextual access inside Workspace, Instrument Home, chart and strategy analysis.
- GB-07-05: Chart Vision: accept a clean raw candlestick screenshot without user drawings or indicators.
- GB-07-06: Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.
- GB-07-07: Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-07-09: LLM/Hey GB interface with owner context and no unauthorized execution or data disclosure.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.

## A133 `backend/gb_backend/web/desk_identity_api.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.

## A134 `backend/legacy_history_ci.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.

## A135 `backend/pg_identity_ci.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.

## A136 `backend/test_desk_auth.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-04: Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.

## A137 `backend/test_gb_ai.py` — PARTIAL
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-07-01: One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.
- GB-07-09: LLM/Hey GB interface with owner context and no unauthorized execution or data disclosure.

## A138 `backend/test_gb_ai_bootstrap.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-07-01: One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.
- GB-09-08: Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.

## A139 `backend/test_gb_ai_validation.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-07-07: Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.
- GB-09-08: Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.

## A140 `backend/test_gb_ai_walkforward.py` — PARTIAL
- GB-03-11: Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-09-08: Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.
- GB-12-06: Full Blind Market Research admin controls and research evidence audit.

## A141 `backend/test_lab_analytics_sheet.py` — PARTIAL
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-04-08: Options Exposure Map and Put-Call Parity Monitor.
- GB-06-03: Comparative and synthetic charts, option straddle charts.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-07-04: Connect research engines and mathematical tools; show methods, sources and limitations.
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A142 `backend/test_lab_layout.py` — PARTIAL
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-03-20: Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.

## A143 `backend/test_portfolio_book.py` — PARTIAL
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-03-20: Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.

## A144 `backend/test_prepared_math.py` — PARTIAL
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-29: Premium responsive Workspace design system: consistent existing Green Bull theme, compact financial tables, contextual tool headers/menus, command palette and keyboard shortcuts, mobile tap-to-add and focus mode, accessible contrast/touch targets, skeleton/loading/empty/stale/error states, lightweight meaningful motion and reduced-motion support; chart/table virtualization, lazy mounting, bounded cache, deduplicated subscriptions and disposal of inactive tools. Measure real desktop/mobile frame time, memory and interaction latency; no fabricated performance claims.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.

## A145 `backend/test_research_artifacts.py` — PARTIAL
- GB-03-16: Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-17: Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- GB-03-18: User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-19: Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-03-20: Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-21: Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-22: Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-03-23: Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-03-26: Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-03-27: GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-03-28: Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.

## A146 `backend/test_research_workbook.py` — PARTIAL
- GB-03-24: Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25: Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-03-30: End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.

## A147 `backend/gb_backend/web/desk/derivative_archive_view.py` — PARTIAL
- GB-05-04: Dynamic OI and OI Timeflow.

## A148 `backend/test_payoff_workspace_ui.js` — PARTIAL
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.

## A149 `builder/ui/js/50_sell_lab.js` — PARTIAL
- GB-05-09: Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.

## A150 `backend/gb_backend/market_data/synthetic_series.py` — NOT_STARTED
- CREATE: deterministic ratio/spread/straddle/synthetic series from aligned leg bars
- GB-06-03: Comparative and synthetic charts, option straddle charts.

## A151 `backend/test_chart_engine_ui.js` — NOT_STARTED
- CREATE: node test of shared engine layers, indicator math, anchor remap
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.

## A152 `backend/test_synthetic_series.py` — NOT_STARTED
- CREATE: alignment, gap and no-fill tests
- GB-06-03: Comparative and synthetic charts, option straddle charts.

## A153 `builder/ui/js/33_chart_engine.js` — NOT_STARTED
- CREATE: single shared chart engine (instance, layers, indicator math, renderer)
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.

## A154 `backend/gb_backend/market_data/market_data_engine.py` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.

## A155 `backend/gb_backend/market_data/observation_candles.py` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.

## A156 `backend/gb_backend/workspace/charts.py` — PARTIAL
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.

## A157 `backend/gb_backend/workspace/trading.py` — PARTIAL
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-11-02: Owner-authorized independent account selection with per-strategy overrides; no hardcoded pairing or silent fallback.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-15-02: Detect both sudden falls and adverse upside spikes relevant to short exposure; distinguish market-wide, sector, instrument and account-specific risks; label data gaps/staleness separately from genuine market events.

## A158 `backend/payoff_browser.py` — PARTIAL
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.

## A159 `backend/test_broker_profile.py` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-11-10: Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

## A160 `backend/test_data_center.py` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

## A161 `backend/test_db_first.py` — PARTIAL
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.

## A162 `backend/test_live_reconciliation.py` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-15-04: Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.

## A163 `backend/test_observation_feed.py` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.

## A164 `backend/test_priority_order_worker.py` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-11-10: Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-15-02: Detect both sudden falls and adverse upside spikes relevant to short exposure; distinguish market-wide, sector, instrument and account-specific risks; label data gaps/staleness separately from genuine market events.
- GB-15-04: Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- GB-15-06: Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.

## A165 `backend/test_private_builder.py` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

## A166 `backend/test_run_basket_valuation.py` — PARTIAL
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.

## A167 `builder/src_py/20_indicators.py` — PARTIAL
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-07-06: Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.

## A168 `builder/src_py/90z_db_first.py` — PARTIAL
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.

## A169 `builder/src_py/97_livechart.py` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.

## A170 `builder/src_py/98b_live_feed.py` — PARTIAL
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.

## A171 `builder/tests/test_feed_diagnostic.py` — PARTIAL
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.

## A172 `builder/tests/test_groww_paper_runtime.py` — PARTIAL
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A173 `builder/tests/test_initial_live_entry_review.py` — PARTIAL
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.

## A174 `builder/tests/test_master_key.py` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

## A175 `builder/tests/test_paper_owner.py` — PARTIAL
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A176 `builder/tests/test_replay_restart.py` — PARTIAL
- GB-06-09: Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A177 `builder/ui/css/96_art.css` — PARTIAL
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-13-03: Institutional dark/emerald visual system, responsive mobile/desktop, purposeful animation, accessible charts and states.

## A178 `builder/ui/js/34_tradechart.js` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-05: Market replay, backtest trade visualization and historical data loading.
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.

## A179 `builder/ui/js/56_mchart.js` — PARTIAL
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-03: Comparative and synthetic charts, option straddle charts.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.

## A180 `builder/ui/js/65_ai_inline.js` — PARTIAL
- GB-06-07: Market X-Ray and GB AI analysis overlays.
- GB-07-03: GB AI Home and contextual access inside Workspace, Instrument Home, chart and strategy analysis.
- GB-07-05: Chart Vision: accept a clean raw candlestick screenshot without user drawings or indicators.

## A181 `builder/ui/js/72_paper_page.js` — PARTIAL
- GB-06-06: Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.

## A182 `builder/ui/js/80_livechart.js` — PARTIAL
- GB-06-01: One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02: Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-04: Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-08: Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-10: Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11: Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12: Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13: Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

## A183 `backend/gb_backend/ai/gb_ai_memory.py` — NOT_STARTED
- CREATE: owner-isolated memory/chat store, privacy and delete
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.

## A184 `backend/pg_migrations/core/versions/077_gb_ai_memory.py` — NOT_STARTED
- CREATE: owner-scoped chat/memory/context tables with RLS
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.

## A185 `backend/test_gb_ai_memory.py` — NOT_STARTED
- CREATE: isolation and privacy tests
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.

## A186 `backend/gb_backend/ai/gb_ai_bootstrap.py` — PARTIAL
- GB-07-01: One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.

## A187 `backend/gb_backend/ai/gb_ai_journal.py` — PARTIAL
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.

## A188 `backend/gb_backend/ai/gb_ai_quant.py` — PARTIAL
- GB-07-06: Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.
- GB-07-07: Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.

## A189 `backend/gb_backend/ai/gb_ai_regime.py` — PARTIAL
- GB-07-07: Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.
- GB-09-08: Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.

## A190 `backend/gb_backend/ai/gb_ai_structure.py` — PARTIAL
- GB-07-06: Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.

## A191 `backend/test_gb_ai_journal.py` — PARTIAL
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.

## A192 `backend/test_gb_ai_quant.py` — PARTIAL
- GB-07-06: Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.
- GB-07-07: Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.

## A193 `backend/test_gb_ai_regime.py` — PARTIAL
- GB-07-07: Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-09-08: Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.
- GB-09-09: Reproducible report/export, input snapshots and coverage limitations.

## A194 `backend/test_gb_ai_structure.py` — PARTIAL
- GB-07-06: Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.

## A195 `builder/src_py/90a_ai_exec_plan.py` — PARTIAL
- GB-07-07: Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.

## A196 `builder/src_py/90d_ai_advisor.py` — PARTIAL
- GB-07-01: One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.

## A197 `builder/src_py/90h_ai_core.py` — PARTIAL
- GB-07-01: One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.
- GB-07-05: Chart Vision: accept a clean raw candlestick screenshot without user drawings or indicators.
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-07-09: LLM/Hey GB interface with owner context and no unauthorized execution or data disclosure.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

## A198 `builder/src_py/97a_store_core.py` — PARTIAL
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.

## A199 `builder/tests/test_auth_foundation.py` — PARTIAL
- GB-07-08: User-scoped memory, chat history, research context, explicit privacy and isolation.

## A200 `builder/ui/js/60_ai.js` — PARTIAL
- GB-07-01: One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.
- GB-07-03: GB AI Home and contextual access inside Workspace, Instrument Home, chart and strategy analysis.
- GB-07-09: LLM/Hey GB interface with owner context and no unauthorized execution or data disclosure.

## A201 `builder/ui/js/61_ai_v4.js` — PARTIAL
- GB-07-01: One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.
- GB-07-09: LLM/Hey GB interface with owner context and no unauthorized execution or data disclosure.

## A202 `builder/ui/js/64_screenai.js` — PARTIAL
- GB-07-05: Chart Vision: accept a clean raw candlestick screenshot without user drawings or indicators.
- GB-07-06: Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.

## A203 `backend/gb_backend/execution/basket_close_coordination.py` — PARTIAL
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A204 `backend/gb_backend/execution/strategy_model_orders.py` — PARTIAL
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A205 `backend/test_basket_close_coordination.py` — PARTIAL
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.

## A206 `backend/test_strategy_model_orders.py` — PARTIAL
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.

## A207 `builder/src_py/30_conditions.py` — PARTIAL
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.

## A208 `builder/src_py/40_settings.py` — PARTIAL
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.

## A209 `builder/src_py/60_engine.py` — PARTIAL
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.

## A210 `builder/src_py/70_selling.py` — PARTIAL
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A211 `builder/src_py/98c_paper_run.py` — PARTIAL
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A212 `builder/tests/test_case_entry_window.py` — PARTIAL
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A213 `builder/tests/test_confirmed_basket_review.py` — PARTIAL
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.

## A214 `builder/tests/test_confirmed_target_replay.py` — PARTIAL
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.

## A215 `builder/tests/test_payoff_workspace.py` — PARTIAL
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A216 `builder/ui/js/10_build.js` — PARTIAL
- GB-08-01: Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02: Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03: ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04: Current/next/selected expiry and cross-expiry legs.
- GB-08-05: Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06: Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07: Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08: Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.

## A217 `backend/gb_backend/execution/transaction_cost.py` — PARTIAL
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.

## A218 `backend/test_paper_cost_wiring.py` — PARTIAL
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.

## A219 `backend/test_paper_integrity.py` — PARTIAL
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.

## A220 `backend/test_transaction_cost.py` — PARTIAL
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.

## A221 `builder/src_py/10_data.py` — PARTIAL
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.

## A222 `builder/src_py/50_stats.py` — PARTIAL
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-09-08: Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.
- GB-09-09: Reproducible report/export, input snapshots and coverage limitations.

## A223 `builder/src_py/84e1_txn_cost.py` — PARTIAL
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.

## A224 `builder/src_py/98d_jobs_server.py` — PARTIAL
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-09: Reproducible report/export, input snapshots and coverage limitations.

## A225 `builder/tests/test_option_liquidity.py` — PARTIAL
- GB-09-01: Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.

## A226 `builder/ui/js/30_results.js` — PARTIAL
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-07: Historical trade replay and existing Advanced Chart markers.
- GB-09-09: Reproducible report/export, input snapshots and coverage limitations.

## A227 `builder/ui/js/31_results_tabs.js` — PARTIAL
- GB-09-09: Reproducible report/export, input snapshots and coverage limitations.

## A228 `builder/ui/js/32_analytics.js` — PARTIAL
- GB-09-02: Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03: Slippage, fees, transaction costs and stress scenarios.
- GB-09-08: Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.

## A229 `backend/test_strategy_parity.py` — NOT_STARTED
- CREATE: identical-fixture parity of backtest/paper/live evaluator, risk, basket lifecycle
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

## A230 `backend/deploy_check.py` — PARTIAL
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-13-07: Physical Android/Termux test, authorized data/broker market-hour validation, signed final APK and release provenance.
- GB-16-09: Never automatically rewrite production source, deploy unreviewed patches, alter security permissions, delete data, reset ledgers or run destructive migrations. Code defects and uncertain repairs produce an admin incident with proposed patch/evidence for reviewed tests and deployment.

## A231 `backend/gb_backend/brokers/common/native_execution.py` — PARTIAL
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-11-05: Dhan account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-06: Upstox account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-10: Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.

## A232 `backend/gb_backend/brokers/common/routing_preferences.py` — PARTIAL
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-11-02: Owner-authorized independent account selection with per-strategy overrides; no hardcoded pairing or silent fallback.

## A233 `backend/gb_backend/execution/confirmed_run_review.py` — PARTIAL
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.

## A234 `backend/gb_backend/execution/execution_safety.py` — PARTIAL
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-11-10: Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.
- GB-15-02: Detect both sudden falls and adverse upside spikes relevant to short exposure; distinguish market-wide, sector, instrument and account-specific risks; label data gaps/staleness separately from genuine market events.
- GB-15-04: Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- GB-15-06: Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.

## A235 `backend/gb_backend/execution/live_dispatch.py` — PARTIAL
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-15-04: Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.

## A236 `backend/gb_backend/execution/live_reconciliation.py` — PARTIAL
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.

## A237 `backend/gb_backend/execution/order_intents.py` — PARTIAL
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.

## A238 `backend/gb_backend/execution/pg_order_lifecycle.py` — PARTIAL
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.

## A239 `backend/gb_backend/execution/priority_order_worker.py` — PARTIAL
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.

## A240 `backend/gb_backend/legacy/strategy_recovery.py` — PARTIAL
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.

## A241 `backend/gb_backend/reliability/stress.py` — PARTIAL
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-02: Detect both sudden falls and adverse upside spikes relevant to short exposure; distinguish market-wide, sector, instrument and account-specific risks; label data gaps/staleness separately from genuine market events.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-15-04: Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- GB-15-06: Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.
- GB-16-13: Fault-injection and integration acceptance: crashed worker, blocked scheduler, database outage, stale feed, disk pressure, token expiry, broker timeout/unknown order, duplicate event, supervisor death and failed recovery; verify safe actions, bounded retries, no order duplication, permissions and admin delivery.

## A242 `backend/gb_backend/strategy/pg_paper_checkpoints.py` — PARTIAL
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.

## A243 `backend/gb_backend/strategy/pg_paper_start.py` — PARTIAL
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.

## A244 `backend/gb_backend/strategy/strategy_dispatch.py` — PARTIAL
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.

## A245 `backend/gb_backend/workspace/run_diagnostics.py` — PARTIAL
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.
- GB-10-10: Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.

## A246 `backend/local_start.py` — PARTIAL
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.
- GB-16-01: One server-owned independent supervisory service, intended to observe the whole running system 24x7, across app close/logout and trading/non-trading hours; register service heartbeat, liveness/readiness, schedule and dependencies. Detect absent supervisor via independent watchdog and external heartbeat where configured; no promise of uptime when device/network/power is unavailable.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- GB-16-12: Retain observation and incident state across process restarts; use resource-bounded sampling, retention and independent watchdog; test Termux/Android background, Doze, reboot, power/network loss, and external monitor if needed for genuine continuous observation.

## A247 `backend/test_backend_package_layout.py` — PARTIAL
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A248 `backend/test_confirmed_run_review.py` — PARTIAL
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.

## A249 `backend/test_deploy_check.py` — PARTIAL
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-13-07: Physical Android/Termux test, authorized data/broker market-hour validation, signed final APK and release provenance.
- GB-16-09: Never automatically rewrite production source, deploy unreviewed patches, alter security permissions, delete data, reset ledgers or run destructive migrations. Code defects and uncertain repairs produce an admin incident with proposed patch/evidence for reviewed tests and deployment.
- GB-16-13: Fault-injection and integration acceptance: crashed worker, blocked scheduler, database outage, stale feed, disk pressure, token expiry, broker timeout/unknown order, duplicate event, supervisor death and failed recovery; verify safe actions, bounded retries, no order duplication, permissions and admin delivery.

## A250 `backend/test_execution_safety.py` — PARTIAL
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-11-10: Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.
- GB-15-02: Detect both sudden falls and adverse upside spikes relevant to short exposure; distinguish market-wide, sector, instrument and account-specific risks; label data gaps/staleness separately from genuine market events.
- GB-15-04: Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- GB-15-06: Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.

## A251 `backend/test_guardian_stress.py` — PARTIAL
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-15-01: Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-02: Detect both sudden falls and adverse upside spikes relevant to short exposure; distinguish market-wide, sector, instrument and account-specific risks; label data gaps/staleness separately from genuine market events.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-15-04: Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- GB-15-06: Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.
- GB-16-01: One server-owned independent supervisory service, intended to observe the whole running system 24x7, across app close/logout and trading/non-trading hours; register service heartbeat, liveness/readiness, schedule and dependencies. Detect absent supervisor via independent watchdog and external heartbeat where configured; no promise of uptime when device/network/power is unavailable.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.
- GB-16-09: Never automatically rewrite production source, deploy unreviewed patches, alter security permissions, delete data, reset ledgers or run destructive migrations. Code defects and uncertain repairs produce an admin incident with proposed patch/evidence for reviewed tests and deployment.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.
- GB-16-12: Retain observation and incident state across process restarts; use resource-bounded sampling, retention and independent watchdog; test Termux/Android background, Doze, reboot, power/network loss, and external monitor if needed for genuine continuous observation.
- GB-16-13: Fault-injection and integration acceptance: crashed worker, blocked scheduler, database outage, stale feed, disk pressure, token expiry, broker timeout/unknown order, duplicate event, supervisor death and failed recovery; verify safe actions, bounded retries, no order duplication, permissions and admin delivery.

## A252 `backend/test_local_start.py` — PARTIAL
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.
- GB-16-01: One server-owned independent supervisory service, intended to observe the whole running system 24x7, across app close/logout and trading/non-trading hours; register service heartbeat, liveness/readiness, schedule and dependencies. Detect absent supervisor via independent watchdog and external heartbeat where configured; no promise of uptime when device/network/power is unavailable.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- GB-16-12: Retain observation and incident state across process restarts; use resource-bounded sampling, retention and independent watchdog; test Termux/Android background, Doze, reboot, power/network loss, and external monitor if needed for genuine continuous observation.

## A253 `backend/test_native_execution.py` — PARTIAL
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-10-11: Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-11-05: Dhan account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-06: Upstox account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.
- GB-11-10: Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.
- GB-15-04: Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.
- GB-15-05: Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.

## A254 `backend/test_order_intents.py` — PARTIAL
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-08: Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.

## A255 `backend/test_pg_paper_checkpoint_chart.py` — PARTIAL
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.

## A256 `backend/test_routing_preferences.py` — PARTIAL
- GB-10-03: Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-11-02: Owner-authorized independent account selection with per-strategy overrides; no hardcoded pairing or silent fallback.

## A257 `backend/test_strategy_recovery.py` — PARTIAL
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.

## A258 `builder/src_py/98a_paper_core.py` — PARTIAL
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.

## A259 `builder/src_py/98aa_replay_recovery.py` — PARTIAL
- GB-10-04: Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.

## A260 `builder/tests/test_confirmed_condition_review.py` — PARTIAL
- GB-10-02: One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-05: Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-06: Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-07: Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-10-09: Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.

## A261 `backend/gb_backend/brokers/dhan/dhan_account.py` — NOT_STARTED
- CREATE: Dhan account/portfolio/order adapter
- GB-11-05: Dhan account/catalog/feed/portfolio and certified order adapter integration.

## A262 `backend/gb_backend/security/totp.py` — NOT_STARTED
- CREATE: broker-rule-compliant built-in TOTP generator
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.

## A263 `backend/pg_migrations/core/versions/067_broker_slots.py` — NOT_STARTED
- CREATE: six-slot broker registry (two reserved)
- GB-11-01: Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.

## A264 `backend/test_dhan_account.py` — NOT_STARTED
- CREATE: Dhan adapter fixture tests, fail-closed gates
- GB-11-05: Dhan account/catalog/feed/portfolio and certified order adapter integration.

## A265 `backend/test_totp.py` — NOT_STARTED
- CREATE: RFC 6238 vectors and no-secret-logging
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.

## A266 `backend/broker_profile_probe.py` — PARTIAL
- GB-11-10: Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.

## A267 `backend/gb_backend/brokers/common/broker_router.py` — PARTIAL
- GB-11-02: Owner-authorized independent account selection with per-strategy overrides; no hardcoded pairing or silent fallback.
- GB-11-04: Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.

## A268 `backend/gb_backend/brokers/common/broker_session_policy.py` — PARTIAL
- GB-11-04: Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.

## A269 `backend/gb_backend/brokers/groww/groww_auth.py` — PARTIAL
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.
- GB-11-04: Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.

## A270 `backend/gb_backend/brokers/groww/groww_instruments.py` — PARTIAL
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.

## A271 `backend/gb_backend/brokers/groww/groww_quotes.py` — PARTIAL
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.

## A272 `backend/gb_backend/brokers/groww/groww_readonly.py` — PARTIAL
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A273 `backend/gb_backend/brokers/groww/groww_sdk_probe.py` — PARTIAL
- GB-11-10: Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.

## A274 `backend/gb_backend/brokers/groww/groww_session_cache.py` — PARTIAL
- GB-11-04: Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.

## A275 `backend/gb_backend/brokers/groww/groww_stream.py` — PARTIAL
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.

## A276 `backend/gb_backend/brokers/kotak/kotak_index_stream.py` — PARTIAL
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.

## A277 `backend/gb_backend/brokers/kotak/kotak_instruments.py` — PARTIAL
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.

## A278 `backend/gb_backend/brokers/kotak/kotak_portfolio_report.py` — PARTIAL
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A279 `backend/gb_backend/brokers/kotak/kotak_readonly.py` — PARTIAL
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A280 `backend/gb_backend/brokers/kotak/kotak_reconcile.py` — PARTIAL
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.

## A281 `backend/gb_backend/brokers/kotak/kotak_sessions.py` — PARTIAL
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.
- GB-11-04: Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.

## A282 `backend/gb_backend/brokers/upstox/upstox.py` — PARTIAL
- GB-11-06: Upstox account/catalog/feed/portfolio and certified order adapter integration.

## A283 `backend/gb_backend/security/broker_vault.py` — PARTIAL
- GB-11-01: Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.

## A284 `backend/gb_backend/security/credential_vault.py` — PARTIAL
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A285 `backend/gb_backend/workspace/accounts.py` — PARTIAL
- GB-11-01: Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.
- GB-11-02: Owner-authorized independent account selection with per-strategy overrides; no hardcoded pairing or silent fallback.
- GB-11-05: Dhan account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-06: Upstox account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A286 `backend/gb_backend/workspace/portfolio.py` — PARTIAL
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A287 `backend/test_broker_session_policy.py` — PARTIAL
- GB-11-04: Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.

## A288 `backend/test_broker_settings_ui.js` — PARTIAL
- GB-11-01: Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.
- GB-13-04: Loading, empty, stale, unauthorized, partial and error states; source and evidence labels.

## A289 `backend/test_credential_vault.py` — PARTIAL
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A290 `backend/test_groww_auth.py` — PARTIAL
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.
- GB-11-04: Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A291 `backend/test_groww_market.py` — PARTIAL
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-08: Groww account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A292 `backend/test_groww_sdk_probe.py` — PARTIAL
- GB-11-10: Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.

## A293 `backend/test_groww_session_cache.py` — PARTIAL
- GB-11-04: Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.

## A294 `backend/test_kotak_instruments.py` — PARTIAL
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A295 `backend/test_kotak_portfolio_report.py` — PARTIAL
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A296 `backend/test_kotak_quotes.py` — PARTIAL
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A297 `backend/test_kotak_readonly.py` — PARTIAL
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A298 `backend/test_kotak_reconcile.py` — PARTIAL
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09: Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

## A299 `backend/test_kotak_sessions.py` — PARTIAL
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.
- GB-11-04: Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.
- GB-11-07: Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A300 `backend/test_multi_provider.py` — PARTIAL
- GB-11-02: Owner-authorized independent account selection with per-strategy overrides; no hardcoded pairing or silent fallback.
- GB-11-04: Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.

## A301 `builder/src_py/96_vault.py` — PARTIAL
- GB-11-03: Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.

## A302 `builder/ui/js/88_profile.js` — PARTIAL
- GB-11-01: Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.

## A303 `builder/ui/js/88a_broker_fields.js` — PARTIAL
- GB-11-01: Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.

## A304 `builder/ui/js/91a_broker_data_settings.js` — PARTIAL
- GB-11-01: Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.

## A305 `backend/pg_migrations/core/versions/068_profile_shares.py` — NOT_STARTED
- CREATE: profile share toggle, recipient and category grants with revoke
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.

## A306 `backend/test_profile_sharing.py` — NOT_STARTED
- CREATE: grant, revoke, isolation tests
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.

## A307 `backend/test_restore_rehearsal.py` — NOT_STARTED
- CREATE: backup/restore rehearsal and TLS/secret-scan acceptance
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A308 `backend/gb_backend/database/market_inspector.py` — PARTIAL
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.

## A309 `backend/gb_backend/database/pg_backup.py` — PARTIAL
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A310 `backend/gb_backend/reliability/guardian.py` — PARTIAL
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-15-06: Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.
- GB-16-01: One server-owned independent supervisory service, intended to observe the whole running system 24x7, across app close/logout and trading/non-trading hours; register service heartbeat, liveness/readiness, schedule and dependencies. Detect absent supervisor via independent watchdog and external heartbeat where configured; no promise of uptime when device/network/power is unavailable.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.
- GB-16-08: Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.
- GB-16-09: Never automatically rewrite production source, deploy unreviewed patches, alter security permissions, delete data, reset ledgers or run destructive migrations. Code defects and uncertain repairs produce an admin incident with proposed patch/evidence for reviewed tests and deployment.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.
- GB-16-12: Retain observation and incident state across process restarts; use resource-bounded sampling, retention and independent watchdog; test Termux/Android background, Doze, reboot, power/network loss, and external monitor if needed for genuine continuous observation.
- GB-16-13: Fault-injection and integration acceptance: crashed worker, blocked scheduler, database outage, stale feed, disk pressure, token expiry, broker timeout/unknown order, duplicate event, supervisor death and failed recovery; verify safe actions, bounded retries, no order duplication, permissions and admin delivery.

## A311 `backend/gb_backend/reliability/heartbeat.py` — PARTIAL
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-16-01: One server-owned independent supervisory service, intended to observe the whole running system 24x7, across app close/logout and trading/non-trading hours; register service heartbeat, liveness/readiness, schedule and dependencies. Detect absent supervisor via independent watchdog and external heartbeat where configured; no promise of uptime when device/network/power is unavailable.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- GB-16-04: Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05: Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-12: Retain observation and incident state across process restarts; use resource-bounded sampling, retention and independent watchdog; test Termux/Android background, Doze, reboot, power/network loss, and external monitor if needed for genuine continuous observation.

## A312 `backend/gb_backend/reliability/watchdog.py` — PARTIAL
- GB-12-07: System health, storage, sync status, execution monitoring and audit logs.
- GB-16-01: One server-owned independent supervisory service, intended to observe the whole running system 24x7, across app close/logout and trading/non-trading hours; register service heartbeat, liveness/readiness, schedule and dependencies. Detect absent supervisor via independent watchdog and external heartbeat where configured; no promise of uptime when device/network/power is unavailable.
- GB-16-02: Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.
- GB-16-03: Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.
- GB-16-09: Never automatically rewrite production source, deploy unreviewed patches, alter security permissions, delete data, reset ledgers or run destructive migrations. Code defects and uncertain repairs produce an admin incident with proposed patch/evidence for reviewed tests and deployment.
- GB-16-12: Retain observation and incident state across process restarts; use resource-bounded sampling, retention and independent watchdog; test Termux/Android background, Doze, reboot, power/network loss, and external monitor if needed for genuine continuous observation.
- GB-16-13: Fault-injection and integration acceptance: crashed worker, blocked scheduler, database outage, stale feed, disk pressure, token expiry, broker timeout/unknown order, duplicate event, supervisor death and failed recovery; verify safe actions, bounded retries, no order duplication, permissions and admin delivery.

## A313 `backend/gb_backend/security/desk_auth.py` — PARTIAL
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A314 `backend/gb_backend/web/desk/market_inspector_view.py` — PARTIAL
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.

## A315 `backend/sqlite_snapshot.py` — PARTIAL
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A316 `backend/test_data_center_ui.js` — PARTIAL
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.

## A317 `backend/test_reference_integration.py` — PARTIAL
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.

## A318 `backend/test_sqlite_snapshot.py` — PARTIAL
- GB-12-08: Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## A319 `builder/src_py/84g_data_center.py` — PARTIAL
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.

## A320 `builder/ui/js/47b_data_center.js` — PARTIAL
- GB-12-05: Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.

## A321 `builder/ui/js/92_profilepage.js` — PARTIAL
- GB-12-02: Profile sharing toggle, searchable recipient and category selection with revoke controls.

## A322 `DEVELOPMENT_STATUS.md` — PARTIAL
- GB-13-08: README, ARCHITECTURE, DEVELOPMENT_STATUS and this checklist synchronized for each completed feature.

## A323 `MASTER_BLUEPRINT.md` — PARTIAL
- GB-13-08: README, ARCHITECTURE, DEVELOPMENT_STATUS and this checklist synchronized for each completed feature.

## A324 `README.md` — PARTIAL
- GB-13-08: README, ARCHITECTURE, DEVELOPMENT_STATUS and this checklist synchronized for each completed feature.

## A325 `backend/gb_backend/web/desk/quick_nav.py` — PARTIAL
- GB-13-01: Canonical navigation: Market Home, Instrument Home, Screener, Derivatives Analytics, Workspace, GB AI, Research Library, Strategy Studio, Strategy Vault, Backtest Analytics, Trading Terminal, Portfolio, Profile, Admin Control Centre. Consistent top contextual quick navigation: 4–5 relevant destination shortcuts per page, not a fixed global list; direct Backtest ↔ Builder roundtrip retains draft and result; Chart ↔ Workspace/GB AI retains authorized instrument context; responsive touch/desktop, no hidden or unauthorized destinations, no implicit execution.
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.

## A326 `backend/gb_backend/web/desk/routes.py` — PARTIAL
- GB-13-01: Canonical navigation: Market Home, Instrument Home, Screener, Derivatives Analytics, Workspace, GB AI, Research Library, Strategy Studio, Strategy Vault, Backtest Analytics, Trading Terminal, Portfolio, Profile, Admin Control Centre. Consistent top contextual quick navigation: 4–5 relevant destination shortcuts per page, not a fixed global list; direct Backtest ↔ Builder roundtrip retains draft and result; Chart ↔ Workspace/GB AI retains authorized instrument context; responsive touch/desktop, no hidden or unauthorized destinations, no implicit execution.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

## A327 `builder/ARCHITECTURE.md` — PARTIAL
- GB-13-08: README, ARCHITECTURE, DEVELOPMENT_STATUS and this checklist synchronized for each completed feature.

## A328 `builder/ui/js/00_core.js` — PARTIAL
- GB-13-04: Loading, empty, stale, unauthorized, partial and error states; source and evidence labels.

## A329 `builder/ui/js/75_tabs.js` — PARTIAL
- GB-13-01: Canonical navigation: Market Home, Instrument Home, Screener, Derivatives Analytics, Workspace, GB AI, Research Library, Strategy Studio, Strategy Vault, Backtest Analytics, Trading Terminal, Portfolio, Profile, Admin Control Centre. Consistent top contextual quick navigation: 4–5 relevant destination shortcuts per page, not a fixed global list; direct Backtest ↔ Builder roundtrip retains draft and result; Chart ↔ Workspace/GB AI retains authorized instrument context; responsive touch/desktop, no hidden or unauthorized destinations, no implicit execution.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.

## A330 `builder/ui/js/76_shell.js` — PARTIAL
- GB-13-01: Canonical navigation: Market Home, Instrument Home, Screener, Derivatives Analytics, Workspace, GB AI, Research Library, Strategy Studio, Strategy Vault, Backtest Analytics, Trading Terminal, Portfolio, Profile, Admin Control Centre. Consistent top contextual quick navigation: 4–5 relevant destination shortcuts per page, not a fixed global list; direct Backtest ↔ Builder roundtrip retains draft and result; Chart ↔ Workspace/GB AI retains authorized instrument context; responsive touch/desktop, no hidden or unauthorized destinations, no implicit execution.
- GB-13-02: Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-13-03: Institutional dark/emerald visual system, responsive mobile/desktop, purposeful animation, accessible charts and states.
- GB-13-04: Loading, empty, stale, unauthorized, partial and error states; source and evidence labels.

## A331 `builder/ui/js/99_init.js` — PARTIAL
- GB-13-05: Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.

## A332 `flutter_app/build.sh` — PARTIAL
- GB-13-07: Physical Android/Termux test, authorized data/broker market-hour validation, signed final APK and release provenance.

## A333 `flutter_app/lib/builder_launcher.dart` — PARTIAL
- GB-13-07: Physical Android/Termux test, authorized data/broker market-hour validation, signed final APK and release provenance.

## A334 `flutter_app/lib/local_api.dart` — PARTIAL
- GB-13-07: Physical Android/Termux test, authorized data/broker market-hour validation, signed final APK and release provenance.

## A335 `flutter_app/lib/main.dart` — PARTIAL
- GB-13-03: Institutional dark/emerald visual system, responsive mobile/desktop, purposeful animation, accessible charts and states.
- GB-13-07: Physical Android/Termux test, authorized data/broker market-hour validation, signed final APK and release provenance.
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-16-12: Retain observation and incident state across process restarts; use resource-bounded sampling, retention and independent watchdog; test Termux/Android background, Doze, reboot, power/network loss, and external monitor if needed for genuine continuous observation.

## A336 `backend/pg_migrations/core/versions/087_notification_delivery.py` — NOT_STARTED
- CREATE: durable event id, dedupe key, retry/backoff, ack and escalation columns
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.

## A337 `backend/pg_migrations/core/versions/088_notification_prefs.py` — NOT_STARTED
- CREATE: per-user preferences, quiet hours, announcements, retention
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.

## A338 `backend/test_notification_delivery.py` — NOT_STARTED
- CREATE: device-token and delivery tests
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.

## A339 `flutter_app/android_src/NotificationService.kt` — NOT_STARTED
- CREATE: background notification delivery when app is closed
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.

## A340 `builder/src_py/97d_store_alerts.py` — PARTIAL
- GB-14-05: Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.

## A341 `builder/ui/js/89_alerts.js` — PARTIAL
- GB-14-03: Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-06: User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-03: Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11: Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.

## A342 `flutter_app/android_src/MainActivity.kt` — PARTIAL
- GB-14-04: Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.

## A343 `backend/pg_migrations/core/versions/089_stress_policy.py` — NOT_STARTED
- CREATE: operator-configured per-account protection policy, default alert-only
- GB-15-04: Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.

## A344 `backend/test_stress_replay.py` — NOT_STARTED
- CREATE: crash, gap, halt, stale-feed, outage replay with latency/false-positive metrics
- GB-15-06: Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.

## A345 `backend/gb_backend/workspace/execution.py` — PARTIAL
- GB-15-04: Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.

## A346 `backend/gb_backend/reliability/playbooks.py` — NOT_STARTED
- CREATE: bounded approved self-healing playbook registry and verification
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.

## A347 `backend/test_fault_injection.py` — NOT_STARTED
- CREATE: crash, DB outage, stale feed, unknown order, supervisor death acceptance
- GB-16-13: Fault-injection and integration acceptance: crashed worker, blocked scheduler, database outage, stale feed, disk pressure, token expiry, broker timeout/unknown order, duplicate event, supervisor death and failed recovery; verify safe actions, bounded retries, no order duplication, permissions and admin delivery.

## A348 `backend/test_playbooks.py` — NOT_STARTED
- CREATE: playbook bounds, approval and verification tests
- GB-16-06: Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- GB-16-07: Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.

## A349 `builder/ui/js/89a_reliability_centre.js` — NOT_STARTED
- CREATE: admin Reliability Centre panel
- GB-16-10: Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.

