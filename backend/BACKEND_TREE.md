# Backend source layout

## Mandatory file-first development — owner directive (2026-12-06)

All contributors must follow [AGENTS.md](../AGENTS.md) and the dependency-ordered Project Tree file ledger in [EXECUTION_TREE.md](../EXECUTION_TREE.md). Section/feature/page/batch headings are reference mappings, not implementation queues. Audit the full assigned file contract and dependencies read-only; **complete one file in one coherent pass, validate, commit and push it before writing the next file**. No scattered partial edits or routine revisits. Stop the active queue on a blocker; only documented integration regressions justify reopening. Respect other contributors' ownership and never overwrite their changes. Report verified completed files X/N after each task. Check [MASTER_BLUEPRINT.md](../MASTER_BLUEPRINT.md) features only when all mapped files and end-to-end evidence are verified; section completion follows feature checks. Finish the assigned queue before final integration and merge. Existing CI, live safety and generated build requirements remain mandatory. Historical workflow descriptions below do not override this policy.

Canonical implementation now lives under `backend/gb_backend/`. The existing flat Python names are small compatibility entry points, not duplicate implementations. Keep launch commands and test discovery using `backend/` on Python's module path; migrate new imports toward canonical package names. Existing DB schemas and migration paths are unchanged.

- `gb_backend/ai/`: `gb_ai.py`, `gb_ai_bootstrap.py`, `gb_ai_journal.py`, `gb_ai_quant.py`, `gb_ai_regime.py`, `gb_ai_scorecard.py`, `gb_ai_structure.py`, `gb_ai_validation.py`, `gb_ai_walkforward.py`, `instrument_research.py`, `research_risk.py`.
- `gb_backend/brokers/common/`: `broker_router.py`, `broker_session_policy.py`, `routing_preferences.py`.
- `gb_backend/brokers/groww/`: `groww_auth.py`, `groww_builder_feed.py`, `groww_callback.py`, `groww_chart_transport.py`, `groww_instruments.py`, `groww_market_window.py`, `groww_paper_candles.py`, `groww_paper_mapping.py`, `groww_quotes.py`, `groww_readonly.py`, `groww_sdk_probe.py`, `groww_session_cache.py`, `groww_stream.py`.
- `gb_backend/brokers/kotak/`: `kotak_index_stream.py`, `kotak_instruments.py`, `kotak_portfolio_report.py`, `kotak_quotes.py`, `kotak_readonly.py`, `kotak_reconcile.py`, `kotak_scrip_packets.py`, `kotak_sessions.py`.
- `gb_backend/brokers/dhan/`: `dhan_ingest.py`, `dhan_manifest.py`.
- `gb_backend/brokers/upstox/`: `upstox.py`.
- `gb_backend/market_data/`: `chart_sessions.py`, `dedicated_feed_worker.py`, `feed_failover.py`, `live_tick_cache.py`, `market_data_engine.py`, `observation_candles.py`, `observation_gaps.py`, `paper_feed_probe.py`.
- `gb_backend/strategy/`: `pg_paper_start.py`, `pg_paper_checkpoints.py`, `strategy_dispatch.py`.
- `gb_backend/execution/`: `execution_safety.py`, `order_intents.py`, `order_latency.py`, `pg_order_lifecycle.py`, `confirmed_run_review.py`, `basket_close_coordination.py`, `live_dispatch.py`, `live_reconciliation.py`, `priority_order_worker.py`, `strategy_model_orders.py` (separate actual broker-observation evidence and synthetic model event handling).
- `gb_backend/security/`: `broker_vault.py`, `credential_vault.py`, `desk_auth.py`.
- `gb_backend/database/`: `pg_runtime.py`, `pg_provision.py`, `pg_market.py`, `pg_index_minutes.py`, `pg_identity.py`.
- `gb_backend/web/`: `desk_chart_view.py`, `desk_gb_ai.py`, `desk_instrument_view.py`, `desk_identity_api.py`, `pg_identity_api.py`.
- `gb_backend/legacy/`: `async_tick_writer.py`, `strategy_recovery.py`, `tick_journal.py`.
- `gb_backend/workspace/`: `shared.py` (common validation/transport dependencies and shared locks), `facade.py` (composed existing WorkspaceMixin), `portfolio.py`, `accounts.py`, `execution.py`, `kotak.py`, `groww.py`, `trading.py`, `charts.py`.
- `gb_backend/web/desk/`: `routes.py`, `markup.py`, `styles.py`, `client.py`. Existing instrument/chart/AI presentation modules remain separate under web.
- `backend/pg_migrations/`: original Alembic directories and revision history, unchanged.
- `backend/*_ci.py`, `backend/test_*.py`: original CI fixtures and test discovery, unchanged.
- Existing flat ingestion, launcher, migration, configuration and legacy import entrypoints not listed above remain in place for this phase. No database migration or runtime redesign.

The flat compatibility import and canonical import must resolve to the *same module object*; the workspace compatibility name points to shared transport dependencies and the composed class. This preserves mocks, locks and worker identity. Never implement business logic in a compatibility file. Continue splitting large browser client and market/AI persistence services only with verified behavior parity. Runtime SQLite diagnostic compatibility code is explicitly under legacy; PostgreSQL remains the runtime target. Do not add new Mongo/SQLite runtime dependencies.
