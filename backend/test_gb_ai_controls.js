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
