"""Observed native charts expose drawing-only style controls without trading."""
import shutil
import subprocess
import unittest


class ChartDisplayStylesUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for real chart style handler")
    def test_read_only_chart_style_selector_and_raw_evidence_preservation(self):
        from gb_backend.web.desk_chart_view import CHART_JS
        start=CHART_JS.index("  this.displayStyle='candlestick';")
        end=CHART_JS.index("  this.timeframeCache=new Map();",start)
        control=CHART_JS[start:end]
        fixture=r"""
const assert=require('node:assert/strict');
const document={createElement(tag){return {tag,children:[],attrs:{},append(...x){this.children.push(...x);},setAttribute(k,v){this.attrs[k]=v;}};}};
const Option=class{constructor(label,value){this.label=label;this.value=value;}};
function styles(liveRunTimeframes,displayStyles){"""
        test=r"""
}
const raw=[{t:60000,o:100,h:110,l:90,c:105},{t:120000,o:105,h:115,l:95,c:100}],snapshot=JSON.stringify(raw);
const chart=Object.assign(Object.create(DeskCandleChart.prototype),{toolbar:document.createElement('div'),bars:raw,identity:'exact',step:60000,
 disposed:false,stopLiveMotion(){},render(){this.renderCount=(this.renderCount||0)+1;}});
styles.call(chart,false,true);
assert.ok(chart.styleSelect,'stored chart style control missing');
assert.deepEqual(chart.styleSelect.children.map(o=>o.value),['candlestick','line','ohlc','heikin_ashi']);
assert.equal(chart.displayStyle,'candlestick');
for(const style of ['line','ohlc','heikin_ashi','candlestick']){
 chart.styleSelect.value=style;chart.styleSelect.onchange();
 assert.equal(chart.displayStyle,style);assert.equal(JSON.stringify(chart.bars),snapshot);
 if(style==='heikin_ashi'){assert.notDeepEqual(chart.drawingBars(),raw);assert.equal(JSON.stringify(chart.bars),snapshot);}
}
assert.equal(chart.renderCount,4);
assert.equal(chart.setDisplayStyle('not-a-style'),false);
const old={toolbar:document.createElement('div')};styles.call(old,false,false);assert.equal(old.styleSelect,undefined);
const live={toolbar:document.createElement('div')};styles.call(live,true,false);assert.ok(live.styleSelect);
"""
        done=subprocess.run(["node"],input=CHART_JS+"\n"+fixture+control+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(done.returncode,0,done.stderr)
