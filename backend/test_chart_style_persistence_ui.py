"""Archived Chart appearance survives navigation, fenced by exact owner and chart."""
from pathlib import Path
import shutil
import subprocess
import unittest


class ChartStylePersistenceUITests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required")
    def test_style_reopen_and_stale_toolbar_owner_reset(self):
        from gb_backend.web.desk_chart_view import CHART_JS
        src=(Path(__file__).parent/'gb_backend/web/desk/quant_lab_shell.py').read_text()
        clear=src[src.index('function clearQuantChart('):src.index('function showQuantPage(')]
        body=src[src.index('async function openQuantProviderIndexChart('):src.index('function openQuantAnalysis(')]
        fixture=r"""
const assert=require('node:assert/strict');
let quantChartRequest=0,quantInstrumentRev=0,gbQuantPage='mchart',quantInstrumentReport=null;
let quantSelectedInstrument={exchange:'INDEX',symbol:'BN'},quantInstrumentChart=null,owner='owner-a';
const quantMathDrawings={clear(){},bind(){throw Error('Index scope must not bind equity drawings');}};
const quantPopup={viewport(){}},quantSession={account:()=>owner};
let visionRefreshes=0;const quantBuilder={refreshChartContext(){assert.equal(quantInstrumentReport,null);visionRefreshes++;}};
const nodes=new Map();
const $=id=>{if(!nodes.has(id))nodes.set(id,{replaceChildren(){}});return nodes.get(id);};
function chart(){
 const c=Object.assign(Object.create(DeskCandleChart.prototype),{styleSelect:{value:'candlestick'},disposed:false,
 displayStyle:'candlestick',bars:[{c:12}],stopLiveMotion(){},render(){this.styleSelect.value=this.displayStyle;},
 dispose(){this.disposed=true;}});
 c.styleSelect.onchange=()=>c.setDisplayStyle(c.styleSelect.value);return c;
}
function reopen(source){
 clearQuantChart();const c=chart();quantInstrumentChart=c;
 if(typeof bindQuantChartStyle==='function')bindQuantChartStyle(c,source);return c;
}
function choose(c,style){c.styleSelect.value=style;c.styleSelect.onchange();}
const c=reopen('archive');choose(c,'line');assert.equal(c.displayStyle,'line');
const d=reopen('archive');assert.equal(d.displayStyle,'line');
choose(c,'ohlc');assert.equal(reopen('archive').displayStyle,'line');
assert.equal(reopen('provider-minutes').displayStyle,'candlestick');
quantSelectedInstrument={exchange:'INDEX',symbol:'N50'};
const e=reopen('archive');assert.equal(e.displayStyle,'candlestick');choose(e,'heikin_ashi');
quantSelectedInstrument={exchange:'INDEX',symbol:'BN'};
assert.equal(reopen('archive').displayStyle,'line');
const f=quantInstrumentChart;choose(f,'invalid-style');assert.equal(f.displayStyle,'line');
owner='owner-b';choose(f,'ohlc');clearQuantInstrument(true);assert.equal(visionRefreshes,1);
quantSelectedInstrument={exchange:'INDEX',symbol:'BN'};
assert.equal(reopen('archive').displayStyle,'candlestick');
assert.equal(reopen('provider-minutes').displayStyle,'candlestick');
"""
        result=subprocess.run(['node'],input=CHART_JS+'\n'+clear+'\n'+body+'\n'+fixture,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        for call in ("bindQuantChartStyle(chart,'provider-minutes')",
                     "bindQuantChartStyle(quantInstrumentChart,'archive')",
                     "bindQuantChartStyle(quantInstrumentChart,'equity-daily')"):
            self.assertIn(call,body)
