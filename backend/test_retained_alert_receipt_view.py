"""Node-executed read-only retained alert receipt comparison contracts."""
from pathlib import Path
import ast, shutil, subprocess
import unittest

class RetainedAlertReceiptViewTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"),"Node required for retained evidence view")
    def test_exact_receipt_projection_and_stale_comparison(self):
        path=Path(__file__).parent/"gb_backend/web/desk/configured_alerts.py"
        script=next(ast.literal_eval(x.value) for x in ast.parse(path.read_text()).body if isinstance(x,ast.Assign)
                    and any(getattr(t,"id",None)=="JS" for t in x.targets))
        syntax=subprocess.run(["node","--check","-"],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(syntax.returncode,0,syntax.stderr)
        helper=script.split("const quantConfiguredAlerts=(()=>{",1)[0]
        scenario=r"""
const assert=require('node:assert/strict');
const id=n=>'00000000-0000-0000-0000-'+String(n).padStart(12,'0');
const hash=c=>c.repeat(64),D='2024-07-09',cal=(day=D,status='open')=>({segment:'NSE_EQ',trade_day:day,status,
 spans:status==='open'?[[555,930]]:[],evidence_digest:hash('a'),batch_digest:hash('b')});
const filter={left:{field:'close',offset:0},op:'gt',right:{number:'100'}};
const rule={scan_id:id(1),digest:hash('d'),criteria:{exchange:'NSE',symbols:['ABC'],timeframe:'daily',filters:filter}};
const condition={left:'120',right:'100',op:'gt',matched:true,left_operand:filter.left,right_operand:filter.right};
const item={instrument_id:id(2),symbol:'ABC',exchange:'NSE',day:D,fetched_at:D+'T16:00:00+05:30',state:'match',observation_sha256:hash('c'),conditions:[condition]};
const base={scan_id:rule.scan_id,scan_digest:rule.digest,criteria_sha256:hash('e'),receipt_sha256:hash('f'),source:'stored_yahoo_daily',
 checked_at:'2024-07-10T08:00:00+00:00',calendar:cal(),observed_day:D,items:[item],state:'match',live:false,execution_eligible:false};
const view=(r,receipt,pos=false)=>gbRetainedAlertReceipt(r,receipt,pos);
const good=view(rule,base,true);assert.equal(good.kind,'accepted');assert.equal(good.state,'match');
assert.ok(good.rows[0].includes('Observed 120 gt 100'));
for(const mutate of [x=>x.scan_id=id(9),x=>x.scan_digest=hash('1'),x=>x.source='sampled',x=>x.live=true,
 x=>x.checked_at='2024-07-10',x=>x.items[0].symbol='FOREIGN',x=>x.items[0].conditions[0].right_operand={number:'999'},
 x=>x.items[0].fetched_at=D+'T15:20:00+05:30',x=>x.calendar.trade_day='2024-07-08',x=>x.items.push(x.items[0])]){
 const copy=structuredClone(base);mutate(copy);assert.equal(view(rule,copy,true).kind,'invalid');
}
const no=structuredClone(base);no.state=no.items[0].state='no_match';no.items[0].conditions[0].matched=false;no.items[0].conditions[0].left='80';no.receipt_sha256=hash('1');
assert.equal(view(rule,no,true).kind,'invalid');
assert.match(gbRetainedAlertComparison(view(rule,no),good),/did not match.*retained separately/);
const unavailable={...base,state:'unavailable',reason:'verified_history_missing',items:[],observed_day:null,calendar:null,receipt_sha256:hash('2')};
assert.match(gbRetainedAlertComparison(view(rule,unavailable),good),/historical evidence, not a current match/);
assert.match(gbRetainedAlertComparison(view(rule,null),good),/No current evaluation/);
assert.match(gbRetainedAlertComparison(good,good),/same receipt/);
assert.match(gbRetainedAlertComparison(view(rule,{...base,receipt_sha256:hash('3')}),good),/not replaced/);
assert.match(gbRetainedAlertComparison(view(rule,{...base,scan_id:id(9)}),good),/not comparable/);
const weekRule={...rule,criteria:{...rule.criteria,timeframe:'weekly'}};
const first='2024-07-08',end='2024-07-15',rd=['2024-07-08','2024-07-09','2024-07-10','2024-07-11','2024-07-12','2024-07-13','2024-07-14'].map((d,i)=>cal(d,i<5?'open':'closed'));
const week={...base,timeframe:'weekly',week_start:first,week_end_exclusive:end,dedup_day:first,observed_day:'2024-07-12',checked_at:'2024-07-15T08:00:00+00:00',
 calendar:{week_start:first,week_end_exclusive:end,reviewed_days:rd,expected_sessions:5,calendar_evidence_sha256:hash('4')},
 verified_periods:3,history_first:'2024-06-24',observation_evidence_sha256:hash('5'),input_sha256:hash('6'),
 items:[{...item,day:'2024-07-12',fetched_at:'2024-07-12T16:00:00+05:30'}]};
assert.equal(view(weekRule,week).kind,'accepted');assert.ok(view(weekRule,week).lines.some(x=>x.includes('3 contiguous qualified week')));
const badWeek=structuredClone(week);badWeek.calendar.reviewed_days[4].trade_day='2024-07-11';assert.equal(view(weekRule,badWeek).kind,'invalid');
const minRule={...rule,criteria:{...rule.criteria,timeframe:'intraday',filters:{...filter,op:'cross_above'}}};
const minute=D+'T09:16:00+05:30',min={...base,timeframe:'intraday',source:'stored_upstox_equity_provider_final',trade_day:D,dedup_day:D,
 interval_seconds:60,observed_minute:minute,checked_at:D+'T09:17:05+05:30',expected_minutes:2,observed_minutes:2,span_minutes:2,input_sha256:hash('7'),
 items:[{...item,minute_start:minute,fetched_at:D+'T09:17:02+05:30',source_digest:hash('8'),identity_digest:hash('9'),mapping_digest:hash('a'),
 conditions:[{...condition,op:'cross_above',previous_left:'90',previous_right:'100'}]}]};
assert.equal(view(minRule,min).kind,'accepted');assert.ok(view(minRule,min).rows[0].includes('Previous 90 vs 100'));
for(const mutate of [x=>x.expected_minutes=x.observed_minutes=1,x=>x.span_minutes=1,x=>x.items[0].fetched_at=D+'T09:16:05+05:30',x=>x.items[0].mapping_digest='missing',x=>x.items[0].conditions[0].previous_left=null]){
 const copy=structuredClone(min);mutate(copy);assert.equal(view(minRule,copy).kind,'invalid');
}
const pins={run_id:id(3),strategy_id:id(4),saved_strategy_revision:hash('b'),engine_settings_sha256:hash('c'),dataset_sha256:hash('d')};
const pr={...rule,criteria:{...pins,timeframe:'paper_run',operator:'gte',threshold:'20.00'}};
const paper={...base,...pins,timeframe:'paper_run',source:'persisted_paper_model_ledger',synthetic_only:true,live_orders_enabled:false,model_day:D,dedup_day:D,
 observed_minute:minute,model_minute:(Date.parse(minute)+19800000)/60000,updated_at:D+'T09:30:00+05:30',version:8,committed_orders:4,
 checkpoint_receipt_sha256:hash('a'),ledger_sha256:hash('b'),closed_trade_pnl:'-40.00',open_trade_mtm:'60.00',
 items:[{state:'match',model_total_pnl:'20.00',condition:{field:'model_total_pnl',operator:'gte',threshold:'20.00',matched:true}}]};
const pv=view(pr,paper,true);assert.equal(pv.kind,'accepted');assert.ok(pv.rows[0].includes('Model total P&L ₹20.00'));assert.ok(pv.lines.some(x=>x.includes('not actual execution')));
for(const mutate of [x=>x.synthetic_only=false,x=>x.run_id=id(8),x=>x.items[0].model_total_pnl='21.00',x=>x.model_minute++,x=>x.engine_settings_sha256=hash('0')]){
 const copy=structuredClone(paper);mutate(copy);assert.equal(view(pr,copy).kind,'invalid');
}
console.log('Retained alert receipt comparison PASS');
"""
        completed=subprocess.run(["node","-"],input=helper+scenario,text=True,capture_output=True,timeout=15)
        self.assertEqual(completed.returncode,0,completed.stderr)
