"""Native error callback source contract; no device/emulator is implied."""
import unittest
from pathlib import Path

DESK = (Path(__file__).resolve().parents[1] / "flutter_app/android_src/SecureDeskActivity.kt").read_text()


class AndroidDeskRecovery(unittest.TestCase):
    def test_main_frame_failure_replaces_stale_export_or_draft_notice(self):
        method = DESK.split("override fun onReceivedError", 1)[1].split("override fun", 1)[0]
        self.assertNotIn("notice.text.isEmpty()", method)
        self.assertIn("request.isForMainFrame", method)
        self.assertIn("!tlsFailure", method)
        self.assertIn("mainFrameFailed = true", method)
        self.assertIn("retry.visibility = android.view.View.VISIBLE", method)

    def test_http_main_frame_failure_has_retry_without_cleartext_fallback(self):
        self.assertIn("override fun onReceivedHttpError", DESK)
        method = DESK.split("override fun onReceivedHttpError", 1)[1].split("override fun", 1)[0].split("web.setDownloadListener", 1)[0]
        for expected in ("request.isForMainFrame", "mainFrameFailed = true",
                         "!tlsFailure", "response.statusCode", "retry.visibility = android.view.View.VISIBLE"):
            self.assertIn(expected, method)
        self.assertNotIn("loadUrl", method)

    def test_tls_remains_fail_closed_and_back_cannot_restore_failed_document(self):
        tls = DESK.split("override fun onReceivedSslError", 1)[1].split("override fun", 1)[0]
        for expected in ("handler.cancel()", "tlsFailure = true", "mainFrameFailed = true", "documentHistoryFloor = -1"):
            self.assertIn(expected, tls)
        self.assertNotIn("handler.proceed()", DESK)
        commit = DESK.split("override fun onPageCommitVisible", 1)[1].split("override fun", 1)[0]
        self.assertIn("!mainFrameFailed", commit)
