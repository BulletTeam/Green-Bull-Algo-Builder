"""Tests the same JS detector bundled into the chart UI."""
from pathlib import Path
import runpy
import shutil
import subprocess
import unittest


class ChartDivergenceTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for the desk chart JS")
    def test_real_closed_bar_regular_divergence_and_fail_closed_cases(self):
        js = runpy.run_path(str(Path(__file__).parent/"gb_backend/web/desk/chart_divergence.py"))["JS"]
        tests = r"""
const assert=require('node:assert/strict'), day=86400000, start=Date.UTC(2026,6,1);
const closes=[...Array.from({length:16},(_,i)=>100+i%4),82,90,94,98,88,93,96];
const date=i=>new Date(start+i*day).toISOString().slice(0,10);
const bars=closes.map((close,i)=>({day:date(i),open:String(close),close:String(close),
 high:String(close+1),low:String(i===16?80:i===20?75:close-1),stock_splits:'0.0000'}));
const selection={exchange:'NSE',symbol:'RELIANCE'};
const report={...selection,source:'stored_yahoo_daily',status:'stored_history',
 live:false,execution_eligible:false,instrument:{id:'instrument-id'},bars};
const vp={startMs:start,endMs:start+(bars.length-1)*day};
const now=start+bars.length*day;
const run=(data=report,view=vp,scope=selection,clock=now)=>gbStoredChartRsiDivergence(data,scope,view,clock);
const bull=run();
assert.equal(bull.direction,'bullish');
assert.deepEqual([bull.first.day,bull.second.day,bull.confirmedDay,bull.asOfDay],[date(16),date(20),date(22),date(22)]);
assert.deepEqual([bull.first.price,bull.second.price],[80,75]);
assert(bull.first.rsi<bull.second.rsi);
assert.equal(bull.live,false);
assert.equal(bull.executionEligible,false);
assert.equal(bull.instrumentId,'instrument-id');
const mirrored=bars.map(b=>({...b,open:String(250-Number(b.open)),close:String(250-Number(b.close)),
 high:String(250-Number(b.low)),low:String(250-Number(b.high))}));
const bear=run({...report,bars:mirrored});
assert.equal(bear.direction,'bearish');
assert(bear.first.rsi>bear.second.rsi);
assert(Math.abs(bull.second.rsi+bear.second.rsi-100)<.011);
assert.equal(run({...report,bars:bars.slice(0,-1)}),null,'five-bar pivot not confirmed');
assert.equal(run(report,{startMs:start+15*day,endMs:vp.endMs}),null,'first pivot context cropped');
assert.equal(run(report,{...vp,endMs:start+21*day}),null,'current viewport panned backwards');
assert.equal(run(report,vp,selection,now+10*day),null,'stored history stale');
assert.equal(run(report,vp,selection,start+23*day-19800000-1),null,'latest candle not a completed IST day');
assert.equal(run(report,vp,selection,start+23*day-19800000)?.direction,'bullish','IST date boundary');
assert.equal(run(report,vp,{exchange:'BSE',symbol:selection.symbol}),null);
assert.equal(run({...report,status:'no_history'}),null);
assert.equal(run({...report,live:true}),null);
assert.equal(run({...report,execution_eligible:true}),null);
assert.equal(run({...report,instrument:null}),null);
assert.equal(run({...report,source:'groww_incomplete'}),null);
for(const [i,change] of [[20,{low:'80'}],[20,{low:'99'}],[20,{day:date(19)}],
 [19,{stock_splits:'2.0'}],[19,{open:null}],[22,{day:'2026-06-31'}]]) {
 const bad=bars.map((b,j)=>i===j?{...b,...change}:b);
 assert.equal(run({...report,bars:bad}),null);
}
"""
        result = subprocess.run(["node"], input=js+"\n"+tests,
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
