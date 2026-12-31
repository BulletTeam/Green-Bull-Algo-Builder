"""Exact canonical anchors and local mathematical drawing behavior."""
from copy import deepcopy
from shutil import which
from subprocess import run
from unittest import TestCase,skipUnless
from gb_backend.ai.chart_drawings import validate_chart_drawings,DRAWING_ANCHORS
from gb_backend.web.desk_chart_view import CHART_JS

T=1735689600000
A={'time_ms':T,'price':100};B={'time_ms':T+2*86400000,'price':120};C={'time_ms':T+86400000,'price':125}


class ChartDrawingsMathTests(TestCase):
    def test_supported_and_legacy_layouts_use_same_exact_anchor_format(self):
        drawings=[dict(kind=k,anchors=[A,B,C][:n]) for k,n in DRAWING_ANCHORS.items()]
        self.assertIs(validate_chart_drawings(7,drawings),drawings)
        self.assertEqual(validate_chart_drawings(0,[]),[])
        self.assertEqual(validate_chart_drawings(0,[dict(kind='range',anchors=[A,dict(B,price=100)])])[0]['anchors'][1]['price'],100)

    def test_invalid_shapes_and_degenerate_ranges_rejected_before_storage(self):
        rows=[dict(kind='brush',anchors=[A]),dict(kind='channel',anchors=[A,B]),
              dict(kind='trendline',anchors=[A,dict(A,price=120)]),dict(kind='fibonacci',anchors=[A,dict(B,price=100)]),
              dict(kind='rectangle',anchors=[A,dict(B,price=100)]),dict(kind='channel',anchors=[A,B,dict(C,price=110)]),
              dict(kind='vertical',anchors=[dict(A,price=float('nan'))]),dict(kind='horizontal',anchors=[dict(A,time_ms=True)]),
              dict(kind='range',anchors=[A,dict(B,secret=1)]),dict(kind='horizontal',anchors=[A],hidden=True)]
        for d in rows:
            with self.subTest(kind=d['kind']),self.assertRaises(ValueError):validate_chart_drawings(0,[d])
        with self.assertRaises(ValueError):validate_chart_drawings(0,[dict(kind='horizontal',anchors=[A])]*33)
        with self.assertRaises(ValueError):validate_chart_drawings(True,[])

    @skipUnless(which('node'),'Node required')
    def test_exact_observed_candle_math_and_no_raw_mutation(self):
        checks=r'''
const assert=require('node:assert/strict');
const T=1735689600000,D=86400000,A={time_ms:T,price:100},B={time_ms:T+2*D,price:120},C={time_ms:T+D,price:125};
const rows=[{t:T,l:95,h:105},{t:T+D,l:108,h:118},{t:T+2*D,l:118,h:122},{t:T+3*D,l:200,h:210}];
const before=JSON.stringify(rows),d=(kind,anchors)=>({kind,anchors});
assert.deepEqual(deskDrawingMath(d('vertical',[A]),rows),{kind:'vertical',time_ms:T});
let m=deskDrawingMath(d('trendline',[A,B]),rows);assert.equal(m.days,2);assert.equal(m.delta,20);assert.equal(m.delta_pct,20);assert.equal(m.slope_per_day,10);assert.equal(m.touches,3);
m=deskDrawingMath(d('range',[A,B]),rows);assert.equal(m.observed,3);assert.equal(m.overlap,3);assert.equal(m.inside,1);assert.equal(m.low,100);assert.equal(m.high,120);
m=deskDrawingMath(d('rectangle',[B,A]),rows);assert.equal(m.days,-2);assert.equal(m.overlap,3);
m=deskDrawingMath(d('fibonacci',[A,B]),rows);assert.equal(m.levels.length,7);assert.equal(m.levels[0].price,120);assert.equal(m.levels[3].price,110);assert.equal(m.levels[6].price,100);assert.equal(m.levels[3].touches,1);
m=deskDrawingMath(d('channel',[A,B,C]),rows);assert.equal(m.width,15);assert.equal(m.slope_per_day,10);assert.equal(m.touches,3);assert.equal(m.inside,0);
const reverse=deskDrawingMath(d('channel',[B,A,C]),rows);assert.equal(reverse.width,m.width);assert.equal(reverse.slope_per_day,m.slope_per_day);
assert.equal(deskDrawingValid(d('channel',[A,B,{...C,price:110}])),false);assert.equal(deskDrawingMath(d('fibonacci',[A,{...B,price:100}]),rows),null);
assert.equal(deskDrawingMath(d('range',[A,B]),[]).observed,0);
assert.equal(JSON.stringify(rows),before);
'''
        result=run(['node','-'],input=CHART_JS+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
