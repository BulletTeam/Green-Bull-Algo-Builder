"""Actual canonical daily sheet evidence for read-only source-row highlight."""
from unittest import TestCase
from uuid import uuid4
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.research_artifacts import dataset,pinned_results
from gb_backend.ai.research_sheet import evaluate_sheet
from gb_backend.web.desk.lab_linked_highlights import JS
import json,shutil,subprocess

class LinkedHighlightTest(TestCase):
    def test_exact_bigint_and_unknown_not_zero(self):
        if not shutil.which("node"):self.skipTest("Node required")
        rid=str(uuid4());members=[dict(exchange="NSE",symbol="ABC",weight="1")]
        rows=[dict(day="2025-01-01",open="100",high="100",low="100",close="100.00",volume="9007199254740993",fetched_at="2025-01-02T00:00:00Z"),
              dict(day="2025-01-02",open="101",high="101",low="101",close="101.00",volume=None,fetched_at="2025-01-03T00:00:00Z")]
        r=dict(exchange="NSE",symbol="ABC",timeframe="daily",bars=rows,as_of=rows[-1]["day"],live=False,execution_eligible=False)
        receipt=dict(report_id=rid,evidence_sha256=canonical(r)[1],report=r)
        mapped=dataset(receipt,rows[0]["day"],rows[-1]["day"])
        checked=dict(evaluate_sheet(mapped["cells"],pinned_results(members,[receipt])),snapshot_mode=True,report_ids=[rid])
        raw=json.dumps(dict(mapped=mapped,checked=checked))
        test=r"""
const assert=require('node:assert/strict'),p={cells:{...fixture.mapped.cells},sheet_pins:[fixture.mapped.report_id]};
assert.equal(dockLinkedHighlightMatches(fixture.mapped,p,0,'daily',fixture.checked),true);
assert.equal(dockLinkedHighlightMatches(fixture.mapped,p,1,'daily',fixture.checked),true);
assert.equal(dockExactDecimal('9007199254740993.00'),'9007199254740993');
const copy=structuredClone(fixture.checked);copy.cells.D1.value='9007199254740992';
assert.equal(dockLinkedHighlightMatches(fixture.mapped,p,0,'daily',copy),false);
copy.cells.D2={value:'0',error:null};
assert.equal(dockLinkedHighlightMatches(fixture.mapped,p,1,'daily',copy),false);
const wrong=structuredClone(fixture.checked);wrong.lineage.C1[0].evidence_sha256='0'.repeat(64);
assert.equal(dockLinkedHighlightMatches(fixture.mapped,p,0,'daily',wrong),false);
p.cells.B1='2025-02-01';
assert.equal(dockLinkedHighlightMatches(fixture.mapped,p,0,'daily',fixture.checked),false);
assert.equal(dockLinkedHighlightMatches(fixture.mapped,p,1,'daily',fixture.checked),true);
p.sheet_pins=[];
assert.equal(dockLinkedHighlightMatches(fixture.mapped,p,1,'daily',fixture.checked),false);
"""
        res=subprocess.run(["node","-"],input="const fixture="+raw+";"+JS+test,text=True,capture_output=True)
        self.assertEqual(res.returncode,0,res.stderr)
