# Integration release gate

## Mandatory file-first development — owner directive (2026-12-06)

All contributors must follow [AGENTS.md](../AGENTS.md) and the dependency-ordered Project Tree file ledger in [EXECUTION_TREE.md](../EXECUTION_TREE.md). Section/feature/page/batch headings are reference mappings, not implementation queues. Audit the full assigned file contract and dependencies read-only; **complete one file in one coherent pass, validate, commit and push it before writing the next file**. No scattered partial edits or routine revisits. Stop the active queue on a blocker; only documented integration regressions justify reopening. Respect other contributors' ownership and never overwrite their changes. Report verified completed files X/N after each task. Check [MASTER_BLUEPRINT.md](../MASTER_BLUEPRINT.md) features only when all mapped files and end-to-end evidence are verified; section completion follows feature checks. Finish the assigned queue before final integration and merge. Existing CI, live safety and generated build requirements remain mandatory. Historical workflow descriptions below do not override this policy.

The GB-QAI V4 and market data/PostgreSQL source trees are combined. The generated
builder must be rebuilt from the merged sources and match the committed file.

The integration-only CI job records a rebuilt builder on the integration branch
only after both Python test matrices pass and the artifacts match byte-for-byte.
No workflow here publishes to main; promotion requires reviewing the exact
tested commit. Other branches require the checked-in builder to be current.

Legacy global user and LLM state remains. PostgreSQL-backed authenticated AI
memory, full user isolation and live order execution are not certified by this
merge. Do not expose the legacy application to multiple traders or production
traffic. Offline smoke fixtures do not represent live financial data.
