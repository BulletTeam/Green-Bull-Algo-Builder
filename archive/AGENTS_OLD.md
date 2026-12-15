# Green Bull Algo Builder: archived agent instructions

> **Superseded archive.** Use [the current AGENTS.md](../AGENTS.md) for every batch. No rule or override below is active.

## Historical rules (for reference only)

The work queue is [plan/FILE_PLAN.md](plan/FILE_PLAN.md): **688 files = 339 complete + 318 partial + 31 not started; 349 attempts**, frozen at main `0b339c7`. Work is by file, never by feature.
0. **Do NOT read plans, ledgers or any .md. Your whole job is code.** You are given one batch file `plan/batches/Bnn.md`: 10 files with their checks inline. Open the repo, read that batch file only, then code.
1. Do the batch files in listed order (= `plan/FILE_LEDGER.csv`). Do not choose files, skip or reorder. PARTIAL file: complete all its checks. NEW file: create it.
2. One batch = one PR, one commit per file, each file finished in one pass, validated and pushed before the next: finish every check listed for it in the batch file, plus only its paired test, generated builder outputs (`python builder/make.py`) and migration head lists. Never touch a second plan file.
3. DONE = each check has a test failing on baseline and passing on the head, end-to-end path, explicit missing/stale/failed states, no stubs, exact-head CI green. The maintainer records commit, CI run and test name in `plan/PROGRESS.csv`; implementers edit no document.
4. No file outside `plan/FILE_LEDGER.csv` may be created. A needed extra file or a defect in a DONE file = an amendment request in the PR description (owner approval, `AMD-n` in FILE_PLAN.md), never a silent edit.
5. Numbers change only by amendment. `python plan/verify_file_plan.py` must exit 0.
6. Blueprint ticks are applied by the maintainer only when every file of the item (`plan/ITEM_FILE_MATRIX.csv`) is DONE and the item's end-to-end acceptance passes.

### Agent blueprint (who does what)
| Role | Who | Does | Never |
|---|---|---|---|
| Implementer | Codex, ChatGPT (parallel sessions, disjoint attempts) | one batch of 10 files per PR, in ledger order; PR description = evidence (max 10 lines: checks -> tests, CI head SHA, what remains) | edit any .md file, pick files, loosen live gates, claim batches done |
| Auditor / maintainer | Claude | verifies each PR against FILE_CHECKS (old-main-fails test, CI on exact head), merges, updates PROGRESS.csv and Blueprint ticks, regenerates plan docs, writes prompts | merge unverified work, tick on partial evidence |
| Certifier | Owner | live broker and device certification (`[~]` -> `[x]`), amendments | — |
Parallel sessions take different attempts of different files; a second session never starts a file already open in a PR. Live and broker work: fixture tests behind fail-closed gates; `GB_LIVE_EXECUTION`, `LIVE_MUTATIONS_CERTIFIED`, `certified_live_account_risk` and paper warm-up stay closed.

## FAST-RUN OVERRIDE (owner, 2026-12-07) — highest priority, beats every rule below

Runs were spending their whole budget reading and rewriting documents. For any "lane N" / "autonomous run" task:
1. **Never edit any .md file** (README, ARCHITECTURE, DEVELOPMENT_STATUS, MASTER_BLUEPRINT, EXECUTION_TREE, AGENTS, docs/*). The reviewer updates documents afterwards. Ignore every "update README/ARCHITECTURE/DEVELOPMENT_STATUS" instruction below.
2. **Do not read the status/architecture documents first.** Read only: this section, the lane's blueprint item text (grep it by ID in MASTER_BLUEPRINT.md), and the source/test files the item touches. Use grep, not full-document reads.
3. Put evidence only in the PR description (tests added, exact commands run, CI head SHA, what remains). Max 10 lines.
4. Spend the budget on code and tests: write a file completely, `git push`, next file.

(Lane/autonomous runs: skip this paragraph, see FAST-RUN OVERRIDE.) Read [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md), [README.md](README.md), and [builder/ARCHITECTURE.md](builder/ARCHITECTURE.md) before modifying this repository. GitHub, not chat history, is the project handover. Read [MASTER_BLUEPRINT.md](MASTER_BLUEPRINT.md) as the canonical feature checklist. Before implementation, identify its feature ID; tick only verified end-to-end completion, attach exact merged commit/CI and applicable runtime evidence, and keep the checklist synchronized with the other development documents.

## Owner-mandated file-first execution (2026-12-06) — controlling policy

This is the owner's explicit final instruction. It supersedes every earlier section-first, feature-first, page-first, vertical-slice, batch-first or lane-item-first work order in this repository, including historical handovers and AI prompts. It applies to every human or AI contributor (Codex, Claude, ChatGPT and others), all languages, all folders and all branches.

1. **Project Tree is the work queue. File is the unit of completion.** Read the current main tree, [EXECUTION_TREE.md](EXECUTION_TREE.md), Blueprint, callers, dependencies, existing tests and concurrent ownership before writing. Map ALL remaining responsibilities, feature IDs, imports, exports, contracts, UI/API/DB connections, edge cases and tests for each existing or explicitly approved new file. Freeze the dependency-ordered file list for the assigned scope. Read-only inspection of other files is allowed; writing to them is not.
2. **One active file per contributor. One complete implementation pass per file.** Finish all assigned responsibilities of that file in a single coherent edit. No partial snippets scattered across files, no switching by feature or section, no duplicate implementations, placeholders, invented evidence or speculative extra scope. A file may cover multiple features/sections; implement its entire agreed contract together, not one feature per revisit.
3. **Finish → validate → commit → push → next file.** Verify the active file's contract with available targeted tests, syntax/import checks and caller compatibility; record exact evidence and any cross-file integration tests that necessarily await their own ordered file. Commit and push the complete file before writing another production or test file. A test file is itself an ordered file, not permission to scatter writes. If the active file cannot be completed or validated, stop that contributor's queue at that file, record the exact blocker; do not mark it complete or jump elsewhere. No routine second touch; a verified defect discovered in integration requires an explicit recorded reopening, isolated corrective pass and retest, not silent repeated patching.
4. **Separate file count from feature count.** Maintain an ordered per-file ledger with path, full contract/feature IDs, status, commit SHA, test evidence and blockers. Report after each task: completed files X/N, remaining N-X, pushed SHA and any blocked file. Count only files with all assigned obligations and required verification complete. Feature/section checkmarks are downstream results, never the implementation queue. Tick each Blueprint feature only when all its mapped files and full end-to-end acceptance evidence, exact-head CI and applicable owner certification satisfy the existing rules. A section is complete only when all its required items are checked. No artificial progress or duplicate counting.
5. **Finish the assigned file queue, then integrate and merge.** Preserve parallel contributors' scopes (especially the separately assigned database work); never overwrite their work. Generated Builder outputs are designated final generated files, regenerated using the canonical build, not hand-patched. Review the combined diff and exact-head CI on the final integration head before merge. Preserve production and live-order gates. Do not merge a partial queue as complete.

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

1. Fetch current main SHA, recent and open PRs, and CI for their exact head SHAs. Read relevant source and tests. Do not assume a tracker item remains missing or duplicate existing modules. Use the dependency-ordered file queue in [EXECUTION_TREE.md](EXECUTION_TREE.md) and existing abstractions; inspect the owning graph read-only before completing the active file.
2. Select the first unfinished file in the assigned Project Tree queue. Complete that file before advancing. Record blockers instead of guessing credentials, data, or provider capabilities.
3. Add or update unit, regression and integration tests. For generated Builder changes, edit builder/src_py and builder/ui then rebuild using python builder/make.py; do not hand-edit generated output. Check UI changes in relevant viewports.
4. (Not for lane/autonomous runs — see FAST-RUN OVERRIDE.) Update README.md, builder/ARCHITECTURE.md and DEVELOPMENT_STATUS.md for each meaningful change. Record exact branch/PR, actual test evidence and remaining steps. Never label a pending CI run as passed or an unmerged PR as delivered. Do not put secrets in docs, commits or logs.
5. Push development changes for CI; merge only after required checks on the exact head pass and the diff is reviewed. If CI fails, investigate and retest. Keep production changes separately authorized.
6. On every handover, include the latest verified main/PR status and the next specific task. A new chat should resume from these files and current GitHub evidence without asking the user to repeat established requirements.

## File-queue completion

The owner-mandated file-first policy above controls all implementation. Historical dependency batches are mapping aids only, not units of work. No contributor may switch to another file while the active file is unfinished or blocked.

## Backend organization

Keep new implementation in the existing domain packages listed in `backend/BACKEND_TREE.md`; AI, provider-specific broker integrations, strategy, execution, market data, database, security and web services must remain separated. Do not create a second implementation in a flat compatibility entrypoint. Preserve actual module identity, owner isolation and shared locks. Keep Alembic migration history stable. Split large modules by responsibility with regression coverage rather than moving code into another monolith.

## Autonomous long-run mode (Codex cloud/CLI or any agent that reads this file)

**Amended 2026-12-09: the CONTROLLING FILE PLAN above replaces lane item selection. The lane table below is retained only for migration-number blocks and ownership hints; a lane run executes plan attempts, not blueprint items.**

Applies when the task prompt says "lane N" or "autonomous run". Up to 10 agents run in parallel, one per lane. This section adds to, and never weakens, the rules above.

1. **Lane = ownership boundary only, not a feature-first work queue.** Assign disjoint file paths per lane and follow the ordered per-file contract. Never skip an unfinished file. Use one integration branch/PR for the assigned file queue.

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

   If the lane table disagrees with files that already exist, keep existing numbers and use the next free number in your block. Do not edit a file another lane owns; if unavoidable, record a blocker and stop the affected file queue until ownership is resolved.
2. **Shared files (conflict hotspots).** Do NOT edit MASTER_BLUEPRINT.md, DEVELOPMENT_STATUS.md, README.md, ARCHITECTURE.md, builder/ARCHITECTURE.md or EXECUTION_TREE.md in lane PRs. Put the evidence (acceptance clause -> test, PR, CI run id, `[~]` owner step) in the PR description; the maintainer applies ticks and doc updates from merged PRs in one docs PR. Generated builder/algo_builder.py and builder/ui.html: if they conflict on rebase, discard both and regenerate with `python builder/make.py`. backend/pg_migrate.py head and test_pg_migrate.py: on conflict keep both lanes' entries and the highest head, then rerun the migration test. Rebase on main (`git fetch && git rebase origin/main`) before opening the PR and again if auto-merge is blocked by a conflict.
3. **File loop:** inspect all responsibilities of the next file and its dependencies read-only -> implement the whole file in one pass -> validate its contract -> commit and push -> record completed file and evidence -> only then advance to the next file. If blocked, stop. Open/merge the final integration PR only after the assigned queue and required exact-head checks are complete. Report X/N complete after every task; feature ticks follow end-to-end evidence.
4. **Done means** every clause of the item's acceptance text has a test that fails on the previous main and passes on the new head, the path is connected end to end, missing/stale/failed data are explicit states, no stubs or invented values, and exact-head CI is green. Otherwise leave the item open and say why in the PR description.
5. **Broker and live items** are completed in code with recorded-fixture tests behind the existing fail-closed gates and reported as `[~]` ("code-complete, CI green, awaiting owner live certification"); `[x]` only after the owner records live evidence. Never loosen a live-execution gate. Owner evidence so far: Kotak Neo login and read-only reports (2026-12-06); Groww denied (token), Upstox unrun; nothing else live-verified.
6. **Reference data** (calendars, lot sizes, holidays) comes from the official source with its URL stored as data; otherwise it stays "unknown".
7. **Each task report:** completed files X/N, remaining N-X, exact pushed commit, blocked file/reason, and any newly verified Blueprint feature ticks with PR/CI evidence. Do not count partial files.

