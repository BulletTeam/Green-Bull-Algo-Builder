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
