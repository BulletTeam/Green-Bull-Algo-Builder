"""Release review is read-only and never certifies trading or device operation."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import deploy_check as check


class ReleaseEvidence(unittest.TestCase):
    def test_missing_workspace_stays_missing(self):
        with tempfile.TemporaryDirectory() as root:
            home=Path(root)/"not-yet-configured"
            with patch.object(check,"HOME",home),patch.object(check.shutil,"disk_usage",
                    return_value=Mock(free=check.RESERVE)),patch.object(check,"importlib",Mock()), \
                    patch("sys.argv",["deploy_check.py"]),contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(check.main(),0)
            self.assertFalse(home.exists())

    def test_release_evidence_explicitly_cannot_claim_live_or_device(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"candidate.apk"
            p.write_bytes(b"fixture")
            digest=hashlib.sha256(p.read_bytes()).hexdigest()
            fingerprint="aa"*32
            with patch.object(check.shutil,"which",return_value="/fixture/apksigner"), \
                    patch.object(check.subprocess,"run",return_value=Mock(returncode=0,
                        stdout="Signer #1 certificate SHA-256 digest: "+fingerprint)) as signer:
                r=check.release_review(Path(root),apk=p,apk_hash=digest,signer_hash=fingerprint)
                self.assertEqual(r["apk"],"hash_and_pinned_signer_verified")
                self.assertEqual(signer.call_args.args[0][-1],str(p))
                self.assertEqual(r["status"],"owner_verification_required")
                self.assertFalse(r["live_execution_verified"])
                self.assertFalse(r["apk_device_verified"])
                self.assertFalse(r["deployed"])
                self.assertIn("backup_restore_rehearsal",r["owner_verify"])
                self.assertNotIn(root,json.dumps(r))
                self.assertEqual(p.read_bytes(),b"fixture")

    def test_mismatch_never_proceeds_to_signer_or_repairs(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"candidate.apk"
            p.write_bytes(b"fixture")
            with patch.object(check.subprocess,"run") as run:
                self.assertEqual(check.release_review(Path(root),apk=p,apk_hash="b"*64,
                                                       signer_hash="a"*64)["apk"],"hash_mismatch")
                run.assert_not_called()
            self.assertEqual(p.read_bytes(),b"fixture")

    def test_release_mode_never_calls_market_probe(self):
        with tempfile.TemporaryDirectory() as root:
            stream=io.StringIO()
            with patch.object(check,"HOME",Path(root)),patch.object(check,"live") as probe, \
                    patch("sys.argv",["deploy_check.py","--release-evidence"]),contextlib.redirect_stdout(stream):
                self.assertEqual(check.main(),1)
            self.assertEqual(json.loads(stream.getvalue())["apk"],"not_provided")
            probe.assert_not_called()


class AndroidBuildReceipt(unittest.TestCase):
    """Execute the real build script against a disposable fake SDK.

    This exercises provenance and fail-closed receipt handling only. Fake APK
    bytes and synthetic signer text are not evidence of an installable APK.
    The independent real Flutter Actions job verifies the actual APK.
    """
    commit = "c" * 40
    certificate = b"fixture DER bytes, NOT a real signing certificate"
    apk = b"fixture APK bytes, NOT an installable APK"
    cert_hash = hashlib.sha256(certificate).hexdigest()
    apk_hash = hashlib.sha256(apk).hexdigest()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        source = Path(__file__).resolve().parents[1]
        shutil.copytree(source / "flutter_app", self.root / "flutter_app",
                        ignore=shutil.ignore_patterns("build"))
        (self.root / "backend").mkdir()
        shutil.copy(source / "backend" / "private_desk_start.py", self.root / "backend")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.sdk = self.root / "sdk"
        signer = self.sdk / "build-tools" / "1" / "apksigner"
        analyzer = self.sdk / "cmdline-tools" / "latest" / "bin" / "apkanalyzer"
        signer.parent.mkdir(parents=True)
        analyzer.parent.mkdir(parents=True)
        self.tool(self.bin / "flutter", r"""
import os
import sys
from pathlib import Path
if sys.argv[1] == 'create':
    p = Path(sys.argv[-1])
    (p/'lib').mkdir(parents=True)
    a = p/'android/app'
    (a/'src/main/kotlin/app/greenbull/green_bull').mkdir(parents=True)
    (a/'src/main/AndroidManifest.xml').write_text('<manifest><application/></manifest>')
    (a/'build.gradle.kts').write_text('    buildTypes {\n        signingConfig = signingConfigs.getByName("debug")\n')
elif sys.argv[1:3] == ['build','apk']:
    if os.environ.get('GB_ANDROID_VERSION_NAME'):
        assert '--build-name=' + os.environ['GB_ANDROID_VERSION_NAME'] in sys.argv
        assert '--build-number=' + os.environ['GB_ANDROID_VERSION_CODE'] in sys.argv
    apk = Path('build/app/outputs/flutter-apk/app-release.apk')
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b'fixture APK bytes, NOT an installable APK')
""")
        self.tool(self.bin / "dart", "pass")
        self.tool(self.bin / "openssl", "print('disposable-fixture')")
        self.tool(self.bin / "keytool", f"""
import sys
if '-exportcert' in sys.argv:
    sys.stdout.buffer.write({self.certificate!r})
""")
        self.tool(self.bin / "git", f"print({self.commit!r})")
        self.tool(signer, f"""
import os
print('Signer #1 certificate SHA-256 digest: ' + os.environ.get('FIXTURE_SIGNER', {self.cert_hash!r}))
""")
        self.tool(signer.parent / "aapt2", r"""
import os
import sys
from pathlib import Path
import xml.etree.ElementTree as ET
assert sys.argv[1:3] == ['dump', 'resources']
assert Path(sys.argv[3]).is_file()
origin = ET.parse('android/app/src/main/res/values/gb_private_desk.xml').getroot().find('string').text
print('    resource 0x7f040001 string/gb_private_desk_origin')
print('      () "' + os.environ.get('FIXTURE_EMBEDDED_ORIGIN', origin) + '"')
""")
        self.tool(analyzer, r"""
import os, sys
print({'debuggable':'false', 'application-id':'app.greenbull.green_bull',
       'version-code':os.environ.get('FIXTURE_MANIFEST_CODE','42'),
       'version-name':os.environ.get('FIXTURE_MANIFEST_NAME','1.0.0')}[sys.argv[2]])
""")
        keystore = self.root / "fixture-keystore"
        keystore.write_bytes(b"fixture, not a key")
        self.env = dict(os.environ, PATH=str(self.bin)+os.pathsep+os.environ["PATH"],
                        ANDROID_SDK_ROOT=str(self.sdk), GB_ANDROID_DESK_ORIGIN="",
                        GB_ANDROID_KEYSTORE=str(keystore), GB_ANDROID_KEY_ALIAS="fixture",
                        GB_ANDROID_STORE_PASSWORD="fixture",
                        GB_ANDROID_KEY_PASSWORD="fixture",
                        GB_ANDROID_CERT_SHA256=self.cert_hash, GITHUB_SHA=self.commit,
                        GB_ANDROID_VERSION_NAME="1.0.0", GB_ANDROID_VERSION_CODE="42",
                        GB_ANDROID_PREVIOUS_VERSION_CODE="41", PYTHONDONTWRITEBYTECODE="1")
        for name in ("FIXTURE_SIGNER", "FIXTURE_EMBEDDED_ORIGIN", "FIXTURE_MANIFEST_CODE", "FIXTURE_MANIFEST_NAME"):
            self.env.pop(name, None)
        self.output = self.root / "flutter_app" / "build"

    @staticmethod
    def tool(path, script):
        path.write_text("#!/usr/bin/env python3\n" + script)
        path.chmod(0o755)

    def run_build(self, mode, **overrides):
        return subprocess.run(["bash", str(self.root / "flutter_app" / "build.sh"), mode],
                              env=dict(self.env, **overrides), capture_output=True,
                              text=True, timeout=30)

    def parse_receipt(self):
        report = self.output / "release-verification.txt"
        entries = [line.split("=", 1) for line in report.read_text().splitlines()]
        receipt = dict(entries)
        self.assertEqual(len(entries), len(receipt), "repeated provenance keys")
        return receipt

    def test_signed_candidate_receipt_contains_verified_identity(self):
        result = self.run_build("--release")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.parse_receipt()
        self.assertEqual(report["source_commit"], self.commit)
        self.assertEqual(report["apk_sha256"], self.apk_hash)
        self.assertEqual(report["apk_signer_sha256"], self.cert_hash)
        self.assertEqual(report["manifest_application_id"], "app.greenbull.green_bull")
        self.assertEqual(report["manifest_version_code"], "42")
        self.assertEqual(report["manifest_version_name"], "1.0.0")
        self.assertEqual(report["desk_origin_sha256"],
                         hashlib.sha256(b"https://127.0.0.1:8443").hexdigest())
        self.assertEqual(report["embedded_desk_origin_verified"], "true")
        self.assertEqual(report["live_orders_enabled"], "false")
        self.assertEqual(report["backend_bundled"], "false")
        self.assertEqual((self.output / "green-bull-release.apk").read_bytes(), self.apk)
        self.assertEqual((self.output / "SHA256SUMS").read_text(),
                         f"{self.apk_hash}  green-bull-release.apk\n")

    def test_candidate_rejects_unverified_identity_before_artifact_publication(self):
        for key, value in (("FIXTURE_SIGNER", "a" * 64),
                           ("GB_ANDROID_CERT_SHA256", "b" * 64),
                           ("GITHUB_SHA", "d" * 40),
                           ("GB_ANDROID_PREVIOUS_VERSION_CODE", "42"),
                           ("GB_ANDROID_VERSION_CODE", ""),
                           ("GB_ANDROID_VERSION_NAME", ""),
                           ("FIXTURE_MANIFEST_CODE", "41"),
                           ("FIXTURE_MANIFEST_NAME", "1.0.1"),
                           ("FIXTURE_EMBEDDED_ORIGIN", "https://other.example.test")):
            with self.subTest(key=key):
                result = self.run_build("--release", **{key:value})
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.output / "green-bull-release.apk").exists())
                self.assertFalse((self.output / "release-verification.txt").exists())

    def test_ci_verification_never_distributes_a_candidate(self):
        result = self.run_build("--ci-test", GB_ANDROID_VERSION_NAME="", GB_ANDROID_VERSION_CODE="",
                                GB_ANDROID_PREVIOUS_VERSION_CODE="")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.parse_receipt()
        self.assertEqual(report["mode"], "release-build-ci-only")
        self.assertEqual(report["distributable"], "false")
        self.assertEqual(report["embedded_desk_origin_verified"], "true")
        self.assertEqual(report["apk_signer_sha256"], self.cert_hash)
        self.assertFalse((self.output / "green-bull-release.apk").exists())
        self.assertFalse((self.output / "SHA256SUMS").exists())
