"""Regression witnesses for explicit owner Chart Vision scope and match handling."""
import shutil
import subprocess
import unittest

from gb_backend.web.desk_gb_ai import VISION_CORE_JS
from gb_backend.web.desk.phone_vision import JS
from gb_backend.web.desk.routes import _QUANT_BUILDER_HOST
from gb_backend.web.desk.quant_lab_shell import SCAN_BRIDGE_JS, quant_lab_preview_document

FIXTURE = r"""
const assert=require('node:assert/strict');
let owner='owner-a',managedBuilder=true,epoch=1;
Date.now=()=>Date.parse('2026-12-31T00:00:00Z');
let member={exchange:'NSE',symbol:'AAA'};
const gbChatPanel={hidden:false};
const gbChatOwner=()=>owner,quantCopilotContext=()=>member;
const elements=new Map();
function gbChatEl(id){
 if(!elements.has(id))elements.set(id,{id,value:'',disabled:false,open:false,hidden:false,textContent:'',files:[],replaceChildren(...children){this.textContent=children.map(x=>x.textContent).join('\n');}});
 return elements.get(id);
}
const node=(tag,textContent)=>({tag,textContent});
const pending=[];
const api=(path,scope)=>new Promise((resolve,reject)=>pending.push({path,scope:{...scope},resolve,reject}));
const bars=Array.from({length:20},(_,i)=>{
 const center=100+(i%5)*2+i/2,open=center+(i%3?0:2),close=center+(i%3?2:0);
 return {day:'2026-12-'+String(i+1).padStart(2,'0'),open:String(open),high:String(center+4),low:String(center-2),close:String(close),price_basis:'auto_adjust_false',fetched_at:'2026-12-21T10:00:00Z'};
});
function rasterCandidate(){
 const width=380,height=300,rgba=new Uint8ClampedArray(width*height*4);
 for(let i=0;i<rgba.length;i+=4){rgba[i]=16;rgba[i+1]=24;rgba[i+2]=32;rgba[i+3]=255;}
 function fill(left,top,right,bottom,color){
  for(let y=top;y<=bottom;y++)for(let x=left;x<=right;x++){
   const i=(y*width+x)*4;rgba[i]=color[0];rgba[i+1]=color[1];rgba[i+2]=color[2];
  }
 }
 const y=v=>600-4*Number(v);
 bars.forEach((b,i)=>{
  const x=24+16*i,up=Number(b.close)>Number(b.open),color=up?[8,153,129]:[242,54,69];
  fill(x,y(b.high),x,y(b.low),color);
  fill(x-3,Math.min(y(b.open),y(b.close)),x+3,Math.max(y(b.open),y(b.close)),color);
 });
 const candidate=gbVisionGeometry(width,height,rgba);
 assert.equal(candidate.state,'image_structure_only');
 assert.equal(candidate.candles.length,bars.length);
 return candidate.candles;
}
const report=(symbol)=>({exchange:'NSE',symbol,instrument:{id:'id-'+symbol},source:'stored_yahoo_daily',status:'stored_history',live:false,execution_eligible:false,bars});
"""
CHECKS = r"""
(async()=>{
 const candidate=rasterCandidate();
 if(process.argv.includes('acquisition')){
  const good=gbMatchDaily(candidate,report('AAA'),member,bars.at(-1).day);
  // Independently enumerated closes: 20 visible candles from 102, 102.5, etc.
  const exact=bars.reduce((sum,b)=>sum+Number(b.close),0)/20;
  assert.equal(good.sma20,exact);
  assert.equal(good.first,'2026-12-01');assert.equal(good.last,'2026-12-20');
  const failures=['garbage','2026-12-21T10:00:00','2026-11-30T18:29:59Z',
    '2027-01-01T00:00:00Z','2026-02-30T10:00:00Z','2026-12-21T24:00:00Z'];
  for(const stamp of failures){
   const r=report('AAA');r.bars=bars.map((b,i)=>i===0?{...b,fetched_at:stamp}:b);
   assert.throws(()=>gbMatchDaily(candidate,r,member,bars.at(-1).day),/acquisition/);
  }
  // A valid UTC timestamp from the prior UTC day may represent the correct IST day.
  const cross=report('AAA');cross.bars=bars.map((b,i)=>i===0?{...b,fetched_at:'2026-11-30T18:30:00Z'}:b);
  assert.equal(gbMatchDaily(candidate,cross,member,bars.at(-1).day).sma20,exact);
  const duplicate=report('AAA');duplicate.bars=[...bars,bars.at(-1)];
  assert.throws(()=>gbMatchDaily(candidate,duplicate,member,bars.at(-1).day),/Ambiguous/);
  gbWirePhoneVision();gbPhoneVisionCandidate=candidate;
  gbChatEl('gbPhoneVisionLast').value=bars.at(-1).day;gbPhoneVisionRefresh();
  const button=gbChatEl('gbPhoneVisionMatch'),out=gbChatEl('gbPhoneVisionMarket');
  let request=button.onclick();const wrong=report('AAA');wrong.bars=bars.map((b,i)=>i===0?{...b,fetched_at:'unverified'}:b);
  pending.shift().resolve(wrong);await request;
  assert.match(out.textContent,/acquisition.*No indicators shown/);assert.doesNotMatch(out.textContent,/SMA 20:/);
  request=button.onclick();pending.shift().resolve(report('AAA'));await request;
  assert.ok(out.textContent.includes('SMA 20: '+exact.toFixed(4)));
  return;
 }
 gbWirePhoneVision();
 gbPhoneVisionCandidate=candidate;
 gbChatEl('gbPhoneVisionLast').value=bars.at(-1).day;
 gbPhoneVisionRefresh();
 const button=gbChatEl('gbPhoneVisionMatch'),out=gbChatEl('gbPhoneVisionMarket');
 assert.equal(button.disabled,false);
 // Ordinary screen-context refresh must not permit another pending match.
 let run=button.onclick();assert.equal(button.disabled,true);assert.equal(pending.length,1);
 if(process.argv.includes('busy')){
  gbPhoneVisionRefresh();assert.equal(button.disabled,true,'same-context refresh re-enabled a pending comparison');
  await button.onclick();assert.equal(pending.length,1);
  pending.shift().resolve(report('AAA'));await run;
  assert.equal(button.disabled,false);assert.match(out.textContent,/NSE:AAA · 20 daily candles match/);
  assert.match(out.textContent,/SMA 20: [0-9]+\.[0-9]{4}/);
  return;
 }
 if(process.argv.includes('aba')){
  member={exchange:'NSE',symbol:'BBB'};gbPhoneVisionRefresh();
  member={exchange:'NSE',symbol:'AAA'};gbPhoneVisionRefresh();
  pending.shift().resolve(report('AAA'));await run;
  assert.equal(out.textContent,'','A→B→A resurrected old response');
  return;
 }
 if(process.argv.includes('error')){
  pending.shift().reject(Error('selected history unavailable'));await run;
  assert.match(out.textContent,/selected history unavailable\. No indicators shown\./);
  member={exchange:'NSE',symbol:'BBB'};gbPhoneVisionRefresh();
  assert.equal(out.textContent,'','scope change kept an old refusal');
  return;
 }
 if(process.argv.includes('race')){
  // Both success and error in-flight are invalidated by any actual scope transition.
  member={exchange:'NSE',symbol:'BBB'};gbPhoneVisionRefresh();
  assert.equal(out.textContent,'','scope change retained an old pending message');
  member={exchange:'NSE',symbol:'AAA'};gbPhoneVisionRefresh();
  pending.shift().resolve(report('AAA'));await run;
  assert.equal(out.textContent,'','A→B→A resurrected old response');
  assert.equal(button.disabled,false);
  run=button.onclick();pending.shift().resolve(report('AAA'));await run;
  assert.match(out.textContent,/NSE:AAA · 20 daily candles match/);
  // Real verified result stays through a redundant refresh and clears on scope change.
  gbPhoneVisionRefresh();assert.match(out.textContent,/NSE:AAA · 20 daily candles match/);
  member={exchange:'NSE',symbol:'BBB'};gbPhoneVisionRefresh();assert.equal(out.textContent,'');
  run=button.onclick();pending.shift().reject(Error('selected history unavailable'));await run;
  assert.match(out.textContent,/selected history unavailable\. No indicators shown\./);
  member={exchange:'NSE',symbol:'AAA'};gbPhoneVisionRefresh();assert.equal(out.textContent,'');
  // Date changes and panel reset independently cancel.
  run=button.onclick();gbChatEl('gbPhoneVisionLast').value='2026-12-19';gbChatEl('gbPhoneVisionLast').oninput();
  pending.shift().resolve(report('AAA'));await run;assert.equal(out.textContent,'');
  run=button.onclick();gbResetPhoneVision();pending.shift().resolve(report('AAA'));await run;assert.equal(out.textContent,'');
  assert.equal(button.disabled,true);
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
"""


class PhoneVisionScopeTests(unittest.TestCase):
    def test_actual_instrument_lifecycle_notifies_open_popup(self):
        doc,_=quant_lab_preview_document()
        self.assertLess(doc.index("const quantBuilder=(()=>{"),doc.index("function clearQuantInstrument("))
        self.assertIn("refreshChartContext(){if(!gbChatPanel.hidden)gbChatContextLabel();}", _QUANT_BUILDER_HOST)
        clear = SCAN_BRIDGE_JS.split("function clearQuantInstrument(", 1)[1].split("function showQuantPage(", 1)[0]
        self.assertIn("quantInstrumentReport=null;quantBuilder.refreshChartContext();", clear)
        load = SCAN_BRIDGE_JS.split("async function loadQuantInstrument(", 1)[1].split("async function openQuantProviderIndexChart(", 1)[0]
        self.assertIn("quantInstrumentReport=data;quantBuilder.refreshChartContext();", load)

    @unittest.skipUnless(shutil.which("node"), "Node required for real Chart Vision handlers")
    def test_pending_match_remains_disabled_on_context_refresh(self):
        self.check("busy")

    @unittest.skipUnless(shutil.which("node"), "Node required for real Chart Vision handlers")
    def test_only_verified_acquisition_matches_can_display_exact_sma(self):
        self.check("acquisition")

    @unittest.skipUnless(shutil.which("node"), "Node required for real Chart Vision handlers")
    def test_scope_transition_clears_pending_and_completed_evidence(self):
        self.check("race")

    @unittest.skipUnless(shutil.which("node"), "Node required for real Chart Vision handlers")
    def test_return_to_old_scope_does_not_resurrect_stale_match(self):
        self.check("aba")

    @unittest.skipUnless(shutil.which("node"), "Node required for real Chart Vision handlers")
    def test_scope_transition_clears_old_refusal(self):
        self.check("error")

    def check(self, mode):
        checked = subprocess.run(
            ["node", "-", mode],
            input=FIXTURE + VISION_CORE_JS + JS + CHECKS,
            text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(checked.returncode, 0, checked.stderr)


if __name__ == "__main__":
    unittest.main()
