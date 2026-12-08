"""Actual instrument chart drawing contract and history renderer lifecycle."""
import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk_instrument_view import INSTRUMENT_JS


@skipUnless(shutil.which("node"),"Node unavailable")
class InstrumentChartLayoutTests(TestCase):
    def run_js(self,body):
        result=subprocess.run(["node","-"],input=body,text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_drawing_receipt_checks_scope_revision_and_coordinates(self):
        start=INSTRUMENT_JS.index("function storedDrawingReceipt(")
        end=INSTRUMENT_JS.index("async function preloadStoredDrawings(",start)
        self.run_js(INSTRUMENT_JS[start:end]+"""
const assert=require('node:assert/strict');
const anchor={time_ms:1700000000000,price:100};
const drawing={kind:'horizontal',anchors:[anchor]};
const layout={instrument_id:'fixture',revision:2,drawings:[drawing]};
assert.equal(storedDrawingReceipt(layout,'fixture',2),true);
for(const bad of [{...layout,revision:1},{...layout,instrument_id:'other'},
 {...layout,drawings:[{kind:'trendline',anchors:[anchor,anchor]}]},
 {...layout,drawings:[{kind:'horizontal',anchors:[{...anchor,price:Infinity}]}]}])
 assert.equal(storedDrawingReceipt(bad,'fixture',2),false);
assert.equal(storedDrawingFingerprint(layout.drawings),storedDrawingFingerprint([{anchors:[{price:100,time_ms:1700000000000}],kind:'horizontal'}]));
assert.notEqual(storedDrawingFingerprint(layout.drawings),storedDrawingFingerprint([{...drawing,anchors:[{...anchor,price:101}]}]));
""")

    def test_clear_run_chart_disposes_detached_history_renderer(self):
        start=INSTRUMENT_JS.index("function clearRunChart(")
        end=INSTRUMENT_JS.index("let runPayoffScenario=",start)
        self.run_js("""
const assert=require('node:assert/strict');
let runChartRevision=0,runChartTimer=null,runChartSelection={},runChartRoute={};
let disposed=[];
let runChartRenderer={dispose:()=>disposed.push('main')},runHistoryRenderer={dispose:()=>disposed.push('history')};
const nodes=new Map(),$=id=>{if(!nodes.has(id))nodes.set(id,{replaceChildren(){}});return nodes.get(id);};
function clearRunStream(){}
"""+INSTRUMENT_JS[start:end]+"""
clearRunChart();assert.deepEqual(disposed,['main','history']);
assert.equal(runHistoryRenderer,null);assert.equal(runChartSelection,null);
clearRunChart();assert.deepEqual(disposed,['main','history']);
""")
