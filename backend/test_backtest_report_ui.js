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
const full={report:base,saved_run:{run_id:'one',strategy_id:'s',snapshot_hash:base.settings_sha256},
 stats:{all:{n:1,net:130,dd:0}},meta:{days:1,skipped:{}},trades:[{net:130}],equity:[130],yearly:[{net:130}]};
const exported=pack(full);
assert.equal(exported.saved_run.run_id,'one');
assert.deepEqual(JSON.parse(JSON.stringify(exported.complete_result)),full);
assert.match(exported.chart_archive,/raw full input archive not embedded/);
assert.equal(JSON.stringify(pack(JSON.parse(JSON.stringify(full)))),JSON.stringify(exported),'new session exact export');

const toTime=Date.UTC(2026,11,3,9,16)/1000;
const markers=vm.runInContext('historicalBasketMarkers',ctx);
const leg={entry_minute:toTime/60,exit_minute:toTime/60+2,exit_details:[
  {kind:'exit',minute:toTime/60+1,why:'T1'}, {kind:'mark',minute:toTime/60+2}]};
const actual=[...markers(leg,[{time:toTime},{time:toTime+60},{time:toTime+120}])];
assert.deepEqual(actual.map(m=>m.text),['Entry','T1','Mark (not exit)']);
assert.equal(markers(leg,[{time:toTime+600}]).length,0);
console.log('Backtest report download and exact leg chart markers PASS');
