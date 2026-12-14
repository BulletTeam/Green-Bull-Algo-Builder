# Green Bull VPS: historical Backtest deployment

Use the authorized Systems Manager connection. Keep the existing service user,
vault, database targets, Caddy route and Live certification settings unchanged.
Do not restart the old `gb-vps-desk` unit or use port 8443 to validate the browser app.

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
   the two DB migrations are separate transactions.
3. **Switch only the HTTPS desk.** Prepare a reversible systemd drop-in for
   `gb-vps-https-desk.service` pointing `WorkingDirectory` and the existing
   `ExecStart` entry point at the new release. Keep the listener on 8444 behind
   Caddy 443. Confirm the effective drop-ins and run `systemd-analyze verify`,
   `systemctl daemon-reload`, and `systemctl restart gb-vps-https-desk.service`.
   Verify the new PID and working directory, trusted HTTPS `/quant-lab`, and an
   unauthenticated `/api/auth/me` returning 401.
4. **Verify historical data.** Preview the official reports first:
   `python backend/reference_ingest.py calendar --nse-bhavcopy --file reviewed-nse-timing.csv --from YYYY-MM-DD --to YYYY-MM-DD`.
   The reviewed timing CSV uses
   `SEGMENT,STATUS,VALID_FROM,VALID_THROUGH,START,END,SOURCE,FETCHED_AT`
   (NSE EQ and F&O separately, times in IST). Use actual official notices for
   local continuous hours and amendments; enter only exact dates for closures,
   leaving hours blank. Do not mark an entire range as covered if hours changed
   or a special session superseded an ordinary day. Preview does not connect to
   PostgreSQL. Add `--central` only after reviewing every date and save the JSON
   receipt privately. Conflicts are rejected; missing, failed or stale evidence
   remains unreviewed. Run `python backend/backtest_archive_coverage.py --from
   YYYY-MM-DD --to YYYY-MM-DD`. Use the authorized signed-in Strategy Studio to
   run a saved revision on a known covered day and confirm an adjacent gap is
   still blocked. Don't count a fixture or an empty archive as runtime proof.
5. **Night ingest.** Schedule `central_sync.py sync --max-runtime-seconds 7200` invocations, not
   its persistent `loop`, for the nightly systemd runner. Use a timer or the
   existing Ops scheduler with no overlap. Budget each invocation below the
   systemd time limit (for a oneshot unit use `TimeoutStartSec`, e.g. 7500s); leave margin for an in-flight operation and shutdown.
   Verify regular exit, actual receipts and next-cycle recovery before rearming.
6. **Rollback.** If health or Backtest proof fails, pause the new writers and
   restore the previous unit/drop-ins. Only restart the previous code if it
   accepts both actual database heads. Otherwise keep traffic closed and follow
   the rehearsed two-database restore from the verified backup, reconcile new
   writes, then restart the previous unit. Do not downgrade in place or loosen
   schema checks. Repeat the health probes and confirm no Live gate changed.
