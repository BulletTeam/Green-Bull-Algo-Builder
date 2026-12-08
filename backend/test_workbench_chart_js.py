"""Read-only comparative chart scalar, axis and valuation grouping checks."""
import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk.lab_market_workbench import JS


@skipUnless(shutil.which("node"),"Node unavailable")
class WorkbenchChartTests(TestCase):
    def run_js(self,body):
        result=subprocess.run(["node","-"],input=JS+"\n"+body,text=True,
                              capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_scalar_and_time_axis_do_not_fabricate_points(self):
        self.run_js("""
const assert=require('node:assert/strict');
for(const value of [null,undefined,'',true,false,[],{},'NaN','Infinity','0x20',' 2 '])
 assert.equal(dockChartNumeric(value),null);
assert.equal(dockChartNumeric('0'),0);
assert.equal(dockChartNumeric('-1.25'),-1.25);
assert.equal(dockChartNumeric('1e-6'),0.000001);
assert.deepEqual(dockChartAxis([{day:'a'},{day:'b'}]),{timed:false,first:0,last:1});
assert.deepEqual(dockChartAxis([{minute:100},{minute:103}]),{timed:true,first:100,last:103});
for(const rows of [[{minute:100},{}],[{minute:100},{minute:100}],
 [{minute:100},{minute:99}],[{minute:'100'}]])
 assert.equal(dockChartAxis(rows),null);
""")

    def test_valuation_series_preserve_source_and_units(self):
        self.run_js("""
const assert=require('node:assert/strict');
const rows=[{metric:'pe',source:'a',unit:'ratio',value:'10'},
 {metric:'pe',source:'b',unit:'ratio',value:'20'},
 {metric:'pe',source:'a',unit:null,value:'30'},
 {metric:'pb',source:'a',unit:'ratio',value:'40'},
 {metric:'pe',source:'a',unit:'ratio',value:'11'}];
const groups=dockValuationGroups(rows,'pe');
assert.equal(groups.length,3);
assert.deepEqual(groups[0].rows.map(r=>r.value),['10','11']);
assert.equal(groups[1].source,'b');
assert.equal(groups[2].unit,null);
""")
