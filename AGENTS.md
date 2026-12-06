# Green Bull Algo Builder — development instructions

Read [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md), [README.md](README.md), and [builder/ARCHITECTURE.md](builder/ARCHITECTURE.md) before modifying this repository. GitHub, not chat history, is the project handover. Read [MASTER_BLUEPRINT.md](MASTER_BLUEPRINT.md) as the canonical feature checklist. Before implementation, identify its feature ID; tick only verified end-to-end completion, attach exact merged commit/CI and applicable runtime evidence, and keep the checklist synchronized with the other development documents.

## Non-negotiable user requirements

- No permanent broker pairing, default hardcoded broker, or automatic substitution of execution accounts. Groww data + Kotak execution is only an example. Each user chooses their own authorized primary data account, optional backup data account, and execution account independently. Same or different providers are allowed. Support per-strategy overrides. Unsupported capabilities must be visibly unavailable rather than silently substituted.
- Store credentials only in the existing owner/account-scoped encrypted vault. Explicitly authorized broker auto-login and TOTP generation must follow broker rules. Reuse only actually valid sessions; ordinary Green Bull logout/login must not cause unnecessary broker authentication or stop server-owned strategies. Broker expiry must never become a strategy runtime limit. Pause unsafe actions, retain state, reconcile before resuming. Explicit revocation, account deactivation and emergency controls take precedence.
- **One Trading page and one strategy engine for Paper and Live.** Reuse the existing strategy settings, market-data normalization, signal/indicator evaluation, sizing, entry/exit/SL/TP/trailing, risk checks and order lifecycle. No mode-specific copy of strategy logic. Paper and Live select different execution adapters only: simulated acknowledgements/fills versus independently verified broker acknowledgements/fills. Identical inputs and execution-event fixtures must produce identical intents and state transitions; actual fills, fees, rejection, latency and P&L can differ. Mode is immutable per run; never turn an existing paper position into a live order. Keep separate owner/run/account/mode scopes. Use one Trading workspace with clearly differentiated Paper/Live tabs or mode selector and shared layout, not separate feature sets. Every strategy run, including Live, has a **Show Trades on Chart** action opening the existing planned Advanced Chart on its exact instrument, run ID, mode and bound data account. Display only authenticated run-specific order/fill markers with source and actual timestamps/prices/quantities; distinguish simulated trades, actual trades and signal-only markers. Never show recomputed backtest signals as actual fills. Retain existing chart tools; do not create another chart engine or use automatic provider fallback. Live controls stay disabled until certification.
- No live orders, production migrations, deployment or real capital exposure merely because development has been requested. Keep existing execution gates closed; verify the actual account, instruments, permissions, current rules and risk controls first.
- Private feeds stay owner-scoped. Shared feeds require separately verified provider/exchange entitlements; never repurpose personal credentials for cross-user sharing.
- Brand: Green Bull AI / GB AI; planned wake phrase: Hey GB. Desktop: compact instrument home with key information visible in one screen where practical; mobile: responsive scrolling. Quant research must distinguish actual, simulated, missing and prospective data.

- Only explicitly saved, non-deleted, owner-authorized Strategy Library items may start new Paper or Live strategy runs. Never accept unsaved Builder/editor settings as a run-start payload; resolve the saved revision server-side and freeze it for the run. Backtest may use draft settings. Recovery retains the original run snapshot and does not silently switch to an edited strategy.

- Strategy Library sharing: assign a unique numeric code to each immutable saved configuration revision; private by default; explicit owner-controlled public visibility; import by public code creates an independent private owner-scoped copy. Do not publish or copy credentials, accounts, routing or personal trading history. No unsaved strategy may run.

- Run sharing is read-only, explicitly recipient-bound, expiring and revocable. A run code must never grant strategy editing, broker operations, or access to private strategy settings. Only expose exact public strategy revision and authorized feed diagnostics; no account credentials or private broker data redistribution without entitlement.

- Backtest liquidity is reporting only: never reject, remove, resize, or alter simulated trades/P&L based on liquidity evidence. Show aggregate counts at the top of Daily Trade Details and individual entry/exit evidence. Distinguish observed positive historical volume, observed zero volume, and unknown data. Historical volume is not a live fill guarantee; future real orders must still pass separate risk/liquidity gates.

## Work protocol

1. Fetch current main SHA, recent and open PRs, and CI for their exact head SHAs. Read relevant source and tests. Do not assume a tracker item remains missing or duplicate existing modules. Use the dependency-first [EXECUTION_TREE.md](EXECUTION_TREE.md) to prepare complete coherent multi-file batches and existing abstractions; inspect the full owning source/API/UI/database/test graph before patching.
2. Select the first unfinished dependency in DEVELOPMENT_STATUS.md, unless the user explicitly changes priorities. Prefer a complete tested vertical slice over isolated duplicate foundations. Record blockers instead of guessing credentials, data, or provider capabilities.
3. Add or update unit, regression and integration tests. For generated Builder changes, edit builder/src_py and builder/ui then rebuild using python builder/make.py; do not hand-edit generated output. Check UI changes in relevant viewports.
4. Update README.md, builder/ARCHITECTURE.md and DEVELOPMENT_STATUS.md for each meaningful change. Record exact branch/PR, actual test evidence and remaining steps. Never label a pending CI run as passed or an unmerged PR as delivered. Do not put secrets in docs, commits or logs.
5. Push development changes for CI; merge only after required checks on the exact head pass and the diff is reviewed. If CI fails, investigate and retest. Keep production changes separately authorized.
6. On every handover, include the latest verified main/PR status and the next specific task. A new chat should resume from these files and current GitHub evidence without asking the user to repeat established requirements.

## Dependency-batch completion

Use one named coherent dependency batch at a time, grouping related pages and shared modules. Complete the active batch's fixable acceptance regressions before switching scope. Before touching a page, inspect its existing UI, backend/API, schema, auth, edge cases and tests. Do not repeat completed code or switch to a different page while the active page's checks or fixable acceptance criteria are outstanding. Update the architecture with exact UI entrypoints, endpoint/data flow, permissions, state/error behavior, responsive design and verified tests. Mark only tested scope complete; list external dependencies separately. If blocked by an external requirement, document the precise blocker and retain the active scope until the user changes priority or it is resolved. No prototype APK delivery in place of working features.

## Backend organization

Keep new implementation in the existing domain packages listed in `backend/BACKEND_TREE.md`; AI, provider-specific broker integrations, strategy, execution, market data, database, security and web services must remain separated. Do not create a second implementation in a flat compatibility entrypoint. Preserve actual module identity, owner isolation and shared locks. Keep Alembic migration history stable. Split large modules by responsibility with regression coverage rather than moving code into another monolith.

## Autonomous long-run mode (Codex cloud/CLI or any agent that reads this file)

Applies when the task prompt says "lane N" or "autonomous run". Up to 10 agents run in parallel, one per lane. This section adds to, and never weakens, the rules above.

1. **Lane = the only scope.** Work only on open items of your lane, in this order, finishing the first open item before touching the next (never skip to an easier item). Branch name `feat/lane-<n>-<item>`; one PR per item or coherent item group.

   | Lane | Sections | Migration number block |
   |---|---|---|
   | 1 | 01 Database | market 011-019 |
   | 2 | 05 Derivatives, 04 Math tools | market 020-029 |
   | 3 | 06 Advanced Chart | market 030-039 |
   | 4 | 02 Market intelligence | market 040-049 |
   | 5 | 03 Research Workspace | core 037-046 |
   | 6 | 08 Strategy Studio, 09 Backtest | core 047-056 |
   | 7 | 10 Paper/Live engine | core 057-066 |
   | 8 | 11 Broker accounts, 12 Identity/Admin | core 067-076 |
   | 9 | 07 GB AI | core 077-086 |
   | 10 | 13 Notifications, 14, 15 Crash protection, 16 24x7 monitoring | core 087-096 |

   If the lane table disagrees with files that already exist, keep existing numbers and use the next free number in your block. Do not edit a file another lane owns; if unavoidable, record a blocker and continue with the next independent step of your lane.
2. **Shared files (conflict hotspots).** Do NOT edit MASTER_BLUEPRINT.md, DEVELOPMENT_STATUS.md, README.md, ARCHITECTURE.md, builder/ARCHITECTURE.md or EXECUTION_TREE.md in lane PRs. Put the evidence (acceptance clause -> test, PR, CI run id, `[~]` owner step) in the PR description; the maintainer applies ticks and doc updates from merged PRs in one docs PR. Generated builder/algo_builder.py and builder/ui.html: if they conflict on rebase, discard both and regenerate with `python builder/make.py`. backend/pg_migrate.py head and test_pg_migrate.py: on conflict keep both lanes' entries and the highest head, then rerun the migration test. Rebase on main (`git fetch && git rebase origin/main`) before opening the PR and again if auto-merge is blocked by a conflict.
3. **Loop until the budget ends:** read item acceptance text and affected files/callers/tests -> write complete files in one touch with their tests -> run targeted tests -> `git commit` and `git push` after every finished file (unpushed work is lost) -> open a PR with auto-merge enabled -> poll the exact-head check runs (`GET /repos/BulletTeam/Green-Bull-Algo-Builder/commits/<sha>/check-runs`; pg-runtime-integration, offline-tests 3.11 and 3.13, mongo-paper-recovery, android) -> fix failures at the owning file and push again -> after merge continue with the next item. Do not stop to report between items; one final report when the budget ends or the lane is exhausted.
4. **Done means** every clause of the item's acceptance text has a test that fails on the previous main and passes on the new head, the path is connected end to end, missing/stale/failed data are explicit states, no stubs or invented values, and exact-head CI is green. Otherwise leave the item open and say why in the PR description.
5. **Broker and live items** are completed in code with recorded-fixture tests behind the existing fail-closed gates and reported as `[~]` ("code-complete, CI green, awaiting owner live certification"); `[x]` only after the owner records live evidence. Never loosen a live-execution gate. Owner evidence so far: Kotak Neo login and read-only reports (2026-12-06); Groww denied (token), Upstox unrun; nothing else live-verified.
6. **Reference data** (calendars, lot sizes, holidays) comes from the official source with its URL stored as data; otherwise it stays "unknown".
7. **Final report (max 10 lines):** items done with PR number and CI run id, `[~]` items with the owner check, open items with one reason, files finished, lane status.
