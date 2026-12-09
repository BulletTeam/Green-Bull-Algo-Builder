# FILE_PLAN — FROZEN, CERTIFIED FILE-FIRST PLAN

Baseline: main `0b339c7`. Owner instruction 2026-12-09: work goes file by file, not feature by feature; one file = one attempt; every AI follows this plan; the numbers never drift except by a recorded amendment.

## FROZEN NUMBERS (machine-checked: `plan/FROZEN_COUNTS.json`)

| Metric | Count |
|---|---|
| TOTAL plan files | **688** |
| COMPLETE (no open obligation, baseline CI green) | **339** |
| PARTIAL (exists, must still prove >=1 open feature) | **318** |
| NOT STARTED (new files, reserved) | **31** |
| File-attempts (PARTIAL + NOT STARTED, one each) | **349** |
| **Batches of 10 files (the unit an AI is given)** | **35** (34 x 10 + 1 x 9) |
| Blueprint items | 181 (54 verified, 127 open) |

657 existing files + 31 reserved new files = 688. Every one of the 127 open items maps to >=1 file (`plan/ITEM_FILE_MATRIX.csv`).

## Files
- `plan/FILE_LEDGER.csv` — every file: attempt id, status, kind, open items it must prove.
- `plan/FILE_CHECKS.md` — per-file feature check: each attempt lists the exact item acceptance lines plus 5 universal clauses.
- `plan/ITEM_FILE_MATRIX.csv` — item -> files -> attempts.
- `plan/PROGRESS.csv` — the only mutable file: done commit, CI run, evidence test per attempt.
- `plan/build_file_plan.py`, `plan/verify_file_plan.py` — generator and guard (files outside plan = fail).

## AMD-1 (owner, 2026-12-09): batch of 10 files per run
An AI run = one batch (`plan/batches/B01.md` ... `B35.md`, 10 consecutive ledger files, self-contained, with the checks inline). Inside the batch: files one at a time, each finished fully, validated, committed and pushed before the next; PARTIAL files are completed, NEW files are created. Totals are unchanged (688 files; 349 files to work = 35 batches). COMPLETE files (339) need no work, so the count is 35 batches, not 70. Implementers read ONLY their batch file, no .md documents.

## Rules for every AI (Codex, ChatGPT, Claude)
1. Take the lowest-numbered batch that is not done (`PROGRESS.csv` has empty `done_commit` for its files; ask the maintainer if two sessions run, each gets a different batch). Work ONLY on the files of that batch, one at a time (plus its test file and the generated outputs `builder/algo_builder.py`/`builder/ui.html` via `python builder/make.py`, and the migration head list when the file is a migration).
2. One batch = one PR with one commit per file. Each file's checks (inline in the batch file) are finished in that file's single pass; no revisiting, no touching a plan file outside the batch except a paired test.
3. A file is DONE only when each listed check has a test that fails on baseline and passes on the head, the universal clauses hold, and exact-head CI is green. Then fill `PROGRESS.csv` (commit, CI run, test name).
4. Do not create any file not in `FILE_LEDGER.csv`. Do not re-open a DONE file; a defect found later is a new amendment, not a silent edit.
5. Never enable live gates; broker work is fixture-tested and fail-closed; the owner certifies live.
6. A blueprint item is ticked only when ALL its files in `ITEM_FILE_MATRIX.csv` are DONE and its end-to-end acceptance passes. Ticks are applied by the maintainer, never by a lane PR.

## Certification gate (the whole project is finished when ALL hold)
- `PROGRESS.csv`: 349/349 attempts have a done commit, CI run and evidence test.
- 181/181 blueprint items verified; `plan/verify_file_plan.py` exits 0 (no tracked file outside the plan).
- Exact-head CI fully green on the final main (including signed-candidate).
- Live trading remains owner-certified separately (gates stay closed until the owner's live certification).

## Amendment rule
Numbers change only by appending to the amendment log below: `AMD-n | date | reason | files added/removed | new totals`, approved by the owner, with `FROZEN_COUNTS.json` regenerated in the same commit. Nothing else may change totals.

## Attempts by blueprint section (first open section of the file)
| Section | PARTIAL | NEW | Attempts |
|---|---|---|---|
| 01 | 67 | 0 | 67 |
| 02 | 33 | 0 | 33 |
| 03 | 41 | 5 | 46 |
| 05 | 3 | 0 | 3 |
| 06 | 29 | 4 | 33 |
| 07 | 17 | 3 | 20 |
| 08 | 14 | 0 | 14 |
| 09 | 12 | 0 | 12 |
| 10 | 31 | 1 | 32 |
| 11 | 39 | 5 | 44 |
| 12 | 14 | 3 | 17 |
| 13 | 14 | 0 | 14 |
| 14 | 3 | 4 | 7 |
| 15 | 1 | 2 | 3 |
| 16 | 0 | 4 | 4 |
| **Total** | 318 | 31 | **349** |

Order inside `FILE_LEDGER.csv`: section ascending; new files before the existing files that consume them.

## Honest caveats
- The 31 new files are my design decision from three read-only audits, not a measured fact; 4 conditional files were removed on checking (Upstox split, market reconciliation 012, incident journal 090 - existing 027-029/036 cover them; `test_resource_budget` folded into existing tests).
- The per-file feature mapping for many items is inferred from code structure (the old ledger mapped no file for some items); an attempt that finds a needed file outside the plan stops and requests an amendment.
- COMPLETE means "no open item mapped and baseline CI green", not a fresh audit. Test files are certified together with their owner file.
- Migration numbers: lane blocks in AGENTS.md apply (067-076, 077-086, 087-096).

## Amendment log
- AMD-1 | 2026-12-09 | owner: AI unit = batch of 10 files, less reading | no files added/removed | totals unchanged; 35 batches added as the dispatch unit
