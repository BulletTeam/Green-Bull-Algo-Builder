"""Optional exact matched leaf values use the same table and export mapping."""
from pathlib import Path
import shutil
import subprocess
from unittest import TestCase, skipUnless

from gb_backend.ai.advanced_scan import validate_view


class ScanMatchedConditionViewTests(TestCase):
    def test_existing_view_validation_and_optional_values_column(self):
        old = dict(tags=[], columns=["symbol", "state", "volume"], sort="symbol", state="all")
        self.assertEqual(validate_view(old), old)
        view = dict(old, columns=old["columns"] + ["matched_conditions"])
        self.assertEqual(validate_view(view), view)
        with self.assertRaises(ValueError):
            validate_view(dict(view, columns=view["columns"] + ["matched_conditions"]))
        with self.assertRaises(ValueError):
            validate_view(dict(view, columns=["symbol", "matched_conditions"]))
        with self.assertRaises(ValueError):
            validate_view(dict(view, sort="matched_conditions"))

    @skipUnless(shutil.which("node"), "Node required")
    def test_exact_leaf_values_and_display_export_parity(self):
        src = (Path(__file__).parent / "gb_backend/web/desk/research.py").read_text()
        actual = src[src.index("function scanOperandText"):src.index("function renderScanResults")]
        checks = r"""
const assert=require('node:assert/strict');
const SCAN_MATH=[['add','+'],['subtract','-']];
const close={field:'close',offset:0},volume={field:'volume',offset:0},number={number:'1'};
const row={symbol:'FIX',state:'no_match',volume:'9007199254740993',conditions:[
 {path:[0,0],left:'9007199254740993',right:'9007199254740992',left_operand:volume,right_operand:number,op:'gt',matched:true},
 {path:[0,1],left:'100.00000000000000001',right:'100.00000000000000000',previous_left:'99.0',previous_right:'100.0',left_operand:{indicator:'sma',params:{length:20},offset:0},right_operand:close,op:'cross_above',matched:true},
 {path:[1],left:'3.33',right:'9.99',left_operand:close,right_operand:number,op:'gt',matched:false},
 {path:[2],left:null,right:'1',matched:null},
 {path:[3],left:'FAKE',right:'BAD',matched:true,disabled:true}
]};
const before=JSON.stringify(row),value=scanDisplayedValue(row,'matched_conditions');
assert.match(value,/Rule 0\.0: volume \[0\] = 9007199254740993.*9007199254740992/);
assert.match(value,/Rule 0\.1: sma .*100\.00000000000000001.*100\.00000000000000000.*prior operands 99\.0 \/ 100\.0/);
assert.doesNotMatch(value,/FAKE|9\.99|Rule 1:|Rule 2:|Rule 3:/);
assert.equal(scanDisplayedValue(row,'state'),'no_match');
assert.equal(scanDisplayedValue(row,'volume'),'9007199254740993');
assert.equal(JSON.stringify(row),before);
assert.equal(scanDisplayedValue({...row,conditions:[]},'matched_conditions'),'Unavailable');
assert.equal(scanDisplayedValue({...row,conditions:[{matched:null}]},'matched_conditions'),'No matched leaf values; unknown conditions remain');
assert.equal(scanDisplayedValue({...row,conditions:[{matched:false}]},'matched_conditions'),'No matched leaf values');
assert.equal(scanDisplayedValue({...row,conditions:[{matched:true,disabled:true}]},'matched_conditions'),'No matched leaf values');
assert.match(scanDisplayedValue({...row,conditions:[{...row.conditions[0],left:9007199254740992}]},'matched_conditions'),/Unavailable/);
assert.match(scanDisplayedValue({...row,conditions:[{...row.conditions[0],left:'NaN'}]},'matched_conditions'),/Unavailable/);
assert.match(scanDisplayedValue({...row,conditions:[{...row.conditions[1],previous_right:null}]},'matched_conditions'),/Unavailable/);
assert.match(scanDisplayedValue({...row,conditions:[{matched:'true'}]},'matched_conditions'),/Unavailable/);

"""
        result = subprocess.run(["node","-"], input=actual+checks, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("scanColumns.map(k=>scanDisplayedValue(r,k))", src)
        self.assertIn("fields.map(k=>quote(scanDisplayedValue(r,k)))", src)
        self.assertIn("rows.map(r=>fields.map(k=>scanDisplayedValue(r,k))", src)
