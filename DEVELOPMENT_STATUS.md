# Green Bull — current development evidence

**Evidence snapshot:** 2026-12-31 IST • integrated main
[`a7190ea8e351c57677db2e9626409189976b56bc`](https://github.com/BulletTeam/Green-Bull-Algo-Builder/commit/a7190ea8e351c57677db2e9626409189976b56bc).

This current status record supplements, rather than replaces, the historical
[development archive](archive/DEVELOPMENT_STATUS.md), [README](README.md),
[architecture](builder/ARCHITECTURE.md), [file execution tree](EXECUTION_TREE.md)
and [181-requirement Master Blueprint](MASTER_BLUEPRINT.md). The Blueprint's
historic checked-item count is not independent present-day certification. Keep
the exact source SHA beside every later evidence update; do not advance a status
based only on a source file, mock transport or CI build. This documentation
snapshot does not change any blueprint checkbox or execution gate.

## Evidence at the tested integrated main

- [PR #395](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/395):
  completed backtest automatically persists the owner-bound exact input, report,
  trades and chart. Reopen original run without reevaluating; prior summary-only
  entries retain available history. PostgreSQL upgrade from core 100 to 101
  verified against populated data.
- [PR #396](https://github.com/BulletTeam/Green-Bull-Algo-Builder/pull/396):
  Paper starts bind the explicitly selected saved revision, even after a later
  revision is saved. Worker and persisted receipt use that revision. Wrong,
  foreign, missing or ambiguous revision is denied before a run; no draft or
  latest-revision fallback.
- Exact main [Integrated CI 52841334855](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/52841334855)
  passed Python 3.11/3.13, PostgreSQL 18.7 and browser fixture evidence.
  [Flutter APK CI 52841335214](https://github.com/BulletTeam/Green-Bull-Algo-Builder/actions/runs/52841335214)
  passed the build, with signed-candidate job intentionally skipped. This is
  not a signed APK or an installed-device acceptance.
- Initial audit at `592f3c2eb3b684e9c15d53c35d72cef057f36ef1` recorded
  181 unique requirement IDs, with independent status totals 5 verified,
  170 partial, 5 confirmed gaps and 1 verification pending. That historical
  total is not carried forward as a new certification.
- The expanded audit ran 150 suites; 100 exited zero and 50 did not.
  At the integrated main above, 18 of those 50 passed in the prior 42-suite
  trading-flow run (385 Python methods and 3 JS suites passed across that run).
  The other 32 suites were rerun in isolated repo-declared dependencies and
  per-suite homes with actual Python INET socket I/O blocked: all 32 passed
  (498 unittest methods, 0 errors, 0 assertion failures, 0 skipped). Thus all
  50 historical non-passing suites now have subsequent pass evidence. Separate
  12 crosscutting suites passed (87 methods, no failures/errors/skips).
  A resolved dependency/setup error is not evidence of a code change.
- Fixture tests and isolated PG exercise account identity, risk rejection,
  durable claim, timeout/unknown-order reconciliation and duplicate-submission
  prevention. A simulated acknowledgement or fill is never real broker evidence.

## Current requirement owners (all 181 assigned)

| Area | IDs | Count |
| --- | --- | ---: |
| Data / research | GB-01 through GB-05 | 77 |
| UI / charts / GB AI | GB-06 through GB-07; GB-13-01 through GB-13-05 | 27 |
| Builder / Backtest / Library | GB-08 except GB-08-10; GB-09 | 19 |
| Paper / execution | GB-08-10; GB-10 through GB-11 | 22 |
| Identity / resilience / evidence | GB-12; GB-13-06 and GB-13-08; GB-14 through GB-16 | 35 |
| Android release / device | GB-13-07 | 1 |
| **Total** | | **181** |

Each area records its own requirement-level source/test/artifact evidence, exact
tested SHA and remaining condition. Final certification needs the integrated
SHA's tests and release artifacts, not an amalgamated count of branch tests.

## Remaining external acceptance (not complete here)

- Signed Android APK: approved signing workflow on the final integrated SHA,
  independent pinned certificate fingerprint, signature check, APK SHA-256 and
  downloadable artifact. Actual upgrade while retaining app data and complete
  physical Android strategy/backtest/Library/Paper workflow acceptance remain
  pending. Unsigned CI APK and desktop browser evidence are not substitutes.
- Independent reproduction from the approved read-only production archive:
  exact recorded source/input, coverage, resulting P/L/trades/chart and digest.
  Isolated synthetic PostgreSQL results are not production archive evidence.
- Complete market data acquisition/availability and provenance by instrument
  and session/date, real account/provider certification, measured Android
  background/Doze/restart/device performance, and sustained production operation
  require separate approved evidence; absent evidence is not invented.
- **Production deployments, live gates and real broker orders remain separately
  authorization-gated.** No provider certificate, risk gate or actual order
  authorization is inferred from this status snapshot. Real Kotak, Dhan, Upstox
  or other broker execution cannot be certified by a fake transport.

Update this snapshot after a reviewed PR or tested integration outcome. Retain
the old tested SHA and its evidence; record the new SHA and any pending gate
separately. A code revision, signed APK and final acceptance ledger must identify
the same final integrated SHA.
