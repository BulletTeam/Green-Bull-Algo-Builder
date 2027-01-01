"""Real migrated PostgreSQL acceptance of the completed-report paged store.

Called only from pg_workspace_ci's disposable, synthetic fixture. No provider,
VPS, production data, source replay, execution or local persistence.
"""
from copy import deepcopy
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError

from desk_auth import Denied
from gb_backend.strategy import pg_backtest_reports as legacy
from gb_backend.strategy import pg_backtest_paged as paged
from gb_backend.strategy import pg_strategy_library as library


def _deny(fn, code=None):
    try:
        fn()
    except Denied as exc:
        if code is not None:
            assert exc.code == code, exc.code
    else:
        raise AssertionError("forbidden report operation succeeded")


def _bad(fn, error=ValueError):
    try:
        fn()
    except error:
        pass
    else:
        raise AssertionError("invalid report input was accepted")


def _canonical(value):
    return legacy.canonical(value).encode("utf-8")


def _original(response):
    return {k: v for k, v in response.items() if k not in
            {"input_snapshot", "input_snapshot_canonical_json", "run_id"}}


def exercise_paged_backtest(auth, alice, bob):
    """Exercise new store with actual runtime role, transactions and RLS."""
    owner = UUID(alice.get("/api/auth/me").json()["uid"])
    foreign = UUID(bob.get("/api/auth/me").json()["uid"])

    def transaction():
        return auth.workspaces.workspace(owner)

    def owner_call(fn, *args):
        with transaction() as c:
            return fn(c, owner, *args)

    def new_saved(label):
        with transaction() as c:
            row = library.save(c, owner, label, "N50", {
                "general": {"tf": 1, "slip": 0.0}, "ind": {}, "cases": []})
            return library.export_owned(c, owner, row["strategy_id"])

    def archive(saved):
        return owner_call(library.archive, saved["strategy_id"],
                          saved["visibility_revision"])

    saved = new_saved("Paged historical report fixture")
    sid, rev = saved["strategy_id"], saved["snapshot_hash"]
    digest = legacy.request_digest({"strategy_id": sid, "snapshot_hash": rev, "days": 1})
    binding = {"dataset_hash": "a" * 64, "receipt_hash": "b" * 64}
    params = dict(binding=binding, recheck_binding=lambda c: deepcopy(binding),
                  max_archive_bytes=64 * 1024 * 1024, max_charts=12,
                  max_legs_per_trade=4, max_trades=12)

    def report(scope, trades):
        return {"strategy_id": scope["strategy_id"],
                "snapshot_hash": scope["snapshot_hash"],
                "backtest_performed": True, "execution_eligible": False,
                "live_orders_enabled": False, "dataset": {"dataset_sha256": "a" * 64},
                "result": {"trades": trades, "stats": {"all": {"net": -0.0}},
                           "meta": {"note": "বাংলা exact JSON", "days": 1},
                           "report": {"settings": scope["settings"]}}}

    def chart_for(trade_id, leg=0, *, padding=0):
        return {"spot": [], "prem": [], "marks": {}, "trade": trade_id,
                "leg": leg, "raw": -0.0, "fixture": "x" * padding}

    # Existing append-only legacy store/read remains available at the new head.
    oldid = uuid4()
    old = report(saved, [{"id": "legacy", "entry": 100.125}])
    old["result"]["stats"]["all"]["net"] = 0
    old_chart = chart_for("legacy")
    with transaction() as c:
        retained_old = legacy.retain(c, owner, oldid, digest, saved, old,
                                     {"0:0": old_chart})
        assert c.execute(text("""SELECT storage_format,attempt_id
          FROM gb_private.completed_backtest_reports WHERE run_id=:r"""),
                         {"r": oldid}).one() == ("legacy_v1", None)
    assert owner_call(legacy.read_owned, str(oldid)) == retained_old
    assert owner_call(legacy.read_chart, str(oldid), 0, 0) == old_chart

    # Padding forces >1 trade page and >1 chart page while staying within
    # production-independent existing byte ceilings. Repetitive synthetic
    # bytes avoid costly network or disk growth in the disposable CI DB.
    padding = 2_200_000
    trades = [
        {"id": "first", "entry": 0.125, "note": "α", "fixture": "t" * padding},
        {"id": "basket", "basket": True, "legs": [{"x": 1.0}, {"x": -0.0}],
         "fixture": "u" * padding},
        {"id": "last", "entry": -0.0, "fixture": "v" * padding},
    ]
    result = report(saved, trades)
    rid = uuid4()
    seen = []

    def assert_invisible(run_id, strategy=saved):
        with transaction() as c:
            _deny(lambda: legacy.read_owned(c, owner, str(run_id)), "not_found")
            ids = [r["run_id"] for r in legacy.list_owned(
                c, owner, strategy["strategy_id"], strategy["snapshot_hash"])["items"]]
            assert str(run_id) not in ids
            for table in ("backtest_paged_attempts", "backtest_paged_pages",
                          "backtest_paged_freezes"):
                # Runtime owner cannot enumerate another private attempt.
                assert c.execute(text(f"SELECT count(*) FROM gb_private.{table} WHERE run_id=:r"),
                                 {"r": run_id}).scalar_one() == 0

    def render(trade):
        assert_invisible(rid)
        seen.append(trade["id"])
        return {f"0:{leg}": chart_for(trade["id"], leg, padding=padding)
                for leg in range(len(trade["legs"]) if trade.get("basket") else 1)}

    retained = paged.retain_paged(transaction, owner, rid, digest, saved,
                                 result, render, **params)
    assert sorted(seen) == ["basket", "first", "last"]
    assert _canonical(_original(retained)) == _canonical(result)
    assert retained["input_snapshot_canonical_json"] == legacy.canonical(saved["settings"])
    assert sha256(retained["input_snapshot_canonical_json"].encode()).hexdigest() == rev

    with transaction() as c:
        header = c.execute(text("""SELECT storage_format,attempt_id,octet_length(charts)
             FROM gb_private.completed_backtest_reports WHERE run_id=:r"""),
                           {"r": rid}).one()
        assert header[0] == "paged_v1" and header[1] is not None and header[2] == 0
        seal = c.execute(text("""SELECT report_sha256,report_bytes,summary_json
             FROM gb_private.backtest_paged_freezes WHERE run_id=:r AND attempt_id=:a"""),
                         {"r": rid, "a": header[1]}).one()
        assert seal[0] == sha256(_canonical(result)).hexdigest()
        assert seal[1] == len(_canonical(result))
        summary = dict(result, result={k: v for k, v in result["result"].items()
                                       if k != "trades"})
        assert bytes(seal[2]) == _canonical(summary)
        for kind in ("chart", "trade"):
            count = c.execute(text("""SELECT count(*) FROM gb_private.backtest_paged_pages
                 WHERE run_id=:r AND attempt_id=:a AND kind=:k"""),
                              {"r": rid, "a": header[1], "k": kind}).scalar_one()
            assert count > 1, (kind, count)

    def no_rerun(*args, **kwargs):
        raise AssertionError("retained report re-rendered or source rechecked")

    # The same receipt must reopen without renderer, archive or fresh source.
    replay_params = dict(params, recheck_binding=no_rerun)
    assert paged.retain_paged(transaction, owner, rid, digest, saved,
                              result, no_rerun, **replay_params) == retained
    assert owner_call(legacy.read_owned, str(rid)) == retained
    _deny(lambda: paged.retain_paged(transaction, owner, rid, "c" * 64, saved,
                                     result, no_rerun, **params), "backtest_run_conflict")
    _deny(lambda: paged.retain_paged(transaction, owner, rid, digest, saved,
                                     result, no_rerun, **dict(params, binding={"different": True})),
          "backtest_run_conflict")
    assert owner_call(legacy.read_owned, str(rid)) == retained

    # A one-trade or one-chart read must not fetch all payloads. Observe
    # actual SQL sent by that owner transaction (not a mocked DB).
    def one_page(fn, *args):
        with transaction() as c:
            queries = []
            def observe(conn, cursor, statement, parameters, context, executemany):
                sql = statement.lower()
                if "backtest_paged_pages" in sql and "payload" in sql and "select" in sql:
                    queries.append(sql)
            event.listen(c, "before_cursor_execute", observe)
            try:
                value = fn(c, owner, str(rid), *args)
            finally:
                event.remove(c, "before_cursor_execute", observe)
            assert len(queries) == 1 and "ordinal" in queries[0], queries
            return value

    assert _canonical(one_page(paged.read_paged_trade, 2)) == _canonical(trades[2])
    expected = chart_for("basket", 1, padding=padding)
    assert _canonical(one_page(paged.read_paged_chart, 1, 1)) == _canonical(expected)
    assert _canonical(one_page(legacy.read_chart, 1, 1)) == _canonical(expected)
    _deny(lambda: owner_call(legacy.read_chart, str(rid), 999, 0), "not_found")

    with auth.workspaces.workspace(foreign) as c:
        for table in ("completed_backtest_reports", "backtest_paged_attempts",
                      "backtest_paged_pages", "backtest_paged_freezes"):
            assert c.execute(text(f"SELECT count(*) FROM gb_private.{table} WHERE run_id=:r"),
                             {"r": rid}).scalar_one() == 0
        _deny(lambda: legacy.read_owned(c, foreign, str(rid)), "not_found")
        _deny(lambda: legacy.read_chart(c, foreign, str(rid), 0, 0), "not_found")
        _deny(lambda: paged.read_paged_trade(c, foreign, str(rid), 0), "not_found")

    with transaction() as c:
        q = {"r": rid, "a": header[1]}
        for stmt in (
            "UPDATE gb_private.backtest_paged_pages SET payload=payload WHERE run_id=:r",
            "DELETE FROM gb_private.backtest_paged_pages WHERE run_id=:r",
            "UPDATE gb_private.backtest_paged_freezes SET report_bytes=report_bytes WHERE run_id=:r",
            "DELETE FROM gb_private.backtest_paged_attempts WHERE run_id=:r",
            "UPDATE gb_private.completed_backtest_reports SET report=report WHERE run_id=:r",
        ):
            def mutate():
                with c.begin_nested():
                    c.execute(text(stmt), q)
            _bad(mutate, DBAPIError)
        c.execute(text("SELECT set_config('gb.backtest_attempt_id',:a,true)"),
                  {"a": str(header[1])})
        def extend_sealed():
            with c.begin_nested():
                c.execute(text("""INSERT INTO gb_private.backtest_paged_pages
                  (owner_id,run_id,attempt_id,kind,ordinal,descriptor,raw_bytes,
                   compressed_bytes,raw_sha256,compressed_sha256,payload)
                  SELECT owner_id,run_id,attempt_id,kind,ordinal+999,
                         jsonb_set(descriptor,'{ordinal}',to_jsonb(ordinal+999)),raw_bytes,
                         compressed_bytes,raw_sha256,compressed_sha256,payload
                  FROM gb_private.backtest_paged_pages
                  WHERE run_id=:r AND attempt_id=:a AND kind='chart' AND ordinal=0"""), q)
        _bad(extend_sealed, DBAPIError)

    # A caller with one private attempt cannot freeze an incomplete manifest.
    # Clone a published fixture's immutable metadata but deliberately omit
    # one trade page. This probes the SQL guard independently of the writer.
    missing_run, missing_attempt = uuid4(), uuid4()
    with transaction() as c:
        q = {"r": rid, "a": header[1], "new_r": missing_run, "new_a": missing_attempt}
        c.execute(text("SELECT set_config('gb.backtest_attempt_id',:a,true)"),
                  {"a": str(missing_attempt)})
        created = c.execute(text("""INSERT INTO gb_private.backtest_paged_attempts
             (owner_id,run_id,attempt_id,strategy_id,revision_hash,request_hash,input_snapshot,source_hash)
             SELECT owner_id,:new_r,:new_a,strategy_id,revision_hash,request_hash,input_snapshot,source_hash
             FROM gb_private.backtest_paged_attempts WHERE run_id=:r AND attempt_id=:a"""), q)
        assert created.rowcount == 1
        copied = c.execute(text("""INSERT INTO gb_private.backtest_paged_pages
             (owner_id,run_id,attempt_id,kind,ordinal,descriptor,raw_bytes,compressed_bytes,
              raw_sha256,compressed_sha256,payload)
             SELECT owner_id,:new_r,:new_a,kind,ordinal,descriptor,raw_bytes,compressed_bytes,
                    raw_sha256,compressed_sha256,payload
             FROM gb_private.backtest_paged_pages WHERE run_id=:r AND attempt_id=:a
              AND NOT (kind='trade' AND ordinal=0)"""), q)
        assert copied.rowcount > 1
        def freeze_incomplete():
            with c.begin_nested():
                c.execute(text("""INSERT INTO gb_private.backtest_paged_freezes
                     (owner_id,run_id,attempt_id,report_sha256,report_bytes,summary_json,
                      trade_manifest,chart_manifest)
                     SELECT owner_id,:new_r,:new_a,report_sha256,report_bytes,summary_json,
                            trade_manifest,chart_manifest
                     FROM gb_private.backtest_paged_freezes WHERE run_id=:r AND attempt_id=:a"""), q)
        try:
            freeze_incomplete()
        except DBAPIError as exc:
            assert getattr(exc.orig, "sqlstate", getattr(exc.orig, "pgcode", None)) == "23514"
        else:
            raise AssertionError("incomplete page manifest was frozen")
        assert c.execute(text("""SELECT count(*) FROM gb_private.backtest_paged_freezes
              WHERE run_id=:r"""), {"r": missing_run}).scalar_one() == 0
    assert_invisible(missing_run)

    # Invalid chart shape, missing leg identity, and oversize payload never
    # publish a completed report, regardless of already-staged trade pages.
    for bad_render in (
        lambda t: {"0:0": None},
        lambda t: {},
        lambda t: {"0:0": {"oversize": "x" * (4 * 1024 * 1024)}},
    ):
        broken = uuid4()
        _bad(lambda: paged.retain_paged(transaction, owner, broken, digest, saved,
                                        result, bad_render, **params), (ValueError, Denied))
        assert_invisible(broken)
    partial = uuid4()
    partial_seen = []
    def interrupted(trade):
        assert_invisible(partial)
        partial_seen.append(trade["id"])
        if trade["id"] == "last":
            raise RuntimeError("synthetic partial abort")
        return {f"0:{leg}": chart_for(trade["id"], leg, padding=padding)
                for leg in range(len(trade["legs"]) if trade.get("basket") else 1)}
    _bad(lambda: paged.retain_paged(transaction, owner, partial, digest, saved,
                                    result, interrupted, **params), (RuntimeError, Denied))
    assert len(partial_seen) == 3
    assert_invisible(partial)

    # Changed source receipt between staging and sealing cannot be retained.
    drift = uuid4()
    _deny(lambda: paged.retain_paged(transaction, owner, drift, digest, saved,
              result, lambda t: {f"0:{j}": chart_for(t["id"], j)
                                  for j in range(len(t["legs"]) if t.get("basket") else 1)},
              **dict(params, recheck_binding=lambda c: {**binding, "dataset_hash": "d" * 64})),
          "backtest_report_scope_mismatch")
    assert_invisible(drift)

    # A strategy archived after staging starts cannot acquire a new report.
    stale = new_saved("Paged stale active revision fixture")
    staleid = uuid4()
    stale_digest = legacy.request_digest({"strategy_id": stale["strategy_id"],
                                         "snapshot_hash": stale["snapshot_hash"], "days": 1})
    archived = []
    def archive_during_render(trade):
        if not archived:
            archive(stale)
            archived.append(True)
        return {"0:0": chart_for(trade["id"])}
    _deny(lambda: paged.retain_paged(transaction, owner, staleid, stale_digest, stale,
             report(stale, [{"id": "stale"}]), archive_during_render, **params))
    assert archived
    assert_invisible(staleid, stale)
    from test_backtest_result_views_pg import exercise_backtest_result_views
    exercise_backtest_result_views(auth,owner,foreign,rid,oldid,result,old,partial)
    archive(saved)
    print("PAGED COMPLETED REPORT PG PASS: legacy, exact UTF-8 witness, retry/conflict, "
          "bounded one-page reads, owner RLS, immutable seal, invalid/partial/source-drift "
          "abort, stale revision and no source rerun", flush=True)
