"""Shared chart touch interaction preserves observed data and bounded viewport."""
import shutil
import subprocess
import unittest

from gb_backend.web.desk_chart_view import CHART_JS


@unittest.skipUnless(shutil.which("node"),"Node required")
class SharedChartTouchPinchTests(unittest.TestCase):
    def test_midpoint_anchor_bounds_partial_release_and_identity_fence(self):
        scenario=r"""
const assert=require('node:assert/strict');
const raw=Array.from({length:180},(_,i)=>({t:i*60000,o:100+i,h:101+i,l:99+i,c:100+i}));
const chart=Object.assign(Object.create(DeskCandleChart.prototype),{
 bars:raw,identity:'verified-scope',step:60000,calendarFrame:null,count:60,offset:20,totalSlots:raw.length,
 plot:{clientWidth:320,getBoundingClientRect(){return {left:0,width:320};}},
 touchPointers:new Map(),pinch:null,drag:null,touchBlocked:false,drawMode:null,
 requestViewRender(){this.paints=(this.paints||0)+1;}
});
const original=JSON.stringify(raw);
const points=(a,b)=>{chart.touchPointers=new Map([[1,{x:a,y:100}],[2,{x:b,y:100}]]);};
points(113,183);chart.startTouchPinch();
const initial=chart.pinch.anchor;assert.equal(chart.pinch.count,60);
points(80,216);chart.moveTouchPinch();
assert.equal(chart.count,31);assert.ok(chart.offset>20);
const newAnchor=chart.offset+(1-chart.touchMidFraction(148))*chart.count-.5;
assert.ok(Math.abs(initial-newAnchor)<=.5);
const previous=chart.offset;
chart.endViewPointer({pointerType:'touch',pointerId:2});
assert.equal(chart.pinch,null);assert.equal(chart.drag,null);assert.equal(chart.touchBlocked,true);
assert.equal(chart.touchPointers.size,1);assert.equal(chart.offset,previous);
chart.endViewPointer({pointerType:'touch',pointerId:1});
assert.equal(chart.touchBlocked,false);assert.equal(chart.touchPointers.size,0);
points(80,216);chart.startTouchPinch();points(110,186);chart.moveTouchPinch();
assert.ok(chart.count>31);
points(140,156);chart.startTouchPinch();points(-2000,2200);chart.moveTouchPinch();
assert.equal(chart.count,8);assert.ok(chart.offset>=0);
points(-2000,2200);chart.startTouchPinch();points(144,152);chart.moveTouchPinch();
assert.equal(chart.count,240);assert.equal(chart.offset,0);
points(100,200);chart.startTouchPinch();const oldCount=chart.count,oldOffset=chart.offset;
chart.identity='other-owner/source';points(80,220);chart.moveTouchPinch();
assert.equal(chart.count,oldCount);assert.equal(chart.offset,oldOffset);assert.equal(chart.pinch,null);assert.equal(chart.touchBlocked,true);
chart.endViewPointer({pointerType:'touch',pointerId:1});chart.endViewPointer({pointerType:'touch',pointerId:2});
assert.equal(chart.touchBlocked,false);
chart.drawMode='trendline';points(100,200);chart.startTouchPinch();
assert.equal(chart.pinch,null);assert.equal(chart.touchBlocked,true);
chart.endViewPointer({pointerType:'touch',pointerId:1});chart.endViewPointer({pointerType:'touch',pointerId:2});
assert.equal(JSON.stringify(chart.bars),original);
assert.ok(chart.paints>=3);
"""
        done=subprocess.run(["node","-"],input=CHART_JS+"\n"+scenario,text=True,capture_output=True,timeout=15)
        self.assertEqual(done.returncode,0,done.stderr)
