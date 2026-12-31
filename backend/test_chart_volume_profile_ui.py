"""Stored chart observed volume close-bucket overlay (not exchange VAP)."""
import shutil
import subprocess
import unittest


class ChartVolumeProfileUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for native SVG renderer")
    def test_observed_volume_profile_exact_totals_and_missing_scope(self):
        from gb_backend.web.desk_chart_view import CHART_JS
        script=r"""
const assert=require('node:assert/strict');
function el(tag='node'){
 const e={tag,attrs:{},children:[],style:{},dataset:{},namespaceURI:'http://www.w3.org/2000/svg',clientWidth:500,
 getAttribute(k){return this.attrs[k]??null;},setAttribute(k,v){this.attrs[k]=String(v);},getAttributeNames(){return Object.keys(this.attrs);},
 removeAttribute(k){delete this.attrs[k];},
 insertBefore(n,next){if(n.parentNode)n.remove();const i=next?this.children.indexOf(next):-1;if(i>=0)this.children.splice(i,0,n);else this.children.push(n);n.parentNode=this;},
 append(...items){for(const n of items)this.insertBefore(n,null);},remove(){const p=this.parentNode;if(p){p.children.splice(p.children.indexOf(this),1);this.parentNode=null;}},
 replaceChildren(){for(const n of this.children)n.parentNode=null;this.children=[];}};
 Object.defineProperties(e,{firstChild:{get(){return this.children[0]??null;}},firstElementChild:{get(){return this.children[0]??null;}},
 nextSibling:{get(){return this.parentNode?.children[this.parentNode.children.indexOf(this)+1]??null;}}});return e;
}
const document={documentElement:{dataset:{}},createElementNS:(ns,tag)=>el(tag),createElement:tag=>el(tag)};
const noop=()=>{},chart=Object.create(DeskCandleChart.prototype);
const bars=[{t:60000,o:10,h:12,l:9,c:11,v:'9007199254740993'},{t:120000,o:11,h:13,l:8,c:10,v:'200'},{t:180000,o:11,h:13,l:8,c:12,v:null}],raw=JSON.stringify(bars);
Object.assign(chart,{disposed:false,displayStyle:'candlestick',svg:el('svg'),plot:el('plot'),info:el('info'),
 nodes:new Map(),viewFrame:null,paintTimer:null,bars,count:8,offset:0,step:60000,stored:true,minuteMode:false,
 calendarFrame:null,timeFormat:new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata'}),renderSamples:[],
 updateControls:noop,updateLayerLegend:noop,updateIndicatorStatus:noop,drawingMeasurements:noop,
 exactBarInfo:()=>'',visibleIndicatorStudies:()=>[],liveMotionKey:()=>null,stopLiveMotion:noop,gpuCandles:()=>false,
 sma:[],drawings:[],markers:[],layerVisibility:{fills:false,builder:false},linkedTime:null,researchEnabled:false});
function byAttr(name,value){return chart.svg.children.find(e=>e.getAttribute(name)===value);}
chart.profileEnabled=true;chart.profileStatus=el('output');
chart.render();const bins=()=>chart.svg.children.filter(e=>e.getAttribute('data-volume-profile-bin')!==null);
assert.equal(bins().length,2);assert.equal(bins().reduce((n,e)=>n+BigInt(e.getAttribute('data-reported-volume')),0n),9007199254741193n);
assert.match(chart.profileStatus.textContent,/2 of 3 visible candles report volume/);
assert.match(chart.profileStatus.textContent,/not traded-price volume/);assert.match(chart.profileStatus.textContent,/1 volume missing/);
assert.equal(JSON.stringify(chart.bars),raw);
chart.offset=1;chart.render();assert.match(chart.profileStatus.textContent,/2 of 2 visible candles/);
chart.bars=[bars[2]];chart.offset=0;chart.render();assert.equal(bins().length,0);assert.match(chart.profileStatus.textContent,/Reported volume unavailable/);
chart.bars=[{...bars[2],v:'0'}];chart.render();assert.equal(bins().length,0);assert.match(chart.profileStatus.textContent,/total 0/);
chart.bars=bars;chart.profileEnabled=false;chart.render();assert.equal(bins().length,0);
const equal=deskCloseVolumeProfile([{c:10,v:'9'},{c:10,v:'8'}]);assert.equal(equal.total,17n);assert.equal(equal.bins.length,1);
assert.equal(deskCloseVolumeProfile([{c:10,v:'10000000000000000000'}]).total,10000000000000000000n);
"""
        result=subprocess.run(["node"],input=CHART_JS+"\n"+script,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
