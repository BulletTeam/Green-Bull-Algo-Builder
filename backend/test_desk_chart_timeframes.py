"""Pure JS chart calculations, no browser, broker or trading calls."""
import shutil
import subprocess
import unittest

from gb_backend.web.desk_chart_view import CHART_JS


@unittest.skipUnless(shutil.which("node"),"Node unavailable for JS chart tests")
class DeskChartTimeframeTests(unittest.TestCase):
    def run_js(self, body):
        result=subprocess.run(["node","-"],input=CHART_JS+"\n"+body,text=True,
                              capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_calendar_and_scalar_evidence(self):
        self.run_js("""
const assert=require('node:assert/strict');
const t=Date.UTC(2026,11,4,3,45),row={start_ms:t,open:'100',high:'102',low:'99',close:'101',volume:'9007199254740993'};
for(const invalid of [null,{},[],true,' 101 ','0x65'])assert.equal(deskDecodeBars([{...row,close:invalid}],60000),null);
for(const invalid of [null,true,[],{},'0x0'])assert.equal(deskDecodeBars([{...row,start_ms:invalid}],60000),null);
assert.equal(deskDecodeBars([null],60000),null);
assert.equal(deskDecodeBars([row],0),null);
assert.equal(deskDecodeBars([{...row,volume:['2']}],60000)[0].v,null);
const b=deskDecodeBars([{...row,session_start_ms:t,session_end_ms:t+60000,calendar_known:false}],60000)[0];
assert.equal(aggregateDeskMinutes([b],60)[0].coverageComplete,false);
const invalid={...b,calendarKnown:true,sessionStart:t-1,sessionEnd:t+60000};
assert.equal(aggregateDeskMinutes([invalid],60)[0].calendarState,'outside_reviewed_grid');
const valid={...b,calendarKnown:true};
assert.equal(aggregateDeskMinutes([valid],60)[0].coverageComplete,true);
assert.equal(valid.v,'9007199254740993');
""")

    def test_incremental_rebuild_matches_full_rebuild_after_calendar_correction(self):
        self.run_js("""
const assert=require('node:assert/strict');
const t=Date.UTC(2026,11,4,3,45);
const row=(minute,start,end)=>({t:t+minute*60000,o:100,h:103,l:99,c:101+minute,v:'2',sessionStart:t+start*60000,sessionEnd:t+end*60000,calendarKnown:true});
let previous=[row(0,0,2),row(1,0,2)],cache=prepareDeskTimeframes(null,new Map(),previous,false);
for(const [next,same] of [
 [[row(0,0,2),row(1,1,2)],true],
 [[row(0,0,2),row(1,1,2),row(2,2,4)],true],
 [[row(0,0,2)],true],
 [[],true],
 [[row(0,0,2)],false],
]){
 const updated=prepareDeskTimeframes(previous,cache,next,same);
 for(const tf of DESK_CHART_TIMEFRAMES)assert.deepEqual(updated.get(tf),aggregateDeskMinutes(next,tf),'timeframe '+tf);
 previous=next;cache=updated;
}
""")
