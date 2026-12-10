'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

async function testAdvisor() {
  const calls = [];
  const sandbox = vm.createContext({api: async (...args) => calls.push(args), S: {cases: [{on: true}]},
    AIOPT: {case: 0}, META: {id: 'snapshot-1'}});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../builder/ui/js/61_ai_v4.js'),'utf8'), sandbox);
  const read = (code) => vm.runInContext(code, sandbox);
  assert.equal(read('gbAdvisorContext()'), null);
  read(`Object.assign(AIV4, {signature: advisorSignature(), dataset: META, res: {quant:{dsr:{dsr:0.7}},
    promotion_gate:{status:'SANDBOX',checks:[{rule:'Coverage',ok:false,value:2},{rule:'Pass',ok:true,value:3}]},
    private_value:'never export'}})`);
  assert.deepEqual(JSON.parse(read('JSON.stringify(gbAdvisorContext())')),
    {status:'SANDBOX',dsr:0.7,failed:[{rule:'Coverage',value:2}]});
  read('META={id:"snapshot-2"}');
  assert.equal(read('gbAdvisorContext()'), null);
  await read(`gbAIChatRequest('  Explain  ', {active_tab:'build'}, {allowPublicModel:'true'})`);
  await read(`gbAIChatRequest('  Explain  ', {active_tab:'build'}, {allowPublicModel:true})`);
  await assert.rejects(read("gbAIChatRequest('   ')"));
  assert.deepEqual(JSON.parse(JSON.stringify(calls)), [
    ['/api/ai/chat',{message:'Explain',ui_context:{active_tab:'build'},allow_llm:false,remember:false}],
    ['/api/ai/chat',{message:'Explain',ui_context:{active_tab:'build'},allow_llm:true,remember:false}]
  ]);
}

if (require.main === module) testAdvisor().then(() => console.log('GB AI controls PASS'))
  .catch(e => { console.error(e); process.exitCode = 1; });

function testScreenChart() {
  const supplied=[];
  const sandbox=vm.createContext({gbAIChatRequest:async(...args)=>{supplied.push(args);return {};},
    CUR_TAB:'build',document:{querySelectorAll:()=>[]},Uint8ClampedArray});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../builder/ui/js/64_screenai.js'),'utf8'),sandbox);
  const cases=Array.from({length:22},(_,i)=>{
    const highY=18+((i*7)%8)+Math.floor(i/2)*2,lowY=highY+17;
    return {x:14+i*12,highY,lowY,openY:highY+(i%2?5:13),closeY:highY+(i%2?13:5),direction:i%2?'down':'up'};
  });
  const w=280,h=123, pixels=new Uint8ClampedArray(w*h*4);
  const dot=(x,y,c)=>{pixels.set(c,(y*w+x)*4);};
  for(const p of cases){
    const color=p.direction==='up'?[28,210,70,255]:[220,33,37,255];
    for(let y=p.highY;y<=p.lowY;y++){
      const body=y>=Math.min(p.openY,p.closeY)&&y<=Math.max(p.openY,p.closeY);
      for(let x=p.x-(body?2:0);x<=p.x+(body?2:0);x++)dot(x,y,color);
    }
  }
  const found=sandbox.gbScreenVisionGeometry(w,h,pixels);
  assert.equal(found.state,'image_structure_only');
  assert.equal(found.candles.length,22);
  assert.equal(found.indicators,null);
  assert.equal(found.executionEligible,false);
  const d=Date.UTC(2026,5,1)/1000, last='2026-06-22';
  const rows=cases.map((p,i)=>({t:d+86400*i,o:220-p.openY,h:220-p.highY,l:220-p.lowY,c:220-p.closeY}));
  const report={sym:'FIXTURE',source:'yahoo_local',demo:false,asof:last,candles:rows};
  const match=sandbox.gbScreenChartMatch(found.candles,report,'FIXTURE',last);
  assert.equal(match.sma20,rows.slice(-20).reduce((v,r)=>v+r.c,0)/20);
  assert.throws(()=>sandbox.gbScreenChartMatch(found.candles,{...report,demo:true},'FIXTURE',last));
  assert.throws(()=>sandbox.gbScreenChartMatch(found.candles,report,'OTHER',last));
  assert.throws(()=>sandbox.gbScreenChartMatch(found.candles,report,'FIXTURE','2026-06-21'));
  for(let x=4;x<w-4;x++)dot(x,100,[230,20,10,255]);
  assert.equal(sandbox.gbScreenVisionGeometry(w,h,pixels).state,'unreadable');
  return sandbox.omniAsk('Explain',true).then(()=>{
    assert.equal(supplied.length,1);
    assert.equal(supplied[0][2].allowPublicModel,true);
  });
}
if(require.main===module) testScreenChart().then(()=>console.log('Chart Vision controls PASS'))
  .catch(e=>{console.error(e);process.exitCode=1;});
