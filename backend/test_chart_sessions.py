import unittest
import shutil
import subprocess
from collections import namedtuple
from unittest.mock import patch
from uuid import uuid4
from chart_sessions import ChartSessions

Key=namedtuple('Key','owner account provider')
I=('NSE','CASH','2885')
R='a'*64

class ChartProjectionTests(unittest.TestCase):
    def _desk_javascript(self,checks):
        from gb_backend.web.desk_chart_view import CHART_JS
        node=shutil.which('node')
        if not node:self.skipTest('Node is required for shared chart projection tests')
        done=subprocess.run([node],input=CHART_JS+'\n'+checks,text=True,capture_output=True,timeout=15)
        self.assertEqual(done.returncode,0,done.stderr)

    def test_guardian_reconnect_ui_distinguishes_uncertain_audit_without_retry(self):
        from gb_backend.web.desk.client import JS
        node=shutil.which('node')
        if not node:self.skipTest('Node is required for Guardian UI handler')
        handler=JS.split("$('chartGuardianReconnect').onclick=",1)[1].split("$('chartStressBundle').onclick=",1)[0]
        script="""
const a=require('node:assert/strict');
const fields={chartAccount:{value:'fixture'},chartGuardianReconnect:{},chartGuardianReconnectStatus:{textContent:''},workspace:{hidden:false}};
const $=id=>fields[id];let epoch=1,deskOwner=true,calls=0,read=0;
const clearChart=()=>{fields.chartGuardianReconnectStatus.textContent='';};
const readChart=()=>{read++;};
const api=async(path,body)=>{calls++;a.equal(path,'/api/workspace/charts/guardian-reconnect');a.deepEqual(body,{id:'fixture'});return {started:true,live_orders_enabled:false,execution_eligible:false,max_session_seconds:10,audit_state:'outcome_unavailable'};};
"""+"$('chartGuardianReconnect').onclick="+handler+"""
(async()=>{await fields.chartGuardianReconnect.onclick();a.equal(calls,1);a.equal(read,1);a.match(fields.chartGuardianReconnectStatus.textContent,/Audit outcome unavailable; do not repeat reconnect/);a.equal(fields.chartGuardianReconnect.disabled,false);})().catch(e=>{console.error(e);process.exit(1);});
"""
        done=subprocess.run([node],input=script,text=True,capture_output=True,timeout=15)
        self.assertEqual(done.returncode,0,done.stderr)

    def test_minute_projection_corrects_cache_without_claiming_unknown_calendar(self):
        self._desk_javascript(r"""
const assert=require('node:assert/strict');
const start=Date.parse('2025-09-08T09:15:00+05:30'),s=60000;
const make=(n,extra={})=>({t:start+n*s,o:100,h:102,l:99,c:101,v:'7',calendarKnown:true,sessionStart:start,sessionEnd:start+65*s,...extra});
const original=Array.from({length:65},(_,i)=>make(i));
const cache=prepareDeskTimeframes(null,new Map(),original,false);
for(const changed of [[],original.slice(0,19),[...original,make(65,{sessionStart:start+65*s,sessionEnd:start+70*s})],
 original.map((b,i)=>i<11?b:make(i,{sessionStart:start+11*s})),original.map((b,i)=>i===45?make(i,{c:100,v:'9007199254740993'}):b)]){
 const next=prepareDeskTimeframes(original,cache,changed,true);
 for(const [tf,bars] of next)assert.deepEqual(bars,aggregateDeskMinutes(changed,tf));
}
assert.equal(prepareDeskTimeframes(original,cache,original,true).get(3600),cache.get(3600));
assert.equal(aggregateDeskMinutes([make(0,{calendarKnown:false,sessionEnd:start+s})],60)[0].coverageComplete,false);
assert.equal(aggregateDeskMinutes([make(0,{sessionEnd:start+59999})],60)[0].calendarState,'outside_reviewed_grid');
assert.equal(deskVolume({toString(){throw Error('coercible non-number');}}),null);
const raw={start_ms:start,open:'101',high:104,low:99,close:100,volume:'9007199254740993'};
assert.equal(deskDecodeBars([raw],s)[0].v,'9007199254740993');
for(const bad of [null,[],{...raw,start_ms:'0x123'},{...raw,start_ms:true},{...raw,open:true,low:1},{...raw,open:'0x64'},{...raw,open:[]},{...raw,start_ms:-60000}]){
 assert.equal(deskDecodeBars([bad],s),null);
}
""")

    def test_replay_pins_evidence_and_ledger_markers_are_fail_closed(self):
        self._desk_javascript(r"""
const assert=require('node:assert/strict');
const t=Date.parse('2025-09-08T09:15:00+05:30');
const row={start_ms:t,open:100,high:105,low:99,close:101};
const stored={instrument:['INDEX','BN'],interval_seconds:60,stored_history:true,evidence_sha256:'a'.repeat(64),
 chart:{generation:'fixture',closed:[row,{...row,start_ms:t+60000}],current:null}};
const p=Object.create(DeskCandleChart.prototype);
Object.assign(p,{bars:[],markers:[],sma:[],stored:true,timeframeCache:new Map,offset:0,count:10,identity:'',
 render(){},updateControls(){},scheduleRender(){}});
p.update(stored);p.startReplay();
assert.equal(p.bars.length,1);
p.update(structuredClone(stored));
assert.equal(p.replayAt,0);
assert.equal(p.bars.length,1);
p.update({...stored,evidence_sha256:'b'.repeat(64)});
assert.equal(p.replayAt,null);
assert.equal(p.bars.length,2);
const checkpoint={...stored,stored_history:false,run_checkpoint:true,run_id:'fixture-run',data_account_id:'fixture-data',
 markers:[{time_ms:t,kind:'entry',source:'paper_model_ledger',premium:'40.5',contract_label:'TEST CE',quantity:25}]};
p.update({...checkpoint,execution_mode:'live',marker_source:'unavailable'});
assert.deepEqual(p.markers,[]);
p.update({...checkpoint,execution_mode:'paper',marker_source:'paper_model_ledger'});
assert.equal(p.markers.length,1);
p.update({...checkpoint,execution_mode:'paper',marker_source:'paper_model_ledger',markers:[null,{...checkpoint.markers[0],quantity:0}]});
assert.deepEqual(p.markers,[]);
p.disposed=true;
assert.doesNotThrow(()=>p.update(null));
""")

    def test_chart_style_drawing_uses_raw_evidence_and_restarts_across_gaps(self):
        self._desk_javascript(r"""
const a=require('node:assert/strict'),s=60000,t=Date.parse('2025-09-08T09:15:00+05:30');
const raw=Object.freeze([
 Object.freeze({t,o:100,h:110,l:95,c:108,sessionKey:'one'}),
 Object.freeze({t:t+s,o:108,h:115,l:99,c:101,sessionKey:'one'}),
 Object.freeze({t:t+s*3,o:111,h:115,l:105,c:113,sessionKey:'one'}),
 Object.freeze({t:t+s*4,o:120,h:121,l:115,c:116,sessionKey:'two'}),
]);
const before=JSON.stringify(raw),chart=Object.create(DeskCandleChart.prototype);
Object.assign(chart,{displayStyle:'heikin_ashi',displayCache:null,bars:raw,step:s,identity:'run-a'});
const ha=chart.drawingBars();
a.deepEqual(ha.map(x=>[x.o,x.h,x.l,x.c]),[[104,110,95,103.25],[103.625,115,99,105.75],[112,115,105,111],[118,121,115,118]]);
a.equal(chart.drawingBars(),ha);a.equal(JSON.stringify(raw),before);
chart.identity='run-b';
a.notEqual(chart.drawingBars(),ha);
const scopeB=chart.drawingBars();chart.step=5*s;
a.notEqual(chart.drawingBars(),scopeB);
a.equal(chart.drawingBars()[1].o,104.5);
chart.displayStyle='line';a.equal(chart.drawingBars(),raw);
chart.displayStyle='ohlc';a.equal(chart.drawingBars(),raw);
chart.displayStyle='heikin_ashi';chart.liveMotionSource={scope:'fixture'};
a.equal(chart.liveMotionKey(raw.at(-1)),null);
a.equal(deskAdjacent(raw[1],raw[2],s),false);
a.equal(deskAdjacent(raw[2],raw[3],s),false);
""")

    def test_indicator_catalogue_and_values_are_strictly_scoped_and_null_preserving(self):
        self._desk_javascript(r"""
const a=require('node:assert/strict'),stamp=1776000000000;
const r={id:'smc',pane:'price',group:'Structure',label:'Confirmed structure',
 params:{},requires:['reviewed_session_open'],series:['swing_high','bos']};
const settings={max_bars:1500,max_selections:12,indicators:[r]};
const spec=deskReadIndicatorCatalogue(settings).indicators.get('smc');
a.deepEqual(spec.series.map(l=>l.kind),['line','event']);
a.equal(deskReadIndicatorCatalogue({...settings,indicators:[r,r]}),null);
a.equal(deskReadIndicatorCatalogue({...settings,indicators:[{...r,params:{period:{type:'integer',default:2.1,min:1,max:5}}}]}),null);
const request={source:'strategy_run_chart',instrument:{run_id:'mine',exchange:'NSE',segment:'CASH',exchange_token:'42'},
    generation:1,timeframe_seconds:60,anchor_ms:stamp+60000,window:120};
const row={id:'smc',params:{},state:'observed',reason:null,series:{swing_high:[null,105],bos:[null,0]}};
const receipt={...request,state:'observed',execution_eligible:false,live_orders_enabled:false,
    studies:{timestamps_ms:[stamp,stamp+60000],indicators:[row]}};
const chosen=[{spec,params:{}}];
a.deepEqual(deskReadStudyReply(receipt,request,chosen).indicators.get('smc').series.bos,[null,0]);
for(const bad of [
 {...receipt,instrument:{...request.instrument,run_id:'other'}},
 {...receipt,generation:2},{...receipt,timeframe_seconds:300},{...receipt,live_orders_enabled:true},
 {...receipt,studies:{...receipt.studies,timestamps_ms:[stamp,stamp]}},
 {...receipt,studies:{...receipt.studies,timestamps_ms:[stamp,stamp+120000]}},
 {...receipt,studies:{...receipt.studies,indicators:[{...row,params:{period:14}}]}},
 {...receipt,studies:{...receipt.studies,indicators:[{...row,series:{...row.series,bos:[null,'0']}}]}},
 {...receipt,studies:{...receipt.studies,indicators:[{...row,state:'unavailable'}]}},
])a.equal(deskReadStudyReply(bad,request,chosen),null);
""")

class Engine:
    def __init__(self):self.workers={};self.stuck=False
    def start_groww(self,key,revision,instruments,factory,**kwargs):
        assert kwargs['callback_mode'] and kwargs['attempts'] in (1,3)
        self.last_attempts=kwargs['attempts']
        self.workers[key]={'revision':revision,'state':'receiving','worker_alive':True};return True
    def status(self,key,revision):
        row=self.workers.get(key)
        if row is not None:assert row['revision']==revision
        return row
    def candles(self,key,revision,segment,token,age):
        assert (segment,token,age)==('nse_cm','2885',2000)
        return {'current':{'close':'100'}} if self.workers[key]['state']=='receiving' else None
    def stop(self,key,revision,timeout=.1):
        assert self.workers[key]['revision']==revision
        self.workers[key]['state']='stopping'
        if self.stuck:return False
        del self.workers[key];return True
    def close(self):self.workers.clear();return True

class Tests(unittest.TestCase):
    def setUp(self):
        self.engine=Engine();self.service=ChartSessions(self.engine)
        self.a=Key(uuid4(),uuid4(),'groww');self.b=Key(uuid4(),self.a.account,'groww')
        self.addCleanup(self.service.close)
    def start(self,key=None,revision=R,instrument=I):
        return self.service.start(key or self.a,revision,instrument,60,lambda _:None)
    def test_guardian_reconnect_original_window_one_dead_failed_lease_only(self):
        from time import monotonic
        from unittest.mock import Mock
        def initial(_):return None
        deadline=monotonic()+30
        initial.recovery_deadline=deadline
        self.assertTrue(self.service.start(self.a,R,I,60,initial))
        old=self.service.recovery_lease(self.a,R)
        old_reader=self.service.stream_reader(self.a,R)
        factory=Mock()
        with self.assertRaisesRegex(ValueError,"chart_reconnect_unavailable"):
            self.service.reconnect_failed(self.a,R,old,factory)
        factory.assert_not_called()
        self.engine.workers[self.a].update(state="failed",worker_alive=False)
        with self.assertRaisesRegex(ValueError,"chart_reconnect_unavailable"):
            self.service.reconnect_failed(self.a,'b'*64,old,factory)
        def make_factory(original,remaining):
            self.assertEqual(original,deadline)
            self.assertTrue(5<=remaining<=30)
            def fresh(_):return None
            fresh.recovery_deadline=original
            return fresh
        result=self.service.reconnect_failed(self.a,R,old,make_factory)
        self.assertTrue(result['started']);self.assertFalse(result['live_orders_enabled'])
        self.assertEqual(self.engine.last_attempts,1)
        self.assertLessEqual(result['max_session_seconds'],30)
        self.assertIsNone(old_reader()['chart'])
        self.assertIsNotNone(self.service.stream_reader(self.a,R)()['chart'])
        self.engine.workers[self.a].update(state="failed",worker_alive=False)
        with self.assertRaisesRegex(ValueError,"chart_reconnect_unavailable"):
            self.service.recovery_lease(self.a,R)
        with self.assertRaisesRegex(ValueError,"chart_reconnect_unavailable"):
            self.service.reconnect_failed(self.a,R,old,factory)
        factory.assert_not_called()

    def test_guardian_reconnect_no_revoked_naturally_stopped_or_extended_lease(self):
        from time import monotonic
        from unittest.mock import Mock
        def initial(_):return None
        initial.recovery_deadline=monotonic()+30
        self.service.start(self.a,R,I,60,initial)
        old=self.service.recovery_lease(self.a,R)
        make=Mock()
        self.engine.workers[self.a].update(state="stopped",worker_alive=False)
        with self.assertRaisesRegex(ValueError,"chart_reconnect_unavailable"):
            self.service.reconnect_failed(self.a,R,old,make)
        make.assert_not_called()
        self.engine.workers[self.a].update(state="failed",worker_alive=False)
        def extends(deadline,remaining):
            def bad(_):return None
            bad.recovery_deadline=deadline+10
            return bad
        with self.assertRaisesRegex(ValueError,"chart_reconnect_unavailable"):
            self.service.reconnect_failed(self.a,R,old,extends)
        self.engine.stuck=True
        self.service.invalidate(owner=self.a.owner)
        with self.assertRaisesRegex(ValueError,"chart_reconnect_unavailable"):
            self.service.reconnect_failed(self.a,R,old,make)
        make.assert_not_called()

    def test_scope_revision_and_duplicate(self):
        self.assertTrue(self.start());self.assertFalse(self.start())
        self.assertEqual(self.engine.last_attempts,3)
        self.assertEqual(self.service.snapshot(self.a,R)['chart']['current']['close'],'100')
        self.assertIsNone(self.service.snapshot(self.a,'b'*64)['chart'])
        self.assertIsNone(self.service.snapshot(self.b,R)['chart'])
        with self.assertRaisesRegex(ValueError,'stop_previous'):self.start(instrument=('NSE','CASH','1'))
    def test_stop_and_restart(self):
        self.start();self.assertTrue(self.service.stop(self.a))
        self.assertIsNone(self.service.snapshot(self.a,R)['chart']);self.assertTrue(self.start())
    def test_invalidate_exact_owner(self):
        self.start();self.start(self.b);self.service.invalidate(owner=self.a.owner)
        self.assertIsNone(self.service.snapshot(self.a,R)['chart'])
        self.assertIsNotNone(self.service.snapshot(self.b,R)['chart'])
    def test_stuck_cannot_replace(self):
        self.start();self.engine.stuck=True;self.assertFalse(self.service.stop(self.a))
        self.assertIsNone(self.service.snapshot(self.a,R)['chart'])
        with self.assertRaises(ValueError):self.start(revision='b'*64)
    def test_minimum_chart_interval(self):
        for interval in (1,5,15,59,True,60.0,'60'):
            with self.assertRaisesRegex(ValueError,'invalid_interval'):
                self.service.start(self.a,R,I,interval,lambda _:None)
        for interval in (60,300,900,3600):
            self.assertTrue(self.service.start(self.a,R,I,interval,lambda _:None))
            self.assertEqual(self.service.snapshot(self.a,R)['interval_seconds'],interval)
            self.assertTrue(self.service.stop(self.a))
    def test_stream_reader_exact_session_and_owner(self):
        self.start()
        reader=self.service.stream_reader(self.a,R)
        self.assertIsNotNone(reader()['chart'])
        self.assertIsNone(self.service.stream_reader(self.b,R)()['chart'])
        self.assertIsNone(self.service.stream_reader(self.a,'b'*64)()['chart'])
        self.assertTrue(self.service.stop(self.a))
        self.start()
        self.assertIsNone(reader()['chart'])
        self.assertIsNotNone(self.service.stream_reader(self.a,R)()['chart'])
        self.service.invalidate(owner=self.a.owner)
        self.assertIsNone(reader()['chart'])

    def test_stream_reader_excludes_strategy_run(self):
        self.service.start(self.a,R,I,60,lambda _:None,mode='strategy_run_observation')
        self.assertIsNone(self.service.stream_reader(self.a,R)()['chart'])

    def test_revocation_fences_old_and_new_readers_even_when_worker_stuck(self):
        self.start()
        old=self.service.stream_reader(self.a,R)
        self.engine.stuck=True
        self.service.invalidate(owner=self.a.owner)
        # Simulate a worker publishing late, after revocation.
        self.engine.workers[self.a]['state']='receiving'
        self.assertEqual(old()['state'],'inactive')
        self.assertIsNone(self.service.stream_reader(self.a,R)()['chart'])
        self.assertIsNone(self.service.snapshot(self.a,R)['chart'])
        with self.assertRaisesRegex(ValueError,'chart_worker_stopping'):self.start()
        self.engine.stuck=False
        self.assertTrue(self.service.stop(self.a))
        self.assertTrue(self.start())
        self.assertIsNone(old()['chart'])
        self.assertIsNotNone(self.service.stream_reader(self.a,R)()['chart'])

    def test_dead_worker_slot_not_reused_until_stop_confirmed(self):
        self.start()
        self.engine.workers[self.a]['worker_alive']=False
        self.engine.stuck=True
        self.assertIsNone(self.service.snapshot(self.a,R)['chart'])
        with self.assertRaisesRegex(ValueError,'chart_worker_stopping'):self.start()
        self.assertEqual(len(self.service.sessions),1)
        self.engine.stuck=False
        self.assertTrue(self.start())
        self.assertIsNotNone(self.service.snapshot(self.a,R)['chart'])

    def test_failed_service_close_revokes_all_readers(self):
        self.start()
        reader=self.service.stream_reader(self.a,R)
        close=self.engine.close
        self.engine.close=lambda:False
        try:
            self.assertFalse(self.service.close())
            self.assertEqual(reader()['state'],'inactive')
            self.assertIsNone(self.service.snapshot(self.a,R)['chart'])
            self.assertIsNone(self.service.stream_reader(self.a,R)()['chart'])
            with self.assertRaisesRegex(ValueError,'chart_service_closed'):self.start()
        finally:self.engine.close=close

    def test_stuck_revocation_fences_only_exact_account_without_resubscribing(self):
        other_account=self.a._replace(account=uuid4())
        other_owner=self.b  # Shares the account ID, not the owner.
        with patch.object(self.engine,'start_groww',wraps=self.engine.start_groww) as subscribe, \
                patch.object(self.engine,'candles',wraps=self.engine.candles) as read_candles:
            self.assertTrue(self.start())
            self.assertTrue(self.start(other_account))
            self.assertTrue(self.start(other_owner))
            self.assertFalse(self.start())
            readers=[self.service.stream_reader(key,R) for key in (self.a,other_account,other_owner)]
            self.engine.stuck=True
            self.service.invalidate(owner=self.a.owner,account=self.a.account)
            # The worker can physically still have a cached chart after an
            # unsuccessful stop. Only its exact revoked lease is fenced.
            self.engine.workers[self.a]['state']='receiving'
            self.assertEqual(readers[0](),dict(state='inactive',chart=None,execution_eligible=False))
            self.assertIsNone(self.service.stream_reader(self.a,R)()['chart'])
            read_candles.assert_not_called()
            for reader in readers[1:]:
                for _ in range(3):
                    result=reader()
                    self.assertEqual(result['instrument'],list(I))
                    self.assertEqual(result['chart']['current']['close'],'100')
                    self.assertFalse(result['execution_eligible'])
            self.assertEqual(subscribe.call_count,3)
            self.assertEqual({call.args[0] for call in read_candles.call_args_list},{other_account,other_owner})

    def test_closed(self):
        self.service.close()
        with self.assertRaises(ValueError):self.start()

if __name__=='__main__':unittest.main()
