# First legacy import and account admin panel

Core schema advances to core_003. Apply only to a backed-up development DB. The standalone HTTPS desk app now serves a basic sign-in, invite registration, owner-only user listing and deactivate/reactivate controls. It does not mount the legacy trading UI. Reactivation never restores old sessions. No broker or live order routes.

First import is an immutable, RLS-protected archive of one explicitly selected legacy SQLite user's portfolios and watchlists, not a replacement for operational portfolio tables. Source DB opened read-only, record/byte caps enforced, full canonical snapshot hash and counts reported. The source UUID must be assigned once per actual database and retained for repeat runs. Target username must be an existing active account. Do not reuse a source UUID for another database or generate a new one to evade a conflict.

From repo root:
`python backend/legacy_import.py plan --app-db /path/to/gb_app.db --legacy-user local_admin --source-id <stable-uuid> --target-username <existing-user>`
Then review counts and mapping. With the application stopped or using a consistent SQLite backup, repeat with mode apply, --confirm-dev and --expected-sha256 from plan. Import uses scoped workspace service; no source changes, no update/delete of prior archive. Exact retries are no-ops. Changed snapshots and conflicting mappings fail closed. Payload preserves source fields and JSON strings; it is not normalized trading data and does not certify holdings or current prices. View only through authenticated /api/workspace/imports and /api/workspace/imports/snapshot. No HTTP import operation.

Credentials, profile data, strategies, paper ledgers, AI chats and market tables are excluded. Future migrations must verify schema, identity mapping, and reconciliation separately. CI uses synthetic data; no real user data is transferred in CI.
