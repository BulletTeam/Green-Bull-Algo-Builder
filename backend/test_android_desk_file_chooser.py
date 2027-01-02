"""Native file chooser source contract plus the current browser input contract.

No Android device or instrumentation is implied. Actual selected-document
delivery remains a device acceptance item.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESK = (ROOT / "flutter_app/android_src/SecureDeskActivity.kt").read_text()
WEB = ROOT / "backend/gb_backend/web"


class AndroidDeskFileChooser(unittest.TestCase):
    def test_explicit_single_document_picker_without_expanding_webview_access(self):
        for token in ("override fun onShowFileChooser", "FileChooserParams.MODE_OPEN",
                      "fileChooserParams.isCaptureEnabled", "Intent.ACTION_OPEN_DOCUMENT",
                      "Intent.CATEGORY_OPENABLE", "Intent.EXTRA_MIME_TYPES",
                      "Intent.EXTRA_ALLOW_MULTIPLE, false", "Intent.FLAG_GRANT_READ_URI_PERMISSION",
                      "allowed(Uri.parse(currentUrl))"):
            self.assertIn(token, DESK)
        for forbidden in ("allowContentAccess = true", "allowFileAccess = true",
                          "takePersistableUriPermission(", "Intent.ACTION_GET_CONTENT",
                          "MediaStore.ACTION_IMAGE_CAPTURE", "addJavascriptInterface("):
            self.assertNotIn(forbidden, DESK)

    def test_concrete_native_type_profiles_cover_current_browser_inputs(self):
        for path, token in (
            ("desk/phone_vision.py", 'accept="image/png,image/jpeg"'),
            ("desk_gb_ai.py", "GB_VISION_MAX_FILE=5*1024*1024"),
            ("desk/research.py", 'accept=".json,application/json"'),
            ("desk/lab_acquired_replay.py", "file.size>16384"),
            ("desk/lab_linked_replay.py", "file.size>16384"),
            ("desk/index_archive_replay.py", "file.size>16384"),
            ("desk/option_archive_replay.py", "file.size>16384"),
            ("desk/lab_workbook_import.py", "chosen.size>32768"),
            ("desk/lab_tools.py", "file.size>32768"),
            ("desk/lab_artifacts.py", "chosen.size>262144"),
        ):
            self.assertIn(token, (WEB / path).read_text(), path)
        for token in ("5 * 1024 * 1024", "16 * 1024", "32 * 1024", "256 * 1024",
                      '"image/png"', '"image/jpeg"', '"application/json"', '"application/pdf"',
                      '"text/plain"', '"text/csv"',
                      '"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"'):
            self.assertIn(token, DESK)
        self.assertIn("private fun importPolicy", DESK)

    def test_result_validates_document_grant_type_extension_and_byte_bound(self):
        for token in ('uri.scheme != "content"', "DocumentsContract.isDocumentUri",
                      "OpenableColumns.DISPLAY_NAME", "OpenableColumns.SIZE",
                      "contentResolver.getType(uri)", "extensionMime", "request.policy.maxBytes",
                      "actualBytes != declaredBytes", "actualBytes > request.policy.maxBytes",
                      "result.flags and Intent.FLAG_GRANT_READ_URI_PERMISSION",
                      "clip.itemCount != 1"):
            self.assertIn(token, DESK)

    def test_callback_cancels_on_navigation_destruction_and_picker_rejection(self):
        self.assertIn("fileChooserInFlight", DESK)
        self.assertIn("pendingFileChooser", DESK)
        started = DESK.split("override fun onPageStarted", 1)[1].split("override fun", 1)[0]
        self.assertIn("cancelFileChooser()", started)
        destroyed = DESK.split("override fun onDestroy()", 1)[1]
        self.assertIn("cancelFileChooser()", destroyed)
        self.assertIn("request.callback.onReceiveValue(null)", DESK)
        self.assertIn("request.callback.onReceiveValue(arrayOf(uri))", DESK)
        self.assertIn("resultCode != RESULT_OK", DESK)
        self.assertIn("pendingFileChooser !== request", DESK)
        self.assertIn("request.historyIndex", DESK)
