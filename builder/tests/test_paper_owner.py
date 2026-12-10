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
