# Green Bull Algo Builder — development instructions

Read [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md), [README.md](README.md), and [builder/ARCHITECTURE.md](builder/ARCHITECTURE.md) before modifying this repository. GitHub, not chat history, is the project handover.

## Non-negotiable user requirements

- No permanent broker pairing, default hardcoded broker, or automatic substitution of execution accounts. Groww data + Kotak execution is only an example. Each user chooses their own authorized primary data account, optional backup data account, and execution account independently. Same or different providers are allowed. Support per-strategy overrides. Unsupported capabilities must be visibly unavailable rather than silently substituted.
- Store credentials only in the existing owner/account-scoped encrypted vault. Explicitly authorized broker auto-login and TOTP generation must follow broker rules. Reuse only actually valid sessions; ordinary Green Bull logout/login must not cause unnecessary broker authentication or stop server-owned strategies. Broker expiry must never become a strategy runtime limit. Pause unsafe actions, retain state, reconcile before resuming. Explicit revocation, account deactivation and emergency controls take precedence.
- No live orders, production migrations, deployment or real capital exposure merely because development has been requested. Keep existing execution gates closed; verify the actual account, instruments, permissions, current rules and risk controls first.
- Private feeds stay owner-scoped. Shared feeds require separately verified provider/exchange entitlements; never repurpose personal credentials for cross-user sharing.
- Brand: Green Bull AI / GB AI; planned wake phrase: Hey GB. Desktop: compact instrument home with key information visible in one screen where practical; mobile: responsive scrolling. Quant research must distinguish actual, simulated, missing and prospective data.

- Backtest liquidity is reporting only: never reject, remove, resize, or alter simulated trades/P&L based on liquidity evidence. Show aggregate counts at the top of Daily Trade Details and individual entry/exit evidence. Distinguish observed positive historical volume, observed zero volume, and unknown data. Historical volume is not a live fill guarantee; future real orders must still pass separate risk/liquidity gates.

## Work protocol

1. Fetch current main SHA, recent and open PRs, and CI for their exact head SHAs. Read relevant source and tests. Do not assume a tracker item remains missing or duplicate existing modules. Use small coherent changes and existing abstractions.
2. Select the first unfinished dependency in DEVELOPMENT_STATUS.md, unless the user explicitly changes priorities. Prefer a complete tested vertical slice over isolated duplicate foundations. Record blockers instead of guessing credentials, data, or provider capabilities.
3. Add or update unit, regression and integration tests. For generated Builder changes, edit builder/src_py and builder/ui then rebuild using python builder/make.py; do not hand-edit generated output. Check UI changes in relevant viewports.
4. Update README.md, builder/ARCHITECTURE.md and DEVELOPMENT_STATUS.md for each meaningful change. Record exact branch/PR, actual test evidence and remaining steps. Never label a pending CI run as passed or an unmerged PR as delivered. Do not put secrets in docs, commits or logs.
5. Push development changes for CI; merge only after required checks on the exact head pass and the diff is reviewed. If CI fails, investigate and retest. Keep production changes separately authorized.
6. On every handover, include the latest verified main/PR status and the next specific task. A new chat should resume from these files and current GitHub evidence without asking the user to repeat established requirements.

## Page-by-page completion

Use one named page/scope at a time. Before touching a page, inspect its existing UI, backend/API, schema, auth, edge cases and tests. Do not repeat completed code or switch to a different page while the active page's checks or fixable acceptance criteria are outstanding. Update the architecture with exact UI entrypoints, endpoint/data flow, permissions, state/error behavior, responsive design and verified tests. Mark only tested scope complete; list external dependencies separately. If blocked by an external requirement, document the precise blocker and retain the active scope until the user changes priority or it is resolved. No prototype APK delivery in place of working features.
