"""Native Desk Back glue contract; Android instrumentation remains separate.

The existing test_quant_page_history_ui executes the real 18-page browser
history handlers, including the old-owner/signed-out fences. This complements
that runnable JS test with checks at the Android Activity entry point.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESK = (ROOT / "flutter_app/android_src/SecureDeskActivity.kt").read_text()
BUILD = (ROOT / "flutter_app/build.sh").read_text()


class AndroidDeskBack(unittest.TestCase):
    def test_android_back_is_wired_on_both_platform_paths(self):
        self.assertIn("override fun onBackPressed()", DESK)
        self.assertIn("OnBackInvokedCallback { navigateBack() }", DESK)
        self.assertIn("registerOnBackInvokedCallback", DESK)
        self.assertIn("unregisterOnBackInvokedCallback", DESK)
        self.assertIn("enableOnBackInvokedCallback", BUILD)
        self.assertIn("Build.VERSION.SDK_INT >= 33", DESK)

    def test_never_go_back_across_top_level_document_or_other_url(self):
        self.assertIn("override fun onPageStarted", DESK)
        self.assertIn("override fun onPageCommitVisible", DESK)
        started = DESK.split("override fun onPageStarted", 1)[1].split("override fun", 1)[0]
        committed = DESK.split("override fun onPageCommitVisible", 1)[1].split("override fun", 1)[0]
        self.assertIn("documentHistoryFloor = -1", started)
        self.assertIn("view.copyBackForwardList().currentIndex", committed)
        method = DESK.split("private fun navigateBack()", 1)[1].split("override fun", 1)[0]
        for condition in ("documentHistoryFloor >= 0", "index > documentHistoryFloor",
                          "allowed(Uri.parse(currentUrl))", "previousUrl == currentUrl",
                          "history.currentItem?.url == currentUrl"):
            self.assertIn(condition, method)
        self.assertIn("web.goBack()", method)
        self.assertIn("finish()", method)
