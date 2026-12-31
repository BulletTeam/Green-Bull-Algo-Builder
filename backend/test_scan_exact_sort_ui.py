"""Entry-point regression: exact stored scan display and export ordering."""
from pathlib import Path
import shutil
import subprocess
from unittest import TestCase, skipUnless


@skipUnless(shutil.which("node"), "Node required for exact Scanner UI")
class ExactScanNumericSortUI(TestCase):
    def test_retained_numeric_order_preserves_unknown_zero_and_exact_decimal_strings(self):
        src = (Path(__file__).parent / "gb_backend/web/desk/research.py").read_text()
        start = src.find("function scanNumericKey(")
        if start == -1:
            start = src.index("function visibleScanRows(")
        actual = src[start:src.index("function scanOperandText(")]
        fixture = r"""
const assert=require('node:assert/strict');
const controls={scanSearch:'',scanState:'all',scanSort:'volume'};
const $=id=>({value:controls[id]});
const input=[
 {symbol:'AAA',state:'match',volume:'9007199254740992',close:'100.00000000000000001',change_pct:'-1.00000000000000001'},
 {symbol:'ZZZ',state:'match',volume:'9007199254740993',close:'100.00000000000000002',change_pct:'-1.00000000000000000'},
 {symbol:'EXP',state:'no_match',volume:'9.007199254740994e15',close:'1e2',change_pct:'0.125'},
 {symbol:'ZERO',state:'match',volume:0,close:'0E-8',change_pct:'-0.000'},
 {symbol:'NEG',state:'no_match',volume:'2',close:'000.000',change_pct:'-0.0001'},
 {symbol:'NONE',state:'unknown',volume:null,close:null,change_pct:null},
 {symbol:'BAD',state:'unknown',volume:'not a number',close:undefined,change_pct:'NaN'},
 {symbol:'UNSAFE',state:'unknown',volume:9007199254740992,close:Infinity,change_pct:NaN}
];
let scanPage={items:input};const retained=structuredClone(input);
const ordered=()=>visibleScanRows().map(x=>x.symbol);
"""
        checks = r"""
assert.deepEqual(ordered(),['EXP','ZZZ','AAA','NEG','ZERO','BAD','NONE','UNSAFE']);
controls.scanSort='close';
assert.deepEqual(ordered(),['ZZZ','AAA','EXP','NEG','ZERO','BAD','NONE','UNSAFE']);
controls.scanSort='change_pct';
assert.deepEqual(ordered(),['EXP','ZERO','NEG','ZZZ','AAA','BAD','NONE','UNSAFE']);
controls.scanState='match';controls.scanSort='volume';
assert.deepEqual(ordered(),['ZZZ','AAA','ZERO']);
controls.scanSearch='ZZ';assert.deepEqual(ordered(),['ZZZ']);
controls.scanSearch='';controls.scanState='all';controls.scanSort='symbol';
assert.deepEqual(ordered(),['AAA','BAD','EXP','NEG','NONE','UNSAFE','ZERO','ZZZ']);
assert.deepEqual(input,retained);
scanPage=null;assert.deepEqual(visibleScanRows(),[]);
"""
        run = subprocess.run(["node", "-"], input=fixture + actual + checks, text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        # The same visible ordering drives both direct downloads.
        self.assertIn("for(const r of visibleScanRows())", src)
        self.assertIn("rows=visibleScanRows(),conditionRows", src)
