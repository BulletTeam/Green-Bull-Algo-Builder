# Green Bull — development handover and backlog

Baseline verified 2026-12-03: PR #61 merged into main at `8ccc4126a8a71902d34281bf3b524410ba1b840f`. This is a snapshot, not a substitute for reading current main and open PRs. Update this file with every subsequent meaningful change.

## Current development slice

PR #62 (persistent handover) merged at `b0e8d950d3623c66241968c1b26c029c6f080fdb`; four main CI jobs passed. Branch `dev/groww-paper-candle-validation`: P0-01 candle validation candidate, seven local synthetic unit tests passed; full CI not yet verified. Next: verify actual candle API semantics and instrument mapping, then wire user-selected paper feed without modifying the existing Upstox path.

## Current verified progress — instrument mapping slice

PR #63 merged at `a4319aa0837a4079862bb296afabac1d1cddae08`. [CI run 47076352446](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47076352446): all four principal jobs passed; record-tested-build skipped. Branch `dev/groww-paper-instrument-mapping`: nine local mapping tests passed; full CI not yet verified. P0-01 remains partial. Next: verify actual catalog/REST response and bind selected provider/account to the paper feed interface with recovery regressions. No permanent broker pairing.

## Current progress — selected-account paper feed check

PR #64 merged at `8e85583e8fb5ab379f73da459b3e37a2e7fc69b2`. [CI run 47076945579](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47076945579): all four principal jobs passed; record-tested-build skipped. Branch `dev/selected-paper-feed-probe`: selected-account paper-feed diagnostic and authenticated endpoint added, five local unit tests passed, full CI pending. Next: actual catalog and API verification and owner-scoped strategy feed integration with recovery. No fixed broker pairing or real orders.

## Current progress — Paper Feed Check UI

PR #65 merged at `8aa09e43212e63b51e3b6b4fe23ee2384c1319d4`. [CI run 47077649519](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47077649519): four principal jobs passed; record-tested-build skipped. Branch `dev/paper-feed-check-ui` exposes that endpoint in Private Desk; browser regression added, new CI not yet verified. P0-01 remains partial. Next: actual catalog and API verification, then connect validated data to the existing paper strategy worker with owner-scoped route binding and restart recovery. Legacy Builder and Private Desk use distinct vaults; do not copy credentials or bypass isolation.

## Current progress — explicit Builder runtime source

PR #66 merged at `08ce830cdc674c0ac0707dd6d4ecb314cbc5a2b2`. [CI run 47078265677](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47078265677): four principal jobs passed; record-tested-build skipped. Branch `dev/explicit-paper-runtime-source` removes the hardcoded Builder paper source and binds existing live-paper worker/checkpoint to the selected provider, owner and instrument. Source-based regenerated Builder and regression changes pushed; full clean rebuild/CI not yet verified. Next: verify actual Groww catalog and historical candle API semantics and implement its authorized feed adapter without copying between vaults. P0-01 remains partial; no new live orders or broker pairing.

## Current progress — Groww Builder paper adapter

PR #67 merged at `3fc8900858b732c88c246698fa51b01741ad12a3`. [CI run 47079984167](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47079984167) completed successfully. Branch `dev/groww-builder-paper-adapter` now wires the experimental Groww adapter into the actual existing local paper feed registry, LiveState and recovery binding; nine new adapter/Builder tests added, clean rebuild and CI not yet verified. P0-01 implementation advanced beyond diagnostics, but actual catalog/API/latency validation and Private Desk owner/account integration remain outstanding. Next dependency: verify full CI, real read-only samples, and consolidate broker account/session authority without copying credentials; continue P0-02/P0-03 thereafter. No fixed broker pairing or real orders.

## Current progress — Kotak renewal review

PR #68 merged at `fcc63f758697823b8a966e31ce6bad7db09a3509`. [CI run 47081139017](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47081139017): four principal jobs passed. Experimental Groww Builder adapter remains subject to real read-only validation and account authority consolidation. Branch `dev/kotak-bounded-saved-session-renewal` contains partial Kotak read-session renewal and unit-test changes; HTTP regression/UI changes not applied, verification pending. Keep this branch unmerged. Next: review the existing code and unresolved verification before proceeding. User wants infrastructure completion before real app interface and feature review.

## Latest verified delivery

- PRs #1–#60 merged before #61; #61 adds opt-in read-only Groww market-window observation using the existing SDK relay and verified saved session. Default 120-second diagnostic remains. Nominal weekday window 09:15–15:30 IST, capped by verified expiry; no exchange holiday calendar or guaranteed continuity.
- PR #61 exact tested head: `8b9fa8666ef3a64551e559af443725a3dbde83ff`. [CI run 47074776356](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/47074776356): offline Python 3.11/3.13, PostgreSQL runtime integration and Mongo paper recovery passed; record-tested-build skipped. No real market/account or physical Android device test claimed.
- No real-order activation. No production database migration performed.

## Requirements that must survive chat changes

See [AGENTS.md](AGENTS.md). Most importantly, broker selection is independent, user-configurable and never permanently paired. Groww and Kotak are adapter examples, not mandated defaults. App login, broker session validity and strategy lifecycle are separate.

## Existing components — extend, do not rebuild

| Component | Evidence / remaining caveat |
|---|---|
| Vault, secure auth, owner isolation, RLS, PostgreSQL provisioning | Existing code and synthetic CI. Production migration and security review outstanding. |
| Saved broker profiles, TOTP, ordinary logout reuse | PRs #31–36, #59–60. Groww verified expiry-bound restart persistence core_012; Kotak bounded 900s process-local reuse only. |
| Independent workspace routing preferences | PR #39; backend/routing_preferences.py, pg_workspace.py. Selection only; per-strategy runtime binding not complete. Existing central_groww preference is disabled, not a default or shared entitlement. |
| Market data engine, dedicated workers, RAM cache, gap tracking | backend/market_data_engine.py and related modules; PRs #40–42, #61. Read-only, not verified lossless or continuous actual market operation. |
| Paper worker and durable recovery | PRs #34–35, #54–58; SQLite/Mongo recovery. Builder LIVE_FEEDS currently only Upstox; do not rewrite existing checkpoint supervisor. |
| Execution safety and intent journal | PRs #24–25; backend/execution_safety.py, order_intents.py, priority_order_worker.py. Preview/simulation only, real routing disabled. |
| GB AI v5 | PRs #45–53; fixed research rules, risk, walk-forward, journal, scorecard, regime/liquidity/structure; no actual model/voice or calibrated prediction. |
| Android | PRs #1–2, #11; debug build workflow, local WebView and HTTPS browser entry; not full native app. |

## Pending work (priority order, re-check evidence first)

| ID | Status at baseline | Task / acceptance |
|---|---|---|
| P0-01 | NEXT / partial | Broker-independent paper feed binding: reuse existing Builder Feed interface and recovery; select an authorized provider/account at strategy start, add Groww adapter with actual spot/contract/option data validation, no silent fallback or synthetic fills. Verify Upstox regression, stale data, gaps, ownership, restart; other providers visibly unsupported until adapter verified. |
| P0-02 | partial | Provider capability registry and per-strategy independent data/backup/execution selection, explicit account/route revision binding, supported instrument mapping. Same provider or distinct providers supported. Data fallback never changes execution account. Avoid duplicating workspace routing preferences. |
| P0-03 | partial | Session renewal/recovery for supported adapters, especially Kotak: retain existing 900s cap until verified; no invented expiry; no dependence on UI presence. Broker denial, expired credentials and uncertain state block new actions; maintain strategy state and reconcile. Test revocation and ordinary logout. |
| P0-04 | partial | Full provider-neutral market service: verified exchange calendar, actual market-hours transport, bounded reconnect/backoff, authorized backfill, gap handling, resource limits, correct symbol/expiry/strike/lot/tick mapping. Extend #61; no automatic live orders. |
| P0-05 | partial | Cross-broker simulated execution, durable idempotent lifecycle, uncertain submission recovery, partial fills, cancellations, rejections, broker reconciliation and latency metrics. Bind execution account to strategy/position; no blind retries or silent rerouting. |
| P0-06 | partial | Live risk prerequisites: account/margin/permission checks, exposure and MTM loss controls, emergency exit policy, kill switch, stale feed and network outage rules, operator authorization and compliance verification. Keep live routing disabled until end-to-end certification and explicit activation. |
| P1-01 | partial | Server-owned multi-strategy supervisor, OS restart/service lifecycle, checkpoint recovery and Android background behavior. Existing paper checkpoint recovery retained. |
| P1-02 | partial | Production PostgreSQL backup/restore rehearsal, service-account grants and migration/cutover with explicit approval; core_012, market_002 baseline. No destructive source changes. |
| P1-03 | partial | Full security, integration, performance, browser and actual device validation. Rebuild generated Builder when applicable; document exact tests, verify CI and real-market tests separately. |
| P1-04 | partial | Responsive instrument home, verified mini/full chart, indicator and drawing tools, live paper markers, complete order UI, native Flutter app and signed release APK. |
| P2-01 | partial | GB AI v4/v5 integration, verified multi-year point-in-time history, fundamental/derivative and benchmark research, transaction costs, independent validation, prospective monitoring and genuine model/voice integration. |

## Resume instruction

Read AGENTS.md and this file, then verify main/open PR/CI and source. Start P0-01 unless a newer merged change has completed it. Update the table and exact evidence before ending the next development slice. If a chat limit is reached, start a new chat with the repository URL and "Read AGENTS.md and DEVELOPMENT_STATUS.md, verify GitHub and continue the next pending item." No prior chat transcript is required to recover this baseline.


### Groww completed-minute candle validation (P0-01 foundation)

Added backend/groww_paper_candles.py as a read-only adapter candidate. It uses the existing UCC verification and bounded GET helper with Groww's documented /historical/candles endpoint (https://groww.in/trade-api/docs/curl/backtesting). It validates one-minute OHLC, volume, ordered unique timestamps, the nominal IST session range and excludes the incomplete boundary minute. Missing candles are counted, not fabricated; unavailable CASH volume remains null. The assumed naive timestamp convention is IST. Seven local unit tests on synthetic rows passed; exact source and test Git blob hashes verified. No actual API requests, instrument-master validation, holiday calendar, runtime broker selection, candle freshness guarantee, Builder paper integration or live orders. Continue P0-01 with verified instrument mapping and provider-independent paper binding; do not mark P0-01 complete.


### Groww paper instrument mapping (P0-01)

Added backend/groww_paper_mapping.py using the existing parsed Groww instrument CSV catalog (https://groww.in/trade-api/docs/curl/instruments). Resolve only an explicitly supplied CASH index identity and same-exchange FNO options whose underlying symbol and token both match. Select the earliest expiry satisfying the requested minimum days to expiry; validate decimal strike/tick and integral positive lot size, reject conflicting/duplicate identities and incomplete CE/PE sides instead of silently choosing another expiry. The returned mapping is not a verified current master or execution authorization. Nine local synthetic tests passed and uploaded source/test blob hashes matched. No live catalog or account calls were performed; actual index type and alias representation must be checked against real catalog before wiring. No changes to existing Upstox feed, broker selection or generated Builder. P0-01 remains partial: verify actual catalog and candle API, then connect the selected owner-scoped provider/account to the existing paper engine and checkpoint recovery.


### Selected-account Paper Feed Check (P0-01, read-only)

Authenticated POST /api/workspace/paper/feed-probe accepts id, routing_revision, exchange, spot_symbol, spot_token and min_dte. The account must match the owner's saved primary data account in own mode at the exact routing revision. Only the Groww probe is implemented; other selected providers are explicitly unsupported, with no fallback, fixed broker pairing or execution-account mutation. The probe uses the existing verified issued session, downloads the bounded public instrument catalog, resolves the exact underlying, and reads at most three candle series (spot and nearest common CE/PE strike; lower strike wins a tie) through existing validation and UCC checks. A gap or missing latest completed minute prevents the respective ready flag. The report is a historical sample, not proof of market continuity or paper/live execution readiness. The service checks the same authenticated owner, route revision, credential and issued session again after network I/O. Concurrent Groww interactive fetches share the existing lock. Five local synthetic unit tests passed; exact uploaded source and unit-test hashes verified. PostgreSQL HTTP regression assertions added for selected source, authorization, stale revision, changed selection, unsupported provider and non-executable response; full CI not yet verified. No production broker requests, strategy execution, UI or generated Builder changes. P0-01 remains partial: actual catalog/API validation, owner-scoped strategy feed binding and checkpoint recovery remain.


### Paper Trading selected-data-account check UI

Private Desk now exposes the existing authenticated /api/workspace/paper/feed-probe endpoint directly below saved routing preferences. The UI binds the exact saved primary account and routing revision; no hardcoded pairing, no implicit fallback, and no new credential store. An explicit Groww selection with configured credentials enables the check; other providers show unsupported. Inputs are exact catalog underlying symbol, exchange token, exchange and minimum days to expiry. The result distinguishes available versus incomplete spot and option samples and explicitly states that no strategy or live orders start. Route edits, input changes, refresh and logout invalidate prior results and late responses. Added a synthetic browser fixture for the submitted request body, unsupported source, output and input invalidation; the actual authenticated backend endpoint is covered by PR #65's passing PostgreSQL CI. New UI CI is pending. This does not activate a paper strategy, validate live broker responses, bridge the legacy Builder vault, or complete recovery. No generated Builder changes.


### Explicit Builder paper runtime source and recovery binding

Legacy Builder live-paper now requires an explicitly selected supported data provider at start. UI no longer submits a hardcoded Upstox selection; the selected provider is also used by its connection diagnostic. Groww, Kotak and other unsupported paper runtime adapters are visibly unavailable in this Builder; Private Desk's separate authenticated Groww feed check remains read-only. The existing feed registry resolves only the chosen name, including the local token filename and owner-specific profile lookup, without defaulting to another provider. New live-paper checkpoints bind provider, owner and instrument both in the session and feed cache. A missing/mismatched binding on recovery interrupts the run before opening any feed and preserves the last simulated position and trade book. Legacy unbound in-progress live-paper checkpoints intentionally require review rather than automatic resumption. The session history retains its selected provider. Replay needs no data provider. Non-durable paper worker preserves explicit interrupted/error states. Added subprocess recovery regression for changed source and unit validation of missing/unsupported provider. Updated source inputs and incrementally regenerated Builder by replacing exact changed source sections in the previous generated output; CI must run the full make.py build and verify byte-for-byte agreement, then run the regressions. Full CI not yet verified. This is actual Builder paper lifecycle binding, not verified broker UCC/account identity binding, token renewal, new Groww runtime adapter, or real order routing. The local profile still has one credential slot per provider; Private Desk's separate owner/account vault is not copied or bypassed. P0-01 remains partial until the selected authorized Groww feed runs in the paper strategy engine and real data is verified.


### Experimental Groww adapter in the existing Builder paper runtime

The Builder paper provider registry now includes an explicit Groww choice in addition to Upstox. It uses backend/groww_builder_feed.py from the full checked-out repository, reusing the existing Groww catalog parser, exact option mapper, UCC verification and completed-minute candle validator. It is not supported when only the standalone generated Builder file is installed. The Builder's existing encrypted local Profile Hub accepts the user's own Groww UCC and current access token; no credentials are copied from the separate Private Desk PostgreSQL vault. Account fingerprint (owner + UCC, no token) is included in the paper checkpoint binding. Account changes interrupt the run; each read verifies the UCC and rejects a credential change during the request. Only explicitly mapped NIFTY, BANKNIFTY and SENSEX indices are supported; FINNIFTY is not guessed. Exact current catalog identities must match. Catalog caching is per feed/day. Requests are serialized and paced; the existing paper engine receives completed spot and option series, rejects gaps and changed contract mappings, stages option samples before publishing, retains previously seen series in the refresh set (24-contract cap), and refuses a sample that overruns its minute. Missing spot volume stays unavailable; selected case conditions referencing volume, VWAP, volume SMA or relative volume interrupt when spot volume is missing. Groww feed failures do not invent a simulated exit from the last price. Existing Upstox path remains available, without fallback or fixed execution account. Tests added for adapter contract/row handling, gap rejection, wrong account, unsupported index, expiry, actual Builder LiveState refresh/restore, atomic option publication and owner binding. Generated Builder mechanically regenerated from the exact updated source sections; clean rebuild, full regression and browser CI pending. Real current catalog, actual Groww account/API data and latency have not been validated; this is an experimental PAPER-only adapter, not production certification. Local Builder manual token entry is not the requested shared automatic broker-session lifecycle; automatic renewal and consolidation with Private Desk account authority remain outstanding. No real orders.


### Pending review — Kotak saved read-session renewal

Development branch adds a bounded one-use expiry marker to the existing process-local Kotak session cache. The 900-second session limit remains unchanged. Markers carry only the credential-envelope digest and expire after a 120-second grace; ordinary app logout retains owner-scoped markers, while explicit disconnect/revocation removes them. An authenticated read-only refresh may use a naturally expired automatic profile's marker once; manual profiles, stale credentials and revoked sessions do not qualify. No execution activation or unattended strategy service is implemented. Unit regressions were added but have not been executed. The HTTP regression and UI update were not applied because the tool rejected a subsequent operation; this branch must remain unmerged pending review and complete verification. Real Kotak session validity and broker authorization requirements are not established by the local cache. P0-03 remains partial.

### Kotak renewal draft — HTTP regression follow-up

PR #69 remains draft and unmerged. The expired-session refresh path now rechecks authenticated owner, canonical account and credential envelope under the existing fetch lock before claiming a renewal marker and attempting broker authentication. The disposable PostgreSQL HTTP fixture now checks cross-owner rejection, one successful renewal, immediate cooldown, explicit stop after expiry, and grace expiry without reauthentication. No new broker capability or session lifetime is asserted; the existing post-I/O check remains necessary. The UI follow-up, main-branch conflict resolution and new exact-head CI are still pending. No actual broker calls, production changes or live orders. Earlier green CI is not evidence for these new edits.
