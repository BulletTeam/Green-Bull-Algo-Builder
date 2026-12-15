# Green Bull VPS: historical Backtest deployment

Use the authorized Systems Manager connection. Keep the existing service user,
vault, database targets, Caddy route and Live certification settings unchanged.
Do not restart the old `gb-vps-desk` unit or use port 8443 to validate the browser app.
Before changing anything, use the running HTTPS service's PID, working directory
and effective unit to identify the release. A staged overlay may have no Git
metadata: verify the deployed entry-point and Backtest code hashes against the
release or deployment record. Do not assume the old unit's schema error applies
to the active service.

1. **Back up first.** Record the active `gb-vps-https-desk.service` unit/drop-ins,
   code revision, entry point, and both actual database revisions. Drain requests,
   pause ingest and quiesce writes; verify that no strategy is running. As the
   deployment account, create `~/gb-private-backups` with mode 0700. From the
   current trusted backend use its virtualenv:
   `python -m gb_backend.database.pg_backup create --port VERIFIED_PORT --destination NEW_PRIVATE_PATH --confirm-quiesced`,
   followed by `python -m gb_backend.database.pg_backup verify --destination NEW_PRIVATE_PATH`.
   Keep the verified backup and the saved unit files private. Rehearse restore on
   both disposable databases before an incompatible migration.
2. **Stage the tested revision.** Clone or check out `origin/main` at the exact
   approved green SHA into a *new* release directory. Install that revision's
   dependencies there. Compare the running databases' `public.alembic_version`
   with the candidate's `backend/pg_migrate.py` registered heads and ancestry.
   Refuse an unknown, descendant, diverged, or unverified runtime revision.
   With the verified loopback database pair (this version of `pg_migrate`
   targets port 5433), run `python backend/pg_migrate.py check` against restored
   scratch first, then `python backend/pg_migrate.py apply --confirm-dev` only on
   the authorized Browser TEST database pair. The password is entered only at
   the prompt. Stop if the target differs or either migration or head check fails;
   the two DB migrations are separate transactions. Treat
   `Unexpected runtime schema revision: db=… expected=…` as a stop condition:
   compare the actual two heads, not the revision reported by an old restart
   loop. Rehearse the status and browser checks on the restored pair before
   replacing a running overlay with an unproven release.
3. **Switch only the HTTPS desk.** Prepare a reversible systemd drop-in for
   `gb-vps-https-desk.service` pointing `WorkingDirectory` and the existing
   `ExecStart` entry point at the new release. Keep the listener on 8444 behind
   Caddy 443. Confirm the effective drop-ins and run `systemd-analyze verify`,
   `systemctl daemon-reload`, and `systemctl restart gb-vps-https-desk.service`.
   Verify the new PID and working directory, trusted HTTPS `/quant-lab`, and an
   unauthenticated `/api/auth/me` returning 401.
4. **Verify historical data.** Preview the official reports first:
   `python backend/reference_ingest.py calendar --nse-bhavcopy --bundled-calendar --file reviewed-nse-timing.csv --from YYYY-MM-DD --to YYYY-MM-DD`.
   The reviewed timing CSV uses
   `SEGMENT,STATUS,VALID_FROM,VALID_THROUGH,START,END,SOURCE,FETCHED_AT`
   (NSE EQ and F&O separately, times in IST). Use actual official notices for
   local continuous hours and amendments; enter only exact dates for closures,
   leaving hours blank. Positive, dated final NSE reports are required to
   establish open days; a missing file or a weekday is not proof. Preview is
   read-only. Save the preview and its digest privately; only use the matching
   reviewed plan for the central write (pass the preview’s `apply_sha256` with
   `--central --expected-sha256`). Conflicts and failed or stale evidence
   must not silently mark a day open.

   Keep overnight, pre-open and closing-auction prints separate from continuous
   index spot. NSE's [earlier CAS FAQ](https://nsearchives.nseindia.com/web/mediaattachment/2026-10/FAQs_on_Closing_Auction_Session_CAS_in_the_CM_and_changes_in_FO_Segment_ver3_20261023220345.pdf)
   describes the 15:40 equity-derivatives close before December's revision.
   Do not give October/November F&O rows a 15:30 close solely to pass Backtest.
   From 2026-12-07, NSE cash continuous trading still ends at 15:30
   IST; the closing auction is separate. Most equity derivatives may trade
   until 15:45, but expiring index derivatives stop at 15:30. Do not describe
   that period as a nominal 15:30 close for all F&O. For 2026-11-08, use the
   separate [cash circular](https://archives.nseindia.com/content/circulars/CMTR76941.pdf)
   and [F&O circular](https://nsearchives.nseindia.com/content/circulars/FAOP76940.pdf);
   do not turn the Muhurat session into a normal 375-minute session.
   [NSE December trading rules](https://nsearchives.nseindia.com/content/circulars/FAOP77356.pdf)
   and the [cash closing auction page](https://www.nseindia.com/static/products-services/closing-auction-session)
   describe the separate windows.

   Run `python backend/backtest_archive_coverage.py --from YYYY-MM-DD --to YYYY-MM-DD --instrument BN`
   for at most 31 calendar days per call. Persisted out-of-session rows are
   not corrected by a new writer: record affected instrument/day/source and
   report them. Do not delete archive rows or relax the reader as part of this
   rollout. Use the authorized signed-in Strategy Studio to run a saved
   revision on a known covered window and confirm an adjacent gap still
   blocks. The existing nominal-only reader leaves legitimately different
   session windows unsupported. Aggregate option counts or green fixture tests
   are not runtime proof. Record production browser/DB and real archive checks as
   `owner-verify` until observed.
5. **Night ingest.** Schedule `central_sync.py sync --max-runtime-seconds 7200` invocations, not
   its persistent `loop`, for the nightly systemd runner. Use a timer or the
   existing Ops scheduler with no overlap. Budget each invocation below the
   systemd time limit (for a oneshot unit use `TimeoutStartSec`, e.g. 7500s); leave margin for an in-flight operation and shutdown.
   Preserve its existing service user and private environment; set
   `Restart=no` for a timer-driven oneshot. Verify `Result=success`,
   `ExecMainStatus=0`, actual receipts and next-cycle recovery before rearming.
   A clean process exit does not imply complete provider coverage.
6. **Rollback.** If health or Backtest proof fails, pause the new writers and
   restore the previous unit/drop-ins. Only restart the previous code if it
   accepts both actual database heads. Otherwise keep traffic closed and follow
   the rehearsed two-database restore from the verified backup, reconcile new
   writes, then restart the previous unit. Do not downgrade in place or loosen
   schema checks. Repeat the health probes and confirm no Live gate changed.
