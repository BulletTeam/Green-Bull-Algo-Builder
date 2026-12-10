// Run the actual existing payoff functions, not a duplicate calculation.
'use strict';
const fs=require('node:fs'), path=require('node:path'), vm=require('node:vm'), assert=require('node:assert/strict');
const source=fs.readFileSync(path.join(__dirname,'../builder/ui/js/50_sell_lab.js'),'utf8');
const c=vm.createContext({});
vm.runInContext(source,c);
const calc=vm.runInContext('payoffCalc',c);
const ex='2026-12-10', later='2026-12-17';
const leg=(act,opt,strike,premium,qty=10,expiry=ex,days=7)=>({act,opt,strike,premium,qty,ex:expiry,T_days:days,iv:20});
const run=(legs)=>calc({spot:100,expiry:ex,T_days:7,rf:.06,atm_iv:20,legs},{spot:0,iv:0,day:0});
const near=(actual,expected)=>assert.ok(Math.abs(actual-expected)<1e-7,actual+' != '+expected);
let r=run([leg('BUY','PE',100,5)]);
near(r.mx,950); near(r.mn,-50); assert.equal(r.unlimProfit,false); assert.equal(r.unlimLoss,false); near(r.be[0],95);
r=run([leg('SELL','PE',100,5)]);
near(r.mx,50); near(r.mn,-950); assert.equal(r.unlimLoss,false);
r=run([leg('SELL','CE',100,5)]);
assert.equal(r.unlimLoss,true); near(r.be[0],105);
r=run([leg('BUY','CE',100,5)]);
assert.equal(r.unlimProfit,true); near(r.mn,-50);
r=run([leg('SELL','CE',100,5),leg('SELL','PE',100,5)]);
near(r.mx,100); near(r.be[0],90); near(r.be[1],110); assert.equal(r.unlimLoss,true);
r=run([leg('SELL','CE',100,5),leg('BUY','CE',110,2)]);
near(r.mx,30); near(r.mn,-70); near(r.be[0],103); assert.equal(r.unlimLoss,false);
r=run([leg('BUY','CE',100,50)]);
near(r.be[0],150); // breakeven outside old +/-18% viewport
r=run([leg('BUY','CE',100,5,10,later,14)]);
assert.equal(r.mixed,true); assert.equal(r.mx,null); assert.equal(r.mn,null); assert.equal(r.pop,null);
let at=r.xs.reduce((best,x,i)=>Math.abs(x-100)<Math.abs(r.xs[best]-100)?i:best,0);
assert.ok(r.ex[at]>-50,'later leg must retain time value');
console.log('Payoff math regression PASS');

vm.runInContext(fs.readFileSync(path.join(__dirname,'../builder/ui/js/34_tradechart.js'),'utf8'),c);
const entry = vm.runInContext('recordedEntryPayoff',c);
const trade = {date:'2026-12-03',in:'09:30',spot:100,expiry:ex,side:'BUY CE 100',
  qty:10,lots:1,entry:4,option_type:'CE',option_strike:100};
let snapshot=entry(trade);
assert.equal(snapshot.legs[0].premium,4);
assert.equal(snapshot.legs[0].qty,10);
near(calc(snapshot,{spot:0,iv:0,day:0}).mn,-40);
assert.equal(entry({...trade,option_strike:undefined}),null);
const recorded={act:'SELL',opt:'PE',strike:95,expiry:ex,in:trade.in,qty:5,entry:2};
snapshot=entry({...trade,basket:true,legs:[recorded,{...recorded,expiry:later},{...recorded,in:'11:00'}]});
assert.equal(snapshot.legs.length,2);
assert.equal(snapshot.expiry,ex);
assert.equal(calc(snapshot,{spot:0,iv:0,day:0}).mixed,true);
assert.equal(entry({...trade,basket:true,legs:[{...recorded,qty:null}]}),null);
console.log('Recorded trade entry payoff PASS');


const model={spot:100,expiry:ex,T_days:7,rf:.06,atm_iv:100,legs:[leg('BUY','CE',100,50)]};
r=calc(model,{spot:0,iv:0,day:0});
const cdf=vm.runInContext('jN',c),sigma=Math.sqrt(7/365);
near(r.pop,100*(1-cdf((Math.log(1.5)+sigma*sigma/2)/sigma)));
assert.ok(r.xs[r.xs.length-1]>150,'chart includes tail breakeven');
const noIV={...model,atm_iv:null,legs:[{...model.legs[0],iv:null}]};
r=calc(noIV,{spot:0,iv:0,day:0});
assert.equal(r.pop,null);assert.equal(r.now,null);assert.equal(r.nd,null);
assert.ok(r.t0.every(v=>v===null));assert.ok(r.ex.every(Number.isFinite));
r=calc(noIV,{spot:0,iv:0,day:7});
near(r.now,-500);assert.equal(r.nd,null);
r=calc({...model,T_days:0,legs:[{...model.legs[0],T_days:0}]},{spot:0,iv:0,day:0});
assert.equal(r.pop,0);assert.equal(r.nd,null);
r=run([leg('BUY','CE',100,5),leg('SELL','CE',100,5)]);
assert.equal(r.pop,0);assert.equal(r.flat.length,2);
assert.throws(()=>run([{...leg('BUY','CE',100,5),qty:-1}]),/Invalid payoff leg/);
console.log('Exact payoff distribution, unavailable IV, expiry and invalid input PASS');

const archiveSource=fs.readFileSync(path.join(__dirname,'gb_backend/web/desk/derivative_archive_view.py'),'utf8');
const start=archiveSource.indexOf('function derivativeOiTimeflow('),end=archiveSource.indexOf('function derivativeOiPlot(',start);
assert.ok(start>=0&&end>start,'archived OI must publish scoped timeflow');
const arc=vm.createContext({});
vm.runInContext(archiveSource.slice(start,end),arc);
const flow=vm.runInContext('derivativeOiTimeflow',arc);
const bar=(ts,oi,attrs={})=>({ts,oi,trade_day:'2026-12-05',...attrs});
const observations=[bar(60,'9007199254740993'),bar(120,'9007199254740994'),bar(240,'1'),bar(300,'0',{oi_zero_ambiguous:true}),bar(360,'5')];
const points=flow({identity:{interval_minutes:1},items:observations});
assert.equal(points[1].delta,'1');
assert.equal(points[2].status,'gap_or_revision');
assert.equal(points[3].oi,null);
assert.equal(points[4].status,'prior_oi_missing');
assert.equal(points[4].delta,null);
r=run([leg('BUY','CE',100,5),leg('SELL','PE',95,2,15)]);
near(r.now,calc({spot:100,expiry:ex,T_days:7,rf:.06,atm_iv:20,legs:[leg('BUY','CE',100,5)]},{spot:0,iv:0,day:0}).now+
    calc({spot:100,expiry:ex,T_days:7,rf:.06,atm_iv:20,legs:[leg('SELL','PE',95,2,15)]},{spot:0,iv:0,day:0}).now);
console.log('Scoped archive OI and signed mixed-side CE/PE model PASS');
