"""Release review is read-only and never certifies trading or device operation."""
import contextlib
import hashlib
import io
import json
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
