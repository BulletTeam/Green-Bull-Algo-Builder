# Explicit System Guardian operator recovery

Guardian policy is default-disabled. Ordinary Paper supervisor recovery and
normal configured market acquisition remain independent of these optional
operator actions. Enabling a policy does not run an action.

* Failed Desk market-stress diagnostic observer: explicit owner-only Health
  button when `restart_worker` is enabled by the current owner and its existing
  diagnostic thread has unexpectedly exited. A durable generation claim is
  committed before launch; identity, exact policy version and observer scope
  are rechecked at the launch boundary. One attempt per configured process
  generation. Intentionally stopped, already-live or never-started observers
  are not eligible. An uncertain claim/outcome is not retried; a thread-start
  receipt is not health or market-coverage evidence. No new provider/session,
  broker call or trading operation is authorized.
* Public math cache: owner-only button in Reliability Centre, idle process-local
  disposable research results only. Busy work is not stopped.
* Paper checkpoint: owner-only optional Guardian recovery button for own expired
  exact-version Paper run. Same existing checkpoint CAS and receipt path; no
  Live or broker orders. Policy/session rechecked at claim. Ordinary Paper
  recovery remains available under its existing contract.
* Bounded diagnostic feed: owner-only optional chart-page reconnect for an
  exact failed/dead Groww diagnostic with remaining original authorization.
  Revalidates current account/session revision, one extra attempt before its
  original absolute expiry; never restarts an active, naturally completed,
  revoked, run-bound or market-window chart. No extension or trading authority.
* Missing shared Upstox minute data: an authorized local server operator may run
  `python backend/central_sync.py guardian-gap-repair` from the reviewed release
  after owner enables `resume_missing_data_fetch` in Reliability Centre AND the
  existing private shared-market acquisition opt-in is valid. This one-shot
  command refuses the active central scheduler lock, existing pause and storage
  guards; it does not resume all schedulers, create mappings, or clear pause.
  Exactly one current-day mapped gap lease, no arbitrary provider or symbol
  argument. Owner policy is locked across acquisition claim and publication,
  and checked before provider read; a revoked response is discarded and the
  lease returned to pending. Read failures preserve canonical attempt receipts
  and retry backoff. If policy/database access fails, no new data is claimed as
  recovered; a prior lease may expire. Real provider license and market coverage
  remain separately required. Do not run on production without authorization.

The independent Guardian observer also scans bounded pages of durable recovery
receipts and delivers fixed redacted owner-only Notification Centre entries.
Claim/start receipts say verification is pending, not that a worker or feed is
healthy. Stable event IDs deduplicate replay after interruption; older receipts
are revisited by a rotating scan. No device push or actual health is inferred.
Canonical market gap attempts remain in their separate market-data journal;
ordinary acquisition and Guardian one-shot outcomes are not conflated.
