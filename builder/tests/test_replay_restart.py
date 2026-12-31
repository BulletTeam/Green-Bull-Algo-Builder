import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


def fixture(directory, phase):
    if phase.startswith("mongo-"):
        phase = phase.removeprefix("mongo-")
        dbname = "gb_test_" + hashlib.sha256(directory.encode()).hexdigest()[:24]
        gb.STORE = gb.MongoStore(uri=os.environ["GB_TEST_MONGO"], dbname=dbname, key_dir=directory)
        checkpoint_dir = gb.STORE.paper_checkpoint_dir(directory)
    else:
        gb.STORE = gb.SQLiteStore(os.path.join(directory, "app.db"))
        checkpoint_dir = directory
    d = gb.Data()
    d.du = gb.np.array([1, 2])
    d.t = gb.np.array([day * 1440 + 560 + i for day in d.du for i in range(3)])
    d.o = d.h = d.l = d.c = d.v = gb.np.ones(6)
    if phase in ("precision-crash","precision-resume"):
        # Identical source arrays on both processes. Only the upgraded exact
        # local archive aggregation policy differs from the predecessor.
        d.v=gb.np.array([2**53-1,2,0,1,1,1],dtype="float64")
        d._exact_archive_counts=phase=="precision-resume"
    d.opt, d.exp_range, d.exp_lot = {}, {}, {}
    live = phase.startswith("feed-")
    gb.DATA.update(D=d, src={"inst": "N50" if live else "TEST"})
    if live:
        d.day = d.t // 1440
        minute = 562 if phase in ("feed-resume", "feed-revised") else 565 if phase == "feed-gap" else 561
        def clock():
            nonlocal minute
            # Initial launch reads the date once before starting the worker.
            value = 2 * 1440 + minute
            if phase in ("feed-baseline", "feed-running-gap", "feed-stale") and hasattr(clock, "started"):
                minute += 3 if phase == "feed-running-gap" else 1
            clock.started = True
            return value, 59
        gb.ist_now = clock
        class Feed:
            def contracts(self, key):
                return 200, [dict(expiry="1970-01-04", strike_price=1, instrument_type="CE",
                                  instrument_key="fixture", lot_size=1)]
            def spot_today(self, key):
                if phase == "feed-stale":
                    return 200, [[2 * 1440 + 560, 1, 1, 1, 1, 1]]
                return 200, [[int(t), 1, 1, 1, 1, 1] for t in d.t if t // 1440 == 2]
            option_today = spot_today
        def feed(name, uid):
            assert uid == "local_admin"
            return Feed()
        gb.make_feed = feed
        gb.send_alert = lambda *args: None
    if phase == "changed":
        d.c[0] = 9
    def evaluate(data, settings, now, *, closed=()):
        return [dict(date=gb.day_str(now // 1440), side="long", case="A", entry=1,
                     lots=1, open=now % 1440 < 562, net=6 if phase == "feed-revised" else 5, gross=6 if phase == "feed-revised" else 5, costs=0, reason="close", exit=2,
                     **{"in": "09:20"})]
    gb.paper_eval = evaluate if phase!="precision-resume" else lambda *a,**k: (_ for _ in ()).throw(AssertionError("precision-risk checkpoint must not rerun"))
    gb.norm_settings = lambda value: value
    if phase == "feed-source-changed":
        # Tamper only with the disposable checkpoint's provider identity.
        with sqlite3.connect(os.path.join(checkpoint_dir, "paper_replays.db")) as db:
            owner, raw = db.execute("SELECT owner,snapshot FROM runs").fetchone()
            saved = json.loads(raw)
            saved["feed"] = "kotak"
            db.execute("UPDATE runs SET snapshot=? WHERE owner=?", (json.dumps(saved), owner))
        gb.make_feed = lambda *args: (_ for _ in ()).throw(AssertionError("changed source must not open"))
    original = gb.PaperReplayStore.save
    def save(store, sess, new=False):
        original(store, sess, new)
        if phase == "feed-crash" and sess.get("open"):
            os._exit(42)
        if phase in ("crash","precision-crash") and sess["days_done"] == 1 and sess.get("open"):
            os._exit(42)
    gb.PaperReplayStore.save = save
    gb.start_replay_supervisor(checkpoint_dir)
    if phase in ("crash", "precision-crash", "baseline", "stop", "feed-crash", "feed-baseline", "feed-running-gap", "feed-stale"):
        sid=gb.STORE.save_strategy("local_admin","Saved fixture",{"general":{"min_dte":0,"tf":5,"sqoff":"09:22","capital":100,"fresh":False,"chart":"spot"},"cases":[]},inst=gb.DATA["src"]["inst"])
        gb.paper_start({"strategy_id":sid,"snapshot_hash":gb.paper_snapshot_hash(gb.STORE.get_strategy("local_admin",sid)["settings"]),"mode":"live" if live else "replay","feed":"upstox" if live else None,
                        "from":gb.day_str(1),"to":gb.day_str(2),"step":1,"delay":10 if phase=="stop" else 0},
                       **({"test_clock":clock,"test_sleep":lambda _:None} if phase in ("feed-running-gap","feed-stale") else {}))
    if phase in ("multi-stop","multi-crash"):
        settings={"general":{"tf":5,"sqoff":"09:22","capital":100,"fresh":False,"chart":"spot"},"cases":[]}
        first_id=gb.STORE.save_strategy("local_admin","First",settings,inst=gb.DATA["src"]["inst"])
        second_id=gb.STORE.save_strategy("local_admin","Second",settings,inst=gb.DATA["src"]["inst"])
        payload={"snapshot_hash":gb.paper_snapshot_hash(settings),"mode":"replay","from":gb.day_str(1),"to":gb.day_str(2),"step":1,"delay":.25}
        first=gb.paper_start({**payload,"strategy_id":first_id})
        second=gb.paper_start({**payload,"strategy_id":second_id})
        assert first!=second
        assert gb.paper_status(first)["sess"]["id"]==first
        assert gb.paper_status(second)["sess"]["id"]==second
        assert gb.paper_control("stop")[1]==400
        assert gb.paper_control("stop",first)[1]==200
        with unittest.mock.patch.object(gb,"get_current_user",return_value="different-owner"):
            assert gb.paper_status(second)["sess"] is None
            assert gb.paper_control("stop",second)[1]==404
        if phase=="multi-crash":os._exit(44)
    if phase == "stop":
        assert gb.paper_control("stop")[1] == 200
        os._exit(43)
    for slot in gb.REPLAY_SLOTS.values():
        slot["thread"].join(10)
        assert not slot["thread"].is_alive()
    gb.stop_replay_supervisor()
    if live and phase != "feed-crash":
        listing, = gb.STORE.list_sessions("local_admin")
        loaded = gb.STORE.get_session("local_admin", listing["id"])
        assert gb.STORE.get_session("different-owner", listing["id"]) is None
        Path(directory, "observed.json").write_text(json.dumps(
            {k:loaded.get(k) for k in ("status", "open", "closed", "events", "today", "now", "feed_recovery")}))


class RestartTests(unittest.TestCase):
    def run_phase(self, directory, phase, expected=0):
        r = subprocess.run([sys.executable, __file__, directory, phase], capture_output=True,
                           text=True, timeout=20)
        self.assertEqual(r.returncode, expected, r.stderr)

    def results(self, directory):
        with sqlite3.connect(os.path.join(directory, "app.db")) as db:
            return db.execute("SELECT user_id,status,pnl,trades_json,events_json FROM trade_sessions").fetchall()

    def test_process_death_mid_position_matches_continuous_run(self):
        with tempfile.TemporaryDirectory() as crashed, tempfile.TemporaryDirectory() as baseline:
            self.run_phase(baseline, "baseline")
            self.run_phase(crashed, "crash", 42)
            self.run_phase(crashed, "resume")
            self.run_phase(crashed, "resume")
            rows = self.results(crashed)
            self.assertEqual(rows, self.results(baseline))
            self.assertEqual(len(rows), 1)
            owner, state, pnl, trades, events = rows[0]
            self.assertEqual((owner, state, pnl), ("local_admin", "done", 10))
            self.assertEqual(len(json.loads(trades)), 2)
            self.assertEqual([e["k"] for e in json.loads(events)], ["ENTRY", "EXIT"] * 2)

    def test_explicit_stop_survives_abrupt_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            self.run_phase(directory, "stop", 43)
            self.run_phase(directory, "resume")
            self.assertEqual(self.results(directory)[0][1], "stopped")

    def test_revised_data_does_not_continue(self):
        with tempfile.TemporaryDirectory() as directory:
            self.run_phase(directory, "crash", 42)
            self.run_phase(directory, "changed")
            self.assertEqual(self.results(directory)[0][1:3], ("error", 5))

    def test_legacy_precision_risk_checkpoint_stops_without_rerun(self):
        with tempfile.TemporaryDirectory() as directory:
            self.run_phase(directory,"precision-crash",42)
            self.run_phase(directory,"precision-resume")
            self.assertEqual(self.results(directory)[0][1:3],("error",5))
            self.run_phase(directory,"precision-resume")
            self.assertEqual(len(self.results(directory)),1)

    def check_feed_recovery(self, prefix):
        with tempfile.TemporaryDirectory() as crashed, tempfile.TemporaryDirectory() as baseline:
            self.run_phase(crashed, prefix + "feed-crash", 42)
            self.run_phase(crashed, prefix + "feed-resume")
            self.run_phase(baseline, prefix + "feed-baseline")
            result = json.loads(Path(crashed, "observed.json").read_text())
            baseline_result = json.loads(Path(baseline, "observed.json").read_text())
            self.assertIsNone(baseline_result.pop("feed_recovery"))
            report = result.pop("feed_recovery")
            self.assertEqual(report, dict(result="matched", checkpoint_minute=3441,
                                          observed_minute=3442, day_pnl=5, had_position=True))
            self.assertEqual(result, baseline_result)
            self.assertEqual(result["status"], "done")
            self.assertEqual([e["k"] for e in result["events"]], ["ENTRY", "EXIT"])
            self.assertEqual(len(result["closed"]), 1)

    def test_uninterrupted_process_preserves_book_on_missing_minute(self):
        for phase in ("feed-running-gap", "feed-stale"):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as directory:
                self.run_phase(directory, phase)
                saved = json.loads(Path(directory, "observed.json").read_text())
                self.assertEqual(saved["status"], "interrupted")
                self.assertEqual(saved["now"], 3441)
                self.assertTrue(saved["open"]["open"])
                self.assertEqual(saved["closed"], [])
                self.assertEqual([e["k"] for e in saved["events"]], ["ENTRY"])
                self.assertIsNone(saved["feed_recovery"])

    def test_partial_archive_counts_intraday_trades_once(self):
        with tempfile.TemporaryDirectory() as directory:
            store = gb.SQLiteStore(os.path.join(directory, "app.db"))
            sess = dict(id="partial", closed=[dict(net=2)], status="stopped",
                        today=[dict(open=False, net=3), dict(open=True, net=4)],
                        open=dict(open=True, net=4))
            for _ in range(2):
                store.save_session("local_admin", sess)
                sess = store.get_session("local_admin", "partial")
            summary, = store.list_sessions("local_admin")
            self.assertEqual((summary["n"], summary["net"]), (2, 5))
            self.assertEqual(sess["today"], [sess["open"]])

    def test_feed_restart(self):
        self.check_feed_recovery("")

    @unittest.skipUnless(os.environ.get("GB_TEST_MONGO"), "requires disposable MongoDB")
    def test_mongo_feed_restart(self):
        self.check_feed_recovery("mongo-")

    def test_gapped_and_revised_feed_preserve_last_position(self):
        for phase in ("feed-gap", "feed-revised"):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as directory:
                self.run_phase(directory, "feed-crash", 42)
                self.run_phase(directory, phase)
                saved = json.loads(Path(directory, "observed.json").read_text())
                self.assertEqual(saved["status"], "interrupted")
                self.assertEqual(saved["feed_recovery"]["result"],
                                 "time_gap" if phase == "feed-gap" else "revised")
                self.assertEqual(saved["feed_recovery"]["checkpoint_minute"], saved["now"])
                self.assertTrue(saved["open"]["open"])
                self.assertEqual(saved["closed"], [])
                self.assertEqual([e["k"] for e in saved["events"]], ["ENTRY"])

    def test_interrupted_feed_checkpoint_cannot_reopen_or_rebook_on_second_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            self.run_phase(directory, "feed-crash", 42)
            self.run_phase(directory, "feed-gap")
            first = self.results(directory)
            self.assertEqual(len(first), 1)
            self.assertEqual(first[0][1], "interrupted")
            self.assertEqual([event["k"] for event in json.loads(first[0][4])], ["ENTRY"])
            for _ in range(2):
                self.run_phase(directory, "feed-resume")
                self.assertEqual(self.results(directory), first)
                observed = json.loads(Path(directory, "observed.json").read_text())
                self.assertEqual(observed["feed_recovery"]["result"], "time_gap")
                self.assertTrue(observed["open"]["open"])
                self.assertEqual(observed["closed"], [])
                self.assertEqual([event["k"] for event in observed["events"]], ["ENTRY"])

    def test_changed_source_preserves_open_position(self):
        with tempfile.TemporaryDirectory() as directory:
            self.run_phase(directory, "feed-crash", 42)
            self.run_phase(directory, "feed-source-changed")
            saved = json.loads(Path(directory, "observed.json").read_text())
            self.assertEqual(saved["status"], "interrupted")
            self.assertEqual(saved["feed_recovery"]["result"], "source_unverified")
            self.assertTrue(saved["open"]["open"])
            self.assertEqual(saved["closed"], [])
            self.assertEqual([e["k"] for e in saved["events"]], ["ENTRY"])

    def test_saved_library_only_and_owner_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            store=gb.SQLiteStore(os.path.join(directory,"app.db"))
            settings={"general":{"tf":5,"capital":100},"cases":[]}
            own=store.save_strategy("local_admin","Saved",settings,inst="N50")
            other=store.create_user("Other")
            foreign=store.save_strategy(other,"Private",settings,inst="N50")
            deleted=store.save_strategy("local_admin","Deleted",settings,inst="N50")
            store.delete_strategy("local_admin",deleted)
            wrong=store.save_strategy("local_admin","Wrong instrument",settings,inst="BN")
            with unittest.mock.patch.object(gb,"STORE",store), unittest.mock.patch.object(gb,"DATA",{"src":{"inst":"N50"}}), unittest.mock.patch.object(gb,"get_current_user",return_value="local_admin"), unittest.mock.patch.object(gb,"_paper_start",return_value="run") as start:
                digest=gb.paper_snapshot_hash(settings)
                for request in ({"settings":settings},{"strategy_id":own,"settings":settings},
                                {"strategy_id":own},{"strategy_id":foreign,"snapshot_hash":digest},
                                {"strategy_id":deleted,"snapshot_hash":digest},{"strategy_id":wrong,"snapshot_hash":digest},
                                {"strategy_id":"missing","snapshot_hash":digest},{"strategy_id":own,"_test_clock":True}):
                    with self.subTest(request=request), self.assertRaises(ValueError):
                        gb.paper_start(request)
                start.assert_not_called()
                self.assertEqual(gb.paper_start({"strategy_id":own,"snapshot_hash":digest,"mode":"replay"}),"run")
                resolved=start.call_args.args[0]
                self.assertEqual(resolved["settings"],settings)
                self.assertEqual(resolved["name"],"Saved")
                self.assertEqual(start.call_args.kwargs,{"library_owner":"local_admin"})

    def test_explicit_supported_provider_required(self):
        for name in (None, "", "kotak", [], True):
            with self.subTest(name=name), self.assertRaises(ValueError):
                gb.paper_provider(name)
        self.assertEqual(gb.paper_provider("upstox"), "upstox")
        self.assertEqual(gb.paper_provider("groww"), "groww")

    def test_two_actual_workers_stop_and_recovery(self):
        for phase in ("multi-stop","multi-crash"):
            with self.subTest(phase=phase),tempfile.TemporaryDirectory() as directory:
                self.run_phase(directory,phase,44 if phase=="multi-crash" else 0)
                if phase=="multi-crash":
                    self.run_phase(directory,"resume")
                rows=self.results(directory)
                self.assertEqual(len(rows),2)
                self.assertEqual(sorted(row[1] for row in rows),["done","stopped"])
                self.assertEqual(next(row[2] for row in rows if row[1]=="done"),10)

    def test_multiple_checkpoints_same_owner_and_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            dbpath=os.path.join(directory,"paper_replays.db")
            with sqlite3.connect(dbpath) as db:
                db.execute("CREATE TABLE runs(owner TEXT PRIMARY KEY,snapshot TEXT NOT NULL)")
                db.execute("INSERT INTO runs VALUES(?,?)",("alice",json.dumps({"id":"old","status":"running"})))
            store=gb.PaperReplayStore(directory)
            try:
                for sid in ("second","third"):
                    store.save({"_uid":"alice","id":sid,"status":"running"},new=True)
                store.cancel("alice","second")
                store.save({"_uid":"alice","id":"second","status":"running"})
                store.archived("alice","third")
                self.assertEqual({s["id"]:s["status"] for _,s in store.pending()},
                                 {"old":"running","second":"stopped"})
            finally:store.close()
            store=gb.PaperReplayStore(directory)
            try:
                self.assertEqual(len(store.pending()),2)
            finally:store.close()

    def test_single_supervisor_and_owner_checkpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            store = gb.PaperReplayStore(directory)
            try:
                with self.assertRaises(BlockingIOError):
                    gb.PaperReplayStore(directory)
                for owner in ("alice", "bob"):
                    store.save({"_uid": owner, "id":"run", "status": "running"}, new=True)
                store.cancel("alice","run")
                store.save({"_uid": "alice", "id":"run", "status": "running"})
                self.assertEqual({u:s["status"] for u,s in store.pending()},
                                 {"alice":"stopped","bob":"running"})
            finally:
                store.close()


    def test_missing_owner_preserves_checkpoint_and_never_launches(self):
        from unittest.mock import Mock,patch
        snapshot=dict(id="run",status="running",mode="replay",
                      open={"open":True,"net":-10})
        store=Mock()
        store.pending.return_value=[("owner",snapshot)]
        owner_store=Mock()
        owner_store.get_user.return_value=None
        with patch.object(gb,"REPLAY_STORE",None),patch.object(gb,"REPLAY_STOPPING",False), \
             patch.object(gb,"PaperReplayStore",return_value=store), \
             patch.object(gb,"DATA",{"D":object()}), \
             patch.object(gb,"replay_dataset_digest",return_value="digest"), \
             patch.object(gb,"STORE",owner_store),patch.object(gb,"launch_replay") as launch:
            gb.start_replay_supervisor("fixture")
            launch.assert_not_called()
            store.archived.assert_not_called()
            store.save.assert_called_once()
            self.assertEqual(snapshot["status"],"interrupted")
            self.assertEqual(snapshot["recovery_disposition"],"owner_unavailable")
            self.assertTrue(snapshot["open"]["open"])
            with self.assertRaisesRegex(RuntimeError,"already active"):
                gb.start_replay_supervisor("fixture")

    def test_start_preflight_closes_failed_store(self):
        from unittest.mock import Mock,patch
        store=Mock()
        store.pending.side_effect=ValueError("invalid checkpoint")
        with patch.object(gb,"REPLAY_STORE",None),patch.object(gb,"REPLAY_STOPPING",False), \
             patch.object(gb,"PaperReplayStore",return_value=store):
            with self.assertRaises(ValueError):gb.start_replay_supervisor("fixture")
            store.close.assert_called_once()
            self.assertIsNone(gb.REPLAY_STORE)

    def test_duplicate_worker_and_start_failure_keep_durable_state(self):
        from unittest.mock import Mock,patch
        worker=Mock()
        worker.is_alive.return_value=True
        active={"thread":worker,"sess":{"id":"run"},"stop":False}
        candidate={"_uid":"owner","id":"run","mode":"replay"}
        store=Mock()
        with patch.object(gb,"REPLAY_SLOTS",{("owner","run"):active}), \
             patch.object(gb,"REPLAY_STORE",store),patch.object(gb,"REPLAY_STOPPING",False):
            with self.assertRaisesRegex(RuntimeError,"already active"):
                gb.launch_replay(candidate,object())
            store.save.assert_not_called()
            self.assertIs(gb.REPLAY_SLOTS[("owner","run")],active)
        worker=Mock()
        worker.start.side_effect=RuntimeError("fixture thread failure")
        worker.is_alive.return_value=False
        with patch.object(gb,"REPLAY_SLOTS",{}),patch.object(gb,"REPLAY_STORE",store), \
             patch.object(gb,"REPLAY_STOPPING",False),patch.object(gb.threading,"Thread",return_value=worker):
            with self.assertRaises(RuntimeError):gb.launch_replay(candidate,object())
            store.save.assert_called_once_with(candidate,new=True)
            store.archived.assert_not_called()
            self.assertEqual(gb.REPLAY_SLOTS,{})


if __name__ == "__main__":
    fixture(sys.argv[1], sys.argv[2])
