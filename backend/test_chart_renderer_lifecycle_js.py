"""Exercise real chart renderer lifecycle methods in Node, without broker or DOM I/O."""
import shutil
import subprocess
from unittest import TestCase,skipUnless
from gb_backend.web.desk_chart_view import CHART_JS


@skipUnless(shutil.which("node"),"Node unavailable")
class ChartRendererLifecycleTests(TestCase):
    def run_js(self,body):
        result=subprocess.run(["node","-"],input=CHART_JS+"\n"+body,text=True,
                              capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_identical_stored_snapshot_keeps_replay_cursor(self):
        self.run_js("""
const assert=require('node:assert/strict');
const t=Date.UTC(2025,0,1),rows=[0,1,2].map(i=>({start_ms:t+i*86400000,open:100,high:103,low:99,close:101,volume:0}));
const chart=Object.create(DeskCandleChart.prototype);
Object.assign(chart,{bars:[],markers:[],minuteMode:false,identity:'',offset:0,count:60,
 disposed:false,fullBars:null,timeframeCache:new Map(),sma:[],inputSignature:null});
let ended=0,rendered=0;
chart.endReplay=function(){ended++;this.replaySource=null;this.replayAt=null;};
chart.scheduleRender=()=>rendered++;
const snapshot={instrument:['NSE','FIXTURE'],interval_seconds:86400,stored_history:true,chart:{generation:'fixture',closed:rows,current:null}};
chart.update(snapshot);
assert.equal(chart.bars.length,3);
chart.replaySource=chart.fullBars;chart.replayAt=1;chart.bars=chart.fullBars.slice(0,2);
const visible=chart.bars;
chart.update(structuredClone(snapshot));
assert.equal(chart.replayAt,1);assert.equal(chart.bars,visible);assert.equal(ended,1);assert.equal(rendered,1);
const revised=structuredClone(snapshot);revised.chart.closed[2].close=102;
chart.update(revised);
assert.equal(chart.replaySource,null);assert.equal(chart.bars.length,3);
assert.equal(chart.bars[2].c,102);assert.equal(ended,2);assert.equal(rendered,2);
""")

    def test_dispose_is_idempotent_and_releases_owned_nodes(self):
        self.run_js("""
const assert=require('node:assert/strict');
const chart=Object.create(DeskCandleChart.prototype);
const removed=[];let cleared=0,disconnected=0;
Object.assign(chart,{disposed:false,clearData:()=>cleared++,resizeObserver:{disconnect:()=>disconnected++},
 host:{classList:{remove:()=>{}}},viewFrame:null,gpu:null});
for(const key of ['toolbar','info','plot','measurements'])chart[key]={remove:()=>removed.push(key)};
chart.dispose();chart.dispose();chart.update(null);
assert.equal(cleared,1);assert.equal(disconnected,1);
assert.deepEqual(removed,['toolbar','info','plot','measurements']);
assert.equal(chart.disposed,true);
""")
