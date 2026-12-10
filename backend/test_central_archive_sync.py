"""Durable bounded sync orchestration; no production network or mutation."""
import datetime as dt
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch
import central_archive_sync as sync
import central_sync
from equity_ingest import SCHEMA

TODAY=dt.date(2026,12,6)
NOW=dt.datetime(2026,12,6,12,tzinfo=dt.timezone.utc)
ISIN="INE000A01001"


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.home=Path(self.temp.name)
        self.path=self.home/"checkpoint.json"
        self.settings=sync.config(dict(version=1,first="2026-01-01",
             datasets=["catalog","daily_recent","daily_history","actions"],reserve_bytes=10**9,steps_per_cycle=4),TODAY)
        self.state=sync.initial_state(self.settings)
        self.pool=Mock()
        self.receipts=[]
        self.apply=Mock(return_value=dict(state="imported",observations=1,sha256="a"*64))
    def tearDown(self):self.temp.cleanup()

    def cycle(self,plan,**kwargs):
        return sync.cycle(self.home,self.pool,self.settings,self.state,self.path,
            clock=lambda:NOW,free=lambda:10**12,paused=lambda:False,
            plan_fn=plan,apply_fn=self.apply,receipt_fn=lambda p,r:self.receipts.append(r),**kwargs)

    def test_config_and_state_validation(self):
        self.assertEqual(sync.validate_state(None,self.settings),self.state)
        for patch in (dict(first=TODAY.isoformat()),dict(steps_per_cycle=65),dict(reserve_bytes=1),
                      dict(datasets=["daily_recent"]),dict(datasets=["catalog","catalog"])):
            with self.assertRaises(ValueError):sync.config(dict(self.settings,**patch),TODAY)
        with self.assertRaises(ValueError):sync.validate_state(dict(self.state,settings_digest="bad"),self.settings)

    def test_private_checkpoint_atomic_and_symlink_rejection(self):
        sync.atomic_write(self.path,self.state)
        self.assertEqual(sync.read_private(self.path),self.state)
        self.assertEqual(self.path.stat().st_mode&0o777,0o600)
        self.path.chmod(0o644)
        with self.assertRaises(PermissionError):sync.read_private(self.path)
        self.path.chmod(0o600)
        link=self.home/"link";link.symlink_to(self.path)
        with self.assertRaises(OSError):sync.read_private(link)
        with sync.worker_lock(self.home/"lock"):
            with self.assertRaises(BlockingIOError):
                with sync.worker_lock(self.home/"lock"):pass

    def test_opt_in_existing_scheduler(self):
        self.assertNotIn("pg_archive",[j[0] for j in central_sync.plan(self.home,{},TODAY)])
        sync.atomic_write(self.home/".pg_archive_sync.enabled",self.settings)
        self.assertIn("pg_archive",[j[0] for j in central_sync.plan(self.home,{},TODAY)])

    def test_unattended_archive_uses_the_configured_server_vault_and_port(self):
        from contextlib import redirect_stdout
        from io import StringIO
        vault_dir=self.home/"stage"/"runtime"
        opt_dir=self.home/"override"/"runtime"
        statefile=self.home/".pg_archive_sync.enabled"
        sync.atomic_write(statefile,self.settings)
        with patch.dict(os.environ,{"GB_RUNTIME_DIR":str(vault_dir),"GB_PG_PORT":"6543"}), \
                patch("credential_vault.LocalVault") as vault, \
                patch("pg_provision.credentials",return_value={"ingest":"fixture"}) as credentials, \
                patch("pg_runtime.RuntimePool",return_value=self.pool) as factory, \
                patch.object(sync,"restore_checkpoint",return_value=self.state), \
                patch.object(sync,"cycle",return_value=[]), redirect_stdout(StringIO()):
            self.assertEqual(sync.main(["sync","--home",str(self.home)]),0)
            vault.assert_called_once_with(vault_dir)
            credentials.assert_called_once_with(vault.return_value,6543)
            factory.assert_called_once_with("ingest","fixture",port=6543,pool_size=1)
            self.assertEqual(sync.main(["sync","--home",str(self.home),"--directory",str(opt_dir),"--port","5437"]),0)
            vault.assert_called_with(opt_dir)
            credentials.assert_called_with(vault.return_value,5437)
            factory.assert_called_with("ingest","fixture",port=5437,pool_size=1)

    def test_rotation_and_cursor_advances_after_durable_receipt(self):
        def plan(home,lane,cursor,settings,today):
            return dict(test=lane),dict(first="fixture"),dict(after=ISIN) if lane=="actions" else None
        out=self.cycle(plan)
        self.assertEqual([r["scope"]["lane"] for r in out],self.settings["datasets"])
        self.assertEqual(self.state["lanes"]["actions"]["cursor"],dict(after=ISIN))
        self.assertEqual(sync.read_private(self.path),self.state)
        self.assertEqual(len(self.receipts),4)
        self.assertEqual(len({r["run_id"] for r in self.receipts}),1)
        self.assertEqual([r["sequence"] for r in self.receipts],list(range(4)))

    def test_failed_lane_retains_cursor_and_other_lanes_continue(self):
        def plan(home,lane,cursor,settings,today):
            if lane=="daily_recent":raise ValueError("bad source")
            if lane=="actions":raise FileNotFoundError()
            return dict(test=lane),{},None
        out=self.cycle(plan)
        self.assertEqual([r["state"] for r in out],["imported","failed","imported","source_unavailable"])
        self.assertEqual(self.state["lanes"]["daily_recent"]["cursor"],sync.first_cursor("daily_recent",self.settings,TODAY))
        self.assertGreater(self.state["lanes"]["daily_recent"]["next_at"],int(NOW.timestamp()))
        self.assertEqual(out[1]["error_code"],"ValueError")
        self.assertEqual(out[-1]["error_code"],"source_missing")
        self.assertEqual(sync.retry_delay(100),sync.MAX_RETRY)

    def test_receipt_failure_does_not_advance_checkpoint(self):
        def fail(*args):raise RuntimeError("receipt unavailable")
        with self.assertRaises(RuntimeError):
            sync.cycle(self.home,self.pool,self.settings,self.state,self.path,clock=lambda:NOW,
                free=lambda:10**12,paused=lambda:False,plan_fn=lambda *a:({}, {},None),
                apply_fn=self.apply,receipt_fn=fail)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.state,sync.initial_state(self.settings))

    def test_pause_and_low_storage_before_and_after_plan(self):
        plan=Mock(return_value=({}, {},None))
        for paused,free in ((True,10**12),(False,0)):
            out=sync.cycle(self.home,self.pool,self.settings,self.state,self.path,clock=lambda:NOW,
                 free=lambda:free,paused=lambda:paused,plan_fn=plan,apply_fn=self.apply,receipt_fn=Mock())
            self.assertEqual(out,[])
        plan.assert_not_called()
        checks=iter([10**12,0])
        out=sync.cycle(self.home,self.pool,self.settings,self.state,self.path,clock=lambda:NOW,
            free=lambda:next(checks),paused=lambda:False,plan_fn=plan,apply_fn=self.apply,receipt_fn=Mock())
        self.assertEqual(out[0]["state"],"low_storage")
        self.apply.assert_not_called()
        self.assertEqual(self.state["lanes"]["catalog"]["cursor"],{})

    def test_existing_daily_source_includes_inactive_history(self):
        p=self.home/"gb_equity.db"
        with sqlite3.connect(p) as c:
            c.executescript(SCHEMA)
            c.execute("INSERT INTO universe VALUES(?, 'FIXTUREA',NULL,'EQ',NULL,0,'2026-01-01','{}')",(ISIN,))
            c.execute("INSERT INTO daily_bars VALUES(?,'2026-01-05','yahoo',100,105,95,101,100,NULL,NULL,NULL,'2026-01-06T18:00:00+05:30')",(ISIN,))
        cursor=sync.first_cursor("daily_history",self.settings,TODAY)
        plan,scope,nxt=sync.step_plan(self.home,"daily_history",cursor,self.settings,TODAY)
        self.assertEqual(scope["isins"],[ISIN])
        self.assertEqual(plan["observations"][0]["trade_day"],"2026-01-05")
        self.assertIsNone(nxt)
        self.assertEqual(sync.first_cursor("daily_recent",self.settings,TODAY)["first"],"2026-11-06")

    def test_daily_basis_exact_revision(self):
        path=self.home/'gb_equity.db';day='2026-01-05';stamp='2026-01-06T18:00:00+05:30'
        with sqlite3.connect(path) as c:
            c.executescript(SCHEMA)
            c.execute("INSERT INTO universe VALUES(?, 'FIXTUREA',NULL,'EQ',NULL,1,'2026-01-01','{}')",(ISIN,))
            c.execute("INSERT INTO daily_bars VALUES(?,?,'yahoo',100,105,95,101,100,99,NULL,NULL,?)",(ISIN,day,stamp))
            c.execute("INSERT INTO daily_price_basis VALUES(?,?,'yahoo',?,'auto_adjust_false')",(ISIN,day,stamp))
            request=dict(period="max",interval="1d",auto_adjust=False)
            c.execute("INSERT INTO daily_fetch_requests VALUES(?,?,'yahoo',?,?)",(ISIN,day,stamp,json.dumps(request)))
        cursor=sync.first_cursor('daily_history',self.settings,TODAY)
        plan,_,_=sync.step_plan(self.home,'daily_history',cursor,self.settings,TODAY)
        self.assertEqual(plan['observations'][0]['price_basis'],'auto_adjust_false')
        self.assertEqual(plan['observations'][0]['request_window'],request)
        self.assertEqual(plan['observations'][0]['source_fields']['adjusted_close'],'99.00000000')
        with sqlite3.connect(path) as c:c.execute("UPDATE daily_bars SET fetched_at='2026-01-07T18:00:00+05:30'")
        plan,_,_=sync.step_plan(self.home,'daily_history',cursor,self.settings,TODAY)
        self.assertNotIn('price_basis',plan['observations'][0]);self.assertNotIn('request_window',plan['observations'][0])
        with sqlite3.connect(path) as c:
            c.execute('DROP TABLE daily_price_basis');c.execute('DROP TABLE daily_fetch_requests')
        legacy,_,_=sync.step_plan(self.home,'daily_history',cursor,self.settings,TODAY)
        self.assertEqual(legacy,plan)

    def test_postgres_checkpoint_resume(self):
        self.cycle(lambda *a:({}, {},None))
        checkpoint=self.receipts[-1]['scope']['checkpoint']
        self.assertEqual(checkpoint,self.state)
        # A missing or stale local file is not an authoritative cursor.
        self.path.unlink()
        from unittest.mock import MagicMock
        pool=MagicMock();conn=pool.transaction.return_value.__enter__.return_value
        conn.execute.return_value.scalar_one_or_none.return_value=checkpoint
        self.assertEqual(sync.restore_checkpoint(pool,self.settings),self.state)
        self.assertIn('sync_run_receipts',str(conn.execute.call_args.args[0]))
        conn.execute.return_value.scalar_one_or_none.return_value=None
        self.assertEqual(sync.restore_checkpoint(pool,self.settings),sync.initial_state(self.settings))

    def test_empty_window_is_not_coverage_success(self):
        r=sync.apply(self.pool,"daily_history",None)
        self.assertEqual(r["state"],"source_empty")
        self.assertEqual(r["observations"],0)
        self.assertIsNone(r["sha256"])

    def test_checkpoint_rejects_ambiguous_json_and_state(self):
        self.path.touch(mode=0o600)
        for raw in ('{"version":1,"version":2}', '{"version": NaN}'):
            with self.subTest(raw=raw),self.assertRaisesRegex(ValueError,"duplicate|non-finite"):
                self.path.write_text(raw)
                sync.read_private(self.path)
        with self.assertRaises(ValueError):sync.config(dict(self.settings,version=True),TODAY)
        with self.assertRaises(ValueError):sync.validate_state(dict(self.state,version=1.0),self.settings)
        bad=dict(cursor={},next_at=0,failures=0,last_state="unknown")
        with self.assertRaisesRegex(ValueError,"checkpoint state"):
            sync.validate_state(dict(self.state,lanes={"catalog":bad}),self.settings)

    def test_apply_failure_or_pause_retains_the_durable_cursor(self):
        old=dict(after=ISIN)
        attempted=dict(after="INE000B01002")
        cases=(
            (dict(state="paused",observations=0,sha256=None),"paused"),
            (dict(state="failed",observations=0,sha256=None),"failed"),
            (dict(state="imported",observations=True,sha256="a"*64),"failed"),
            (dict(state="imported",observations=1,sha256=None),"failed"),
            (dict(state="source_empty",observations=1,sha256="a"*64),"failed"),
            (dict(state="unknown",observations=0,sha256=None),"failed"),
            (dict(state="already_imported",observations=1,sha256="bad"),"failed"),
        )
        for returned,expected in cases:
            with self.subTest(returned=returned):
                self.state=sync.initial_state(self.settings)
                self.state["lanes"]["catalog"]=dict(cursor=old,next_at=0,failures=0,last_state="failed")
                self.receipts.clear()
                self.apply.return_value=returned
                first=self.cycle(lambda *args:({}, {},attempted))[0]
                self.assertEqual(first["state"],expected)
                self.assertEqual(first["observations"],0)
                self.assertEqual(first["scope"]["checkpoint"]["lanes"]["catalog"]["cursor"],old)
                self.assertEqual(self.state["lanes"]["catalog"]["cursor"],old)
                self.assertEqual(sync.read_private(self.path), self.state)

    def test_canonical_receipt_must_match_plan_observation_count(self):
        expected=dict(sha256="a"*64,observations=2)
        with patch.object(sync.pg_index_minutes,"report",return_value=expected),patch.object(
                sync.pg_index_minutes,"apply_plan") as apply:
            for count in (1,True,2.0,None):
                with self.subTest(count=count),self.assertRaisesRegex(ValueError,"receipt mismatch"):
                    apply.return_value=dict(expected,state="imported",observations=count)
                    sync.apply(self.pool,"index_minute",{})
            apply.return_value=dict(expected,state="already_imported")
            self.assertEqual(sync.apply(self.pool,"index_minute",{}),apply.return_value)

    def test_derivative_opt_in_preserves_existing_checkpoints(self):
        old=sync.initial_state(self.settings)
        old["lanes"]["catalog"]=dict(cursor=None,next_at=123,failures=0,last_state="imported")
        old["next_lane"]=1
        extended=sync.config(dict(self.settings,datasets=self.settings["datasets"]+list(sync.DERIVATIVE_LANES)),TODAY)
        migrated=sync.validate_state(old,extended)
        self.assertEqual(migrated["lanes"],old["lanes"])
        self.assertEqual(migrated["next_lane"],1)
        self.assertNotEqual(migrated["settings_digest"],old["settings_digest"])
        self.assertEqual(sync.validate_state(migrated,extended),migrated)
        with self.assertRaises(ValueError):sync.validate_state(old,dict(extended,reserve_bytes=2*10**9))

    def test_derivative_recent_and_history_split(self):
        settings=sync.config(dict(self.settings,datasets=list(sync.DERIVATIVE_LANES)),TODAY)
        for lane in sync.DERIVATIVE_LANES:
            cursor=sync.first_cursor(lane,settings,TODAY)
            if lane.endswith("_recent"):
                self.assertEqual(cursor["first"],"2026-11-06")
                self.assertEqual(cursor["end"],"2026-12-05")
                self.assertEqual(sync.finished_delay(lane),900)
            else:
                self.assertEqual(cursor["first"],"2026-01-01")
                self.assertEqual(cursor["end"],"2026-11-05")
            self.assertIn(sync.dataset(lane),("dhan_history","upstox_futures","upstox_options"))
            sync.validate_cursor(lane,cursor,settings,TODAY)

    def test_real_derivative_lane_page_and_terminal_cursor(self):
        from test_derivative_archive import fixture_options
        p=self.home/"gb_opt.db"
        fixture_options(p)
        settings=sync.config(dict(self.settings,datasets=["upstox_options_recent"]),TODAY)
        cursor=sync.first_cursor("upstox_options_recent",settings,TODAY)
        plan,scope,nxt=sync.step_plan(self.home,"upstox_options_recent",cursor,settings,TODAY)
        self.assertEqual(plan["identity"]["option_type"],"CE")
        self.assertEqual(len(plan["observations"]),4)
        self.assertEqual(nxt["after"],dict(key=1,time=None))
        plan,scope,nxt=sync.step_plan(self.home,"upstox_options_recent",nxt,settings,TODAY)
        self.assertEqual(plan["identity"]["option_type"],"PE")
        self.assertEqual(plan["observations"],[])
        self.assertIsNotNone(nxt)
        plan,scope,nxt=sync.step_plan(self.home,"upstox_options_recent",nxt,settings,TODAY)
        self.assertIsNone(plan)
        self.assertIsNone(nxt)

    def test_derivative_cursor_loop_is_rejected_before_import(self):
        lane="upstox_options_recent"
        self.settings=sync.config(dict(self.settings,datasets=[lane]),TODAY)
        self.state=sync.initial_state(self.settings)
        original=sync.first_cursor(lane,self.settings,TODAY)
        plan=Mock(return_value=({"fixture":True},{},dict(original)))
        result=self.cycle(plan)
        self.assertEqual(plan.call_count,1)
        self.apply.assert_not_called()
        self.assertEqual(result[0]["state"],"failed")
        self.assertEqual(result[0]["error_code"],"cursor_stalled")
        self.assertEqual(self.state["lanes"][lane]["cursor"],original)
        self.assertGreater(self.state["lanes"][lane]["next_at"],int(NOW.timestamp()))

    def test_derivative_metadata_only_does_not_report_market_observations(self):
        from test_derivative_archive import fixture_options
        lane="upstox_options_recent"
        fixture_options(self.home/"gb_opt.db")
        self.settings=sync.config(dict(self.settings,datasets=[lane]),TODAY)
        self.state=sync.initial_state(self.settings)
        original=sync.first_cursor(lane,self.settings,TODAY)
        _,_,following=sync.step_plan(self.home,lane,original,self.settings,TODAY)
        self.state["lanes"][lane]=dict(cursor=following,next_at=0,failures=0,last_state="imported")
        self.apply.side_effect=sync.apply
        def commit(pool,plan,expected):
            return dict(sync.derivative_plans.report(plan),state="already_imported")
        with unittest.mock.patch.object(sync.derivative_store,"apply_plan",side_effect=commit) as written:
            receipts=self.cycle(sync.step_plan)
        self.assertEqual(written.call_count,1)
        self.assertEqual(receipts[0]["state"],"source_empty")
        self.assertEqual(receipts[0]["observations"],0)
        self.assertIsNotNone(receipts[0]["source_digest"])
        self.assertEqual(receipts[0]["scope"]["archive_evidence"]["coverage"],"no_observations")
        self.assertFalse(receipts[0]["scope"]["archive_evidence"]["coverage_verified"])
        self.assertIsNone(receipts[0]["scope"]["archive_evidence"]["observed_through"])

    def test_dhan_cursor_receipt_does_not_infer_expired_contract_for_roll(self):
        from test_derivative_archive import fixture_dhan
        lane="dhan_history_recent"
        fixture_dhan(self.home/"gb_dhan.db")
        settings=sync.config(dict(self.settings,datasets=[lane]),TODAY)
        cursor=sync.first_cursor(lane,settings,TODAY)
        found={}
        while cursor is not None:
            plan,scope,cursor=sync.step_plan(self.home,lane,cursor,settings,TODAY)
            if plan is not None:
                found[plan["identity"]["identity_kind"]]=scope["archive_evidence"]
        rolling=found["rolling_relative"]
        self.assertEqual(rolling["provider"],"dhan")
        self.assertIsNone(rolling["expiry"])
        self.assertIsNone(rolling["lot_size"])
        self.assertEqual(rolling["contract_mapping"],"rolling_relative_only")
        self.assertFalse(rolling["coverage_verified"])
        self.assertIsNotNone(rolling["observed_through"])
        self.assertEqual(found["provider_security"]["contract_mapping"],"provider_security_only")

    def test_missing_derivative_source_not_complete(self):
        settings=sync.config(dict(self.settings,datasets=["dhan_history_recent"]),TODAY)
        cursor=sync.first_cursor("dhan_history_recent",settings,TODAY)
        with self.assertRaises(FileNotFoundError):
            sync.step_plan(self.home,"dhan_history_recent",cursor,settings,TODAY)


    def test_universe_archive_replays_refresh_rename_and_absence(self):
        from test_reference_coverage import fixture_rows,fixture_csv,refresh_fixture
        from gb_backend.database import reference_plans as plans
        rows=fixture_rows()
        isin=rows[1][6]
        old=rows[1][0]
        path=self.home/"gb_equity.db"
        with sqlite3.connect(path) as c:
            c.executescript(SCHEMA)
            self.assertEqual(refresh_fixture(c,fixture_csv(rows),"2025-12-01"),150)
            rows[1][0]="GBFIXTURENEW"
            self.assertEqual(refresh_fixture(c,fixture_csv(rows),"2025-12-02"),150)
            self.assertEqual(refresh_fixture(c,fixture_csv(rows[:1]+rows[2:]),"2025-12-03"),149)
        settings=sync.config(dict(self.settings,datasets=["universe"]),TODAY)
        cursor=sync.first_cursor("universe",settings,TODAY)
        all_rows=[]
        while cursor is not None:
            plan,_,cursor=sync.step_plan(self.home,"universe",cursor,settings,TODAY)
            self.assertEqual(sync.reference_store._verify_plan(plan),plans.report(plan))
            all_rows.extend(plan["observations"])
        key=plans.universe_row(isin,old,None,rows[1][2],None,1,"2025-12-01")["instrument_id"]
        evidence=[r for r in all_rows if r["instrument_id"]==key]
        self.assertEqual([(r["symbol"],r["active"]) for r in evidence],
                         [(old,True),("GBFIXTURENEW",True),("GBFIXTURENEW",False)])
        # Historical archive replay may not retroactively attach latest metadata.
        self.assertTrue(all(r["paid_up_value"] is None and r["market_lot"] is None
                            and r["face_value"] is None for r in evidence))

    def test_catalog_failure_blocks_dependents_not_independent_lanes(self):
        def plan(home,lane,cursor,settings,today):
            if lane=="catalog":raise FileNotFoundError()
            return dict(test=lane),{},None
        out=self.cycle(plan)
        self.assertEqual([(r["scope"]["lane"],r["state"]) for r in out],
                         [("catalog","source_unavailable"),("actions","imported")])
        self.assertNotIn("daily_recent",self.state["lanes"])
        self.assertNotIn("daily_history",self.state["lanes"])
        self.state["lanes"]["catalog"]["next_at"]=0
        out=self.cycle(lambda *a:({}, {},None))
        self.assertEqual([r["scope"]["lane"] for r in out],
                         ["catalog","daily_recent","daily_history"])

    def test_restore_durable_checkpoint_after_derivative_extension(self):
        from unittest.mock import MagicMock
        self.cycle(lambda *a:({}, {},None))
        old=self.receipts[-1]["scope"]["checkpoint"]
        extended=sync.config(dict(self.settings,datasets=self.settings["datasets"]+list(sync.DERIVATIVE_LANES)),TODAY)
        pool=MagicMock()
        conn=pool.transaction.return_value.__enter__.return_value
        scalar=conn.execute.return_value.scalar_one_or_none
        scalar.side_effect=[None,old]
        expected=sync.validate_state(old,extended)
        self.assertEqual(sync.restore_checkpoint(pool,extended),expected)
        self.assertEqual([x.args[1]["digest"] for x in conn.execute.call_args_list],
                         [expected["settings_digest"],old["settings_digest"]])
        # A current-config reset/receipt must win over the old cursor.
        reset=sync.initial_state(extended)
        conn.execute.reset_mock()
        scalar.side_effect=[reset]
        self.assertEqual(sync.restore_checkpoint(pool,extended),reset)
        self.assertEqual(conn.execute.call_count,1)
        # Neither digest has a receipt: a new configuration starts empty.
        scalar.side_effect=[None,None]
        self.assertEqual(sync.restore_checkpoint(pool,extended),reset)
