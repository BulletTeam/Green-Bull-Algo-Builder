"""Offline native notification entrypoint contract; actual Android test is CI/device-only."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICE = (ROOT / "flutter_app/android_src/NotificationService.kt").read_text()
DART = (ROOT / "flutter_app/lib/main.dart").read_text()


class AndroidNotificationLaunch(unittest.TestCase):
    def test_tap_returns_to_risk_gated_main_not_authenticated_desk(self):
        post = SERVICE.split("private fun post(count: Int, critical: Boolean)", 1)[1]
        self.assertIn("PendingIntent.getActivity", post)
        self.assertIn("Intent(this, MainActivity::class.java)", post)
        self.assertNotIn("Intent(this, SecureDeskActivity::class.java)", post)
        for flag in ("FLAG_ACTIVITY_NEW_TASK", "FLAG_ACTIVITY_SINGLE_TOP",
                     "FLAG_IMMUTABLE"):
            self.assertIn(flag, post)
        self.assertNotIn("FLAG_ACTIVITY_CLEAR_TOP", post)
        self.assertNotIn("FLAG_ACTIVITY_CLEAR_TASK", post)
        self.assertIn(".setContentIntent(openApp)", post)

    def test_risk_gate_owns_both_home_paths(self):
        self.assertIn("home: LaunchRiskGate(child: vpsDesk", DART)
        self.assertIn("_VpsDeskHome(openDesk: openDesk, notices: notices)", DART)
        self.assertIn("if (acknowledged) return widget.child", DART)
        self.assertIn("if (accepted == true)", DART)

    def test_remote_and_local_share_user_mediated_notice_panel(self):
        self.assertEqual(DART.count("_NoticeControlsPanel(controls: widget.notices)"), 2)
        panel = DART.split("class _NoticeControlsPanelState", 1)[1].split("class MarketStatus", 1)[0]
        self.assertIn("load(widget.controls.state)", panel)
        self.assertIn("noticeState == null", panel)
        self.assertIn("? widget.controls.state", panel)
        self.assertIn("scheduled ? widget.controls.disable : widget.controls.enable", panel)
        self.assertIn("onPressed: busy ? null", panel)


if __name__ == "__main__":
    unittest.main()
