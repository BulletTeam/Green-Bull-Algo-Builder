# GREEN BULL — MASTER BLUEPRINT / COMPLETION TRACKER

Target architecture agreed in the 2026-12-05 blueprint discussion. This is the canonical feature checklist; [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) retains technical progress and evidence, [AGENTS.md](AGENTS.md) governs development, and [builder/ARCHITECTURE.md](builder/ARCHITECTURE.md) records implementation details.

**Current progress: 29/181 end-to-end items verified against this checklist.** See the completion evidence below.

## Completion rules

- `[ ]` = pending, partial, not independently audited, or blocked. `[x]` = every acceptance condition for that item is verified; append a link to the implementing merged commit/PR, exact CI run, and real/device evidence where necessary.
- Do not tick an item merely because its file, UI, API, test fixture or merged PR exists. Distinguish real data, simulations, unavailable sources and prospective analysis.
- Recheck current main, source, tests and exact-head CI before coding; reuse existing modules. One coherent vertical slice, no duplicated engines, no fake data, no unapproved live order or production migration.
- For each completion, update this file, README, architecture and development status in the same change. Update the count from checked feature items. Reopen any item on regression.
- PostgreSQL is the final database. One GB AI + LLM, one shared chart, one Paper/Live engine. Standalone Strategy Optimizer is excluded. Do not interpret this blueprint as authorization to bypass existing risk or provider gates.
- Work priority after the blueprint request: audit existing Workspace/Instrument Home research and consolidate its five independent engines with evidence; continue other sections by dependency. Preserve existing trading safety gates and the outstanding real-market certification work.

## Scope amendment — 2026-12-05

Added launch disclaimer, unified notifications, market crash/stress protection, and independent 24x7 Master System Observation with bounded self-healing and Admin incident reporting (sections 14–16). Reuse the existing alert, risk, service health, recovery and execution components after source audit; do not create duplicate authorities. These are target requirements, not implemented or certified functionality. Monitoring continues independently of market hours when hosting resources are available.

## Scope amendment — Advanced Screener and modular Workspace (2026-12-05)

User requested Chartink-style advanced search and saved scans, plus direct search using Strategy Library configurations to discover instruments where the setup occurs. Workspace must support stock/instrument, options strategy and stock portfolio research as individually draggable tools opening in docked positions on the same page. The new acceptance criteria GB-02-09 through GB-02-13 and GB-03-14 through GB-03-18 expand the existing Screener and Workspace; no new standalone Strategy Optimizer or duplicate execution, chart or research authority. Desktop drag/drop and mobile tap-to-add are interaction requirements. This amendment records requested target functionality, not completed implementation.

## Workspace Research OS design amendment — 2026-12-05

User clarification: Workspace is a blank-by-default modular research operating environment, not a fixed collection of stock dashboards. All authorized Green Bull engines, calculators, chart, screener, research and advanced tools appear in a searchable Toolbox; only explicitly added tools mount. Equity, options strategy and portfolio Labs are independent of each other; within a Lab all compatible tools inherit its master selection by default, unless explicitly pinned or overridden. Notebook and Excel-like research spreadsheet are first-class draggable tools with typed, permission-checked data links, scenario forks, evidence provenance and saved project state. Optional templates are opt-in. Single canonical engine per capability; no new standalone optimizer or order authority. New GB-03-19–30 criteria specify registry, docking, context bus, scenario lab, notes, spreadsheet, cross-tool datasets, replay, AI copilot, projects/sharing, design/performance and end-to-end acceptance. These are target design decisions, not runtime implementation.

## Workspace Lab master-selection contract — 2026-12-05

Each typed Lab has a persistent top-of-workspace master selector, even when its dock canvas is empty. Stock Lab selects one or more catalog instruments; Portfolio Lab exposes **Add to Portfolio** and selected instrument chips/table with remove, quantity/weight and optional benchmark, keeping actual read-only holdings distinct from research baskets; Options Lab selects underlying, expiry and exact CE/PE strike/contracts from the verified option chain (premium is the observed price, not a contract identifier), with explicit Buy/Sell, lots, hedge roles and optional research entry premium when strategy-level calculations need them. Saved strategy import must resolve its actual contract rules or show unresolved legs. All compatible tools added to that Lab automatically inherit the current selection and update when it changes; newly mounted tools receive the latest context immediately. Portfolio tools consume the entire selected basket; per-instrument charts/indicators present only selected members via a member selector or comparison mode. Options tools consume the selected exact contracts/legs; basket payoff/Greeks aggregate signed quantities while per-contract tools show selected leg data. A tool may explicitly pin a prior snapshot or use a clearly labeled independent research context; no silent substitution, accidental cross-Lab propagation or repeated instrument selection for every tool. Notes/spreadsheets may reference the Lab context through explicit bindings without overwriting user-authored cells/notes. Incompatible tools explain missing inputs or disabled applicability. Every selection change increments a context revision, cancels/discards stale results, reuses authorized subscriptions/caches and refreshes only affected active tools. Save/restore selection, layout and explicit overrides with owner scope. Research selections never modify broker holdings, start a strategy or submit orders. This refines GB-03-15/16/17/20/21/30; no additional checklist item or runtime completion claim.

## Verified starting evidence

- Main baseline: [245baa654b655e91bce6f76fb3ee310fd110212c](https://github.com/BulletTeam/Green-Bull-Algo-Builder/commit/245baa654b655e91bce6f76fb3ee310fd110212c), merge of PR #159. Exact main Integrated workflow 47424308047 and Android workflow 47424308127 succeeded. These are baseline CI, not proof of full blueprint acceptance.
- Existing canonical research modules: [backend/BACKEND_TREE.md](backend/BACKEND_TREE.md), [instrument_research.py](backend/gb_backend/ai/instrument_research.py), [desk_instrument_view.py](backend/gb_backend/web/desk_instrument_view.py). Daily technical and risk research exists; multiple data panels explicitly report unavailable sources.
- Existing legacy navigation still includes Strategy Optimizer: [75_tabs.js](builder/ui/js/75_tabs.js). Remove exposed standalone optimizer through the normal source/rebuild/test process, not by manually editing generated output.
- Existing native broker transports and shared ledger are not certified active supervisor routing for all providers; see the last entries in DEVELOPMENT_STATUS. No real order or physical device certification inferred from CI.
- The initial tracker opened all boxes. The subsequent source audit and individual acceptance records appear below.

## 01 — Central data and database

- [ ] **GB-01-01** — NSE active instrument universe with stable instrument IDs, delistings and exchange metadata.
- [ ] **GB-01-02** — Historical equity OHLCV ingestion (Yahoo Finance), full available coverage, provenance and adjusted/unadjusted distinction.
- [ ] **GB-01-03** — Historical spot/index candles with verified session calendar and gaps.
- [ ] **GB-01-04** — Historical futures price, volume and OI.
- [ ] **GB-01-05** — Dhan expired options history with contract/expiry/strike/lot metadata.
- [ ] **GB-01-06** — Financial statements: income, balance sheet and cash flow with filing dates.
- [ ] **GB-01-07** — Fundamentals, valuation ratios and historical shareholding filings.
- [ ] **GB-01-08** — Corporate actions, earnings, announcements and events.
- [ ] **GB-01-09** — Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.
- [ ] **GB-01-10** — Daily missing-data detection, incremental fetch, retry, pause/resume and low-storage guard.
- [ ] **GB-01-11** — PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.
- [ ] **GB-01-12** — Admin coverage dashboard, Smart Data Inspector, source health and missing/unknown evidence.

## 02 — Market Home, Instrument Home and Screener

- [ ] **GB-02-01** — Market overview: indices, breadth, sectors, watchlists and verified market status.
- [x] **GB-02-02** — Instrument Home compact desktop and responsive mobile with identity, price, source and historical chart.
- [ ] **GB-02-03** — Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.
- [x] **GB-02-04** — Market scanner with reproducible filters, saved criteria and source timestamps.
- [ ] **GB-02-05** — Reverse Market Search Engine in Screener and Workspace; query by observed behavior and return matching instruments with evidence.
- [x] **GB-02-06** — Multi-Dimensional Market Relationship in Instrument Home and Workspace; aligned timestamps, correlation, lead/lag and caveats.
- [x] **GB-02-07** — Historical Market DNA Matching in Instrument Home and Workspace; similarity, sample size, out-of-sample checks and uncertainty.
- [ ] **GB-02-08** — Relative Strength Matrix and comparative instrument/sector analysis.

- [ ] **GB-02-09** — Chartink-style Advanced Search in Screener: visual editable condition rows and nested AND/OR groups, field/indicator/function or number operands, arithmetic expressions, comparison and crossover operators, configurable lookback offsets, timeframes and indicator parameters (including Close, Bollinger Bands, RSI, ADX and MACD); add/clone/disable/remove conditions; optional GB AI prompt-to-filter drafts must be reviewable before execution. Reuse shared strategy/indicator mathematics and validate input; explicitly distinguish unavailable data.
- [ ] **GB-02-10** — Owner-scoped Saved Scans: named reusable searches, editable filters, immutable saved revisions, tags, duplicate/re-run/delete or archive, selected instrument universe and timeframe, columns/sort settings and historical/current mode; restore exact saved criteria across sessions using PostgreSQL. Scan saving is distinct from saving a runnable trading strategy.
- [ ] **GB-02-11** — Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.
- [ ] **GB-02-12** — Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.
- [ ] **GB-02-13** — Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.

## 03 — Workspace: independent research laboratory

- [x] **GB-03-01** — One authenticated responsive Workspace with expandable panels, shared chart, selected instrument, timeframe and evidence context.
- [x] **GB-03-02** — Technical & Trend Genesis Engine: trend/structure, support/resistance, momentum, breakout and indicator mathematics.
- [ ] **GB-03-03** — Fundamental & Financial Engine: statements, valuation, earnings, cash flow, debt, profitability and ownership.
- [ ] **GB-03-04** — Volume & Liquidity Engine: relative volume, volume profile, available order flow/depth, coverage and unknowns.
- [x] **GB-03-05** — Time & Cycle Engine: intraday time distributions, seasonality, cycles and periodicity with sample-size and multiple-testing caveats.
- [x] **GB-03-06** — Volatility & Regime Engine: realized/available implied volatility, expansion/contraction, distributions and regimes.
- [x] **GB-03-07** — Master Research Fusion: combine five independent raw-data engines without using a trading strategy as input.
- [ ] **GB-03-08** — Market Microscope, Market Telescope, Instrument DNA, relationship heatmap and historical timeline.
- [ ] **GB-03-09** — Market X-Ray integrated in Workspace chart with drill-down and evidence provenance.
- [x] **GB-03-10** — Market Movement Decomposition in Workspace; clickable contribution percentages open calculations, evidence, unexplained residual and attribution caveats.
- [ ] **GB-03-11** — Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.
- [ ] **GB-03-12** — Research Library: owner-scoped saved research, immutable evidence snapshot, timestamps, retrieval and selective sharing.
- [x] **GB-03-13** — Research Export Engine: reproducible reports with data sources, methods and uncertainty.

- [ ] **GB-03-14** — Modular Research Workspace, not stock-only: one authenticated Tool Palette/Toolbox containing Stock/Instrument Research, Options Strategy Research, Stock Portfolio Research and existing research/chart tools; drag a chosen tool into an available Workspace dock/slot to open a functional panel on the same page. Support drag/drop placement, moving, resizing, closing, and a tap-to-add/select-slot alternative on touch devices; responsive layout without duplicate engines.
- [ ] **GB-03-15** — Docked research tools inherit the current typed Lab master selection by default, including newly added tools; each has a context header, evidence and loading/error/unknown states. Explicitly pinned or independently overridden tools retain their own context and display that override. No silent propagation across Labs. Multiple tool instances can coexist; reuse canonical chart and data/math engines.
- [ ] **GB-03-16** — Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.
- [ ] **GB-03-17** — Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.
- [ ] **GB-03-18** — User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.

- [ ] **GB-03-19** — Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.
- [ ] **GB-03-20** — Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.
- [ ] **GB-03-21** — Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.
- [ ] **GB-03-22** — Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.
- [ ] **GB-03-23** — Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.
- [ ] **GB-03-24** — Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.
- [ ] **GB-03-25** — Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.
- [ ] **GB-03-26** — Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.
- [ ] **GB-03-27** — GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.
- [ ] **GB-03-28** — Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.
- [ ] **GB-03-29** — Premium responsive Workspace design system: consistent existing Green Bull theme, compact financial tables, contextual tool headers/menus, command palette and keyboard shortcuts, mobile tap-to-add and focus mode, accessible contrast/touch targets, skeleton/loading/empty/stale/error states, lightweight meaningful motion and reduced-motion support; chart/table virtualization, lazy mounting, bounded cache, deduplicated subscriptions and disposal of inactive tools. Measure real desktop/mobile frame time, memory and interaction latency; no fabricated performance claims.
- [ ] **GB-03-30** — End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.

## 04 — Mathematical and market research tools

- [ ] **GB-04-01** — Universal Price Mapping and Market Equation Workbench.
- [ ] **GB-04-02** — Interactive Mathematical Drawing Tools on existing chart.
- [ ] **GB-04-03** — Order Flow and Market Impact Calculator (verified depth/trades or explicitly unavailable).
- [ ] **GB-04-04** — Market Probability Distribution with calibration and uncertainty.
- [ ] **GB-04-05** — Synthetic Instrument and Options Straddle Chart.
- [x] **GB-04-06** — Option Premium Decomposition.
- [ ] **GB-04-07** — Forward Curve, IV Term Structure and Volatility Skew.
- [ ] **GB-04-08** — Options Exposure Map and Put-Call Parity Monitor.
- [ ] **GB-04-09** — Earnings Intelligence and Valuation Band Chart.
- [ ] **GB-04-10** — Market Event Replay.
- [ ] **GB-04-11** — Transaction Cost Engine and Execution Quality Analytics.
- [x] **GB-04-12** — Capital Stress Test.
- [ ] **GB-04-13** — Universal Alert Engine with owner scope and verified trigger evidence.

## 05 — Derivatives and LTP Intelligence

- [ ] **GB-05-01** — Options chain and futures analytics with exact contract identity, expiry, lot, tick and source time.
- [x] **GB-05-02** — LTP Calculator and Reverse LTP Calculator with explicit model assumptions.
- [ ] **GB-05-03** — Options-derived support/resistance and conditional reversal research.
- [ ] **GB-05-04** — Dynamic OI and OI Timeflow.
- [x] **GB-05-05** — Premium decay, Greeks Lab (delta/gamma/theta/vega/rho) and IV Simulator.
- [ ] **GB-05-06** — Strike comparison and expiry intelligence.
- [ ] **GB-05-07** — Historical LTP Replay and calculation-versus-observed accuracy research.
- [x] **GB-05-08** — Multi-leg premium/Greeks calculator.
- [ ] **GB-05-09** — Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.

## 06 — Advanced Chart Terminal

- [ ] **GB-06-01** — One shared chart engine with verified instrument identity, history and live feed.
- [ ] **GB-06-02** — Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.
- [ ] **GB-06-03** — Comparative and synthetic charts, option straddle charts.
- [ ] **GB-06-04** — Volume profile, OI, Greeks and IV overlays when data is available.
- [ ] **GB-06-05** — Market replay, backtest trade visualization and historical data loading.
- [ ] **GB-06-06** — Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.
- [ ] **GB-06-07** — Market X-Ray and GB AI analysis overlays.
- [ ] **GB-06-08** — Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.

- [ ] **GB-06-09** — Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.
- [ ] **GB-06-10** — Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.
- [ ] **GB-06-11** — Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.
- [ ] **GB-06-12** — Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.
- [ ] **GB-06-13** — Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.

**GB-06 implementation evidence (PR #161, merged, partial scope):** Merge `2c7b2f20d419cf0355284de3bce2fd583ac737ed`; exact head `0af2dffe48f875f8b63324519834eed8e9dd1dd8` passed Integrated 47493008253 and Android 47493008321. Existing shared renderer now supports 100 ms bounded diagnostic streaming, stored daily/index-minute projection, preloaded daily history, PostgreSQL owner-scoped timestamp/price drawings, SMA20/50 and optional WebGL with SVG fallback. Full shared history/live/indicator/drawing coverage and measured Android performance remain open.

## 07 — GB AI and memory

- [ ] **GB-07-01** — One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.
- [x] **GB-07-02** — Reuse existing quant, structure, regime, risk, validation, walk-forward and journal components.
- [ ] **GB-07-03** — GB AI Home and contextual access inside Workspace, Instrument Home, chart and strategy analysis.
- [ ] **GB-07-04** — Connect research engines and mathematical tools; show methods, sources and limitations.
- [ ] **GB-07-05** — Chart Vision: accept a clean raw candlestick screenshot without user drawings or indicators.
- [ ] **GB-07-06** — Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.
- [ ] **GB-07-07** — Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.
- [ ] **GB-07-08** — User-scoped memory, chat history, research context, explicit privacy and isolation.
- [ ] **GB-07-09** — LLM/Hey GB interface with owner context and no unauthorized execution or data disclosure.

## 08 — Strategy Studio and Vault

- [ ] **GB-08-01** — Advanced strategy builder supporting equity/index/futures/options where mapped data is available.
- [ ] **GB-08-02** — Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.
- [ ] **GB-08-03** — ATM/ITM/OTM, delta and premium based strike selection.
- [ ] **GB-08-04** — Current/next/selected expiry and cross-expiry legs.
- [ ] **GB-08-05** — Price, indicator, volume, time and nested logical entry/exit rules.
- [ ] **GB-08-06** — Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.
- [ ] **GB-08-07** — Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.
- [ ] **GB-08-08** — Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.
- [x] **GB-08-09** — Saved Strategy Vault/Library with immutable revisions, unique numeric sharing codes and independent private imports.
- [x] **GB-08-10** — Start Paper/Live only from explicitly saved authorized revision, freeze configuration for run; drafts allowed in backtest.
- [x] **GB-08-11** — Remove standalone Strategy Optimizer/Quant Optimizer from navigation and default workflow; no automatic profit-seeking optimization; retain scientific validation and explicit user-directed comparisons.

## 09 — Backtest Analytics

- [ ] **GB-09-01** — Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.
- [ ] **GB-09-02** — Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.
- [ ] **GB-09-03** — Slippage, fees, transaction costs and stress scenarios.
- [x] **GB-09-04** — Daily Trade Details: entry/exit time and price, quantity/lot, leg, partial exits and source.
- [x] **GB-09-05** — Liquidity aggregate counts at top of Daily Trade Details: observed positive, observed zero, unknown; per-entry/exit evidence.
- [x] **GB-09-06** — Liquidity reporting only: no trade removal, resizing or P&L change based on evidence.
- [ ] **GB-09-07** — Historical trade replay and existing Advanced Chart markers.
- [ ] **GB-09-08** — Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.
- [ ] **GB-09-09** — Reproducible report/export, input snapshots and coverage limitations.

## 10 — Paper and Live Trading

- [x] **GB-10-01** — One Trading page with Paper/Live mode selector and shared feature layout.
- [ ] **GB-10-02** — One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.
- [ ] **GB-10-03** — Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.
- [ ] **GB-10-04** — Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.
- [ ] **GB-10-05** — Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.
- [ ] **GB-10-06** — Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.
- [ ] **GB-10-07** — Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.
- [ ] **GB-10-08** — Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.
- [ ] **GB-10-09** — Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.
- [ ] **GB-10-10** — Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.
- [ ] **GB-10-11** — Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.

## 11 — Broker accounts and portfolio

- [ ] **GB-11-01** — Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.
- [ ] **GB-11-02** — Owner-authorized independent account selection with per-strategy overrides; no hardcoded pairing or silent fallback.
- [ ] **GB-11-03** — Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.
- [ ] **GB-11-04** — Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.
- [ ] **GB-11-05** — Dhan account/catalog/feed/portfolio and certified order adapter integration.
- [ ] **GB-11-06** — Upstox account/catalog/feed/portfolio and certified order adapter integration.
- [ ] **GB-11-07** — Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.
- [ ] **GB-11-08** — Groww account/catalog/feed/portfolio and certified order adapter integration.
- [ ] **GB-11-09** — Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.
- [ ] **GB-11-10** — Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.

## 12 — Identity, sharing and administration

- [x] **GB-12-01** — Invite/login/signup, owner/trader/admin permissions and default-private owner isolation.
- [ ] **GB-12-02** — Profile sharing toggle, searchable recipient and category selection with revoke controls.
- [x] **GB-12-03** — Private user research, strategies, runs and AI data isolated; sharing permission tests.
- [ ] **GB-12-04** — Admin Control Centre for community, user permissions, data and broker administration.
- [ ] **GB-12-05** — Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.
- [ ] **GB-12-06** — Full Blind Market Research admin controls and research evidence audit.
- [ ] **GB-12-07** — System health, storage, sync status, execution monitoring and audit logs.
- [ ] **GB-12-08** — Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

## 13 — Frontend, design and release

- [ ] **GB-13-01** — Canonical navigation: Market Home, Instrument Home, Screener, Derivatives Analytics, Workspace, GB AI, Research Library, Strategy Studio, Strategy Vault, Backtest Analytics, Trading Terminal, Portfolio, Profile, Admin Control Centre. Consistent top contextual quick navigation: 4–5 relevant destination shortcuts per page, not a fixed global list; direct Backtest ↔ Builder roundtrip retains draft and result; Chart ↔ Workspace/GB AI retains authorized instrument context; responsive touch/desktop, no hidden or unauthorized destinations, no implicit execution.
- [ ] **GB-13-02** — Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.
- [ ] **GB-13-03** — Institutional dark/emerald visual system, responsive mobile/desktop, purposeful animation, accessible charts and states.
- [ ] **GB-13-04** — Loading, empty, stale, unauthorized, partial and error states; source and evidence labels.
- [ ] **GB-13-05** — Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.
- [x] **GB-13-06** — End-to-end browser tests and full integrated CI on exact source commit.
- [ ] **GB-13-07** — Physical Android/Termux test, authorized data/broker market-hour validation, signed final APK and release provenance.
- [ ] **GB-13-08** — README, ARCHITECTURE, DEVELOPMENT_STATUS and this checklist synchronized for each completed feature.

## 14 — App disclaimer and unified notification centre

- [x] **GB-14-01** — Display a versioned risk disclaimer modal on each fresh app launch, before interactive trading access; clear acknowledgement, market risk, model/backtest limitations, real versus simulated trading and no return guarantee. Acknowledgement must not start, stop or otherwise mutate server-owned runs; retain versioned acknowledgement evidence if required.
- [x] **GB-14-02** — One notification centre with unread badge, timestamp, category, severity, read/unread state, history and deep links to authorized relevant context; responsive Android and desktop UI.
- [ ] **GB-14-03** — Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.
- [ ] **GB-14-04** — Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.
- [ ] **GB-14-05** — Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.
- [ ] **GB-14-06** — User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.

**GB-14 evidence:** PR #162 merged at `04509ba57f50fb3c8152b8247e2aa6afa92c94b0`; exact-head Integrated 47495581598 and Android 47495581610 passed. Fresh Flutter launch risk gate and authenticated in-app notification centre are verified at their specified software scope. Full event-category coverage, Android background delivery, preferences and critical delivery policy remain open. The new Guardian/stress branch adds informational system and market events; combined CI pending.

## 15 — Market fall / crash protection and risk alerts

- [ ] **GB-15-01** — Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.
- [ ] **GB-15-02** — Detect both sudden falls and adverse upside spikes relevant to short exposure; distinguish market-wide, sector, instrument and account-specific risks; label data gaps/staleness separately from genuine market events.
- [ ] **GB-15-03** — Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.
- [ ] **GB-15-04** — Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.
- [ ] **GB-15-05** — Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.
- [ ] **GB-15-06** — Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.

## 16 — Master System Observation / 24x7 Reliability Centre

- [ ] **GB-16-01** — One server-owned independent supervisory service, intended to observe the whole running system 24x7, across app close/logout and trading/non-trading hours; register service heartbeat, liveness/readiness, schedule and dependencies. Detect absent supervisor via independent watchdog and external heartbeat where configured; no promise of uptime when device/network/power is unavailable.
- [ ] **GB-16-02** — Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.
- [ ] **GB-16-03** — Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.
- [ ] **GB-16-04** — Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.
- [ ] **GB-16-05** — Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.
- [ ] **GB-16-06** — Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.
- [ ] **GB-16-07** — Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.
- [ ] **GB-16-08** — Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.
- [ ] **GB-16-09** — Never automatically rewrite production source, deploy unreviewed patches, alter security permissions, delete data, reset ledgers or run destructive migrations. Code defects and uncertain repairs produce an admin incident with proposed patch/evidence for reviewed tests and deployment.
- [ ] **GB-16-10** — Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.
- [ ] **GB-16-11** — Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.
- [ ] **GB-16-12** — Retain observation and incident state across process restarts; use resource-bounded sampling, retention and independent watchdog; test Termux/Android background, Doze, reboot, power/network loss, and external monitor if needed for genuine continuous observation.
- [ ] **GB-16-13** — Fault-injection and integration acceptance: crashed worker, blocked scheduler, database outage, stale feed, disk pressure, token expiry, broker timeout/unknown order, duplicate event, supervisor death and failed recovery; verify safe actions, bounded retries, no order duplication, permissions and admin delivery.

## Workspace acceptance — reviewed and merged

[PR #160](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/160) connects the five research views, PostgreSQL financial facts and shared chart. [Local integration and observed public-market evidence](DEVELOPMENT_STATUS.md#workspace-research-delivery-candidate) include RELIANCE, a sparse instrument, a missing identity and an index-minute fixture. Merged at `34f0429fc5bff9a1ab658576f5167e9977344803`; exact PR-head Integrated 47479776006 and Android 47479776013 passed. Chart integration merged at `2c7b2f20d419cf0355284de3bce2fd583ac737ed`; exact PR-head Integrated 47493008253 and Android 47493008321 passed. The five audited software items below are complete at their stated scope. GB-03-03 remains open for full financial/profitability evidence and GB-03-04 for actual volume-at-price and available verified depth/order-flow integration. No claim of full market data coverage.

**GB-15/16 candidate evidence (PR #163):** Independent host observation, scoped downside/upside stress and historical replay extended with private lock-backed local heartbeat, independent check CLI and opt-in Guardian-only bounded process-exit recovery, fixed market HTTP liveness, five-minute resource history with seven-day telemetry-only retention, daily observed-sample reports and unacknowledged critical reminders, owner-only resource plots/report history, and notification write/poll serialization. Prior head Integrated 47496607924 failed the browser notification read-state assertion; Android 47496607941 passed. Regression corrected; fresh combined CI pending. No additional checkbox ticked. Full external uptime monitor, domain readiness hooks, cross-provider stress verification, hung-worker recovery and trading-safe recovery playbooks remain open. No new real-order authority.

**GB-03/04/08/09 candidate evidence:** Research Evidence Workbench adds arithmetic price decomposition and drilldown, observed horizons and anatomy, non-overlapping DNA matches, matched-interval correlation, empirical return distribution, compatible-period financial ratios, immutable private daily/weekly report library and canonical JSON export. Existing Builder normalization review exposes entry windows, legs and configured rules and flags saved/normalized lot differences. No actual historical strategy backtest, new execution authority, verified market-wide attribution, selective report sharing or full financial coverage claimed. Exact-head CI and merge pending; checklist remains 16/169.

**GB-02 scanner candidate evidence (PR #164):** Nested daily filters, supported shared research indicators, acquisition-time cutoff, catalog-page results and condition drilldown, owner-scoped immutable scans and page CSV integrated. Full universe snapshot, arbitrary indicators/expressions, live/intraday and Strategy Library setup search remain open. Fresh CI pending; no checkbox ticked.

**GB-03 modular Lab candidate evidence (PR #164):** Seven actual tool adapters, independent tabs and master selection, blank canvas, drag/tap docking, weighted observed portfolio calculation, saved-strategy configuration review, plain notes, shared stored charts/metrics and revisioned owner-scoped layout persistence. Combined CI pending; exact contract selection, full toolbox, spreadsheet and wider acceptance remain open.

**Merged PR #164 evidence:** Exact head `f31dcae335db44c8602098d07d362eb23d6ca093` passed Integrated 47505350323 and Android 47505350391, merged at `3c26d928e1fdf87e2cc709bd8236fd75e821cae9`. GB-02-04 basic reproducible stored-data scanner and GB-03-13 reproducible canonical research report export now certified at their stated software scope. Advanced scan, actual derivatives/market-wide coverage and complete modular Lab acceptance remain open.

**Workspace analytics and sheet candidate:** Branch `feat/lab-analytics-sheet` extends the existing dock with listed index contract metadata, user-assumed option model/Greeks/payoff/IV/time sensitivity and intrinsic/time-value panels using shared Builder math, portfolio matched-interval correlation and concentration/stress, bounded editable spreadsheet with safe formulas and selected-member data functions, and persistent cells/option research assumptions. No observed premium or live chain quotes, full spreadsheet or actual broker portfolio coverage claimed; exact combined CI pending.

## Completion evidence log

| Feature ID | Merged commit / PR | Exact CI and relevant runtime evidence | Date |
| --- | --- | --- | --- |
| — | Tracker initialized; no new runtime feature certified | Baseline CI only | 2026-12-05 |
| GB-02-02 | [#44](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/44) | Authenticated Instrument Home, stored close and ISIN, chart pointer, empty catalog, mobile and desktop Chromium in pg_workspace_browser. [Merged-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/46972232342) | 2026-12-05 |
| GB-07-02 | [#53](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/53) | GB AI command dispatch calls the shared quant, structure, regime, risk and validation implementations. PostgreSQL command, walk-forward and saved journal/scorecard probes exercise them. [Merged-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47035251870) | 2026-12-05 |
| GB-08-09 | [#133](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/133) | Immutable revisions, numeric codes, public visibility, independent private imports, owner isolation and revocation in pg_workspace_ci and pg_workspace_browser. [Merged-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47322962999) | 2026-12-05 |
| GB-08-10 | [#157](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/157) | Authenticated Paper/Live starts resolve active saved revisions and lock before checkpoint creation. Local Paper resolves the saved owner item. Draft backtests use the existing evaluator. Archive and payload rejection exercised by pg_workspace_ci and the Paper owner tests. [Merged-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47407856677) | 2026-12-05 |
| GB-09-04 | [#72](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/72) | Single-leg and basket event rows include entry, exit, partial or mark, quantities, lots, time, price and historical evidence. Chromium exercises both renderers. [Merged-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47087718326) | 2026-12-05 |
| GB-09-05 | [#73](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/73) | Daily Trade Details totals and individual event evidence. Chromium verifies eight trades across all three categories including mixed baskets. [Merged-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47088454071) | 2026-12-05 |
| GB-09-06 | [#73](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/73) | Single-leg and basket evaluators attach historical evidence to calculated results. Chromium verifies input trades including net values survive report generation intact. [Merged-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47088454071) | 2026-12-05 |
| GB-10-01 | [#157](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/157) | The signed-in Trading panel selects Paper/Live on the same layout. Browser tests exercise both modes and account-specific controls. [Merged-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47407856677) | 2026-12-05 |
| GB-13-06 | [#159](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/159) | Integrated workflow including both Python versions, Chromium, PostgreSQL and legacy recovery at source commit 245baa6. Later main edits through c1a4956 change documentation only. [Merged-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47424308047) | 2026-12-05 |
| GB-03-01 | [#160](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/160) / [#161](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/161) | Authenticated daily/weekly/index Workspace, six expandable evidence panels, shared stored chart, 390/1366 px Chromium and context/unknown-data checks. [Integrated exact-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47493008253), [merged-head Integrated](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47494794160) | 2026-12-05 |
| GB-03-02 | [#160](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/160) / [#161](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/161) | Technical trend, prior support/resistance and breakout, momentum, shared SMA/RSI and log-slope calculations; source-level unit and real PostgreSQL API tests. [Integrated exact-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47493008253), [merged-head Integrated](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47494794160) | 2026-12-05 |
| GB-03-05 | [#160](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/160) / [#161](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/161) | IST intraday half-hour return buckets, daily/weekly seasonality and paired-return autocorrelation with observed sample counts, gap and multiple-comparison caveats; boundaries and flat/missing data tested. [Integrated exact-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47493008253), [merged-head Integrated](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47494794160) | 2026-12-05 |
| GB-03-06 | [#160](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/160) / [#161](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/161) | Realized volatility, range ratios, historical distribution and regime calculation; implied volatility explicitly unavailable rather than fabricated. Sample and regime tests. [Integrated exact-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47493008253), [merged-head Integrated](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47494794160) | 2026-12-05 |
| GB-03-07 | [#160](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/160) / [#161](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/161) | Five independent observed-data readings fused without strategy input; available/unknown separation and price-volume/regime conclusions; five-reading and sparse-sample tests, disposable RELIANCE evidence recorded in DEVELOPMENT_STATUS. [Integrated exact-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47493008253), [merged-head Integrated](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47494794160) | 2026-12-05 |
| GB-14-01 | [#162](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/162) | Versioned Flutter fresh-launch modal gates both launch paths, no server effects; widget cold-launch/back/barrier and launch tests; [Android exact-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47495581610) | 2026-12-05 |
| GB-14-02 | [#162](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/162) | Responsive authenticated notice list, unread badge, severity/category/time/mode, persistent read/unread, cursor history and authorized run link; PostgreSQL owner isolation and browser tests [Integrated exact-head CI](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47495581598) | 2026-12-05 |

| GB-02-04 | [#164](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/164) | Nested reproducible shared-math daily criteria, immutable owner-scoped saved scans, source timestamps and condition evidence, SQL/HTTP and browser regressions; [Integrated exact-head](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47505350323) | 2026-12-05 |
| GB-03-13 | [#164](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/164) | Server-computed immutable research reports with canonical SHA-256 and original JSON bytes, provenance/limitations, exact retrieval validation and JSON export; [Integrated exact-head](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47505350323) | 2026-12-05 |

## System-wide master pre-processing and performance contract — 2026-12-05

User requirement: the pre-processing engine spans ALL Green Bull domains, not just charts; overall system responsiveness depends on this shared performance layer. Extend existing GB-13-05, GB-01-11, GB-06-09/13 and GB-03-29, without adding checklist items or parallel engines.

- Reuse normalized PostgreSQL source-of-truth, MarketDataEngine, canonical indicator/math/strategy implementations and existing domain caches. A shared dependency scheduler and typed, versioned prepared-data interfaces must serve chart/timeframes, Screener, instrument/financial research, Workspace/notes/sheets, strategy validation/Builder, backtest, Options/Greeks/payoff, portfolio/risk, Paper/Live and GB AI; do not recalculate the same authorized input independently per page.
- Separate ingestion normalization, reusable numerical preprocessing, request-specific computation, rendering and execution. Precompute common studies and authorized market snapshots incrementally on changed source revisions; lazy-load uncommon combinations and historical ranges. Cache keys include provider/account and entitlement or authorized shared-data scope, instrument/contract, timeframe/session, source revision/acquisition cutoff, method and parameters; private strategy/portfolio/user artifacts additionally owner/revision scoped. Enforce authorization on every read, including warm hits; invalidate on revocation, corrections, expiry, data/session changes and method revisions. Never cache credentials.
- Deduplicate in-flight work/subscriptions; use bounded memory/disk/CPU budgets, admission/backpressure, cancellation/generation fencing, LRU/TTL and dependency-aware invalidation. Foreground demand and feed/risk/strategy events take precedence over speculative preloading and research/backtest background work. Preload only likely permitted next views and active Lab dependencies with limits; inactive tools do not mount or poll. Use read-only prepared arrays/snapshots; do not precompute arbitrary strategy combinations or the whole options universe blindly.
- Preserve exact historical as-of/point-in-time semantics and missing-data states; no look-ahead, silent interpolation, stale-as-current prices, cross-user leakage or fabricated data. Research/UI may display explicitly labeled last-known evidence; live strategy evaluation and risk/order gates must consume verified current inputs and fail closed when stale/unavailable. Never delay order/risk processing for UI batching or reuse a research cache as executable authority. Paper and Live still share identical strategy math; adapters differ only in execution.
- Instrument with per-domain cold/warm latency (p50/p95/p99), cache hit/miss/invalidation and duplicate-work counters, queue lag, ingestion-to-ready/render age, memory/CPU/storage, dropped/cancelled work and feed/risk lag; expose owner-authorized operational metrics via existing Guardian/Admin. Verify parity with uncached canonical results, corrections, concurrent users, permission changes, restart, backtest no-look-ahead, bounded memory and physical Termux/Android under simultaneous chart/scanner/backtest/trading workloads. Set measured performance budgets from actual device evidence; no fabricated speed/FPS claims.

Existing MarketDataEngine, shared chart renderer, scanner and Lab request cache are foundations, not proof of system-wide completion. This is an architecture/acceptance clarification only; no new runtime engine, migration, benchmark or completed checkbox is claimed.

## Intelligent viewport-aware predictive loading — 2026-12-05

User clarification of GB-13-05 and the system-wide pre-processing contract: Green Bull must feel like an already-running terminal, not a sequence of freshly loaded web pages. From opening the login screen, prepare the authorized-independent app shell, local UI modules, navigation graph, fonts/icons, layout templates and renderer code. Once authentication and permissions are established, warm the Dashboard, its clickable destinations, every authorized menu-page shell and the four/five page-specific Quick Navigation destinations. Begin with the Dashboard's actual ready-to-render data and the first visible portions of likely next pages. Do not prefetch private content or broker credentials before authentication.

- Use a shared, permission-aware route/dependency graph, persistent app shell and lightweight reusable route views. Keep frequently visited views and their valid state warm; navigation immediately reveals the prepared view instead of reconstructing it or blocking on a fresh request. Preserve selected instrument, strategy draft, backtest result, scroll position and Lab context where applicable. Canonical routing must work across the existing Builder and authenticated Desk surfaces, including Android; do not bypass security boundaries to achieve speed.
- Predict and schedule from current viewport visibility (including scroll), near-viewport elements, actual clickable actions, open menu/dropdown, pointer hover/focus, touch intent, recent navigation and Lab selection. As the user moves, warm the next visible actionable destinations and their first-screen data/calculations; refresh priorities and cancel or demote abandoned predictions. Do not wait until the tap to begin all work. Prioritize first-screen readiness, followed by lower content and likely next destinations during idle time.
- Separate route shell readiness, first-screen data readiness, heavy renderer warm-up and background data freshness. Preload lightweight UI for all authorized routes, but do not mount every heavy chart, backtest, Workspace tool or subscription concurrently. Bounded shared caches, deduplicated in-flight requests, adaptive concurrency, measured Termux RAM/CPU/thermal/storage/network budgets and eviction keep the application responsive. On poor resources reduce speculative depth first; live feed, signal, risk and actual foreground work must not be starved. Preload only read-only data and computation; never start strategy runs, order actions, costly full backtests, AI generations or mutations merely because a route is visible.
- Target: warmed normal navigation has no full-screen loading interstitial, no blocking network roundtrip and no unnecessary remount; first visual response starts by the next display frame where supported. Aim for smooth 60 FPS on 60 Hz hardware (approximately 16.7 ms frame budget); measure cold launch, login-to-dashboard ready, tap-to-first-paint, tap-to-usable-content, warm route-hit ratio, scroll/frame jank and p50/p95/p99 across authorized menu and shortcut routes on actual desktop and Android/Termux. Frame rate is distinct from data fetch speed. A genuinely cold, unavailable, revoked, stale or network-dependent result must retain a responsive shell with honest local status, never fabricated ready/live data. A stale cache is not execution authority.
- Acceptance: demonstrate login → dashboard → visible tile → destination → related shortcut and menu navigation across domains, scrolling-triggered warming, fast repeated route switches without losing state, bounded memory under prolonged mixed workload, authorization isolation, logout/revocation cleanup, cold/miss/offline degradation and no accidental side effects. Validate actual device frame timing and resource usage before marking GB-13-05 complete.

This clarifies existing requirements; no new checklist item, runtime implementation, or measured 60 FPS claim.

## Navigation repair and shared prepared mathematics — 2026-12-05 candidate

Repo audit: main c50eecec17738026eff2356fe08efd02d7073b74, 18/181 verified checklist entries, #160–165 merged, #166 open. Enumerated visible branches and recent PRs; no additional newer remote Codex/Claude changes found. Local/unpushed work cannot be inspected from this connector. Prior #166 Integrated run 47507622693 failed because mobile bottom nav intercepted the Backtest → Builder shortcut; Android 47507622812 passed. Place Builder shortcuts inside the existing sticky header rather than a separately constrained sticky child, use immediate scroll reset, and synchronize source/generated output by exact substitution. Canonical rebuild and browser rerun are required.

Initial system-wide preprocessing implementation: bounded process-local content-addressed public stored-market math cache (128 entries, 8 MiB serialized result payload, up to four tracked in-flight keys; excess work bypasses rather than implying a global concurrency limit). Reuse daily metrics between Scanner and instrument/portfolio/sheet research, chart SMA series and daily/weekly Workspace analysis keyed by exact source/provenance, calculation version, timeframe/window and evaluation day. Each request still authenticates and reads current PostgreSQL evidence; no cache hit substitutes for authorization or source freshness. JSON copies isolate callers; changed data naturally changes keys; LRU evicts old entries. Single-flight deduplication, exception recovery, bounded retention and aggregate owner-only Guardian diagnostics added. Concurrent login history/import reads avoid one serial wait. No credentials, private account cache, live signals, order path, speculative trading, or production schema change. This is only a first shared math/read optimization, not full viewport prefetch, incremental tick processing, cross-surface cache scheduler or measured 60 FPS. Fresh CI pending; no new acceptance checkbox ticked.

Integration base `26de51e015599cad0491c5a80cc4d8a141ad9750` preserves Claude's dynamic historical strike lookup fix and GB AI label reconciliation. GB-07-01 remains open; naming is not engine consolidation. Fresh combined CI required.


## GB-13 contextual shortcut hit-testing correction — 2026-12-05 candidate

PR #167 head `a92c76a013b7d59d3a8e235fcac8273aec78f68b` Integrated run 47510930074 failed Mobile Chromium at the real Backtest → Builder shortcut click: `#bnav` intercepted the pointer. PostgreSQL integration and Python 3.13 offline jobs passed. Root cause identified in existing unscoped `nav` mobile/desktop layout rules: the nested shortcut `<nav>` inherited fixed global-navigation positioning. Keep the semantic navigation landmark using a scoped `div[role=navigation]` with the existing ID, layout and click handlers; no changes to strategy draft/results or execution. Source template changed; generated HTML and Python reconstructed with existing embedded CSS/JS blocks and Python template, after verifying exact equality of the preceding generated artifacts. Added real first-button hit-testing and fixed-position regression assertions for tested routes at 360px touch and 1280px desktop; existing real roundtrip click remains. Local git clone blocked by DNS; canonical full rebuild and exact-head CI still required. No device FPS claim, no new checklist tick, no production change.


## Consolidated research completion batch — 2026-12-05

PR #167 merged at 0792a1dfb54ffd30e764281b9c9cbd2ae7e398dc; exact head 56f600a6953b28feeb3f3dead24221de84fdb25a passed Integrated 47513149963 and Android 47513150087. Desktop shortcut occlusion corrected by measuring header height and moving the fixed sidebar below it; all existing Builder routes and shortcut hit-testing passed. GB-08-11 verified at navigation/default workflow scope: standalone tune route removed, old route redirects to Backtest Results, explicit selected-index unchanged-strategy comparison retained; existing scientific validation remains. No production optimizer enabled.

GB-03-10 verified on merged #164 head f31dcae335db44c8602098d07d362eb23d6ca093, Integrated 47505350323 and Android 47505350391: arithmetic movement decomposition, clickable components, original source/observations, residual, caveats and real browser dialog. GB-12-01 verified by current exact-head #167 integrated job: pg_identity_ci.py exercises owner-only administration, trader/researcher invite, signup/login, single-use/expiry/races, secure cookies, deactivation, logout, and default-private notes; pg_runtime_ci.py verifies default-deny isolation. Administrator is the owner role, not a new separately privileged role. GB-12-03 verified at existing private storage and authorized sharing scope: pg_runtime_ci.py AI chat isolation, pg_market_ci.py private report/layout/scan/journal cross-owner denial, pg_workspace_ci.py strategy revision and run-share recipient authorization/revocation, and authenticated browser owner switching. These checks certify the existing isolation, not a claim that all future sharing features or a single AI interface are complete. Proposed tracker 22/181; main remains 18/181 until this batch merges.

Rebases the existing #168/#169 code changes on merged #167 without recreating their engines. Existing instrument links warm one read-only daily historical research request on hover, focus or touch intent; two slots, four-second TTL, exact symbol/exchange/session, foreground retry, logout cancellation including consumed in-flight warm requests, no private credential/feed/order speculation. Existing Options Lab adds signed rho, assumed entry residual, forward/reverse price and IV calculation with bounded canonical pricing, unavailable reasons and explicit assumptions. Browser tests cover warm reuse, fresh refresh, premium inversion display, all five Greeks, IV and decay scenario panels. #169 prior Integrated 47513480282 failed the old Builder label assertion (PostgreSQL passed); base #167 contains the verified label and shortcut fixes. New exact-head Integrated and Android CI required. GB-04-06 and GB-05-02/05/08 remain open until audited on this batch. No physical-device benchmark, production change, live order or full predictive loading certification.


## Research dock completion batch — 2026-12-05 candidate

Based on #170 exact head 12c2753903986a7aa9bddcc4ac68cfbc60d958de, whose Integrated 47514078961 passed all offline, PostgreSQL and browser tests; Android 47514079026 was still running when this batch was prepared. Existing calculator acceptance evidence covers GB-04-06 (premium intrinsic/time value and assumptions), GB-05-02 (forward/reverse price), GB-05-05 (five Greeks, IV and decay scenario), GB-05-08 (signed multi-leg calculations). The new batch extends those existing calculators with signed premium totals, mixed CE/PE and quantity tests, same-strike/expiry hypothetical straddle and put-call parity, selected-position exposure and theoretical forward. Ambiguous/missing pairs explicitly unavailable; no observed market parity, exchange OI or executable arbitrage claim. The existing authenticated toolbox adds exposure/parity adapters, selectable touch insertion slot and precise options master-context labels. Existing layout validator accepts only the new allowlisted tools; no schema change. PG and browser regressions added. Fresh exact-head Integrated and Android CI required; no new checklist ticks in this batch until predecessor merge and exact test evidence are confirmed. Full GB-04-05/07/08, GB-03-14/15 and device acceptance remain open.


## Verified calculator acceptance from merged #170 — 2026-12-05

#170 merged at 0f514833a50c1ac27c441a380acd52cbee570c52. Exact head 12c2753903986a7aa9bddcc4ac68cfbc60d958de passed [Integrated 47514078961](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47514078961) and [Android 47514079026](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47514079026). GB-04-06 model premium decomposition (intrinsic and residual, model versus assumed entry), GB-05-02 canonical forward and reverse model LTP with explicit assumptions and unreachable-target rejection, GB-05-05 signed five Greeks, IV and elapsed-day scenarios, and GB-05-08 multi-leg quantity-signed premium/Greeks are verified at research-calculator scope. Evidence: test_lab_analytics_sheet.PricingTests call/put roundtrip and signed offset tests; pg_market_ci authenticated model API offsetting legs and mixed-expiry tests; pg_workspace_browser real authenticated premium/Greek/IV/decay panels. No observed market quote or executable pricing claim. Proposed 26/181 after this tracker batch merges; actual main 22/181. New selected exposure and parity tools still require fresh CI and do not certify market-wide or observed derivatives features.


## Comparative research and capital-stress batch — 2026-12-05 candidate

GB-02-06/07/08, GB-03-08/14 and GB-04-12: reuse existing Workspace relationship and pattern engines, add contiguous matched-interval lag calculations, relative returns, pair correlation heatmap, fixed chronological retrospective DNA holdouts with prior-only candidates and baseline errors, and on-demand Instrument Home pattern/peer views through existing authorized endpoints. No predictive or verified point-in-time claim; missing/gapped pairs remain unavailable. Method/cache version bumped. Portfolio stress panel scales existing normalized scenarios into explicit INR capital and invested fraction; no leverage, margin, liquidation, actual holdings or trading effect. Added desktop drag/drop regression, existing touch slots retained. Test fixtures cover gaps, relative returns, chronological cutoff, capital calculation and instrument navigation. No production migrations or new execution path. Fresh exact-head CI required; no new completion ticks before verification.


## Dependency-first execution tree and active regression — 2026-12-05

Added [EXECUTION_TREE.md](EXECUTION_TREE.md), based on the complete recursive repository path inventory and the current 181-item Blueprint. It assigns every feature once to four coordinated dependency batches, identifies existing source/UI/API/persistence/test ownership and external gates. Baseline 26/181 remains unchanged. #172 Integrated 47515073522 failed real browser pointer interaction after research tables opened; bounded table scrolling, explicit desktop grid region and mobile ticket stacking are repaired with actual hit-testing regression. New CI required. Four batches are coordinated implementation groups, not a four-turn production guarantee.


## Workspace context and named projects batch — 2026-12-05 candidate

#172 merged at ad9b5cc46f10227631bfa2ab7516873a350f8385 after exact head 49255894379a1c832a435caafa1dc02cfc4ec838 passed Integrated 47515699991 and Android 47515699996. Its comparative research, DNA holdouts and capital stress regression is closed. This batch GB-03-14/15/18/20/21/28 builds on the existing Lab engine and layout validator: explicit selection pin, replace with current master or follow again; pinned context persists with strict typed validation and reauthorization of every saved strategy reference; independent model and market-data contexts, no order path. Collapse/focus unmount hidden chart/math panels. Context groups reuse exact selected stored research responses for at most 15s, eight entries, sequential bounded requests with cancellation and session/render fences. Named projects are independent PostgreSQL records, up to 12 per owner, optimistic revision, unique names, maximum 32KiB stored payload, FORCE RLS, no delete grants; existing default layout remains intact. core_033 migration and HEADS updated for development tests only. Unit, PostgreSQL HTTP and desktop/mobile browser regressions included. New CI and exact acceptance audit required. Named linked groups, arbitrary panel overrides, snapshots, project collaboration/history and physical device tests remain open; no new production migration, broker action or completion count claimed.


## Merged comparative acceptance and project request boundary — 2026-12-05

Verified #172 (merged ad9b5cc46f10227631bfa2ab7516873a350f8385, exact head 49255894379a1c832a435caafa1dc02cfc4ec838, Integrated 47515699991 and Android 47515699996 both successful): GB-02-06 exact observed interval relationships with contiguous lead/lag and sample counts in both Instrument Home and Workspace; GB-02-07 historical five-return DNA with chronological disjoint holdouts, prior-only candidate outcomes, prior-mean baseline and explicit non-predictive limitations in both views; GB-04-12 hypothetical capital stress with invested fraction and INR before/after values, tested through the browser (not leverage/margin/liquidation or real holdings). Evidence: test_research_evidence.py, pg_market_ci.py, pg_workspace_browser.py; no verified point-in-time or actual market performance claim. Candidate tracker 29/181, main 26/181 until the tracker batch merges. Named project save alone has bounded 32 KiB HTTP body, ordinary endpoints retain 8 KiB; persisted layout limit remains 32 KiB with tighter input cap. Large-layout, isolation, stale revision, collapse/focus, move and correlation heatmap regression added. No additional feature ticks until exact new-head CI and audit.
