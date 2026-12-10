"""Connection diagnostics are public summaries, not raw provider errors."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class DiagnosticPrivacy(unittest.TestCase):
    def test_transport_exception_text_is_never_returned(self):
        with patch.object(gb,"make_feed",side_effect=RuntimeError("private-provider-fixture")):
            outcome=gb.live_selftest("N50","groww")
        self.assertFalse(outcome["all_ok"])
        self.assertNotIn("private-provider-fixture",str(outcome))

    def test_non_http_status_cannot_leak_provider_payload(self):
        feed=Mock()
        feed.has_token.return_value=True
        feed.spot_today.return_value=("private-provider-fixture",[])
        feed.contracts.return_value=(200,[])
        with patch.object(gb,"make_feed",return_value=feed),patch.object(gb,"ist_now",return_value=(2000,1)):
            outcome=gb.live_selftest("N50")
        self.assertFalse(outcome["all_ok"])
        self.assertFalse(outcome["execution_eligible"])
        self.assertNotIn("private-provider-fixture",str(outcome))
        feed.option_today.assert_not_called()
