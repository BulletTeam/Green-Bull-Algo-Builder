"""Derivative archive browser and sealed receipt contracts."""
import shutil
import subprocess
from unittest import TestCase, skipUnless
from unittest.mock import patch
from gb_backend.database import derivative_reader
from gb_backend.web.desk.derivative_archive_view import JS


class ArchiveReceiptTests(TestCase):
    def test_receipt_has_explicit_read_only_authority(self):
        base=dict(digest="a"*64,series_id="b"*64,live=False,coverage_verified=False)
        with patch.object(derivative_reader,"batch_receipt",return_value=base):
            report=derivative_reader.receipt(object(),{"digest":base["digest"]})
        self.assertFalse(report["execution_eligible"])
        self.assertFalse(report["live"])
        self.assertEqual(report,derivative_reader.seal({k:v for k,v in report.items() if k!="evidence_sha256"}))
        self.assertNotIn("execution_eligible",base)


@skipUnless(shutil.which("node"),"Node unavailable")
class ArchiveViewTests(TestCase):
    def test_read_scope_and_authority(self):
        start=JS.index("function derivativeScopeMatches(")
        end=JS.index("async function derivativeOverview(",start)
        body=JS[start:end]+"""
const assert=require('node:assert/strict');
const scope={series_id:'a',first:'2025-01-01',last:'2025-01-02',as_of:'2025-01-02T10:00:00+05:30'};
assert.equal(derivativeReadMatches({scope:{...scope,as_of:'2025-01-02T04:30:00Z'}},scope),true);
assert.equal(derivativeReadMatches({scope:{...scope,as_of:null}},scope),false);
assert.equal(derivativeReadMatches({},scope),false);
assert.equal(derivativeReadMatches({scope:{...scope,as_of:'bad'}},{...scope,as_of:'bad'}),false);
assert.equal(derivativeScopeMatches({}, {after:undefined}),false);
assert.doesNotThrow(()=>derivativeSafe({live:false,execution_eligible:false,evidence_sha256:'a'.repeat(64)}));
for(const bad of [{live:false,execution_eligible:false},{live:false,execution_eligible:true,evidence_sha256:'a'.repeat(64)},null])
 assert.throws(()=>derivativeSafe(bad));
"""
        result=subprocess.run(["node","-"],input=body,text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
