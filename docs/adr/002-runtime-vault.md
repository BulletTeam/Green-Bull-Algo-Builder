# Local PostgreSQL runtime provisioning (development only)

The separate service pool and vault are not yet wired to the legacy HTTP application. Live order routing is disabled. No legacy credentials or market data are migrated.

Prerequisites: PostgreSQL schemas core_001 and market_001 applied on the existing local cluster; SCRAM authentication configured; Python dependencies in backend/requirements-pg.txt. On Termux install a compatible native cryptography package if pip cannot install it. Do not expose PostgreSQL beyond loopback.

From the repo root: `python backend/pg_provision.py create --confirm-dev`. The bootstrap password is prompted, never stored. This intentionally revokes PUBLIC CONNECT, TEMP and CREATE on gb_core and gb_market, and grants each runtime group CONNECT only to its database. Inspect other development consumers first. The bootstrap admin retains ownership. Do not run on a shared or production cluster. Then `python backend/pg_provision.py check`.

The default directory is ~/greenbull-private/runtime (0700); master.key and runtime.aes are 0600. Keep them outside the repo, never paste/upload them. The vault uses random 256-bit keys, 96-bit nonces, authenticated scope and version, and AES-GCM. It protects ciphertext integrity and separation from key backups, not against a compromised OS account with both files. Production requires independent key management, credential rotation, and verified recovery. Back up key and ciphertext securely and separately.

The encrypted file is staged and fsynced before DB commit, so a failed creation can be retried using the same credentials. Existing roles without the matching vault, partial roles, mismatched credentials, or insecure files fail closed. The command never rotates existing passwords or overwrites secrets. If verification fails after a commit, preserve both files and inspect the cluster; do not delete roles or regenerate a key blindly. The check command is read-only. The runtime pool accepts only a server-trusted UUID, not a user-supplied claim; authenticated request wiring remains a later task.

CI uses a disposable PostgreSQL 18 cluster and generated passwords. Unit tests cover tampering, wrong keys, scope mismatch, persistence, permissions and no overwrite; integration tests verify five real service logins, database privileges, and RLS. No production secrets are needed.
