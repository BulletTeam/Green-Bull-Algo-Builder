"""Reviewed direct SQLite/PyMongo access sites; no runtime database behavior changes.

PRIMARY: active local store dependency, including runtime readers.
AUDIT: import, inventory, backup/rehearsal or test-only fixtures (fixture and
backup destinations may be writable; no application primary store).
Review additions individually; remove entries when their legacy path is removed.
Run python backend/test_no_unreviewed_local_store.py --inventory for locations.
"""
import ast
from collections import Counter, defaultdict
from pathlib import Path
import sys
import tokenize
import unittest

ROOT = Path(__file__).resolve().parents[1]
PRIMARY = "primary_store"
AUDIT = "import_audit"
# Each entry is (qualified scope, exact normalized expression, optional count).
# Identical calls within a scope have an explicit occurrence budget.
REVIEWED = {}


def review(path, category, reason, *sites):
    for scope, expression, *count in sites:
        key = (path, scope, ast.unparse(ast.parse(expression)))
        if key in REVIEWED or category not in (PRIMARY, AUDIT) or not reason:
            raise ValueError(f"Invalid review entry: {key}")
        REVIEWED[key] = (count[0] if count else 1, category, reason)


review("backend/store.py", PRIMARY, "Legacy index spot and option persistence",
       ("conn", "sqlite3.connect(DB_FILE)"),
       ("opt_conn", "sqlite3.connect(OPT_DB_FILE)"))
review("backend/exchange_eod.py", PRIMARY, "Exchange EOD ingestion cache",
       ("connect", "sqlite3.connect(path, timeout=30)"))
review("backend/deploy_check.py", AUDIT, "Read-only deployment integrity probe",
       ("integrity", "sqlite3.connect(p.resolve().as_uri()+'?mode=ro', uri=True, timeout=2)"))
review("backend/normalize_data.py", PRIMARY, "Writable normalized reference cache",
       ("connect", "sqlite3.connect(path, timeout=60)"))
review("backend/normalize_data.py", AUDIT, "Read-only source snapshots and shareholding imports",
       ("normalize", "sqlite3.connect(p.as_uri()+'?mode=ro', uri=True)", 2))
review("backend/sqlite_snapshot.py", AUDIT, "Read-only integrity and backup source; writable backup and rehearsal copies only",
       ("check_database", "sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1', uri=True)"),
       ("create", "sqlite3.connect(source.as_uri()+'?mode=ro', uri=True, timeout=5)"),
       ("create", "sqlite3.connect(target, timeout=5)"),
       ("rehearse", "sqlite3.connect(target, timeout=5)"))
review("backend/database_inventory.py", AUDIT, "Read-only migration inventory",
       ("inventory", "sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=2)"))
review("backend/legacy_import.py", AUDIT, "Read-only legacy account snapshot for import",
       ("read_snapshot", "sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=5)"))
review("backend/legacy_history.py", AUDIT, "Read-only legacy user history import",
       ("read_history", "sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=5)"))
review("backend/gap_recovery.py", PRIMARY, "Writable gap queue and legacy Dhan queue source",
       ("connect", "sqlite3.connect(path, timeout=60)"),
       ("main", "sqlite3.connect(path, timeout=60)"))
review("backend/gap_recovery.py", AUDIT, "Read-only coverage source for gap scan",
       ("main", "sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)"))
review("backend/shareholding_ingest.py", PRIMARY, "Shareholding persistence and local equity universe dependency",
       ("connect", "sqlite3.connect(path, timeout=60)"),
       ("main", "sqlite3.connect(HOME/'gb_equity.db')"))
review("backend/reference_ingest.py", PRIMARY, "Writable corporate actions cache",
       ("actions_connect", "sqlite3.connect(path, timeout=30)"))
review("backend/equity_ingest.py", PRIMARY, "Writable equity universe and history cache",
       ("connect", "sqlite3.connect(HOME/'gb_equity.db', timeout=60)"))
review("backend/equity_ingest.py", AUDIT, "Read-only reviewed calendar evidence in gap database",
       ("save_prices", "sqlite3.connect(gap_path.resolve().as_uri()+'?mode=ro', uri=True, timeout=5)"))
review("backend/gb_backend/legacy/strategy_recovery.py", PRIMARY, "Durable local strategy recovery state",
       ("StrategyRecovery.__init__", "sqlite3.connect(dbpath, timeout=2)"))
review("backend/gb_backend/security/desk_auth.py", PRIMARY, "Legacy desk identity transaction store",
       ("DeskAuth.tx", "sqlite3.connect(self.path, timeout=10)"))
review("backend/gb_backend/brokers/common/broker_router.py", PRIMARY, "Legacy broker routing and market data cache",
       ("connect", "sqlite3.connect(path, timeout=30)"))
review("backend/gb_backend/legacy/tick_journal.py", PRIMARY, "Durable local tick journal",
       ("TickJournal.__init__", "sqlite3.connect(path)"))
review("backend/gb_backend/strategy/mapped_session.py", PRIMARY, "Runtime mapped session reads legacy index data",
       ("_read", "sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=2)"))
review("backend/gb_backend/brokers/dhan/dhan_ingest.py", PRIMARY, "Writable Dhan derivative archive cache",
       ("connect", "sqlite3.connect(path, timeout=60)"))
review("backend/gb_backend/brokers/dhan/dhan_manifest.py", PRIMARY, "Legacy local equity universe dependency for manifest acquisition",
       ("main", "sqlite3.connect(HOME/'gb_equity.db')"))
review("backend/gb_backend/database/reference_plans.py", AUDIT, "Read-only reference migration plan source",
       ("source", "sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=5)"))
review("backend/gb_backend/database/pg_index_minutes.py", AUDIT, "Read-only minute history migration plan",
       ("read_plan", "sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=5)"))
review("backend/gb_backend/database/pg_market.py", AUDIT, "Read-only PostgreSQL market import plan",
       ("read_plan", "sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=5)"))
review("backend/gb_backend/execution/priority_order_worker.py", PRIMARY, "Durable simulation order state (not a live execution permission)",
       ("_DurableSimulation.__init__", "sqlite3.connect(dbpath, timeout=2, check_same_thread=False)"))

review("builder/src_py/10_data.py", PRIMARY, "Runtime backtest spot/options history and dataset catalog",
       ("_read_archive", "sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=30)"),
       ("datasets_info", "sqlite3.connect(os.path.join(db_dir, 'gb.db'), timeout=30)"),
       ("datasets_info", "sqlite3.connect(op, timeout=30)"))
review("builder/src_py/84d_alerts_engine.py", PRIMARY, "Local alerts persistence",
       ("init_alerts", "sqlite3.connect(p, check_same_thread=False, timeout=15)"))
review("builder/src_py/84e_paper_manual.py", PRIMARY, "Legacy manual paper orders, positions and risk state",
       ("init_manual_paper", "sqlite3.connect(os.path.join(app_dir, 'gb_paper.db'), check_same_thread=False, timeout=15)"))
review("builder/src_py/84g_data_center.py", AUDIT, "Read-only data center count audit",
       ("dc_summary", "sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.1)"))
review("builder/src_py/90z_db_first.py", PRIMARY, "Legacy runtime market cache reader",
       ("db_market_open", "sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=2)"))
review("builder/src_py/97_livechart.py", PRIMARY, "Runtime chart and ticker local market data readers",
       ("_chart_db_rows", "sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=3)"),
       ("_ticker_db_items", "sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=1)"))
review("builder/src_py/97a_store_core.py", PRIMARY, "Legacy session and password-hash persistence",
       ("AuthSessionStore.__init__", "sqlite3.connect(path)"),
       ("AuthSessionStore.issue", "sqlite3.connect(self.path)"),
       ("AuthSessionStore.resolve", "sqlite3.connect(self.path)"),
       ("AuthSessionStore.revoke", "sqlite3.connect(self.path)"),
       ("AuthSessionStore.revoke_user", "sqlite3.connect(self.path)"),
       ("AuthAccountStore.__init__", "sqlite3.connect(path)"),
       ("AuthAccountStore.provision", "sqlite3.connect(self.path)"),
       ("AuthAccountStore.authenticate", "sqlite3.connect(self.path)"))
review("builder/src_py/97b_store_sqlite.py", PRIMARY, "Legacy application profile/workspace store",
       ("SQLiteStore.__init__", "sqlite3.connect(path, check_same_thread=False, timeout=15)"))
review("builder/src_py/97c_store_mongo.py", PRIMARY, "Alternate application profile/workspace MongoDB store",
       ("MongoStore.__init__", "import pymongo"),
       ("MongoStore.__init__", "pymongo.MongoClient(uri, serverSelectionTimeoutMS=5000)"))
review("builder/src_py/98aa_replay_recovery.py", PRIMARY, "Durable local paper replay state",
       ("PaperReplayStore.__init__", "sqlite3.connect(path, check_same_thread=False)"))

# Existing test and CI rehearsal databases: not runtime primary stores.
review("backend/test_mapped_completed_sessions.py", AUDIT, "Synthetic concurrent WAL writer changes only temporary fixture archive for read-snapshot isolation",
       ("MappedCompletedSessionsTests.test_all_dates_from_one_sqlite_read_transaction.after_first", "sqlite3.connect(self.f.home / 'gb_dhan.db', timeout=2)"))
review("backend/legacy_history_ci.py", AUDIT, "History import and coordinated import fixtures",
       ("exercise_history", "sqlite3.connect(app)"),
       ("exercise_history", "sqlite3.connect(paper)", 2),
       ("exercise_coordinated_import", "sqlite3.connect(app)"),
       ("exercise_coordinated_import", "sqlite3.connect(paper)"),
       ("exercise_coordinated_import", "sqlite3.connect(alerts)"))
review("backend/legacy_import_ci.py", AUDIT, "Legacy identity migration fixture",
       ("exercise_import", "sqlite3.connect(path)"))
review("backend/pg_index_minutes_ci.py", AUDIT, "Minute migration and conflict fixtures",
       ("exercise_minutes", "sqlite3.connect(path)", 3),
       ("exercise_minutes", "sqlite3.connect(special)"))
review("backend/pg_premium_context_ci.py", AUDIT, "Disposable synthetic exact premium contract fixture imported into isolated PostgreSQL; no runtime local store",
       ("exercise_premium_context", "sqlite3.connect(path)"))
review("backend/pg_derivative_ci.py", AUDIT, "Derivative migration conflict and paired options fixtures",
       ("exercise_derivatives", "sqlite3.connect(dhan)"),
       ("exercise_derivatives", "sqlite3.connect(paired)"))
review("backend/pg_reference_ci.py", AUDIT, "Reference import, universe and price acquisition fixtures",
       ("exercise_reference", "sqlite3.connect(u)"),
       ("exercise_universe_snapshot", "sqlite3.connect(path)"),
       ("exercise_universe_snapshot", "sqlite3.connect(':memory:')"),
       ("exercise_a02_acquisition", "sqlite3.connect(path)"),
       ("exercise_yahoo_history", "sqlite3.connect(':memory:')"))
review("backend/pg_market_ci.py", AUDIT, "Market import, revision and historical fixtures",
       ("exercise_market", "sqlite3.connect(path)", 4))
review("backend/dashboard_browser.py", AUDIT, "Browser smoke test market fixtures",
       ("main", "sqlite3.connect(Path(home)/'gb.db')"),
       ("main", "sqlite3.connect(Path(home)/'gb_equity.db')", 2),
       ("main", "sqlite3.connect(Path(home)/'gb_opt.db')"))
review("backend/test_db_first.py", AUDIT, "DB-first reader fixtures",
       ("Tests.setUp", "sqlite3.connect(self.home/'gb_equity.db')"),
       ("Tests._write_benchmark_fixture", "sqlite3.connect(self.home/'gb.db')"))
review("backend/test_deploy_check.py", AUDIT, "Deployment integrity fixture",
       ("Tests.test_integrity", "sqlite3.connect(p)"))
review("backend/test_equity_batch.py", AUDIT, "In-memory equity ingestion fixture",
       ("Tests.setUp", "sqlite3.connect(':memory:')"))
review("backend/test_tick_journal.py", AUDIT, "Tick journal restart fixture verification",
       ("Tests.test_batch_replay_and_restart_read", "sqlite3.connect(p)"))
review("backend/test_gap_recovery.py", AUDIT, "In-memory gap source fixtures",
       ("Tests.test_equity_listing_and_holiday", "sqlite3.connect(':memory:')"),
       ("Tests.test_queue_idempotent", "sqlite3.connect(':memory:')"),
       ("Tests.test_index_candidate", "sqlite3.connect(':memory:')"))
review("backend/test_market_summary.py", AUDIT, "In-memory market summary fixtures",
       ("MarketSummaryTests.test_empty", "sqlite3.connect(':memory:')"),
       ("MarketSummaryTests.test_quality_and_single_statement", "sqlite3.connect(':memory:')"))
review("backend/test_sqlite_snapshot_descriptor.py", AUDIT, "Temporary snapshot descriptor verification fixture only",
       ("SnapshotDescriptorTests.setUp", "sqlite3.connect(self.source)"))
review("backend/test_sqlite_snapshot.py", AUDIT, "Temporary snapshot and WAL fixtures",
       ("SnapshotTests.setUp", "sqlite3.connect(self.source)"),
       ("SnapshotTests.test_wal_committed_rows_included", "sqlite3.connect(self.source)"),
       ("SnapshotTests.test_wal_committed_rows_included", "sqlite3.connect(self.destination/'snapshot.db')"))
review("backend/test_async_tick_writer.py", AUDIT, "Temporary tick events verification",
       ("events", "sqlite3.connect(path)"))
review("backend/test_database_inventory.py", AUDIT, "Temporary inventory and WAL fixtures",
       ("Tests.create", "sqlite3.connect(self.path)"),
       ("Tests.test_wal_visible", "sqlite3.connect(self.path)"))
review("backend/test_migration_preflight.py", AUDIT, "Temporary migration preflight and ownership fixtures",
       ("MigrationPreflightTests.setUp", "sqlite3.connect(self.app)"),
       ("MigrationPreflightTests.setUp", "sqlite3.connect(self.paper)"),
       ("MigrationPreflightTests.test_full_auxiliary_archive_and_owner_filter", "sqlite3.connect(self.app)"),
       ("MigrationPreflightTests.test_full_auxiliary_archive_and_owner_filter", "sqlite3.connect(self.paper)", 2),
       ("MigrationPreflightTests.test_full_auxiliary_archive_and_owner_filter", "sqlite3.connect(alerts)"))
review("backend/test_desk_auth.py", AUDIT, "Temporary desk identity assertions and deactivation fixture",
       ("Tests.test_owner_bootstrap_and_permissions", "sqlite3.connect(self.path)"),
       ("Tests.test_deactivated_user_session", "sqlite3.connect(self.path)"))
review("backend/test_reference_integration.py", AUDIT, "Temporary exchange and action dashboard fixtures",
       ("Tests.test_dashboard_reference_counts", "sqlite3.connect(home/'gb_exchange.db')"),
       ("Tests.test_dashboard_reference_counts", "sqlite3.connect(home/'gb_actions.db')"))
review("backend/test_private_builder.py", AUDIT, "Temporary private-builder market fixtures",
       ("PrivateBuilderTests.test_tls_sessions_and_workspace_ownership", "sqlite3.connect(self.root/'alice'/'market'/'gb_dhan.db')"),
       ("PrivateBuilderTests.start", "sqlite3.connect(market/'gb.db')"))
review("backend/test_data_center.py", AUDIT, "Temporary data center count fixture",
       ("Tests.test_real_sqlite_counts", "sqlite3.connect(self.home/'gb_equity.db')"))
review("backend/test_central_archive_sync.py", AUDIT, "Temporary archive history and revision fixtures",
       ("SyncTests.test_existing_daily_source_includes_inactive_history", "sqlite3.connect(p)"),
       ("SyncTests.test_daily_basis_exact_revision", "sqlite3.connect(path)", 3),
       ("SyncTests.test_universe_archive_replays_refresh_rename_and_absence", "sqlite3.connect(path)"))
review("backend/test_kotak_index_stream.py", AUDIT, "Temporary async journal probe fixture",
       ("Tests.test_async_journal_probe_order", "sqlite3.connect(path)"))
review("backend/test_private_upstox_legacy_import.py", AUDIT, "Temporary synthetic legacy premium fixture only",
       ("PrivateLegacyTests.setUp", "sqlite3.connect(self.path)"),
       ("PrivateLegacyTests.test_source_digest_changes_with_archived_values", "sqlite3.connect(self.path)"))
review("backend/test_derivative_archive.py", AUDIT, "Temporary options/futures and invalid derivative fixtures",
       ("fixture_options", "sqlite3.connect(path)"),
       ("fixture_futures", "sqlite3.connect(path)"),
       ("ArchivePlanTests.test_reject_wrong_legacy_price_encoding_and_expired_bar", "sqlite3.connect(path)", 2))
review("backend/test_reference_coverage.py", AUDIT, "Temporary reference conflict, acquisition and universe fixtures",
       ("ReferencePlanTests.test_conflicting_reviewed_calendar_rejected", "sqlite3.connect(p)"),
       ("ReferencePlanTests.test_action_mutation_and_orphan_rejected", "sqlite3.connect(path)", 2),
       ("ReferencePlanTests.test_universe_observations_preserve_historical_symbol_and_active", "sqlite3.connect(path)"),
       ("AcquisitionTests.setUp", "sqlite3.connect(self.path)"),
       ("UniverseRefreshTests.setUp", "sqlite3.connect(':memory:')"))
review("backend/event_ingest.py", AUDIT, "Read-only equity event evidence source (PR #216)",
       ("read_equity_events", "sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)"))
review("backend/pg_reference_ci.py", AUDIT, "Equity event import fixtures (PR #216)",
       ("exercise_equity_events", "sqlite3.connect(path)", 2))
review("backend/test_event_ingest.py", AUDIT, "Event ingest fixtures",
       ("EventIngestTests.put", "sqlite3.connect(self.path)"),
       ("EventIngestTests.setUp", "sqlite3.connect(self.path)"))
review("backend/test_normalize_data.py", AUDIT, "Filing-date archive fixture (PR #211)",
       ("FilingDates.test_all_statement_frequencies_from_archive", "sqlite3.connect(home / 'gb_equity.db')"))


def tracked_api(name):
    if name in ("sqlite3.connect", "sqlite3.dbapi2.connect"):
        return "sqlite3.connect"
    if name == "pymongo" or name.startswith("pymongo."):
        return name
    return None


def import_bindings(tree):
    """Conservatively collect explicit imports, including local and aliased imports."""
    bindings = defaultdict(set)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in ("sqlite3", "pymongo"):
                    local = alias.asname or alias.name.split(".")[0]
                    bindings[local].add(alias.name if alias.asname else local)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module.split(".")[0] in ("sqlite3", "pymongo"):
                for alias in node.names:
                    if alias.name != "*":
                        bindings[alias.asname or alias.name].add(f"{node.module}.{alias.name}")
                    elif node.module.startswith("sqlite3"):
                        bindings["connect"].add("sqlite3.connect")
    return bindings


class AccessVisitor(ast.NodeVisitor):
    def __init__(self, tree, path, shared=None):
        self.path = path
        self.scope = []
        self.sites = []
        self.bindings = defaultdict(set)
        self.bindings["sqlite3"].add("sqlite3")
        self.bindings["pymongo"].add("pymongo")
        for mapping in (shared or {}, import_bindings(tree)):
            for name, values in mapping.items():
                self.bindings[name].update(values)
        # Follow simple function/module alias assignments; no execution required.
        assignments = [n for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.AnnAssign))]
        changed = True
        while changed:
            changed = False
            for node in assignments:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name):
                        names = self.resolve(node.value)
                        new = names - self.bindings[target.id]
                        if new:
                            self.bindings[target.id].update(new)
                            changed = True

    def resolve(self, node):
        if isinstance(node, ast.Name):
            return set(self.bindings.get(node.id, ()))
        if isinstance(node, ast.Attribute):
            return {f"{name}.{node.attr}" for name in self.resolve(node.value)}
        return set()

    def apis(self, node):
        return sorted({api for name in self.resolve(node) if (api := tracked_api(name))})

    def record(self, node, expression):
        self.sites.append(((self.path, ".".join(self.scope) or "<module>", expression), node.lineno))

    def visit_FunctionDef(self, node):
        # Defaults/decorators are still associated with the declared function.
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef

    def visit_Import(self, node):
        for alias in node.names:
            if alias.name.split(".")[0] == "pymongo":
                self.record(node, ast.unparse(ast.Import(names=[alias])))

    def visit_ImportFrom(self, node):
        if node.level or not node.module:
            return
        for alias in node.names:
            if (node.module.split(".")[0] == "pymongo"
                    or (node.module in ("sqlite3", "sqlite3.dbapi2")
                        and alias.name in ("connect", "*"))):
                self.record(node, ast.unparse(ast.ImportFrom(module=node.module, names=[alias], level=0)))

    def visit_Call(self, node):
        apis = self.apis(node.func)
        if apis:
            for api in apis:
                canonical = ast.Call(func=ast.parse(api, mode="eval").body,
                                     args=node.args, keywords=node.keywords)
                self.record(node, ast.unparse(canonical))
            for arg in node.args:
                self.visit(arg)
            for keyword in node.keywords:
                self.visit(keyword.value)
        else:
            self.generic_visit(node)

    def visit_Attribute(self, node):
        apis = self.apis(node)
        if apis:
            for api in apis:
                self.record(node, api)
        else:
            self.generic_visit(node)

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load):
            for api in self.apis(node):
                self.record(node, api)


def scan(tree, path, shared=None):
    visitor = AccessVisitor(tree, path, shared)
    visitor.visit(tree)
    return visitor.sites


def repository_sites(root=ROOT):
    trees = {}
    shared = defaultdict(set)
    for folder in ("backend", "builder/src_py"):
        base = root / folder
        if not base.is_dir():
            raise FileNotFoundError(f"Required scan root missing: {base}")
        for path in sorted(base.rglob("*.py")):
            relative = path.relative_to(root).as_posix()
            with tokenize.open(path) as source:
                tree = ast.parse(source.read(), filename=relative)
            trees[relative] = tree
            if folder == "builder/src_py":
                # Builder fragments are concatenated into a common namespace.
                for name, values in import_bindings(tree).items():
                    shared[name].update(values)
    return [site for path, tree in trees.items()
            for site in scan(tree, path, shared if path.startswith("builder/src_py/") else None)]


def differences(sites, reviewed):
    actual = Counter(key for key, _ in sites)
    expected = Counter({key: value[0] for key, value in reviewed.items()})
    lines = defaultdict(list)
    for key, line in sites:
        lines[key].append(line)
    messages = []
    for key, count in sorted((actual - expected).items()):
        messages.append(f"UNREVIEWED +{count}: {key} lines={lines[key]}")
    for key, count in sorted((expected - actual).items()):
        messages.append(f"STALE -{count}: {key} reviewed={reviewed[key][1:]}")
    return messages


class LocalStoreGuardTests(unittest.TestCase):
    def test_repository_inventory(self):
        sites = repository_sites()
        errors = differences(sites, REVIEWED)
        self.assertFalse(errors, "\n" + "\n".join(errors))

    def test_direct_alias_import_and_reference_detection(self):
        source = """
import sqlite3 as sq
from sqlite3 import connect as open_db
import pymongo as pm
from pymongo import MongoClient as client
def run():
    sq.connect("db")
    open_db("db")
    factory = sq.connect
    factory("db")
    pm.MongoClient("uri")
    client("uri")
    pm.errors.ConnectionFailure
    other.connect("ignored")
    # sqlite3.connect("ignored")
    'pymongo.MongoClient("ignored")'
"""
        found = Counter(key[2] for key, _ in scan(ast.parse(source), "sample.py"))
        self.assertEqual(found, Counter({
            "from sqlite3 import connect as open_db": 1,
            "import pymongo as pm": 1,
            "from pymongo import MongoClient as client": 1,
            "sqlite3.connect('db')": 3,
            "sqlite3.connect": 1,
            "pymongo.MongoClient('uri')": 2,
            "pymongo.errors.ConnectionFailure": 1,
        }))

    def test_addition_in_reviewed_scope_and_stale_entry_fail(self):
        path = "sample.py"
        before = scan(ast.parse("def f():\n    sqlite3.connect('db')"), path)
        key = before[0][0]
        reviewed = {key: (1, PRIMARY, "test fixture")}
        self.assertEqual(differences(before, reviewed), [])
        for extra in ("sqlite3.connect('db')", "sqlite3.connect('other')"):
            after = scan(ast.parse(f"def f():\n    sqlite3.connect('db')\n    {extra}"), path)
            self.assertTrue(any(x.startswith("UNREVIEWED") for x in differences(after, reviewed)))
        self.assertTrue(any(x.startswith("STALE") for x in differences([], reviewed)))

    def test_new_module_and_mongo_import_fail(self):
        sites = scan(ast.parse("import pymongo\npymongo.MongoClient('uri')"), "new.py")
        self.assertEqual(len(differences(sites, {})), 2)


if __name__ == "__main__":
    if sys.argv[1:] == ["--inventory"]:
        sites = repository_sites()
        for key, line in sorted(sites):
            path, scope, expression = key
            _, category, reason = REVIEWED.get(key, (0, "UNREVIEWED", "review required"))
            print(f"{path}:{line} {scope} {expression} [{category}] {reason}")
        errors = differences(sites, REVIEWED)
        for error in errors:
            print(error, file=sys.stderr)
        sys.exit(bool(errors))
    unittest.main()
