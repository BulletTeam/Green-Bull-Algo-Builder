"""Rollback-only real PostgreSQL acceptance for paginated Backtest report persistence."""
from contextlib import contextmanager
import json
from uuid import uuid4
from unittest.mock import patch
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


def _fixture(saved):
    def leg(i, j):
        return {"spot": [[i, j, "é"]], "prem": [[i, j, 1.5]], "note": "₹ दिन"}
    trades = [dict(id=0, pnl=10, basket=False), dict(id=1, pnl=-5, basket=True, legs=[{}, {}]),
              dict(id=10, pnl=3, basket=False)]
    charts = {"0:0": leg(0, 0), "1:0": leg(1, 0), "1:1": leg(1, 1), "2:0": leg(2, 0)}
    # key "10:0" would sort before "1:0" as a string; trade index 2 exercises ordering on a bigger list.
    for i in range(3, 12):
        trades.append(dict(id=100 + i, pnl=i, basket=False))
        charts[f"{i}:0"] = leg(i, 0)
    report = dict(backtest_performed=True, live_orders_enabled=False, execution_eligible=False,
                  strategy_id=saved["strategy_id"], snapshot_hash=saved["snapshot_hash"],
                  dataset=dict(dataset_sha256="a" * 64, scope=dict(instrument="N50", option_archive="upstox_option"),
                               reviewed_open_dates=["2025-10-01"]),
                  spot_source="legacy_gb_spot",
                  result=dict(stats=dict(all=dict(net=130)), meta=dict(days=1), trades=trades))
    return report, charts


def exercise_paginated_reports(engine):
    from gb_backend.strategy.pg_strategy_library import save
    from gb_backend.strategy import pg_backtest_reports as reports, backtest_paged_store as paged
    from desk_auth import Denied

    owner, stranger = uuid4(), uuid4()
    settings = dict(general={"tf": 5}, ind={}, cases=[])
    with engine.connect() as c:
        tx = c.begin()
        try:
            for uid, name in ((owner, "paged_owner"), (stranger, "paged_stranger")):
                c.execute(text("""INSERT INTO gb_identity.users
                    (uid,username,password_hash,password_salt,password_iterations,role)
                    VALUES(:u,:n,:z,:z,600000,'trader')"""), dict(u=uid, n=name, z=bytes(32)))
            principal = {"who": owner}

            @contextmanager
            def workspace():
                c.execute(text("SET LOCAL ROLE gb_core_runtime"))
                c.execute(text("SELECT set_config('gb.user_id',:u,true)"), dict(u=str(principal["who"])))
                try:
                    yield c, principal["who"]
                finally:
                    c.execute(text("RESET ROLE"))

            with workspace() as (_, _):
                row = save(c, owner, "Paged fixture", "N50", settings)
            saved = dict(strategy_id=str(row["strategy_id"]), snapshot_hash=row["snapshot_hash"],
                         settings=settings, instrument="N50")
            report, charts = _fixture(saved)
            original = json.loads(json.dumps(report))
            run = uuid4()
            digest = "b" * 64

            first = paged.retain_paged(workspace, owner, run, digest, saved, report, charts)
            assert first["result"]["trades"] == original["result"]["trades"], "trade order or bytes changed"
            assert first["run_id"] == str(run) and first["input_snapshot"] == settings
            assert first["input_snapshot_canonical_json"] == paged.canonical(settings)
            with workspace() as (_, _):
                assert reports.read_owned(c, owner, str(run)) == first
                for key, chart in charts.items():
                    t, l = map(int, key.split(":"))
                    assert reports.read_chart(c, owner, str(run), t, l) == chart, key
                for t, l in ((0, 5), (99, 0)):
                    try:
                        reports.read_chart(c, owner, str(run), t, l)
                        raise AssertionError("missing chart returned")
                    except Denied as exc:
                        assert "not_found" in str(exc)
                # Retry is idempotent; a different request for the same run is a conflict.
                assert paged.retain_paged(workspace, owner, run, digest, saved, json.loads(json.dumps(original)), charts) == first
                try:
                    paged.retain_paged(workspace, owner, run, "c" * 64, saved, json.loads(json.dumps(original)), charts)
                    raise AssertionError("conflicting replay accepted")
                except Denied as exc:
                    assert "backtest_run_conflict" in str(exc)
                assert c.execute(text("SELECT count(*) FROM gb_private.backtest_report_seals")).scalar_one() == 1
                listed = reports.list_owned(c, owner, saved["strategy_id"], saved["snapshot_hash"])
                assert [i["run_id"] for i in listed["items"]] == [str(run)]
                assert listed["items"][0]["stats"] == {"net": 130} and listed["items"][0]["meta"] == {"days": 1}

            # Legacy rows stay readable and new/old reads agree except for the run id.
            legacy_run = uuid4()
            with workspace() as (_, _):
                legacy = reports.retain(c, owner, legacy_run, digest, saved, json.loads(json.dumps(original)), charts)
                assert reports.read_owned(c, owner, str(legacy_run)) == legacy
                assert {k: v for k, v in legacy.items() if k != "run_id"} == {k: v for k, v in first.items() if k != "run_id"}
                assert reports.read_chart(c, owner, str(legacy_run), 1, 1) == reports.read_chart(c, owner, str(run), 1, 1)
                assert len(reports.list_owned(c, owner, saved["strategy_id"], saved["snapshot_hash"])["items"]) == 2
            with workspace() as (_, _):
                # A run sealed in one table is never re-sealed in the other; the original is returned.
                assert reports.retain(c, owner, run, digest, saved, json.loads(json.dumps(original)), charts) == first
                assert c.execute(text("SELECT count(*) FROM gb_private.completed_backtest_reports WHERE run_id=:r"), dict(r=run)).scalar_one() == 0

            # Immutability and owner isolation.
            with workspace() as (_, _):
                for sql in ("UPDATE gb_private.backtest_report_pages SET ordinal=ordinal WHERE false",
                            "UPDATE gb_private.backtest_report_seals SET run_id=run_id WHERE false",
                            "DELETE FROM gb_private.backtest_report_seals WHERE false"):
                    try:
                        with c.begin_nested():
                            c.execute(text(sql))
                        raise AssertionError("immutable report storage mutated")
                    except DBAPIError:
                        pass
                assert c.execute(text("DELETE FROM gb_private.backtest_report_pages WHERE run_id=:r"), dict(r=run)).rowcount == 0
                pages = c.execute(text("SELECT count(*) FROM gb_private.backtest_report_pages WHERE run_id=:r"), dict(r=run)).scalar_one()
                assert pages >= 2
            principal["who"] = stranger
            with workspace() as (_, _):
                try:
                    reports.read_owned(c, stranger, str(run))
                    raise AssertionError("foreign report visible")
                except Denied:
                    pass
                assert c.execute(text("SELECT count(*) FROM gb_private.backtest_report_pages")).scalar_one() == 0
                try:
                    with c.begin_nested():
                        c.execute(text("""INSERT INTO gb_private.backtest_report_pages
                            (owner_id,run_id,kind,ordinal,revision_hash,request_hash,raw_bytes,raw_sha256,compressed_sha256,payload)
                            VALUES(:o,:r,'trade',99,:h,:h,2,:h,encode(sha256('x'::bytea),'hex'),'x'::bytea)"""),
                            dict(o=owner, r=run, h="d" * 64))
                    raise AssertionError("foreign staging accepted")
                except DBAPIError:
                    pass
            principal["who"] = owner

            # Forged/stale seals: manifest without pages, or pages bound to another request, are rejected.
            staged_run = uuid4()
            with workspace() as (_, _):
                row = c.execute(text("""SELECT * FROM gb_private.backtest_report_seals WHERE run_id=:r"""), dict(r=run)).mappings().one()
                cols = ["owner_id", "strategy_id", "revision_hash", "request_hash", "input_snapshot", "input_snapshot_json",
                        "dataset_sha256", "source_binding", "summary", "summary_json", "report_sha256", "report_bytes",
                        "trade_manifest", "chart_manifest", "stored_bytes"]
                params = {k: (json.dumps(row[k]) if k in ("input_snapshot", "source_binding", "summary", "trade_manifest", "chart_manifest") else row[k])
                          for k in cols}
                sql = ("INSERT INTO gb_private.backtest_report_seals(run_id," + ",".join(cols) + ") VALUES(:run_id," +
                       ",".join((f"CAST(:{k} AS jsonb)" if k in ("input_snapshot", "source_binding", "summary", "trade_manifest", "chart_manifest") else f":{k}") for k in cols) + ")")
                try:
                    with c.begin_nested():
                        c.execute(text(sql), dict(params, run_id=staged_run))
                    raise AssertionError("seal without staged pages accepted")
                except DBAPIError:
                    pass
                # Copy the real pages under a different request hash: same bytes, stale binding.
                c.execute(text("""INSERT INTO gb_private.backtest_report_pages
                    (owner_id,run_id,kind,ordinal,revision_hash,request_hash,raw_bytes,raw_sha256,compressed_sha256,payload)
                    SELECT owner_id,:n,kind,ordinal,revision_hash,:bad,raw_bytes,raw_sha256,compressed_sha256,payload
                    FROM gb_private.backtest_report_pages WHERE run_id=:r"""), dict(n=staged_run, r=run, bad="e" * 64))
                try:
                    with c.begin_nested():
                        c.execute(text(sql), dict(params, run_id=staged_run))
                    raise AssertionError("seal with another request's pages accepted")
                except DBAPIError:
                    pass
                assert c.execute(text("SELECT count(*) FROM gb_private.backtest_report_seals WHERE run_id=:r"), dict(r=staged_run)).scalar_one() == 0
                # Unsealed staging may be discarded by its owner; sealed pages cannot.
                assert c.execute(text("DELETE FROM gb_private.backtest_report_pages WHERE run_id=:r"), dict(r=staged_run)).rowcount > 0

            # A failed stage leaves no page and no seal (chart missing for trade 3).
            broken = dict(charts)
            del broken["3:0"]
            bad_run = uuid4()
            bad_report = json.loads(json.dumps(original))
            try:
                paged.retain_paged(workspace, owner, bad_run, digest, saved, bad_report, broken)
                raise AssertionError("incomplete chart map sealed")
            except ValueError:
                pass
            with workspace() as (_, _):
                for table in ("backtest_report_pages", "backtest_report_seals"):
                    assert c.execute(text(f"SELECT count(*) FROM gb_private.{table} WHERE run_id=:r"), dict(r=bad_run)).scalar_one() == 0
                assert reports.previous(c, owner, bad_run, digest, saved["strategy_id"], saved["snapshot_hash"]) is None

            # Storage bound is enforced before new staging, without changing existing caps.
            with patch.object(paged, "MAX_OWNER_STORED", 1):
                try:
                    paged.retain_paged(workspace, owner, uuid4(), digest, saved, json.loads(json.dumps(original)), charts)
                    raise AssertionError("owner storage quota ignored")
                except ValueError as exc:
                    assert "quota" in str(exc)
            with workspace() as (_, _):
                stored, summary = c.execute(text("SELECT stored_bytes,octet_length(summary_json) FROM gb_private.backtest_report_seals WHERE run_id=:r"), dict(r=run)).one()
                payload = c.execute(text("SELECT sum(octet_length(payload)) FROM gb_private.backtest_report_pages WHERE run_id=:r"), dict(r=run)).scalar_one()
                assert stored == payload + summary > 0
        finally:
            tx.rollback()
    print("PAGINATED BACKTEST PG PASS: exact ordered report/chart pages, atomic seal, idempotent retry, forged/stale/foreign rejection, immutability, legacy parity, quota, failed-stage cleanup", flush=True)
