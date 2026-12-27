"""Native Desk candle renderer has explicit dark/light plot colors."""
import shutil
import subprocess
import unittest


class ChartLightAppearanceUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for native SVG renderer")
    def test_light_svg_palette_preserves_observed_candle_data(self):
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
const bars=[{t:60000,o:10,h:12,l:9,c:11,v:'100'},{t:120000,o:11,h:13,l:8,c:10,v:'200'}],raw=JSON.stringify(bars);
Object.assign(chart,{disposed:false,displayStyle:'candlestick',svg:el('svg'),plot:el('plot'),info:el('info'),
 nodes:new Map(),viewFrame:null,paintTimer:null,bars,count:8,offset:0,step:60000,stored:true,minuteMode:false,
 calendarFrame:null,timeFormat:new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata'}),renderSamples:[],
 updateControls:noop,updateLayerLegend:noop,updateIndicatorStatus:noop,drawingMeasurements:noop,
 exactBarInfo:()=>'',visibleIndicatorStudies:()=>[],liveMotionKey:()=>null,stopLiveMotion:noop,gpuCandles:()=>false,
 sma:[],drawings:[],markers:[],layerVisibility:{fills:false,builder:false},linkedTime:null,researchEnabled:false});
function byAttr(name,value){return chart.svg.children.find(e=>e.getAttribute(name)===value);}
chart.render();assert.equal(chart.svg.children[0].getAttribute('fill'),'#131722');
assert.equal(byAttr('data-candle','60000').getAttribute('fill'),'#089981');
assert.equal(byAttr('data-candle','120000').getAttribute('fill'),'#f23645');
document.documentElement.dataset.quantChartTheme='light';chart.render();
assert.equal(chart.svg.children[0].getAttribute('fill'),'#f8fafc','light chart plot must actually render light');
assert.ok(byAttr('fill','#334155'),'axis labels need contrasting light color');
assert.ok(byAttr('stroke','#dce3eb'),'light grid must render');
assert.equal(byAttr('data-candle','60000').getAttribute('fill'),'#089981');
assert.equal(byAttr('data-candle','120000').getAttribute('fill'),'#f23645');
assert.equal(JSON.stringify(chart.bars),raw,'appearance must never change observed data');
const pane=el('pane');chart.indicatorPanes=pane;chart.indicatorStyleVersion=1;
const study={item:{spec:{label:'RSI',id:'rsi',pane:'oscillator'}},lines:[{meta:{id:'rsi',kind:'line'},style:{color:'#123456',width:2},
 points:[{t:60000,v:60,bar:bars[0]},{t:120000,v:40,bar:bars[1]}]}]};
chart.renderIndicatorPanes([study],{w:500,left:8,right:426,x:t=>t/60000,start:0,end:120000,slot:10});
assert.equal(pane.children[0].children[1].children[0].getAttribute('fill'),'#f8fafc');
assert.ok(pane.children[0].children[1].children.some(e=>e.getAttribute('stroke')==='#123456'),'custom trace color stays exact');
delete document.documentElement.dataset.quantChartTheme;chart.render();
assert.equal(chart.svg.children[0].getAttribute('fill'),'#131722');
"""
        result=subprocess.run(["node"],input=CHART_JS+"\n"+script,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
