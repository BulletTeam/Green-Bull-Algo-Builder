# Green Bull execution tree

## File Plan v1 · 2026-12-09 · locked path set

**Start here: [the complete file ledger](docs/GB_FILE_MANIFEST.tsv).** One row per file, one stable FileID, one ordered queue. Historical feature sections and batch tables below are references, not work orders.

| Snapshot | Files |
| --- | ---: |
| Tracked main paths at [`0b339c7`](https://github.com/BulletTeam/Green-Bull-Algo-Builder/commit/0b339c73a1b4054932616f432e3ecdf8e3dc94ac) | 657 |
| Existing only in selected, pinned PRs; retained as integration candidates | 66 |
| New paths reserved in this plan: 2 migrations and the ledger itself | 3 |
| **Frozen v1 total** | **726** |
| **Complete at this baseline** | **77** |
| **Partial: existing file with open mapped obligations** | **389** |
| **Remaining: not yet integrated, authored or independently verified** | **260** |

Remaining breaks down into 192 existing files to audit/retain, 66 PR-only files to reconcile, and 2 new migrations to author/test. Partial breaks down into 387 existing files that need a reconciled file contract or proof, plus 2 generated Builder outputs. **Neither partial nor remaining is a count of guaranteed source rewrites.** A missing proof can close without an edit. Completion here means verified *for the listed file scope* (50 existing migration files under the exact-main PostgreSQL integration, 26 independently verified tests/package markers and 1 checked planning ledger); not certification of runtime behavior across the product. The Blueprint's 54/181 feature ticks are separate and unchanged.

| Tree branch | Total | Complete | Partial | Remaining |
| --- | ---: | ---: | ---: | ---: |
| `backend` | 571 | 71 | 312 | 188 |
| `builder` | 126 | 5 | 66 | 55 |
| `flutter_app` | 11 | 0 | 8 | 3 |
| `docs` | 9 | 1 | 0 | 8 |
| `.github` | 2 | 0 | 0 | 2 |
| `root` | 7 | 0 | 3 | 4 |

### What freezes

- Target = the full 657-path main tree plus the 69 exact extra paths in the ledger. Includes shipped sources, tests, fixtures, assets, configuration, compatibility shims, generated outputs, and docs. Excludes machine-local files, runtime/vault data, APK artifacts and other ignored outputs, discarded older alternatives, and the separate [deferred GB AI V5 initiative](GB_FUTURE_PLAN.md). The tracked V5 document itself is retained. The frozen number is a release scope, not a prediction that future versions never need another file.
- The checksum for **all sorted target paths in UTF-8, one LF-terminated path per line**, is SHA-256 `22ca868abefc34882b20774196896099161d34c879f9af506a3f9f4bf0dd2e96`. Check it before accepting a handoff. No lane may add, drop, split, rename, reorder or recycle an ID in v1. Status and evidence may change without changing the scope. A conflict, genuinely missing path or out-of-scope requirement is a blocker; record the exact reason. Only the owner can approve a versioned replacement. Never invent a new path or squeeze an unrelated responsibility into an existing file to preserve the number.
- GitHub main and branch-local claims are different. These additions reserve paths, not approval of the PR diffs. Existing Git-tracked blobs take precedence over older candidate copies. Read-only lookups and reuse decisions are allowed; no bulk branch merge is authorized by this plan.
- Verify-only means inspect and cite existing coverage, not create a patch. The reverse index below traces all 127 open Blueprint items to owning or verification paths. Historical maps, static imports, and suggested tests are evidence to audit, not a claim that each caller or edge-case contract is already proven.

### Branch decisions

| PR | Pinned source | Branch-only paths in v1 | Decision |
| --- | --- | ---: | --- |
| [#236](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/236) | `75f03e90b7f5` | 14 | Reuse the guarded Kotak candidate; certify saved account routing and reconciliation without sending orders. Earlier Kotak variants #222–235 are comparisons, not another implementation. |
| [#234](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/234) | `4d36b4d70e04` | 43 | Respect the separate chart/research owner; reconcile on current main and keep its exact branch evidence separate. |
| [#189](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/189) | `7a0868c0b643` | 7 | Reuse the option expiry/sensitivity components around the canonical pricing engine; resolve browser acceptance, do not merge as-is. |
| [#204](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/204) | `10200ba888d7` | 1 | Reuse the one run-diagnostics regression test path; retain newer main trading sources. |
| [#191](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/191) | `1bdab31e3426` | 1 | Reuse the context-bus path only; reject colliding historical migration revisions. |

#210–216 and #219 are audit evidence for paths that already exist on main; check exact blobs and the integrated callers rather than applying stale broad diffs. #166/#168 may supply navigation/performance evidence in existing paths; #169 shares canonical maths; #190 does not add a second sweep scheduler. Unsupported legacy or draft-only paths outside the ledger remain excluded.

Baseline CI: [Integrated tests](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/48086231291), [Android build](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/48086231359). Candidate CI: [#234 integrated](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/48237207376), [#234 Android](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/48237207403), [#236 integrated](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/48135377035), [#236 Android](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/48135377037). These are separate checks, not an integrated-head release result or physical-device/broker certification.

### Work rule for every AI or human

1. Select the earliest unfinished **file** in your assigned ownership queue; Queue is the stable order, and FileID is the tracker key. Coordinate shared callers and current branch locks before touching them. For existing import cycles or forward dependencies, agree the stable interface read-only first; never skip the blocker to patch the dependent file.
2. Before editing, write down that file's full acceptance contract: union of its open obligations, applicable caller contracts, exact failing regressions, existing behavior to retain and the evidence that closes it. Cross-check the linked Blueprint acceptance text, current source and test names. Historical Work Contracts are relevant only if their assumptions still fit the pinned source. No file with an unresolved contract is authorized for an implementation pass.
3. **One file, one attempt:** finish the whole file, validate, commit and push, then advance. A test file gets its own slot. Keep pushed files awaiting integration out of Complete until required evidence passes. Regenerate the two Builder artifacts at final integration, never by hand. Only a recorded verified regression may reopen a file; do not give it a second row.
4. Preserve one engine per capability, one Paper/Live execution core with provider adapters, PostgreSQL source of truth and published migration history. Run isolated tests, exact-head PostgreSQL/browser/Android checks as applicable; real device, feed and operator certification remain separate. Never enable Live or execute a real order in a development attempt.
5. Report `complete / 726`, partial, remaining, exact pushed SHA and next FileID after every verified attempt. Update the ledger evidence, not its path set, and tick Blueprint acceptance only when the full feature is verified. Group five or six consecutive file attempts where practical without writing to multiple files at once.

### Open Blueprint reverse index (audit references, not a feature work queue)

| Open acceptance ID | FileIDs in the ledger |
| --- | --- |
| GB-01-03 | GBF-0018 GBF-0036 GBF-0149 GBF-0152 GBF-0153 GBF-0160 GBF-0161 GBF-0183 GBF-0189 GBF-0192 GBF-0219 GBF-0287 GBF-0292 GBF-0294 GBF-0295 GBF-0347 GBF-0354 GBF-0356 GBF-0364 GBF-0365 GBF-0387 GBF-0394 GBF-0460 GBF-0502 GBF-0504 GBF-0516 GBF-0527 GBF-0579 |
| GB-01-04 | GBF-0018 GBF-0045 GBF-0109 GBF-0142 GBF-0143 GBF-0145 GBF-0146 GBF-0287 GBF-0387 GBF-0406 GBF-0415 |
| GB-01-05 | GBF-0018 GBF-0108 GBF-0109 GBF-0142 GBF-0146 GBF-0287 GBF-0387 GBF-0406 GBF-0414 GBF-0415 |
| GB-01-06 | GBF-0147 GBF-0153 GBF-0161 GBF-0217 GBF-0230 GBF-0278 GBF-0287 GBF-0294 GBF-0345 GBF-0354 GBF-0356 GBF-0365 GBF-0421 GBF-0422 GBF-0496 GBF-0501 GBF-0516 GBF-0527 GBF-0534 |
| GB-01-07 | GBF-0147 GBF-0153 GBF-0161 GBF-0162 GBF-0217 GBF-0230 GBF-0278 GBF-0287 GBF-0294 GBF-0345 GBF-0354 GBF-0372 GBF-0496 GBF-0501 GBF-0527 GBF-0561 GBF-0574 |
| GB-01-08 | GBF-0037 GBF-0153 GBF-0156 GBF-0157 GBF-0158 GBF-0159 GBF-0160 GBF-0161 GBF-0287 GBF-0294 GBF-0295 GBF-0349 GBF-0354 GBF-0358 GBF-0365 GBF-0406 GBF-0417 GBF-0422 GBF-0516 GBF-0527 GBF-0528 GBF-0529 GBF-0530 GBF-0531 GBF-0532 GBF-0533 GBF-0534 |
| GB-01-09 | GBF-0179 GBF-0181 GBF-0184 GBF-0185 GBF-0186 GBF-0187 GBF-0189 GBF-0238 GBF-0356 GBF-0380 GBF-0404 GBF-0420 GBF-0446 GBF-0453 GBF-0465 GBF-0487 GBF-0491 GBF-0504 GBF-0564 |
| GB-01-11 | GBF-0024 GBF-0154 GBF-0155 GBF-0271 GBF-0272 GBF-0277 GBF-0295 GBF-0332 GBF-0345 GBF-0356 GBF-0402 GBF-0483 GBF-0484 GBF-0497 GBF-0500 GBF-0516 |
| GB-02-01 | GBF-0023 GBF-0153 GBF-0231 GBF-0294 GBF-0379 GBF-0598 GBF-0600 GBF-0697 |
| GB-02-03 | GBF-0079 GBF-0082 GBF-0145 GBF-0147 GBF-0153 GBF-0231 GBF-0268 GBF-0287 GBF-0294 GBF-0406 GBF-0462 GBF-0496 |
| GB-02-08 | GBF-0093 GBF-0100 GBF-0224 GBF-0231 GBF-0267 GBF-0294 GBF-0378 GBF-0541 GBF-0545 GBF-0555 GBF-0576 |
| GB-02-11 | GBF-0153 GBF-0204 GBF-0206 GBF-0207 GBF-0208 GBF-0226 GBF-0292 GBF-0294 GBF-0356 GBF-0359 GBF-0556 GBF-0557 GBF-0559 |
| GB-02-12 | GBF-0058 GBF-0098 GBF-0153 GBF-0206 GBF-0207 GBF-0224 GBF-0226 GBF-0292 GBF-0294 GBF-0358 GBF-0378 GBF-0518 GBF-0522 GBF-0547 GBF-0555 GBF-0556 GBF-0557 GBF-0558 GBF-0559 |
| GB-02-13 | GBF-0023 GBF-0058 GBF-0098 GBF-0224 GBF-0226 GBF-0294 GBF-0358 GBF-0378 GBF-0379 GBF-0518 GBF-0522 GBF-0555 GBF-0556 GBF-0557 GBF-0601 |
| GB-03-11 | GBF-0077 GBF-0078 GBF-0151 GBF-0229 GBF-0230 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0411 GBF-0425 |
| GB-03-16 | GBF-0080 GBF-0081 GBF-0083 GBF-0084 GBF-0085 GBF-0145 GBF-0153 GBF-0215 GBF-0217 GBF-0218 GBF-0221 GBF-0230 GBF-0267 GBF-0287 GBF-0294 GBF-0358 GBF-0406 GBF-0479 GBF-0482 GBF-0505 GBF-0506 GBF-0507 GBF-0519 GBF-0536 |
| GB-03-17 | GBF-0081 GBF-0086 GBF-0087 GBF-0088 GBF-0215 GBF-0222 GBF-0267 GBF-0482 GBF-0518 GBF-0519 GBF-0520 GBF-0521 GBF-0522 GBF-0536 |
| GB-03-18 | GBF-0081 GBF-0153 GBF-0214 GBF-0215 GBF-0267 GBF-0294 GBF-0482 GBF-0519 GBF-0536 |
| GB-03-19 | GBF-0081 GBF-0215 GBF-0216 GBF-0217 GBF-0218 GBF-0267 GBF-0482 GBF-0519 GBF-0536 GBF-0539 GBF-0540 GBF-0542 GBF-0549 |
| GB-03-20 | GBF-0081 GBF-0212 GBF-0214 GBF-0215 GBF-0227 GBF-0267 GBF-0482 GBF-0519 GBF-0536 |
| GB-03-21 | GBF-0081 GBF-0089 GBF-0091 GBF-0214 GBF-0215 GBF-0217 GBF-0218 GBF-0267 GBF-0481 GBF-0482 GBF-0519 GBF-0523 GBF-0536 |
| GB-03-22 | GBF-0080 GBF-0081 GBF-0083 GBF-0084 GBF-0085 GBF-0088 GBF-0090 GBF-0153 GBF-0214 GBF-0215 GBF-0218 GBF-0221 GBF-0230 GBF-0267 GBF-0294 GBF-0358 GBF-0479 GBF-0505 GBF-0506 GBF-0507 GBF-0522 GBF-0536 |
| GB-03-23 | GBF-0081 GBF-0090 GBF-0153 GBF-0214 GBF-0267 GBF-0294 GBF-0482 GBF-0519 GBF-0536 |
| GB-03-24 | GBF-0081 GBF-0090 GBF-0096 GBF-0097 GBF-0214 GBF-0267 GBF-0294 GBF-0479 GBF-0482 GBF-0519 GBF-0536 GBF-0548 GBF-0550 |
| GB-03-25 | GBF-0090 GBF-0096 GBF-0097 GBF-0214 GBF-0217 GBF-0267 GBF-0294 GBF-0479 GBF-0536 GBF-0538 GBF-0550 |
| GB-03-26 | GBF-0090 GBF-0093 GBF-0214 GBF-0215 GBF-0228 GBF-0267 GBF-0294 GBF-0378 GBF-0459 GBF-0536 GBF-0541 GBF-0555 GBF-0576 |
| GB-03-27 | GBF-0060 GBF-0090 GBF-0153 GBF-0215 GBF-0229 GBF-0267 GBF-0294 GBF-0423 GBF-0536 |
| GB-03-28 | GBF-0081 GBF-0090 GBF-0153 GBF-0214 GBF-0215 GBF-0267 GBF-0294 GBF-0482 GBF-0519 GBF-0536 |
| GB-03-29 | GBF-0089 GBF-0212 GBF-0215 GBF-0218 GBF-0227 GBF-0267 GBF-0523 |
| GB-03-30 | GBF-0081 GBF-0090 GBF-0096 GBF-0215 GBF-0218 GBF-0267 GBF-0356 GBF-0358 GBF-0479 GBF-0482 GBF-0519 GBF-0536 GBF-0550 |
| GB-04-08 | GBF-0059 GBF-0080 GBF-0145 GBF-0217 GBF-0218 GBF-0268 GBF-0287 GBF-0406 GBF-0479 GBF-0496 |
| GB-05-01 | GBF-0142 GBF-0143 GBF-0145 GBF-0146 GBF-0231 GBF-0287 GBF-0406 |
| GB-05-03 | GBF-0059 GBF-0144 GBF-0145 GBF-0213 GBF-0218 GBF-0268 GBF-0287 GBF-0406 GBF-0407 GBF-0408 GBF-0409 GBF-0410 GBF-0496 GBF-0572 GBF-0573 |
| GB-05-04 | GBF-0059 GBF-0143 GBF-0144 GBF-0145 GBF-0146 GBF-0268 GBF-0287 GBF-0406 GBF-0496 |
| GB-05-07 | GBF-0059 GBF-0144 GBF-0145 GBF-0217 GBF-0268 GBF-0287 GBF-0406 GBF-0496 |
| GB-05-09 | GBF-0059 GBF-0082 GBF-0217 GBF-0228 GBF-0229 GBF-0231 GBF-0268 GBF-0287 GBF-0496 GBF-0514 GBF-0681 |
| GB-06-01 | GBF-0023 GBF-0183 GBF-0187 GBF-0188 GBF-0228 GBF-0358 GBF-0359 GBF-0383 GBF-0394 GBF-0400 GBF-0404 GBF-0420 GBF-0446 GBF-0465 GBF-0620 GBF-0696 |
| GB-06-02 | GBF-0023 GBF-0081 GBF-0114 GBF-0228 GBF-0235 GBF-0267 GBF-0356 GBF-0358 GBF-0383 GBF-0390 GBF-0391 GBF-0392 GBF-0393 GBF-0394 GBF-0400 GBF-0404 GBF-0412 GBF-0420 GBF-0447 GBF-0461 GBF-0465 GBF-0537 GBF-0575 GBF-0663 GBF-0696 |
| GB-06-03 | GBF-0059 GBF-0080 GBF-0228 GBF-0268 GBF-0287 GBF-0479 GBF-0496 GBF-0684 |
| GB-06-04 | GBF-0023 GBF-0080 GBF-0145 GBF-0228 GBF-0287 GBF-0358 GBF-0383 GBF-0394 GBF-0395 GBF-0396 GBF-0397 GBF-0400 GBF-0404 GBF-0406 GBF-0420 GBF-0465 GBF-0684 GBF-0696 |
| GB-06-05 | GBF-0023 GBF-0228 GBF-0285 GBF-0292 GBF-0359 GBF-0403 GBF-0415 GBF-0514 GBF-0557 GBF-0615 GBF-0620 GBF-0643 GBF-0644 GBF-0674 |
| GB-06-06 | GBF-0228 GBF-0235 GBF-0243 GBF-0285 GBF-0356 GBF-0359 GBF-0415 GBF-0514 GBF-0552 GBF-0643 GBF-0644 GBF-0674 GBF-0693 |
| GB-06-07 | GBF-0093 GBF-0228 GBF-0229 GBF-0267 GBF-0294 GBF-0378 GBF-0541 GBF-0555 GBF-0576 GBF-0691 |
| GB-06-08 | GBF-0023 GBF-0081 GBF-0228 GBF-0235 GBF-0267 GBF-0356 GBF-0358 GBF-0383 GBF-0394 GBF-0400 GBF-0404 GBF-0420 GBF-0465 GBF-0663 GBF-0696 |
| GB-06-09 | GBF-0023 GBF-0183 GBF-0187 GBF-0188 GBF-0189 GBF-0292 GBF-0359 GBF-0394 GBF-0403 GBF-0446 GBF-0491 GBF-0503 GBF-0504 GBF-0557 GBF-0615 GBF-0628 |
| GB-06-10 | GBF-0023 GBF-0228 GBF-0285 GBF-0358 GBF-0378 GBF-0383 GBF-0394 GBF-0400 GBF-0404 GBF-0415 GBF-0420 GBF-0590 GBF-0674 GBF-0684 GBF-0696 |
| GB-06-11 | GBF-0023 GBF-0184 GBF-0186 GBF-0187 GBF-0358 GBF-0359 GBF-0383 GBF-0394 GBF-0400 GBF-0404 GBF-0420 GBF-0446 GBF-0465 GBF-0620 GBF-0628 GBF-0696 |
| GB-06-12 | GBF-0023 GBF-0081 GBF-0228 GBF-0235 GBF-0267 GBF-0356 GBF-0358 GBF-0383 GBF-0394 GBF-0400 GBF-0404 GBF-0420 GBF-0465 GBF-0696 |
| GB-06-13 | GBF-0019 GBF-0023 GBF-0034 GBF-0038 GBF-0039 GBF-0046 GBF-0089 GBF-0095 GBF-0099 GBF-0113 GBF-0115 GBF-0118 GBF-0132 GBF-0135 GBF-0138 GBF-0141 GBF-0148 GBF-0184 GBF-0187 GBF-0212 GBF-0228 GBF-0281 GBF-0358 GBF-0374 GBF-0383 GBF-0386 GBF-0389 GBF-0394 GBF-0400 GBF-0404 GBF-0418 GBF-0420 GBF-0446 GBF-0448 GBF-0451 GBF-0465 GBF-0477 GBF-0480 GBF-0486 GBF-0546 GBF-0562 GBF-0569 GBF-0571 GBF-0582 GBF-0653 GBF-0696 |
| GB-07-01 | GBF-0060 GBF-0062 GBF-0229 GBF-0423 GBF-0425 GBF-0610 GBF-0614 GBF-0688 |
| GB-07-03 | GBF-0215 GBF-0229 GBF-0231 GBF-0267 GBF-0686 GBF-0691 |
| GB-07-04 | GBF-0060 GBF-0061 GBF-0063 GBF-0064 GBF-0065 GBF-0066 GBF-0067 GBF-0069 GBF-0072 GBF-0073 GBF-0074 GBF-0076 GBF-0080 GBF-0082 GBF-0092 GBF-0093 GBF-0267 GBF-0268 GBF-0294 GBF-0378 GBF-0423 GBF-0424 GBF-0426 GBF-0427 GBF-0428 GBF-0429 GBF-0430 GBF-0431 GBF-0433 GBF-0436 GBF-0437 GBF-0438 GBF-0440 GBF-0479 GBF-0496 GBF-0541 GBF-0555 GBF-0576 |
| GB-07-05 | GBF-0023 GBF-0229 GBF-0614 GBF-0690 GBF-0691 |
| GB-07-06 | GBF-0023 GBF-0070 GBF-0075 GBF-0229 GBF-0378 GBF-0434 GBF-0439 GBF-0590 GBF-0690 |
| GB-07-07 | GBF-0070 GBF-0071 GBF-0077 GBF-0229 GBF-0434 GBF-0435 GBF-0441 GBF-0607 |
| GB-07-08 | GBF-0068 GBF-0151 GBF-0229 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0383 GBF-0432 GBF-0614 GBF-0621 |
| GB-07-09 | GBF-0060 GBF-0229 GBF-0423 GBF-0614 GBF-0686 GBF-0688 |
| GB-08-01 | GBF-0023 GBF-0204 GBF-0285 GBF-0356 GBF-0359 GBF-0479 GBF-0496 GBF-0556 GBF-0557 GBF-0582 GBF-0592 GBF-0594 GBF-0595 GBF-0638 GBF-0639 GBF-0653 GBF-0669 |
| GB-08-02 | GBF-0023 GBF-0285 GBF-0479 GBF-0496 GBF-0514 GBF-0556 GBF-0557 GBF-0592 GBF-0595 GBF-0638 GBF-0639 GBF-0643 GBF-0669 GBF-0681 |
| GB-08-03 | GBF-0023 GBF-0285 GBF-0359 GBF-0479 GBF-0496 GBF-0556 GBF-0557 GBF-0592 GBF-0595 GBF-0629 GBF-0638 GBF-0639 GBF-0643 GBF-0669 |
| GB-08-04 | GBF-0023 GBF-0285 GBF-0479 GBF-0496 GBF-0556 GBF-0557 GBF-0592 GBF-0595 GBF-0628 GBF-0638 GBF-0639 GBF-0642 GBF-0643 GBF-0669 |
| GB-08-05 | GBF-0023 GBF-0285 GBF-0378 GBF-0479 GBF-0496 GBF-0556 GBF-0557 GBF-0590 GBF-0591 GBF-0592 GBF-0594 GBF-0595 GBF-0638 GBF-0639 GBF-0641 GBF-0669 |
| GB-08-06 | GBF-0023 GBF-0285 GBF-0479 GBF-0496 GBF-0556 GBF-0557 GBF-0592 GBF-0594 GBF-0595 GBF-0638 GBF-0639 GBF-0641 GBF-0643 GBF-0669 |
| GB-08-07 | GBF-0023 GBF-0164 GBF-0176 GBF-0285 GBF-0356 GBF-0382 GBF-0479 GBF-0496 GBF-0556 GBF-0557 GBF-0566 GBF-0592 GBF-0594 GBF-0595 GBF-0638 GBF-0669 |
| GB-08-08 | GBF-0023 GBF-0285 GBF-0415 GBF-0479 GBF-0496 GBF-0514 GBF-0595 GBF-0638 GBF-0639 GBF-0643 GBF-0644 GBF-0669 GBF-0674 GBF-0681 |
| GB-09-01 | GBF-0023 GBF-0208 GBF-0356 GBF-0359 GBF-0479 GBF-0496 GBF-0559 GBF-0589 GBF-0594 GBF-0595 GBF-0630 GBF-0638 GBF-0639 GBF-0641 GBF-0643 |
| GB-09-02 | GBF-0023 GBF-0435 GBF-0479 GBF-0496 GBF-0522 GBF-0576 GBF-0593 GBF-0595 GBF-0638 GBF-0639 GBF-0643 GBF-0648 GBF-0671 GBF-0673 |
| GB-09-03 | GBF-0023 GBF-0177 GBF-0435 GBF-0479 GBF-0496 GBF-0510 GBF-0512 GBF-0522 GBF-0570 GBF-0576 GBF-0593 GBF-0595 GBF-0602 GBF-0638 GBF-0673 |
| GB-09-07 | GBF-0023 GBF-0228 GBF-0285 GBF-0359 GBF-0415 GBF-0514 GBF-0620 GBF-0643 GBF-0644 GBF-0671 GBF-0674 |
| GB-09-08 | GBF-0071 GBF-0077 GBF-0078 GBF-0425 GBF-0435 GBF-0441 GBF-0442 GBF-0522 GBF-0576 GBF-0593 GBF-0673 |
| GB-09-09 | GBF-0023 GBF-0435 GBF-0522 GBF-0576 GBF-0593 GBF-0630 GBF-0671 GBF-0672 |
| GB-10-02 | GBF-0174 GBF-0176 GBF-0209 GBF-0356 GBF-0359 GBF-0552 GBF-0564 GBF-0566 GBF-0582 GBF-0626 GBF-0629 GBF-0639 GBF-0640 GBF-0643 GBF-0644 GBF-0646 GBF-0653 |
| GB-10-03 | GBF-0106 GBF-0172 GBF-0203 GBF-0204 GBF-0243 GBF-0292 GBF-0356 GBF-0359 GBF-0381 GBF-0453 GBF-0499 GBF-0508 GBF-0551 |
| GB-10-04 | GBF-0180 GBF-0202 GBF-0243 GBF-0274 GBF-0356 GBF-0359 GBF-0489 GBF-0517 GBF-0566 GBF-0567 GBF-0627 GBF-0643 GBF-0646 GBF-0649 |
| GB-10-05 | GBF-0174 GBF-0176 GBF-0356 GBF-0359 GBF-0552 GBF-0566 GBF-0626 GBF-0629 GBF-0639 GBF-0640 GBF-0643 GBF-0644 GBF-0646 GBF-0647 |
| GB-10-06 | GBF-0105 GBF-0170 GBF-0171 GBF-0172 GBF-0174 GBF-0175 GBF-0356 GBF-0359 GBF-0453 GBF-0486 GBF-0499 GBF-0508 GBF-0524 GBF-0552 GBF-0639 GBF-0640 |
| GB-10-07 | GBF-0023 GBF-0105 GBF-0116 GBF-0121 GBF-0126 GBF-0127 GBF-0129 GBF-0131 GBF-0133 GBF-0136 GBF-0164 GBF-0165 GBF-0166 GBF-0167 GBF-0168 GBF-0169 GBF-0170 GBF-0171 GBF-0172 GBF-0174 GBF-0176 GBF-0232 GBF-0234 GBF-0239 GBF-0242 GBF-0243 GBF-0356 GBF-0359 GBF-0381 GBF-0382 GBF-0398 GBF-0419 GBF-0463 GBF-0464 GBF-0466 GBF-0467 GBF-0468 GBF-0470 GBF-0472 GBF-0473 GBF-0475 GBF-0476 GBF-0478 GBF-0479 GBF-0485 GBF-0486 GBF-0496 GBF-0566 GBF-0595 GBF-0629 GBF-0638 GBF-0639 |
| GB-10-08 | GBF-0105 GBF-0116 GBF-0121 GBF-0126 GBF-0127 GBF-0129 GBF-0131 GBF-0133 GBF-0136 GBF-0166 GBF-0167 GBF-0168 GBF-0169 GBF-0170 GBF-0171 GBF-0172 GBF-0174 GBF-0194 GBF-0232 GBF-0234 GBF-0239 GBF-0242 GBF-0243 GBF-0356 GBF-0381 GBF-0419 GBF-0453 GBF-0458 GBF-0463 GBF-0464 GBF-0466 GBF-0467 GBF-0468 GBF-0470 GBF-0472 GBF-0473 GBF-0475 GBF-0476 GBF-0478 GBF-0485 GBF-0486 GBF-0499 GBF-0508 GBF-0524 |
| GB-10-09 | GBF-0165 GBF-0174 GBF-0241 GBF-0243 GBF-0356 GBF-0359 GBF-0382 GBF-0398 GBF-0552 GBF-0639 GBF-0640 GBF-0644 GBF-0693 |
| GB-10-10 | GBF-0151 GBF-0166 GBF-0173 GBF-0205 GBF-0206 GBF-0209 GBF-0228 GBF-0235 GBF-0241 GBF-0243 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0356 GBF-0358 GBF-0359 GBF-0419 GBF-0509 GBF-0514 GBF-0552 GBF-0553 GBF-0557 GBF-0564 GBF-0568 GBF-0582 GBF-0591 GBF-0592 GBF-0593 GBF-0594 GBF-0595 GBF-0637 GBF-0640 GBF-0648 GBF-0651 GBF-0653 GBF-0669 GBF-0671 GBF-0673 GBF-0681 GBF-0693 |
| GB-10-11 | GBF-0026 GBF-0105 GBF-0166 GBF-0170 GBF-0171 GBF-0356 GBF-0359 GBF-0405 GBF-0419 GBF-0486 GBF-0499 GBF-0524 |
| GB-11-01 | GBF-0197 GBF-0234 GBF-0358 GBF-0359 GBF-0385 GBF-0698 GBF-0699 GBF-0702 |
| GB-11-02 | GBF-0103 GBF-0106 GBF-0234 GBF-0243 GBF-0356 GBF-0359 GBF-0498 GBF-0551 |
| GB-11-03 | GBF-0111 GBF-0136 GBF-0197 GBF-0198 GBF-0356 GBF-0358 GBF-0359 GBF-0399 GBF-0444 GBF-0478 GBF-0619 |
| GB-11-04 | GBF-0103 GBF-0104 GBF-0105 GBF-0111 GBF-0116 GBF-0121 GBF-0123 GBF-0126 GBF-0127 GBF-0129 GBF-0131 GBF-0133 GBF-0136 GBF-0166 GBF-0167 GBF-0168 GBF-0169 GBF-0170 GBF-0171 GBF-0172 GBF-0174 GBF-0232 GBF-0234 GBF-0239 GBF-0242 GBF-0243 GBF-0381 GBF-0384 GBF-0419 GBF-0444 GBF-0455 GBF-0463 GBF-0464 GBF-0466 GBF-0467 GBF-0468 GBF-0470 GBF-0472 GBF-0473 GBF-0475 GBF-0476 GBF-0478 GBF-0485 GBF-0486 GBF-0498 |
| GB-11-05 | GBF-0105 GBF-0108 GBF-0109 GBF-0234 GBF-0406 GBF-0414 GBF-0415 GBF-0499 |
| GB-11-06 | GBF-0105 GBF-0116 GBF-0121 GBF-0126 GBF-0127 GBF-0129 GBF-0131 GBF-0133 GBF-0136 GBF-0139 GBF-0166 GBF-0167 GBF-0168 GBF-0169 GBF-0170 GBF-0171 GBF-0172 GBF-0174 GBF-0232 GBF-0234 GBF-0239 GBF-0242 GBF-0243 GBF-0381 GBF-0419 GBF-0463 GBF-0464 GBF-0466 GBF-0467 GBF-0468 GBF-0470 GBF-0472 GBF-0473 GBF-0475 GBF-0476 GBF-0478 GBF-0485 GBF-0486 GBF-0499 |
| GB-11-07 | GBF-0105 GBF-0128 GBF-0129 GBF-0133 GBF-0134 GBF-0136 GBF-0359 GBF-0444 GBF-0449 GBF-0453 GBF-0465 GBF-0466 GBF-0471 GBF-0473 GBF-0474 GBF-0478 |
| GB-11-08 | GBF-0105 GBF-0111 GBF-0116 GBF-0120 GBF-0121 GBF-0124 GBF-0126 GBF-0127 GBF-0129 GBF-0131 GBF-0133 GBF-0136 GBF-0166 GBF-0167 GBF-0168 GBF-0169 GBF-0170 GBF-0171 GBF-0172 GBF-0174 GBF-0232 GBF-0234 GBF-0239 GBF-0242 GBF-0243 GBF-0356 GBF-0381 GBF-0419 GBF-0444 GBF-0449 GBF-0453 GBF-0463 GBF-0464 GBF-0466 GBF-0467 GBF-0468 GBF-0470 GBF-0472 GBF-0473 GBF-0475 GBF-0476 GBF-0478 GBF-0485 GBF-0486 GBF-0499 GBF-0503 |
| GB-11-09 | GBF-0088 GBF-0121 GBF-0130 GBF-0133 GBF-0234 GBF-0240 GBF-0356 GBF-0359 GBF-0381 GBF-0444 GBF-0449 GBF-0453 GBF-0465 GBF-0466 GBF-0469 GBF-0471 |
| GB-11-10 | GBF-0014 GBF-0105 GBF-0122 GBF-0166 GBF-0356 GBF-0383 GBF-0419 GBF-0453 GBF-0454 GBF-0499 GBF-0524 |
| GB-12-02 | GBF-0151 GBF-0230 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0411 GBF-0698 GBF-0703 |
| GB-12-04 | GBF-0151 GBF-0212 GBF-0230 GBF-0270 GBF-0272 GBF-0286 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0411 |
| GB-12-05 | GBF-0149 GBF-0151 GBF-0219 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0383 GBF-0400 GBF-0605 GBF-0679 |
| GB-12-06 | GBF-0077 GBF-0078 GBF-0151 GBF-0229 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0425 GBF-0441 |
| GB-12-07 | GBF-0149 GBF-0151 GBF-0192 GBF-0193 GBF-0195 GBF-0270 GBF-0272 GBF-0286 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0406 GBF-0458 |
| GB-12-08 | GBF-0026 GBF-0154 GBF-0155 GBF-0198 GBF-0199 GBF-0270 GBF-0272 GBF-0277 GBF-0290 GBF-0292 GBF-0356 GBF-0359 GBF-0373 GBF-0399 GBF-0405 GBF-0411 GBF-0453 GBF-0717 GBF-0719 GBF-0723 GBF-0725 |
| GB-13-01 | GBF-0023 GBF-0212 GBF-0223 GBF-0225 GBF-0694 GBF-0695 |
| GB-13-02 | GBF-0023 GBF-0212 GBF-0225 GBF-0358 GBF-0383 GBF-0394 GBF-0400 GBF-0404 GBF-0420 GBF-0465 GBF-0486 GBF-0487 GBF-0614 GBF-0694 GBF-0695 GBF-0696 |
| GB-13-03 | GBF-0212 GBF-0227 GBF-0663 GBF-0695 GBF-0723 |
| GB-13-04 | GBF-0212 GBF-0227 GBF-0231 GBF-0385 GBF-0413 GBF-0667 GBF-0695 GBF-0717 GBF-0719 GBF-0723 GBF-0725 |
| GB-13-05 | GBF-0023 GBF-0089 GBF-0187 GBF-0212 GBF-0223 GBF-0274 GBF-0446 GBF-0489 GBF-0491 GBF-0523 GBF-0694 GBF-0706 |
| GB-13-07 | GBF-0026 GBF-0405 GBF-0720 GBF-0721 GBF-0722 GBF-0723 |
| GB-13-08 | GBF-0005 GBF-0008 GBF-0009 GBF-0581 GBF-0582 GBF-0653 |
| GB-14-03 | GBF-0023 GBF-0151 GBF-0192 GBF-0212 GBF-0243 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0379 GBF-0601 GBF-0700 |
| GB-14-04 | GBF-0151 GBF-0212 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0336 GBF-0354 GBF-0358 GBF-0359 GBF-0718 GBF-0723 |
| GB-14-05 | GBF-0023 GBF-0151 GBF-0192 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0295 GBF-0336 GBF-0354 GBF-0356 GBF-0358 GBF-0359 GBF-0379 GBF-0516 GBF-0601 GBF-0624 |
| GB-14-06 | GBF-0023 GBF-0151 GBF-0212 GBF-0230 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0336 GBF-0354 GBF-0358 GBF-0359 GBF-0411 GBF-0624 GBF-0700 |
| GB-15-01 | GBF-0151 GBF-0186 GBF-0187 GBF-0194 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0446 GBF-0458 |
| GB-15-02 | GBF-0166 GBF-0194 GBF-0243 GBF-0356 GBF-0359 GBF-0419 GBF-0458 GBF-0524 |
| GB-15-03 | GBF-0151 GBF-0192 GBF-0194 GBF-0212 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0458 GBF-0700 |
| GB-15-04 | GBF-0166 GBF-0170 GBF-0194 GBF-0236 GBF-0356 GBF-0419 GBF-0458 GBF-0486 GBF-0499 GBF-0524 |
| GB-15-05 | GBF-0166 GBF-0170 GBF-0171 GBF-0175 GBF-0194 GBF-0356 GBF-0359 GBF-0419 GBF-0458 GBF-0486 GBF-0499 GBF-0524 |
| GB-15-06 | GBF-0166 GBF-0192 GBF-0194 GBF-0356 GBF-0359 GBF-0419 GBF-0458 GBF-0524 |
| GB-16-01 | GBF-0094 GBF-0192 GBF-0193 GBF-0195 GBF-0274 GBF-0359 GBF-0458 GBF-0489 GBF-0544 |
| GB-16-02 | GBF-0024 GBF-0149 GBF-0192 GBF-0193 GBF-0195 GBF-0274 GBF-0354 GBF-0359 GBF-0402 GBF-0406 GBF-0458 GBF-0489 GBF-0527 |
| GB-16-03 | GBF-0018 GBF-0171 GBF-0186 GBF-0192 GBF-0193 GBF-0195 GBF-0356 GBF-0359 GBF-0387 GBF-0458 GBF-0465 GBF-0486 GBF-0487 |
| GB-16-04 | GBF-0151 GBF-0192 GBF-0193 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0458 |
| GB-16-05 | GBF-0151 GBF-0192 GBF-0193 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0458 |
| GB-16-06 | GBF-0018 GBF-0180 GBF-0192 GBF-0195 GBF-0274 GBF-0359 GBF-0387 GBF-0458 GBF-0489 GBF-0567 |
| GB-16-07 | GBF-0171 GBF-0180 GBF-0192 GBF-0195 GBF-0202 GBF-0356 GBF-0359 GBF-0458 GBF-0486 GBF-0517 GBF-0566 GBF-0567 |
| GB-16-08 | GBF-0166 GBF-0171 GBF-0172 GBF-0192 GBF-0194 GBF-0356 GBF-0359 GBF-0419 GBF-0453 GBF-0458 GBF-0486 GBF-0499 GBF-0508 GBF-0524 |
| GB-16-09 | GBF-0026 GBF-0192 GBF-0195 GBF-0359 GBF-0405 GBF-0458 |
| GB-16-10 | GBF-0151 GBF-0192 GBF-0212 GBF-0270 GBF-0272 GBF-0286 GBF-0287 GBF-0290 GBF-0294 GBF-0354 GBF-0358 GBF-0359 GBF-0458 |
| GB-16-11 | GBF-0151 GBF-0192 GBF-0212 GBF-0270 GBF-0272 GBF-0287 GBF-0290 GBF-0294 GBF-0336 GBF-0354 GBF-0358 GBF-0359 GBF-0458 GBF-0700 |
| GB-16-12 | GBF-0192 GBF-0193 GBF-0195 GBF-0274 GBF-0359 GBF-0458 GBF-0489 GBF-0723 |
| GB-16-13 | GBF-0192 GBF-0194 GBF-0195 GBF-0356 GBF-0359 GBF-0405 GBF-0456 GBF-0457 GBF-0458 |

---

## Historical roadmap and Work Contract blocks (not the v1 queue)


Baseline GitHub main `4784d9955044836e4f0ac7389970ced622911200`, 50/181 checked, 131 open. Local Git snapshot reconstructed from the supplied ZIP; it is not the upstream commit object. Exact main CI: Integrated 47610081726, Android 47610081713.

> **SUPERSEDED 2026-12-09 as the work queue by [AGENTS.md](AGENTS.md) (688 files = 339 complete + 318 partial + 31 not started; 349 attempts).** This ledger (584 rows at baseline 4784d99) stays as historical mapping/evidence; the frozen plan covers all 657 tracked files at main 0b339c7 plus 31 reserved new files.

## Mandatory Project Tree file queue — owner instruction 2026-12-06

[AGENTS.md](AGENTS.md) is the controlling file-first policy. The owner prohibits section-wise/feature-wise implementation and hopping between unfinished files. The inventories, acceptance mappings and historical candidate batches below are reference material only. Use them to derive a dependency-ordered list of unique file paths for the assigned scope; do not execute the section or batch headings as work orders.

Before editing, audit current main and all relevant dependencies and tests read-only, map every remaining feature responsibility and connection to its owning file, and record the ordered queue. Complete one file's whole contract, including imports, exports, validation, errors and interfaces; verify, commit and push it before writing the next file. A test file has its own ordered turn. Generated Builder outputs are final build steps, not manual patches. An unresolved blocker stops the active queue. Only an explicitly documented integration regression permits reopening a completed file.

Maintain this ledger for each assigned queue (one row per unique path, not one row per feature):

| Order | File path | All feature IDs and file acceptance obligations | Status | Pushed commit | Verification evidence / blocker |
|---|---|---|---|---|---|
| — | Populate from current tree before implementation | Complete contract across all mapped sections | Pending | — | — |

Allowed states: pending, active (one per contributor), blocked, pushed-awaiting-integration, complete. Only complete files count in X/N. Report X/N and remaining files after every task. A file does not become complete merely because it was changed or pushed. Blueprint ticks follow verified end-to-end feature completion across all mapped files; never inflate counts. Merge the assigned queue only after full integration and exact-head CI, without crossing another contributor's ownership.

## Execution rules and evidence

One canonical authority per capability; no production migration, secrets, fabricated observations, duplicate engine or live mutation. No file is done unless the actual behavior, tests, runtime caller and gate all pass. A local structural gate does not certify PostgreSQL/browser/APK/owner evidence. Generated Builder files only from `python builder/make.py`.

**Readiness:** inventory and all unchecked acceptance conditions mapped; A01 has executable contracts. Other ownership paths and batches below are audit candidates, not approved final per-file contracts. Static call edges are lexical/import evidence, not proof of authenticated runtime reachability. Complete semantic contracts and branch review before freezing the roadmap. Do not equate this draft with Phase 0 completion.

## Broker integration coding rule — 2026-12-08

The [shared execution rule in the Master Blueprint](MASTER_BLUEPRINT.md#shared-execution-core-broker-adapters-only-owner-decision-2026-12-08) applies to Kotak, Groww, Upstox, Dhan and any future broker. Before writing a broker file, audit the existing common dispatch, risk, account binding, order ledger, and reconciliation modules and the target adapter. Assign each requirement to its existing owning file. Write a provider-specific file only for a genuine API/session/protocol or capability difference; this is not permission to clone an engine or to move all logic into one large base file.

1. Prove that the owner-selected saved execution account resolves to the correct registered adapter, independently of the market-data source. Block missing, mismatched, or uncertified routes; do not fall back to another broker.
2. Reuse the same risk checks, claim/submit/cancel coordination, ledger, fill handling, and uncertain-outcome recovery. For Kotak, connect only native API/session and response handling to those existing contracts; preserve every Live gate.
3. Reuse shared contract tests and add only broker wire-shape/capability fixtures. Cover exact account routing, reject/partial fill/cancel, timeout without resend and read-only recovery. Validate and push each finished file before touching the next. Exact-head CI and separately authorized runtime evidence remain release gates; no real order is sent in development.

## Open PR reuse / supersession decisions

| PR | Exact head | Decision before implementation |
|---|---|---|
| #191 | `1bdab31e34265038932c5fd573b25fe6b639376e` | Do not merge colliding market_005/006; retain existing main chain; review core 036–038 schema needs separately. |
| #190 | `76aafd913c2413ec775fcb8deab335e69b706317` | Preserve existing central archive scheduler and storage guard from merged #193; review any remaining sweep checkpoint behavior, no second scheduler. |
| #189 | `7a0868c0b64329fe43eeecb1c2e438a7b74e7bce` | Reuse exact expiry risk/leg scenario tests where still missing; browser failure prevents merge as-is. |
| #169 | `045a4fc7b7e1976714ba3525e6c559c1dd904456` | Compare calculator math against already accepted main calculator evidence; do not restore older tracker or duplicate pricing. |
| #168 | `b043b4b807970464990bdbae0ad911962ed56bbe` | Review authorized navigation prewarm and generation fences in performance batch. |
| #166 | `7f7367297f95c1a8ff3b34c4e137e1df285c8940` | Compare contextual navigation with current canonical quick-nav; do not overwrite generated Builder. |

PR metadata and changed files reviewed. Full branch diffs/ancestry and cherry-pick review remain outstanding; no remote PR closed. Direct GitHub git transport is unavailable in this environment.

## A01 — executable schema/runtime contract (7 files)

External evidence: exact-head Integrated PostgreSQL and authenticated browser; Android workflow where required. Local command: `python backend/tools/file_gate.py --batch A01 --base <local roadmap commit>`. Named unittest identifiers are below. This batch may not tick GB-01-11 or price/filing coverage from local fixtures.

```json work-contract
{
  "batch": "A01",
  "contracts": [
    {
      "file": "backend/pg_migrations/core/versions/036_runtime_reconciliation.py",
      "items": [
        "GB-01-11"
      ],
      "symbols_required": [
        "revision",
        "down_revision",
        "upgrade",
        "downgrade",
        "literal:public.alembic_version",
        "literal:legacy_import_owner_reconciliation"
      ],
      "behavior": [
        "Append only from core_035; preserve existing history.",
        "Read-only revision visibility for the three existing core role groups; no DDL or metadata writes.",
        "Index existing immutable owner import receipt path, preserving FORCE RLS.",
        "Reject destructive downgrade."
      ],
      "callers_required": [
        {
          "file": "backend/pg_migrate.py",
          "scope": "HEADS",
          "reference": "core_036"
        },
        {
          "file": "backend/pg_migrate.py",
          "scope": "migrate",
          "reference": "command.upgrade"
        },
        {
          "file": "backend/gb_backend/database/pg_runtime.py",
          "scope": "RuntimePool.__init__",
          "reference": "public.alembic_version"
        }
      ],
      "tests_required": [
        "backend/test_pg_migrate.py::Tests.test_revision_heads",
        "backend/test_pg_migrate.py::Tests.test_offline_sql",
        "backend/test_pg_migrate.py::Tests.test_runtime_schema_acl_migrations"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/pg_migrations/market/versions/008_source_evidence.py",
      "items": [
        "GB-01-02",
        "GB-01-06",
        "GB-01-07",
        "GB-01-11"
      ],
      "symbols_required": [
        "revision",
        "down_revision",
        "upgrade",
        "downgrade",
        "literal:gb_market.daily_price_basis",
        "literal:financial_filing_order",
        "literal:public.alembic_version"
      ],
      "behavior": [
        "Append only from market_007; historical price observations remain unchanged.",
        "Store exact original acquisition basis with FK to immutable daily observation, Yahoo only.",
        "Reader SELECT; ingest SELECT/INSERT; no public writes.",
        "Reject impossible future inserts with filing day before period; preserve old rows.",
        "Index latest financial lookup and refuse downgrade."
      ],
      "callers_required": [
        {
          "file": "backend/pg_migrate.py",
          "scope": "HEADS",
          "reference": "market_008"
        },
        {
          "file": "backend/pg_migrate.py",
          "scope": "migrate",
          "reference": "command.upgrade"
        },
        {
          "file": "backend/gb_backend/database/pg_runtime.py",
          "scope": "RuntimePool.__init__",
          "reference": "public.alembic_version"
        }
      ],
      "tests_required": [
        "backend/test_pg_migrate.py::Tests.test_revision_heads",
        "backend/test_pg_migrate.py::Tests.test_offline_sql",
        "backend/test_pg_migrate.py::Tests.test_runtime_schema_acl_migrations"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/pg_migrate.py",
      "items": [
        "GB-01-11"
      ],
      "symbols_required": [
        "HEADS",
        "config_for",
        "migrate",
        "run",
        "main"
      ],
      "behavior": [
        "Map both exact target database names and heads.",
        "Wrong target rejected before migration.",
        "Serialize migration runners by transaction advisory lock; bounded statement/lock timeout.",
        "Require exact resulting revision; rollback check mode; explicit development confirmation for apply.",
        "Never expose connection secrets."
      ],
      "callers_required": [
        {
          "file": "backend/pg_runtime_ci.py",
          "scope": "main",
          "reference": "migrate(c,target)"
        },
        {
          "file": "backend/gb_backend/database/pg_provision.py",
          "scope": "module",
          "reference": "HEADS"
        }
      ],
      "tests_required": [
        "backend/test_pg_migrate.py::Tests.test_revision_heads",
        "backend/test_pg_migrate.py::Tests.test_wrong_target",
        "backend/test_pg_migrate.py::Tests.test_unknown_target",
        "backend/test_pg_migrate.py::Tests.test_migration_serializes_and_checks_revision",
        "backend/test_pg_migrate.py::Tests.test_offline_sql"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/database/pg_runtime.py",
      "items": [
        "GB-01-11",
        "GB-12-08"
      ],
      "symbols_required": [
        "SERVICES",
        "RuntimePool",
        "RuntimePool.__init__",
        "RuntimePool._transaction",
        "RuntimePool.workspace",
        "RuntimePool.transaction",
        "RuntimePool.dispose"
      ],
      "behavior": [
        "Validate pool/port types and bounded range.",
        "Check login, role flags, membership, clean owner context and exact schema on every checkout.",
        "Roll back failed checkout; do not hand out mismatched connections.",
        "Set bounded transaction timeouts, safe search path, reader read-only and transaction-local trusted UUID.",
        "Reject unscoped workspace and wrong service; dispose pool."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/database/pg_provision.py",
          "scope": "verify",
          "reference": "RuntimePool("
        },
        {
          "file": "backend/pg_runtime_ci.py",
          "scope": "main",
          "reference": "RuntimePool("
        }
      ],
      "tests_required": [
        "backend/test_pg_migrate.py::Tests.test_runtime_checkout_rejects_schema_and_scope_drift",
        "backend/test_pg_migrate.py::Tests.test_runtime_pool_bounds_and_scope",
        "backend/test_pg_migrate.py::Tests.test_runtime_schema_acl_migrations"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/database/pg_provision.py",
      "items": [
        "GB-01-11",
        "GB-12-08"
      ],
      "symbols_required": [
        "locked",
        "credentials",
        "provision",
        "verify",
        "reconcile",
        "main"
      ],
      "behavior": [
        "Preserve staged encrypted vault and idempotent five restricted logins.",
        "Verify exact database, schema, no migration write privilege, no cross-database access.",
        "No passwords printed, rotated or silently reset.",
        "Read-only reconciliation reports stored import receipt counts, not data completeness.",
        "Explicit development apply confirmation retained."
      ],
      "callers_required": [
        {
          "file": "backend/pg_runtime_ci.py",
          "scope": "main",
          "reference": "provision("
        },
        {
          "file": "backend/pg_runtime_ci.py",
          "scope": "main",
          "reference": "reconcile("
        },
        {
          "file": "backend/gb_backend/database/pg_provision.py",
          "scope": "main",
          "reference": "reconcile("
        }
      ],
      "tests_required": [
        "backend/test_pg_migrate.py::Tests.test_runtime_schema_acl_migrations",
        "backend/test_pg_migrate.py::Tests.test_runtime_checkout_rejects_schema_and_scope_drift"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/test_pg_migrate.py",
      "items": [
        "GB-01-11",
        "GB-01-02",
        "GB-01-06"
      ],
      "symbols_required": [
        "Tests.test_revision_heads",
        "Tests.test_offline_sql",
        "Tests.test_runtime_schema_acl_migrations",
        "Tests.test_migration_serializes_and_checks_revision",
        "Tests.test_runtime_checkout_rejects_schema_and_scope_drift",
        "Tests.test_runtime_pool_bounds_and_scope"
      ],
      "behavior": [
        "Execute both full migration chains offline.",
        "Assert additive schemas, exact heads and read-only metadata permissions.",
        "Exercise serialized migration and mismatch rejection.",
        "Exercise checkout success, stale schema and leaked owner scope failure using explicit mock DB connection.",
        "Exercise invalid runtime bounds and trusted UUID requirements."
      ],
      "callers_required": [
        {
          "file": ".github/workflows/data-tests.yml",
          "scope": "module",
          "reference": "python -m unittest discover -s backend"
        }
      ],
      "tests_required": [
        "backend/test_pg_migrate.py::Tests.test_revision_heads",
        "backend/test_pg_migrate.py::Tests.test_offline_sql",
        "backend/test_pg_migrate.py::Tests.test_runtime_schema_acl_migrations",
        "backend/test_pg_migrate.py::Tests.test_migration_serializes_and_checks_revision",
        "backend/test_pg_migrate.py::Tests.test_runtime_checkout_rejects_schema_and_scope_drift",
        "backend/test_pg_migrate.py::Tests.test_runtime_pool_bounds_and_scope",
        "backend/test_pg_migrate.py::Tests.test_wrong_target",
        "backend/test_pg_migrate.py::Tests.test_unknown_target",
        "backend/test_pg_migrate.py::Tests.test_downgrade_disabled"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/pg_runtime_ci.py",
      "items": [
        "GB-01-11",
        "GB-01-02",
        "GB-01-06"
      ],
      "symbols_required": [
        "main",
        "exercise_schema_evidence"
      ],
      "behavior": [
        "Only disposable GitHub Actions cluster.",
        "Use all five real service connections to verify exact head and no metadata writes.",
        "Test immutable price basis FK and market reader denial, invalid filing chronology rejection.",
        "Call read-only reconciliation on actual stored receipts; do not claim coverage.",
        "Retain existing RLS and owner-isolation assertions."
      ],
      "callers_required": [
        {
          "file": ".github/workflows/data-tests.yml",
          "scope": "module",
          "reference": "python backend/pg_runtime_ci.py"
        }
      ],
      "tests_required": [
        "backend/test_pg_migrate.py::Tests.test_runtime_schema_acl_migrations",
        "backend/test_pg_migrate.py::Tests.test_runtime_checkout_rejects_schema_and_scope_drift"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    }
  ]
}
```

## Historical acceptance-to-file mapping (131 open items at baseline; reference only)

### GB-01-01 — open
NSE active instrument universe with stable instrument IDs, delistings and exchange metadata.

Ordered candidate ownership: `backend/gb_backend/database/pg_market.py` → `backend/gb_backend/database/reference_plans.py` → `backend/gb_backend/database/reference_store.py` → `backend/reference_ingest.py` → `backend/gb_backend/database/pg_identity.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_derivative_archive.py`, `backend/test_gap_recovery.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gap_recovery.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_reference_coverage.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_reference_ingest.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-01-02 — open
Historical equity OHLCV ingestion (Yahoo Finance), full available coverage, provenance and adjusted/unadjusted distinction.

Ordered candidate ownership: `backend/equity_ingest.py` → `backend/gb_backend/database/pg_market.py` → `backend/gb_backend/database/market_inspector.py` → `backend/central_archive_sync.py`.
Existing test references: `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/test_central_archive_sync.py`, `backend/test_derivative_archive.py`, `backend/test_reference_coverage.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_central_archive_sync.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_reference_coverage.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-01-03 — open
Historical spot/index candles with verified session calendar and gaps.

Ordered candidate ownership: `backend/gb_backend/database/pg_index_minutes.py` → `backend/gb_backend/market_data/chart_sessions.py` → `backend/gb_backend/market_data/observation_gaps.py` → `backend/gb_backend/database/reference_store.py`.
Existing test references: `backend/pg_derivative_ci.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_reference_ci.py`, `backend/test_chart_sessions.py`, `backend/test_observation_gaps.py`, `backend/test_reference_coverage.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_chart_sessions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_observation_gaps.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_reference_coverage.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-01-04 — open
Historical futures price, volume and OI.

Ordered candidate ownership: `backend/futures.py` → `backend/gb_backend/database/derivative_identity.py` → `backend/gb_backend/database/derivative_store.py` → `backend/gb_backend/database/derivative_reader.py` → `backend/gb_backend/database/derivative_plans.py` → `backend/central_archive_sync.py`.
Existing test references: `backend/pg_derivative_ci.py`, `backend/test_central_archive_sync.py`, `backend/test_derivative_archive.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_central_archive_sync.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-01-05 — open
Dhan expired options history with contract/expiry/strike/lot metadata.

Ordered candidate ownership: `backend/gb_backend/brokers/dhan/dhan_ingest.py` → `backend/gb_backend/brokers/dhan/dhan_manifest.py` → `backend/gb_backend/database/derivative_identity.py` → `backend/gb_backend/database/derivative_store.py` → `backend/central_archive_sync.py`.
Existing test references: `backend/pg_derivative_ci.py`, `backend/test_central_archive_sync.py`, `backend/test_derivative_archive.py`, `backend/test_dhan_ingest.py`, `backend/test_dhan_manifest.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_central_archive_sync.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dhan_ingest.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dhan_manifest.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-01-06 — open
Financial statements: income, balance sheet and cash flow with filing dates.

Ordered candidate ownership: `backend/reference_ingest.py` → `backend/normalize_data.py` → `backend/gb_backend/database/financial_facts.py` → `backend/gb_backend/database/pg_market.py` → `backend/gb_backend/database/reference_store.py`.
Existing test references: `backend/pg_derivative_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/test_gap_recovery.py`, `backend/test_normalize_data.py`, `backend/test_reference_coverage.py`, `backend/test_reference_ingest.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_gap_recovery.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_normalize_data.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_reference_coverage.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_reference_ingest.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-01-07 — open
Fundamentals, valuation ratios and historical shareholding filings.

Ordered candidate ownership: `backend/shareholding_ingest.py` → `backend/normalize_data.py` → `backend/gb_backend/database/financial_facts.py` → `backend/gb_backend/database/reference_store.py` → `backend/gb_backend/database/pg_market.py`.
Existing test references: `backend/pg_derivative_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/test_normalize_data.py`, `backend/test_reference_coverage.py`, `backend/test_shareholding_ingest.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_normalize_data.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_reference_coverage.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_shareholding_ingest.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-01-08 — open
Corporate actions, earnings, announcements and events.

Ordered candidate ownership: `backend/reference_ingest.py` → `backend/gb_backend/database/reference_plans.py` → `backend/gb_backend/database/reference_store.py` → `backend/gb_backend/database/pg_market.py`.
Existing test references: `backend/pg_derivative_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/test_derivative_archive.py`, `backend/test_gap_recovery.py`, `backend/test_reference_coverage.py`, `backend/test_reference_ingest.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gap_recovery.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_reference_coverage.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_reference_ingest.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-01-09 — open
Live feeds with selected account, timestamps, freshness, reconnect and bounded backfill.

Ordered candidate ownership: `backend/gb_backend/market_data/live_tick_cache.py` → `backend/gb_backend/legacy/tick_journal.py` → `backend/gb_backend/legacy/async_tick_writer.py` → `backend/gb_backend/market_data/feed_failover.py` → `backend/gb_backend/market_data/dedicated_feed_worker.py` → `backend/gb_backend/workspace/groww.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/test_async_tick_writer.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_groww_callback.py`, `backend/test_groww_readonly.py`, `backend/test_kotak_index_stream.py`, `backend/test_live_tick_cache.py`, `backend/test_market_data_engine.py`, `backend/test_strategy_dispatch.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_async_tick_writer.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dedicated_feed_worker.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_feed_failover.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_callback.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-01-10 — open
Daily missing-data detection, incremental fetch, retry, pause/resume and low-storage guard.

Ordered candidate ownership: `backend/central_archive_sync.py` → `backend/central_sync.py` → `backend/gap_recovery.py` → `backend/gb_backend/market_data/observation_gaps.py` → `backend/gb_backend/reliability/guardian.py` → `backend/equity_ingest.py`.
Existing test references: `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_central_archive_sync.py`, `backend/test_central_pause.py`, `backend/test_central_sync.py`, `backend/test_gap_recovery.py`, `backend/test_guardian_stress.py`, `backend/test_observation_gaps.py`, `backend/test_reference_coverage.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_central_archive_sync.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_central_pause.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_central_sync.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gap_recovery.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-01-11 — open
PostgreSQL central source of truth, role separation, migrations and reconciliation; local caches only.

Ordered candidate ownership: `backend/pg_migrate.py` → `backend/gb_backend/database/pg_runtime.py` → `backend/gb_backend/database/pg_provision.py` → `backend/database_inventory.py` → `backend/pg_runtime_ci.py` → `backend/legacy_import.py` → `backend/migration_preflight.py`.
Existing test references: `backend/legacy_import_ci.py`, `backend/pg_runtime_ci.py`, `backend/test_database_inventory.py`, `backend/test_migration_preflight.py`, `backend/test_pg_migrate.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_database_inventory.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_migration_preflight.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_pg_migrate.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-02-01 — open
Market overview: indices, breadth, sectors, watchlists and verified market status.

Ordered candidate ownership: `builder/src_py/84a_mdata_core.py` → `builder/src_py/84c_mkt_api.py` → `builder/ui/js/85_home.js` → `backend/gb_backend/web/desk_instrument_view.py` → `backend/gb_backend/database/pg_market.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/pg_market_ci.py`, `backend/test_alert_evidence.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_alert_evidence.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-02-03 — open
Instrument technical, fundamental, financial, volume, derivatives, news and risk panels backed by real evidence.

Ordered candidate ownership: `backend/gb_backend/web/desk_instrument_view.py` → `backend/gb_backend/ai/instrument_research.py` → `backend/gb_backend/database/financial_facts.py` → `backend/gb_backend/ai/market_workbench.py` → `backend/gb_backend/database/derivative_reader.py` → `backend/gb_backend/database/pg_market.py`.
Existing test references: `backend/lab_market_workbench_browser.py`, `backend/pg_derivative_ci.py`, `backend/pg_market_ci.py`, `backend/test_derivative_archive.py`, `backend/test_instrument_research.py`, `backend/test_market_workbench.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_instrument_research.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-02-08 — open
Relative Strength Matrix and comparative instrument/sector analysis.

Ordered candidate ownership: `backend/gb_backend/ai/research_evidence.py` → `backend/gb_backend/ai/workspace_research.py` → `backend/gb_backend/web/desk_instrument_view.py` → `backend/gb_backend/web/desk/research.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/pg_market_ci.py`, `backend/test_advanced_scan.py`, `backend/test_research_evidence.py`, `backend/test_scan_receipts.py`, `backend/test_workspace_research.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_advanced_scan.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_scan_receipts.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_workspace_research.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-02-11 — open
Strategy Library Setup Search: select an authorized saved strategy revision and scan the eligible instrument universe for instruments where its actual configured entry setup occurs; use the existing normalized strategy condition engine with exact case, leg, timeframe, session window, instrument/contract mapping and required inputs. Do not substitute a different setup or silently ignore conditions. Show matched case/rules, occurrence time, instrument identity and evidence; distinguish match, no match and unavailable/unsupported mapping. Multi-leg or option setups require contract/expiry/strike data where the rules depend on them. Scan-only: no strategy run, broker order or optimizer.

Ordered candidate ownership: `backend/gb_backend/strategy/setup_scan.py` → `backend/gb_backend/strategy/setup_sources.py` → `backend/gb_backend/strategy/setup_evidence.py` → `backend/gb_backend/strategy/pg_strategy_library.py` → `backend/gb_backend/database/pg_market.py` → `backend/gb_backend/web/desk/setup_scan_view.py`.
Existing test references: `backend/pg_index_minutes_ci.py`, `backend/pg_market_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `backend/test_setup_sources.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_scan.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_sources.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-02-12 — open
Historical scan / Backtest History: run the same saved scan or strategy setup against available historical observations with an explicit range, as-of semantics and coverage; selectable history bars or dates open matching instruments and exact filter evidence. Distinguish historical setup occurrences from hypothetical or actual trade results; no look-ahead, survivorship or fill guarantee.

Ordered candidate ownership: `backend/gb_backend/strategy/setup_scan.py` → `backend/gb_backend/strategy/setup_evidence.py` → `backend/gb_backend/ai/advanced_scan.py` → `backend/gb_backend/ai/scan_receipts.py` → `backend/gb_backend/web/desk/setup_scan_view.py` → `backend/gb_backend/web/desk/research.py` → `backend/gb_backend/database/pg_market.py`.
Existing test references: `backend/pg_index_minutes_ci.py`, `backend/pg_market_ci.py`, `backend/pg_workspace_browser.py`, `backend/test_advanced_scan.py`, `backend/test_portfolio_benchmark.py`, `backend/test_portfolio_positions.py`, `backend/test_scan_receipts.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `backend/test_setup_sources.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_advanced_scan.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_benchmark.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_positions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_scan_receipts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-02-13 — open
Advanced scan results workspace: searchable/sortable result table, configurable columns, pagination, symbol/sector/price/change/volume and matched indicator values when available, instrument/Workspace drilldown, CSV/Excel export, and optional alert creation from the exact saved scan via the existing scoped alert engine. Report scanned, matched, not matched and unknown counts with source timestamps and coverage.

Ordered candidate ownership: `backend/gb_backend/ai/advanced_scan.py` → `backend/gb_backend/ai/scan_receipts.py` → `backend/gb_backend/web/desk/research.py` → `backend/gb_backend/web/desk/setup_scan_view.py` → `builder/src_py/84d_alerts_engine.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/pg_market_ci.py`, `backend/pg_workspace_browser.py`, `backend/test_advanced_scan.py`, `backend/test_alert_evidence.py`, `backend/test_portfolio_benchmark.py`, `backend/test_portfolio_positions.py`, `backend/test_scan_receipts.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_advanced_scan.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_alert_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_benchmark.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_positions.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-11 — open
Blind Market Research: limited view in GB AI Home, complete research/admin control in Admin Panel.

Ordered candidate ownership: `backend/gb_backend/web/desk_gb_ai.py` → `backend/gb_backend/ai/gb_ai_validation.py` → `backend/gb_backend/ai/gb_ai_walkforward.py` → `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/web/desk_identity_api.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_desk_auth.py`, `backend/test_gb_ai_bootstrap.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_desk_auth.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_bootstrap.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_validation.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_walkforward.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-16 — open
Options Strategy Research Lab: top master contract selector for underlying, expiry, verified CE/PE strike/contracts and observed premium, with explicit Buy/Sell, lots, hedge roles and research entry premium as needed; import authorized saved strategy revisions or research-only drafts. All compatible added tools inherit exact selected contracts/legs; per-leg views and signed basket payoff/Greeks, premium, scenario/stress, historical setup and outcomes where verified derivatives data permits. Unresolved mappings and missing inputs are explicit. Reuse existing engines; no Paper/Live start or orders.

Ordered candidate ownership: `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/ai/lab_analytics.py` → `backend/gb_backend/database/derivative_reader.py` → `backend/gb_backend/web/desk/lab_dock.py` → `backend/gb_backend/web/desk/lab_tools.py` → `backend/gb_backend/web/desk/lab_market_workbench.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_research_artifacts.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_book.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-17 — open
Stock Portfolio Research Lab: top Add to Portfolio selector for authorized saved portfolio, read-only holdings or research-only stock basket, with selected instrument list, quantities/weights, remove and optional benchmark. All compatible tools inherit the same selected basket automatically; per-instrument tools select only members and aggregate tools consume whole basket. Analyze allocation, sector concentration, historical performance, correlation, volatility, drawdown, diversification and scenario/stress with explicit assumptions and coverage. Actual holdings remain read-only; no automatic rebalance or orders.

Ordered candidate ownership: `backend/gb_backend/ai/portfolio_book.py` → `backend/gb_backend/ai/portfolio_positions.py` → `backend/gb_backend/ai/portfolio_benchmark.py` → `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/web/desk/portfolio_book_view.py` → `backend/gb_backend/web/desk/lab_dock.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_benchmark.py`, `backend/test_portfolio_book.py`, `backend/test_portfolio_positions.py`, `backend/test_research_artifacts.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_benchmark.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_book.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_positions.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-18 — open
User-owned Workspace layouts: persist dock/slot positions, panel sizes, tool instances and approved research selections in PostgreSQL; save/restore named layouts and reopen on another authenticated session/device. Keep panel data private by default, validate tool IDs/permissions on restore, and never store credentials or trigger trading; test multi-tool desktop, Android touch/tap placement and responsive restore.

Ordered candidate ownership: `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/database/pg_market.py` → `backend/gb_backend/web/desk/lab_dock.py` → `backend/gb_backend/web/desk/lab_artifacts.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/pg_market_ci.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_research_artifacts.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_book.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-19 — open
Universal Green Bull Tool Registry: expose every existing authorized user-facing Green Bull engine, research view, chart, screener, mathematical calculator and analytics capability as a searchable categorized Toolbox item, including sections GB-04/05/06/07/08/09. One typed adapter per canonical tool; no parallel engines, dummy widgets or client-side credential access. Unsupported/admin-only tools remain explicitly gated; tool catalogue declares availability, dependencies, context types, permissions, data freshness and resource budget. Blank canvas mounts only user-added tools.

Ordered candidate ownership: `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/web/desk/lab_tools.py` → `backend/gb_backend/web/desk/lab_dock.py` → `backend/gb_backend/web/desk/lab_engine_views.py` → `backend/gb_backend/web/desk/lab_market_workbench.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_research_artifacts.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_book.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-20 — open
Multi-Workspace shell and adaptive docking: named tabs/projects, blank canvas plus optional equity/options/portfolio/custom templates, persistent top Lab master selection, snap grid, split panes, drag/drop, resize, reorder, collapse, maximize/fullscreen, undo/redo placement, keyboard and Android touch controls, responsive stacked mode. Templates opt-in; stable tool and Workspace IDs; new tools inherit current Lab selection, explicit local overrides allowed. Closing a panel never stops a server trading run.

Ordered candidate ownership: `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/web/desk/lab_dock.py` → `backend/gb_backend/web/desk/lab_artifacts.py` → `backend/gb_backend/web/desk/client.py` → `backend/gb_backend/web/desk/styles.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_research_artifacts.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_book.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-21 — open
Typed Research Context Bus: default Lab-level publish/subscribe for master selection (instrument/contract, strategy revision, portfolio/weights, timeframe, as-of, scenario); compatible tools automatically inherit current context on mount and refresh on revision change. Explicit named linked groups, follow/unlink/pin/override, validated types and units, generation fences, cycle prevention, deterministic propagation and shared subscription reuse. Separate Labs stay isolated; incompatible tools show unavailable inputs. Notes/sheets use explicit references without overwriting authored content.

Ordered candidate ownership: `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/web/desk/lab_dock.py` → `backend/gb_backend/web/desk/lab_tools.py` → `backend/gb_backend/web/desk/lab_market_workbench.py` → `backend/gb_backend/ai/prepared_math.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_prepared_math.py`, `backend/test_research_artifacts.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_book.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_prepared_math.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-22 — open
Scenario Lab and comparison boards: independent baseline and what-if branches for equity (price/earnings/valuation/volume), options (spot, IV, DTE, rates, strike, quantity, costs), portfolio (weights, shocks, cash, correlation, rebalancing assumptions); synchronized comparisons, waterfall/sensitivity tables and heatmaps where inputs support them. Every scenario has explicit assumptions, source timestamps, model limitations and immutable version; no automatic optimizer, forecast guarantee, actual-holdings mutation or trading side effect.

Ordered candidate ownership: `backend/gb_backend/ai/research_artifacts.py` → `backend/gb_backend/ai/lab_analytics.py` → `backend/gb_backend/ai/portfolio_positions.py` → `backend/gb_backend/web/desk/lab_artifacts.py` → `backend/gb_backend/web/desk/lab_dock.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_portfolio_positions.py`, `backend/test_research_artifacts.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_positions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-23 — open
Research Notebook / Notepad tool: plain text and rich structured research notes, headings, checklists, tables, tags, hypotheses, evidence and decision journal; link exact instrument, chart interval/drawing, strategy revision, scan match, run read-only receipt and research snapshot through permission-checked IDs, timestamps and citations. Markdown sanitized, bounded attachments, private autosave, revision conflicts/history, search and export; no script execution or broker secrets.

Ordered candidate ownership: `backend/gb_backend/ai/research_artifacts.py` → `backend/gb_backend/web/desk/lab_artifacts.py` → `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/database/pg_market.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/pg_market_ci.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_research_artifacts.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_book.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-24 — open
Research Spreadsheet tool: Excel-like editable grid with named sheets/ranges, cell references, safe allowlisted arithmetic/statistical/financial formulas, validation, formatting, filter/sort, fill, undo/redo, charts, CSV/XLSX import/export, formula dependency graph and cycle/error handling. GB functions such as GB.PRICE/GB.RSI/GB.IV use canonical authorized data/math adapters with units, as-of and provenance, return explicit unavailable errors, and permit pin-to-snapshot vs refresh. Bound sheet sizes, formula complexity and import size; disable macros, arbitrary code, external links and formula injection. No spreadsheet formula can submit orders or edit authoritative portfolios.

Ordered candidate ownership: `backend/gb_backend/ai/research_sheet.py` → `backend/gb_backend/ai/research_workbook.py` → `backend/gb_backend/ai/research_artifacts.py` → `backend/gb_backend/web/desk/lab_artifacts.py` → `backend/gb_backend/ai/lab_layout.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/pg_market_ci.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_research_artifacts.py`, `backend/test_research_workbook.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_book.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-25 — open
Cross-tool Data Workbench: user explicitly maps a selected scan result, table, calculated series, chart selection or research evidence to a typed dataset/range in another tool; read-only reference or immutable copy, filter/pivot/group, calculated columns, correlation tables, charts and linked highlights. Trace each derived cell/result to source/version/assumptions, enforce data visibility and units, handle stale/missing rows; no implicit writes back to source systems.

Ordered candidate ownership: `backend/gb_backend/ai/research_artifacts.py` → `backend/gb_backend/ai/research_sheet.py` → `backend/gb_backend/ai/research_workbook.py` → `backend/gb_backend/web/desk/lab_market_workbench.py` → `backend/gb_backend/web/desk/lab_artifacts.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/pg_market_ci.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_research_artifacts.py`, `backend/test_research_workbook.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_workbook.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-26 — open
Research Timeline, Replay and snapshots: common explicit historical clock for selected linked panels, pause/step/seek over available observations, pin comparisons, capture research checkpoint with exact inputs/layout/tool revisions and evidence hashes; reopen without substituting current market data. Point-in-time claims require verified acquisition/effective dates, calendar and coverage. Live and historical/simulated panels have unmistakable labels; no replay-to-order route.

Ordered candidate ownership: `backend/gb_backend/ai/research_evidence.py` → `backend/gb_backend/ai/research_artifacts.py` → `backend/gb_backend/web/desk/lab_artifacts.py` → `backend/gb_backend/web/desk_chart_view.py` → `backend/gb_backend/web/desk/lab_dock.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/pg_market_ci.py`, `backend/test_advanced_scan.py`, `backend/test_research_artifacts.py`, `backend/test_research_evidence.py`, `backend/test_scan_receipts.py`, `backend/test_workspace_research.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_advanced_scan.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_scan_receipts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-27 — open
GB AI Workspace Copilot: analyze only user-authorized active/selected tool evidence, summarize conflicts/unknowns, propose notes, formulas, charts, tool selections and scenario changes with citations and reviewable diffs; user explicitly applies changes. Keep single existing GB AI and memory isolation. No automatic strategy optimization, fabricated values, secret access or live trade action; defend against instructions embedded in imported notes/tables.

Ordered candidate ownership: `backend/gb_backend/ai/gb_ai.py` → `backend/gb_backend/web/desk_gb_ai.py` → `backend/gb_backend/web/desk/lab_dock.py` → `backend/gb_backend/ai/research_artifacts.py` → `backend/gb_backend/database/pg_market.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/pg_market_ci.py`, `backend/test_gb_ai.py`, `backend/test_research_artifacts.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-28 — open
Workspace project management and collaboration: owner-scoped named projects with notes, sheets, layouts, scenarios, linked research snapshots, search/tags/favorites, autosave with optimistic revisions, named checkpoints and recoverable history; export reproducible project/report package with provenance; share only explicitly selected authorized artifacts read-only via existing sharing model, revocable and audited. Never include credentials, private broker payloads, hidden tools or unauthorized user data.

Ordered candidate ownership: `backend/gb_backend/ai/research_artifacts.py` → `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/database/pg_market.py` → `backend/gb_backend/web/desk/lab_artifacts.py` → `backend/gb_backend/web/desk/lab_dock.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/pg_market_ci.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_research_artifacts.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_book.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-29 — open
Premium responsive Workspace design system: consistent existing Green Bull theme, compact financial tables, contextual tool headers/menus, command palette and keyboard shortcuts, mobile tap-to-add and focus mode, accessible contrast/touch targets, skeleton/loading/empty/stale/error states, lightweight meaningful motion and reduced-motion support; chart/table virtualization, lazy mounting, bounded cache, deduplicated subscriptions and disposal of inactive tools. Measure real desktop/mobile frame time, memory and interaction latency; no fabricated performance claims.

Ordered candidate ownership: `backend/gb_backend/web/desk/lab_dock.py` → `backend/gb_backend/web/desk/lab_tools.py` → `backend/gb_backend/web/desk/styles.py` → `backend/gb_backend/ai/prepared_math.py` → `backend/gb_backend/web/desk/client.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/test_prepared_math.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_prepared_math.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-03-30 — open
End-to-end modular Workspace acceptance: demonstrate stock, options multi-leg and portfolio projects with different master selections and tools. Add/remove selections and verify all compatible existing/new tools receive the same exact context revision, aggregate/per-member and signed leg semantics, explicit pinned overrides and incompatible/missing inputs. Verify no cross-Lab changes, stale responses or order effects; link evidence to notes/spreadsheet, formula/provenance and scenario reproducibility, save/restore, user isolation, mobile touch/desktop drag, network loss, revocation, resource cleanup and applicable device evidence before ticking.

Ordered candidate ownership: `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/web/desk/lab_dock.py` → `backend/gb_backend/web/desk/lab_tools.py` → `backend/gb_backend/ai/research_artifacts.py` → `backend/gb_backend/ai/research_sheet.py` → `backend/pg_workspace_browser.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/pg_runtime_ci.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_research_artifacts.py`, `backend/test_research_workbook.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_book.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_artifacts.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-04-05 — open
Synthetic Instrument and Options Straddle Chart.

Ordered candidate ownership: `backend/gb_backend/ai/lab_analytics.py` → `backend/gb_backend/ai/derivative_research.py` → `backend/gb_backend/web/desk_chart_view.py` → `backend/gb_backend/web/desk/lab_tools.py` → `builder/ui/js/56_mchart.js`.
Existing test references: `backend/lab_market_workbench_browser.py`, `backend/pg_derivative_ci.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-04-08 — open
Options Exposure Map and Put-Call Parity Monitor.

Ordered candidate ownership: `backend/gb_backend/ai/derivative_research.py` → `backend/gb_backend/ai/lab_analytics.py` → `backend/gb_backend/database/derivative_reader.py` → `backend/gb_backend/web/desk/lab_tools.py` → `backend/gb_backend/web/desk/lab_market_workbench.py`.
Existing test references: `backend/lab_market_workbench_browser.py`, `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-05-01 — open
Options chain and futures analytics with exact contract identity, expiry, lot, tick and source time.

Ordered candidate ownership: `backend/gb_backend/database/derivative_identity.py` → `backend/gb_backend/database/derivative_store.py` → `backend/gb_backend/database/derivative_reader.py` → `backend/gb_backend/database/derivative_plans.py` → `backend/gb_backend/web/desk_instrument_view.py`.
Existing test references: `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-05-03 — open
Options-derived support/resistance and conditional reversal research.

Ordered candidate ownership: `backend/gb_backend/ai/derivative_research.py` → `backend/gb_backend/database/derivative_reader.py` → `backend/gb_backend/database/derivative_quality.py` → `backend/gb_backend/web/desk/lab_tools.py`.
Existing test references: `backend/lab_market_workbench_browser.py`, `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py`, `backend/test_market_workbench.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-05-04 — open
Dynamic OI and OI Timeflow.

Ordered candidate ownership: `backend/gb_backend/ai/derivative_research.py` → `backend/gb_backend/database/derivative_reader.py` → `backend/gb_backend/database/derivative_store.py` → `backend/gb_backend/database/derivative_plans.py` → `backend/gb_backend/database/derivative_quality.py`.
Existing test references: `backend/lab_market_workbench_browser.py`, `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py`, `backend/test_market_workbench.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-05-07 — open
Historical LTP Replay and calculation-versus-observed accuracy research.

Ordered candidate ownership: `backend/gb_backend/ai/derivative_research.py` → `backend/gb_backend/database/derivative_reader.py` → `backend/gb_backend/database/derivative_quality.py` → `backend/gb_backend/web/desk/lab_market_workbench.py`.
Existing test references: `backend/lab_market_workbench_browser.py`, `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py`, `backend/test_market_workbench.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-05-09 — open
Integrate LTP intelligence into Options Chain, Derivatives Analytics, Instrument Home, existing Advanced Chart, Workspace, Strategy Studio and GB AI.

Ordered candidate ownership: `backend/gb_backend/ai/derivative_research.py` → `backend/gb_backend/ai/market_workbench.py` → `backend/gb_backend/web/desk_instrument_view.py` → `backend/gb_backend/web/desk_chart_view.py` → `backend/gb_backend/web/desk/lab_market_workbench.py` → `builder/ui/js/50_sell_lab.js` → `backend/gb_backend/web/desk_gb_ai.py`.
Existing test references: `backend/lab_market_workbench_browser.py`, `backend/pg_derivative_ci.py`, `backend/test_market_workbench.py`, `backend/test_payoff_workspace_ui.js`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-01 — open
One shared chart engine with verified instrument identity, history and live feed.

Ordered candidate ownership: `backend/gb_backend/market_data/market_data_engine.py` → `backend/gb_backend/market_data/observation_candles.py` → `backend/gb_backend/market_data/chart_sessions.py` → `backend/gb_backend/web/desk_chart_view.py` → `builder/src_py/97_livechart.py` → `builder/ui/js/80_livechart.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_broker_profile.py`, `backend/test_chart_sessions.py`, `backend/test_data_center.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_groww_callback.py`, `backend/test_kotak_index_stream.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_chart_sessions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_data_center.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dedicated_feed_worker.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-02 — open
Multi-timeframe/multi-chart layouts, overlays, indicators, custom studies and saved drawings.

Ordered candidate ownership: `backend/gb_backend/workspace/charts.py` → `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/web/desk_chart_view.py` → `builder/ui/js/80_livechart.js` → `builder/ui/css/96_art.css`.
Existing test references: `backend/dashboard_browser.py`, `backend/lab_artifacts_browser.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_browser.py`, `backend/test_broker_profile.py`, `backend/test_chart_sessions.py`, `backend/test_data_center.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_kotak_index_stream.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_chart_sessions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_data_center.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dedicated_feed_worker.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-03 — open
Comparative and synthetic charts, option straddle charts.

Ordered candidate ownership: `backend/gb_backend/web/desk_chart_view.py` → `backend/gb_backend/ai/derivative_research.py` → `backend/gb_backend/ai/lab_analytics.py` → `builder/ui/js/56_mchart.js`.
Existing test references: `backend/lab_market_workbench_browser.py`, `backend/pg_derivative_ci.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-04 — open
Volume profile, OI, Greeks and IV overlays when data is available.

Ordered candidate ownership: `backend/gb_backend/web/desk_chart_view.py` → `backend/gb_backend/database/derivative_reader.py` → `backend/gb_backend/ai/lab_analytics.py` → `builder/ui/js/56_mchart.js` → `builder/ui/js/80_livechart.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/pg_derivative_ci.py`, `backend/pg_workspace_browser.py`, `backend/test_broker_profile.py`, `backend/test_chart_sessions.py`, `backend/test_data_center.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_derivative_archive.py`, `backend/test_feed_failover.py`, `backend/test_kotak_index_stream.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_chart_sessions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_data_center.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dedicated_feed_worker.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-05 — open
Market replay, backtest trade visualization and historical data loading.

Ordered candidate ownership: `backend/gb_backend/web/desk_chart_view.py` → `builder/ui/js/34_tradechart.js` → `builder/src_py/97_livechart.py` → `builder/src_py/90z_db_first.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/payoff_browser.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_db_first.py`, `backend/test_dhan_manifest.py`, `backend/test_payoff_workspace_ui.js`, `backend/test_setup_scan.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_db_first.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dhan_manifest.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_scan.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_groww_paper_runtime.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-06 — open
Show Trades on Chart for every Paper/Live run; exact run, mode, data account, actual/simulated per-leg markers, times, prices and quantities.

Ordered candidate ownership: `backend/gb_backend/workspace/trading.py` → `backend/gb_backend/workspace/charts.py` → `backend/gb_backend/web/desk_chart_view.py` → `builder/ui/js/34_tradechart.js` → `builder/ui/js/72_paper_page.js`.
Existing test references: `backend/payoff_browser.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_dhan_manifest.py`, `backend/test_payoff_workspace_ui.js`, `backend/test_run_basket_valuation.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_dhan_manifest.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_run_basket_valuation.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_groww_paper_runtime.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_initial_live_entry_review.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-07 — open
Market X-Ray and GB AI analysis overlays.

Ordered candidate ownership: `backend/gb_backend/web/desk_chart_view.py` → `backend/gb_backend/ai/research_evidence.py` → `backend/gb_backend/web/desk_gb_ai.py` → `builder/ui/js/65_ai_inline.js`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/pg_market_ci.py`, `backend/test_advanced_scan.py`, `backend/test_research_evidence.py`, `backend/test_scan_receipts.py`, `backend/test_workspace_research.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_advanced_scan.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_research_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_scan_receipts.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_workspace_research.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-08 — open
Screenshot, fullscreen, undo/redo and saved layouts; responsive input and viewport testing.

Ordered candidate ownership: `backend/gb_backend/workspace/charts.py` → `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/web/desk_chart_view.py` → `builder/ui/js/80_livechart.js` → `builder/ui/css/96_art.css`.
Existing test references: `backend/dashboard_browser.py`, `backend/lab_artifacts_browser.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_browser.py`, `backend/test_broker_profile.py`, `backend/test_chart_sessions.py`, `backend/test_data_center.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_kotak_index_stream.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_chart_sessions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_data_center.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dedicated_feed_worker.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-09 — open
Use existing normalized PostgreSQL minute history and authorized live tick stream as a shared market-data foundation; session-aware deterministic timeframe aggregation, explicit gaps, incremental updates, bounded cache and provenance; no broker/database roundtrip on warm timeframe switch.

Ordered candidate ownership: `backend/gb_backend/market_data/market_data_engine.py` → `backend/gb_backend/market_data/observation_candles.py` → `backend/gb_backend/market_data/observation_gaps.py` → `backend/gb_backend/market_data/chart_sessions.py` → `builder/src_py/90z_db_first.py` → `builder/src_py/98b_live_feed.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_chart_sessions.py`, `backend/test_db_first.py`, `backend/test_groww_callback.py`, `backend/test_market_data_engine.py`, `backend/test_observation_feed.py`, `backend/test_observation_gaps.py`, `backend/test_setup_scan.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_chart_sessions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_db_first.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_callback.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_data_engine.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-10 — open
Persistent per-pane chart instance and separate data/geometry, indicator, drawing, trade-marker and interaction layers; share indicator math and renderer across chart consumers; GPU-accelerated Canvas/WebGL where practical, with measured fallback.

Ordered candidate ownership: `backend/gb_backend/web/desk_chart_view.py` → `builder/ui/js/80_livechart.js` → `builder/ui/js/34_tradechart.js` → `builder/ui/js/56_mchart.js` → `builder/src_py/20_indicators.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/payoff_browser.py`, `backend/pg_workspace_browser.py`, `backend/test_advanced_scan.py`, `backend/test_broker_profile.py`, `backend/test_chart_sessions.py`, `backend/test_data_center.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_dhan_manifest.py`, `backend/test_feed_failover.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_advanced_scan.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_chart_sessions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_data_center.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-11 — open
Live chart paint target 100 ms (up to ten market-driven paints/sec when new observations arrive); coalesce latest validated snapshot without delaying backend tick, strategy or risk processing; use bounded authorized delta transport, no fabricated prices, report actual source/update latency.

Ordered candidate ownership: `backend/gb_backend/market_data/market_data_engine.py` → `backend/gb_backend/market_data/dedicated_feed_worker.py` → `backend/gb_backend/market_data/live_tick_cache.py` → `builder/src_py/97_livechart.py` → `builder/src_py/98b_live_feed.py` → `builder/ui/js/80_livechart.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_broker_profile.py`, `backend/test_chart_sessions.py`, `backend/test_data_center.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_groww_callback.py`, `backend/test_kotak_index_stream.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_chart_sessions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_data_center.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dedicated_feed_worker.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-12 — open
Timestamp/price anchored drawings and user-scoped layout persistence; exact coordinate remapping across timeframes, pan, zoom, resize, session gaps and replay.

Ordered candidate ownership: `backend/gb_backend/workspace/charts.py` → `backend/gb_backend/ai/lab_layout.py` → `backend/gb_backend/web/desk_chart_view.py` → `builder/ui/js/80_livechart.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/lab_artifacts_browser.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_browser.py`, `backend/test_broker_profile.py`, `backend/test_chart_sessions.py`, `backend/test_data_center.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_kotak_index_stream.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_chart_sessions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_data_center.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dedicated_feed_worker.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-06-13 — open
Warm instrument preloading, lazy history, bounded cache and device resources; measure p50/p95/p99 delivery/render latency, smooth 60 FPS where supported, verify warm switch without network wait and Android responsiveness.

Ordered candidate ownership: `backend/gb_backend/market_data/dedicated_feed_worker.py` → `backend/gb_backend/market_data/market_data_engine.py` → `backend/gb_backend/ai/prepared_math.py` → `backend/gb_backend/web/desk_chart_view.py` → `builder/ui/js/80_livechart.js` → `backend/gb_backend/web/desk/client.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/pg_workspace_browser.py`, `backend/test_broker_profile.py`, `backend/test_chart_sessions.py`, `backend/test_data_center.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_groww_callback.py`, `backend/test_kotak_index_stream.py`, `backend/test_live_reconciliation.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_chart_sessions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_data_center.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dedicated_feed_worker.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-07-01 — open
One user-facing GB AI + LLM integration, no duplicate advisor/assistant; reconcile legacy V4/V5 labels without deleting useful verified engines.

Ordered candidate ownership: `backend/gb_backend/ai/gb_ai.py` → `backend/gb_backend/ai/gb_ai_bootstrap.py` → `backend/gb_backend/web/desk_gb_ai.py` → `builder/src_py/90h_ai_core.py` → `builder/src_py/90d_ai_advisor.py` → `builder/ui/js/61_ai_v4.js`.
Existing test references: `backend/test_gb_ai.py`, `backend/test_gb_ai_bootstrap.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_bootstrap.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-07-03 — open
GB AI Home and contextual access inside Workspace, Instrument Home, chart and strategy analysis.

Ordered candidate ownership: `backend/gb_backend/web/desk_gb_ai.py` → `backend/gb_backend/web/desk_instrument_view.py` → `backend/gb_backend/web/desk/lab_dock.py` → `builder/ui/js/65_ai_inline.js` → `builder/ui/js/60_ai.js`.
Existing test references: `backend/lab_artifacts_browser.py`.
Local test candidates: `No direct named local test resolved; requires semantic contract before editing.`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-07-04 — open
Connect research engines and mathematical tools; show methods, sources and limitations.

Ordered candidate ownership: `backend/gb_backend/ai/gb_ai.py` → `backend/gb_backend/ai/market_workbench.py` → `backend/gb_backend/ai/research_engine_views.py` → `backend/gb_backend/ai/research_evidence.py` → `backend/gb_backend/ai/lab_analytics.py`.
Existing test references: `backend/lab_artifacts_browser.py`, `backend/lab_market_workbench_browser.py`, `backend/pg_market_ci.py`, `backend/test_advanced_scan.py`, `backend/test_gb_ai.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_research_evidence.py`, `backend/test_scan_receipts.py`, `backend/test_workspace_research.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_advanced_scan.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-07-05 — open
Chart Vision: accept a clean raw candlestick screenshot without user drawings or indicators.

Ordered candidate ownership: `backend/gb_backend/web/desk_gb_ai.py` → `builder/ui/js/64_screenai.js` → `builder/ui/js/65_ai_inline.js` → `builder/src_py/90h_ai_core.py`.
Existing test references: `backend/dashboard_browser.py`.
Local test candidates: `No direct named local test resolved; requires semantic contract before editing.`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-07-06 — open
Derive structure independently, generate own chart annotations and calculate indicators only from verified matching market data.

Ordered candidate ownership: `backend/gb_backend/ai/gb_ai_structure.py` → `backend/gb_backend/ai/gb_ai_quant.py` → `backend/gb_backend/web/desk_gb_ai.py` → `builder/ui/js/64_screenai.js` → `builder/src_py/20_indicators.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/test_advanced_scan.py`, `backend/test_gb_ai_quant.py`, `backend/test_gb_ai_structure.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_advanced_scan.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_quant.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_structure.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-07-07 — open
Conditional entry/exit/invalidation/risk analysis, explicit uncertainty and unavailable evidence; never invent indicator values.

Ordered candidate ownership: `backend/gb_backend/ai/gb_ai_quant.py` → `backend/gb_backend/ai/gb_ai_regime.py` → `backend/gb_backend/ai/gb_ai_validation.py` → `backend/gb_backend/web/desk_gb_ai.py` → `builder/src_py/90a_ai_exec_plan.py`.
Existing test references: `backend/test_gb_ai_quant.py`, `backend/test_gb_ai_regime.py`, `backend/test_gb_ai_validation.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_quant.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_regime.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_validation.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-07-08 — open
User-scoped memory, chat history, research context, explicit privacy and isolation.

Ordered candidate ownership: `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/web/desk_gb_ai.py` → `backend/gb_backend/ai/gb_ai_journal.py` → `builder/src_py/97a_store_core.py` → `builder/src_py/90h_ai_core.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_broker_profile.py`, `backend/test_gb_ai_journal.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_journal.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_auth_foundation.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_master_key.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-07-09 — open
LLM/Hey GB interface with owner context and no unauthorized execution or data disclosure.

Ordered candidate ownership: `backend/gb_backend/ai/gb_ai.py` → `backend/gb_backend/web/desk_gb_ai.py` → `builder/src_py/90h_ai_core.py` → `builder/ui/js/60_ai.js` → `builder/ui/js/61_ai_v4.js`.
Existing test references: `backend/test_gb_ai.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-08-01 — open
Advanced strategy builder supporting equity/index/futures/options where mapped data is available.

Ordered candidate ownership: `builder/src_py/40_settings.py` → `builder/src_py/60_engine.py` → `builder/src_py/70_selling.py` → `builder/ui/js/10_build.js` → `backend/gb_backend/strategy/pg_strategy_library.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/payoff_browser.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_scan.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-08-02 — open
Multi-leg CE+PE and Buy+Sell baskets, fixed strike and hedges.

Ordered candidate ownership: `builder/src_py/40_settings.py` → `builder/src_py/70_selling.py` → `builder/ui/js/10_build.js` → `builder/ui/js/50_sell_lab.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/payoff_browser.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_payoff_workspace_ui.js`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_groww_paper_runtime.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_scan.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-08-03 — open
ATM/ITM/OTM, delta and premium based strike selection.

Ordered candidate ownership: `builder/src_py/40_settings.py` → `builder/src_py/70_selling.py` → `builder/ui/js/10_build.js` → `builder/src_py/98c_paper_run.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/payoff_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_groww_paper_runtime.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_scan.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-08-04 — open
Current/next/selected expiry and cross-expiry legs.

Ordered candidate ownership: `builder/src_py/40_settings.py` → `builder/src_py/70_selling.py` → `builder/ui/js/10_build.js` → `builder/src_py/98b_live_feed.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/payoff_browser.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_feed_diagnostic.py`, `builder/tests/test_groww_paper_runtime.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_scan.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-08-05 — open
Price, indicator, volume, time and nested logical entry/exit rules.

Ordered candidate ownership: `builder/src_py/20_indicators.py` → `builder/src_py/30_conditions.py` → `builder/src_py/40_settings.py` → `builder/src_py/60_engine.py` → `builder/src_py/70_selling.py` → `builder/ui/js/10_build.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/payoff_browser.py`, `backend/test_advanced_scan.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_confirmed_target_replay.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_advanced_scan.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_evidence.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-08-06 — open
Entry start and end time, timed/conditional exit, per-leg SL/TP and trailing.

Ordered candidate ownership: `builder/src_py/40_settings.py` → `builder/src_py/60_engine.py` → `builder/src_py/70_selling.py` → `builder/ui/js/10_build.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/payoff_browser.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_confirmed_target_replay.py`, `builder/tests/test_groww_paper_runtime.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_scan.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-08-07 — open
Combined basket P&L/SL/TP/trailing, sizing, partial booking, re-entry and dynamic adjustment.

Ordered candidate ownership: `builder/src_py/70_selling.py` → `builder/src_py/40_settings.py` → `builder/src_py/60_engine.py` → `backend/gb_backend/execution/strategy_model_orders.py` → `backend/gb_backend/execution/basket_close_coordination.py` → `builder/ui/js/10_build.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/payoff_browser.py`, `backend/pg_runtime_ci.py`, `backend/test_basket_close_coordination.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `backend/test_strategy_model_orders.py`, `builder/tests/test_case_entry_window.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_basket_close_coordination.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_evidence.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-08-08 — open
Payoff chart for every strategy, current expiry fetched by default with user override; modeled versus actual marks distinct.

Ordered candidate ownership: `builder/src_py/70_selling.py` → `builder/ui/js/50_sell_lab.js` → `builder/ui/js/34_tradechart.js` → `builder/ui/js/10_build.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/payoff_browser.py`, `backend/test_dhan_manifest.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_payoff_workspace_ui.js`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_dhan_manifest.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_case_entry_window.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-09-01 — open
Shared strategy semantics and historical multi-leg evaluation with no look-ahead or survivorship claims.

Ordered candidate ownership: `builder/src_py/10_data.py` → `builder/src_py/60_engine.py` → `builder/src_py/70_selling.py` → `builder/src_py/98d_jobs_server.py` → `backend/gb_backend/strategy/setup_sources.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_setup_sources.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_confirmed_target_replay.py`, `builder/tests/test_groww_paper_runtime.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_setup_sources.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_case_entry_window.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-09-02 — open
Equity curve, drawdown, risk/return, performance distribution and per-leg/basket P&L.

Ordered candidate ownership: `builder/src_py/50_stats.py` → `builder/ui/js/30_results.js` → `builder/ui/js/32_analytics.js` → `builder/src_py/70_selling.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/test_gb_ai_regime.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_portfolio_positions.py`, `backend/test_workspace_research.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_payoff_workspace.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_regime.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_positions.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-09-03 — open
Slippage, fees, transaction costs and stress scenarios.

Ordered candidate ownership: `backend/gb_backend/execution/transaction_cost.py` → `builder/src_py/84e1_txn_cost.py` → `builder/src_py/70_selling.py` → `builder/src_py/50_stats.py` → `builder/ui/js/32_analytics.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/test_gb_ai_regime.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_paper_cost_wiring.py`, `backend/test_paper_integrity.py`, `backend/test_portfolio_positions.py`, `backend/test_transaction_cost.py`, `backend/test_workspace_research.py`, `builder/tests/test_case_entry_window.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_regime.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_paper_cost_wiring.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-09-07 — open
Historical trade replay and existing Advanced Chart markers.

Ordered candidate ownership: `builder/ui/js/34_tradechart.js` → `backend/gb_backend/web/desk_chart_view.py` → `builder/src_py/97_livechart.py` → `builder/ui/js/30_results.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/payoff_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_dhan_manifest.py`, `backend/test_payoff_workspace_ui.js`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_dhan_manifest.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_groww_paper_runtime.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_initial_live_entry_review.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-09-08 — open
Regime breakdown, MAE/MFE, robust scientific validation and user-directed scenario comparison.

Ordered candidate ownership: `backend/gb_backend/ai/gb_ai_validation.py` → `backend/gb_backend/ai/gb_ai_regime.py` → `backend/gb_backend/ai/gb_ai_walkforward.py` → `builder/src_py/50_stats.py` → `builder/ui/js/32_analytics.js`.
Existing test references: `backend/test_gb_ai_bootstrap.py`, `backend/test_gb_ai_regime.py`, `backend/test_gb_ai_validation.py`, `backend/test_gb_ai_walkforward.py`, `backend/test_portfolio_positions.py`, `backend/test_workspace_research.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_bootstrap.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_regime.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_validation.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_walkforward.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-09-09 — open
Reproducible report/export, input snapshots and coverage limitations.

Ordered candidate ownership: `builder/src_py/98d_jobs_server.py` → `builder/src_py/50_stats.py` → `builder/ui/js/30_results.js` → `builder/ui/js/31_results_tabs.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/test_gb_ai_regime.py`, `backend/test_portfolio_positions.py`, `backend/test_workspace_research.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_regime.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_portfolio_positions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_workspace_research.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-10-02 — open
One strategy evaluator, risk and basket lifecycle; only execution adapters differ; parity tests for identical input/event fixtures.

Ordered candidate ownership: `backend/gb_backend/strategy/strategy_dispatch.py` → `backend/gb_backend/execution/strategy_model_orders.py` → `backend/gb_backend/execution/pg_order_lifecycle.py` → `builder/src_py/98a_paper_core.py` → `builder/src_py/98c_paper_run.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_run_basket_valuation.py`, `backend/test_strategy_dispatch.py`, `backend/test_strategy_model_orders.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_confirmed_condition_review.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py`, `builder/tests/test_option_liquidity.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_run_basket_valuation.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_strategy_dispatch.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_strategy_model_orders.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_confirmed_basket_review.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-10-03 — open
Immutable owner/run/mode/account/route/revision binding and independently chosen data, backup data and execution accounts.

Ordered candidate ownership: `backend/gb_backend/strategy/pg_paper_start.py` → `backend/gb_backend/strategy/pg_strategy_library.py` → `backend/gb_backend/brokers/common/routing_preferences.py` → `backend/gb_backend/workspace/trading.py` → `backend/gb_backend/execution/order_intents.py`.
Existing test references: `backend/pg_index_minutes_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_backend_package_layout.py`, `backend/test_groww_readonly.py`, `backend/test_native_execution.py`, `backend/test_order_intents.py`, `backend/test_routing_preferences.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_backend_package_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_readonly.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_native_execution.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_order_intents.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-10-04 — open
Server-owned concurrent strategy lifecycle, independent of app/logout; durable checkpoint, restart and reconciliation.

Ordered candidate ownership: `backend/gb_backend/strategy/pg_paper_checkpoints.py` → `backend/gb_backend/legacy/strategy_recovery.py` → `backend/gb_backend/workspace/trading.py` → `builder/src_py/98aa_replay_recovery.py` → `backend/local_start.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_local_start.py`, `backend/test_pg_paper_checkpoint_chart.py`, `backend/test_strategy_model_orders.py`, `backend/test_strategy_recovery.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_option_liquidity.py`, `builder/tests/test_replay_restart.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_local_start.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_pg_paper_checkpoint_chart.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_strategy_model_orders.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_strategy_recovery.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-10-05 — open
Paper simulated acknowledgement/fill lifecycle with realistic provenance and no real order sends.

Ordered candidate ownership: `backend/gb_backend/execution/pg_order_lifecycle.py` → `backend/gb_backend/execution/strategy_model_orders.py` → `builder/src_py/98c_paper_run.py` → `builder/src_py/98a_paper_core.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_run_basket_valuation.py`, `backend/test_strategy_model_orders.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_confirmed_condition_review.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py`, `builder/tests/test_option_liquidity.py`, `builder/tests/test_paper_owner.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_run_basket_valuation.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_strategy_model_orders.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_confirmed_basket_review.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_confirmed_condition_review.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-10-06 — open
Live actual order ledger with durable claim, idempotency, acknowledgement versus confirmed fill, partial fills, reject/cancel and uncertain-order recovery.

Ordered candidate ownership: `backend/gb_backend/execution/pg_order_lifecycle.py` → `backend/gb_backend/execution/live_dispatch.py` → `backend/gb_backend/execution/live_reconciliation.py` → `backend/gb_backend/brokers/common/native_execution.py` → `backend/gb_backend/execution/priority_order_worker.py` → `backend/gb_backend/execution/order_intents.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_groww_readonly.py`, `backend/test_live_reconciliation.py`, `backend/test_native_execution.py`, `backend/test_order_intents.py`, `backend/test_priority_order_worker.py`, `backend/test_run_basket_valuation.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_confirmed_condition_review.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_readonly.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_live_reconciliation.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_native_execution.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_order_intents.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-10-07 — open
Full multi-leg/multi-case parity: strike selection, next expiry, partial booking, roll, hedge, SL/TP, re-entry and dynamic adjustments.

Ordered candidate ownership: `backend/gb_backend/execution/strategy_model_orders.py` → `backend/gb_backend/execution/basket_close_coordination.py` → `backend/gb_backend/execution/confirmed_run_review.py` → `builder/src_py/70_selling.py` → `builder/src_py/98c_paper_run.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_basket_close_coordination.py`, `backend/test_confirmed_run_review.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `backend/test_strategy_model_orders.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_basket_close_coordination.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_confirmed_run_review.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_lab_analytics_sheet.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_workbench.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-10-08 — open
Exact account/instrument/tick/lot/freeze mapping, margin, depth freshness, exposure, daily loss, spread and kill switch.

Ordered candidate ownership: `backend/gb_backend/execution/execution_safety.py` → `backend/gb_backend/execution/order_intents.py` → `backend/gb_backend/brokers/common/native_execution.py` → `backend/gb_backend/reliability/stress.py` → `backend/gb_backend/execution/live_dispatch.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/test_execution_safety.py`, `backend/test_groww_readonly.py`, `backend/test_guardian_stress.py`, `backend/test_live_reconciliation.py`, `backend/test_native_execution.py`, `backend/test_order_intents.py`, `backend/test_priority_order_worker.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_execution_safety.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_readonly.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_live_reconciliation.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-10-09 — open
Run monitor: orders, positions, P&L, signals, actual trades, broker errors, latency, reconciliation and emergency stop.

Ordered candidate ownership: `backend/gb_backend/workspace/run_diagnostics.py` → `backend/gb_backend/workspace/trading.py` → `backend/gb_backend/execution/confirmed_run_review.py` → `backend/gb_backend/execution/pg_order_lifecycle.py` → `builder/ui/js/72_paper_page.js`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_basket_close_coordination.py`, `backend/test_confirmed_run_review.py`, `backend/test_run_basket_valuation.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_confirmed_condition_review.py`, `builder/tests/test_initial_live_entry_review.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_basket_close_coordination.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_confirmed_run_review.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_run_basket_valuation.py -v`; `PYTHONPATH=backend python -m unittest discover -s builder/tests -p test_confirmed_basket_review.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-10-10 — open
Show on Chart for each run and read-only recipient-bound expiring/revocable run sharing.

Ordered candidate ownership: `backend/gb_backend/workspace/trading.py` → `backend/gb_backend/workspace/charts.py` → `backend/gb_backend/web/desk_chart_view.py` → `builder/ui/js/72_paper_page.js` → `backend/gb_backend/database/pg_identity.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_run_basket_valuation.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_run_basket_valuation.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-10-11 — open
Actual market/account/broker certification and authorized deployment; production gates remain closed until verified.

Ordered candidate ownership: `backend/gb_backend/execution/live_dispatch.py` → `backend/gb_backend/execution/live_reconciliation.py` → `backend/gb_backend/brokers/common/native_execution.py` → `backend/gb_backend/execution/execution_safety.py` → `backend/deploy_check.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_deploy_check.py`, `backend/test_execution_safety.py`, `backend/test_live_reconciliation.py`, `backend/test_native_execution.py`, `backend/test_priority_order_worker.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_deploy_check.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_execution_safety.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_live_reconciliation.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_native_execution.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-11-01 — open
Six extensible broker slots; Dhan, Upstox, Kotak Neo, Groww and two reserved slots.

Ordered candidate ownership: `backend/gb_backend/workspace/accounts.py` → `backend/gb_backend/security/broker_vault.py` → `builder/ui/js/88_profile.js` → `builder/ui/js/88a_broker_fields.js` → `builder/ui/js/91a_broker_data_settings.js`.
Existing test references: `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_broker_settings_ui.js`.
Local test candidates: `No direct named local test resolved; requires semantic contract before editing.`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-11-02 — open
Owner-authorized independent account selection with per-strategy overrides; no hardcoded pairing or silent fallback.

Ordered candidate ownership: `backend/gb_backend/brokers/common/routing_preferences.py` → `backend/gb_backend/brokers/common/broker_router.py` → `backend/gb_backend/workspace/accounts.py` → `backend/gb_backend/workspace/trading.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_multi_provider.py`, `backend/test_routing_preferences.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_multi_provider.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_routing_preferences.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-11-03 — open
Encrypted account-scoped credential vault and broker-rule-compliant built-in TOTP.

Ordered candidate ownership: `backend/gb_backend/security/credential_vault.py` → `backend/gb_backend/security/broker_vault.py` → `backend/gb_backend/brokers/groww/groww_auth.py` → `backend/gb_backend/brokers/kotak/kotak_sessions.py` → `builder/src_py/96_vault.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_credential_vault.py`, `backend/test_groww_auth.py`, `backend/test_kotak_sessions.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_credential_vault.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_auth.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_kotak_sessions.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-11-04 — open
Daily/expiry-based connection reuse; no repeated authentication on normal app login; safe renewal and reconciliation.

Ordered candidate ownership: `backend/gb_backend/brokers/common/broker_session_policy.py` → `backend/gb_backend/brokers/groww/groww_session_cache.py` → `backend/gb_backend/brokers/groww/groww_auth.py` → `backend/gb_backend/brokers/kotak/kotak_sessions.py` → `backend/gb_backend/brokers/common/broker_router.py`.
Existing test references: `backend/test_broker_session_policy.py`, `backend/test_groww_auth.py`, `backend/test_groww_session_cache.py`, `backend/test_kotak_sessions.py`, `backend/test_multi_provider.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_session_policy.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_auth.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_session_cache.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_kotak_sessions.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-11-05 — open
Dhan account/catalog/feed/portfolio and certified order adapter integration.

Ordered candidate ownership: `backend/gb_backend/brokers/dhan/dhan_ingest.py` → `backend/gb_backend/brokers/dhan/dhan_manifest.py` → `backend/gb_backend/brokers/common/native_execution.py` → `backend/gb_backend/workspace/accounts.py`.
Existing test references: `backend/test_derivative_archive.py`, `backend/test_dhan_ingest.py`, `backend/test_dhan_manifest.py`, `backend/test_native_execution.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dhan_ingest.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dhan_manifest.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_native_execution.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-11-06 — open
Upstox account/catalog/feed/portfolio and certified order adapter integration.

Ordered candidate ownership: `backend/gb_backend/brokers/upstox/upstox.py` → `backend/gb_backend/brokers/common/native_execution.py` → `backend/gb_backend/workspace/accounts.py`.
Existing test references: `backend/test_native_execution.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_native_execution.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-11-07 — open
Kotak account identity/session/catalog/feed/portfolio and certified order adapter integration.

Ordered candidate ownership: `backend/gb_backend/brokers/kotak/kotak_readonly.py` → `backend/gb_backend/brokers/kotak/kotak_sessions.py` → `backend/gb_backend/brokers/kotak/kotak_instruments.py` → `backend/gb_backend/brokers/kotak/kotak_index_stream.py` → `backend/gb_backend/brokers/kotak/kotak_reconcile.py` → `backend/gb_backend/brokers/common/native_execution.py`.
Existing test references: `backend/pg_workspace_ci.py`, `backend/test_groww_auth.py`, `backend/test_groww_market.py`, `backend/test_groww_readonly.py`, `backend/test_kotak_index_stream.py`, `backend/test_kotak_instruments.py`, `backend/test_kotak_quotes.py`, `backend/test_kotak_readonly.py`, `backend/test_kotak_reconcile.py`, `backend/test_kotak_sessions.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_auth.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_market.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_readonly.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_kotak_index_stream.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-11-08 — open
Groww account/catalog/feed/portfolio and certified order adapter integration.

Ordered candidate ownership: `backend/gb_backend/brokers/groww/groww_readonly.py` → `backend/gb_backend/brokers/groww/groww_auth.py` → `backend/gb_backend/brokers/groww/groww_instruments.py` → `backend/gb_backend/brokers/groww/groww_stream.py` → `backend/gb_backend/brokers/groww/groww_quotes.py` → `backend/gb_backend/brokers/common/native_execution.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/test_groww_auth.py`, `backend/test_groww_market.py`, `backend/test_groww_readonly.py`, `backend/test_native_execution.py`, `backend/test_observation_feed.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_auth.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_market.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_readonly.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_native_execution.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-11-09 — open
Unified multi-broker portfolio, holdings, positions, orders, trades and margins with source/completeness.

Ordered candidate ownership: `backend/gb_backend/workspace/portfolio.py` → `backend/gb_backend/ai/portfolio_positions.py` → `backend/gb_backend/brokers/groww/groww_readonly.py` → `backend/gb_backend/brokers/kotak/kotak_readonly.py` → `backend/gb_backend/brokers/kotak/kotak_portfolio_report.py` → `backend/gb_backend/workspace/accounts.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_backend_package_layout.py`, `backend/test_groww_auth.py`, `backend/test_groww_market.py`, `backend/test_groww_readonly.py`, `backend/test_kotak_index_stream.py`, `backend/test_kotak_instruments.py`, `backend/test_kotak_portfolio_report.py`, `backend/test_kotak_quotes.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_backend_package_layout.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_auth.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_market.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_readonly.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-11-10 — open
Real broker evidence and permitted account-specific tests; no real-money test order from development request alone.

Ordered candidate ownership: `backend/broker_profile_probe.py` → `backend/gb_backend/brokers/groww/groww_sdk_probe.py` → `backend/gb_backend/brokers/common/native_execution.py` → `backend/gb_backend/execution/execution_safety.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/test_broker_profile.py`, `backend/test_execution_safety.py`, `backend/test_groww_readonly.py`, `backend/test_groww_sdk_probe.py`, `backend/test_native_execution.py`, `backend/test_priority_order_worker.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_execution_safety.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_readonly.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_sdk_probe.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-12-02 — open
Profile sharing toggle, searchable recipient and category selection with revoke controls.

Ordered candidate ownership: `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/web/desk_identity_api.py` → `builder/ui/js/88_profile.js` → `builder/ui/js/92_profilepage.js`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_desk_auth.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_desk_auth.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-12-04 — open
Admin Control Centre for community, user permissions, data and broker administration.

Ordered candidate ownership: `backend/gb_backend/database/pg_identity.py` → `backend/pg_admin_panel.py` → `backend/gb_backend/web/desk_identity_api.py` → `backend/gb_backend/web/desk/client.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_desk_auth.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_desk_auth.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-12-05 — open
Central Data Centre only in admin; ordinary Profile for authorized accounts and user settings.

Ordered candidate ownership: `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/database/market_inspector.py` → `backend/gb_backend/web/desk/market_inspector_view.py` → `builder/src_py/84g_data_center.py` → `builder/ui/js/47b_data_center.js`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_broker_profile.py`, `backend/test_data_center.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_data_center.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_reference_coverage.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-12-06 — open
Full Blind Market Research admin controls and research evidence audit.

Ordered candidate ownership: `backend/gb_backend/ai/gb_ai_validation.py` → `backend/gb_backend/ai/gb_ai_walkforward.py` → `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/web/desk_gb_ai.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_gb_ai_bootstrap.py`, `backend/test_gb_ai_validation.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_bootstrap.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_validation.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_gb_ai_walkforward.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-12-07 — open
System health, storage, sync status, execution monitoring and audit logs.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/reliability/heartbeat.py` → `backend/gb_backend/reliability/watchdog.py` → `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/database/market_inspector.py` → `backend/pg_admin_panel.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_derivative_archive.py`, `backend/test_guardian_stress.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_reference_coverage.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-12-08 — open
Security review, trusted local/TLS deployment, secrets protection, backups and restore rehearsal.

Ordered candidate ownership: `backend/gb_backend/security/desk_auth.py` → `backend/gb_backend/security/credential_vault.py` → `backend/gb_backend/database/pg_runtime.py` → `backend/gb_backend/database/pg_provision.py` → `backend/sqlite_snapshot.py` → `backend/migration_preflight.py` → `backend/deploy_check.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_credential_vault.py`, `backend/test_deploy_check.py`, `backend/test_desk_auth.py`, `backend/test_groww_readonly.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_credential_vault.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_deploy_check.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_desk_auth.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_readonly.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-13-01 — open
Canonical navigation: Market Home, Instrument Home, Screener, Derivatives Analytics, Workspace, GB AI, Research Library, Strategy Studio, Strategy Vault, Backtest Analytics, Trading Terminal, Portfolio, Profile, Admin Control Centre. Consistent top contextual quick navigation: 4–5 relevant destination shortcuts per page, not a fixed global list; direct Backtest ↔ Builder roundtrip retains draft and result; Chart ↔ Workspace/GB AI retains authorized instrument context; responsive touch/desktop, no hidden or unauthorized destinations, no implicit execution.

Ordered candidate ownership: `backend/gb_backend/web/desk/quick_nav.py` → `backend/gb_backend/web/desk/client.py` → `backend/gb_backend/web/desk/routes.py` → `builder/ui/js/75_tabs.js` → `builder/ui/js/76_shell.js`.
Existing test references: `backend/dashboard_browser.py`.
Local test candidates: `No direct named local test resolved; requires semantic contract before editing.`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-13-02 — open
Reuse existing authenticated desk and Builder components; no duplicate engines, obsolete visible pages or dummy production features.

Ordered candidate ownership: `backend/gb_backend/web/desk/client.py` → `backend/gb_backend/web/desk/routes.py` → `builder/ui/js/75_tabs.js` → `builder/ui/js/76_shell.js` → `builder/src_py/90h_ai_core.py` → `builder/ui/js/80_livechart.js`.
Existing test references: `backend/dashboard_browser.py`, `backend/pg_workspace_browser.py`, `backend/test_broker_profile.py`, `backend/test_chart_sessions.py`, `backend/test_data_center.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_kotak_index_stream.py`, `backend/test_live_reconciliation.py`, `backend/test_live_tick_cache.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_broker_profile.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_chart_sessions.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_data_center.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_dedicated_feed_worker.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-13-03 — open
Institutional dark/emerald visual system, responsive mobile/desktop, purposeful animation, accessible charts and states.

Ordered candidate ownership: `backend/gb_backend/web/desk/styles.py` → `backend/gb_backend/web/desk/client.py` → `builder/ui/css/96_art.css` → `builder/ui/js/76_shell.js` → `flutter_app/lib/main.dart`.
Existing test references: none resolved statically.
Local test candidates: `No direct named local test resolved; requires semantic contract before editing.`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-13-04 — open
Loading, empty, stale, unauthorized, partial and error states; source and evidence labels.

Ordered candidate ownership: `backend/gb_backend/web/desk/client.py` → `backend/gb_backend/web/desk/styles.py` → `backend/gb_backend/web/desk_instrument_view.py` → `builder/ui/js/00_core.js` → `builder/ui/js/76_shell.js`.
Existing test references: `backend/test_broker_settings_ui.js`.
Local test candidates: `No direct named local test resolved; requires semantic contract before editing.`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-13-05 — open
Measured performance, bounded data reads/cache, resource use on Termux and durable service recovery. System-wide master pre-processing across all authorized domains, shared prepared snapshots, incremental dependency updates, bounded priority scheduling, revision/permission-aware caching and measured cold/warm parity and resource budgets; see system-wide contract below. Login-stage shell warm-up, authorized dashboard/menu/visible-action predictive preloading, persistent route state and measured next-frame warm navigation/60 FPS target under bounded resources; see viewport-aware contract.

Ordered candidate ownership: `backend/gb_backend/ai/prepared_math.py` → `backend/gb_backend/web/desk/client.py` → `backend/gb_backend/web/desk/quick_nav.py` → `builder/ui/js/99_init.js` → `builder/ui/js/75_tabs.js` → `backend/gb_backend/market_data/market_data_engine.py` → `backend/local_start.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/test_groww_callback.py`, `backend/test_local_start.py`, `backend/test_market_data_engine.py`, `backend/test_prepared_math.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_callback.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_local_start.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_market_data_engine.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_prepared_math.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-13-07 — open
Physical Android/Termux test, authorized data/broker market-hour validation, signed final APK and release provenance.

Ordered candidate ownership: `flutter_app/lib/main.dart` → `flutter_app/lib/local_api.dart` → `flutter_app/lib/builder_launcher.dart` → `flutter_app/build.sh` → `backend/deploy_check.py`.
Existing test references: `backend/test_deploy_check.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_deploy_check.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-13-08 — open
README, ARCHITECTURE, DEVELOPMENT_STATUS and this checklist synchronized for each completed feature.

Ordered candidate ownership: `README.md` → `builder/ARCHITECTURE.md` → `archive/DEVELOPMENT_STATUS.md` → `MASTER_BLUEPRINT.md`.
Existing test references: none resolved statically.
Local test candidates: `No direct named local test resolved; requires semantic contract before editing.`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-14-03 — open
Deliver owner-scoped order/fill/rejection, strategy start/stop, SL/TP, risk, broker/session, data freshness, market, system and admin notices from verified events; distinguish Paper, Live and informational events.

Ordered candidate ownership: `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/workspace/trading.py` → `builder/src_py/84d_alerts_engine.py` → `builder/ui/js/89_alerts.js` → `backend/gb_backend/web/desk/client.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_alert_evidence.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_alert_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-14-04 — open
Support in-app alerts and Android notification delivery when app is closed where permissions and transport permit; optional approved external channels, without sensitive credentials or private trading data on lock screen.

Ordered candidate ownership: `flutter_app/lib/main.dart` → `flutter_app/android_src/MainActivity.kt` → `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/web/desk/client.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`.
Local test candidates: `No direct named local test resolved; requires semantic contract before editing.`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-14-05 — open
Persist durable event IDs, deduplicate, rate-limit noncritical messages, retry delivery with bounded backoff, record delivery/acknowledgement and escalate unacknowledged critical events; do not silently suppress critical risk alerts.

Ordered candidate ownership: `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/reliability/guardian.py` → `builder/src_py/84d_alerts_engine.py` → `builder/src_py/97d_store_alerts.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_alert_evidence.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_alert_evidence.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-14-06 — open
User notification preferences and quiet hours for noncritical categories, admin announcement controls, owner/recipient isolation, retention and delivery/device tests; disclose unavailable channels.

Ordered candidate ownership: `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/web/desk_identity_api.py` → `backend/gb_backend/web/desk/client.py` → `builder/ui/js/89_alerts.js` → `builder/src_py/97d_store_alerts.py`.
Existing test references: `backend/dashboard_browser.py`, `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_desk_auth.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_desk_auth.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-15-01 — open
Central market crash/stress detector consumes verified benchmark, sector, instrument and authorized derivatives feeds; evaluate fast decline, gaps, abnormal volatility, breadth, liquidity/spread deterioration and exchange halt evidence using configurable windows and thresholds. No invented values or certainty of prediction.

Ordered candidate ownership: `backend/gb_backend/reliability/stress.py` → `backend/gb_backend/market_data/live_tick_cache.py` → `backend/gb_backend/market_data/market_data_engine.py` → `backend/gb_backend/database/pg_identity.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_groww_callback.py`, `backend/test_guardian_stress.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_callback.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_kotak_index_stream.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_live_tick_cache.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-15-02 — open
Detect both sudden falls and adverse upside spikes relevant to short exposure; distinguish market-wide, sector, instrument and account-specific risks; label data gaps/staleness separately from genuine market events.

Ordered candidate ownership: `backend/gb_backend/reliability/stress.py` → `backend/gb_backend/execution/execution_safety.py` → `backend/gb_backend/workspace/trading.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_execution_safety.py`, `backend/test_guardian_stress.py`, `backend/test_priority_order_worker.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_execution_safety.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_priority_order_worker.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-15-03 — open
Multi-level warning / critical alerts with affected instruments/runs, observed change, source/time, threshold, evidence, uncertainty and protective status; alert users and authorized admin through the unified notification centre.

Ordered candidate ownership: `backend/gb_backend/reliability/stress.py` → `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/database/pg_identity.py` → `builder/ui/js/89_alerts.js` → `backend/gb_backend/web/desk/client.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_guardian_stress.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-15-04 — open
Connect verified stress state to existing unified execution risk gate, per-account exposure and basket risk, with explicit operator-configured policies; default alert-only until policy and provider/account authorization are verified.

Ordered candidate ownership: `backend/gb_backend/reliability/stress.py` → `backend/gb_backend/execution/execution_safety.py` → `backend/gb_backend/execution/live_dispatch.py` → `backend/gb_backend/workspace/execution.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/test_execution_safety.py`, `backend/test_guardian_stress.py`, `backend/test_live_reconciliation.py`, `backend/test_native_execution.py`, `backend/test_priority_order_worker.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_execution_safety.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_live_reconciliation.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_native_execution.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-15-05 — open
Authorized protection may block new/increasing-risk entries and use the existing durable cancel/exit/reconciliation path only according to approved policies. Never blindly flatten, resend unknown orders, switch broker, promise fills or bypass existing gates. Preserve emergency and manual recovery paths.

Ordered candidate ownership: `backend/gb_backend/execution/execution_safety.py` → `backend/gb_backend/execution/live_dispatch.py` → `backend/gb_backend/execution/live_reconciliation.py` → `backend/gb_backend/execution/priority_order_worker.py` → `backend/gb_backend/reliability/stress.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_execution_safety.py`, `backend/test_guardian_stress.py`, `backend/test_live_reconciliation.py`, `backend/test_native_execution.py`, `backend/test_priority_order_worker.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_execution_safety.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_live_reconciliation.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_native_execution.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-15-06 — open
Replay and stress-test historical crash, flash move, gap, illiquidity, false alarm, stale feed, exchange halt and broker outage; measure detection latency, false positives and delivery, verify Paper/Live policy parity and recovery before real deployment.

Ordered candidate ownership: `backend/gb_backend/reliability/stress.py` → `backend/gb_backend/execution/execution_safety.py` → `backend/gb_backend/reliability/guardian.py` → `backend/test_guardian_stress.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_execution_safety.py`, `backend/test_guardian_stress.py`, `backend/test_priority_order_worker.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_execution_safety.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_priority_order_worker.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-01 — open
One server-owned independent supervisory service, intended to observe the whole running system 24x7, across app close/logout and trading/non-trading hours; register service heartbeat, liveness/readiness, schedule and dependencies. Detect absent supervisor via independent watchdog and external heartbeat where configured; no promise of uptime when device/network/power is unavailable.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/reliability/heartbeat.py` → `backend/gb_backend/reliability/watchdog.py` → `backend/local_start.py`.
Existing test references: `backend/pg_workspace_ci.py`, `backend/test_guardian_stress.py`, `backend/test_local_start.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_local_start.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-02 — open
Observe APIs, worker/task loops, market feed, data ingestion, database, cache, storage, memory/CPU, network, authentication/session, broker adapters, execution ledger, strategy runners, backtest, chart, notification and GB AI/LLM dependencies through existing domain health hooks.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/reliability/heartbeat.py` → `backend/gb_backend/reliability/watchdog.py` → `backend/gb_backend/database/market_inspector.py` → `backend/database_inventory.py` → `backend/local_start.py`.
Existing test references: `backend/pg_reference_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_database_inventory.py`, `backend/test_derivative_archive.py`, `backend/test_guardian_stress.py`, `backend/test_local_start.py`, `backend/test_reference_coverage.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_database_inventory.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_derivative_archive.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_local_start.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-03 — open
Detect exceptions, timeouts, failed/stuck jobs, deadlocks/heartbeat loss, stale or missing data, inconsistent state, duplicate work, reconciliation discrepancies, performance degradation, configuration drift and invariant breaches; distinguish scheduled inactivity and upstream/provider outages from faults.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/reliability/heartbeat.py` → `backend/gb_backend/reliability/watchdog.py` → `backend/central_archive_sync.py` → `backend/gb_backend/market_data/live_tick_cache.py` → `backend/gb_backend/execution/live_reconciliation.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_central_archive_sync.py`, `backend/test_guardian_stress.py`, `backend/test_kotak_index_stream.py`, `backend/test_live_reconciliation.py`, `backend/test_live_tick_cache.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_central_archive_sync.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_kotak_index_stream.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_live_reconciliation.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-04 — open
Use structured redacted logs, metrics, trace/correlation IDs and durable incident journal in PostgreSQL; restrict private run/account details by permission; never collect secrets, tokens, TOTP, passwords or unredacted broker payloads.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/reliability/heartbeat.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_guardian_stress.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-05 — open
Classify severity, affected scope, first/last seen, frequency and likely cause with evidence; correlate repeated events into one incident and avoid notification storms; show diagnosis confidence and unresolved root causes.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/reliability/heartbeat.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_guardian_stress.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-06 — open
Apply only approved bounded deterministic self-healing playbooks: restart isolated failed workers, reconnect approved feeds, retry idempotent jobs, resume missing-data fetch, invalidate safe caches and recover from confirmed checkpoints with locks, backoff, retry budgets and circuit breakers.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/reliability/watchdog.py` → `backend/central_archive_sync.py` → `backend/local_start.py` → `backend/gb_backend/legacy/strategy_recovery.py`.
Existing test references: `backend/pg_workspace_ci.py`, `backend/test_central_archive_sync.py`, `backend/test_guardian_stress.py`, `backend/test_local_start.py`, `backend/test_strategy_recovery.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_central_archive_sync.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_local_start.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_strategy_recovery.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-07 — open
Before and after recovery check dependencies, data integrity, ownership, leases, run/checkpoint version and relevant invariants; validate actual health and reconciliation, record outcome, roll back safe reversible changes when supported; otherwise isolate or escalate.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/reliability/watchdog.py` → `backend/gb_backend/legacy/strategy_recovery.py` → `backend/gb_backend/strategy/pg_paper_checkpoints.py` → `backend/gb_backend/execution/live_reconciliation.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_guardian_stress.py`, `backend/test_live_reconciliation.py`, `backend/test_pg_paper_checkpoint_chart.py`, `backend/test_strategy_model_orders.py`, `backend/test_strategy_recovery.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_live_reconciliation.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_pg_paper_checkpoint_chart.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_strategy_model_orders.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-08 — open
Trading safety: on unknown order/fill state, stale or inconsistent feed, or ownership/risk mismatch, fence unsafe actions and reconcile using exact account/run and broker evidence. Never retry uncertain mutations, fabricate fills, auto-enable Live, change strategy parameters, force exits or bypass risk controls.

Ordered candidate ownership: `backend/gb_backend/execution/execution_safety.py` → `backend/gb_backend/execution/live_reconciliation.py` → `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/reliability/stress.py` → `backend/gb_backend/execution/order_intents.py`.
Existing test references: `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_execution_safety.py`, `backend/test_groww_readonly.py`, `backend/test_guardian_stress.py`, `backend/test_live_reconciliation.py`, `backend/test_native_execution.py`, `backend/test_order_intents.py`, `backend/test_priority_order_worker.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_execution_safety.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_groww_readonly.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_live_reconciliation.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-09 — open
Never automatically rewrite production source, deploy unreviewed patches, alter security permissions, delete data, reset ledgers or run destructive migrations. Code defects and uncertain repairs produce an admin incident with proposed patch/evidence for reviewed tests and deployment.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/reliability/watchdog.py` → `backend/deploy_check.py`.
Existing test references: `backend/pg_workspace_ci.py`, `backend/test_deploy_check.py`, `backend/test_guardian_stress.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_deploy_check.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-10 — open
Admin Reliability Centre: live service topology/status, uptime and heartbeat age, incidents, severity, root-cause evidence, recovery attempts, unresolved issues, resource graphs, logs and action history; authorized acknowledge/assign/resolve and disable individual recovery playbooks.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/database/pg_identity.py` → `backend/pg_admin_panel.py` → `backend/gb_backend/web/desk/client.py`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_guardian_stress.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-11 — open
Report each significant incident and recovery result to authorized admin through notification centre, with critical immediate escalation, recurrence and unresolved incident reminders, plus daily system health/reliability summary and audit trail.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/database/pg_identity.py` → `backend/gb_backend/web/desk/client.py` → `builder/ui/js/89_alerts.js`.
Existing test references: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_guardian_stress.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-12 — open
Retain observation and incident state across process restarts; use resource-bounded sampling, retention and independent watchdog; test Termux/Android background, Doze, reboot, power/network loss, and external monitor if needed for genuine continuous observation.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/reliability/heartbeat.py` → `backend/gb_backend/reliability/watchdog.py` → `backend/local_start.py` → `flutter_app/lib/main.dart`.
Existing test references: `backend/pg_workspace_ci.py`, `backend/test_guardian_stress.py`, `backend/test_local_start.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`; `PYTHONPATH=backend python -m unittest discover -s backend -p test_local_start.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

### GB-16-13 — open
Fault-injection and integration acceptance: crashed worker, blocked scheduler, database outage, stale feed, disk pressure, token expiry, broker timeout/unknown order, duplicate event, supervisor death and failed recovery; verify safe actions, bounded retries, no order duplication, permissions and admin delivery.

Ordered candidate ownership: `backend/gb_backend/reliability/guardian.py` → `backend/gb_backend/reliability/watchdog.py` → `backend/gb_backend/reliability/stress.py` → `backend/test_guardian_stress.py` → `backend/test_deploy_check.py` → `backend/pg_runtime_ci.py`.
Existing test references: `backend/pg_workspace_ci.py`, `backend/test_guardian_stress.py`.
Local test candidates: `PYTHONPATH=backend python -m unittest discover -s backend -p test_guardian_stress.py -v`.
Evidence: local tests plus exact-head PostgreSQL/integrated browser CI where DB/API/UI is touched; APK CI for application changes; owner broker/device/production evidence for live feeds, provider certification, physical device and measured latency. Specific requirements in acceptance above remain binding.

## Historical candidate dependency groups (reference only; not execution units)

Only A01 above has approved executable contracts in this draft. Remaining groups are inspection order, not permission to blindly edit. Cross-batch integration dependencies require review.

- P02: `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/database/reference_plans.py`, `backend/gb_backend/database/reference_store.py`, `backend/reference_ingest.py`, `backend/gb_backend/database/pg_identity.py`, `backend/equity_ingest.py`, `backend/gb_backend/database/market_inspector.py`, `backend/central_archive_sync.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/market_data/chart_sessions.py`
- P03: `backend/gb_backend/market_data/observation_gaps.py`, `backend/futures.py`, `backend/gb_backend/database/derivative_identity.py`, `backend/gb_backend/database/derivative_store.py`, `backend/gb_backend/database/derivative_reader.py`, `backend/gb_backend/database/derivative_plans.py`, `backend/gb_backend/brokers/dhan/dhan_ingest.py`, `backend/gb_backend/brokers/dhan/dhan_manifest.py`, `backend/normalize_data.py`, `backend/gb_backend/database/financial_facts.py`
- P04: `backend/shareholding_ingest.py`, `backend/gb_backend/market_data/live_tick_cache.py`, `backend/gb_backend/legacy/tick_journal.py`, `backend/gb_backend/legacy/async_tick_writer.py`, `backend/gb_backend/market_data/feed_failover.py`, `backend/gb_backend/market_data/dedicated_feed_worker.py`, `backend/gb_backend/workspace/groww.py`, `backend/central_sync.py`, `backend/gap_recovery.py`, `backend/gb_backend/reliability/guardian.py`
- P05: `backend/database_inventory.py`, `backend/legacy_import.py`, `backend/migration_preflight.py`, `backend/gb_backend/workspace/accounts.py`, `backend/gb_backend/security/broker_vault.py`, `builder/ui/js/88_profile.js`, `builder/ui/js/88a_broker_fields.js`, `builder/ui/js/91a_broker_data_settings.js`, `backend/gb_backend/brokers/common/routing_preferences.py`, `backend/gb_backend/brokers/common/broker_router.py`
- P06: `backend/gb_backend/workspace/trading.py`, `backend/gb_backend/security/credential_vault.py`, `backend/gb_backend/brokers/groww/groww_auth.py`, `backend/gb_backend/brokers/kotak/kotak_sessions.py`, `builder/src_py/96_vault.py`, `backend/gb_backend/brokers/common/broker_session_policy.py`, `backend/gb_backend/brokers/groww/groww_session_cache.py`, `backend/gb_backend/brokers/common/native_execution.py`, `backend/gb_backend/brokers/upstox/upstox.py`, `backend/gb_backend/brokers/kotak/kotak_readonly.py`
- P07: `backend/gb_backend/brokers/kotak/kotak_instruments.py`, `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/gb_backend/brokers/kotak/kotak_reconcile.py`, `backend/gb_backend/brokers/groww/groww_readonly.py`, `backend/gb_backend/brokers/groww/groww_instruments.py`, `backend/gb_backend/brokers/groww/groww_stream.py`, `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/workspace/portfolio.py`, `backend/gb_backend/ai/portfolio_positions.py`, `backend/gb_backend/brokers/kotak/kotak_portfolio_report.py`
- P08: `backend/broker_profile_probe.py`, `backend/gb_backend/brokers/groww/groww_sdk_probe.py`, `backend/gb_backend/execution/execution_safety.py`, `backend/gb_backend/web/desk_identity_api.py`, `builder/ui/js/92_profilepage.js`, `backend/pg_admin_panel.py`, `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/market_inspector_view.py`, `builder/src_py/84g_data_center.py`, `builder/ui/js/47b_data_center.js`
- P09: `backend/gb_backend/ai/gb_ai_validation.py`, `backend/gb_backend/ai/gb_ai_walkforward.py`, `backend/gb_backend/web/desk_gb_ai.py`, `backend/gb_backend/reliability/heartbeat.py`, `backend/gb_backend/reliability/watchdog.py`, `backend/gb_backend/security/desk_auth.py`, `backend/sqlite_snapshot.py`, `backend/deploy_check.py`, `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/ai/derivative_research.py`
- P10: `backend/gb_backend/web/desk_chart_view.py`, `backend/gb_backend/web/desk/lab_tools.py`, `builder/ui/js/56_mchart.js`, `backend/gb_backend/web/desk/lab_market_workbench.py`, `backend/gb_backend/web/desk_instrument_view.py`, `backend/gb_backend/database/derivative_quality.py`, `backend/gb_backend/ai/market_workbench.py`, `builder/ui/js/50_sell_lab.js`, `backend/gb_backend/market_data/market_data_engine.py`, `backend/gb_backend/market_data/observation_candles.py`
- P11: `builder/src_py/97_livechart.py`, `builder/ui/js/80_livechart.js`, `backend/gb_backend/workspace/charts.py`, `backend/gb_backend/ai/lab_layout.py`, `builder/ui/css/96_art.css`, `builder/ui/js/34_tradechart.js`, `builder/src_py/90z_db_first.py`, `builder/ui/js/72_paper_page.js`, `backend/gb_backend/ai/research_evidence.py`, `builder/ui/js/65_ai_inline.js`
- P12: `builder/src_py/98b_live_feed.py`, `builder/src_py/20_indicators.py`, `backend/gb_backend/ai/prepared_math.py`, `builder/src_py/84a_mdata_core.py`, `builder/src_py/84c_mkt_api.py`, `builder/ui/js/85_home.js`, `backend/gb_backend/ai/instrument_research.py`, `backend/gb_backend/ai/workspace_research.py`, `backend/gb_backend/web/desk/research.py`, `backend/gb_backend/strategy/setup_scan.py`
- P13: `backend/gb_backend/strategy/setup_sources.py`, `backend/gb_backend/strategy/setup_evidence.py`, `backend/gb_backend/strategy/pg_strategy_library.py`, `backend/gb_backend/web/desk/setup_scan_view.py`, `backend/gb_backend/ai/advanced_scan.py`, `backend/gb_backend/ai/scan_receipts.py`, `builder/src_py/84d_alerts_engine.py`, `backend/gb_backend/web/desk/lab_dock.py`, `backend/gb_backend/ai/portfolio_book.py`, `backend/gb_backend/ai/portfolio_benchmark.py`
- P14: `backend/gb_backend/web/desk/portfolio_book_view.py`, `backend/gb_backend/web/desk/lab_artifacts.py`, `backend/gb_backend/web/desk/lab_engine_views.py`, `backend/gb_backend/web/desk/styles.py`, `backend/gb_backend/ai/research_artifacts.py`, `backend/gb_backend/ai/research_sheet.py`, `backend/gb_backend/ai/research_workbook.py`, `backend/gb_backend/ai/gb_ai.py`, `backend/pg_workspace_browser.py`, `builder/src_py/40_settings.py`
- P15: `builder/src_py/60_engine.py`, `builder/src_py/70_selling.py`, `builder/ui/js/10_build.js`, `builder/src_py/98c_paper_run.py`, `builder/src_py/30_conditions.py`, `backend/gb_backend/execution/strategy_model_orders.py`, `backend/gb_backend/execution/basket_close_coordination.py`, `builder/src_py/10_data.py`, `builder/src_py/98d_jobs_server.py`, `builder/src_py/50_stats.py`
- P16: `builder/ui/js/30_results.js`, `builder/ui/js/32_analytics.js`, `backend/gb_backend/execution/transaction_cost.py`, `builder/src_py/84e1_txn_cost.py`, `backend/gb_backend/ai/gb_ai_regime.py`, `builder/ui/js/31_results_tabs.js`, `backend/gb_backend/strategy/strategy_dispatch.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `builder/src_py/98a_paper_core.py`, `backend/gb_backend/strategy/pg_paper_start.py`
- P17: `backend/gb_backend/execution/order_intents.py`, `backend/gb_backend/strategy/pg_paper_checkpoints.py`, `backend/gb_backend/legacy/strategy_recovery.py`, `builder/src_py/98aa_replay_recovery.py`, `backend/local_start.py`, `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/priority_order_worker.py`, `backend/gb_backend/execution/confirmed_run_review.py`, `backend/gb_backend/reliability/stress.py`
- P18: `backend/gb_backend/workspace/run_diagnostics.py`, `builder/ui/js/89_alerts.js`, `flutter_app/lib/main.dart`, `flutter_app/android_src/MainActivity.kt`, `builder/src_py/97d_store_alerts.py`, `backend/gb_backend/workspace/execution.py`, `backend/test_guardian_stress.py`, `backend/test_deploy_check.py`, `backend/gb_backend/ai/gb_ai_bootstrap.py`, `builder/src_py/90h_ai_core.py`
- P19: `builder/src_py/90d_ai_advisor.py`, `builder/ui/js/61_ai_v4.js`, `builder/ui/js/60_ai.js`, `backend/gb_backend/ai/research_engine_views.py`, `builder/ui/js/64_screenai.js`, `backend/gb_backend/ai/gb_ai_structure.py`, `backend/gb_backend/ai/gb_ai_quant.py`, `builder/src_py/90a_ai_exec_plan.py`, `backend/gb_backend/ai/gb_ai_journal.py`, `builder/src_py/97a_store_core.py`
- P20: `backend/gb_backend/web/desk/quick_nav.py`, `backend/gb_backend/web/desk/routes.py`, `builder/ui/js/75_tabs.js`, `builder/ui/js/76_shell.js`, `builder/ui/js/00_core.js`, `builder/ui/js/99_init.js`, `flutter_app/lib/local_api.dart`, `flutter_app/lib/builder_launcher.dart`, `flutter_app/build.sh`, `README.md`
- P21: `builder/ARCHITECTURE.md`, `archive/DEVELOPMENT_STATUS.md`, `MASTER_BLUEPRINT.md`, `backend/pg_market_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_reference_ci.py`, `backend/test_derivative_archive.py`, `backend/test_reference_coverage.py`, `backend/test_gap_recovery.py`, `backend/test_reference_ingest.py`
- P22: `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_central_archive_sync.py`, `backend/pg_index_minutes_ci.py`, `backend/test_chart_sessions.py`, `backend/test_observation_gaps.py`, `backend/test_dhan_ingest.py`, `backend/test_dhan_manifest.py`
- P23: `backend/test_normalize_data.py`, `backend/test_shareholding_ingest.py`, `backend/test_kotak_index_stream.py`, `backend/test_live_tick_cache.py`, `backend/test_async_tick_writer.py`, `backend/test_tick_journal.py`, `backend/test_feed_failover.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_groww_callback.py`, `backend/test_market_data_engine.py`
- P24: `backend/test_strategy_dispatch.py`, `backend/test_groww_readonly.py`, `backend/test_central_pause.py`, `backend/test_central_sync.py`, `backend/test_reference_integration.py`, `backend/test_database_inventory.py`, `backend/test_migration_preflight.py`, `backend/test_broker_settings_ui.js`, `backend/test_routing_preferences.py`, `backend/test_multi_provider.py`
- P25: `backend/test_credential_vault.py`, `backend/test_groww_auth.py`, `backend/test_kotak_sessions.py`, `backend/test_broker_session_policy.py`, `backend/test_groww_session_cache.py`, `backend/test_native_execution.py`, `backend/test_groww_market.py`, `backend/test_kotak_instruments.py`, `backend/test_kotak_quotes.py`, `backend/test_kotak_readonly.py`
- P26: `backend/test_kotak_reconcile.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_observation_feed.py`, `backend/test_portfolio_positions.py`, `backend/test_backend_package_layout.py`, `backend/test_kotak_portfolio_report.py`, `backend/test_broker_profile.py`, `backend/test_groww_sdk_probe.py`, `backend/test_execution_safety.py`, `backend/test_priority_order_worker.py`
- P27: `backend/test_desk_auth.py`, `backend/test_data_center.py`, `backend/test_data_center_ui.js`, `backend/test_gb_ai_validation.py`, `backend/test_gb_ai_bootstrap.py`, `backend/test_gb_ai_walkforward.py`, `backend/test_live_reconciliation.py`, `backend/test_pg_paper_checkpoint_chart.py`, `backend/test_private_builder.py`, `backend/test_sqlite_snapshot.py`
- P28: `backend/lab_market_workbench_browser.py`, `backend/test_market_workbench.py`, `backend/test_payoff_workspace_ui.js`, `backend/dashboard_browser.py`, `builder/tests/test_master_key.py`, `backend/test_run_basket_valuation.py`, `backend/lab_artifacts_browser.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_research_artifacts.py`
- P29: `backend/payoff_browser.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py`, `backend/test_db_first.py`, `backend/test_setup_scan.py`, `backend/test_advanced_scan.py`, `backend/test_research_evidence.py`, `backend/test_scan_receipts.py`, `backend/test_workspace_research.py`, `builder/tests/test_feed_diagnostic.py`
- P30: `builder/tests/test_paper_owner.py`, `builder/tests/test_replay_restart.py`, `backend/test_prepared_math.py`, `backend/test_alert_evidence.py`, `backend/test_instrument_research.py`, `backend/test_setup_evidence.py`, `backend/test_setup_sources.py`, `backend/test_portfolio_benchmark.py`, `backend/test_research_workbook.py`, `backend/test_gb_ai.py`
- P31: `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_target_replay.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_payoff_workspace.py`, `backend/test_strategy_model_orders.py`, `backend/test_basket_close_coordination.py`, `builder/tests/test_option_liquidity.py`, `backend/test_gb_ai_regime.py`, `backend/test_paper_cost_wiring.py`, `backend/test_transaction_cost.py`
- P32: `backend/test_paper_integrity.py`, `builder/tests/test_confirmed_condition_review.py`, `backend/test_order_intents.py`, `backend/test_strategy_recovery.py`, `backend/test_local_start.py`, `backend/test_confirmed_run_review.py`, `backend/test_gb_ai_structure.py`, `backend/test_gb_ai_quant.py`, `backend/test_gb_ai_journal.py`, `builder/tests/test_auth_foundation.py`

## Tracked file inventory (584 baseline paths)

Ownership lists explicitly assigned open IDs; a dash means no exact open-item assignment established, not complete. Status is a conservative static classification. Wrapper points at a canonical file and is not a duplicate engine. Tests can be indirect; lexical call graphs do not establish runtime authorization.

| File | Open-item owners | Status / disposition | Import / lexical callers | Test references |
|---|---|---|---|---|
| `.github/workflows/data-tests.yml` | — | existing; acceptance not independently audited | — | — |
| `.github/workflows/flutter-apk.yml` | — | existing; acceptance not independently audited | — | — |
| `.gitignore` | — | existing; acceptance not independently audited | — | — |
| `AGENTS.md` | — | existing; acceptance not independently audited | — | — |
| `archive/DEVELOPMENT_STATUS.md` | GB-13-08 | partial / audit | — | — |
| `EXECUTION_TREE.md` | — | existing; acceptance not independently audited | — | — |
| `MASTER_BLUEPRINT.md` | GB-13-08 | partial / audit | — | — |
| `README.md` | GB-13-08 | partial / audit | — | — |
| `backend/BACKEND_TREE.md` | — | existing; acceptance not independently audited | — | — |
| `backend/ai_v4_smoke.py` | — | existing; acceptance not independently audited | — | — |
| `backend/app.py` | — | existing; acceptance not independently audited | `backend/test_local_market_api.py` | `backend/test_local_market_api.py` |
| `backend/async_tick_writer.py` | GB-01-09 | compatibility alias → backend/gb_backend/legacy/async_tick_writer.py; retain one owner | `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/test_async_tick_writer.py`, `backend/test_kotak_index_stream.py` | `backend/test_async_tick_writer.py`, `backend/test_kotak_index_stream.py` |
| `backend/broker_profile_probe.py` | GB-11-10 | partial / audit | `backend/test_broker_profile.py` | `backend/test_broker_profile.py` |
| `backend/broker_router.py` | GB-11-02, GB-11-04 | compatibility alias → backend/gb_backend/brokers/common/broker_router.py; retain one owner | `backend/exchange_eod.py`, `backend/test_multi_provider.py` | `backend/test_multi_provider.py` |
| `backend/broker_session_policy.py` | GB-11-04 | compatibility alias → backend/gb_backend/brokers/common/broker_session_policy.py; retain one owner | `backend/gb_backend/brokers/groww/groww_session_cache.py`, `backend/test_broker_session_policy.py` | `backend/test_broker_session_policy.py` |
| `backend/broker_vault.py` | GB-11-01, GB-11-03 | compatibility alias → backend/gb_backend/security/broker_vault.py; retain one owner | `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/workspace/accounts.py`, `backend/gb_backend/workspace/shared.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py` | `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py` |
| `backend/central_archive_sync.py` | GB-01-02, GB-01-04, GB-01-05, GB-01-10, GB-16-03, GB-16-06 | partial / audit | `backend/test_central_archive_sync.py` | `backend/test_central_archive_sync.py` |
| `backend/central_sync.py` | GB-01-10 | partial / audit | `backend/gb_backend/database/market_inspector.py`, `backend/test_central_archive_sync.py`, `backend/test_central_pause.py`, `backend/test_central_sync.py`, `backend/test_reference_integration.py` | `backend/test_central_archive_sync.py`, `backend/test_central_pause.py`, `backend/test_central_sync.py`, `backend/test_reference_integration.py` |
| `backend/chart_sessions.py` | GB-01-03, GB-06-01, GB-06-09 | compatibility alias → backend/gb_backend/market_data/chart_sessions.py; retain one owner | `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_chart_sessions.py` | `backend/test_chart_sessions.py` |
| `backend/config.py` | — | existing; acceptance not independently audited | `backend/app.py`, `backend/downloader.py`, `backend/futures.py`, `backend/gb_backend/brokers/upstox/upstox.py`, `backend/options.py`, `backend/probe_options.py`, `backend/store.py` | — |
| `backend/credential_vault.py` | GB-11-03, GB-12-08 | compatibility alias → backend/gb_backend/security/credential_vault.py; retain one owner | `backend/central_archive_sync.py`, `backend/gb_backend/brokers/groww/groww_session_cache.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/database/pg_provision.py`, `backend/gb_backend/reliability/guardian.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_history_batch.py`, `backend/pg_runtime_ci.py`, `backend/test_credential_vault.py` | `backend/pg_runtime_ci.py`, `backend/test_credential_vault.py` |
| `backend/dashboard_browser.py` | GB-02-01, GB-02-13, GB-06-01, GB-06-02, GB-06-04, GB-06-05, GB-06-08, GB-06-09, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-07-05, GB-07-06, GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07, GB-08-08, GB-09-01, GB-09-02, GB-09-03, GB-09-07, GB-09-09, GB-10-07, GB-13-01, GB-13-02, GB-13-05, GB-14-03, GB-14-05, GB-14-06 | test / evidence; not implementation | — | — |
| `backend/database_inventory.py` | GB-01-11, GB-16-02 | partial / audit | `backend/test_database_inventory.py` | `backend/test_database_inventory.py` |
| `backend/dedicated_feed_worker.py` | GB-01-09, GB-06-11, GB-06-13 | compatibility alias → backend/gb_backend/market_data/dedicated_feed_worker.py; retain one owner | `backend/gb_backend/market_data/feed_failover.py`, `backend/gb_backend/market_data/market_data_engine.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_groww_callback.py`, `backend/test_market_data_engine.py`, `backend/test_strategy_dispatch.py` | `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_groww_callback.py`, `backend/test_market_data_engine.py`, `backend/test_strategy_dispatch.py` |
| `backend/deploy_check.py` | GB-10-11, GB-12-08, GB-13-07, GB-16-09 | partial / audit | `backend/broker_profile_probe.py`, `backend/test_deploy_check.py` | `backend/test_deploy_check.py` |
| `backend/desk_auth.py` | GB-12-08 | compatibility alias → backend/gb_backend/security/desk_auth.py; retain one owner | `backend/gb_backend/brokers/kotak/kotak_sessions.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/strategy/pg_paper_checkpoints.py`, `backend/gb_backend/strategy/pg_paper_start.py`, `backend/gb_backend/strategy/pg_strategy_library.py`, `backend/gb_backend/strategy/revision_review.py`, `backend/gb_backend/web/desk_identity_api.py`, `backend/gb_backend/workspace/run_diagnostics.py`, `backend/gb_backend/workspace/shared.py`, `backend/legacy_history.py`, `backend/legacy_history_ci.py`, `backend/legacy_import.py`, `backend/legacy_import_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/private_builder.py`, `backend/test_desk_auth.py`, `backend/test_groww_readonly.py`, `backend/test_kotak_sessions.py`, `backend/test_live_reconciliation.py`, `backend/test_pg_paper_checkpoint_chart.py`, `backend/test_private_builder.py` | `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_desk_auth.py`, `backend/test_groww_readonly.py`, `backend/test_kotak_sessions.py`, `backend/test_live_reconciliation.py`, `backend/test_pg_paper_checkpoint_chart.py`, `backend/test_private_builder.py` |
| `backend/desk_chart_view.py` | GB-03-26, GB-04-05, GB-05-09, GB-06-01, GB-06-02, GB-06-03, GB-06-04, GB-06-05, GB-06-06, GB-06-07, GB-06-08, GB-06-10, GB-06-12, GB-06-13, GB-09-07, GB-10-10 | compatibility alias → backend/gb_backend/web/desk_chart_view.py; retain one owner | `backend/gb_backend/web/desk/routes.py` | — |
| `backend/desk_gb_ai.py` | GB-03-11, GB-03-27, GB-05-09, GB-06-07, GB-07-01, GB-07-03, GB-07-05, GB-07-06, GB-07-07, GB-07-08, GB-07-09, GB-12-06 | compatibility alias → backend/gb_backend/web/desk_gb_ai.py; retain one owner | `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/markup.py`, `backend/gb_backend/web/desk/routes.py` | — |
| `backend/desk_identity_api.py` | GB-03-11, GB-12-02, GB-12-04, GB-14-06 | compatibility alias → backend/gb_backend/web/desk_identity_api.py; retain one owner | `backend/gb_backend/web/pg_identity_api.py`, `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_desk_auth.py` | `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_desk_auth.py` |
| `backend/desk_instrument_view.py` | GB-02-01, GB-02-03, GB-02-08, GB-05-01, GB-05-09, GB-07-03, GB-13-04 | compatibility alias → backend/gb_backend/web/desk_instrument_view.py; retain one owner | `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/markup.py`, `backend/gb_backend/web/desk/routes.py` | — |
| `backend/dhan_ingest.py` | GB-01-05, GB-11-05 | compatibility alias → backend/gb_backend/brokers/dhan/dhan_ingest.py; retain one owner | `backend/deploy_check.py`, `backend/test_dhan_ingest.py` | `backend/test_dhan_ingest.py` |
| `backend/dhan_manifest.py` | GB-01-05, GB-11-05 | compatibility alias → backend/gb_backend/brokers/dhan/dhan_manifest.py; retain one owner | `backend/test_dhan_manifest.py` | `backend/test_dhan_manifest.py` |
| `backend/downloader.py` | — | existing; acceptance not independently audited | `backend/app.py`, `backend/futures.py`, `backend/options.py` | — |
| `backend/equity_batch.py` | — | existing; acceptance not independently audited | `backend/test_equity_batch.py` | `backend/test_equity_batch.py` |
| `backend/equity_ingest.py` | GB-01-02, GB-01-10 | partial / audit | `backend/equity_batch.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/test_central_archive_sync.py`, `backend/test_reference_coverage.py` | `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/test_central_archive_sync.py`, `backend/test_reference_coverage.py` |
| `backend/exchange_eod.py` | — | existing; acceptance not independently audited | `backend/exchange_sync.py`, `backend/test_multi_provider.py` | `backend/test_multi_provider.py` |
| `backend/exchange_sync.py` | — | existing; acceptance not independently audited | `backend/test_exchange_sync.py` | `backend/test_exchange_sync.py` |
| `backend/execution_safety.py` | GB-10-08, GB-10-11, GB-11-10, GB-15-02, GB-15-04, GB-15-05, GB-15-06, GB-16-08 | compatibility alias → backend/gb_backend/execution/execution_safety.py; retain one owner | `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/execution/priority_order_worker.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_execution_safety.py`, `backend/test_priority_order_worker.py` | `backend/test_execution_safety.py`, `backend/test_priority_order_worker.py` |
| `backend/feed_failover.py` | GB-01-09 | compatibility alias → backend/gb_backend/market_data/feed_failover.py; retain one owner | `backend/test_feed_failover.py` | `backend/test_feed_failover.py` |
| `backend/futures.py` | GB-01-04 | partial / audit | — | — |
| `backend/gap_recovery.py` | GB-01-10 | partial / audit | `backend/gb_backend/database/derivative_quality.py`, `backend/gb_backend/database/derivative_reader.py`, `backend/gb_backend/database/market_inspector.py`, `backend/pg_reference_ci.py`, `backend/reference_ingest.py`, `backend/test_gap_recovery.py`, `backend/test_reference_coverage.py`, `backend/test_reference_ingest.py` | `backend/pg_reference_ci.py`, `backend/test_gap_recovery.py`, `backend/test_reference_coverage.py`, `backend/test_reference_ingest.py` |
| `backend/gb_ai.py` | GB-03-27, GB-07-01, GB-07-04, GB-07-09 | compatibility alias → backend/gb_backend/ai/gb_ai.py; retain one owner | `backend/gb_backend/database/pg_market.py`, `backend/test_gb_ai.py` | `backend/test_gb_ai.py` |
| `backend/gb_ai_bootstrap.py` | GB-07-01 | compatibility alias → backend/gb_backend/ai/gb_ai_bootstrap.py; retain one owner | `backend/gb_backend/ai/gb_ai_walkforward.py`, `backend/test_gb_ai_bootstrap.py` | `backend/test_gb_ai_bootstrap.py` |
| `backend/gb_ai_journal.py` | GB-07-08 | compatibility alias → backend/gb_backend/ai/gb_ai_journal.py; retain one owner | `backend/gb_backend/database/pg_market.py`, `backend/pg_market_ci.py`, `backend/test_gb_ai_journal.py` | `backend/pg_market_ci.py`, `backend/test_gb_ai_journal.py` |
| `backend/gb_ai_quant.py` | GB-07-06, GB-07-07 | compatibility alias → backend/gb_backend/ai/gb_ai_quant.py; retain one owner | `backend/gb_backend/ai/gb_ai.py`, `backend/gb_backend/ai/gb_ai_validation.py`, `backend/test_gb_ai_quant.py` | `backend/test_gb_ai_quant.py` |
| `backend/gb_ai_regime.py` | GB-07-07, GB-09-08 | compatibility alias → backend/gb_backend/ai/gb_ai_regime.py; retain one owner | `backend/gb_backend/ai/gb_ai.py`, `backend/gb_backend/ai/gb_ai_structure.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_gb_ai_regime.py` | `backend/test_gb_ai_regime.py` |
| `backend/gb_ai_scorecard.py` | — | compatibility alias → backend/gb_backend/ai/gb_ai_scorecard.py; retain one owner | `backend/gb_backend/database/pg_market.py`, `backend/test_gb_ai_scorecard.py` | `backend/test_gb_ai_scorecard.py` |
| `backend/gb_ai_structure.py` | GB-07-06 | compatibility alias → backend/gb_backend/ai/gb_ai_structure.py; retain one owner | `backend/gb_backend/ai/gb_ai.py`, `backend/test_gb_ai_structure.py` | `backend/test_gb_ai_structure.py` |
| `backend/gb_ai_validation.py` | GB-03-11, GB-07-07, GB-09-08, GB-12-06 | compatibility alias → backend/gb_backend/ai/gb_ai_validation.py; retain one owner | `backend/gb_backend/ai/gb_ai.py`, `backend/gb_backend/ai/gb_ai_journal.py`, `backend/gb_backend/ai/gb_ai_walkforward.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_gb_ai_validation.py` | `backend/test_gb_ai_validation.py` |
| `backend/gb_ai_walkforward.py` | GB-03-11, GB-09-08, GB-12-06 | compatibility alias → backend/gb_backend/ai/gb_ai_walkforward.py; retain one owner | `backend/gb_backend/ai/gb_ai.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_gb_ai_bootstrap.py`, `backend/test_gb_ai_walkforward.py` | `backend/test_gb_ai_bootstrap.py`, `backend/test_gb_ai_walkforward.py` |
| `backend/gb_backend/__init__.py` | — | package marker | — | — |
| `backend/gb_backend/ai/__init__.py` | — | package marker | `backend/gb_backend/ai/workspace_research.py` | — |
| `backend/gb_backend/ai/advanced_scan.py` | GB-02-12, GB-02-13 | partial / audit | `backend/gb_backend/database/pg_market.py`, `backend/test_advanced_scan.py` | `backend/test_advanced_scan.py` |
| `backend/gb_backend/ai/derivative_research.py` | GB-04-05, GB-04-08, GB-05-03, GB-05-04, GB-05-07, GB-05-09, GB-06-03 | partial / audit | `backend/gb_backend/database/derivative_quality.py`, `backend/gb_backend/workspace/groww.py`, `backend/lab_market_workbench_browser.py`, `backend/pg_derivative_ci.py`, `backend/test_market_workbench.py` | `backend/lab_market_workbench_browser.py`, `backend/pg_derivative_ci.py`, `backend/test_market_workbench.py` |
| `backend/gb_backend/ai/gb_ai.py` | GB-03-27, GB-07-01, GB-07-04, GB-07-09 | partial / audit | `backend/gb_ai.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_gb_ai.py` | `backend/test_gb_ai.py` |
| `backend/gb_backend/ai/gb_ai_bootstrap.py` | GB-07-01 | partial / audit | `backend/gb_ai_bootstrap.py`, `backend/gb_backend/ai/gb_ai_walkforward.py`, `backend/test_gb_ai_bootstrap.py` | `backend/test_gb_ai_bootstrap.py` |
| `backend/gb_backend/ai/gb_ai_journal.py` | GB-07-08 | partial / audit | `backend/gb_ai_journal.py`, `backend/gb_backend/database/pg_market.py`, `backend/pg_market_ci.py`, `backend/test_gb_ai_journal.py` | `backend/pg_market_ci.py`, `backend/test_gb_ai_journal.py` |
| `backend/gb_backend/ai/gb_ai_quant.py` | GB-07-06, GB-07-07 | partial / audit | `backend/gb_ai_quant.py`, `backend/gb_backend/ai/gb_ai.py`, `backend/gb_backend/ai/gb_ai_validation.py`, `backend/gb_backend/ai/workspace_research.py`, `backend/test_gb_ai_quant.py` | `backend/test_gb_ai_quant.py` |
| `backend/gb_backend/ai/gb_ai_regime.py` | GB-07-07, GB-09-08 | partial / audit | `backend/gb_ai_regime.py`, `backend/gb_backend/ai/gb_ai.py`, `backend/gb_backend/ai/gb_ai_structure.py`, `backend/gb_backend/ai/workspace_research.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_gb_ai_regime.py` | `backend/test_gb_ai_regime.py` |
| `backend/gb_backend/ai/gb_ai_scorecard.py` | — | existing; acceptance not independently audited | `backend/gb_ai_scorecard.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_gb_ai_scorecard.py` | `backend/test_gb_ai_scorecard.py` |
| `backend/gb_backend/ai/gb_ai_structure.py` | GB-07-06 | partial / audit | `backend/gb_ai_structure.py`, `backend/gb_backend/ai/gb_ai.py`, `backend/gb_backend/ai/workspace_research.py`, `backend/test_gb_ai_structure.py` | `backend/test_gb_ai_structure.py` |
| `backend/gb_backend/ai/gb_ai_validation.py` | GB-03-11, GB-07-07, GB-09-08, GB-12-06 | partial / audit | `backend/gb_ai_validation.py`, `backend/gb_backend/ai/gb_ai.py`, `backend/gb_backend/ai/gb_ai_journal.py`, `backend/gb_backend/ai/gb_ai_walkforward.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_gb_ai_validation.py` | `backend/test_gb_ai_validation.py` |
| `backend/gb_backend/ai/gb_ai_walkforward.py` | GB-03-11, GB-09-08, GB-12-06 | partial / audit | `backend/gb_ai_walkforward.py`, `backend/gb_backend/ai/gb_ai.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_gb_ai_bootstrap.py`, `backend/test_gb_ai_walkforward.py` | `backend/test_gb_ai_bootstrap.py`, `backend/test_gb_ai_walkforward.py` |
| `backend/gb_backend/ai/instrument_research.py` | GB-02-03 | partial / audit | `backend/gb_backend/ai/advanced_scan.py`, `backend/gb_backend/ai/gb_ai_journal.py`, `backend/gb_backend/ai/gb_ai_quant.py`, `backend/gb_backend/ai/gb_ai_validation.py`, `backend/gb_backend/ai/gb_ai_walkforward.py`, `backend/gb_backend/ai/prepared_math.py`, `backend/gb_backend/ai/research_artifacts.py`, `backend/gb_backend/ai/workspace_research.py`, `backend/gb_backend/database/pg_market.py`, `backend/instrument_research.py`, `backend/test_instrument_research.py` | `backend/test_instrument_research.py` |
| `backend/gb_backend/ai/lab_analytics.py` | GB-03-16, GB-03-22, GB-04-05, GB-04-08, GB-06-03, GB-06-04, GB-07-04 | partial / audit | `backend/gb_backend/ai/lab_layout.py`, `backend/gb_backend/ai/research_artifacts.py`, `backend/gb_backend/brokers/groww/groww_historical_research.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/workspace/groww.py`, `backend/test_lab_analytics_sheet.py` | `backend/test_lab_analytics_sheet.py` |
| `backend/gb_backend/ai/lab_layout.py` | GB-03-16, GB-03-17, GB-03-18, GB-03-19, GB-03-20, GB-03-21, GB-03-23, GB-03-24, GB-03-28, GB-03-30, GB-06-02, GB-06-08, GB-06-12 | partial / audit | `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/ai/portfolio_benchmark.py`, `backend/gb_backend/ai/research_artifacts.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/web/desk/lab_dock.py`, `backend/lab_artifacts_browser.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_research_artifacts.py` | `backend/lab_artifacts_browser.py`, `backend/test_lab_layout.py`, `backend/test_portfolio_book.py`, `backend/test_research_artifacts.py` |
| `backend/gb_backend/ai/market_workbench.py` | GB-02-03, GB-05-09, GB-07-04 | partial / audit | `backend/gb_backend/ai/derivative_research.py`, `backend/gb_backend/brokers/groww/groww_historical_research.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/trading.py`, `backend/lab_market_workbench_browser.py`, `backend/test_market_workbench.py` | `backend/lab_market_workbench_browser.py`, `backend/test_market_workbench.py` |
| `backend/gb_backend/ai/portfolio_benchmark.py` | GB-03-17 | partial / audit | `backend/gb_backend/database/pg_market.py`, `backend/test_portfolio_benchmark.py` | `backend/test_portfolio_benchmark.py` |
| `backend/gb_backend/ai/portfolio_book.py` | GB-03-17 | partial / audit | `backend/gb_backend/ai/lab_layout.py`, `backend/gb_backend/ai/portfolio_positions.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_portfolio_book.py` | `backend/test_portfolio_book.py` |
| `backend/gb_backend/ai/portfolio_positions.py` | GB-03-17, GB-03-22, GB-11-09 | partial / audit | `backend/gb_backend/database/pg_market.py`, `backend/test_portfolio_positions.py` | `backend/test_portfolio_positions.py` |
| `backend/gb_backend/ai/prepared_math.py` | GB-03-21, GB-03-29, GB-06-13, GB-13-05 | partial / audit | `backend/gb_backend/ai/advanced_scan.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_prepared_math.py` | `backend/test_prepared_math.py` |
| `backend/gb_backend/ai/research_artifacts.py` | GB-03-22, GB-03-23, GB-03-24, GB-03-25, GB-03-26, GB-03-27, GB-03-28, GB-03-30 | partial / audit | `backend/gb_backend/ai/lab_layout.py`, `backend/gb_backend/database/pg_market.py`, `backend/lab_artifacts_browser.py`, `backend/test_research_artifacts.py` | `backend/lab_artifacts_browser.py`, `backend/test_research_artifacts.py` |
| `backend/gb_backend/ai/research_engine_views.py` | GB-07-04 | partial / audit | `backend/gb_backend/ai/lab_layout.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_workspace_research.py` | `backend/test_workspace_research.py` |
| `backend/gb_backend/ai/research_evidence.py` | GB-02-08, GB-03-26, GB-06-07, GB-07-04 | partial / audit | `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/ai/market_workbench.py`, `backend/gb_backend/ai/portfolio_benchmark.py`, `backend/gb_backend/ai/portfolio_positions.py`, `backend/gb_backend/ai/research_artifacts.py`, `backend/gb_backend/ai/research_engine_views.py`, `backend/gb_backend/ai/scan_receipts.py`, `backend/gb_backend/ai/workspace_research.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/strategy/setup_scan.py`, `backend/lab_artifacts_browser.py`, `backend/pg_market_ci.py`, `backend/test_advanced_scan.py`, `backend/test_research_evidence.py`, `backend/test_scan_receipts.py`, `backend/test_workspace_research.py` | `backend/lab_artifacts_browser.py`, `backend/pg_market_ci.py`, `backend/test_advanced_scan.py`, `backend/test_research_evidence.py`, `backend/test_scan_receipts.py`, `backend/test_workspace_research.py` |
| `backend/gb_backend/ai/research_risk.py` | — | existing; acceptance not independently audited | `backend/gb_backend/ai/advanced_scan.py`, `backend/gb_backend/ai/prepared_math.py`, `backend/gb_backend/ai/workspace_research.py`, `backend/gb_backend/database/pg_market.py`, `backend/research_risk.py`, `backend/test_research_risk.py` | `backend/test_research_risk.py` |
| `backend/gb_backend/ai/research_sheet.py` | GB-03-24, GB-03-25, GB-03-30 | partial / audit | `backend/gb_backend/ai/lab_layout.py`, `backend/gb_backend/ai/research_artifacts.py`, `backend/gb_backend/ai/research_workbook.py`, `backend/gb_backend/database/pg_market.py`, `backend/lab_artifacts_browser.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_research_artifacts.py`, `backend/test_research_workbook.py` | `backend/lab_artifacts_browser.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_research_artifacts.py`, `backend/test_research_workbook.py` |
| `backend/gb_backend/ai/research_workbook.py` | GB-03-24, GB-03-25 | partial / audit | `backend/gb_backend/database/pg_market.py`, `backend/pg_market_ci.py`, `backend/test_research_workbook.py` | `backend/pg_market_ci.py`, `backend/test_research_workbook.py` |
| `backend/gb_backend/ai/scan_receipts.py` | GB-02-12, GB-02-13 | partial / audit | `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/strategy/setup_scan.py`, `backend/pg_market_ci.py`, `backend/pg_workspace_browser.py`, `backend/test_portfolio_benchmark.py`, `backend/test_portfolio_positions.py`, `backend/test_scan_receipts.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py` | `backend/pg_market_ci.py`, `backend/pg_workspace_browser.py`, `backend/test_portfolio_benchmark.py`, `backend/test_portfolio_positions.py`, `backend/test_scan_receipts.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py` |
| `backend/gb_backend/ai/workspace_research.py` | GB-02-08 | partial / audit | `backend/gb_backend/ai/research_engine_views.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_workspace_research.py` | `backend/test_workspace_research.py` |
| `backend/gb_backend/brokers/__init__.py` | — | package marker | — | — |
| `backend/gb_backend/brokers/common/__init__.py` | — | package marker | — | — |
| `backend/gb_backend/brokers/common/broker_router.py` | GB-11-02, GB-11-04 | partial / audit | `backend/broker_router.py`, `backend/exchange_eod.py`, `backend/test_multi_provider.py` | `backend/test_multi_provider.py` |
| `backend/gb_backend/brokers/common/broker_session_policy.py` | GB-11-04 | partial / audit | `backend/broker_session_policy.py`, `backend/gb_backend/brokers/groww/groww_session_cache.py`, `backend/test_broker_session_policy.py` | `backend/test_broker_session_policy.py` |
| `backend/gb_backend/brokers/common/native_execution.py` | GB-10-06, GB-10-08, GB-10-11, GB-11-05, GB-11-06, GB-11-07, GB-11-08, GB-11-10 | partial / audit | `backend/gb_backend/workspace/accounts.py`, `backend/test_native_execution.py` | `backend/test_native_execution.py` |
| `backend/gb_backend/brokers/common/routing_preferences.py` | GB-10-03, GB-11-02 | partial / audit | `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/web/desk_identity_api.py`, `backend/gb_backend/workspace/shared.py`, `backend/pg_runtime_ci.py`, `backend/routing_preferences.py`, `backend/test_routing_preferences.py` | `backend/pg_runtime_ci.py`, `backend/test_routing_preferences.py` |
| `backend/gb_backend/brokers/dhan/__init__.py` | — | package marker | `backend/test_derivative_archive.py` | `backend/test_derivative_archive.py` |
| `backend/gb_backend/brokers/dhan/dhan_ingest.py` | GB-01-05, GB-11-05 | partial / audit | `backend/deploy_check.py`, `backend/dhan_ingest.py`, `backend/test_derivative_archive.py`, `backend/test_dhan_ingest.py` | `backend/test_derivative_archive.py`, `backend/test_dhan_ingest.py` |
| `backend/gb_backend/brokers/dhan/dhan_manifest.py` | GB-01-05, GB-11-05 | partial / audit | `backend/dhan_manifest.py`, `backend/test_dhan_manifest.py` | `backend/test_dhan_manifest.py` |
| `backend/gb_backend/brokers/groww/__init__.py` | — | package marker | `backend/test_market_workbench.py` | `backend/test_market_workbench.py` |
| `backend/gb_backend/brokers/groww/groww_auth.py` | GB-11-03, GB-11-04, GB-11-08 | partial / audit | `backend/gb_backend/brokers/groww/groww_readonly.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_auth.py`, `backend/test_groww_auth.py` | `backend/test_groww_auth.py` |
| `backend/gb_backend/brokers/groww/groww_builder_feed.py` | — | existing; acceptance not independently audited | `backend/gb_backend/workspace/shared.py`, `backend/groww_builder_feed.py`, `backend/test_groww_builder_feed.py`, `backend/test_shared_paper_minutes.py`, `builder/algo_builder.py`, `builder/src_py/98b_live_feed.py`, `builder/tests/test_groww_paper_runtime.py` | `backend/test_groww_builder_feed.py`, `backend/test_shared_paper_minutes.py`, `builder/tests/test_groww_paper_runtime.py` |
| `backend/gb_backend/brokers/groww/groww_callback.py` | — | existing; acceptance not independently audited | `backend/gb_backend/market_data/market_data_engine.py`, `backend/groww_callback.py`, `backend/test_chart_reconnect.py`, `backend/test_groww_callback.py` | `backend/test_chart_reconnect.py`, `backend/test_groww_callback.py` |
| `backend/gb_backend/brokers/groww/groww_chart_transport.py` | — | existing; acceptance not independently audited | `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_chart_transport.py`, `backend/test_chart_reconnect.py`, `backend/test_groww_chart_transport.py` | `backend/test_chart_reconnect.py`, `backend/test_groww_chart_transport.py` |
| `backend/gb_backend/brokers/groww/groww_historical_research.py` | — | existing; acceptance not independently audited | `backend/gb_backend/workspace/groww.py`, `backend/test_market_workbench.py` | `backend/test_market_workbench.py` |
| `backend/gb_backend/brokers/groww/groww_instruments.py` | GB-11-08 | partial / audit | `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_instruments.py`, `backend/test_groww_market.py`, `builder/algo_builder.py`, `builder/src_py/98b_live_feed.py` | `backend/test_groww_market.py` |
| `backend/gb_backend/brokers/groww/groww_market_window.py` | — | existing; acceptance not independently audited | `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_market_window.py`, `backend/test_groww_market_window.py` | `backend/test_groww_market_window.py` |
| `backend/gb_backend/brokers/groww/groww_paper_candles.py` | — | existing; acceptance not independently audited | `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/brokers/groww/groww_historical_research.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/execution/basket_close_coordination.py`, `backend/gb_backend/execution/confirmed_run_review.py`, `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/execution/strategy_model_orders.py`, `backend/gb_backend/strategy/pg_paper_start.py`, `backend/gb_backend/workspace/charts.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_paper_candles.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_basket_close_coordination.py`, `backend/test_confirmed_run_review.py`, `backend/test_groww_builder_feed.py`, `backend/test_groww_paper_candles.py`, `backend/test_market_workbench.py`, `backend/test_run_basket_valuation.py`, `backend/test_shared_paper_minutes.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py` | `backend/pg_index_minutes_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_basket_close_coordination.py`, `backend/test_confirmed_run_review.py`, `backend/test_groww_builder_feed.py`, `backend/test_groww_paper_candles.py`, `backend/test_market_workbench.py`, `backend/test_run_basket_valuation.py`, `backend/test_shared_paper_minutes.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py` |
| `backend/gb_backend/brokers/groww/groww_paper_mapping.py` | — | existing; acceptance not independently audited | `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_paper_mapping.py`, `backend/test_groww_paper_mapping.py`, `builder/algo_builder.py`, `builder/src_py/98b_live_feed.py` | `backend/test_groww_paper_mapping.py` |
| `backend/gb_backend/brokers/groww/groww_quotes.py` | GB-11-08 | partial / audit | `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_quotes.py`, `backend/test_groww_market.py`, `backend/test_groww_readonly.py` | `backend/test_groww_market.py`, `backend/test_groww_readonly.py` |
| `backend/gb_backend/brokers/groww/groww_readonly.py` | GB-11-08, GB-11-09 | partial / audit | `backend/gb_backend/brokers/common/native_execution.py`, `backend/gb_backend/brokers/groww/groww_historical_research.py`, `backend/gb_backend/brokers/groww/groww_paper_candles.py`, `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/brokers/groww/groww_sdk_probe.py`, `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/web/pg_identity_api.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_readonly.py`, `backend/pg_runtime_ci.py`, `backend/test_groww_auth.py`, `backend/test_groww_readonly.py` | `backend/pg_runtime_ci.py`, `backend/test_groww_auth.py`, `backend/test_groww_readonly.py` |
| `backend/gb_backend/brokers/groww/groww_sdk_probe.py` | GB-11-10 | partial / audit | `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/brokers/groww/groww_paper_candles.py`, `backend/gb_backend/workspace/groww.py`, `backend/groww_sdk_probe.py`, `backend/test_groww_readonly.py`, `backend/test_groww_sdk_probe.py` | `backend/test_groww_readonly.py`, `backend/test_groww_sdk_probe.py` |
| `backend/gb_backend/brokers/groww/groww_session_cache.py` | GB-11-04 | partial / audit | `backend/gb_backend/database/pg_identity.py`, `backend/groww_session_cache.py`, `backend/test_groww_session_cache.py` | `backend/test_groww_session_cache.py` |
| `backend/gb_backend/brokers/groww/groww_stream.py` | GB-11-08 | partial / audit | `backend/gb_backend/brokers/groww/groww_callback.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/brokers/groww/groww_sdk_probe.py`, `backend/gb_backend/market_data/market_data_engine.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_stream.py`, `backend/test_groww_readonly.py`, `backend/test_observation_feed.py` | `backend/test_groww_readonly.py`, `backend/test_observation_feed.py` |
| `backend/gb_backend/brokers/kotak/__init__.py` | — | package marker | — | — |
| `backend/gb_backend/brokers/kotak/kotak_index_stream.py` | GB-11-07 | partial / audit | `backend/kotak_index_stream.py`, `backend/test_kotak_index_stream.py` | `backend/test_kotak_index_stream.py` |
| `backend/gb_backend/brokers/kotak/kotak_instruments.py` | GB-11-07 | partial / audit | `backend/kotak_instruments.py`, `backend/test_kotak_instruments.py` | `backend/test_kotak_instruments.py` |
| `backend/gb_backend/brokers/kotak/kotak_portfolio_report.py` | GB-11-09 | partial / audit | `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/brokers/kotak/kotak_readonly.py`, `backend/gb_backend/workspace/shared.py`, `backend/kotak_portfolio_report.py`, `backend/test_backend_package_layout.py`, `backend/test_kotak_portfolio_report.py` | `backend/test_backend_package_layout.py`, `backend/test_kotak_portfolio_report.py` |
| `backend/gb_backend/brokers/kotak/kotak_quotes.py` | — | existing; acceptance not independently audited | `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/gb_backend/workspace/shared.py`, `backend/kotak_quotes.py`, `backend/test_kotak_quotes.py` | `backend/test_kotak_quotes.py` |
| `backend/gb_backend/brokers/kotak/kotak_readonly.py` | GB-11-07, GB-11-09 | partial / audit | `backend/gb_backend/brokers/common/native_execution.py`, `backend/gb_backend/brokers/groww/groww_auth.py`, `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/brokers/groww/groww_instruments.py`, `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/brokers/groww/groww_readonly.py`, `backend/gb_backend/brokers/groww/groww_sdk_probe.py`, `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/gb_backend/brokers/kotak/kotak_instruments.py`, `backend/gb_backend/brokers/kotak/kotak_quotes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_backend/workspace/charts.py`, `backend/gb_backend/workspace/shared.py`, `backend/kotak_readonly.py`, `backend/pg_workspace_ci.py`, `backend/test_groww_auth.py`, `backend/test_groww_market.py`, `backend/test_groww_readonly.py`, `backend/test_kotak_index_stream.py`, `backend/test_kotak_instruments.py`, `backend/test_kotak_quotes.py`, `backend/test_kotak_readonly.py`, `backend/test_kotak_reconcile.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_native_execution.py` | `backend/pg_workspace_ci.py`, `backend/test_groww_auth.py`, `backend/test_groww_market.py`, `backend/test_groww_readonly.py`, `backend/test_kotak_index_stream.py`, `backend/test_kotak_instruments.py`, `backend/test_kotak_quotes.py`, `backend/test_kotak_readonly.py`, `backend/test_kotak_reconcile.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_native_execution.py` |
| `backend/gb_backend/brokers/kotak/kotak_reconcile.py` | GB-11-07 | partial / audit | `backend/gb_backend/brokers/kotak/kotak_readonly.py`, `backend/kotak_reconcile.py`, `backend/test_kotak_reconcile.py` | `backend/test_kotak_reconcile.py` |
| `backend/gb_backend/brokers/kotak/kotak_scrip_packets.py` | — | existing; acceptance not independently audited | `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/kotak_scrip_packets.py`, `backend/test_kotak_index_stream.py`, `backend/test_kotak_scrip_packets.py` | `backend/test_kotak_index_stream.py`, `backend/test_kotak_scrip_packets.py` |
| `backend/gb_backend/brokers/kotak/kotak_sessions.py` | GB-11-03, GB-11-04, GB-11-07 | partial / audit | `backend/gb_backend/database/pg_identity.py`, `backend/kotak_sessions.py`, `backend/test_kotak_sessions.py` | `backend/test_kotak_sessions.py` |
| `backend/gb_backend/brokers/upstox/__init__.py` | — | package marker | — | — |
| `backend/gb_backend/brokers/upstox/upstox.py` | GB-11-06 | partial / audit | `backend/downloader.py`, `backend/futures.py`, `backend/options.py`, `backend/probe_options.py`, `backend/upstox.py` | — |
| `backend/gb_backend/database/__init__.py` | — | package marker | `backend/central_archive_sync.py`, `backend/gb_backend/database/pg_market.py`, `backend/pg_derivative_ci.py`, `backend/pg_reference_ci.py`, `backend/test_derivative_archive.py`, `backend/test_reference_coverage.py` | `backend/pg_derivative_ci.py`, `backend/pg_reference_ci.py`, `backend/test_derivative_archive.py`, `backend/test_reference_coverage.py` |
| `backend/gb_backend/database/derivative_identity.py` | GB-01-04, GB-01-05, GB-05-01 | partial / audit | `backend/gb_backend/database/derivative_plans.py`, `backend/gb_backend/database/derivative_reader.py`, `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py` | `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py` |
| `backend/gb_backend/database/derivative_plans.py` | GB-01-04, GB-05-01, GB-05-04 | partial / audit | `backend/central_archive_sync.py`, `backend/gb_backend/database/derivative_reader.py`, `backend/gb_backend/database/derivative_store.py`, `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py` | `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py` |
| `backend/gb_backend/database/derivative_quality.py` | GB-05-03, GB-05-04, GB-05-07 | partial / audit | `backend/gb_backend/database/derivative_reader.py`, `backend/test_derivative_archive.py` | `backend/test_derivative_archive.py` |
| `backend/gb_backend/database/derivative_reader.py` | GB-01-04, GB-02-03, GB-03-16, GB-04-08, GB-05-01, GB-05-03, GB-05-04, GB-05-07, GB-06-04 | partial / audit | `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/workspace/groww.py`, `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py` | `backend/pg_derivative_ci.py`, `backend/test_derivative_archive.py` |
| `backend/gb_backend/database/derivative_store.py` | GB-01-04, GB-01-05, GB-05-01, GB-05-04 | partial / audit | `backend/central_archive_sync.py`, `backend/gb_backend/database/derivative_reader.py`, `backend/pg_derivative_ci.py` | `backend/pg_derivative_ci.py` |
| `backend/gb_backend/database/financial_facts.py` | GB-01-06, GB-01-07, GB-02-03 | partial / audit | `backend/central_archive_sync.py`, `backend/gb_backend/database/pg_market.py` | — |
| `backend/gb_backend/database/market_inspector.py` | GB-01-02, GB-12-05, GB-12-07, GB-16-02 | partial / audit | `backend/gb_backend/database/derivative_quality.py`, `backend/gb_backend/database/derivative_reader.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/pg_reference_ci.py`, `backend/test_derivative_archive.py`, `backend/test_reference_coverage.py` | `backend/pg_reference_ci.py`, `backend/test_derivative_archive.py`, `backend/test_reference_coverage.py` |
| `backend/gb_backend/database/pg_identity.py` | GB-01-01, GB-03-11, GB-07-08, GB-10-10, GB-12-02, GB-12-04, GB-12-05, GB-12-06, GB-12-07, GB-14-03, GB-14-04, GB-14-05, GB-14-06, GB-15-01, GB-15-03, GB-16-04, GB-16-05, GB-16-10, GB-16-11 | partial / audit | `backend/gb_backend/web/pg_identity_api.py`, `backend/legacy_history.py`, `backend/legacy_history_ci.py`, `backend/legacy_import.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py` | `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py` |
| `backend/gb_backend/database/pg_index_minutes.py` | GB-01-03 | partial / audit | `backend/central_archive_sync.py`, `backend/gb_backend/database/derivative_reader.py`, `backend/gb_backend/database/market_inspector.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/strategy/pg_paper_start.py`, `backend/pg_index_minutes.py`, `backend/pg_index_minutes_ci.py` | `backend/pg_index_minutes_ci.py` |
| `backend/gb_backend/database/pg_market.py` | GB-01-01, GB-01-02, GB-01-06, GB-01-07, GB-01-08, GB-02-01, GB-02-03, GB-02-11, GB-02-12, GB-03-18, GB-03-23, GB-03-27, GB-03-28 | partial / audit | `backend/central_archive_sync.py`, `backend/gb_backend/database/financial_facts.py`, `backend/gb_backend/database/market_inspector.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/reference_plans.py`, `backend/gb_backend/database/reference_store.py`, `backend/gb_history_batch.py`, `backend/pg_market.py`, `backend/pg_market_ci.py` | `backend/pg_market_ci.py` |
| `backend/gb_backend/database/pg_provision.py` | GB-01-11, GB-12-08 | partial / audit | `backend/central_archive_sync.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/reliability/guardian.py`, `backend/gb_backend/reliability/watchdog.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_backend/web/pg_identity_api.py`, `backend/gb_history_batch.py`, `backend/legacy_history.py`, `backend/legacy_import.py`, `backend/pg_provision.py`, `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/gb_backend/database/pg_runtime.py` | GB-01-11, GB-12-08 | partial / audit | `backend/central_archive_sync.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/database/pg_provision.py`, `backend/gb_backend/reliability/guardian.py`, `backend/gb_history_batch.py`, `backend/pg_runtime.py`, `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/gb_backend/database/reference_plans.py` | GB-01-01, GB-01-08 | partial / audit | `backend/central_archive_sync.py`, `backend/gb_backend/database/derivative_identity.py`, `backend/gb_backend/database/derivative_plans.py`, `backend/gb_backend/database/derivative_reader.py`, `backend/gb_backend/database/derivative_store.py`, `backend/gb_backend/database/market_inspector.py`, `backend/gb_backend/database/reference_store.py`, `backend/pg_derivative_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/test_derivative_archive.py`, `backend/test_reference_coverage.py` | `backend/pg_derivative_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/test_derivative_archive.py`, `backend/test_reference_coverage.py` |
| `backend/gb_backend/database/reference_store.py` | GB-01-01, GB-01-03, GB-01-06, GB-01-07, GB-01-08 | partial / audit | `backend/central_archive_sync.py`, `backend/pg_derivative_ci.py`, `backend/pg_reference_ci.py`, `backend/test_reference_coverage.py` | `backend/pg_derivative_ci.py`, `backend/pg_reference_ci.py`, `backend/test_reference_coverage.py` |
| `backend/gb_backend/execution/__init__.py` | — | package marker | `backend/test_basket_close_coordination.py`, `backend/test_confirmed_run_review.py`, `backend/test_paper_cost_wiring.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_initial_live_entry_review.py` | `backend/test_basket_close_coordination.py`, `backend/test_confirmed_run_review.py`, `backend/test_paper_cost_wiring.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_initial_live_entry_review.py` |
| `backend/gb_backend/execution/basket_close_coordination.py` | GB-08-07, GB-10-07 | partial / audit | `backend/gb_backend/execution/confirmed_run_review.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/pg_runtime_ci.py`, `backend/test_basket_close_coordination.py`, `builder/tests/test_confirmed_basket_review.py` | `backend/pg_runtime_ci.py`, `backend/test_basket_close_coordination.py`, `builder/tests/test_confirmed_basket_review.py` |
| `backend/gb_backend/execution/confirmed_run_review.py` | GB-10-07, GB-10-09 | partial / audit | `backend/gb_backend/execution/basket_close_coordination.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/workspace/charts.py`, `backend/pg_runtime_ci.py`, `backend/test_basket_close_coordination.py`, `backend/test_confirmed_run_review.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_confirmed_condition_review.py` | `backend/pg_runtime_ci.py`, `backend/test_basket_close_coordination.py`, `backend/test_confirmed_run_review.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_confirmed_condition_review.py` |
| `backend/gb_backend/execution/execution_safety.py` | GB-10-08, GB-10-11, GB-11-10, GB-15-02, GB-15-04, GB-15-05, GB-15-06, GB-16-08 | partial / audit | `backend/execution_safety.py`, `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/execution/priority_order_worker.py`, `backend/gb_backend/workspace/execution.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/gb_backend/workspace/trading.py`, `backend/pg_runtime_ci.py`, `backend/test_execution_safety.py`, `backend/test_priority_order_worker.py` | `backend/pg_runtime_ci.py`, `backend/test_execution_safety.py`, `backend/test_priority_order_worker.py` |
| `backend/gb_backend/execution/live_dispatch.py` | GB-10-06, GB-10-08, GB-10-11, GB-15-04, GB-15-05 | partial / audit | `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/web/pg_identity_api.py`, `backend/gb_backend/workspace/trading.py`, `backend/pg_runtime_ci.py`, `backend/test_live_reconciliation.py`, `backend/test_native_execution.py` | `backend/pg_runtime_ci.py`, `backend/test_live_reconciliation.py`, `backend/test_native_execution.py` |
| `backend/gb_backend/execution/live_reconciliation.py` | GB-10-06, GB-10-11, GB-15-05, GB-16-03, GB-16-07, GB-16-08 | partial / audit | `backend/gb_backend/web/pg_identity_api.py`, `backend/gb_backend/workspace/trading.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_live_reconciliation.py` | `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_live_reconciliation.py` |
| `backend/gb_backend/execution/order_intents.py` | GB-10-03, GB-10-06, GB-10-08, GB-16-08 | partial / audit | `backend/gb_backend/brokers/common/native_execution.py`, `backend/gb_backend/brokers/groww/groww_readonly.py`, `backend/gb_backend/execution/basket_close_coordination.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/execution/priority_order_worker.py`, `backend/gb_backend/execution/strategy_model_orders.py`, `backend/gb_backend/workspace/shared.py`, `backend/order_intents.py`, `backend/test_groww_readonly.py`, `backend/test_native_execution.py`, `backend/test_order_intents.py` | `backend/test_groww_readonly.py`, `backend/test_native_execution.py`, `backend/test_order_intents.py` |
| `backend/gb_backend/execution/order_latency.py` | — | existing; acceptance not independently audited | `backend/order_latency.py`, `backend/test_order_latency.py` | `backend/test_order_latency.py` |
| `backend/gb_backend/execution/pg_order_lifecycle.py` | GB-10-02, GB-10-05, GB-10-06, GB-10-09 | partial / audit | `backend/gb_backend/execution/basket_close_coordination.py`, `backend/gb_backend/execution/confirmed_run_review.py`, `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/strategy_model_orders.py`, `backend/gb_backend/strategy/pg_paper_checkpoints.py`, `backend/gb_backend/strategy/revision_review.py`, `backend/gb_backend/strategy/setup_scan.py`, `backend/gb_backend/workspace/charts.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/trading.py`, `backend/pg_order_lifecycle.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_run_basket_valuation.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_confirmed_condition_review.py`, `builder/tests/test_initial_live_entry_review.py` | `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_run_basket_valuation.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_confirmed_condition_review.py`, `builder/tests/test_initial_live_entry_review.py` |
| `backend/gb_backend/execution/priority_order_worker.py` | GB-10-06, GB-15-05 | partial / audit | `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/execution/strategy_model_orders.py`, `backend/pg_workspace_ci.py`, `backend/priority_order_worker.py`, `backend/test_priority_order_worker.py` | `backend/pg_workspace_ci.py`, `backend/test_priority_order_worker.py` |
| `backend/gb_backend/execution/strategy_model_orders.py` | GB-08-07, GB-10-02, GB-10-05, GB-10-07 | partial / audit | `backend/gb_backend/execution/basket_close_coordination.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/strategy/pg_paper_checkpoints.py`, `backend/pg_runtime_ci.py`, `backend/test_strategy_model_orders.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py` | `backend/pg_runtime_ci.py`, `backend/test_strategy_model_orders.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py` |
| `backend/gb_backend/execution/transaction_cost.py` | GB-09-03 | partial / audit | `backend/gb_backend/ai/market_workbench.py`, `backend/test_market_workbench.py`, `backend/test_paper_cost_wiring.py`, `backend/test_transaction_cost.py` | `backend/test_market_workbench.py`, `backend/test_paper_cost_wiring.py`, `backend/test_transaction_cost.py` |
| `backend/gb_backend/legacy/__init__.py` | — | package marker | — | — |
| `backend/gb_backend/legacy/async_tick_writer.py` | GB-01-09 | partial / audit | `backend/async_tick_writer.py`, `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/test_async_tick_writer.py`, `backend/test_kotak_index_stream.py` | `backend/test_async_tick_writer.py`, `backend/test_kotak_index_stream.py` |
| `backend/gb_backend/legacy/strategy_recovery.py` | GB-10-04, GB-16-06, GB-16-07 | partial / audit | `backend/strategy_recovery.py`, `backend/test_strategy_recovery.py` | `backend/test_strategy_recovery.py` |
| `backend/gb_backend/legacy/tick_journal.py` | GB-01-09 | partial / audit | `backend/gb_backend/legacy/async_tick_writer.py`, `backend/test_async_tick_writer.py`, `backend/test_kotak_index_stream.py`, `backend/test_tick_journal.py`, `backend/tick_journal.py` | `backend/test_async_tick_writer.py`, `backend/test_kotak_index_stream.py`, `backend/test_tick_journal.py` |
| `backend/gb_backend/market_data/__init__.py` | — | package marker | — | — |
| `backend/gb_backend/market_data/chart_sessions.py` | GB-01-03, GB-06-01, GB-06-09 | partial / audit | `backend/chart_sessions.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_chart_sessions.py` | `backend/test_chart_sessions.py` |
| `backend/gb_backend/market_data/dedicated_feed_worker.py` | GB-01-09, GB-06-11, GB-06-13 | partial / audit | `backend/dedicated_feed_worker.py`, `backend/gb_backend/market_data/feed_failover.py`, `backend/gb_backend/market_data/market_data_engine.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_groww_callback.py`, `backend/test_market_data_engine.py`, `backend/test_strategy_dispatch.py` | `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_groww_callback.py`, `backend/test_market_data_engine.py`, `backend/test_strategy_dispatch.py` |
| `backend/gb_backend/market_data/feed_failover.py` | GB-01-09 | partial / audit | `backend/feed_failover.py`, `backend/test_feed_failover.py` | `backend/test_feed_failover.py` |
| `backend/gb_backend/market_data/live_tick_cache.py` | GB-01-09, GB-06-11, GB-15-01, GB-16-03 | partial / audit | `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/gb_backend/market_data/dedicated_feed_worker.py`, `backend/live_tick_cache.py`, `backend/test_kotak_index_stream.py`, `backend/test_live_tick_cache.py` | `backend/test_kotak_index_stream.py`, `backend/test_live_tick_cache.py` |
| `backend/gb_backend/market_data/market_data_engine.py` | GB-06-01, GB-06-09, GB-06-11, GB-06-13, GB-13-05, GB-15-01 | partial / audit | `backend/gb_backend/market_data/chart_sessions.py`, `backend/market_data_engine.py`, `backend/test_groww_callback.py`, `backend/test_market_data_engine.py` | `backend/test_groww_callback.py`, `backend/test_market_data_engine.py` |
| `backend/gb_backend/market_data/observation_candles.py` | GB-06-01, GB-06-09 | partial / audit | `backend/gb_backend/market_data/market_data_engine.py`, `backend/observation_candles.py`, `backend/pg_workspace_ci.py`, `backend/test_market_data_engine.py`, `backend/test_observation_feed.py` | `backend/pg_workspace_ci.py`, `backend/test_market_data_engine.py`, `backend/test_observation_feed.py` |
| `backend/gb_backend/market_data/observation_gaps.py` | GB-01-03, GB-01-10, GB-06-09 | partial / audit | `backend/gb_backend/market_data/market_data_engine.py`, `backend/observation_gaps.py`, `backend/test_observation_gaps.py` | `backend/test_observation_gaps.py` |
| `backend/gb_backend/market_data/paper_feed_probe.py` | — | existing; acceptance not independently audited | `backend/gb_backend/workspace/shared.py`, `backend/paper_feed_probe.py`, `backend/test_paper_feed_probe.py` | `backend/test_paper_feed_probe.py` |
| `backend/gb_backend/reliability/__init__.py` | — | package marker | — | — |
| `backend/gb_backend/reliability/guardian.py` | GB-01-10, GB-12-07, GB-14-03, GB-14-05, GB-15-03, GB-15-06, GB-16-01, GB-16-02, GB-16-03, GB-16-04, GB-16-05, GB-16-06, GB-16-07, GB-16-08, GB-16-09, GB-16-10, GB-16-11, GB-16-12, GB-16-13 | partial / audit | `backend/pg_workspace_ci.py`, `backend/test_guardian_stress.py` | `backend/pg_workspace_ci.py`, `backend/test_guardian_stress.py` |
| `backend/gb_backend/reliability/heartbeat.py` | GB-12-07, GB-16-01, GB-16-02, GB-16-03, GB-16-04, GB-16-05, GB-16-12 | partial / audit | `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/reliability/guardian.py`, `backend/gb_backend/reliability/watchdog.py`, `backend/test_guardian_stress.py` | `backend/test_guardian_stress.py` |
| `backend/gb_backend/reliability/stress.py` | GB-10-08, GB-15-01, GB-15-02, GB-15-03, GB-15-04, GB-15-05, GB-15-06, GB-16-08, GB-16-13 | partial / audit | `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/web/pg_identity_api.py`, `backend/test_guardian_stress.py` | `backend/test_guardian_stress.py` |
| `backend/gb_backend/reliability/watchdog.py` | GB-12-07, GB-16-01, GB-16-02, GB-16-03, GB-16-06, GB-16-07, GB-16-09, GB-16-12, GB-16-13 | partial / audit | `backend/test_guardian_stress.py` | `backend/test_guardian_stress.py` |
| `backend/gb_backend/security/__init__.py` | — | package marker | — | — |
| `backend/gb_backend/security/broker_vault.py` | GB-11-01, GB-11-03 | partial / audit | `backend/broker_vault.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/workspace/accounts.py`, `backend/gb_backend/workspace/shared.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py` | `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py` |
| `backend/gb_backend/security/credential_vault.py` | GB-11-03, GB-12-08 | partial / audit | `backend/central_archive_sync.py`, `backend/credential_vault.py`, `backend/gb_backend/brokers/groww/groww_session_cache.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/database/pg_provision.py`, `backend/gb_backend/reliability/guardian.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_history_batch.py`, `backend/pg_runtime_ci.py`, `backend/test_credential_vault.py` | `backend/pg_runtime_ci.py`, `backend/test_credential_vault.py` |
| `backend/gb_backend/security/desk_auth.py` | GB-12-08 | partial / audit | `backend/desk_auth.py`, `backend/gb_backend/brokers/kotak/kotak_sessions.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/strategy/pg_paper_checkpoints.py`, `backend/gb_backend/strategy/pg_paper_start.py`, `backend/gb_backend/strategy/pg_strategy_library.py`, `backend/gb_backend/strategy/revision_review.py`, `backend/gb_backend/web/desk_identity_api.py`, `backend/gb_backend/workspace/run_diagnostics.py`, `backend/gb_backend/workspace/shared.py`, `backend/legacy_history.py`, `backend/legacy_history_ci.py`, `backend/legacy_import.py`, `backend/legacy_import_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/private_builder.py`, `backend/test_desk_auth.py`, `backend/test_groww_readonly.py`, `backend/test_kotak_sessions.py`, `backend/test_live_reconciliation.py`, `backend/test_pg_paper_checkpoint_chart.py`, `backend/test_private_builder.py` | `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_desk_auth.py`, `backend/test_groww_readonly.py`, `backend/test_kotak_sessions.py`, `backend/test_live_reconciliation.py`, `backend/test_pg_paper_checkpoint_chart.py`, `backend/test_private_builder.py` |
| `backend/gb_backend/strategy/__init__.py` | — | package marker | — | — |
| `backend/gb_backend/strategy/pg_paper_checkpoints.py` | GB-10-04, GB-16-07 | partial / audit | `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/web/pg_identity_api.py`, `backend/gb_backend/workspace/charts.py`, `backend/gb_backend/workspace/run_diagnostics.py`, `backend/gb_backend/workspace/trading.py`, `backend/pg_paper_checkpoints.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_pg_paper_checkpoint_chart.py`, `backend/test_strategy_model_orders.py` | `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_pg_paper_checkpoint_chart.py`, `backend/test_strategy_model_orders.py` |
| `backend/gb_backend/strategy/pg_paper_start.py` | GB-10-03 | partial / audit | `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/web/pg_identity_api.py`, `backend/gb_backend/workspace/trading.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_paper_start.py`, `backend/pg_workspace_ci.py`, `backend/test_backend_package_layout.py` | `backend/pg_index_minutes_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_backend_package_layout.py` |
| `backend/gb_backend/strategy/pg_strategy_library.py` | GB-02-11, GB-08-01, GB-10-03 | partial / audit | `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/strategy/pg_paper_checkpoints.py`, `backend/gb_backend/strategy/pg_paper_start.py`, `backend/gb_backend/strategy/revision_review.py`, `backend/gb_backend/workspace/trading.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py` | `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py` |
| `backend/gb_backend/strategy/revision_review.py` | — | existing; acceptance not independently audited | `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_market.py` | — |
| `backend/gb_backend/strategy/setup_evidence.py` | GB-02-11, GB-02-12 | partial / audit | `backend/gb_backend/strategy/setup_scan.py`, `backend/test_setup_evidence.py` | `backend/test_setup_evidence.py` |
| `backend/gb_backend/strategy/setup_scan.py` | GB-02-11, GB-02-12 | partial / audit | `backend/gb_backend/database/pg_market.py`, `backend/pg_index_minutes_ci.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `backend/test_setup_sources.py` | `backend/pg_index_minutes_ci.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `backend/test_setup_sources.py` |
| `backend/gb_backend/strategy/setup_sources.py` | GB-02-11, GB-09-01 | partial / audit | `backend/gb_backend/strategy/setup_scan.py`, `backend/test_setup_sources.py` | `backend/test_setup_sources.py` |
| `backend/gb_backend/strategy/strategy_dispatch.py` | GB-10-02 | partial / audit | `backend/gb_backend/market_data/dedicated_feed_worker.py`, `backend/strategy_dispatch.py`, `backend/test_strategy_dispatch.py` | `backend/test_strategy_dispatch.py` |
| `backend/gb_backend/web/__init__.py` | — | package marker | — | — |
| `backend/gb_backend/web/desk/__init__.py` | — | package marker | `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/lab_dock.py`, `backend/gb_backend/web/desk/markup.py`, `backend/gb_backend/web/desk/research.py`, `backend/lab_artifacts_browser.py` | `backend/lab_artifacts_browser.py` |
| `backend/gb_backend/web/desk/client.py` | GB-03-20, GB-03-29, GB-06-13, GB-12-04, GB-13-01, GB-13-02, GB-13-03, GB-13-04, GB-13-05, GB-14-03, GB-14-04, GB-14-06, GB-15-03, GB-16-10, GB-16-11 | partial / audit | `backend/gb_backend/web/desk/routes.py` | — |
| `backend/gb_backend/web/desk/derivative_archive_view.py` | — | existing; acceptance not independently audited | `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/markup.py`, `backend/gb_backend/web/desk/styles.py` | — |
| `backend/gb_backend/web/desk/lab_artifacts.py` | GB-03-18, GB-03-20, GB-03-22, GB-03-23, GB-03-24, GB-03-25, GB-03-26, GB-03-28 | partial / audit | `backend/gb_backend/web/desk/lab_dock.py` | — |
| `backend/gb_backend/web/desk/lab_dock.py` | GB-03-16, GB-03-17, GB-03-18, GB-03-19, GB-03-20, GB-03-21, GB-03-22, GB-03-26, GB-03-27, GB-03-28, GB-03-29, GB-03-30, GB-07-03 | partial / audit | `backend/gb_backend/web/desk/research.py`, `backend/lab_artifacts_browser.py` | `backend/lab_artifacts_browser.py` |
| `backend/gb_backend/web/desk/lab_engine_views.py` | GB-03-19 | partial / audit | `backend/gb_backend/web/desk/lab_dock.py` | — |
| `backend/gb_backend/web/desk/lab_market_workbench.py` | GB-03-16, GB-03-19, GB-03-21, GB-03-25, GB-04-08, GB-05-07, GB-05-09 | partial / audit | `backend/gb_backend/web/desk/lab_dock.py` | — |
| `backend/gb_backend/web/desk/lab_tools.py` | GB-03-16, GB-03-19, GB-03-21, GB-03-29, GB-03-30, GB-04-05, GB-04-08, GB-05-03 | partial / audit | `backend/gb_backend/web/desk/lab_dock.py` | — |
| `backend/gb_backend/web/desk/market_inspector_view.py` | GB-12-05 | partial / audit | `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/markup.py`, `backend/gb_backend/web/desk/styles.py` | — |
| `backend/gb_backend/web/desk/markup.py` | — | existing; acceptance not independently audited | `backend/gb_backend/web/desk/routes.py` | — |
| `backend/gb_backend/web/desk/portfolio_book_view.py` | GB-03-17 | partial / audit | `backend/gb_backend/web/desk/lab_dock.py` | — |
| `backend/gb_backend/web/desk/quick_nav.py` | GB-13-01, GB-13-05 | partial / audit | `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/markup.py`, `backend/gb_backend/web/desk/styles.py` | — |
| `backend/gb_backend/web/desk/research.py` | GB-02-08, GB-02-12, GB-02-13 | partial / audit | `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/markup.py`, `backend/gb_backend/web/desk/styles.py` | — |
| `backend/gb_backend/web/desk/routes.py` | GB-13-01, GB-13-02 | partial / audit | `backend/gb_backend/web/desk_identity_api.py`, `backend/pg_admin_panel.py` | — |
| `backend/gb_backend/web/desk/setup_scan_view.py` | GB-02-11, GB-02-12, GB-02-13 | partial / audit | `backend/gb_backend/web/desk/research.py` | — |
| `backend/gb_backend/web/desk/styles.py` | GB-03-20, GB-03-29, GB-13-03, GB-13-04 | partial / audit | `backend/gb_backend/web/desk/routes.py` | — |
| `backend/gb_backend/web/desk_chart_view.py` | GB-03-26, GB-04-05, GB-05-09, GB-06-01, GB-06-02, GB-06-03, GB-06-04, GB-06-05, GB-06-06, GB-06-07, GB-06-08, GB-06-10, GB-06-12, GB-06-13, GB-09-07, GB-10-10 | partial / audit | `backend/desk_chart_view.py`, `backend/gb_backend/web/desk/routes.py` | — |
| `backend/gb_backend/web/desk_gb_ai.py` | GB-03-11, GB-03-27, GB-05-09, GB-06-07, GB-07-01, GB-07-03, GB-07-05, GB-07-06, GB-07-07, GB-07-08, GB-07-09, GB-12-06 | partial / audit | `backend/desk_gb_ai.py`, `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/markup.py`, `backend/gb_backend/web/desk/routes.py` | — |
| `backend/gb_backend/web/desk_identity_api.py` | GB-03-11, GB-12-02, GB-12-04, GB-14-06 | partial / audit | `backend/desk_identity_api.py`, `backend/gb_backend/web/pg_identity_api.py`, `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_desk_auth.py` | `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py`, `backend/test_desk_auth.py` |
| `backend/gb_backend/web/desk_instrument_view.py` | GB-02-01, GB-02-03, GB-02-08, GB-05-01, GB-05-09, GB-07-03, GB-13-04 | partial / audit | `backend/desk_instrument_view.py`, `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/markup.py`, `backend/gb_backend/web/desk/routes.py` | — |
| `backend/gb_backend/web/pg_identity_api.py` | — | existing; acceptance not independently audited | `backend/pg_identity_api.py` | — |
| `backend/gb_backend/workspace/__init__.py` | — | package marker | `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/workspace/accounts.py`, `backend/gb_backend/workspace/charts.py`, `backend/gb_backend/workspace/execution.py`, `backend/gb_backend/workspace/facade.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/kotak.py`, `backend/gb_backend/workspace/portfolio.py`, `backend/gb_backend/workspace/trading.py`, `backend/test_backend_package_layout.py` | `backend/test_backend_package_layout.py` |
| `backend/gb_backend/workspace/accounts.py` | GB-11-01, GB-11-02, GB-11-05, GB-11-06, GB-11-09 | partial / audit | `backend/gb_backend/workspace/facade.py` | — |
| `backend/gb_backend/workspace/charts.py` | GB-06-02, GB-06-06, GB-06-08, GB-06-12, GB-10-10 | partial / audit | `backend/gb_backend/workspace/facade.py`, `backend/pg_runtime_ci.py`, `backend/test_run_basket_valuation.py` | `backend/pg_runtime_ci.py`, `backend/test_run_basket_valuation.py` |
| `backend/gb_backend/workspace/execution.py` | GB-15-04 | partial / audit | `backend/gb_backend/workspace/facade.py` | — |
| `backend/gb_backend/workspace/facade.py` | — | existing; acceptance not independently audited | `backend/pg_workspace.py` | — |
| `backend/gb_backend/workspace/groww.py` | GB-01-09 | partial / audit | `backend/gb_backend/workspace/facade.py`, `backend/pg_runtime_ci.py`, `backend/test_groww_readonly.py` | `backend/pg_runtime_ci.py`, `backend/test_groww_readonly.py` |
| `backend/gb_backend/workspace/kotak.py` | — | existing; acceptance not independently audited | `backend/gb_backend/workspace/facade.py` | — |
| `backend/gb_backend/workspace/portfolio.py` | GB-11-09 | partial / audit | `backend/gb_backend/workspace/facade.py` | — |
| `backend/gb_backend/workspace/run_diagnostics.py` | GB-10-09 | partial / audit | `backend/gb_backend/workspace/facade.py` | — |
| `backend/gb_backend/workspace/shared.py` | — | existing; acceptance not independently audited | `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/workspace/accounts.py`, `backend/gb_backend/workspace/charts.py`, `backend/gb_backend/workspace/execution.py`, `backend/gb_backend/workspace/facade.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/kotak.py`, `backend/gb_backend/workspace/portfolio.py`, `backend/gb_backend/workspace/run_diagnostics.py`, `backend/gb_backend/workspace/trading.py`, `backend/test_backend_package_layout.py` | `backend/test_backend_package_layout.py` |
| `backend/gb_backend/workspace/trading.py` | GB-06-06, GB-10-03, GB-10-04, GB-10-09, GB-10-10, GB-11-02, GB-14-03, GB-15-02 | partial / audit | `backend/gb_backend/workspace/facade.py`, `backend/pg_workspace_ci.py` | `backend/pg_workspace_ci.py` |
| `backend/gb_history_batch.py` | — | existing; acceptance not independently audited | `backend/pg_market_ci.py`, `backend/test_gb_history_batch.py` | `backend/pg_market_ci.py`, `backend/test_gb_history_batch.py` |
| `backend/groww_auth.py` | GB-11-03, GB-11-04, GB-11-08 | compatibility alias → backend/gb_backend/brokers/groww/groww_auth.py; retain one owner | `backend/gb_backend/brokers/groww/groww_readonly.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_groww_auth.py` | `backend/test_groww_auth.py` |
| `backend/groww_builder_feed.py` | — | compatibility alias → backend/gb_backend/brokers/groww/groww_builder_feed.py; retain one owner | `backend/gb_backend/workspace/shared.py`, `backend/test_groww_builder_feed.py`, `backend/test_shared_paper_minutes.py`, `builder/algo_builder.py`, `builder/src_py/98b_live_feed.py`, `builder/tests/test_groww_paper_runtime.py` | `backend/test_groww_builder_feed.py`, `backend/test_shared_paper_minutes.py`, `builder/tests/test_groww_paper_runtime.py` |
| `backend/groww_callback.py` | — | compatibility alias → backend/gb_backend/brokers/groww/groww_callback.py; retain one owner | `backend/gb_backend/market_data/market_data_engine.py`, `backend/test_chart_reconnect.py`, `backend/test_groww_callback.py` | `backend/test_chart_reconnect.py`, `backend/test_groww_callback.py` |
| `backend/groww_chart_transport.py` | — | compatibility alias → backend/gb_backend/brokers/groww/groww_chart_transport.py; retain one owner | `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_chart_reconnect.py`, `backend/test_groww_chart_transport.py` | `backend/test_chart_reconnect.py`, `backend/test_groww_chart_transport.py` |
| `backend/groww_instruments.py` | GB-11-08 | compatibility alias → backend/gb_backend/brokers/groww/groww_instruments.py; retain one owner | `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_groww_market.py`, `builder/algo_builder.py`, `builder/src_py/98b_live_feed.py` | `backend/test_groww_market.py` |
| `backend/groww_market_window.py` | — | compatibility alias → backend/gb_backend/brokers/groww/groww_market_window.py; retain one owner | `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_groww_market_window.py` | `backend/test_groww_market_window.py` |
| `backend/groww_paper_candles.py` | — | compatibility alias → backend/gb_backend/brokers/groww/groww_paper_candles.py; retain one owner | `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/execution/basket_close_coordination.py`, `backend/gb_backend/execution/confirmed_run_review.py`, `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/execution/strategy_model_orders.py`, `backend/gb_backend/strategy/pg_paper_start.py`, `backend/gb_backend/workspace/charts.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_basket_close_coordination.py`, `backend/test_confirmed_run_review.py`, `backend/test_groww_builder_feed.py`, `backend/test_groww_paper_candles.py`, `backend/test_run_basket_valuation.py`, `backend/test_shared_paper_minutes.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py` | `backend/pg_index_minutes_ci.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_basket_close_coordination.py`, `backend/test_confirmed_run_review.py`, `backend/test_groww_builder_feed.py`, `backend/test_groww_paper_candles.py`, `backend/test_run_basket_valuation.py`, `backend/test_shared_paper_minutes.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py` |
| `backend/groww_paper_mapping.py` | — | compatibility alias → backend/gb_backend/brokers/groww/groww_paper_mapping.py; retain one owner | `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_groww_paper_mapping.py`, `builder/algo_builder.py`, `builder/src_py/98b_live_feed.py` | `backend/test_groww_paper_mapping.py` |
| `backend/groww_quotes.py` | GB-11-08 | compatibility alias → backend/gb_backend/brokers/groww/groww_quotes.py; retain one owner | `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_groww_market.py`, `backend/test_groww_readonly.py` | `backend/test_groww_market.py`, `backend/test_groww_readonly.py` |
| `backend/groww_readonly.py` | GB-11-08, GB-11-09 | compatibility alias → backend/gb_backend/brokers/groww/groww_readonly.py; retain one owner | `backend/gb_backend/brokers/common/native_execution.py`, `backend/gb_backend/brokers/groww/groww_paper_candles.py`, `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/brokers/groww/groww_sdk_probe.py`, `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/web/pg_identity_api.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/pg_runtime_ci.py`, `backend/test_groww_auth.py`, `backend/test_groww_readonly.py` | `backend/pg_runtime_ci.py`, `backend/test_groww_auth.py`, `backend/test_groww_readonly.py` |
| `backend/groww_sdk_probe.py` | GB-11-10 | compatibility alias → backend/gb_backend/brokers/groww/groww_sdk_probe.py; retain one owner | `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/brokers/groww/groww_paper_candles.py`, `backend/gb_backend/workspace/groww.py`, `backend/test_groww_readonly.py`, `backend/test_groww_sdk_probe.py` | `backend/test_groww_readonly.py`, `backend/test_groww_sdk_probe.py` |
| `backend/groww_session_cache.py` | GB-11-04 | compatibility alias → backend/gb_backend/brokers/groww/groww_session_cache.py; retain one owner | `backend/gb_backend/database/pg_identity.py`, `backend/test_groww_session_cache.py` | `backend/test_groww_session_cache.py` |
| `backend/groww_stream.py` | GB-11-08 | compatibility alias → backend/gb_backend/brokers/groww/groww_stream.py; retain one owner | `backend/gb_backend/brokers/groww/groww_callback.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/brokers/groww/groww_sdk_probe.py`, `backend/gb_backend/market_data/market_data_engine.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_groww_readonly.py`, `backend/test_observation_feed.py` | `backend/test_groww_readonly.py`, `backend/test_observation_feed.py` |
| `backend/instrument_research.py` | GB-02-03 | compatibility alias → backend/gb_backend/ai/instrument_research.py; retain one owner | `backend/gb_backend/ai/gb_ai_journal.py`, `backend/gb_backend/ai/gb_ai_quant.py`, `backend/gb_backend/ai/gb_ai_validation.py`, `backend/gb_backend/ai/gb_ai_walkforward.py`, `backend/gb_backend/database/pg_market.py`, `backend/test_instrument_research.py` | `backend/test_instrument_research.py` |
| `backend/kotak_index_stream.py` | GB-11-07 | compatibility alias → backend/gb_backend/brokers/kotak/kotak_index_stream.py; retain one owner | `backend/test_kotak_index_stream.py` | `backend/test_kotak_index_stream.py` |
| `backend/kotak_instruments.py` | GB-11-07 | compatibility alias → backend/gb_backend/brokers/kotak/kotak_instruments.py; retain one owner | `backend/test_kotak_instruments.py` | `backend/test_kotak_instruments.py` |
| `backend/kotak_portfolio_report.py` | GB-11-09 | compatibility alias → backend/gb_backend/brokers/kotak/kotak_portfolio_report.py; retain one owner | `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/brokers/kotak/kotak_readonly.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_backend_package_layout.py`, `backend/test_kotak_portfolio_report.py` | `backend/test_backend_package_layout.py`, `backend/test_kotak_portfolio_report.py` |
| `backend/kotak_quotes.py` | — | compatibility alias → backend/gb_backend/brokers/kotak/kotak_quotes.py; retain one owner | `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_kotak_quotes.py` | `backend/test_kotak_quotes.py` |
| `backend/kotak_readonly.py` | GB-11-07, GB-11-09 | compatibility alias → backend/gb_backend/brokers/kotak/kotak_readonly.py; retain one owner | `backend/gb_backend/brokers/common/native_execution.py`, `backend/gb_backend/brokers/groww/groww_auth.py`, `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/brokers/groww/groww_instruments.py`, `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/brokers/groww/groww_readonly.py`, `backend/gb_backend/brokers/groww/groww_sdk_probe.py`, `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/gb_backend/brokers/kotak/kotak_instruments.py`, `backend/gb_backend/brokers/kotak/kotak_quotes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_backend/workspace/charts.py`, `backend/gb_backend/workspace/shared.py`, `backend/pg_workspace_ci.py`, `backend/test_groww_auth.py`, `backend/test_groww_market.py`, `backend/test_groww_readonly.py`, `backend/test_kotak_index_stream.py`, `backend/test_kotak_instruments.py`, `backend/test_kotak_quotes.py`, `backend/test_kotak_readonly.py`, `backend/test_kotak_reconcile.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_native_execution.py` | `backend/pg_workspace_ci.py`, `backend/test_groww_auth.py`, `backend/test_groww_market.py`, `backend/test_groww_readonly.py`, `backend/test_kotak_index_stream.py`, `backend/test_kotak_instruments.py`, `backend/test_kotak_quotes.py`, `backend/test_kotak_readonly.py`, `backend/test_kotak_reconcile.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_native_execution.py` |
| `backend/kotak_reconcile.py` | GB-11-07 | compatibility alias → backend/gb_backend/brokers/kotak/kotak_reconcile.py; retain one owner | `backend/gb_backend/brokers/kotak/kotak_readonly.py`, `backend/test_kotak_reconcile.py` | `backend/test_kotak_reconcile.py` |
| `backend/kotak_scrip_packets.py` | — | compatibility alias → backend/gb_backend/brokers/kotak/kotak_scrip_packets.py; retain one owner | `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/test_kotak_index_stream.py`, `backend/test_kotak_scrip_packets.py` | `backend/test_kotak_index_stream.py`, `backend/test_kotak_scrip_packets.py` |
| `backend/kotak_sessions.py` | GB-11-03, GB-11-04, GB-11-07 | compatibility alias → backend/gb_backend/brokers/kotak/kotak_sessions.py; retain one owner | `backend/gb_backend/database/pg_identity.py`, `backend/test_kotak_sessions.py` | `backend/test_kotak_sessions.py` |
| `backend/lab_artifacts_browser.py` | GB-02-08, GB-03-16, GB-03-17, GB-03-18, GB-03-19, GB-03-20, GB-03-21, GB-03-22, GB-03-23, GB-03-24, GB-03-25, GB-03-26, GB-03-27, GB-03-28, GB-03-29, GB-03-30, GB-06-02, GB-06-07, GB-06-08, GB-06-12, GB-07-03, GB-07-04 | test / evidence; not implementation | `backend/lab_market_workbench_browser.py` | `backend/lab_market_workbench_browser.py` |
| `backend/lab_market_workbench_browser.py` | GB-02-03, GB-02-08, GB-03-16, GB-03-17, GB-03-18, GB-03-19, GB-03-20, GB-03-21, GB-03-22, GB-03-23, GB-03-24, GB-03-25, GB-03-26, GB-03-27, GB-03-28, GB-03-29, GB-03-30, GB-04-05, GB-04-08, GB-05-03, GB-05-04, GB-05-07, GB-05-09, GB-06-02, GB-06-03, GB-06-07, GB-06-08, GB-06-12, GB-07-03, GB-07-04, GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07, GB-08-08, GB-09-01, GB-09-02, GB-09-03, GB-10-07 | test / evidence; not implementation | — | — |
| `backend/legacy_history.py` | — | existing; acceptance not independently audited | `backend/legacy_history_ci.py`, `backend/migration_preflight.py` | `backend/legacy_history_ci.py` |
| `backend/legacy_history_ci.py` | GB-01-01, GB-03-11, GB-07-08, GB-10-10, GB-12-02, GB-12-04, GB-12-05, GB-12-06, GB-12-07, GB-12-08, GB-14-03, GB-14-04, GB-14-05, GB-14-06, GB-15-01, GB-15-03, GB-16-04, GB-16-05, GB-16-10, GB-16-11 | test / evidence; not implementation | `backend/legacy_import_ci.py` | `backend/legacy_import_ci.py` |
| `backend/legacy_import.py` | GB-01-11 | partial / audit | `backend/legacy_history.py`, `backend/legacy_import_ci.py`, `backend/migration_preflight.py` | `backend/legacy_import_ci.py` |
| `backend/legacy_import_ci.py` | GB-01-01, GB-01-11, GB-03-11, GB-07-08, GB-10-10, GB-12-02, GB-12-04, GB-12-05, GB-12-06, GB-12-07, GB-12-08, GB-14-03, GB-14-04, GB-14-05, GB-14-06, GB-15-01, GB-15-03, GB-16-04, GB-16-05, GB-16-10, GB-16-11 | test / evidence; not implementation | `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/live_tick_cache.py` | GB-01-09, GB-06-11, GB-15-01, GB-16-03 | compatibility alias → backend/gb_backend/market_data/live_tick_cache.py; retain one owner | `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/gb_backend/market_data/dedicated_feed_worker.py`, `backend/test_kotak_index_stream.py`, `backend/test_live_tick_cache.py` | `backend/test_kotak_index_stream.py`, `backend/test_live_tick_cache.py` |
| `backend/local_start.py` | GB-10-04, GB-13-05, GB-16-01, GB-16-02, GB-16-06, GB-16-12 | partial / audit | `backend/test_local_start.py` | `backend/test_local_start.py` |
| `backend/market_data_engine.py` | GB-06-01, GB-06-09, GB-06-11, GB-06-13, GB-13-05, GB-15-01 | compatibility alias → backend/gb_backend/market_data/market_data_engine.py; retain one owner | `backend/gb_backend/market_data/chart_sessions.py`, `backend/test_groww_callback.py`, `backend/test_market_data_engine.py` | `backend/test_groww_callback.py`, `backend/test_market_data_engine.py` |
| `backend/market_sync.py` | — | existing; acceptance not independently audited | `backend/test_market_sync.py` | `backend/test_market_sync.py` |
| `backend/migration_preflight.py` | GB-01-11, GB-12-08 | partial / audit | `backend/test_migration_preflight.py` | `backend/test_migration_preflight.py` |
| `backend/normalize_data.py` | GB-01-06, GB-01-07 | partial / audit | `backend/gb_backend/database/financial_facts.py`, `backend/pg_market_ci.py`, `backend/test_normalize_data.py` | `backend/pg_market_ci.py`, `backend/test_normalize_data.py` |
| `backend/observation_candles.py` | GB-06-01, GB-06-09 | compatibility alias → backend/gb_backend/market_data/observation_candles.py; retain one owner | `backend/gb_backend/market_data/market_data_engine.py`, `backend/test_market_data_engine.py`, `backend/test_observation_feed.py` | `backend/test_market_data_engine.py`, `backend/test_observation_feed.py` |
| `backend/observation_gaps.py` | GB-01-03, GB-01-10, GB-06-09 | compatibility alias → backend/gb_backend/market_data/observation_gaps.py; retain one owner | `backend/gb_backend/market_data/market_data_engine.py`, `backend/test_observation_gaps.py` | `backend/test_observation_gaps.py` |
| `backend/options.py` | — | existing; acceptance not independently audited | — | — |
| `backend/order_intents.py` | GB-10-03, GB-10-06, GB-10-08, GB-16-08 | compatibility alias → backend/gb_backend/execution/order_intents.py; retain one owner | `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/execution/priority_order_worker.py`, `backend/gb_backend/workspace/shared.py`, `backend/test_order_intents.py` | `backend/test_order_intents.py` |
| `backend/order_latency.py` | — | compatibility alias → backend/gb_backend/execution/order_latency.py; retain one owner | `backend/test_order_latency.py` | `backend/test_order_latency.py` |
| `backend/paper_feed_probe.py` | — | compatibility alias → backend/gb_backend/market_data/paper_feed_probe.py; retain one owner | `backend/gb_backend/workspace/shared.py`, `backend/test_paper_feed_probe.py` | `backend/test_paper_feed_probe.py` |
| `backend/payoff_browser.py` | GB-06-05, GB-06-06, GB-06-10, GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07, GB-08-08, GB-09-07 | test / evidence; not implementation | — | — |
| `backend/pg_admin_panel.py` | GB-12-04, GB-12-07, GB-13-01, GB-13-02, GB-16-10 | compatibility alias → backend/gb_backend/web/desk/routes.py; retain one owner | `backend/gb_backend/web/desk_identity_api.py` | — |
| `backend/pg_derivative_ci.py` | GB-01-01, GB-01-03, GB-01-04, GB-01-05, GB-01-06, GB-01-07, GB-01-08, GB-02-03, GB-03-11, GB-03-16, GB-04-05, GB-04-08, GB-05-01, GB-05-03, GB-05-04, GB-05-07, GB-05-09, GB-06-03, GB-06-04, GB-07-08, GB-10-10, GB-12-02, GB-12-04, GB-12-05, GB-12-06, GB-12-07, GB-14-03, GB-14-04, GB-14-05, GB-14-06, GB-15-01, GB-15-03, GB-16-04, GB-16-05, GB-16-10, GB-16-11 | test / evidence; not implementation | `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/pg_identity.py` | GB-01-01, GB-03-11, GB-07-08, GB-10-10, GB-12-02, GB-12-04, GB-12-05, GB-12-06, GB-12-07, GB-14-03, GB-14-04, GB-14-05, GB-14-06, GB-15-01, GB-15-03, GB-16-04, GB-16-05, GB-16-10, GB-16-11 | compatibility alias → backend/gb_backend/database/pg_identity.py; retain one owner | `backend/gb_backend/web/pg_identity_api.py`, `backend/legacy_history.py`, `backend/legacy_history_ci.py`, `backend/legacy_import.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py` | `backend/legacy_history_ci.py`, `backend/legacy_import_ci.py`, `backend/pg_derivative_ci.py`, `backend/pg_identity_ci.py`, `backend/pg_market_ci.py`, `backend/pg_reference_ci.py`, `backend/pg_workspace_browser.py`, `backend/pg_workspace_ci.py` |
| `backend/pg_identity_api.py` | — | compatibility alias → backend/gb_backend/web/pg_identity_api.py; retain one owner | — | — |
| `backend/pg_identity_ci.py` | GB-01-01, GB-03-11, GB-07-08, GB-10-10, GB-12-02, GB-12-04, GB-12-05, GB-12-06, GB-12-07, GB-12-08, GB-14-03, GB-14-04, GB-14-05, GB-14-06, GB-15-01, GB-15-03, GB-16-04, GB-16-05, GB-16-10, GB-16-11 | test / evidence; not implementation | `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/pg_index_minutes.py` | GB-01-03 | compatibility alias → backend/gb_backend/database/pg_index_minutes.py; retain one owner | `backend/gb_backend/strategy/pg_paper_start.py`, `backend/pg_index_minutes_ci.py` | `backend/pg_index_minutes_ci.py` |
| `backend/pg_index_minutes_ci.py` | GB-01-03, GB-02-11, GB-02-12, GB-06-05, GB-06-09, GB-10-03, GB-12-08 | test / evidence; not implementation | `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/pg_market.py` | GB-01-01, GB-01-02, GB-01-06, GB-01-07, GB-01-08, GB-02-01, GB-02-03, GB-02-11, GB-02-12, GB-03-18, GB-03-23, GB-03-27, GB-03-28 | compatibility alias → backend/gb_backend/database/pg_market.py; retain one owner | `backend/gb_backend/database/financial_facts.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_history_batch.py`, `backend/pg_market_ci.py` | `backend/pg_market_ci.py` |
| `backend/pg_market_ci.py` | GB-01-01, GB-01-02, GB-01-06, GB-01-07, GB-01-08, GB-01-10, GB-02-01, GB-02-03, GB-02-08, GB-02-11, GB-02-12, GB-02-13, GB-03-11, GB-03-18, GB-03-23, GB-03-24, GB-03-25, GB-03-26, GB-03-27, GB-03-28, GB-06-07, GB-07-04, GB-07-08, GB-10-10, GB-12-02, GB-12-04, GB-12-05, GB-12-06, GB-12-07, GB-14-03, GB-14-04, GB-14-05, GB-14-06, GB-15-01, GB-15-03, GB-16-04, GB-16-05, GB-16-10, GB-16-11 | test / evidence; not implementation | `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/pg_migrate.py` | GB-01-11 | partial / audit | `backend/gb_backend/database/pg_provision.py`, `backend/pg_runtime_ci.py`, `backend/test_pg_migrate.py` | `backend/pg_runtime_ci.py`, `backend/test_pg_migrate.py` |
| `backend/pg_migrations/core/env.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/001_initial.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/002_identity.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/003_import_admin.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/004_history.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/005_workspace.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/006_execution_safety.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/007_order_intents.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/008_groww_provider.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/009_routing_preferences.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/010_central_data_sharing.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/011_gb_ai_journal.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/012_groww_session.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/013_strategy_runs.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/014_order_execution_events.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/015_strategy_intent_identity.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/016_broker_observations.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/017_run_order_attempts.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/018_dispatch_claims.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/019_exit_target_attribution.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/020_strategy_library.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/021_run_diagnostic_shares.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/022_concurrent_paper_runs.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/023_strategy_archive.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/024_active_live_supervisor.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/025_native_broker_observations.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/026_chart_drawings.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/027_notifications.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/028_guardian.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/029_guardian_history.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/030_research_library.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/031_saved_scans.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/032_lab_layout.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/033_lab_projects.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/034_lab_project_revisions.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/core/versions/035_research_shares.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/market/env.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/market/versions/001_initial.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/market/versions/002_import.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/market/versions/003_index_minutes.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/market/versions/004_financial_facts.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/market/versions/005_reference_coverage.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/market/versions/006_derivative_archive.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_migrations/market/versions/007_daily_source_and_minutes.py` | — | existing migration; immutable history | `backend/pg_migrate.py` | — |
| `backend/pg_order_lifecycle.py` | GB-10-02, GB-10-05, GB-10-06, GB-10-09 | compatibility alias → backend/gb_backend/execution/pg_order_lifecycle.py; retain one owner | `backend/pg_workspace_ci.py` | `backend/pg_workspace_ci.py` |
| `backend/pg_paper_checkpoints.py` | GB-10-04, GB-16-07 | compatibility alias → backend/gb_backend/strategy/pg_paper_checkpoints.py; retain one owner | `backend/gb_backend/web/pg_identity_api.py`, `backend/gb_backend/workspace/charts.py`, `backend/gb_backend/workspace/run_diagnostics.py`, `backend/gb_backend/workspace/trading.py`, `backend/pg_runtime_ci.py`, `backend/test_pg_paper_checkpoint_chart.py` | `backend/pg_runtime_ci.py`, `backend/test_pg_paper_checkpoint_chart.py` |
| `backend/pg_paper_start.py` | GB-10-03 | compatibility alias → backend/gb_backend/strategy/pg_paper_start.py; retain one owner | `backend/gb_backend/web/pg_identity_api.py`, `backend/gb_backend/workspace/trading.py`, `backend/pg_index_minutes_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_backend_package_layout.py` | `backend/pg_index_minutes_ci.py`, `backend/pg_workspace_ci.py`, `backend/test_backend_package_layout.py` |
| `backend/pg_provision.py` | GB-01-11, GB-12-08 | compatibility alias → backend/gb_backend/database/pg_provision.py; retain one owner | `backend/central_archive_sync.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/reliability/guardian.py`, `backend/gb_backend/reliability/watchdog.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_backend/web/pg_identity_api.py`, `backend/gb_history_batch.py`, `backend/legacy_history.py`, `backend/legacy_import.py`, `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/pg_reference_ci.py` | GB-01-01, GB-01-02, GB-01-03, GB-01-06, GB-01-07, GB-01-08, GB-01-10, GB-03-11, GB-07-08, GB-10-10, GB-12-02, GB-12-04, GB-12-05, GB-12-06, GB-12-07, GB-14-03, GB-14-04, GB-14-05, GB-14-06, GB-15-01, GB-15-03, GB-16-02, GB-16-04, GB-16-05, GB-16-10, GB-16-11 | test / evidence; not implementation | `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/pg_runtime.py` | GB-01-11, GB-12-08 | compatibility alias → backend/gb_backend/database/pg_runtime.py; retain one owner | `backend/central_archive_sync.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/database/pg_provision.py`, `backend/gb_backend/reliability/guardian.py`, `backend/gb_history_batch.py`, `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/pg_runtime_ci.py` | GB-01-01, GB-01-02, GB-01-03, GB-01-04, GB-01-05, GB-01-06, GB-01-07, GB-01-08, GB-01-09, GB-01-10, GB-01-11, GB-02-01, GB-02-03, GB-02-08, GB-02-11, GB-02-12, GB-02-13, GB-03-11, GB-03-16, GB-03-18, GB-03-23, GB-03-24, GB-03-25, GB-03-26, GB-03-27, GB-03-28, GB-03-30, GB-04-05, GB-04-08, GB-05-01, GB-05-03, GB-05-04, GB-05-07, GB-05-09, GB-06-01, GB-06-02, GB-06-03, GB-06-04, GB-06-05, GB-06-06, GB-06-07, GB-06-08, GB-06-09, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-07-04, GB-07-08, GB-08-01, GB-08-07, GB-09-01, GB-09-07, GB-10-02, GB-10-03, GB-10-04, GB-10-05, GB-10-06, GB-10-07, GB-10-08, GB-10-09, GB-10-10, GB-10-11, GB-11-02, GB-11-03, GB-11-08, GB-11-09, GB-11-10, GB-12-02, GB-12-04, GB-12-05, GB-12-06, GB-12-07, GB-12-08, GB-13-02, GB-14-03, GB-14-04, GB-14-05, GB-14-06, GB-15-01, GB-15-02, GB-15-03, GB-15-04, GB-15-05, GB-15-06, GB-16-02, GB-16-03, GB-16-04, GB-16-05, GB-16-07, GB-16-08, GB-16-10, GB-16-11, GB-16-13 | test / evidence; not implementation | — | — |
| `backend/pg_workspace.py` | — | existing; acceptance not independently audited | `backend/gb_backend/database/pg_identity.py`, `backend/test_backend_package_layout.py` | `backend/test_backend_package_layout.py` |
| `backend/pg_workspace_browser.py` | GB-01-01, GB-01-08, GB-02-12, GB-02-13, GB-03-11, GB-03-30, GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-07-08, GB-10-10, GB-11-01, GB-11-03, GB-12-02, GB-12-04, GB-12-05, GB-12-06, GB-12-07, GB-13-02, GB-14-03, GB-14-04, GB-14-05, GB-14-06, GB-15-01, GB-15-03, GB-16-04, GB-16-05, GB-16-10, GB-16-11 | test / evidence; not implementation | `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/pg_workspace_ci.py` | GB-01-01, GB-01-10, GB-02-11, GB-03-11, GB-06-01, GB-06-05, GB-06-06, GB-06-09, GB-06-11, GB-07-08, GB-08-01, GB-08-03, GB-09-01, GB-09-07, GB-10-02, GB-10-03, GB-10-04, GB-10-05, GB-10-06, GB-10-07, GB-10-09, GB-10-10, GB-10-11, GB-11-01, GB-11-02, GB-11-03, GB-11-07, GB-11-09, GB-12-02, GB-12-04, GB-12-05, GB-12-06, GB-12-07, GB-12-08, GB-14-03, GB-14-04, GB-14-05, GB-14-06, GB-15-01, GB-15-02, GB-15-03, GB-15-05, GB-15-06, GB-16-01, GB-16-02, GB-16-03, GB-16-04, GB-16-05, GB-16-06, GB-16-07, GB-16-08, GB-16-09, GB-16-10, GB-16-11, GB-16-12, GB-16-13 | test / evidence; not implementation | `backend/pg_runtime_ci.py` | `backend/pg_runtime_ci.py` |
| `backend/priority_order_worker.py` | GB-10-06, GB-15-05 | compatibility alias → backend/gb_backend/execution/priority_order_worker.py; retain one owner | `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/pg_workspace_ci.py`, `backend/test_priority_order_worker.py` | `backend/pg_workspace_ci.py`, `backend/test_priority_order_worker.py` |
| `backend/private_builder.py` | — | existing; acceptance not independently audited | — | — |
| `backend/private_desk_start.py` | — | existing; acceptance not independently audited | `backend/local_start.py`, `backend/test_private_desk_start.py` | `backend/test_private_desk_start.py` |
| `backend/probe_options.py` | — | existing; acceptance not independently audited | — | — |
| `backend/reference_ingest.py` | GB-01-01, GB-01-06, GB-01-08 | partial / audit | `backend/gap_recovery.py`, `backend/gb_backend/database/reference_plans.py`, `backend/pg_reference_ci.py`, `backend/test_gap_recovery.py`, `backend/test_reference_coverage.py`, `backend/test_reference_ingest.py` | `backend/pg_reference_ci.py`, `backend/test_gap_recovery.py`, `backend/test_reference_coverage.py`, `backend/test_reference_ingest.py` |
| `backend/requirements-data.txt` | — | existing; acceptance not independently audited | — | — |
| `backend/requirements-pg.txt` | — | existing; acceptance not independently audited | — | — |
| `backend/requirements.txt` | — | existing; acceptance not independently audited | — | — |
| `backend/research_risk.py` | — | compatibility alias → backend/gb_backend/ai/research_risk.py; retain one owner | `backend/gb_backend/database/pg_market.py`, `backend/test_research_risk.py` | `backend/test_research_risk.py` |
| `backend/routing_preferences.py` | GB-10-03, GB-11-02 | compatibility alias → backend/gb_backend/brokers/common/routing_preferences.py; retain one owner | `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/web/desk_identity_api.py`, `backend/gb_backend/workspace/shared.py`, `backend/pg_runtime_ci.py`, `backend/test_routing_preferences.py` | `backend/pg_runtime_ci.py`, `backend/test_routing_preferences.py` |
| `backend/run_equity_sync.sh` | — | existing; acceptance not independently audited | — | — |
| `backend/shareholding_ingest.py` | GB-01-07 | partial / audit | `backend/test_shareholding_ingest.py` | `backend/test_shareholding_ingest.py` |
| `backend/sqlite_snapshot.py` | GB-12-08 | partial / audit | `backend/migration_preflight.py`, `backend/test_migration_preflight.py`, `backend/test_sqlite_snapshot.py` | `backend/test_migration_preflight.py`, `backend/test_sqlite_snapshot.py` |
| `backend/store.py` | — | existing; acceptance not independently audited | `backend/app.py`, `backend/downloader.py`, `backend/futures.py`, `backend/options.py`, `backend/test_derivative_archive.py`, `backend/test_market_summary.py` | `backend/test_derivative_archive.py`, `backend/test_market_summary.py` |
| `backend/strategy_dispatch.py` | GB-10-02 | compatibility alias → backend/gb_backend/strategy/strategy_dispatch.py; retain one owner | `backend/gb_backend/market_data/dedicated_feed_worker.py`, `backend/test_strategy_dispatch.py` | `backend/test_strategy_dispatch.py` |
| `backend/strategy_recovery.py` | GB-10-04, GB-16-06, GB-16-07 | compatibility alias → backend/gb_backend/legacy/strategy_recovery.py; retain one owner | `backend/test_strategy_recovery.py` | `backend/test_strategy_recovery.py` |
| `backend/termux_setup.sh` | — | existing; acceptance not independently audited | — | — |
| `backend/test_advanced_scan.py` | GB-02-08, GB-02-12, GB-02-13, GB-03-26, GB-06-07, GB-06-10, GB-07-04, GB-07-06, GB-08-05 | test / evidence; not implementation | — | — |
| `backend/test_alert_evidence.py` | GB-02-01, GB-02-13, GB-14-03, GB-14-05 | test / evidence; not implementation | — | — |
| `backend/test_async_tick_writer.py` | GB-01-09 | test / evidence; not implementation | — | — |
| `backend/test_backend_package_layout.py` | GB-10-03, GB-11-09 | test / evidence; not implementation | — | — |
| `backend/test_basket_close_coordination.py` | GB-08-07, GB-10-07, GB-10-09 | test / evidence; not implementation | — | — |
| `backend/test_broker_profile.py` | GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-07-08, GB-11-10, GB-12-05, GB-13-02 | test / evidence; not implementation | — | — |
| `backend/test_broker_session_policy.py` | GB-11-04 | test / evidence; not implementation | — | — |
| `backend/test_broker_settings_ui.js` | GB-11-01, GB-13-04 | test / evidence; not implementation | — | — |
| `backend/test_central_archive_sync.py` | GB-01-02, GB-01-04, GB-01-05, GB-01-10, GB-16-03, GB-16-06 | test / evidence; not implementation | — | — |
| `backend/test_central_pause.py` | GB-01-10 | test / evidence; not implementation | — | — |
| `backend/test_central_sync.py` | GB-01-10 | test / evidence; not implementation | — | — |
| `backend/test_chart_reconnect.py` | — | test / evidence; not implementation | — | — |
| `backend/test_chart_sessions.py` | GB-01-03, GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-09, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-13-02 | test / evidence; not implementation | — | — |
| `backend/test_confirmed_run_review.py` | GB-10-07, GB-10-09 | test / evidence; not implementation | — | — |
| `backend/test_credential_vault.py` | GB-11-03, GB-12-08 | test / evidence; not implementation | — | — |
| `backend/test_data_center.py` | GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-12-05, GB-13-02 | test / evidence; not implementation | — | — |
| `backend/test_data_center_ui.js` | GB-12-05 | test / evidence; not implementation | — | — |
| `backend/test_database_inventory.py` | GB-01-11, GB-16-02 | test / evidence; not implementation | — | — |
| `backend/test_db_first.py` | GB-06-05, GB-06-09 | test / evidence; not implementation | — | — |
| `backend/test_dedicated_feed_worker.py` | GB-01-09, GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-13-02 | test / evidence; not implementation | — | — |
| `backend/test_deploy_check.py` | GB-10-11, GB-12-08, GB-13-07, GB-16-09, GB-16-13 | test / evidence; not implementation | — | — |
| `backend/test_derivative_archive.py` | GB-01-01, GB-01-02, GB-01-04, GB-01-05, GB-01-08, GB-02-03, GB-03-16, GB-04-08, GB-05-01, GB-05-03, GB-05-04, GB-05-07, GB-06-04, GB-11-05, GB-12-05, GB-12-07, GB-16-02 | test / evidence; not implementation | `backend/pg_derivative_ci.py`, `backend/test_central_archive_sync.py` | `backend/pg_derivative_ci.py`, `backend/test_central_archive_sync.py` |
| `backend/test_desk_auth.py` | GB-03-11, GB-12-02, GB-12-04, GB-12-08, GB-14-06 | test / evidence; not implementation | — | — |
| `backend/test_dhan_ingest.py` | GB-01-05, GB-11-05 | test / evidence; not implementation | — | — |
| `backend/test_dhan_manifest.py` | GB-01-05, GB-06-05, GB-06-06, GB-06-10, GB-08-08, GB-09-07, GB-11-05 | test / evidence; not implementation | — | — |
| `backend/test_equity_batch.py` | — | test / evidence; not implementation | — | — |
| `backend/test_exchange_sync.py` | — | test / evidence; not implementation | — | — |
| `backend/test_execution_safety.py` | GB-10-08, GB-10-11, GB-11-10, GB-15-02, GB-15-04, GB-15-05, GB-15-06, GB-16-08 | test / evidence; not implementation | — | — |
| `backend/test_feed_failover.py` | GB-01-09, GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-13-02 | test / evidence; not implementation | — | — |
| `backend/test_gap_recovery.py` | GB-01-01, GB-01-06, GB-01-08, GB-01-10 | test / evidence; not implementation | — | — |
| `backend/test_gb_ai.py` | GB-03-27, GB-07-01, GB-07-04, GB-07-09 | test / evidence; not implementation | — | — |
| `backend/test_gb_ai_bootstrap.py` | GB-03-11, GB-07-01, GB-09-08, GB-12-06 | test / evidence; not implementation | — | — |
| `backend/test_gb_ai_journal.py` | GB-07-08 | test / evidence; not implementation | — | — |
| `backend/test_gb_ai_quant.py` | GB-07-06, GB-07-07 | test / evidence; not implementation | — | — |
| `backend/test_gb_ai_regime.py` | GB-07-07, GB-09-02, GB-09-03, GB-09-08, GB-09-09 | test / evidence; not implementation | — | — |
| `backend/test_gb_ai_scorecard.py` | — | test / evidence; not implementation | — | — |
| `backend/test_gb_ai_structure.py` | GB-07-06 | test / evidence; not implementation | — | — |
| `backend/test_gb_ai_validation.py` | GB-03-11, GB-07-07, GB-09-08, GB-12-06 | test / evidence; not implementation | — | — |
| `backend/test_gb_ai_walkforward.py` | GB-03-11, GB-09-08, GB-12-06 | test / evidence; not implementation | `backend/test_gb_ai_bootstrap.py` | `backend/test_gb_ai_bootstrap.py` |
| `backend/test_gb_history_batch.py` | — | test / evidence; not implementation | — | — |
| `backend/test_groww_auth.py` | GB-11-03, GB-11-04, GB-11-07, GB-11-08, GB-11-09 | test / evidence; not implementation | — | — |
| `backend/test_groww_builder_feed.py` | — | test / evidence; not implementation | `backend/pg_workspace_ci.py`, `builder/tests/test_groww_paper_runtime.py` | `backend/pg_workspace_ci.py`, `builder/tests/test_groww_paper_runtime.py` |
| `backend/test_groww_callback.py` | GB-01-09, GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-09, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-13-02, GB-13-05, GB-15-01 | test / evidence; not implementation | — | — |
| `backend/test_groww_chart_transport.py` | — | test / evidence; not implementation | — | — |
| `backend/test_groww_market.py` | GB-11-07, GB-11-08, GB-11-09 | test / evidence; not implementation | — | — |
| `backend/test_groww_market_window.py` | — | test / evidence; not implementation | — | — |
| `backend/test_groww_paper_candles.py` | — | test / evidence; not implementation | — | — |
| `backend/test_groww_paper_mapping.py` | — | test / evidence; not implementation | — | — |
| `backend/test_groww_readonly.py` | GB-01-09, GB-10-03, GB-10-06, GB-10-08, GB-11-07, GB-11-08, GB-11-09, GB-11-10, GB-12-08, GB-16-08 | test / evidence; not implementation | — | — |
| `backend/test_groww_sdk_probe.py` | GB-11-10 | test / evidence; not implementation | — | — |
| `backend/test_groww_session_cache.py` | GB-11-04 | test / evidence; not implementation | — | — |
| `backend/test_guardian_stress.py` | GB-01-10, GB-10-08, GB-12-07, GB-14-03, GB-14-05, GB-15-01, GB-15-02, GB-15-03, GB-15-04, GB-15-05, GB-15-06, GB-16-01, GB-16-02, GB-16-03, GB-16-04, GB-16-05, GB-16-06, GB-16-07, GB-16-08, GB-16-09, GB-16-10, GB-16-11, GB-16-12, GB-16-13 | test / evidence; not implementation | — | — |
| `backend/test_instrument_research.py` | GB-02-03 | test / evidence; not implementation | — | — |
| `backend/test_kotak_index_stream.py` | GB-01-09, GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-11-07, GB-11-09, GB-13-02, GB-15-01, GB-16-03 | test / evidence; not implementation | — | — |
| `backend/test_kotak_instruments.py` | GB-11-07, GB-11-09 | test / evidence; not implementation | — | — |
| `backend/test_kotak_portfolio_report.py` | GB-11-09 | test / evidence; not implementation | — | — |
| `backend/test_kotak_quotes.py` | GB-11-07, GB-11-09 | test / evidence; not implementation | — | — |
| `backend/test_kotak_readonly.py` | GB-11-07, GB-11-09 | test / evidence; not implementation | — | — |
| `backend/test_kotak_reconcile.py` | GB-11-07, GB-11-09 | test / evidence; not implementation | — | — |
| `backend/test_kotak_scrip_packets.py` | — | test / evidence; not implementation | `backend/test_kotak_index_stream.py` | `backend/test_kotak_index_stream.py` |
| `backend/test_kotak_sessions.py` | GB-11-03, GB-11-04, GB-11-07, GB-12-08 | test / evidence; not implementation | — | — |
| `backend/test_lab_analytics_sheet.py` | GB-03-16, GB-03-22, GB-03-24, GB-03-25, GB-03-30, GB-04-05, GB-04-08, GB-06-03, GB-06-04, GB-07-04, GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07, GB-08-08, GB-09-01, GB-09-02, GB-09-03, GB-10-07, GB-11-07, GB-11-09 | test / evidence; not implementation | — | — |
| `backend/test_lab_layout.py` | GB-03-16, GB-03-17, GB-03-18, GB-03-19, GB-03-20, GB-03-21, GB-03-23, GB-03-24, GB-03-28, GB-03-30, GB-06-02, GB-06-08, GB-06-12 | test / evidence; not implementation | — | — |
| `backend/test_live_reconciliation.py` | GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-10-06, GB-10-08, GB-10-11, GB-12-08, GB-13-02, GB-15-04, GB-15-05, GB-16-03, GB-16-07, GB-16-08 | test / evidence; not implementation | — | — |
| `backend/test_live_tick_cache.py` | GB-01-09, GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-13-02, GB-15-01, GB-16-03 | test / evidence; not implementation | — | — |
| `backend/test_local_market_api.py` | — | test / evidence; not implementation | — | — |
| `backend/test_local_start.py` | GB-10-04, GB-13-05, GB-16-01, GB-16-02, GB-16-06, GB-16-12 | test / evidence; not implementation | — | — |
| `backend/test_market_data_engine.py` | GB-01-09, GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-09, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-13-02, GB-13-05, GB-15-01 | test / evidence; not implementation | `backend/test_groww_callback.py` | `backend/test_groww_callback.py` |
| `backend/test_market_summary.py` | — | test / evidence; not implementation | — | — |
| `backend/test_market_sync.py` | — | test / evidence; not implementation | — | — |
| `backend/test_market_workbench.py` | GB-02-03, GB-04-05, GB-04-08, GB-05-03, GB-05-04, GB-05-07, GB-05-09, GB-06-03, GB-07-04, GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07, GB-08-08, GB-09-01, GB-09-02, GB-09-03, GB-10-07 | test / evidence; not implementation | `backend/lab_market_workbench_browser.py` | `backend/lab_market_workbench_browser.py` |
| `backend/test_migration_preflight.py` | GB-01-11, GB-12-08 | test / evidence; not implementation | — | — |
| `backend/test_multi_provider.py` | GB-11-02, GB-11-04 | test / evidence; not implementation | `backend/test_exchange_sync.py` | `backend/test_exchange_sync.py` |
| `backend/test_native_execution.py` | GB-10-03, GB-10-06, GB-10-08, GB-10-11, GB-11-05, GB-11-06, GB-11-07, GB-11-08, GB-11-09, GB-11-10, GB-15-04, GB-15-05, GB-16-08 | test / evidence; not implementation | — | — |
| `backend/test_normalize_data.py` | GB-01-06, GB-01-07 | test / evidence; not implementation | — | — |
| `backend/test_observation_feed.py` | GB-06-01, GB-06-09, GB-11-08 | test / evidence; not implementation | — | — |
| `backend/test_observation_gaps.py` | GB-01-03, GB-01-10, GB-06-09 | test / evidence; not implementation | — | — |
| `backend/test_order_intents.py` | GB-10-03, GB-10-06, GB-10-08, GB-16-08 | test / evidence; not implementation | — | — |
| `backend/test_order_latency.py` | — | test / evidence; not implementation | — | — |
| `backend/test_paper_cost_wiring.py` | GB-09-03 | test / evidence; not implementation | — | — |
| `backend/test_paper_feed_probe.py` | — | test / evidence; not implementation | — | — |
| `backend/test_paper_integrity.py` | GB-09-03 | test / evidence; not implementation | `backend/test_paper_cost_wiring.py` | `backend/test_paper_cost_wiring.py` |
| `backend/test_payoff_workspace_ui.js` | GB-05-09, GB-06-05, GB-06-06, GB-06-10, GB-08-02, GB-08-08, GB-09-07 | test / evidence; not implementation | — | — |
| `backend/test_pg_migrate.py` | GB-01-02, GB-01-06, GB-01-11 | test / evidence; not implementation | — | — |
| `backend/test_pg_paper_checkpoint_chart.py` | GB-10-04, GB-12-08, GB-16-07 | test / evidence; not implementation | — | — |
| `backend/test_portfolio_benchmark.py` | GB-02-12, GB-02-13, GB-03-17 | test / evidence; not implementation | — | — |
| `backend/test_portfolio_book.py` | GB-03-16, GB-03-17, GB-03-18, GB-03-19, GB-03-20, GB-03-21, GB-03-23, GB-03-24, GB-03-28, GB-03-30, GB-06-02, GB-06-08, GB-06-12 | test / evidence; not implementation | `backend/test_portfolio_positions.py` | `backend/test_portfolio_positions.py` |
| `backend/test_portfolio_positions.py` | GB-02-12, GB-02-13, GB-03-16, GB-03-17, GB-03-18, GB-03-19, GB-03-20, GB-03-21, GB-03-22, GB-03-23, GB-03-24, GB-03-28, GB-03-30, GB-06-02, GB-06-08, GB-06-12, GB-09-02, GB-09-03, GB-09-08, GB-09-09, GB-11-09 | test / evidence; not implementation | — | — |
| `backend/test_prepared_math.py` | GB-03-21, GB-03-29, GB-06-13, GB-13-05 | test / evidence; not implementation | — | — |
| `backend/test_priority_order_worker.py` | GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-10-06, GB-10-08, GB-10-11, GB-11-10, GB-13-02, GB-15-02, GB-15-04, GB-15-05, GB-15-06, GB-16-08 | test / evidence; not implementation | — | — |
| `backend/test_private_builder.py` | GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-12-08, GB-13-02 | test / evidence; not implementation | — | — |
| `backend/test_private_desk_start.py` | — | test / evidence; not implementation | — | — |
| `backend/test_reference_coverage.py` | GB-01-01, GB-01-02, GB-01-03, GB-01-06, GB-01-07, GB-01-08, GB-01-10, GB-12-05, GB-12-07, GB-16-02 | test / evidence; not implementation | — | — |
| `backend/test_reference_ingest.py` | GB-01-01, GB-01-06, GB-01-08, GB-01-10 | test / evidence; not implementation | — | — |
| `backend/test_reference_integration.py` | GB-01-10, GB-12-05 | test / evidence; not implementation | — | — |
| `backend/test_research_artifacts.py` | GB-03-16, GB-03-17, GB-03-18, GB-03-19, GB-03-20, GB-03-21, GB-03-22, GB-03-23, GB-03-24, GB-03-25, GB-03-26, GB-03-27, GB-03-28, GB-03-30, GB-06-02, GB-06-08, GB-06-12 | test / evidence; not implementation | — | — |
| `backend/test_research_evidence.py` | GB-02-08, GB-03-26, GB-06-07, GB-07-04 | test / evidence; not implementation | — | — |
| `backend/test_research_risk.py` | — | test / evidence; not implementation | — | — |
| `backend/test_research_workbook.py` | GB-03-24, GB-03-25, GB-03-30 | test / evidence; not implementation | — | — |
| `backend/test_routing_preferences.py` | GB-10-03, GB-11-02 | test / evidence; not implementation | — | — |
| `backend/test_run_basket_valuation.py` | GB-06-02, GB-06-06, GB-06-08, GB-06-12, GB-10-02, GB-10-05, GB-10-06, GB-10-09, GB-10-10 | test / evidence; not implementation | — | — |
| `backend/test_scan_receipts.py` | GB-02-08, GB-02-12, GB-02-13, GB-03-26, GB-06-07, GB-07-04 | test / evidence; not implementation | — | — |
| `backend/test_setup_evidence.py` | GB-02-11, GB-02-12, GB-02-13, GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07 | test / evidence; not implementation | — | — |
| `backend/test_setup_scan.py` | GB-02-11, GB-02-12, GB-02-13, GB-06-05, GB-06-09, GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07 | test / evidence; not implementation | — | — |
| `backend/test_setup_sources.py` | GB-02-11, GB-02-12, GB-09-01 | test / evidence; not implementation | — | — |
| `backend/test_shared_paper_minutes.py` | — | test / evidence; not implementation | — | — |
| `backend/test_shareholding_ingest.py` | GB-01-07 | test / evidence; not implementation | — | — |
| `backend/test_sqlite_snapshot.py` | GB-12-08 | test / evidence; not implementation | — | — |
| `backend/test_strategy_dispatch.py` | GB-01-09, GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-10-02, GB-13-02 | test / evidence; not implementation | — | — |
| `backend/test_strategy_model_orders.py` | GB-08-07, GB-10-02, GB-10-04, GB-10-05, GB-10-07, GB-16-07 | test / evidence; not implementation | — | — |
| `backend/test_strategy_recovery.py` | GB-10-04, GB-16-06, GB-16-07 | test / evidence; not implementation | — | — |
| `backend/test_tick_journal.py` | GB-01-09 | test / evidence; not implementation | `backend/test_async_tick_writer.py` | `backend/test_async_tick_writer.py` |
| `backend/test_transaction_cost.py` | GB-09-03 | test / evidence; not implementation | — | — |
| `backend/test_workspace_research.py` | GB-02-08, GB-03-26, GB-06-07, GB-07-04, GB-09-02, GB-09-03, GB-09-08, GB-09-09 | test / evidence; not implementation | — | — |
| `backend/tick_journal.py` | GB-01-09 | compatibility alias → backend/gb_backend/legacy/tick_journal.py; retain one owner | `backend/gb_backend/legacy/async_tick_writer.py`, `backend/test_async_tick_writer.py`, `backend/test_kotak_index_stream.py`, `backend/test_tick_journal.py` | `backend/test_async_tick_writer.py`, `backend/test_kotak_index_stream.py`, `backend/test_tick_journal.py` |
| `backend/upstox.py` | GB-11-06 | compatibility alias → backend/gb_backend/brokers/upstox/upstox.py; retain one owner | `backend/downloader.py`, `backend/futures.py`, `backend/options.py`, `backend/probe_options.py` | — |
| `builder/ARCHITECTURE.md` | GB-13-08 | partial / audit | — | — |
| `builder/algo_builder.py` | — | generated; rebuild only | — | — |
| `builder/assets/hero.webp` | — | existing; acceptance not independently audited | — | — |
| `builder/assets/logo.webp` | — | existing; acceptance not independently audited | — | — |
| `builder/assets/robot.webp` | — | existing; acceptance not independently audited | — | — |
| `builder/gen_assets.py` | — | existing; acceptance not independently audited | — | — |
| `builder/make.py` | — | existing; acceptance not independently audited | — | — |
| `builder/src_py/00_head.py` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/src_py/10_data.py` | GB-09-01 | partial / audit | `builder/make.py`, `builder/src_py/40_settings.py`, `builder/src_py/50_stats.py`, `builder/src_py/60_engine.py`, `builder/src_py/70_selling.py`, `builder/src_py/80_copilot.py`, `builder/src_py/84f_datamgr.py`, `builder/src_py/90b_ai_fno_quant.py`, `builder/src_py/90d_ai_advisor.py`, `builder/src_py/90e_ai_portfolio.py`, `builder/src_py/90f_ai_psychology.py`, `builder/src_py/94_charts.py`, `builder/src_py/96_server.py`, `builder/src_py/97_livechart.py`, `builder/src_py/98a_paper_core.py`, `builder/src_py/98b_live_feed.py`, `builder/src_py/98c_paper_run.py`, `builder/src_py/98d_jobs_server.py`, `builder/src_py/98e_main.py` | `backend/dashboard_browser.py`, `backend/pg_runtime_ci.py`, `backend/pg_workspace_ci.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py`, `builder/tests/test_option_liquidity.py`, `builder/tests/test_payoff_workspace.py`, `builder/tests/test_replay_restart.py` |
| `builder/src_py/20_indicators.py` | GB-06-10, GB-07-06, GB-08-05 | partial / audit | `builder/make.py`, `builder/src_py/30_conditions.py`, `builder/src_py/60_engine.py`, `builder/src_py/84b_scanner.py`, `builder/src_py/84d_alerts_engine.py`, `builder/src_py/90a_ai_exec_plan.py`, `builder/src_py/90b_ai_fno_quant.py`, `builder/src_py/90c_ai_equity_quant.py`, `builder/src_py/94_charts.py`, `builder/src_py/97_livechart.py` | `backend/test_advanced_scan.py` |
| `builder/src_py/30_conditions.py` | GB-08-05 | partial / audit | `builder/make.py`, `builder/src_py/60_engine.py` | — |
| `builder/src_py/40_settings.py` | GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07 | partial / audit | `builder/make.py`, `builder/src_py/60_engine.py`, `builder/src_py/70_selling.py`, `builder/src_py/80_copilot.py`, `builder/src_py/85_tuning.py`, `builder/src_py/90d_ai_advisor.py`, `builder/src_py/90g_ai_manual.py`, `builder/src_py/90h_ai_core.py`, `builder/src_py/94_charts.py`, `builder/src_py/95_presets.py`, `builder/src_py/96_vault.py`, `builder/src_py/97_livechart.py`, `builder/src_py/97a_store_core.py`, `builder/src_py/98a_paper_core.py`, `builder/src_py/98aa_replay_recovery.py`, `builder/src_py/98c_paper_run.py`, `builder/src_py/98d_jobs_server.py` | `backend/dashboard_browser.py`, `backend/test_setup_evidence.py`, `backend/test_setup_scan.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_groww_paper_runtime.py` |
| `builder/src_py/50_stats.py` | GB-09-02, GB-09-03, GB-09-08, GB-09-09 | partial / audit | `builder/make.py`, `builder/src_py/60_engine.py`, `builder/src_py/70_selling.py`, `builder/src_py/82_portfolio.py`, `builder/src_py/90c_ai_equity_quant.py`, `builder/src_py/90d_ai_advisor.py`, `builder/src_py/90e_ai_portfolio.py`, `builder/src_py/90f_ai_psychology.py`, `builder/src_py/98c_paper_run.py` | `backend/test_gb_ai_regime.py`, `backend/test_portfolio_positions.py`, `backend/test_workspace_research.py` |
| `builder/src_py/60_engine.py` | GB-08-01, GB-08-05, GB-08-06, GB-08-07, GB-09-01 | partial / audit | `builder/make.py`, `builder/src_py/70_selling.py`, `builder/src_py/82_portfolio.py`, `builder/src_py/85_tuning.py`, `builder/src_py/90d_ai_advisor.py`, `builder/src_py/94_charts.py`, `builder/src_py/96_server.py`, `builder/src_py/97_livechart.py`, `builder/src_py/98a_paper_core.py`, `builder/src_py/98d_jobs_server.py` | `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_target_replay.py`, `builder/tests/test_groww_paper_runtime.py` |
| `builder/src_py/70_selling.py` | GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07, GB-08-08, GB-09-01, GB-09-02, GB-09-03, GB-10-07 | partial / audit | `builder/make.py`, `builder/src_py/40_settings.py`, `builder/src_py/60_engine.py`, `builder/src_py/82_portfolio.py`, `builder/src_py/90a_ai_exec_plan.py`, `builder/src_py/90b_ai_fno_quant.py`, `builder/src_py/98b_live_feed.py`, `builder/src_py/98c_paper_run.py`, `builder/src_py/98d_jobs_server.py` | `backend/dashboard_browser.py`, `backend/test_lab_analytics_sheet.py`, `backend/test_market_workbench.py`, `builder/tests/test_case_entry_window.py`, `builder/tests/test_confirmed_basket_review.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_payoff_workspace.py` |
| `builder/src_py/80_copilot.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/84c_mkt_api.py`, `builder/src_py/90h_ai_core.py`, `builder/src_py/98d_jobs_server.py` | — |
| `builder/src_py/82_portfolio.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/90e_ai_portfolio.py`, `builder/src_py/98d_jobs_server.py` | — |
| `builder/src_py/84a_mdata_core.py` | GB-02-01 | partial / audit | `builder/make.py`, `builder/src_py/84b_scanner.py`, `builder/src_py/84c_mkt_api.py`, `builder/src_py/84d_alerts_engine.py`, `builder/src_py/84e_paper_manual.py`, `builder/src_py/84f_datamgr.py`, `builder/src_py/90c_ai_equity_quant.py`, `builder/src_py/90e_ai_portfolio.py`, `builder/src_py/90z_db_first.py` | `backend/test_alert_evidence.py` |
| `builder/src_py/84b_scanner.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/84c_mkt_api.py`, `builder/src_py/84d_alerts_engine.py`, `builder/src_py/90c_ai_equity_quant.py`, `builder/src_py/90z_db_first.py` | `backend/test_advanced_scan.py`, `backend/test_alert_evidence.py` |
| `builder/src_py/84c_mkt_api.py` | GB-02-01 | partial / audit | `builder/make.py`, `builder/src_py/90z_db_first.py` | — |
| `builder/src_py/84d_alerts_engine.py` | GB-02-13, GB-14-03, GB-14-05 | partial / audit | `builder/make.py`, `builder/src_py/84e_paper_manual.py`, `builder/src_py/90f_ai_psychology.py`, `builder/src_py/97d_store_alerts.py`, `builder/src_py/98d_jobs_server.py`, `builder/src_py/98e_main.py` | `backend/dashboard_browser.py`, `backend/test_alert_evidence.py` |
| `builder/src_py/84e1_txn_cost.py` | GB-09-03 | partial / audit | `builder/make.py`, `builder/src_py/84e_paper_manual.py` | `backend/test_paper_integrity.py` |
| `builder/src_py/84e_paper_manual.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/90f_ai_psychology.py`, `builder/src_py/98d_jobs_server.py`, `builder/src_py/98e_main.py` | `backend/dashboard_browser.py`, `backend/legacy_history_ci.py`, `backend/test_migration_preflight.py`, `backend/test_paper_integrity.py` |
| `builder/src_py/84f_datamgr.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/98d_jobs_server.py` | — |
| `builder/src_py/84g_data_center.py` | GB-12-05 | partial / audit | `builder/make.py`, `builder/src_py/97e_broker_settings.py`, `builder/src_py/98dd_data_center_handler.py`, `builder/src_py/98de_broker_handler.py`, `builder/src_py/98df_app_handler.py` | `backend/test_broker_profile.py`, `backend/test_data_center.py`, `backend/test_reference_integration.py` |
| `builder/src_py/85_tuning.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/90d_ai_advisor.py`, `builder/src_py/98d_jobs_server.py` | — |
| `builder/src_py/90a_ai_exec_plan.py` | GB-07-07 | partial / audit | `builder/make.py`, `builder/src_py/90b_ai_fno_quant.py`, `builder/src_py/90c_ai_equity_quant.py`, `builder/src_py/90h_ai_core.py` | — |
| `builder/src_py/90b_ai_fno_quant.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/20_indicators.py`, `builder/src_py/90a_ai_exec_plan.py`, `builder/src_py/90c_ai_equity_quant.py`, `builder/src_py/90d_ai_advisor.py`, `builder/src_py/90e_ai_portfolio.py`, `builder/src_py/90f_ai_psychology.py`, `builder/src_py/90h_ai_core.py` | — |
| `builder/src_py/90c_ai_equity_quant.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/90e_ai_portfolio.py`, `builder/src_py/90z_db_first.py` | — |
| `builder/src_py/90d_ai_advisor.py` | GB-07-01 | partial / audit | `builder/make.py`, `builder/src_py/80_copilot.py`, `builder/src_py/90f_ai_psychology.py`, `builder/src_py/98d_jobs_server.py` | — |
| `builder/src_py/90e_ai_portfolio.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/90z_db_first.py` | — |
| `builder/src_py/90f_ai_psychology.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/90h_ai_core.py` | — |
| `builder/src_py/90g_ai_manual.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/60_engine.py`, `builder/src_py/90h_ai_core.py` | — |
| `builder/src_py/90h_ai_core.py` | GB-07-01, GB-07-05, GB-07-08, GB-07-09, GB-13-02 | partial / audit | `builder/make.py`, `builder/src_py/98d_jobs_server.py` | — |
| `builder/src_py/90z_db_first.py` | GB-06-05, GB-06-09 | partial / audit | `builder/make.py`, `builder/src_py/84a_mdata_core.py`, `builder/src_py/84c_mkt_api.py`, `builder/src_py/84d_alerts_engine.py`, `builder/src_py/90c_ai_equity_quant.py`, `builder/src_py/90e_ai_portfolio.py`, `builder/src_py/90h_ai_core.py`, `builder/src_py/98d_jobs_server.py` | `backend/dashboard_browser.py`, `backend/pg_index_minutes_ci.py`, `backend/test_db_first.py`, `backend/test_setup_scan.py` |
| `builder/src_py/94_charts.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/98d_jobs_server.py` | — |
| `builder/src_py/95_presets.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/96_vault.py`, `builder/src_py/98d_jobs_server.py` | — |
| `builder/src_py/96_server.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/90h_ai_core.py`, `builder/src_py/97_livechart.py`, `builder/src_py/97a_store_core.py`, `builder/src_py/97b_store_sqlite.py`, `builder/src_py/97c_store_mongo.py`, `builder/src_py/98a_paper_core.py`, `builder/src_py/98aa_replay_recovery.py`, `builder/src_py/98c_paper_run.py`, `builder/src_py/98d_jobs_server.py` | `builder/tests/test_initial_live_entry_review.py` |
| `builder/src_py/96_vault.py` | GB-11-03 | partial / audit | `builder/make.py`, `builder/src_py/82_portfolio.py`, `builder/src_py/98d_jobs_server.py` | — |
| `builder/src_py/97_livechart.py` | GB-06-01, GB-06-05, GB-06-11, GB-09-07 | partial / audit | `builder/make.py`, `builder/src_py/98d_jobs_server.py`, `builder/src_py/98df_app_handler.py` | `backend/dashboard_browser.py`, `backend/pg_workspace_ci.py` |
| `builder/src_py/97a_store_core.py` | GB-07-08 | partial / audit | `builder/make.py`, `builder/src_py/90g_ai_manual.py`, `builder/src_py/90h_ai_core.py`, `builder/src_py/97b_store_sqlite.py`, `builder/src_py/97c_store_mongo.py` | `backend/test_broker_profile.py`, `builder/tests/test_auth_foundation.py`, `builder/tests/test_master_key.py` |
| `builder/src_py/97b_store_sqlite.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/97c_store_mongo.py`, `builder/src_py/97d_store_alerts.py` | `backend/legacy_history_ci.py`, `backend/test_migration_preflight.py`, `builder/tests/test_master_key.py`, `builder/tests/test_replay_restart.py` |
| `builder/src_py/97c_store_mongo.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/97d_store_alerts.py`, `builder/src_py/98e_main.py` | `builder/tests/test_replay_restart.py` |
| `builder/src_py/97d_store_alerts.py` | GB-14-05, GB-14-06 | partial / audit | `builder/make.py`, `builder/src_py/80_copilot.py`, `builder/src_py/84d_alerts_engine.py`, `builder/src_py/84f_datamgr.py`, `builder/src_py/90h_ai_core.py`, `builder/src_py/96_vault.py`, `builder/src_py/97_livechart.py`, `builder/src_py/97e_broker_settings.py`, `builder/src_py/98a_paper_core.py`, `builder/src_py/98b_live_feed.py`, `builder/src_py/98c_paper_run.py`, `builder/src_py/98d_jobs_server.py`, `builder/src_py/98de_broker_handler.py`, `builder/src_py/98df_app_handler.py`, `builder/src_py/98e_main.py` | `backend/dashboard_browser.py` |
| `builder/src_py/97e_broker_settings.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/98d_jobs_server.py`, `builder/src_py/98de_broker_handler.py` | `backend/test_broker_profile.py` |
| `builder/src_py/98a_paper_core.py` | GB-10-02, GB-10-05 | partial / audit | `builder/make.py`, `builder/src_py/98aa_replay_recovery.py`, `builder/src_py/98c_paper_run.py`, `builder/src_py/98d_jobs_server.py` | `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py`, `builder/tests/test_option_liquidity.py` |
| `builder/src_py/98aa_replay_recovery.py` | GB-10-04 | partial / audit | `builder/make.py`, `builder/src_py/98a_paper_core.py`, `builder/src_py/98c_paper_run.py`, `builder/src_py/98e_main.py` | `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_option_liquidity.py`, `builder/tests/test_replay_restart.py` |
| `builder/src_py/98b_live_feed.py` | GB-06-09, GB-06-11, GB-08-04 | partial / audit | `builder/make.py`, `builder/src_py/97_livechart.py`, `builder/src_py/97e_broker_settings.py`, `builder/src_py/98c_paper_run.py`, `builder/src_py/98d_jobs_server.py` | `builder/tests/test_feed_diagnostic.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_paper_owner.py`, `builder/tests/test_replay_restart.py` |
| `builder/src_py/98c_paper_run.py` | GB-08-03, GB-10-02, GB-10-05, GB-10-07 | partial / audit | `builder/make.py`, `builder/src_py/98aa_replay_recovery.py`, `builder/src_py/98d_jobs_server.py` | `backend/pg_workspace_ci.py`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_paper_owner.py`, `builder/tests/test_replay_restart.py` |
| `builder/src_py/98d_jobs_server.py` | GB-09-01, GB-09-09 | partial / audit | `builder/make.py`, `builder/src_py/98dd_data_center_handler.py` | `backend/dashboard_browser.py` |
| `builder/src_py/98dd_data_center_handler.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/98de_broker_handler.py` | `backend/test_data_center.py` |
| `builder/src_py/98de_broker_handler.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/98df_app_handler.py` | `backend/test_broker_profile.py` |
| `builder/src_py/98df_app_handler.py` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/src_py/98e_main.py` | — |
| `builder/src_py/98e_main.py` | — | existing; acceptance not independently audited | `builder/make.py` | `backend/dashboard_browser.py`, `backend/pg_runtime_ci.py`, `backend/test_alert_evidence.py`, `backend/test_broker_profile.py`, `backend/test_central_sync.py`, `backend/test_chart_reconnect.py`, `backend/test_chart_sessions.py`, `backend/test_credential_vault.py`, `backend/test_data_center.py`, `backend/test_database_inventory.py`, `backend/test_db_first.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_deploy_check.py`, `backend/test_desk_auth.py`, `backend/test_dhan_ingest.py`, `backend/test_dhan_manifest.py`, `backend/test_equity_batch.py`, `backend/test_exchange_sync.py`, `backend/test_gap_recovery.py`, `backend/test_gb_ai.py`, `backend/test_gb_ai_bootstrap.py`, `backend/test_gb_ai_journal.py`, `backend/test_gb_ai_quant.py`, `backend/test_gb_ai_regime.py`, `backend/test_gb_ai_scorecard.py`, `backend/test_gb_ai_structure.py`, `backend/test_gb_ai_validation.py`, `backend/test_gb_ai_walkforward.py`, `backend/test_gb_history_batch.py`, `backend/test_groww_auth.py`, `backend/test_groww_callback.py`, `backend/test_groww_chart_transport.py`, `backend/test_groww_paper_candles.py`, `backend/test_groww_sdk_probe.py`, `backend/test_instrument_research.py`, `backend/test_kotak_scrip_packets.py`, `backend/test_local_start.py`, `backend/test_market_sync.py`, `backend/test_market_workbench.py`, `backend/test_multi_provider.py`, `backend/test_normalize_data.py`, `backend/test_observation_gaps.py`, `backend/test_paper_cost_wiring.py`, `backend/test_paper_integrity.py`, `backend/test_pg_migrate.py`, `backend/test_priority_order_worker.py`, `backend/test_private_desk_start.py`, `backend/test_reference_ingest.py`, `backend/test_reference_integration.py`, `backend/test_research_risk.py`, `backend/test_routing_preferences.py`, `backend/test_shareholding_ingest.py`, `backend/test_strategy_recovery.py`, `backend/test_tick_journal.py`, `backend/test_transaction_cost.py`, `builder/tests/test_auth_foundation.py`, `builder/tests/test_option_liquidity.py`, `builder/tests/test_payoff_workspace.py` |
| `builder/tests/test_auth_foundation.py` | GB-07-08 | test / evidence; not implementation | — | — |
| `builder/tests/test_case_entry_window.py` | GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07, GB-08-08, GB-09-01, GB-09-02, GB-09-03, GB-10-07 | test / evidence; not implementation | — | — |
| `builder/tests/test_confirmed_basket_review.py` | GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07, GB-08-08, GB-09-01, GB-09-02, GB-09-03, GB-10-02, GB-10-05, GB-10-06, GB-10-07, GB-10-09 | test / evidence; not implementation | — | — |
| `builder/tests/test_confirmed_condition_review.py` | GB-10-02, GB-10-05, GB-10-06, GB-10-07, GB-10-09 | test / evidence; not implementation | — | — |
| `builder/tests/test_confirmed_target_replay.py` | GB-08-01, GB-08-05, GB-08-06, GB-08-07, GB-09-01 | test / evidence; not implementation | — | — |
| `builder/tests/test_feed_diagnostic.py` | GB-06-09, GB-06-11, GB-08-04 | test / evidence; not implementation | — | — |
| `builder/tests/test_groww_paper_runtime.py` | GB-06-05, GB-06-06, GB-06-09, GB-06-10, GB-06-11, GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07, GB-08-08, GB-09-01, GB-09-02, GB-09-03, GB-09-07, GB-10-02, GB-10-04, GB-10-05, GB-10-07 | test / evidence; not implementation | — | — |
| `builder/tests/test_initial_live_entry_review.py` | GB-06-05, GB-06-06, GB-06-10, GB-08-07, GB-08-08, GB-09-01, GB-09-07, GB-10-02, GB-10-05, GB-10-06, GB-10-07, GB-10-09 | test / evidence; not implementation | — | — |
| `builder/tests/test_master_key.py` | GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-07-08, GB-13-02 | test / evidence; not implementation | — | — |
| `builder/tests/test_option_liquidity.py` | GB-09-01, GB-10-02, GB-10-04, GB-10-05 | test / evidence; not implementation | — | — |
| `builder/tests/test_paper_owner.py` | GB-06-09, GB-06-11, GB-08-03, GB-08-04, GB-10-02, GB-10-05, GB-10-07 | test / evidence; not implementation | — | — |
| `builder/tests/test_payoff_workspace.py` | GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07, GB-08-08, GB-09-01, GB-09-02, GB-09-03, GB-10-07 | test / evidence; not implementation | — | — |
| `builder/tests/test_replay_restart.py` | GB-06-09, GB-06-11, GB-08-03, GB-08-04, GB-09-01, GB-10-02, GB-10-04, GB-10-05, GB-10-07 | test / evidence; not implementation | — | — |
| `builder/ui.html` | — | generated; rebuild only | — | — |
| `builder/ui/assets/ai_head.webp` | — | existing; acceptance not independently audited | — | — |
| `builder/ui/assets/bull_head.webp` | — | existing; acceptance not independently audited | — | — |
| `builder/ui/assets/hero.webp` | — | existing; acceptance not independently audited | — | — |
| `builder/ui/assets/hero_bull.webp` | — | existing; acceptance not independently audited | — | — |
| `builder/ui/assets/logo_full.webp` | — | existing; acceptance not independently audited | — | — |
| `builder/ui/css/10_base.css` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/css/90_theme.css` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/css/92_market.css` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/css/95_system.css` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/css/96_art.css` | GB-06-02, GB-06-08, GB-13-03 | partial / audit | `builder/make.py` | — |
| `builder/ui/css/97_art_img.css` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/css/98_pro.css` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/index.html` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/js/00_core.js` | GB-13-04 | partial / audit | `builder/make.py`, `builder/ui/js/10_build.js`, `builder/ui/js/20_jobs.js`, `builder/ui/js/30_results.js`, `builder/ui/js/31_results_tabs.js`, `builder/ui/js/32_analytics.js`, `builder/ui/js/34_tradechart.js`, `builder/ui/js/40_tune.js`, `builder/ui/js/45_library.js`, `builder/ui/js/47_data.js`, `builder/ui/js/47a_data_manager.js`, `builder/ui/js/47b_data_center.js`, `builder/ui/js/48_tune_viz.js`, `builder/ui/js/50_sell_lab.js`, `builder/ui/js/52_mkt_common.js`, `builder/ui/js/54_scanner.js`, `builder/ui/js/56_mchart.js`, `builder/ui/js/58_intel.js`, `builder/ui/js/60_ai.js`, `builder/ui/js/60_fund.js`, `builder/ui/js/61_ai_v4.js`, `builder/ui/js/62_portana.js`, `builder/ui/js/64_screenai.js`, `builder/ui/js/65_ai_inline.js`, `builder/ui/js/70_paper.js`, `builder/ui/js/72_paper_page.js`, `builder/ui/js/75_tabs.js`, `builder/ui/js/76_shell.js`, `builder/ui/js/80_livechart.js`, `builder/ui/js/85_home.js`, `builder/ui/js/88_profile.js`, `builder/ui/js/89_alerts.js`, `builder/ui/js/91_settings.js`, `builder/ui/js/91a_broker_data_settings.js`, `builder/ui/js/92_profilepage.js`, `builder/ui/js/93_stock.js`, `builder/ui/js/98_app.js`, `builder/ui/js/99_init.js` | `backend/test_broker_settings_ui.js` |
| `builder/ui/js/01_icons.js` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/js/10_build.js` | GB-08-01, GB-08-02, GB-08-03, GB-08-04, GB-08-05, GB-08-06, GB-08-07, GB-08-08 | partial / audit | `builder/make.py`, `builder/ui/js/20_jobs.js`, `builder/ui/js/45_library.js`, `builder/ui/js/48_tune_viz.js`, `builder/ui/js/60_ai.js`, `builder/ui/js/64_screenai.js`, `builder/ui/js/75_tabs.js` | `backend/payoff_browser.py` |
| `builder/ui/js/20_jobs.js` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/ui/js/10_build.js`, `builder/ui/js/30_results.js`, `builder/ui/js/32_analytics.js`, `builder/ui/js/34_tradechart.js`, `builder/ui/js/40_tune.js`, `builder/ui/js/45_library.js`, `builder/ui/js/47_data.js`, `builder/ui/js/47a_data_manager.js`, `builder/ui/js/50_sell_lab.js`, `builder/ui/js/52_mkt_common.js`, `builder/ui/js/60_ai.js`, `builder/ui/js/61_ai_v4.js`, `builder/ui/js/64_screenai.js`, `builder/ui/js/65_ai_inline.js`, `builder/ui/js/70_paper.js`, `builder/ui/js/75_tabs.js`, `builder/ui/js/76_shell.js`, `builder/ui/js/80_livechart.js`, `builder/ui/js/88_profile.js`, `builder/ui/js/89_alerts.js`, `builder/ui/js/91_settings.js`, `builder/ui/js/91a_broker_data_settings.js`, `builder/ui/js/92_profilepage.js`, `builder/ui/js/99_init.js` | `backend/lab_artifacts_browser.py`, `backend/lab_market_workbench_browser.py`, `backend/pg_workspace_browser.py`, `backend/test_alert_evidence.py` |
| `builder/ui/js/30_results.js` | GB-09-02, GB-09-07, GB-09-09 | partial / audit | `builder/make.py`, `builder/ui/js/34_tradechart.js`, `builder/ui/js/75_tabs.js` | `backend/dashboard_browser.py` |
| `builder/ui/js/31_results_tabs.js` | GB-09-09 | partial / audit | `builder/make.py`, `builder/ui/js/30_results.js` | — |
| `builder/ui/js/32_analytics.js` | GB-09-02, GB-09-03, GB-09-08 | partial / audit | `builder/make.py`, `builder/ui/js/30_results.js` | — |
| `builder/ui/js/34_tradechart.js` | GB-06-05, GB-06-06, GB-06-10, GB-08-08, GB-09-07 | partial / audit | `builder/make.py`, `builder/ui/js/30_results.js`, `builder/ui/js/32_analytics.js`, `builder/ui/js/45_library.js`, `builder/ui/js/50_sell_lab.js`, `builder/ui/js/52_mkt_common.js`, `builder/ui/js/60_ai.js`, `builder/ui/js/75_tabs.js`, `builder/ui/js/80_livechart.js` | `backend/payoff_browser.py`, `backend/test_dhan_manifest.py`, `backend/test_payoff_workspace_ui.js`, `builder/tests/test_groww_paper_runtime.py`, `builder/tests/test_initial_live_entry_review.py` |
| `builder/ui/js/40_tune.js` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/ui/js/75_tabs.js` | — |
| `builder/ui/js/45_library.js` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/ui/js/10_build.js`, `builder/ui/js/20_jobs.js`, `builder/ui/js/75_tabs.js` | — |
| `builder/ui/js/47_data.js` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/ui/js/47a_data_manager.js` | — |
| `builder/ui/js/47a_data_manager.js` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/ui/js/20_jobs.js` | `backend/test_data_center_ui.js` |
| `builder/ui/js/47b_data_center.js` | GB-12-05 | partial / audit | `builder/make.py`, `builder/ui/js/47a_data_manager.js` | `backend/test_data_center_ui.js` |
| `builder/ui/js/48_tune_viz.js` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/ui/js/54_scanner.js`, `builder/ui/js/58_intel.js`, `builder/ui/js/60_fund.js`, `builder/ui/js/62_portana.js`, `builder/ui/js/64_screenai.js`, `builder/ui/js/65_ai_inline.js`, `builder/ui/js/88_profile.js`, `builder/ui/js/89_alerts.js`, `builder/ui/js/93_stock.js` | — |
| `builder/ui/js/50_sell_lab.js` | GB-05-09, GB-08-02, GB-08-08 | partial / audit | `builder/make.py`, `builder/ui/js/10_build.js`, `builder/ui/js/34_tradechart.js` | `backend/test_payoff_workspace_ui.js` |
| `builder/ui/js/52_mkt_common.js` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/ui/js/47a_data_manager.js`, `builder/ui/js/54_scanner.js`, `builder/ui/js/56_mchart.js`, `builder/ui/js/58_intel.js`, `builder/ui/js/60_fund.js`, `builder/ui/js/62_portana.js`, `builder/ui/js/64_screenai.js`, `builder/ui/js/65_ai_inline.js`, `builder/ui/js/72_paper_page.js`, `builder/ui/js/85_home.js`, `builder/ui/js/89_alerts.js`, `builder/ui/js/93_stock.js` | — |
| `builder/ui/js/54_scanner.js` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/js/56_mchart.js` | GB-04-05, GB-06-03, GB-06-04, GB-06-10 | partial / audit | `builder/make.py`, `builder/ui/js/54_scanner.js`, `builder/ui/js/60_fund.js`, `builder/ui/js/62_portana.js`, `builder/ui/js/72_paper_page.js`, `builder/ui/js/76_shell.js`, `builder/ui/js/85_home.js`, `builder/ui/js/93_stock.js` | — |
| `builder/ui/js/58_intel.js` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/js/60_ai.js` | GB-07-03, GB-07-09 | partial / audit | `builder/make.py`, `builder/ui/js/64_screenai.js` | — |
| `builder/ui/js/60_fund.js` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/js/61_ai_v4.js` | GB-07-01, GB-07-09 | partial / audit | `builder/make.py`, `builder/ui/js/60_ai.js`, `builder/ui/js/64_screenai.js` | — |
| `builder/ui/js/62_portana.js` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/js/64_screenai.js` | GB-07-05, GB-07-06 | partial / audit | `builder/make.py`, `builder/ui/js/54_scanner.js`, `builder/ui/js/61_ai_v4.js`, `builder/ui/js/65_ai_inline.js`, `builder/ui/js/76_shell.js`, `builder/ui/js/85_home.js` | `backend/dashboard_browser.py` |
| `builder/ui/js/65_ai_inline.js` | GB-06-07, GB-07-03, GB-07-05 | partial / audit | `builder/make.py`, `builder/ui/js/54_scanner.js`, `builder/ui/js/60_fund.js`, `builder/ui/js/62_portana.js`, `builder/ui/js/72_paper_page.js`, `builder/ui/js/93_stock.js` | — |
| `builder/ui/js/70_paper.js` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/ui/js/72_paper_page.js` | — |
| `builder/ui/js/72_paper_page.js` | GB-06-06, GB-10-09, GB-10-10 | partial / audit | `builder/make.py`, `builder/ui/js/47a_data_manager.js`, `builder/ui/js/64_screenai.js` | — |
| `builder/ui/js/75_tabs.js` | GB-13-01, GB-13-02, GB-13-05 | partial / audit | `builder/make.py`, `builder/ui/js/20_jobs.js`, `builder/ui/js/45_library.js`, `builder/ui/js/48_tune_viz.js`, `builder/ui/js/56_mchart.js`, `builder/ui/js/60_ai.js`, `builder/ui/js/64_screenai.js`, `builder/ui/js/65_ai_inline.js`, `builder/ui/js/76_shell.js`, `builder/ui/js/85_home.js`, `builder/ui/js/88_profile.js`, `builder/ui/js/89_alerts.js`, `builder/ui/js/92_profilepage.js`, `builder/ui/js/93_stock.js`, `builder/ui/js/98_app.js`, `builder/ui/js/99_init.js` | `backend/dashboard_browser.py` |
| `builder/ui/js/76_shell.js` | GB-13-01, GB-13-02, GB-13-03, GB-13-04 | partial / audit | `builder/make.py`, `builder/ui/js/75_tabs.js`, `builder/ui/js/99_init.js` | — |
| `builder/ui/js/80_livechart.js` | GB-06-01, GB-06-02, GB-06-04, GB-06-08, GB-06-10, GB-06-11, GB-06-12, GB-06-13, GB-13-02 | partial / audit | `builder/make.py`, `builder/ui/js/54_scanner.js`, `builder/ui/js/56_mchart.js`, `builder/ui/js/58_intel.js`, `builder/ui/js/60_ai.js`, `builder/ui/js/62_portana.js`, `builder/ui/js/70_paper.js`, `builder/ui/js/72_paper_page.js`, `builder/ui/js/85_home.js`, `builder/ui/js/93_stock.js` | `backend/dashboard_browser.py`, `backend/pg_workspace_browser.py`, `backend/test_broker_profile.py`, `backend/test_chart_sessions.py`, `backend/test_data_center.py`, `backend/test_dedicated_feed_worker.py`, `backend/test_feed_failover.py`, `backend/test_kotak_index_stream.py`, `backend/test_live_reconciliation.py`, `backend/test_live_tick_cache.py`, `backend/test_market_data_engine.py`, `backend/test_priority_order_worker.py`, `backend/test_private_builder.py`, `backend/test_strategy_dispatch.py`, `builder/tests/test_master_key.py` |
| `builder/ui/js/85_home.js` | GB-02-01 | partial / audit | `builder/make.py`, `builder/ui/js/54_scanner.js`, `builder/ui/js/56_mchart.js`, `builder/ui/js/62_portana.js`, `builder/ui/js/72_paper_page.js`, `builder/ui/js/93_stock.js`, `builder/ui/js/98_app.js`, `builder/ui/js/99_init.js` | `backend/dashboard_browser.py` |
| `builder/ui/js/88_profile.js` | GB-11-01, GB-12-02 | partial / audit | `builder/make.py`, `builder/ui/js/60_ai.js`, `builder/ui/js/61_ai_v4.js`, `builder/ui/js/62_portana.js`, `builder/ui/js/64_screenai.js`, `builder/ui/js/70_paper.js`, `builder/ui/js/72_paper_page.js`, `builder/ui/js/89_alerts.js`, `builder/ui/js/91_settings.js`, `builder/ui/js/91a_broker_data_settings.js`, `builder/ui/js/92_profilepage.js`, `builder/ui/js/99_init.js` | — |
| `builder/ui/js/88a_broker_fields.js` | GB-11-01 | partial / audit | `builder/make.py` | `backend/test_broker_settings_ui.js` |
| `builder/ui/js/89_alerts.js` | GB-14-03, GB-14-06, GB-15-03, GB-16-11 | partial / audit | `builder/make.py` | — |
| `builder/ui/js/91_settings.js` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/ui/js/91a_broker_data_settings.js` | `backend/test_broker_settings_ui.js` |
| `builder/ui/js/91a_broker_data_settings.js` | GB-11-01 | partial / audit | `builder/make.py`, `builder/ui/js/91_settings.js` | `backend/test_broker_settings_ui.js` |
| `builder/ui/js/92_profilepage.js` | GB-12-02 | partial / audit | `builder/make.py` | — |
| `builder/ui/js/93_stock.js` | — | existing; acceptance not independently audited | `builder/make.py` | — |
| `builder/ui/js/98_app.js` | — | existing; acceptance not independently audited | `builder/make.py`, `builder/ui/js/76_shell.js` | `backend/dashboard_browser.py` |
| `builder/ui/js/99_init.js` | GB-13-05 | partial / audit | `builder/make.py` | — |
| `docs/INTEGRATION_V4.md` | — | existing; acceptance not independently audited | — | — |
| `docs/adr/001-postgresql.md` | — | existing; acceptance not independently audited | — | — |
| `docs/adr/002-runtime-vault.md` | — | existing; acceptance not independently audited | — | — |
| `docs/adr/003-pg-identity.md` | — | existing; acceptance not independently audited | — | — |
| `docs/adr/004-legacy-import-admin.md` | — | existing; acceptance not independently audited | — | — |
| `docs/adr/005-history-migration.md` | — | existing; acceptance not independently audited | — | — |
| `docs/adr/006-operational-workspace.md` | — | existing; acceptance not independently audited | — | — |
| `docs/adr/007-central-market.md` | — | existing; acceptance not independently audited | — | — |
| `flutter_app/README.md` | — | existing; acceptance not independently audited | — | — |
| `flutter_app/android_src/BuilderActivity.kt` | — | existing; acceptance not independently audited | — | — |
| `flutter_app/android_src/MainActivity.kt` | GB-14-04 | partial / audit | — | — |
| `flutter_app/android_src/SecureDeskActivity.kt` | — | existing; acceptance not independently audited | — | — |
| `flutter_app/build.sh` | GB-13-07 | partial / audit | — | — |
| `flutter_app/lib/builder_launcher.dart` | GB-13-07 | partial / audit | — | — |
| `flutter_app/lib/local_api.dart` | GB-13-07 | partial / audit | — | — |
| `flutter_app/lib/main.dart` | GB-13-03, GB-13-07, GB-14-04, GB-16-12 | partial / audit | — | — |
| `flutter_app/network_security_config.xml` | — | existing; acceptance not independently audited | — | — |
| `flutter_app/test/widget_test.dart` | — | existing; acceptance not independently audited | — | — |
| `flutter_app/tool/check_api.dart` | — | existing; acceptance not independently audited | — | — |

## Orphan and duplicate disposition review

An import count of zero from the supplied FILE_MAP is not proof of an orphan. Flat compatibility imports are resolved to their canonical module above. Preserve these paths until dynamic entry points, generated Builder imports, tests and API route binding are reviewed.

- `backend/gb_backend/ai/gb_ai.py` — canonical survivor; static callers: `backend/gb_ai.py`, `backend/gb_backend/database/pg_market.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/ai/gb_ai_bootstrap.py` — canonical survivor; static callers: `backend/gb_ai_bootstrap.py`, `backend/gb_backend/ai/gb_ai_walkforward.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/ai/gb_ai_journal.py` — canonical survivor; static callers: `backend/gb_ai_journal.py`, `backend/gb_backend/database/pg_market.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/ai/gb_ai_scorecard.py` — canonical survivor; static callers: `backend/gb_ai_scorecard.py`, `backend/gb_backend/database/pg_market.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/ai/gb_ai_validation.py` — canonical survivor; static callers: `backend/gb_ai_validation.py`, `backend/gb_backend/ai/gb_ai.py`, `backend/gb_backend/ai/gb_ai_journal.py`, `backend/gb_backend/ai/gb_ai_walkforward.py`, `backend/gb_backend/database/pg_market.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/ai/gb_ai_walkforward.py` — canonical survivor; static callers: `backend/gb_ai_walkforward.py`, `backend/gb_backend/ai/gb_ai.py`, `backend/gb_backend/database/pg_market.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/common/broker_router.py` — canonical survivor; static callers: `backend/broker_router.py`, `backend/exchange_eod.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/common/broker_session_policy.py` — canonical survivor; static callers: `backend/broker_session_policy.py`, `backend/gb_backend/brokers/groww/groww_session_cache.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/common/routing_preferences.py` — canonical survivor; static callers: `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/web/desk_identity_api.py`, `backend/gb_backend/workspace/shared.py`, `backend/routing_preferences.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/dhan/dhan_manifest.py` — canonical survivor; static callers: `backend/dhan_manifest.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/groww/groww_auth.py` — canonical survivor; static callers: `backend/gb_backend/brokers/groww/groww_readonly.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_auth.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/groww/groww_builder_feed.py` — canonical survivor; static callers: `backend/gb_backend/workspace/shared.py`, `backend/groww_builder_feed.py`, `builder/algo_builder.py`, `builder/src_py/98b_live_feed.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/groww/groww_callback.py` — canonical survivor; static callers: `backend/gb_backend/market_data/market_data_engine.py`, `backend/groww_callback.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/groww/groww_chart_transport.py` — canonical survivor; static callers: `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_chart_transport.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/groww/groww_instruments.py` — canonical survivor; static callers: `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_instruments.py`, `builder/algo_builder.py`, `builder/src_py/98b_live_feed.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/groww/groww_market_window.py` — canonical survivor; static callers: `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_market_window.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/groww/groww_paper_mapping.py` — canonical survivor; static callers: `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_paper_mapping.py`, `builder/algo_builder.py`, `builder/src_py/98b_live_feed.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/groww/groww_quotes.py` — canonical survivor; static callers: `backend/gb_backend/ai/lab_analytics.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/workspace/groww.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_quotes.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/groww/groww_sdk_probe.py` — canonical survivor; static callers: `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/brokers/groww/groww_paper_candles.py`, `backend/gb_backend/workspace/groww.py`, `backend/groww_sdk_probe.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/groww/groww_session_cache.py` — canonical survivor; static callers: `backend/gb_backend/database/pg_identity.py`, `backend/groww_session_cache.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/groww/groww_stream.py` — canonical survivor; static callers: `backend/gb_backend/brokers/groww/groww_callback.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/brokers/groww/groww_sdk_probe.py`, `backend/gb_backend/market_data/market_data_engine.py`, `backend/gb_backend/workspace/shared.py`, `backend/groww_stream.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/kotak/kotak_index_stream.py` — canonical survivor; static callers: `backend/kotak_index_stream.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/kotak/kotak_instruments.py` — canonical survivor; static callers: `backend/kotak_instruments.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/kotak/kotak_portfolio_report.py` — canonical survivor; static callers: `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/brokers/kotak/kotak_readonly.py`, `backend/gb_backend/workspace/shared.py`, `backend/kotak_portfolio_report.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/kotak/kotak_quotes.py` — canonical survivor; static callers: `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/gb_backend/workspace/shared.py`, `backend/kotak_quotes.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/kotak/kotak_readonly.py` — canonical survivor; static callers: `backend/gb_backend/brokers/common/native_execution.py`, `backend/gb_backend/brokers/groww/groww_auth.py`, `backend/gb_backend/brokers/groww/groww_builder_feed.py`, `backend/gb_backend/brokers/groww/groww_chart_transport.py`, `backend/gb_backend/brokers/groww/groww_instruments.py`, `backend/gb_backend/brokers/groww/groww_quotes.py`, `backend/gb_backend/brokers/groww/groww_readonly.py`, `backend/gb_backend/brokers/groww/groww_sdk_probe.py`, `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/gb_backend/brokers/kotak/kotak_instruments.py`, `backend/gb_backend/brokers/kotak/kotak_quotes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_backend/workspace/charts.py`, `backend/gb_backend/workspace/shared.py`, `backend/kotak_readonly.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/kotak/kotak_reconcile.py` — canonical survivor; static callers: `backend/gb_backend/brokers/kotak/kotak_readonly.py`, `backend/kotak_reconcile.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/kotak/kotak_scrip_packets.py` — canonical survivor; static callers: `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/kotak_scrip_packets.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/kotak/kotak_sessions.py` — canonical survivor; static callers: `backend/gb_backend/database/pg_identity.py`, `backend/kotak_sessions.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/brokers/upstox/upstox.py` — canonical survivor; static callers: `backend/downloader.py`, `backend/futures.py`, `backend/options.py`, `backend/probe_options.py`, `backend/upstox.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/database/pg_identity.py` — canonical survivor; static callers: `backend/gb_backend/web/pg_identity_api.py`, `backend/legacy_history.py`, `backend/legacy_import.py`, `backend/pg_identity.py`, `backend/pg_workspace_browser.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/database/pg_provision.py` — canonical survivor; static callers: `backend/central_archive_sync.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/reliability/guardian.py`, `backend/gb_backend/reliability/watchdog.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_backend/web/pg_identity_api.py`, `backend/gb_history_batch.py`, `backend/legacy_history.py`, `backend/legacy_import.py`, `backend/pg_provision.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/database/pg_runtime.py` — canonical survivor; static callers: `backend/central_archive_sync.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/database/pg_provision.py`, `backend/gb_backend/reliability/guardian.py`, `backend/gb_history_batch.py`, `backend/pg_runtime.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/execution/order_latency.py` — canonical survivor; static callers: `backend/order_latency.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/legacy/async_tick_writer.py` — canonical survivor; static callers: `backend/async_tick_writer.py`, `backend/gb_backend/brokers/kotak/kotak_index_stream.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/legacy/strategy_recovery.py` — canonical survivor; static callers: `backend/strategy_recovery.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/legacy/tick_journal.py` — canonical survivor; static callers: `backend/gb_backend/legacy/async_tick_writer.py`, `backend/tick_journal.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/market_data/chart_sessions.py` — canonical survivor; static callers: `backend/chart_sessions.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/workspace/shared.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/market_data/dedicated_feed_worker.py` — canonical survivor; static callers: `backend/dedicated_feed_worker.py`, `backend/gb_backend/market_data/feed_failover.py`, `backend/gb_backend/market_data/market_data_engine.py`, `backend/gb_backend/workspace/shared.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/market_data/feed_failover.py` — canonical survivor; static callers: `backend/feed_failover.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/market_data/live_tick_cache.py` — canonical survivor; static callers: `backend/gb_backend/brokers/kotak/kotak_index_stream.py`, `backend/gb_backend/market_data/dedicated_feed_worker.py`, `backend/live_tick_cache.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/market_data/market_data_engine.py` — canonical survivor; static callers: `backend/gb_backend/market_data/chart_sessions.py`, `backend/market_data_engine.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/market_data/observation_gaps.py` — canonical survivor; static callers: `backend/gb_backend/market_data/market_data_engine.py`, `backend/observation_gaps.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/market_data/paper_feed_probe.py` — canonical survivor; static callers: `backend/gb_backend/workspace/shared.py`, `backend/paper_feed_probe.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/security/broker_vault.py` — canonical survivor; static callers: `backend/broker_vault.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/workspace/accounts.py`, `backend/gb_backend/workspace/shared.py`, `backend/pg_workspace_browser.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/security/credential_vault.py` — canonical survivor; static callers: `backend/central_archive_sync.py`, `backend/credential_vault.py`, `backend/gb_backend/brokers/groww/groww_session_cache.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/database/pg_provision.py`, `backend/gb_backend/reliability/guardian.py`, `backend/gb_backend/security/broker_vault.py`, `backend/gb_history_batch.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/security/desk_auth.py` — canonical survivor; static callers: `backend/desk_auth.py`, `backend/gb_backend/brokers/kotak/kotak_sessions.py`, `backend/gb_backend/database/pg_identity.py`, `backend/gb_backend/database/pg_index_minutes.py`, `backend/gb_backend/database/pg_market.py`, `backend/gb_backend/execution/live_dispatch.py`, `backend/gb_backend/execution/live_reconciliation.py`, `backend/gb_backend/execution/pg_order_lifecycle.py`, `backend/gb_backend/strategy/pg_paper_checkpoints.py`, `backend/gb_backend/strategy/pg_paper_start.py`, `backend/gb_backend/strategy/pg_strategy_library.py`, `backend/gb_backend/strategy/revision_review.py`, `backend/gb_backend/web/desk_identity_api.py`, `backend/gb_backend/workspace/run_diagnostics.py`, `backend/gb_backend/workspace/shared.py`, `backend/legacy_history.py`, `backend/legacy_import.py`, `backend/private_builder.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/strategy/strategy_dispatch.py` — canonical survivor; static callers: `backend/gb_backend/market_data/dedicated_feed_worker.py`, `backend/strategy_dispatch.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/web/desk/routes.py` — canonical survivor; static callers: `backend/gb_backend/web/desk_identity_api.py`, `backend/pg_admin_panel.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/web/desk_chart_view.py` — canonical survivor; static callers: `backend/desk_chart_view.py`, `backend/gb_backend/web/desk/routes.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/web/desk_gb_ai.py` — canonical survivor; static callers: `backend/desk_gb_ai.py`, `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/markup.py`, `backend/gb_backend/web/desk/routes.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/web/desk_identity_api.py` — canonical survivor; static callers: `backend/desk_identity_api.py`, `backend/gb_backend/web/pg_identity_api.py`, `backend/pg_workspace_browser.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/web/desk_instrument_view.py` — canonical survivor; static callers: `backend/desk_instrument_view.py`, `backend/gb_backend/web/desk/client.py`, `backend/gb_backend/web/desk/markup.py`, `backend/gb_backend/web/desk/routes.py`. Verify real invocation before deciding wire/delete.
- `backend/gb_backend/web/pg_identity_api.py` — canonical survivor; static callers: `backend/pg_identity_api.py`. Verify real invocation before deciding wire/delete.

Duplicate names: same-name functions are not automatically same semantics. Review actual signature, side effects, scope and parity before merge. The candidates from supplied FILE_MAP are preserved below; no unsafe deletion was performed.

| function | backend | builder |
|--|--|--|
| analyze | ai/gb_ai_regime.py | 50_stats.py |
| analyze | ai/portfolio_positions.py | 50_stats.py |
| analyze | ai/workspace_research.py | 50_stats.py |
| archived | strategy/pg_paper_checkpoints.py | 98aa_replay_recovery.py |
| authenticate | brokers/kotak/kotak_readonly.py | 97a_store_core.py |
| checkpoint | legacy/strategy_recovery.py | 98b_live_feed.py |
| contracts | brokers/groww/groww_builder_feed.py | 98b_live_feed.py |
| has_token | brokers/groww/groww_builder_feed.py | 98b_live_feed.py |
| history | ai/portfolio_benchmark.py | 97_livechart.py |
| option_today | brokers/groww/groww_builder_feed.py | 98b_live_feed.py |
| provision | database/pg_provision.py | 97a_store_core.py |
| recover_bound_paper_run | workspace/trading.py | 98c_paper_run.py |
| restore | execution/priority_order_worker.py | 96_vault.py |
| save_holding | workspace/portfolio.py | 97b_store_sqlite.py |
| save_new | security/credential_vault.py | 96_vault.py |
| spot_today | brokers/groww/groww_builder_feed.py | 98b_live_feed.py |
| start_bound_paper_run | workspace/trading.py | 98c_paper_run.py |

(17 total)

## Remaining blockers

- Complete exact semantic contracts for candidate paths outside A01 and verify prior branch reuse before freezing the full roadmap.
- PostgreSQL local driver/server unavailable; exact candidate-head CI must run.
- Actual provider data coverage and owner broker/device evidence remain separate from code tests.

## A02 — equity and spot coverage, guarded import (owner locked scope)

Acceptance: GB-01-02 Historical equity OHLCV ingestion (Yahoo Finance), full available coverage, provenance and adjusted/unadjusted distinction; GB-01-03 Historical spot/index candles with verified session calendar and gaps; GB-01-10 Daily missing-data detection, incremental fetch, retry, pause/resume and low-storage guard. No verified full archive/live source claim without owner evidence. Existing market_008 keys preserve immutable revisions and adjusted close; independent adjusted OHLC is unavailable. Existing Desk inspector JSON export consumes additional evidence; changing the actual backend Desk table or scheduling a separate repair queue would require files outside the locked scope.

```json work-contract
{
  "batch": "A02",
  "contracts": [
    {
      "file": "backend/equity_ingest.py",
      "items": [
        "GB-01-02",
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "save_prices",
        "sync_equities",
        "retry_history"
      ],
      "behavior": [
        "Guard requests and writes using guardian.",
        "Retry bounded transient errors without filling gaps.",
        "Retain exact request window and separate adjusted close with raw provider basis."
      ],
      "callers_required": [
        {
          "file": "backend/equity_batch.py",
          "scope": "run",
          "reference": "eq.save_prices"
        },
        {
          "file": "backend/gb_backend/database/pg_market.py",
          "scope": "read_plan",
          "reference": "daily_fetch_requests"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::AcquisitionTests.test_fetch_basis_and_request_window",
        "backend/test_reference_coverage.py::AcquisitionTests.test_retry_and_guard"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/database/pg_market.py",
      "items": [
        "GB-01-02",
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "read_plan",
        "apply_plan",
        "_insert_market_observations",
        "daily_request_evidence"
      ],
      "behavior": [
        "Validate immutable source request evidence.",
        "Import exact OHLC and optional adjusted close atomically via canonical importer.",
        "Use receipt scope for exact source request evidence; no invented history."
      ],
      "callers_required": [
        {
          "file": "backend/central_archive_sync.py",
          "scope": "apply",
          "reference": "adapter.apply_plan"
        },
        {
          "file": "backend/gb_backend/database/market_inspector.py",
          "scope": "_read_equities",
          "reference": "daily_request_evidence"
        }
      ],
      "tests_required": [
        "backend/test_central_archive_sync.py::SyncTests.test_daily_basis_exact_revision",
        "backend/test_reference_coverage.py::AcquisitionTests.test_fetch_basis_and_request_window"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/market_data/chart_sessions.py",
      "items": [
        "GB-01-02",
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "reviewed_calendar_day",
        "ChartSessions"
      ],
      "behavior": [
        "Reuse reviewed session grid.",
        "Keep dates outside stored evidence unknown.",
        "Validate status, source and split sessions."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/database/market_inspector.py",
          "scope": "_calendar",
          "reference": "reviewed_calendar_day"
        },
        {
          "file": "backend/equity_ingest.py",
          "scope": "save_prices",
          "reference": "reviewed_calendar_day"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::AcquisitionTests.test_reviewed_gap_types",
        "backend/test_reference_coverage.py::InspectionMathTests.test_split_session_gap_and_outside_observation"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/market_data/observation_gaps.py",
      "items": [
        "GB-01-02",
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "classify_reviewed_gap",
        "ObservationGaps"
      ],
      "behavior": [
        "Report missing and partial only for reviewed sessions.",
        "Preserve unknown calendar, stale and provider-empty as separate states.",
        "Use contiguous half-open ranges with no synthetic bars."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/database/market_inspector.py",
          "scope": "index_day",
          "reference": "classify_reviewed_gap"
        },
        {
          "file": "backend/equity_ingest.py",
          "scope": "save_prices",
          "reference": "classify_reviewed_gap"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::AcquisitionTests.test_reviewed_gap_types",
        "backend/test_reference_coverage.py::InspectionMathTests.test_split_session_gap_and_outside_observation",
        "backend/test_reference_coverage.py::InspectionMathTests.test_unknown_calendar_and_membership_not_missing"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/database/market_inspector.py",
      "items": [
        "GB-01-02",
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "equity_report",
        "index_day",
        "_read_equities"
      ],
      "behavior": [
        "Read canonical PostgreSQL only.",
        "Expose per-day basis, separate adjusted close, exact request evidence and typed gaps.",
        "Never label missing membership or calendar as a verified gap."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/database/pg_market.py",
          "scope": "MarketMixin.market_inspection",
          "reference": "inspect("
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::AcquisitionTests.test_reviewed_gap_types",
        "backend/test_reference_coverage.py::InspectionMathTests.test_split_session_gap_and_outside_observation",
        "backend/test_reference_coverage.py::InspectionMathTests.test_unknown_calendar_and_membership_not_missing"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/central_archive_sync.py",
      "items": [
        "GB-01-02",
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "cycle",
        "restore_checkpoint",
        "step_plan"
      ],
      "behavior": [
        "Use shared guard.",
        "Write next cursor into durable PostgreSQL receipts before local checkpoint.",
        "Recover latest per-lane state on restart without relying on local file."
      ],
      "callers_required": [
        {
          "file": "backend/central_archive_sync.py",
          "scope": "main",
          "reference": "restore_checkpoint"
        },
        {
          "file": "backend/central_archive_sync.py",
          "scope": "main",
          "reference": "cycle("
        }
      ],
      "tests_required": [
        "backend/test_central_archive_sync.py::SyncTests.test_pause_and_low_storage_before_and_after_plan",
        "backend/test_central_archive_sync.py::SyncTests.test_postgres_checkpoint_resume",
        "backend/test_central_archive_sync.py::SyncTests.test_rotation_and_cursor_advances_after_durable_receipt"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/reliability/guardian.py",
      "items": [
        "GB-01-02",
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "ingestion_guard",
        "disk_probe"
      ],
      "behavior": [
        "Check pause flags and all configured volumes.",
        "Fail closed if storage cannot be measured.",
        "Return explicit pause/low-storage reason."
      ],
      "callers_required": [
        {
          "file": "backend/equity_ingest.py",
          "scope": "save_prices",
          "reference": "ingestion_guard"
        },
        {
          "file": "backend/central_archive_sync.py",
          "scope": "cycle",
          "reference": "ingestion_guard"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::AcquisitionTests.test_retry_and_guard",
        "backend/test_central_archive_sync.py::SyncTests.test_pause_and_low_storage_before_and_after_plan"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/test_reference_coverage.py",
      "items": [
        "GB-01-02",
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "AcquisitionTests.test_fetch_basis_and_request_window",
        "AcquisitionTests.test_retry_and_guard",
        "AcquisitionTests.test_reviewed_gap_types"
      ],
      "behavior": [
        "Use controlled provider frames.",
        "Assert retries and no writes on stop.",
        "Assert reviewed split session and unknown evidence semantics."
      ],
      "callers_required": [
        {
          "file": ".github/workflows/data-tests.yml",
          "scope": "module",
          "reference": "python -m unittest discover -s backend"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::AcquisitionTests.test_fetch_basis_and_request_window",
        "backend/test_reference_coverage.py::AcquisitionTests.test_retry_and_guard",
        "backend/test_reference_coverage.py::AcquisitionTests.test_reviewed_gap_types"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/pg_market_ci.py",
      "items": [
        "GB-01-02",
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "exercise_market"
      ],
      "behavior": [
        "Exercise canonical import and exact basis against disposable PostgreSQL.",
        "Assert request metadata is retrieved from PostgreSQL, not local cache.",
        "Retain idempotency and unknown legacy behavior."
      ],
      "callers_required": [
        {
          "file": "backend/pg_runtime_ci.py",
          "scope": "main",
          "reference": "exercise_market("
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::AcquisitionTests.test_fetch_basis_and_request_window",
        "backend/test_central_archive_sync.py::SyncTests.test_daily_basis_exact_revision"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/test_central_archive_sync.py",
      "items": [
        "GB-01-02",
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "SyncTests.test_daily_basis_exact_revision",
        "SyncTests.test_postgres_checkpoint_resume"
      ],
      "behavior": [
        "Test source revisions and exact basis.",
        "Test recovery of committed cursor and lost local checkpoint.",
        "Retain receipt failure and guard regressions."
      ],
      "callers_required": [
        {
          "file": ".github/workflows/data-tests.yml",
          "scope": "module",
          "reference": "python -m unittest discover -s backend"
        }
      ],
      "tests_required": [
        "backend/test_central_archive_sync.py::SyncTests.test_daily_basis_exact_revision",
        "backend/test_central_archive_sync.py::SyncTests.test_postgres_checkpoint_resume",
        "backend/test_central_archive_sync.py::SyncTests.test_pause_and_low_storage_before_and_after_plan",
        "backend/test_central_archive_sync.py::SyncTests.test_rotation_and_cursor_advances_after_durable_receipt"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    }
  ]
}
```


## A03-CALENDAR-SCHEMA — GB-01-03 / GB-01-10

Exact GB-01-03 acceptance: Historical spot/index candles with verified session calendar and gaps.
Exact GB-01-10 acceptance: Daily missing-data detection, incremental fetch, retry, pause/resume and low-storage guard.
Clause mapping: historical spot/index candles — existing A02 acquisition and immutable import; verified session calendar — official data and source provenance tests; gaps — exact reviewed grid and authenticated inspector; missing-data guard — existing archive worker lock and bounded guarded loader. Full historical coverage and actual provider data are not asserted by these contracts.

```json work-contract
{
  "batch": "A03-CALENDAR-SCHEMA",
  "contracts": [
    {
      "file": "backend/tools/file_gate.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "read_batches",
        "check"
      ],
      "behavior": [
        "Retain exact changed-path, caller and named-test enforcement.",
        "Allow a new batch to revisit a historically completed file.",
        "Reject duplicate paths within the same batch."
      ],
      "callers_required": [
        {
          "file": "backend/tools/file_gate.py",
          "scope": "main",
          "reference": "read_batches(ROOT)"
        }
      ],
      "tests_required": [
        "backend/tools/file_gate.py::GateTests.test_historical_file_revisit_not_duplicate_in_batch"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/pg_migrate.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "HEADS",
        "migrate"
      ],
      "behavior": [
        "Advance market head to the additive reviewed calendar provenance revision.",
        "Reject schema drift at migration and runtime checkout.",
        "Keep the core migration head unchanged."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/database/pg_runtime.py",
          "scope": "RuntimePool.__init__",
          "reference": "HEADS"
        }
      ],
      "tests_required": [
        "backend/test_pg_migrate.py::Tests.test_revision_heads",
        "backend/test_pg_migrate.py::Tests.test_runtime_schema_acl_migrations"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/pg_migrations/market/versions/010_calendar_provenance.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "upgrade",
        "downgrade",
        "revision"
      ],
      "behavior": [
        "Persist reviewed source retrieval timestamp, source URL and validity interval without rewriting old sessions.",
        "Foreign key ties source evidence to the exact calendar identity.",
        "Only ingest may insert; reader only selects."
      ],
      "callers_required": [
        {
          "file": "backend/pg_migrate.py",
          "scope": "module",
          "reference": "market_010"
        }
      ],
      "tests_required": [
        "backend/test_pg_migrate.py::Tests.test_runtime_schema_acl_migrations"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/test_pg_migrate.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "Tests.test_runtime_schema_acl_migrations"
      ],
      "behavior": [
        "Check the new migration chain.",
        "Check exact source evidence linkage.",
        "Check append-only grants."
      ],
      "callers_required": [
        {
          "file": ".github/workflows/data-tests.yml",
          "scope": "module",
          "reference": "python -m unittest discover -s backend"
        }
      ],
      "tests_required": [
        "backend/test_pg_migrate.py::Tests.test_runtime_schema_acl_migrations"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/reference_data/nse_reviewed_sessions.csv",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "literal:MSD60677.pdf",
        "literal:CMTR72349.pdf",
        "literal:FAOP71777.pdf",
        "literal:FETCHED_AT"
      ],
      "behavior": [
        "Transcribe exact official normal-market session dates and times.",
        "Store circular URL, actual retrieval time and validity range.",
        "Do not infer any unlisted date from the weekday."
      ],
      "callers_required": [
        {
          "file": "backend/reference_ingest.py",
          "scope": "main",
          "reference": "reference_data/nse_reviewed_sessions.csv"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_circular_source_plan"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/reference_ingest.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "parse_sessions",
        "import_sessions",
        "load_official_calendar",
        "main"
      ],
      "behavior": [
        "Reuse one strict session parser for local cache and canonical source plans.",
        "Explicit central loader imports reviewed, completed dates only.",
        "Bound source file size and guard PostgreSQL writes; preserve conflicting legacy evidence."
      ],
      "callers_required": [
        {
          "file": "backend/reference_ingest.py",
          "scope": "main",
          "reference": "load_official_calendar"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_circular_source_plan",
        "backend/test_reference_coverage.py::ReferencePlanTests.test_calendar_loader_guard"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/database/reference_plans.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "official_calendar_plans",
        "calendar_source_review",
        "session_row"
      ],
      "behavior": [
        "Exact official-source validity and fetch time are validated, not inferred.",
        "Split special sessions preserved as distinct normal-market spans.",
        "Calendar plans only include completed reviewed dates within the declared source validity."
      ],
      "callers_required": [
        {
          "file": "backend/reference_ingest.py",
          "scope": "load_official_calendar",
          "reference": "official_calendar_plans"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_circular_source_plan",
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_circular_rejects_invalid_provenance"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/database/reference_store.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "apply_reference",
        "_write_calendar_sources",
        "_verify_plan"
      ],
      "behavior": [
        "Verify official-source metadata against the immutable reviewed rows.",
        "Attach source evidence atomically with the existing importer, including previously imported matching dates.",
        "No overwrite, replay idempotency and conflicting source rejection."
      ],
      "callers_required": [
        {
          "file": "backend/reference_ingest.py",
          "scope": "load_official_calendar",
          "reference": "apply_reference"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_circular_source_plan",
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_circular_rejects_invalid_provenance"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/test_reference_coverage.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "ReferencePlanTests.test_official_circular_source_plan",
        "ReferencePlanTests.test_official_circular_rejects_invalid_provenance",
        "ReferencePlanTests.test_calendar_loader_guard"
      ],
      "behavior": [
        "Test official weekday closure and Saturday split session, unknown year and invalid metadata.",
        "Verify stop before central write.",
        "Assert exact gap classifications and timezone boundaries without filling prices."
      ],
      "callers_required": [
        {
          "file": ".github/workflows/data-tests.yml",
          "scope": "module",
          "reference": "python -m unittest discover -s backend"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_circular_source_plan",
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_circular_rejects_invalid_provenance",
        "backend/test_reference_coverage.py::ReferencePlanTests.test_calendar_loader_guard",
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_calendar_gap_boundaries"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/market_data/chart_sessions.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "reviewed_calendar_day"
      ],
      "behavior": [
        "Validate source review and exact calendar digest.",
        "Preserve source retrieval timestamp and validity range in the consumer.",
        "Unknown calendar has no provenance or inferred sessions."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/database/market_inspector.py",
          "scope": "_calendar",
          "reference": "reviewed_calendar_day"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_calendar_gap_boundaries"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    }
  ]
}
```


## A03-CALENDAR-CONSUMER — GB-01-03 / GB-01-10

Exact GB-01-03 acceptance: Historical spot/index candles with verified session calendar and gaps.
Exact GB-01-10 acceptance: Daily missing-data detection, incremental fetch, retry, pause/resume and low-storage guard.
Clause mapping: historical spot/index candles — existing A02 acquisition and immutable import; verified session calendar — official data and source provenance tests; gaps — exact reviewed grid and authenticated inspector; missing-data guard — existing archive worker lock and bounded guarded loader. Full historical coverage and actual provider data are not asserted by these contracts.

```json work-contract
{
  "batch": "A03-CALENDAR-CONSUMER",
  "contracts": [
    {
      "file": "backend/central_archive_sync.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "main",
        "cycle"
      ],
      "behavior": [
        "Use the existing worker and bulk locks.",
        "Load completed bundled official evidence through canonical PostgreSQL loader.",
        "Respect pause and both storage volumes before each plan."
      ],
      "callers_required": [
        {
          "file": "backend/central_archive_sync.py",
          "scope": "module",
          "reference": "main()"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::ReferencePlanTests.test_calendar_loader_guard"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/database/market_inspector.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "calendar_rows",
        "index_day",
        "equity_report"
      ],
      "behavior": [
        "Read source review from PostgreSQL alongside immutable calendar rows.",
        "Present missing, partial, provider-empty and unknown without weekday assumptions.",
        "Preserve source and validity for existing authorized inspector."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/database/pg_market.py",
          "scope": "MarketMixin.market_inspection",
          "reference": "inspect("
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_calendar_gap_boundaries"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/web/desk/market_inspector_view.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "literal:Reviewed at",
        "literal:Source validity"
      ],
      "behavior": [
        "Show source URL and reviewed timestamp.",
        "Show source validity without equating it to complete archive coverage.",
        "Keep the existing owner-only request and export."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/web/desk/client.py",
          "scope": "module",
          "reference": "market_inspector_view"
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_calendar_gap_boundaries"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/pg_reference_ci.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "exercise_a03_calendar"
      ],
      "behavior": [
        "Import actual bundled circular rows using the production loader with disposable PostgreSQL.",
        "Verify idempotency, immutable source evidence, no unknown dates synthesized.",
        "Exercise authenticated inspector calendar/gap results and reader mutation denial."
      ],
      "callers_required": [
        {
          "file": "backend/pg_runtime_ci.py",
          "scope": "main",
          "reference": "exercise_a03_calendar("
        }
      ],
      "tests_required": [
        "backend/test_reference_coverage.py::ReferencePlanTests.test_official_circular_source_plan"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/pg_runtime_ci.py",
      "items": [
        "GB-01-03",
        "GB-01-10"
      ],
      "symbols_required": [
        "main"
      ],
      "behavior": [
        "Execute the A03 calendar PostgreSQL integration.",
        "Retain existing role isolation and migration tests.",
        "Run the existing browser integration after reference validation."
      ],
      "callers_required": [
        {
          "file": ".github/workflows/data-tests.yml",
          "scope": "module",
          "reference": "pg_runtime_ci.py"
        }
      ],
      "tests_required": [
        "backend/test_pg_migrate.py::Tests.test_revision_heads"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    }
  ]
}
```


## A03-FINANCIAL-CUTOFF — GB-01-06 / GB-01-07

Exact GB-01-06 acceptance: Financial statements: income, balance sheet and cash flow with filing dates.
Exact GB-01-07 acceptance: Fundamentals, valuation ratios and historical shareholding filings.
Scope: prevent future evidence in completed-day reads; publication-date completeness requires separately sourced exchange filings and remains open.

```json work-contract
{
  "batch": "A03-FINANCIAL-CUTOFF",
  "contracts": [
    {
      "file": "backend/gb_backend/database/financial_facts.py",
      "items": [
        "GB-01-06",
        "GB-01-07"
      ],
      "symbols_required": [
        "financial_cutoff",
        "latest_facts",
        "research_history"
      ],
      "behavior": [
        "Apply completed IST day cutoff to publication, period and acquisition timestamps.",
        "Exclude undated statement and ownership facts from historical filing-qualified reads.",
        "Retain unknown publication dates explicitly for current and ratio observations."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/database/pg_market.py",
          "scope": "MarketMixin.instrument_research",
          "reference": "financial_facts.latest_facts"
        }
      ],
      "tests_required": [
        "backend/test_market_workbench.py::MarketWorkbenchTests.test_financial_asof_cutoff"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/database/pg_market.py",
      "items": [
        "GB-01-06",
        "GB-01-07"
      ],
      "symbols_required": [
        "MarketMixin.lab_financial_history",
        "MarketMixin.instrument_research"
      ],
      "behavior": [
        "Use the same cutoff for bars and financial facts.",
        "Authenticate and recheck authorization for financial history.",
        "Echo the requested completed IST day."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/web/desk_identity_api.py",
          "scope": "module",
          "reference": "lab_financial_history"
        }
      ],
      "tests_required": [
        "backend/test_market_workbench.py::MarketWorkbenchTests.test_financial_asof_cutoff"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/web/desk_identity_api.py",
      "items": [
        "GB-01-06",
        "GB-01-07"
      ],
      "symbols_required": [
        "literal:method=='lab_financial_history'"
      ],
      "behavior": [
        "Permit only the exact optional through_day field.",
        "Retain existing identity authorization.",
        "Reject unrelated request fields."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/web/desk/lab_market_workbench.py",
          "scope": "module",
          "reference": "/api/workspace/labs/financial-history"
        }
      ],
      "tests_required": [
        "backend/test_market_workbench.py::MarketWorkbenchTests.test_financial_asof_cutoff"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/gb_backend/web/desk/lab_market_workbench.py",
      "items": [
        "GB-01-06",
        "GB-01-07"
      ],
      "symbols_required": [
        "literal:Completed IST day (optional)"
      ],
      "behavior": [
        "Expose optional historical cutoff.",
        "Echo verified selected date or latest snapshot.",
        "Keep filing date distinct from acquisition."
      ],
      "callers_required": [
        {
          "file": "backend/gb_backend/web/desk/lab_market_workbench.py",
          "scope": "module",
          "reference": "through_day"
        }
      ],
      "tests_required": [
        "backend/test_market_workbench.py::MarketWorkbenchTests.test_financial_asof_cutoff"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/test_market_workbench.py",
      "items": [
        "GB-01-06",
        "GB-01-07"
      ],
      "symbols_required": [
        "MarketWorkbenchTests.test_financial_asof_cutoff"
      ],
      "behavior": [
        "Validate IST midnight cutoff.",
        "Reject future and malformed cutoffs.",
        "Verify strict SQL scope passed to both readers."
      ],
      "callers_required": [
        {
          "file": "backend/test_market_workbench.py",
          "scope": "MarketWorkbenchTests.test_financial_asof_cutoff",
          "reference": "financial_cutoff"
        }
      ],
      "tests_required": [
        "backend/test_market_workbench.py::MarketWorkbenchTests.test_financial_asof_cutoff"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    },
    {
      "file": "backend/pg_market_ci.py",
      "items": [
        "GB-01-06",
        "GB-01-07"
      ],
      "symbols_required": [
        "exercise_market"
      ],
      "behavior": [
        "Import filing and acquisition revisions into disposable PostgreSQL.",
        "Assert before-filing and before-acquisition exclusion and after-date inclusion.",
        "Verify authenticated financial-history request shape."
      ],
      "callers_required": [
        {
          "file": "backend/pg_runtime_ci.py",
          "scope": "main",
          "reference": "exercise_market("
        }
      ],
      "tests_required": [
        "backend/test_market_workbench.py::MarketWorkbenchTests.test_financial_asof_cutoff"
      ],
      "forbidden": [
        "\\bTODO\\b",
        "\\bNotImplementedError\\b"
      ],
      "touch": "ONCE"
    }
  ]
}
```
