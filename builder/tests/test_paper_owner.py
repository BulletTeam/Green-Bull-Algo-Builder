import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

SRC = Path(__file__).resolve().parents[1] / "src_py"


class PaperOwnerTests(unittest.TestCase):
    def test_session_controls_and_status(self):
        state = {"thread": None, "sess": {"_uid": "alice"}, "stop": False}
        store = Mock()
        scope = dict(PAPER=state, STORE=store, threading=threading, get_current_user=lambda: "bob")
        exec((SRC / "98c_paper_run.py").read_text(), scope)
        self.assertEqual(scope["paper_status"](), {"sess": None})
        for action in ("stop", "reset"):
            self.assertEqual(scope["paper_control"](action)[1], 404)
        self.assertFalse(state["stop"])
        store.get_session.return_value = {"id": "old", "settings": {}}
        self.assertEqual(scope["paper_control"]("load", "old")[1], 200)
        store.get_session.assert_called_once_with("bob", "old")
        self.assertEqual(state["sess"]["_uid"], "bob")
        self.assertEqual(scope["paper_control"]("reset")[1], 200)

    def test_named_controls_select_exact_owner_and_session(self):
        store = Mock()
        store.get_session.return_value = None
        owner = "bob"
        scope = dict(PAPER={"sess": None, "thread": None, "stop": False}, STORE=store,
                     threading=threading, PLOCK=threading.RLock(),
                     get_current_user=lambda: owner, calc_stats=lambda *_: {})
        exec((SRC / "98c_paper_run.py").read_text(), scope)

        def slot(user, sid):
            return {"thread": None, "stop": False,
                    "sess": {"id": sid, "_uid": user, "_source_account": "private",
                             "name": user, "mode": "replay", "closed": [], "today": []}}
        alice, bob, other = slot("alice","same"), slot("bob","same"), slot("alice","only-alice")
        slots = scope["REPLAY_SLOTS"]
        slots.update({("alice","same"): alice, ("bob","same"): bob, ("alice","only-alice"): other})
        res=scope["paper_status"]("same")
        self.assertEqual(res["sess"]["name"],"bob")
        self.assertNotIn("_source_account",res["sess"])
        self.assertEqual([x["name"] for x in res["sessions"]],["bob"])
        self.assertIsNone(scope["paper_status"]("only-alice")["sess"])
        for action in ("stop","reset","load"):
            self.assertEqual(scope["paper_control"](action,"only-alice")[1],404)
        store.get_session.assert_called_once_with("bob","only-alice")
        self.assertEqual(scope["paper_control"]("stop","same")[1],200)
        self.assertTrue(bob["stop"])
        self.assertFalse(alice["stop"])
        self.assertFalse(other["stop"])
        self.assertEqual(scope["paper_control"]("reset","same")[1],200)
        self.assertEqual(set(slots),{("alice","same"),("alice","only-alice")})
        owner = "alice"
        self.assertEqual(scope["paper_control"]("stop")[1],400)
        self.assertFalse(alice["stop"])

    def test_profile_feed_never_falls_back_to_shared_token(self):
        scope = dict(threading=threading, os=os)
        exec((SRC / "98b_live_feed.py").read_text(), scope)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture"
            path.write_text("local-only")
            feed = scope["UpstoxFeed"](path)
            self.assertEqual(feed.token(), "local-only")
            feed.token_fn = lambda: ""
            with self.assertRaises(ValueError):
                feed.token()


    def test_kill_does_not_turn_model_mark_into_a_fill(self):
        scope=dict(threading=threading)
        exec((SRC/"98a_paper_core.py").read_text(),scope)
        scope["paper_event"]=Mock()
        scope["paper_finalize_day"]=Mock()
        scope["paper_save"]=Mock()
        opened=dict(open=True,net=-10,reason="MTM",exit_details=[dict(kind="mark",price=90)])
        closed=dict(open=False,net=5,reason="T1")
        sess=dict(_slot={"stop":False},status="running",now=100,today=[opened,closed],
                  open=opened,closed=[])
        scope["paper_kill_finish"](sess,sess["today"],"fixture stale feed")
        self.assertEqual(sess["status"],"interrupted")
        self.assertTrue(sess["_slot"]["stop"])
        self.assertTrue(opened["open"])
        self.assertEqual(opened["reason"],"MTM")
        self.assertEqual(opened["exit_details"],[dict(kind="mark",price=90)])
        self.assertEqual(sess["stop_disposition"],"unresolved_model_position")
        self.assertEqual(sess["closed"],[])
        self.assertEqual(sess["today"],[opened,closed])
        scope["paper_finalize_day"].assert_not_called()
        self.assertIn("unresolved_model_position",scope["paper_event"].call_args.args[-1])

    def test_kill_when_flat_can_finalize_observed_trades(self):
        scope=dict(threading=threading)
        exec((SRC/"98a_paper_core.py").read_text(),scope)
        scope["paper_event"]=Mock()
        scope["paper_finalize_day"]=Mock()
        today=[dict(open=False,net=2)]
        sess=dict(_slot={"stop":False})
        scope["paper_kill_finish"](sess,today,"fixture loss")
        scope["paper_finalize_day"].assert_called_once_with(sess,today)
        self.assertEqual(sess["stop_disposition"],"no_open_model_position")
        self.assertTrue(sess["_slot"]["stop"])
