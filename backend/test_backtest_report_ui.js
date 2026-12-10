'use strict';
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),assert=require('node:assert/strict');
const ctx=vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../builder/ui/js/30_results.js'),'utf8'),ctx);
const pack=vm.runInContext('backtestReportDocument',ctx);
assert.equal(pack({trades:[]}),null);
const base={schema_version:1,settings_sha256:'a'.repeat(64),archive:{dataset_sha256:'b'.repeat(64)}};
const payload=pack({report:base,stats:{all:{n:0}},an:{pnl_evidence:{status:'no_closed_trades'}},trades:[]});
assert.equal(payload.receipt,base);
assert.equal(payload.stats.all.n,0);
const toTime=Date.UTC(2026,11,3,9,16)/1000;
const markers=vm.runInContext('historicalBasketMarkers',ctx);
const leg={entry_minute:toTime/60,exit_minute:toTime/60+2,exit_details:[
  {kind:'exit',minute:toTime/60+1,why:'T1'}, {kind:'mark',minute:toTime/60+2}]};
const actual=[...markers(leg,[{time:toTime},{time:toTime+60},{time:toTime+120}])];
assert.deepEqual(actual.map(m=>m.text),['Entry','T1','Mark (not exit)']);
assert.equal(markers(leg,[{time:toTime+600}]).length,0);
console.log('Backtest report download and exact leg chart markers PASS');
