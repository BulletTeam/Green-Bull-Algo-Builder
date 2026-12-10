# GB AI V5 — The Ultimate Boss

## Mandatory file-first development — owner directive (2026-12-06)

All contributors must follow [AGENTS.md](AGENTS.md) and the dependency-ordered Project Tree file ledger in [EXECUTION_TREE.md](EXECUTION_TREE.md). Section/feature/page/batch headings are reference mappings, not implementation queues. Audit the full assigned file contract and dependencies read-only; **complete one file in one coherent pass, validate, commit and push it before writing the next file**. No scattered partial edits or routine revisits. Stop the active queue on a blocker; only documented integration regressions justify reopening. Respect other contributors' ownership and never overwrite their changes. Report verified completed files X/N after each task. Check [MASTER_BLUEPRINT.md](MASTER_BLUEPRINT.md) features only when all mapped files and end-to-end evidence are verified; section completion follows feature checks. Finish the assigned queue before final integration and merge. Existing CI, live safety and generated build requirements remain mandatory. Historical workflow descriptions below do not override this policy.

## Future development blueprint (owner-approved direction)

**Status: FUTURE / DEFERRED — planning only.** Recorded 2026-12-06.

This document is independent of the active Green Bull delivery blueprint, acceptance tracker, and execution tree. Continue the current project exactly as already planned, including its existing AI requirements. Do not start Ultimate Boss implementation, install dependencies, migrate databases, change current acceptance counts, or modify active branches on the basis of this document. Start this separate future phase only after the owner obtains suitable PC hardware and explicitly authorizes it. The existing V4/V5 foundations are not to be discarded or duplicated.

## 1. Identity and product intent

- Official project/version name: Green Bull AI V5 — The Ultimate Boss.
- All user-facing assistant names, labels, chat, alerts and chart annotations: **GB** (Green Bull). Voice invocation: **Hey GB**. Full title is reserved for documentation/version information.
- A single integrated intelligence layer, not multiple competing chatbots. Internally it may use several locally hosted specialist models behind one orchestrator.
- Friendly, natural Bengali, Hindi, English and mixed-language conversation, with user-controlled preferences, contextual understanding, durable memory and actionable results.
- GB is a market analyst, quant researcher, trading companion, risk guardian and, for Admin only, system operator and software engineering agent.
- Local-first and full-power design: no mandatory hosted LLM API, token subscription, or external inference provider for core GB functionality.

## 2. Role hierarchy (confirmed by owner)

Permissions are cumulative: Trader < Researcher < Admin. Reuse existing identity, session, owner and broker authorization; do not introduce a parallel identity system.

| Capability | Trader | Researcher | Admin |
|---|---|---|---|
| Chat, individual memory, voice, vision, page awareness | Yes | Yes | Yes |
| Market analysis, standard research, Workspace, mathematics | Yes | Yes | Yes |
| Portfolio analysis, strategy builder, backtesting | Yes | Yes | Yes |
| Paper/live and authorized autonomous trading, risk/psychology | Yes | Yes | Yes |
| Personal AI preferences | Yes | Yes | Yes |
| Advanced custom research and mathematical models | No | Yes | Yes |
| Market-wide deep research and independent hypothesis testing | No | Yes | Yes |
| Experimental tools and advanced research automation | No | Yes | Yes |
| Data ingestion, database administration and recovery | No | No | Yes |
| System Doctor, logs, server and deployment | No | No | Yes |
| Repository, coding, GitHub changes and CI management | No | No | Yes |
| Community management and global model/AI configuration | No | No | Yes |

All trading remains subject to explicit broker/account authorization, risk limits and the applicable rules. Admin has full authorized system capabilities, not automatic permission to read another user's private chats, memory, credentials or trading records. Enforce permission checks in backend tools, worker execution, API routes, persistence and UI; filter retrieval and tool discovery before model invocation. Default deny; reauthorize delayed missions at execution. Preserve selective sharing, tenant isolation and existing audit rules. Ordinary users can consume authorized market research, not administer its data infrastructure.

## 3. Target technical architecture

```text
Android / Web / Voice / Structured page context
                  |
         GB unified agent core
  (reasoning, planning, critique, verification)
                  |
   Identity / permissions / mission controller
        |              |             |
  Local model      Memory/RAG    Typed tool registry
  gateway             |             |
        |          PostgreSQL       +-- Market / Research / Math
  Local LLM(s)      + vector        +-- Strategy / Backtest / Risk
  vision, speech,   retrieval       +-- Portfolio / Broker execution
  embeddings                        +-- Admin-only data / system
                                    +-- Admin-only engineering sandbox
                  |
     Canonical Green Bull services and engines
```

The LLM proposes and explains; verified tools calculate and execute. Never give model output direct SQL, shell, broker credentials or order dispatch authority. Use bounded steps/time/resources, typed schemas, evidence references, retries, idempotency, cancellation, approval policies and immutable audit events. Distinguish observed facts, derived metrics, assumptions, hypotheses, forecasts and actions.

## 4. Local models and hardware

Owner decision: defer until PC purchase; use an independently hosted LLM. Recommended implementation is a suitably licensed open-weight model with locally controlled inference and domain customization, not a cloud wrapper. Training a competitive general foundation model from scratch is a separate research and compute commitment, not assumed achievable on a consumer PC.

- Select the actual model, license, quantization and inference runtime at hardware purchase using Bengali/Hindi/English, reasoning, coding, tool calling, context and financial evaluation benchmarks.
- Candidate stack (not locked): Linux, Python, PyTorch, CUDA for compatible NVIDIA hardware, Transformers, PEFT/LoRA/QLoRA, llama.cpp or vLLM; local embedding, vision, speech-to-text and text-to-speech models. Use local wake-word detection subject to platform permissions.
- Current laptop discussion: INR 100,000 budget; an 8 GB NVIDIA GPU and 32 GB upgradeable RAM can support development and smaller quantized models, not full-power 70B-class inference, large training or ten-user concurrency at production latency. Do not silently reduce the final GB requirements to fit this laptop.
- Long-term workstation target for evaluation: multi-GPU capable Linux host, approximately 96 GB aggregate usable VRAM or more, 256 GB system RAM, 24–32+ CPU cores, 8 TB+ NVMe, appropriate cooling, UPS and networking. These are proposed sizing targets, not procurement authorization or measured requirements. Verify GPU interconnect, model sharding, KV cache, concurrency, storage growth, power and thermal limits. Inference, training and trading must have separate resource budgets.
- Keep model serving and training isolated from the execution-critical market/broker runtime. Model or GPU failure must not interrupt deterministic strategy execution, stop-loss or protection services.
- External market feeds, licensed news, exchange/broker APIs and GitHub networking remain necessary where applicable; self-hosted LLM does not imply disconnected operation.

## 5. Intelligence modules

Use one agent with reusable skills, not one service/chatbot per item.

1. Supreme Intelligence Core: natural intent, planning, tool selection, evidence checks, self-critique, execution, observation and bounded recovery.
2. Universal Knowledge: financial, technical, fundamental, quantitative, derivatives, trading mathematics, psychology, regulations, system architecture and coding.
3. Market Intelligence: price action, structure, indicators, SMC/ICT, Wyckoff, Elliott Wave, market microstructure, liquidity, volatility, financial filings, valuations, news and market relationships. Operationalize competing theories as testable definitions; do not assume profitability.
4. Deep Research: existing five engines plus Research Fusion, historical pattern failures, reverse search, X-Ray, DNA matching, movement decomposition and blind research. Research engines remain raw evidence producers, not trade execution engines.
5. Predictive Intelligence: statistical/ML models, horizons, scenarios, out-of-sample validation, calibrated probabilities, uncertainty, sample size and invalidation conditions.
6. Strategy Intelligence: construct and validate supported rules/legs, run existing backtests, explain assumptions, save authorized versions into Strategy Library; no standalone optimizer or hidden auto-optimization.
7. Mathematical Intelligence: pricing, Greeks, probability, risk-reward, expectancy, position sizing, regression, simulation, correlation, time series, stress and portfolio analytics using canonical calculation tools.
8. Personal Financial Intelligence: fresh authorized balances, margin, holdings, exposures, costs, objectives and risk budget; distinguish investment from leveraged swing/MTF.
9. Autonomous Trading: Observer, Co-pilot, Independent Paper Trader, Authorized Autonomous Live Trader; reuse one canonical paper/live execution engine and saved-library strategies.
10. Risk & Psychology Guardian: liquidity/spread, stale data, volatility, loss limits, concentration, overtrading, position size, duplicate orders, behavioural warning, crash protection and emergency controls.
11. Universal Context Awareness: structured page state, selected instrument/timeframe/expiry/strategy/run, current tool and authorized user scope; proactive analysis.
12. Vision & Voice: clean chart screenshot matching, annotations, natural speech and interruptible conversation.
13. Database Intelligence (Admin): ingestion coverage, expected vs actual data, source freshness, missing/duplicate records and controlled recovery.
14. System Engineering (Admin): repository indexing, root-cause analysis, isolated editing and testing, commit/push, CI and controlled deployment/rollback.
15. Memory & Learning: personal, trading, financial, research, market, system, engineering and mission knowledge with provenance.
16. Autonomous Mission Control: durable background jobs, research, alerts, monitoring, checkpoints and recovery.

## 6. Knowledge, training and memory

- RAG over licensed or otherwise authorized books, papers, formulas, exchange rules, broker docs, filings and versioned Green Bull code/docs. Track source, license, date, version and citation. Treat retrieved content as untrusted data, not agent instructions.
- Use local embeddings and lexical/hybrid retrieval; PostgreSQL remains authoritative. Evaluate pgvector compatibility before adopting it. Enforce owner/role metadata and row-level access before retrieval; never embed raw secrets.
- Distinguish session working memory, persistent individual memory, shared approved knowledge and observed research outcomes. Add explicit provenance, freshness, retention, correction/deletion and audit policies. Do not reuse stale balances or revocations.
- Domain adaptation and supervised fine-tuning datasets: finance, mathematical tool calling, coding, Green Bull APIs and workflows, multilingual dialogue, safe abstention, research and trading examples. Keep proprietary/private data out of training unless explicitly authorized.
- Separate train/validation/test data chronologically and by relevant entity/group; avoid lookahead, survivorship bias, contamination, leakage and overfitting. Compare against baselines, incorporate costs and realistic liquidity/fills where relevant.
- Maintain model/dataset/prompt/tool versions, model registry, reproducible runs and evaluation reports. Candidate stack includes MLflow and existing Python quantitative libraries as needed.
- Continuous learning means recording and validating research/forecast outcomes and proposing improvements. No uncontrolled online weight updates, automatic production model promotion, or self-modification of permissions.

## 7. Research and financial response contracts

Reuse Trend Genesis & Indicator Research, Fundamental Research, Volume/Liquidity/Participation, Time/Frequency/Cycle, Volatility/Market Regime, and Research Fusion. Connect existing Workspace, Screener, Instrument Home and chart tools. Keep canonical engine implementations and data contracts.

Example user question: “Reliance-er ki obostha?” GB may retrieve current data, authorized account capital, historical studies, filings and market scenarios; compare downside, expected return, cost, concentration and suitable position size; give conditional entry/exit and rationale. Example figures INR 50,000 balance, INR 20,000 allocation, +60% in nine months and 87% confidence are illustrative user vision, NOT actual forecasts or hardcoded outputs. No invented return or probability. Define each probability event and horizon, calibrate on held-out data, publish reliability and abstain when unsupported. Data quality score is not prediction probability.

For a raw candlestick screenshot, infer instrument/timeframe only when supported; match against authorized OHLCV, compute indicators, annotate levels, explain uncertainty. A screenshot alone cannot establish an executable quote, exact instrument, or forecast. Vision output never directly places orders.

## 8. Tools, screen context and event-driven operation

Build a typed registry of adapters to existing authorized APIs/services: instrument resolution, OHLCV, quotes/chain, research/fusion, math, saved strategies, backtest, portfolio, positions, risk, trading intents, page navigation, chart overlays and memory. Admin-only tools handle coverage, recovery, logs, repository and deployment. Names and paths are design targets, not claims that endpoints already exist.

Publish structured context from Dashboard, Instrument Home, Advanced Chart, Options Chain, Screener, Builder, Backtest, Paper/Live, Library, Portfolio, Workspace, Data Center and Admin pages. Scope context to active authenticated user and page; permission filter administrative context. Maintain page generation/revision, invalidate stale tasks, coalesce events, prioritize risk notifications and avoid repeated nuisance alerts. Integrate with existing preprocessing so expensive research can warm ahead of navigation without speculative private or order actions.

Use persistent bounded jobs/checkpoints (reuse scheduler/PostgreSQL queue where practical), WebSocket/SSE as appropriate, leases, deduplication, retries, backoff, dead-letter handling and resource quotas. Market events trigger deterministic checks first, LLM only when useful. Pre-market briefing, market-hours monitoring, post-market coverage checks, overnight research and forecast evaluation continue on backend after UI logout if authorized. No assumption that an offline or powered-down PC can run jobs.

UI: one GB chat/companion surface with minimized/expanded/fullscreen modes, contextual insights, evidence drilldown, alert control and voice. No duplicated AI pages. User-facing name GB only.

## 9. Trading and safety boundaries

- Use existing canonical saved Strategy Library, basket/leg semantics and paper/live execution; do not create a second broker/order engine.
- GB can observe manual trades, provide co-pilot warnings, and run its own authorized paper strategies. Progress to autonomous live only after paper validation, explicit owner/account authorization, actual broker/exchange eligibility and applicable regulatory checks.
- Enforce independent deterministic pre-trade and runtime limits: allowed accounts/instruments/strategies, position/order/notional limits, margin, loss limit, stale quote/data checks, liquidity, slippage, duplicate/idempotency, reconciliation, emergency kill switch and audit.
- LLM cannot override limits, allocate more capital, change its permission, access credentials, or modify the risk engine. Reject unsupported orders; monitor protective actions independently of model availability.
- Do not promise returns or prevention of every bad trade. Warnings about psychology are evidence-based observations, not clinical diagnoses.

## 10. Admin-only database and coding operations

Database: derive coverage from instrument universe, exchange calendar, expected sessions/contract lifecycle, source entitlement and granularity; compare actual rows and missing ranges for equity, spot, futures, each option contract, fundamentals/shareholding. Explicitly report unknown/unavailable coverage. Retry and recover only via allowlisted audited tools; no arbitrary destructive SQL or autonomous schema migrations.

Engineering: use repository index and read-only diagnostics; reproduce failures in isolated Linux VM/container, select impacted source and tests, implement complete fix, run unit/integration/browser/Android/security checks, commit/push scoped branches and verify exact-head CI. Update README and the existing architecture documentation for implemented changes. Keep GitHub credentials scoped and secrets outside prompts; isolate from broker and production credentials. Protected branch, migration, deployment and high-impact changes require configured approvals and rollback. No unreviewed production self-modification.

## 11. Future execution sequence (not active backlog)

| Batch | Deliverable and acceptance |
|---|---|
| F01 | After owner activation: audit existing V4/V5 code, map files and dependencies, benchmark hardware/models; one canonical model gateway and orchestrator, local tool-calling tests. |
| F02 | Role-filtered registry, identity isolation, persistent memory/RAG; negative API/worker permission and cross-user tests. |
| F03 | Research/quant/math/strategy adapters; evidence parity with canonical engines and verified missing-data handling. |
| F04 | Predictive models, portfolio/position sizing, point-in-time dataset and calibration evaluation; abstention tests. |
| F05 | Global page context, GB UI, local vision/speech and notifications; Android/web context race and privacy tests. |
| F06 | Admin data coverage and System Doctor; recovery and failure-injection tests. |
| F07 | Admin repository engineering sandbox; test-failure/rollback, permission and secret-isolation tests. |
| F08 | Paper/co-pilot and risk guardian; actual broker/regulatory gates before any autonomous live activation. |
| F09 | Durable missions, outcome learning, training lab and model release controls; restart/revocation/resource tests. |
| F10 | Full integration: multi-user load, local inference/thermal benchmarks, security, physical device, failure recovery and signed owner acceptance. |

These batches are dependency groups, not a promised number of coding attempts or fixed delivery dates. Start with a complete repository file inventory and map existing implementations before creating new files. No duplicated V4/V5 code, parallel execution engine, unsupported stubs or invented defaults. Current active delivery retains its own requirements and evidence gates.

## 12. Future acceptance checklist (all unchecked; separate from current tracker)

- [ ] One local, unified GB with multilingual conversational reasoning, tool calling and no required cloud LLM.
- [ ] Trader, Researcher, Admin hierarchy enforced end-to-end; individual memory and selective sharing remain isolated.
- [ ] Source-grounded knowledge, durable memory, research and mathematical tools.
- [ ] Validated prediction models, calibrated confidence and conditional financial analysis.
- [ ] Existing five research engines and Fusion integrated; advanced research permissions honored.
- [ ] GB on every relevant page, proactive alerts, local voice and chart vision.
- [ ] Admin data completeness, system diagnosis and safe recovery.
- [ ] Admin coding sandbox, branch commits, tests, CI, documentation and controlled rollback.
- [ ] Saved-strategy paper execution, risk/psychology guardian, and authorized live integration after external gates.
- [ ] Continuous research/learning, model versioning and approval-controlled release.
- [ ] Durable missions and restart recovery, with resource isolation from trading.
- [ ] Real-device, security, multi-user performance, hardware and failure-mode acceptance.

**Current-project boundary:** This future document does not amend any active blueprint item, progress count, release gate, branch instruction or implementation priority. No work on Ultimate Boss is authorized by recording this plan alone.
