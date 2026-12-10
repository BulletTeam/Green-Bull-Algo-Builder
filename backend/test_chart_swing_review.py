"""Swing chat cannot answer from another symbol, an open bar or a different chart."""
from pathlib import Path
import runpy
import shutil
import subprocess
import unittest


class ChartSwingReviewTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for chart logic")
    def test_exact_chart_bar_and_scenario_boundaries(self):
        scripts=Path(__file__).parent/"gb_backend/web/desk"
        js=runpy.run_path(str(scripts/"chart_swing_review.py"))["JS"]
        cases=r"""
const assert=require('node:assert/strict'), day=86400000, start=Date.UTC(2026,9,1);
const member={exchange:'NSE',symbol:'FIXTURE'};
const values=Array.from({length:60},(_,i)=>100+i*.40+[0,3,5,3,0,-1,-2,-1][i%8]);
values[57]=121;values[58]=122;values[59]=122.6;
const bars=values.map((p,i)=>({day:new Date(start+i*day).toISOString().slice(0,10),open:p,close:p,high:p+.7,low:p-.7}));
const report={...member,source:'stored_yahoo_daily',status:'stored_history',
              live:false,execution_eligible:false,instrument:{id:'fixture'},bars};
const vp={startMs:start,endMs:start+59*day}, now=start+60*day;
const r=gbStoredSwingReview(report,member,vp,now);
assert(r&&r.executionEligible===false);
assert.equal(r.state,'watch_up');
assert.equal(r.timeframe,'1D');
assert(r.sma20>r.sma50);
assert(r.high.price>r.close&&r.close>r.low.price);
assert.equal(gbStoredSwingReview(report,{...member,symbol:'FOREIGN'},vp,now),null);
assert.equal(gbStoredSwingReview(report,member,{...vp,endMs:vp.endMs-day},now),null);
assert.equal(gbStoredSwingReview(report,member,vp,now-day),null);
assert.equal(gbStoredSwingReview(report,member,vp,now+8*day),null);
assert.equal(gbStoredSwingReview({...report,live:true},member,vp,now),null);
assert.equal(gbStoredSwingReview({...report,bars:bars.slice(-40)},member,vp,now),null);
const bad=[...bars];bad[59]={...bad[59],stock_splits:'2'};
assert.equal(gbStoredSwingReview({...report,bars:bad},member,vp,now),null);
const flipped=bars.map(b=>({...b,open:300-b.open,close:300-b.close,high:300-b.low,low:300-b.high}));
assert.equal(gbStoredSwingReview({...report,bars:flipped},member,vp,now).state,'watch_down');
"""
        run=subprocess.run(["node"],input=js+cases,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)
