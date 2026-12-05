# Green Bull execution tree — four coordinated delivery batches

Baseline: main 819da5ee9677fdf6e3c83ce08fadc3e0773f91bb (26/181 verified); active #172 source 3ab78b6695de72cb67de3cf2689bbf746661efab. Recursive Git tree returned 567 entries, not truncated. This map identifies existing candidate source ownership, not a claim that every file was reviewed line by line or every feature implemented. Paths in braces are grouped existing modules; inspect actual source and tests before patching. MASTER_BLUEPRINT.md remains the only acceptance counter.

## Dependency and commit contract

1. Resolve each work package's full UI → API → authorization → canonical service/math → database/cache → unit/integration/browser tests graph before editing.
2. Reuse existing engines and public contracts. Define cross-package typed interfaces and missing-data/permissions behavior before changing consumers. Generated Builder output must be rebuilt from sources; never independent edits.
3. Collect a coherent multi-file patch, validate source anchors and build, review full diff, push one atomic Git tree/commit per coherent batch where practical. Do not use unrelated changes to inflate feature counts. Existing #172 remains the active research batch until its failing browser regression is resolved.
4. Four batches are a dependency/ownership plan, not a promise of four chat messages or of immediate production certification. Parallel independent preparation is fine; merge in dependency-safe order. Record exact tests and external gates. No live orders or production migrations from development alone.
5. CI failure means fix the owning batch and rerun exact head; do not abandon it for unrelated PRs. Update README, ARCHITECTURE, DEVELOPMENT_STATUS and MASTER_BLUEPRINT once per completed batch. Count only verified merged acceptance. Preserve existing code and user data.

## Batch allocation

| Batch | Blueprint sections | Total | Verified baseline | Open | Dependency order |
|---|---|---:|---:|---:|---|
| A: Runtime foundation, authorization and data reliability | 01, 11, 12, 16 | 43 | 2 | 41 | PostgreSQL schemas/roles and data provenance → ingestion/coverage → scoped account/vault/session contracts → supervisor and admin diagnostics. Provider mutation certification remains dependent on D. |
| B: Canonical market mathematics, chart and AI adapters | 02, 04, 05, 06, 07 | 57 | 7 | 50 | Normalized observations → reusable math/option valuation and evidence → chart renderer/market relationships/scanner → GB AI routing. Cross-surface adapters close jointly with C; authorized live feed validation depends on A/D. |
| C: Research Workspace, Strategy Studio and Backtest | 03, 08, 09 | 50 | 13 | 37 | Typed context and tool registry → Labs/layout/notes/sheets → canonical strategy normalization, baskets, expiry and conditions → historical evaluator/results and export. Workspace tools consume B; no duplicate engine or optimizer. |
| D: Execution, risk, notifications and final release | 10, 13, 14, 15 | 31 | 4 | 27 | One Paper/Live evaluator and frozen run bindings → simulated/actual ledgers and reconciled adapters → risk and stress policy → notification delivery → all-route warm navigation, device and release acceptance. Requires A/B/C contracts; live authorization and physical release are separate gates. |
| Total | 01–16 | 181 | 26 | 155 | |

## Source ownership and integration test map

### GB-01

- Canonical source: backend/gb_backend/database/pg_market.py; pg_index_minutes.py; financial_facts.py; backend/{equity_ingest,reference_ingest,shareholding_ingest,central_sync,exchange_sync,market_sync}.py; gb_backend/brokers/{dhan,upstox}; gb_backend/market_data/
- UI/API/persistence integration: backend/pg_migrations/market/; builder/src_py/{84f_datamgr,84g_data_center,90z_db_first}.py; builder/ui/js/47b_data_center.js; desk admin markup/client
- Existing test anchors: backend/test_*ingest.py; test_central_sync.py; pg_market_ci.py; pg_index_minutes_ci.py; pg_runtime_ci.py
- Remaining acceptance boundary: Full data coverage/provenance, adjusted prices and live entitlements need actual archives/account evidence; do not claim from fixtures.

### GB-02

- Canonical source: backend/gb_backend/ai/{instrument_research,advanced_scan,scan_receipts,research_evidence,prepared_math}.py; database/pg_market.py; builder/src_py/84b_scanner.py
- UI/API/persistence integration: backend/gb_backend/web/{desk_instrument_view.py,desk/research.py}; builder/ui/js/{54_scanner,85_home,93_stock}.js; core_031 saved scans
- Existing test anchors: backend/test_advanced_scan.py; test_scan_receipts.py; test_research_evidence.py; pg_market_ci.py; pg_workspace_browser.py
- Remaining acceptance boundary: Advanced scanner expression/strategy/as-of contract, real availability, cross-surface evidence; #172 comparative research pending.

### GB-03

- Canonical source: backend/gb_backend/ai/{workspace_research,lab_layout,lab_analytics,research_sheet,research_evidence,prepared_math}.py; database/pg_market.py
- UI/API/persistence integration: backend/gb_backend/web/desk/{lab_dock,lab_tools,research}.py; core_030/032; desk_identity_api.py
- Existing test anchors: backend/test_lab_layout.py; test_lab_analytics_sheet.py; test_workspace_research.py; pg_market_ci.py; pg_workspace_browser.py
- Remaining acceptance boundary: Registry, typed overrides, persistence, rich notes/sheet, datasets/scenarios/replay and project sharing need full acceptance, not merely visible panels.

### GB-04

- Canonical source: backend/gb_backend/ai/{research_evidence,research_risk,lab_analytics}.py; builder/src_py/{20_indicators,70_selling,84d_alerts_engine,90e_ai_portfolio}.py
- UI/API/persistence integration: backend/gb_backend/web/desk/{lab_dock,lab_tools,research}.py; desk chart; builder/ui/js/89_alerts.js
- Existing test anchors: backend/test_research_evidence.py; test_lab_analytics_sheet.py; test_research_risk.py; pg_market_ci.py; pg_workspace_browser.py
- Remaining acceptance boundary: Separate mathematical model and observed depth/market evidence; #172 capital stress and relative research pending.

### GB-05

- Canonical source: backend/gb_backend/ai/lab_analytics.py; builder/src_py/70_selling.py; gb_backend/brokers/{dhan,groww,kotak}; database/pg_market.py
- UI/API/persistence integration: backend/gb_backend/web/desk/{lab_tools,lab_dock}.py; existing option chain, Builder, chart and GB AI adapters
- Existing test anchors: backend/test_lab_analytics_sheet.py; test_dhan_ingest.py; test_groww_quotes via existing provider suites; pg_market_ci.py; pg_workspace_browser.py
- Remaining acceptance boundary: Actual chain premiums/OI/history and term/skew require verified timestamps and contract identity; model calculators do not certify observed parity.

### GB-06

- Canonical source: backend/gb_backend/market_data/{chart_sessions,observation_candles,observation_gaps,live_tick_cache}.py; workspace/charts.py; builder/src_py/{94_charts,97_livechart}.py
- UI/API/persistence integration: backend/gb_backend/web/{desk_chart_view,desk_instrument_view}.py; builder/ui/js/{56_mchart,80_livechart,34_tradechart}.js; core_026
- Existing test anchors: backend/test_chart_sessions.py; test_chart_reconnect.py; test_pg_paper_checkpoint_chart.py; pg_workspace_browser.py; dashboard_browser.py
- Remaining acceptance boundary: Unify renderer contracts, marker evidence, timeframe, drawing remap, bounded measured paint and actual feed/device gates.

### GB-07

- Canonical source: backend/gb_backend/ai/gb_ai*.py; builder/src_py/90[a-h]_*.py; 80_copilot.py
- UI/API/persistence integration: backend/gb_backend/web/desk_gb_ai.py; builder/ui/js/{60_ai,61_ai_v4,64_screenai,65_ai_inline}.js; core_011 and identity chat/memory
- Existing test anchors: backend/test_gb_ai*.py; pg_market_ci.py; pg_runtime_ci.py; dashboard_browser.py
- Remaining acceptance boundary: One router and context contract; don't delete tested math; chart vision needs real screenshot plus matching observations, no fabricated indicators.

### GB-08

- Canonical source: builder/src_py/{20_indicators,30_conditions,40_settings,60_engine,70_selling,95_presets}.py; backend/gb_backend/strategy/{pg_strategy_library,revision_review}.py
- UI/API/persistence integration: builder/ui/js/{10_build,45_library,50_sell_lab}.js; core_020/023; desk strategy routes
- Existing test anchors: backend/test_payoff_workspace_ui.js; test_strategy_dispatch.py; test_private_builder.py; pg_workspace_ci.py; dashboard_browser.py
- Remaining acceptance boundary: Complete exact multi-leg rules, dynamic strike/expiry and payoff; retain saved immutable revisions; rebuild canonical generated files.

### GB-09

- Canonical source: builder/src_py/{10_data,50_stats,60_engine,70_selling,98d_jobs_server}.py; backend/gb_backend/ai/gb_ai_validation.py
- UI/API/persistence integration: builder/ui/js/{20_jobs,30_results,31_results_tabs,32_analytics,34_tradechart,40_tune}.js
- Existing test anchors: backend/test_paper_integrity.py; test_shared_paper_minutes.py; test_gb_ai_validation.py; dashboard_browser.py
- Remaining acceptance boundary: Historical data bounds, replay and reproducible export; liquidity evidence never changes trades.

### GB-10

- Canonical source: backend/gb_backend/strategy/{pg_paper_start,pg_paper_checkpoints,strategy_dispatch}.py; execution/; workspace/{trading,execution,run_diagnostics}.py; builder/src_py/98{a_paper_core,aa_replay_recovery,c_paper_run}.py
- UI/API/persistence integration: backend/pg_migrations/core/013–025; desk routes/client; builder/ui/js/{70_paper,72_paper_page}.js
- Existing test anchors: backend/test_*execution*.py; test_strategy_dispatch.py; test_order_intents.py; test_live_reconciliation.py; pg_runtime_ci.py; pg_workspace_ci.py; pg_workspace_browser.py
- Remaining acceptance boundary: One evaluator; adapters only; actual live orders remain gated and separately authorized.

### GB-11

- Canonical source: backend/gb_backend/brokers/; security/{broker_vault,credential_vault}.py; workspace/{accounts,groww,kotak,portfolio}.py
- UI/API/persistence integration: builder/ui/js/{88_profile,88a_broker_fields,91a_broker_data_settings,92_profilepage}.js; desk client; core_008/009/010/012
- Existing test anchors: backend/test_broker_session_policy.py; test_routing_preferences.py; test_credential_vault.py; provider tests; pg_workspace_ci.py
- Remaining acceptance boundary: Independent route roles, daily session reuse and verified provider capabilities; no permanent pairing or fallback.

### GB-12

- Canonical source: backend/gb_backend/database/pg_identity.py; security/desk_auth.py; workspace/facade.py; web/desk_identity_api.py
- UI/API/persistence integration: backend/gb_backend/web/desk/{markup,client,routes}.py; core identity/private schema and scoped grants
- Existing test anchors: backend/pg_identity_ci.py; pg_workspace_ci.py; pg_runtime_ci.py; pg_workspace_browser.py
- Remaining acceptance boundary: Selective categories, admin-only data, private audits and restore rehearsal remain explicit.

### GB-13

- Canonical source: backend/gb_backend/web/desk/{quick_nav,client,styles,routes}.py; ai/prepared_math.py; builder/ui/js/{00_core,75_tabs,76_shell,99_init}.js
- UI/API/persistence integration: builder/ui/css/; flutter_app/lib/{main,local_api,builder_launcher}.dart; builder/make.py; .github/workflows/
- Existing test anchors: backend/dashboard_browser.py; pg_workspace_browser.py; test_prepared_math.py; flutter_app/test/widget_test.dart
- Remaining acceptance boundary: One route graph, bounded login/viewport preloading, no private speculation, measured Termux/Android 60FPS and release provenance.

### GB-14

- Canonical source: backend/gb_backend/database/pg_identity.py; workspace/; reliability/guardian.py; core_027
- UI/API/persistence integration: backend/gb_backend/web/desk/{markup,client}.py; flutter_app/lib/main.dart
- Existing test anchors: backend/pg_workspace_ci.py; pg_workspace_browser.py; flutter_app/test/widget_test.dart
- Remaining acceptance boundary: Durable source event delivery, prefs/quiet hours, Android background permission and lock-screen safety.

### GB-15

- Canonical source: backend/gb_backend/reliability/stress.py; execution/execution_safety.py; market_data/; workspace/execution.py
- UI/API/persistence integration: desk admin and notification views; existing risk policies
- Existing test anchors: backend/test_guardian_stress.py; test_execution_safety.py; pg_workspace_ci.py
- Remaining acceptance boundary: Verified source and account exposure, replay and latency, alert-only default, no automatic flattening.

### GB-16

- Canonical source: backend/gb_backend/reliability/{guardian,heartbeat,watchdog,stress}.py; database/pg_identity.py
- UI/API/persistence integration: core_028/029; desk admin markup/client; Termux service launch
- Existing test anchors: backend/test_guardian_stress.py; pg_workspace_ci.py; pg_workspace_browser.py; test_deploy_check.py
- Remaining acceptance boundary: Independent observer, bounded recovery and escalation; physical reboot/Doze/network and fault injection still required.

## Exact feature work queue (all 181 IDs, once each)

### A — Runtime foundation, authorization and data reliability

- GB-01-01 — open; audit source then implement/test missing criteria — NSE active instrument universe with stable instrument IDs, delistings and exchange metadata.
- GB-01-02 — open; audit source then implement/test missing criteria — Historical equity OHLCV ingestion (Yahoo Finance), full available coverage, provenance and adjusted/unadjusted distinction.
- GB-01-03 — open; audit source then implement/test missing criteria — Historical spot/index candles with verified session calendar and gaps.
- GB-01-04 — open; audit source then implement/test missing criteria — Historical futures price, volume and OI.
- GB-01-05 — open; audit source then implement/test missing criteria — Dhan expired options history with contract/expiry/strike/lot metadata.
- GB-01-06 — open; audit source then implement/test missing criteria — Financial statements: income, balance sheet and cash flow with filing dates.
- GB-01-07 — open; audit source then implement/test missing criteria — Fundamentals, valuation ratios and historical shareholding filings.
- GB-01-08 — open; audit source then implement/test missing criteria — Corporate actions, earnings, announcements and events.
- GB-01-09 — open; audit source then implement/test missing criteria — Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- GB-01-10 — open; audit source then implement/test missing criteria — Daily missing-data detection, incremental fetch, retry, pause/resume and low-storage guard.
- GB-01-11 — open; audit source then implement/test missing criteria — PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.
- GB-01-12 — open; audit source then implement/test missing criteria — Admin coverage dashboard, Smart Data Inspector, source health and missing/unknown evidence.
- GB-11-01 — open; audit source then implement/test missing criteria — Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.
- GB-11-02 — open; audit source then implement/test missing criteria — Owner-authorized independent account selection with per-strategy overrides; no hardcoded pairing or silent fallback.
- GB-11-03 — open; audit source then implement/test missing criteria — Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.
- GB-11-04 — open; audit source then implement/test missing criteria — Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.
- GB-11-05 — open; audit source then implement/test missing criteria — Dhan account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-06 — open; audit source then implement/test missing criteria — Upstox account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-07 — open; audit source then implement/test missing criteria — Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- GB-11-08 — open; audit source then implement/test missing criteria — Groww account/catalog/feed/portfolio and certified order adapter integration.
- GB-11-09 — open; audit source then implement/test missing criteria — Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.
- GB-11-10 — open; audit source then implement/test missing criteria — Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.
- GB-12-01 — verified at baseline — Invite/login/signup, owner/trader/admin permissions and default-private owner isolation.
- GB-12-02 — open; audit source then implement/test missing criteria — Profile sharing toggle, searchable recipient and category selection with revoke controls.
- GB-12-03 — verified at baseline — Private user research, strategies, runs and AI data isolated; sharing permission tests.
- GB-12-04 — open; audit source then implement/test missing criteria — Admin Control Centre for community, user permissions, data and broker administration.
- GB-12-05 — open; audit source then implement/test missing criteria — Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- GB-12-06 — open; audit source then implement/test missing criteria — Full Blind Market Research admin controls and research evidence audit.
- GB-12-07 — open; audit source then implement/test missing criteria — System health, storage, sync status, execution monitoring and audit logs.
- GB-12-08 — open; audit source then implement/test missing criteria — Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.
- GB-16-01 — open; audit source then implement/test missing criteria — One server-owned independent supervisory service, intended to observe the whole running system 24x7, across app close/logout and trading/non-trading hours; register service heartbeat, liveness/readiness, schedule and dependencies. Detect absent supervisor via independent watchdog and external heartbeat where configured; no promise of uptime when device/network/power is unavailable.
- GB-16-02 — open; audit source then implement/test missing criteria — Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.
- GB-16-03 — open; audit source then implement/test missing criteria — Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- GB-16-04 — open; audit source then implement/test missing criteria — Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- GB-16-05 — open; audit source then implement/test missing criteria — Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- GB-16-06 — open; audit source then implement/test missing criteria — Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- GB-16-07 — open; audit source then implement/test missing criteria — Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.
- GB-16-08 — open; audit source then implement/test missing criteria — Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.
- GB-16-09 — open; audit source then implement/test missing criteria — Never automatically rewrite production source, deploy unreviewed patches, alter security permissions, delete data, reset ledgers or run destructive migrations. Code defects and uncertain repairs produce an admin incident with proposed patch/evidence for reviewed tests and deployment.
- GB-16-10 — open; audit source then implement/test missing criteria — Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- GB-16-11 — open; audit source then implement/test missing criteria — Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.
- GB-16-12 — open; audit source then implement/test missing criteria — Retain observation and incident state across process restarts; use resource-bounded sampling, retention and independent watchdog; test Termux/Android background, Doze, reboot, power/network loss, and external monitor if needed for genuine continuous observation.
- GB-16-13 — open; audit source then implement/test missing criteria — Fault-injection and integration acceptance: crashed worker, blocked scheduler, database outage, stale feed, disk pressure, token expiry, broker timeout/unknown order, duplicate event, supervisor death and failed recovery; verify safe actions, bounded retries, no order duplication, permissions and admin delivery.

### B — Canonical market mathematics, chart and AI adapters

- GB-02-01 — open; audit source then implement/test missing criteria — Market overview: indices, breadth, sectors, watchlists and verified market status.
- GB-02-02 — verified at baseline — Instrument Home compact desktop and responsive mobile with identity, price, source and historical chart.
- GB-02-03 — open; audit source then implement/test missing criteria — Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- GB-02-04 — verified at baseline — Market scanner with reproducible filters, saved criteria and source timestamps.
- GB-02-05 — verified research-tool scope; see merged #180 evidence — Reverse Market Search Engine in Screener and Workspace; query by observed behavior and return matching instruments with evidence.
- GB-02-06 — open; audit source then implement/test missing criteria — Multi-Dimensional Market Relationship in Instrument Home and Workspace; aligned timestamps, correlation, lead/lag and caveats.
- GB-02-07 — open; audit source then implement/test missing criteria — Historical Market DNA Matching in Instrument Home and Workspace; similarity, sample size, out-of-sample checks and uncertainty.
- GB-02-08 — open; audit source then implement/test missing criteria — Relative Strength Matrix and comparative instrument/sector analysis.
- GB-02-09 — verified research-tool scope; see merged #180 evidence — Chartink-style Advanced Search in Screener: visual editable condition rows and nested AND/OR groups, field/indicator/function or number operands, arithmetic expressions, comparison and crossover operators, configurable lookback offsets, timeframes and indicator parameters (including Close, Bollinger Bands, RSI, ADX and MACD); add/clone/disable/remove conditions; optional GB AI prompt-to-filter drafts must be reviewable before execution. Reuse shared strategy/indicator mathematics and validate input; explicitly distinguish unavailable data.
- GB-02-10 — verified; see merged #178 acceptance evidence — Owner-scoped Saved Scans: named reusable searches, editable filters, immutable saved revisions, tags, duplicate/re-run/delete or archive, selected instrument universe and timeframe, columns/sort settings and historical/current mode; restore exact saved criteria across sessions using PostgreSQL. Scan saving is distinct from saving a runnable trading strategy.
- GB-02-11 — open; audit source then implement/test missing criteria — Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- GB-02-12 — open; audit source then implement/test missing criteria — Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- GB-02-13 — open; audit source then implement/test missing criteria — Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.
- GB-04-01 — open; audit source then implement/test missing criteria — Universal Price Mapping and Market Equation Workbench.
- GB-04-02 — open; audit source then implement/test missing criteria — Interactive Mathematical Drawing Tools on existing chart.
- GB-04-03 — verified research-tool scope; see merged #180 evidence — Order Flow and Market Impact Calculator (verified depth/trades or explicitly unavailable).
- GB-04-04 — verified research-tool scope; see merged #180 evidence — Market Probability Distribution with calibration and uncertainty.
- GB-04-05 — open; audit source then implement/test missing criteria — Synthetic Instrument and Options Straddle Chart.
- GB-04-06 — verified at baseline — Option Premium Decomposition.
- GB-04-07 — verified research-tool scope; see merged #180 evidence — Forward Curve, IV Term Structure and Volatility Skew.
- GB-04-08 — open; audit source then implement/test missing criteria — Options Exposure Map and Put-Call Parity Monitor.
- GB-04-09 — open; audit source then implement/test missing criteria — Earnings Intelligence and Valuation Band Chart.
- GB-04-10 — open; audit source then implement/test missing criteria — Market Event Replay.
- GB-04-11 — open; audit source then implement/test missing criteria — Transaction Cost Engine and Execution Quality Analytics.
- GB-04-12 — open; audit source then implement/test missing criteria — Capital Stress Test.
- GB-04-13 — open; audit source then implement/test missing criteria — Universal Alert Engine with owner scope and verified trigger evidence.
- GB-05-01 — open; audit source then implement/test missing criteria — Options chain and futures analytics with exact contract identity, expiry, lot, tick and source time.
- GB-05-02 — verified at baseline — LTP Calculator and Reverse LTP Calculator with explicit model assumptions.
- GB-05-03 — open; audit source then implement/test missing criteria — Options-derived support/resistance and conditional reversal research.
- GB-05-04 — open; audit source then implement/test missing criteria — Dynamic OI and OI Timeflow.
- GB-05-05 — verified at baseline — Premium decay, Greeks Lab (delta/gamma/theta/vega/rho) and IV Simulator.
- GB-05-06 — verified research-tool scope; see merged #180 evidence — Strike comparison and expiry intelligence.
- GB-05-07 — open; audit source then implement/test missing criteria — Historical LTP Replay and calculation-versus-observed accuracy research.
- GB-05-08 — verified at baseline — Multi-leg premium/Greeks calculator.
- GB-05-09 — open; audit source then implement/test missing criteria — Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.
- GB-06-01 — open; audit source then implement/test missing criteria — One shared chart engine with verified instrument identity, history and live feed.
- GB-06-02 — open; audit source then implement/test missing criteria — Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- GB-06-03 — open; audit source then implement/test missing criteria — Comparative and synthetic charts, option straddle charts.
- GB-06-04 — open; audit source then implement/test missing criteria — Volume profile, OI, Greeks and IV overlays when data is available.
- GB-06-05 — open; audit source then implement/test missing criteria — Market replay, backtest trade visualization and historical data loading.
- GB-06-06 — open; audit source then implement/test missing criteria — Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- GB-06-07 — open; audit source then implement/test missing criteria — Market X-Ray and GB AI analysis overlays.
- GB-06-08 — open; audit source then implement/test missing criteria — Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.
- GB-06-09 — open; audit source then implement/test missing criteria — Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- GB-06-10 — open; audit source then implement/test missing criteria — Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- GB-06-11 — open; audit source then implement/test missing criteria — Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- GB-06-12 — open; audit source then implement/test missing criteria — Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- GB-06-13 — open; audit source then implement/test missing criteria — Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.
- GB-07-01 — open; audit source then implement/test missing criteria — One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.
- GB-07-02 — verified at baseline — Reuse existing quant, structure, regime, risk, validation, walk-forward and journal components.
- GB-07-03 — open; audit source then implement/test missing criteria — GB AI Home and contextual access inside Workspace, Instrument Home, chart and strategy analysis.
- GB-07-04 — open; audit source then implement/test missing criteria — Connect research engines and mathematical tools; show methods, sources and limitations.
- GB-07-05 — open; audit source then implement/test missing criteria — Chart Vision: accept a clean raw candlestick screenshot without user drawings or indicators.
- GB-07-06 — open; audit source then implement/test missing criteria — Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.
- GB-07-07 — open; audit source then implement/test missing criteria — Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.
- GB-07-08 — open; audit source then implement/test missing criteria — User-scoped memory, chat history, research context, explicit privacy and isolation.
- GB-07-09 — open; audit source then implement/test missing criteria — LLM/Hey GB interface with owner context and no unauthorized execution or data disclosure.

### C — Research Workspace, Strategy Studio and Backtest

- GB-03-01 — verified at baseline — One authenticated responsive Workspace with expandable panels, shared chart, selected instrument, timeframe and evidence context.
- GB-03-02 — verified at baseline — Technical & Trend Genesis Engine: trend/structure, support/resistance, momentum, breakout and indicator mathematics.
- GB-03-03 — open; audit source then implement/test missing criteria — Fundamental & Financial Engine: statements, valuation, earnings, cash flow, debt, profitability and ownership.
- GB-03-04 — open; audit source then implement/test missing criteria — Volume & Liquidity Engine: relative volume, volume profile, available order flow/depth, coverage and unknowns.
- GB-03-05 — verified at baseline — Time & Cycle Engine: intraday time distributions, seasonality, cycles and periodicity with sample-size and multiple-testing caveats.
- GB-03-06 — verified at baseline — Volatility & Regime Engine: realized/available implied volatility, expansion/contraction, distributions and regimes.
- GB-03-07 — verified at baseline — Master Research Fusion: combine five independent raw-data engines without using a trading strategy as input.
- GB-03-08 — open; audit source then implement/test missing criteria — Market Microscope, Market Telescope, Instrument DNA, relationship heatmap and historical timeline.
- GB-03-09 — verified; see merged #178 acceptance evidence — Market X-Ray integrated in Workspace chart with drill-down and evidence provenance.
- GB-03-10 — verified at baseline — Market Movement Decomposition in Workspace; clickable contribution percentages open calculations, evidence, unexplained residual and attribution caveats.
- GB-03-11 — open; audit source then implement/test missing criteria — Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- GB-03-12 — open; audit source then implement/test missing criteria — Research Library: owner-scoped saved research, immutable evidence snapshot, timestamps, retrieval and selective sharing.
- GB-03-13 — verified at baseline — Research Export Engine: reproducible reports with data sources, methods and uncertainty.
- GB-03-14 — open; audit source then implement/test missing criteria — Modular Research Workspace, not stock-only: one authenticated Tool Palette/Toolbox containing Stock/Instrument Research, Options Strategy Research, Stock Portfolio Research and existing research/chart tools; drag a chosen tool into an available Workspace dock/slot to open a functional panel on the same page. Support drag/drop placement, moving, resizing, closing, and a tap-to-add/select-slot alternative on touch devices; responsive layout without duplicate engines.
- GB-03-15 — verified research-tool scope; see merged #180 evidence — Docked research tools inherit the current typed Lab master selection by default, including newly added tools; each has a context header, evidence and loading/error/unknown states. Explicitly pinned or independently overridden tools retain their own context and display that override. No silent propagation across Labs. Multiple tool instances can coexist; reuse canonical chart and data/math engines.
- GB-03-16 — open; audit source then implement/test missing criteria — Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- GB-03-17 — open; audit source then implement/test missing criteria — Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- GB-03-18 — open; audit source then implement/test missing criteria — User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.
- GB-03-19 — open; audit source then implement/test missing criteria — Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- GB-03-20 — open; audit source then implement/test missing criteria — Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- GB-03-21 — open; audit source then implement/test missing criteria — Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- GB-03-22 — open; audit source then implement/test missing criteria — Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- GB-03-23 — open; audit source then implement/test missing criteria — Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- GB-03-24 — open; audit source then implement/test missing criteria — Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- GB-03-25 — open; audit source then implement/test missing criteria — Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- GB-03-26 — open; audit source then implement/test missing criteria — Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- GB-03-27 — open; audit source then implement/test missing criteria — GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- GB-03-28 — open; audit source then implement/test missing criteria — Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- GB-03-29 — open; audit source then implement/test missing criteria — Premium responsive Workspace design system: consistent existing Green Bull theme, compact financial tables, contextual tool headers/menus, command palette and keyboard shortcuts, mobile tap-to-add and focus mode, accessible contrast/touch targets, skeleton/loading/empty/stale/error states, lightweight meaningful motion and reduced-motion support; chart/table virtualization, lazy mounting, bounded cache, deduplicated subscriptions and disposal of inactive tools. Measure real desktop/mobile frame time, memory and interaction latency; no fabricated performance claims.
- GB-03-30 — open; audit source then implement/test missing criteria — End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.
- GB-08-01 — open; audit source then implement/test missing criteria — Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- GB-08-02 — open; audit source then implement/test missing criteria — Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- GB-08-03 — open; audit source then implement/test missing criteria — ATM/ITM/OTM, delta and premium based strike selection.
- GB-08-04 — open; audit source then implement/test missing criteria — Current/next/selected expiry and cross-expiry legs.
- GB-08-05 — open; audit source then implement/test missing criteria — Price, indicator, volume, time and nested logical entry/exit rules.
- GB-08-06 — open; audit source then implement/test missing criteria — Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- GB-08-07 — open; audit source then implement/test missing criteria — Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- GB-08-08 — open; audit source then implement/test missing criteria — Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- GB-08-09 — verified at baseline — Saved Strategy Vault/Library with immutable revisions, unique numeric sharing codes and independent private imports.
- GB-08-10 — verified at baseline — Start Paper/Live only from explicitly saved authorized revision, freeze configuration for run; drafts allowed in backtest.
- GB-08-11 — verified at baseline — Remove standalone Strategy Optimizer/Quant Optimizer from navigation and default workflow; no automatic profit-seeking optimization; retain scientific validation and explicit user-directed comparisons.
- GB-09-01 — open; audit source then implement/test missing criteria — Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- GB-09-02 — open; audit source then implement/test missing criteria — Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- GB-09-03 — open; audit source then implement/test missing criteria — Slippage, fees, transaction costs and stress scenarios.
- GB-09-04 — verified at baseline — Daily Trade Details: entry/exit time and price, quantity/lot, leg, partial exits and source.
- GB-09-05 — verified at baseline — Liquidity aggregate counts at top of Daily Trade Details: observed positive, observed zero, unknown; per-entry/exit evidence.
- GB-09-06 — verified at baseline — Liquidity reporting only: no trade removal, resizing or P&L change based on evidence.
- GB-09-07 — open; audit source then implement/test missing criteria — Historical trade replay and existing Advanced Chart markers.
- GB-09-08 — open; audit source then implement/test missing criteria — Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.
- GB-09-09 — open; audit source then implement/test missing criteria — Reproducible report/export, input snapshots and coverage limitations.

### D — Execution, risk, notifications and final release

- GB-10-01 — verified at baseline — One Trading page with Paper/Live mode selector and shared feature layout.
- GB-10-02 — open; audit source then implement/test missing criteria — One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- GB-10-03 — open; audit source then implement/test missing criteria — Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- GB-10-04 — open; audit source then implement/test missing criteria — Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- GB-10-05 — open; audit source then implement/test missing criteria — Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- GB-10-06 — open; audit source then implement/test missing criteria — Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- GB-10-07 — open; audit source then implement/test missing criteria — Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- GB-10-08 — open; audit source then implement/test missing criteria — Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- GB-10-09 — open; audit source then implement/test missing criteria — Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.
- GB-10-10 — open; audit source then implement/test missing criteria — Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- GB-10-11 — open; audit source then implement/test missing criteria — Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.
- GB-13-01 — open; audit source then implement/test missing criteria — Canonical navigation: Market Home, Instrument Home, Screener, Derivatives Analytics, Workspace, GB AI, Research Library, Strategy Studio, Strategy Vault, Backtest Analytics, Trading Terminal, Portfolio, Profile, Admin Control Centre. Consistent top contextual quick navigation: 4–5 relevant destination shortcuts per page, not a fixed global list; direct Backtest ↔ Builder roundtrip retains draft and result; Chart ↔ Workspace/GB AI retains authorized instrument context; responsive touch/desktop, no hidden or unauthorized destinations, no implicit execution.
- GB-13-02 — open; audit source then implement/test missing criteria — Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- GB-13-03 — open; audit source then implement/test missing criteria — Institutional dark/emerald visual system, responsive mobile/desktop, purposeful animation, accessible charts and states.
- GB-13-04 — open; audit source then implement/test missing criteria — Loading, empty, stale, unauthorized, partial and error states; source and evidence labels.
- GB-13-05 — open; audit source then implement/test missing criteria — Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.
- GB-13-06 — verified at baseline — End-to-end browser tests and full integrated CI on exact source commit.
- GB-13-07 — open; audit source then implement/test missing criteria — Physical Android/Termux test, authorized data/broker market-hour validation, signed final APK and release provenance.
- GB-13-08 — open; audit source then implement/test missing criteria — README, ARCHITECTURE, DEVELOPMENT_STATUS and this checklist synchronized for each completed feature.
- GB-14-01 — verified at baseline — Display a versioned risk disclaimer modal on each fresh app launch, before interactive trading access; clear acknowledgement, market risk, model/backtest limitations, real versus simulated trading and no return guarantee. Acknowledgement must not start, stop or otherwise mutate server-owned runs; retain versioned acknowledgement evidence if required.
- GB-14-02 — verified at baseline — One notification centre with unread badge, timestamp, category, severity, read/unread state, history and deep links to authorized relevant context; responsive Android and desktop UI.
- GB-14-03 — open; audit source then implement/test missing criteria — Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- GB-14-04 — open; audit source then implement/test missing criteria — Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- GB-14-05 — open; audit source then implement/test missing criteria — Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- GB-14-06 — open; audit source then implement/test missing criteria — User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.
- GB-15-01 — open; audit source then implement/test missing criteria — Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- GB-15-02 — open; audit source then implement/test missing criteria — Detect both sudden falls and adverse upside spikes relevant to short exposure; distinguish market-wide, sector, instrument and account-specific risks; label data gaps/staleness separately from genuine market events.
- GB-15-03 — open; audit source then implement/test missing criteria — Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- GB-15-04 — open; audit source then implement/test missing criteria — Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.
- GB-15-05 — open; audit source then implement/test missing criteria — Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- GB-15-06 — open; audit source then implement/test missing criteria — Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.

## Immediate gate

#172 Integrated 47515073522 failed the real PostgreSQL browser interaction: research table intercepted the mobile Buy/Sell button. Offline 3.11/3.13 and legacy recovery succeeded. This patch bounds research table scrolling, reserves a full-width desktop grid area, gives mobile ticket bar explicit stacking priority and tests actual pointer hit-testing at 390/1366 px after loading research results. Fresh exact-head CI required. No new checkbox in this patch.

## Workspace context and named projects batch — 2026-12-05 candidate

#172 merged at ad9b5cc46f10227631bfa2ab7516873a350f8385 after exact head 49255894379a1c832a435caafa1dc02cfc4ec838 passed Integrated 47515699991 and Android 47515699996. Its comparative research, DNA holdouts and capital stress regression is closed. This batch GB-03-14/15/18/20/21/28 builds on the existing Lab engine and layout validator: explicit selection pin, replace with current master or follow again; pinned context persists with strict typed validation and reauthorization of every saved strategy reference; independent model and market-data contexts, no order path. Collapse/focus unmount hidden chart/math panels. Context groups reuse exact selected stored research responses for at most 15s, eight entries, sequential bounded requests with cancellation and session/render fences. Named projects are independent PostgreSQL records, up to 12 per owner, optimistic revision, unique names, maximum 32KiB stored payload, FORCE RLS, no delete grants; existing default layout remains intact. core_033 migration and HEADS updated for development tests only. Unit, PostgreSQL HTTP and desktop/mobile browser regressions included. New CI and exact acceptance audit required. Named linked groups, arbitrary panel overrides, snapshots, project collaboration/history and physical device tests remain open; no new production migration, broker action or completion count claimed.


## Merged comparative acceptance and project request boundary — 2026-12-05

Verified #172 (merged ad9b5cc46f10227631bfa2ab7516873a350f8385, exact head 49255894379a1c832a435caafa1dc02cfc4ec838, Integrated 47515699991 and Android 47515699996 both successful): GB-02-06 exact observed interval relationships with contiguous lead/lag and sample counts in both Instrument Home and Workspace; GB-02-07 historical five-return DNA with chronological disjoint holdouts, prior-only candidate outcomes, prior-mean baseline and explicit non-predictive limitations in both views; GB-04-12 hypothetical capital stress with invested fraction and INR before/after values, tested through the browser (not leverage/margin/liquidation or real holdings). Evidence: test_research_evidence.py, pg_market_ci.py, pg_workspace_browser.py; no verified point-in-time or actual market performance claim. Candidate tracker 29/181, main 26/181 until the tracker batch merges. Named project save alone has bounded 32 KiB HTTP body, ordinary endpoints retain 8 KiB; persisted layout limit remains 32 KiB with tighter input cap. Large-layout, isolation, stale revision, collapse/focus, move and correlation heatmap regression added. No additional feature ticks until exact new-head CI and audit.


## Integrated research toolbox batch — 2026-12-05 candidate

#173 merged at 4b44688bcac531d71ee0df416b12b7de263dd661, exact head e92e5a91d3ca40eea088991beaf7903218c99a12 passed Integrated 47516552578 and Android 47516552569. Main 29/181. This batch reuses the canonical evidence engine and adds ten existing evidence adapters (microscope, telescope, DNA, movement, distribution, timeline, replay, dataset workbench, financial ratios, export) plus explicit scenario comparison to the same authenticated Toolbox. A single server-defined registry now supplies browser metadata and layout validation. Grouped context reads, bounded cache and existing pin/follow behavior are retained. Existing sheet engine adds COUNT/MEDIAN/STDEV, explicit dependency edges and transitive source lineage. Model comparison preserves the original assumptions and uses canonical pricing, validates changed inputs, does not alter master settings or submit orders. Dataset filtering/sorting/export and manual seek are retrospective stored observations, not full point-in-time replay or cross-tool dataset graph. No market-wide probability calibration, observed quote parity, complete spreadsheet, full tool registry or production certification asserted. New unit, PostgreSQL and browser tests included; exact CI pending.


## Advanced Screener expression and saved-view batch — 2026-12-05 candidate

Based on merged #174 (0724f6214ca6504ab921f5d26458c46587f522f6), exact PR head a5f5097e165f36940139bc9f70a1d3c58ecc6c2d passed Integrated 47517249831 and Android 47517249833. GB-02-09/10/13: extend the existing bounded, read-only daily scanner, not a duplicate engine. Nested arithmetic operands (add/subtract/multiply/divide), explicit disabled conditions, bounded Decimal results and crossover evidence; division by zero/unknown inputs return unknown and groups with no active condition are rejected. Visual editor supports expression nesting, clone/disable/enable; immutable owner-scoped saved criteria retain optional tags, columns, sort and match-state settings, including duplicate-to-edit and CSV displayed-column export. Legacy saved criteria remain valid. Existing daily/source acquisition cutoffs, bounded catalog pages, authorization and shared prepared math remain unchanged. Unit, PostgreSQL and browser regression tests added; exact new-head CI required. Configurable indicator periods/timeframes, full historical range, exact saved-strategy setup search and alert integration remain open. No new acceptance ticks, broker mutation or production migration.


### Screener accessibility and evidence regression — 2026-12-05

PR #175 head 9a137f9f2ac7461494331eaaa616402466ff3f4b passed Android 47518443913 and offline Python 3.11/3.13, but Integrated 47518443993 failed in the browser at the exact Left operand selector. Explicit accessible names on generated scan controls, responsive result-column controls, and a condition dialog showing both configured expressions and evaluated values repair the UI/test boundary. Browser assertions retain actual select, save/restore and evidence interaction. New exact-head CI required; no completion tick or deployment claim.


## Verified merged research tools and modular docking — 2026-12-05

GB-03-08 and GB-03-14: reviewed merged #174 (0724f6214ca6504ab921f5d26458c46587f522f6) and #175 (996c4e8a0fe0f5af7c1c0d153aed421acc83bfc1). Exact #174 Integrated 47517249831 / Android 47517249833, exact #175 Integrated 47520964275 / Android 47520964290 passed. Existing research_evidence.py, test_research_evidence.py, lab_dock.py, lab_tools.py, pg_market_ci.py and pg_workspace_browser.py cover Microscope OHLC anatomy, Telescope observed horizons, Instrument DNA, relationship heatmap and acquisition timeline; the authenticated blank Lab Toolbox supports equity/options/portfolio tools, actual desktop drag/drop, mobile viewport tap/slot insertion, move, two-width resize and close. This scope is browser-responsive, not physical Android/device-performance certification. Tracker acceptance proposed 31/181 after this evidence commit merges; current main 29/181.


## Historical scan and workspace interaction suite — 2026-12-05 candidate

GB-02-05/08/10/12/13, GB-03-15/19/20/21/28/30: extend the existing authenticated scanner with explicit catalog-symbol scope (max 50), completed-week aggregation from canonical weekly_bars, immutable saved scope, seven-day bounded acquisition-cutoff history, date drilldown and page counts; missing catalog symbols explicit. No historical catalog guarantee, new-occurrence claim, strategy setup substitution, alert or live trade. Workspace adds read-only pairwise relative-strength matrix, explicit panel-local editable selection, bounded undo/redo and opt-in starter templates; no parallel chart or strategy evaluator. Existing PostgreSQL RLS, saved layout validator, owner-scoped strategy references and source caches retained. No new schema, live mutation or device performance claim. Added unit/PG/browser tests; exact new-head CI required. Full strategy setup search, sector coverage, observed option quotes, named context groups, rich notebook/sheet and physical device acceptance remain open.


## Workspace artifact integration — local candidate, 2026-12-05

Base main 456d6d99669665405396eb04957d754594e5ebef (#176 merged, Integrated 47522956144 and Android 47522956235 passed; 31/181). This batch extends GB-03-15/18/19/22/23/24/25/26/28/30 within the existing authenticated Lab. `research_artifacts.py` validates bounded notebook fields, owner-scoped saved report IDs, exact dated dataset mappings, literal CSV imports and up to six named independent scenario branches. `research_sheet.py` extends the canonical formula evaluator to 12×6, adds GB.CLOSEAT/GB.VOLUMEAT against immutable authorized daily reports only and preserves transitive source hashes. `pg_market.py` and `desk_identity_api.py` expose four scoped read-only artifact operations; persisted layouts recheck report ownership. `lab_artifacts.py` provides notebook title/tags/hypothesis/decision/checklist and report links, named sheets, explicit pin/unpin, CSV import/literal fill, workbench preview and confirmed mapping, and scenario branch comparison/hashed export. Existing model and PostgreSQL permissions retained; no migration, live order, duplicate engine or optimizer. Existing request/layout size bounds retained.

Local verification: `python -m unittest discover -s backend -p 'test_lab*.py' -q` (15 PASS); `python -m unittest discover -s backend -p 'test_research*.py' -q` (15 PASS); `GB_CHROMIUM=/usr/bin/chromium python backend/lab_artifacts_browser.py` PASS (actual UI scripts, explicit synthetic API fixtures, mobile/desktop viewport and restore; not real PostgreSQL); `python -m compileall -q backend`, Node syntax check, and `git diff --check` PASS. Real PostgreSQL API and browser regression added to existing CI, not executed locally because PostgreSQL/psycopg unavailable. Exact-head Integrated and Android CI and physical device evidence remain outstanding. No checkbox advanced. Remaining full requirements include XLSX, rich notebook, project revision history/collaboration, broader typed context and shared replay clock.


## Saved scans and Market X-Ray acceptance candidate — 2026-12-05

#177 merged at ff0c6e9a433824ab9b6ac7971f160072b02830cb; exact head 1b444c603832c93eebc789f822342b0f709071c9 passed Integrated 47526918324 and Android 47526918334/47526913629. GB-02-10 and GB-03-09 candidate: exact immutable saved historical weekly criteria cross-session regression and chart-point/date/keyboard-driven X-Ray using canonical prefix-only observation math, source acquisition timestamps and evidence hash; existing research chart and movement dialog reused. Latest stored revisions are not certified point-in-time data. Local commands `PYTHONPATH=backend python -m unittest discover -s backend -p 'test_research*.py' -q` (16 PASS), `PYTHONPATH=backend python -m unittest discover -s backend -p 'test_advanced_scan.py' -q` (8 PASS), `git diff --check` PASS. Real PostgreSQL/browser regression included; exact-head CI pending, no additional checkbox until verification.


## Verified acceptance — Saved Scans and Market X-Ray (2026-12-05)

GB-02-10 and GB-03-09 complete against their stated acceptance criteria on merged PR #178, main commit d33f8c71eda3367c36e4390a93bcdb232e110b11, exact head c270239322600af95fb6b49f9a419bdedceac172. Integrated 47531595735 (offline Python 3.11/3.13, mobile Chromium, real PostgreSQL runtime integration) and Android 47531595737 / 47531590885 all passed. Saved Scans uses existing private PostgreSQL storage, immutable normalized criteria/digest, explicit symbols and daily/weekly timeframe, view tags/columns/sort, historical cutoff, editable/duplicate/re-run/archive UI and exact cross-session restore; pg_market_ci.py tests owner isolation, archive denial, full saved historical-weekly criteria and re-run. Existing browser regression tests saved view controls. Market X-Ray uses the existing shared researchChart with chart selection, keyboard/date control, canonical prefix-only OHLC/volume/horizon/movement evidence, source acquisition timestamps and report hash; test_research_evidence.py and pg_workspace_browser.py exercise prefix invariance, unavailable volume, chart selection and contribution drilldown. Latest stored data is not certified point-in-time data. No live trading or physical device performance claim. Verified implementation count 33/181; tracker publication pending this documentation PR. Other unchecked criteria are unchanged.


## Research acceptance batch (2026-12-05)

Seven candidate items: GB-02-05, GB-02-09, GB-03-15, GB-04-03, GB-04-04, GB-04-07, GB-05-06. Reused Builder indicator implementations for bounded parameterized RSI/ADX/MACD/Bollinger comparisons with explicit warm-up and source evidence; observed-behavior templates and scanner-to-active-Lab selection; independent dock instances with typed inherited/overridden context and isolation; prior-only expanding-window categorical probability reliability, Brier benchmark and marginal Wilson intervals (IID caveat, no predictive guarantee); modeled zero-dividend forward term, selected-point IV term/skew and strike/expiry comparisons with unavailable observed quotes/OI; owner-scoped existing Groww session depth reader, exact contract identity, fresh verified top-of-book checks and conditional quantity-limited spread cost, not executed flow or deeper impact. No order submission, credential changes or provider substitution. Targeted local tests: 17 lab, 18 research, 9 scanner, 4 workspace research (48 total PASS); compileall, JavaScript syntax, diff check and artifact browser fixture PASS. Real PostgreSQL/browser regression and Android exact-head CI pending. No actual broker market-hour proof, calibrated future forecast, or observed full IV surface claimed. Canonical completion count remains 33/181 until acceptance and merge verified.


## Verified research tool acceptance — 2026-12-05

Merged implementation [#180](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/180), main `efc9ec3b93eca4647d2236259f9adeb997f3b5e7`, exact PR head `27011529d6e583f33f290a569120ec5ddbe90478`: [Integrated 47538645097](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47538645097) PASS (Python 3.11/3.13, Mongo recovery, real disposable PostgreSQL, authenticated desk browser); [Android 47538645167](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47538645167) and [push Android 47538641235](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47538641235) PASS. 48 targeted local tests, compile and JS syntax passed; initial full unit failure was the composition allowlist for the added Groww research method, fixed with an explicit owning-module assertion, rerun exact head passed.

- GB-02-05: observed-behavior templates and editable filters use one existing scanner, return match/unknown evidence and acquisition cutoffs; Workspace links to the scanner and explicitly adds matches to the active equity/portfolio Lab. Historical coverage and full strategy occurrence search remain separate items.
- GB-02-09: existing nested editable groups, clone/disable/remove, arithmetic/offset/crossover and daily/weekly controls extended with validated RSI, ADX, MACD and Bollinger parameters using Builder formulas. Unit parity and PostgreSQL/browser checks verify warm-up/unknown handling and editable parameters. Optional AI draft is not represented as implemented.
- GB-03-15: inherited typed selection, per-panel pinned/independent context, evidence headers, load/error/unknown states, stale-generation fences and separate Labs use existing registry, chart and math. Browser duplicate-instance regression verifies one pinned and one following portfolio panel through master removal. Broader project/device acceptance remains GB-03-30.
- GB-04-03: owner-selected Groww saved-session research depth, exact contract matching and fresh verified top-book checks, spread/displayed imbalance and conditional cost to midpoint for quantities covered by quoted top. PostgreSQL RLS and mocked provider tests cover wrong owner/token, stale book and insufficient depth. Executed flow/deeper impact explicitly unavailable; not a real market-hours/provider certification or order permit.
- GB-04-04: empirical probability bins with marginal Wilson uncertainty and chronological expanding prior-only reliability/Brier vs uniform; tests verify no lookahead. Not a calibrated live probability forecast.
- GB-04-07: selected-contract modeled forward curve, same-strike same-side IV term and same-expiry skew comparisons, explicit assumed and inverse-assumed premium inputs, no interpolation or fabricated observed quotes; unit/PG/browser verify the modeled research calculator. Observed synchronized forward/IV data and full options-chain coverage remain unavailable and not certified under GB-05-01.
- GB-05-06: full listed expiry-group counts/paired strikes/gaps and selected-leg strike/moneyness/DTE/price decomposition, assumed IV and signed P&L comparisons; exact catalog and calculator tests, PG/browser checks. Observed premium/OI and live contract data coverage remain separate, not inferred from model values.

Verified research-tool implementation count: 40/181, not a claim of real provider, production deployment, full live data, or physical Android-device certification. Keep all other acceptance items unchanged. Next: audit the existing saved-strategy setup search and exact historical setup-occurrence evidence (GB-02-11/12), then unresolved research workspace acceptance by dependency.


## Market analytics research batch (2026-12-05)

Candidates: GB-04-01/05/08/09/10/11, GB-05-03/04/07 and GB-06-03. Added exact common-date signed price equations, ratios, base-100 comparisons and algebraic inversion; selected-leg same-strike/expiry modeled straddle and signed exposure plots using the existing pricing implementation; bounded reported financial ratios, earnings and strict before/after filing/acquisition replay; explicit cost assumptions and owner-selected fill evidence without invented actual fees; authenticated Groww historical expiry/contract selection and completed-minute candles using the existing verified-account session transport. Historical model-vs-close residuals, OI changes across consecutive minutes, matched CE/PE straddle/parity, selected-strike OI candidate levels and prior-level touch/next-close reversal outcomes are labeled retrospective, not forecasts. The shared numeric plot renderer distinguishes derived/model series from actual candles; no new candle engine, live order or production migration. Missing contracts, OI, observed tick LTP, fees, session/calendar verification and lot/tick evidence remain unavailable. Historical provider contract and OI schema reference: https://groww.in/trade-api/docs/curl/backtesting. Real provider access/entitlement and actual device testing have not been independently exercised. Local targeted tests: 48 pass (17 Lab, 5 workbench, 8 Groww candle, 18 research); two Chromium suites pass with explicitly synthetic fixtures; Python compileall and diff check pass. New real PG financial/equation/cost API checks and fixture browser regression included in Integrated workflow. Exact-head CI and acceptance review required; canonical tracker stays 40/181 until verified.


### Current-main integration

Original #182 exact head 06f793ea9cbe8fc342b236ef25a0c26f11d0d6bc passed Integrated 47544322038 and Android 47544322077/47544315464. Preserve independent main changes, including canonical schedule-based transaction cost and Paper wiring. Workspace hypothetical cost and selected-run adverse slippage reuse the canonical execution cost math; missing statutory components and actual fees remain unknown. Fresh merged-tree CI and acceptance required; no checklist promotion or production trade.

## Verified market research integration — 2026-12-05

Merged [PR #182](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/182) at `222b14449192de15e43baf3dd71cfe94747c496c`; exact tested head `dce1652591b4acf9432e8df36875069047990c0b`, identical Git tree `d5f2720342689d8ec660785914e5590290887791`. [Integrated CI 47547542632](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47547542632) PASS (Python 3.11 and 3.13, mobile Chromium, Mongo recovery, real disposable PostgreSQL integration); [Android CI 47547542649](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47547542649) PASS. Fixed obsolete 18-page mobile assertion to check the exact 17 canonical destinations and exercise the V4 advisor in the single GB AI page. No production deployment or real provider certification.

Accepted research-tool scope:
- GB-04-01: signed market equations, ratios, normalized comparisons and explicit algebraic inversion with exact common-date observations; authenticated Workspace registry, validated assumptions, PostgreSQL API and mobile browser equation recalculation and evidence chart.
- GB-04-09: reported P/E/P/B ratio observations and positive-sample quartile bands, earnings facts and source/acquisition provenance; unit, PostgreSQL and browser evidence. Unknown publication dates and insufficient ratio samples stay unavailable; not predicted valuation targets.
- GB-04-10: retrospective financial-event replay with separate reported publication/acquisition dates, prior close, same-day timing uncertainty and strictly after-event observation series; unit, PostgreSQL and browser evidence. Broader corporate/macro event-source coverage stays in GB-01-08.

The following remain OPEN: GB-04-05 and GB-04-08 (complete end-to-end synthetic/straddle chart and parity-monitor acceptance, including observed quote limitations); GB-05-03/04/07 (real authorized historical contract/OI evidence; completed candle closes are not tick LTP); GB-06-03 (comparative/synthetic/straddle integration into the canonical Advanced Chart Terminal, not only Workspace numeric plots). GB-04-11 was already owner-approved for Paper scope; do not count it twice. No live trade or broker credential changes. Next dependency: complete the remaining chart and derivative acceptance within the existing architecture, and verify authorized provider inputs where necessary.

Current checklist: 44/181 checked, 137 open (41 prior checks including the owner-approved Paper cost item plus three verified research tools). Exact implementation CI is cited above; subsequent main push CI is separate.

## Screener observation identity and receipt hardening — 2026-12-06 candidate

GB-02-12/13: historical transitions now compare the latest observed bar date with the preceding acquisition cutoff rather than requiring the bar date to equal the cutoff. Completed weekly bars and late-acquired daily observations can advance; same-bar revisions cannot be labeled new observations. Unknown prior states remain distinct. `scan_receipts.py` uses canonical JSON SHA-256 for exact bounded input observations and sealed current/historical page and window receipts. The existing authenticated Screener preserves the original scan request across catalog pages/date windows, rejects a mismatched criteria digest, and adds input/page hashes to condition drilldown, CSV and XLSX exports. Hashes identify the evaluated input snapshot, not provider completeness or independent source verification. Added unit, real disposable PostgreSQL and Chromium regression assertions. Prior exact head f294abab2a09b4ccc007c79a59a188524fc15c64 Integrated 47557011027 passed; fresh exact-head CI required for this follow-up. Strategy Library setup mapping, sector coverage, and scoped scan alerts remain open. No new completion ticks, real orders, or deployment; verified main 48/181.
