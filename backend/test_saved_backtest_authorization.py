"""Server-side saved backtest authorization and post-compute revision recheck."""
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4
import shutil
import subprocess
import unittest
from desk_auth import Denied
from gb_backend.workspace.trading import TradingMixin
from gb_backend.strategy import revision_review
from gb_backend.database import builder_history, private_upstox_backtest


class SavedBacktestAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.owner=uuid4()
        self.sid=str(uuid4())
        self.digest="a"*64
        self.identity=dict(strategy_id=self.sid,snapshot_hash=self.digest)
        self.coverage=dict(state="verified",coverage_token="b"*64,max_days=3,
                           through_date="2026-11-27",covered_dates=["2026-11-27","2026-11-26","2026-11-25"])
        self.body=dict(self.identity,days=2,coverage_token=self.coverage["coverage_token"])
        self.archive_proof=patch.object(builder_history,"saved_backtest_availability",return_value=self.coverage)
        self.prove=self.archive_proof.start()
        self.addCleanup(self.archive_proof.stop)
        self.saved=dict(strategy_id=self.sid,snapshot_hash=self.digest,instrument="N50",
                        settings=dict(general={},ind={},cases=[{}]))
        self.conn=object()
        self.reader=object()
        self.events=[]
        outer=self
        class Host(TradingMixin):
            market_reader=outer.reader
            @contextmanager
            def workspace(self,token):
                if token!="owner-token":raise Denied("authentication_required")
                outer.events.append("scope")
                yield outer.conn,outer.owner
        self.host=Host()
        route=patch.object(private_upstox_backtest,"route",return_value=None)
        self.route=route.start()
        self.addCleanup(route.stop)

    def test_legacy_snapshot_stays_readable_without_false_canonical_witness(self):
        from gb_backend.strategy import pg_backtest_reports
        import hashlib
        raw=dict(general={"slip":1.0},ind={},cases=[])
        row=dict(report={"result":{"stats":{"all":{"net":130}}}},input_snapshot=raw,
                 revision_hash="0"*64,storage_format="legacy_v1",attempt_id=None)
        reopened=pg_backtest_reports._response(row,self.sid)
        self.assertEqual(reopened["input_snapshot"],raw)
        self.assertIsNone(reopened["input_snapshot_canonical_json"])
        self.assertEqual(reopened["result"]["stats"]["all"]["net"],130)
        row["revision_hash"]=hashlib.sha256(pg_backtest_reports.canonical(raw).encode()).hexdigest()
        verified=pg_backtest_reports._response(row,self.sid)
        self.assertEqual(verified["input_snapshot_canonical_json"],pg_backtest_reports.canonical(raw))

    def test_exact_revision_is_rechecked_before_release(self):
        result=dict(backtest_performed=True,execution_eligible=False,live_orders_enabled=False,result={},_completed_charts={})
        with patch.object(revision_review,"owned_revision",return_value=self.saved) as select, \
             patch.object(builder_history,"run_saved_backtest",return_value=result) as run, \
             patch("gb_backend.strategy.pg_backtest_reports.retain",return_value={"persisted":True}) as save:
            self.assertEqual(self.host.backtest_saved_strategy("owner-token",self.body),{"persisted":True})
            self.assertEqual(save.call_args.args[:2],(self.conn,self.owner))
            self.assertEqual(save.call_args.args[4],self.saved)
        self.assertEqual(select.call_count,2)
        for call in select.call_args_list:
            self.assertEqual(call.args,(self.conn,self.owner,self.sid,self.digest))
        run.assert_called_once_with(self.reader,self.saved,dict(
            first="2026-11-26",last="2026-11-27",instrument="N50"),capture_report=True)
        self.prove.assert_called_once_with(self.reader,self.saved,full_window_request=(2,self.body["coverage_token"]))

    def test_existing_archive_remains_an_explicit_separate_choice(self):
        self.route.return_value=(uuid4(),7)
        with patch.object(revision_review,"owned_revision",return_value=self.saved):
            r=self.host.backtest_saved_strategy("owner-token",dict(self.identity,archive_source="existing_archive"),coverage_only=True)
        self.assertEqual(r["archive_source"],"existing_archive")
        self.prove.assert_called_once_with(self.reader,self.saved)

    def test_explicit_central_archive_ignores_unrelated_private_route_changes(self):
        # Existing archive does not consume the selected private account.
        # Before the fix the first coverage check falsely failed when the
        # account changed between owner-scoped transactions.
        self.route.side_effect=[(uuid4(),7),(uuid4(),8)]
        with patch.object(revision_review,"owned_revision",return_value=self.saved) as select, \
             patch.object(builder_history,"run_saved_backtest",return_value={"backtest_performed":False}) as run:
            coverage=self.host.backtest_saved_strategy("owner-token",dict(self.identity,archive_source="existing_archive"),coverage_only=True)
            result=self.host.backtest_saved_strategy("owner-token",dict(self.body,archive_source="existing_archive"))
            self.assertEqual(coverage["archive_source"],"existing_archive")
            self.assertEqual(result,{"archive_source":"existing_archive","backtest_performed":False})
            self.assertEqual(select.call_count,4)
            for call in select.call_args_list:
                self.assertEqual(call.args,(self.conn,self.owner,self.sid,self.digest))
        self.assertEqual(self.prove.call_count,2)
        for proof in self.prove.call_args_list:
            self.assertEqual(proof.args,(self.reader,self.saved))
        self.assertEqual(self.prove.call_args_list[0].kwargs,{})
        self.assertEqual(self.prove.call_args_list[1].kwargs,{"full_window_request":(2,self.body["coverage_token"])})
        run.assert_called_once_with(self.reader,self.saved,dict(
            first="2026-11-26",last="2026-11-27",instrument="N50"),capture_report=True)
        self.route.assert_not_called()

    def test_explicit_central_archive_still_rechecks_owner_revision(self):
        for coverage_only in (True,False):
            with self.subTest(coverage_only=coverage_only):
                body=dict(self.identity if coverage_only else self.body,archive_source="existing_archive")
                with patch.object(revision_review,"owned_revision",side_effect=[self.saved,Denied("not_found")]), \
                     patch.object(builder_history,"run_saved_backtest",return_value={"backtest_performed":False}):
                    with self.assertRaisesRegex(Denied,"not_found"):
                        self.host.backtest_saved_strategy("owner-token",body,coverage_only=coverage_only)
        self.route.assert_not_called()

    def test_explicit_private_families_still_reject_route_revision_change(self):
        account=uuid4()
        for source in ("private_upstox","private_legacy"):
            for coverage_only in (True,False):
                with self.subTest(source=source,coverage_only=coverage_only):
                    self.route.side_effect=[(account,7),(account,8)]
                    body=dict(self.identity if coverage_only else self.body,archive_source=source)
                    with patch.object(revision_review,"owned_revision",return_value=self.saved), \
                         patch.object(builder_history,"run_saved_backtest",return_value={"backtest_performed":False}):
                        with self.assertRaisesRegex(Denied,"archive_coverage_changed"):
                            self.host.backtest_saved_strategy("owner-token",body,coverage_only=coverage_only)

    def test_legacy_daily_proof_does_not_mutate_contract_identity(self):
        family="private_legacy_sqlite_paise"
        a={"series_id":"one","metadata":{"selection":family,"source_slice_sha256":"0"*64},"metadata_digest":"a"}
        b={"series_id":"one","metadata":{"selection":family,"source_slice_sha256":"1"*64},"metadata_digest":"b"}
        self.assertEqual(private_upstox_backtest.stable_contract(a,family),private_upstox_backtest.stable_contract(b,family))
        self.assertNotEqual(a["metadata"],b["metadata"])

    def test_private_selected_account_binds_proof_and_replay(self):
        account=uuid4()
        self.route.return_value=(account,7)
        result={"backtest_performed":False}
        with patch.object(revision_review,"owned_revision",return_value=self.saved), \
             patch.object(builder_history,"run_saved_backtest",return_value=result) as run, \
             patch.object(private_upstox_backtest,"load_batches",return_value=([],[],[])) as load:
            self.assertIs(self.host.backtest_saved_strategy("owner-token",self.body),result)
            private=run.call_args.kwargs["private_archive"]
            self.assertIs(self.prove.call_args.kwargs["private_archive"],private)
            private("N50",set(),{},"NSE_EQ",None)
            self.assertEqual(load.call_args.args[1:3],(self.owner,(account,7)))

    def test_private_route_change_blocks_release(self):
        self.route.side_effect=[(uuid4(),7),None]
        with patch.object(revision_review,"owned_revision",return_value=self.saved), \
             patch.object(builder_history,"run_saved_backtest",return_value={"backtest_performed":True}):
            with self.assertRaises(Denied):
                self.host.backtest_saved_strategy("owner-token",self.body)

    def test_selected_archive_cutoff_is_passed_to_both_verification_and_replay(self):
        cutoff="2022-01-07"
        self.coverage.update(archive_end=cutoff,through_date="2022-01-07",
                             covered_dates=["2022-01-07","2022-01-06","2022-01-05"])
        expected={"instrument":"N50","first":"2022-01-06","last":"2022-01-07"}
        with patch.object(revision_review,"owned_revision",return_value=self.saved), \
             patch.object(builder_history,"run_saved_backtest",return_value={"backtest_performed":False}) as run:
            self.host.backtest_saved_strategy("owner-token",dict(self.identity,archive_end=cutoff),coverage_only=True)
            self.host.backtest_saved_strategy("owner-token",dict(self.body,archive_end=cutoff))
        self.assertEqual(self.prove.call_count,2)
        for proof in self.prove.call_args_list:
            self.assertEqual(proof.args,(self.reader,self.saved))
        self.assertEqual(self.prove.call_args_list[0].kwargs,{"archive_end":cutoff})
        self.assertEqual(self.prove.call_args_list[1].kwargs,{"archive_end":cutoff,"full_window_request":(2,self.body["coverage_token"])})
        run.assert_called_once_with(self.reader,self.saved,expected,capture_report=True)

    def test_tampering_with_the_requested_date_does_not_reuse_prior_proof(self):
        def proof(*_,archive_end=None,**kwargs):
            return dict(self.coverage,coverage_token=("c" if archive_end=="2022-01-05" else "b")*64)
        with patch.object(revision_review,"owned_revision",return_value=self.saved), \
             patch.object(builder_history,"run_saved_backtest") as run:
            self.prove.side_effect=proof
            with self.assertRaisesRegex(Denied,"archive_coverage_changed"):
                self.host.backtest_saved_strategy("owner-token",dict(self.body,archive_end="2022-01-05"))
            with self.assertRaises(ValueError):
                self.host.backtest_saved_strategy("owner-token",dict(self.body,archive_end=None))
            run.assert_not_called()

    def test_no_unauthenticated_or_cross_owner_compute_and_no_client_settings(self):
        with patch.object(revision_review,"owned_revision",side_effect=Denied("not_found")), \
             patch.object(builder_history,"run_saved_backtest") as run:
            for token,body in (("bad-token",self.body),("owner-token",self.body)):
                with self.assertRaises(Denied):self.host.backtest_saved_strategy(token,body)
            with self.assertRaises(ValueError):
                self.host.backtest_saved_strategy("owner-token",dict(self.body,settings={}))
            run.assert_not_called()
            self.prove.assert_not_called()

    def test_coverage_releases_only_if_owner_revision_remains_current(self):
        with patch.object(revision_review,"owned_revision",side_effect=[self.saved,Denied("not_found")]), \
             patch.object(builder_history,"run_saved_backtest") as run:
            with self.assertRaises(Denied):
                self.host.backtest_saved_strategy("owner-token",self.identity,coverage_only=True)
            self.prove.assert_called_once_with(self.reader,self.saved)
            run.assert_not_called()

    def test_archived_during_compute_never_releases_result(self):
        with patch.object(revision_review,"owned_revision",side_effect=[self.saved,Denied("not_found")]), \
             patch.object(builder_history,"run_saved_backtest",return_value={"private":"fixture"}) as run:
            with self.assertRaises(Denied):
                self.host.backtest_saved_strategy("owner-token",self.body)
            run.assert_called_once()

    def test_retry_uses_stored_result_without_compute_or_provider_lookup(self):
        req=dict(self.body,run_id=str(uuid4()))
        retained={"run_id":req["run_id"],"result":{"stats":{"all":{"net":123}}}}
        with patch("gb_backend.strategy.pg_backtest_reports.previous",return_value=retained), \
             patch.object(builder_history,"run_saved_backtest") as run:
            self.assertEqual(self.host.backtest_saved_strategy("owner-token",req),retained)
            run.assert_not_called()
            self.route.assert_not_called()
            self.prove.assert_not_called()

    def test_reuse_refuses_changed_candidate_identity_receipt_and_day_scope(self):
        from copy import deepcopy
        identity={**self.identity,"instrument":"N50"}
        scope=dict(instrument="N50",first="2026-11-25",last="2026-11-27",spot_source="legacy_gb_spot",option_archive="upstox_option")
        self.coverage.update(identity,dataset_sha256="f"*64,spot_source=scope["spot_source"])
        candidate=dict(identity,backtest_performed=True,execution_eligible=False,live_orders_enabled=False,
            dataset=dict(state="stored_history",scope=scope,dataset_sha256="f"*64,
                         reviewed_open_dates=list(reversed(self.coverage["covered_dates"]))),
            result={},_completed_charts={})
        body=dict(self.body,days=3)
        with patch.object(revision_review,"owned_revision",return_value=self.saved), \
             patch.object(builder_history,"run_saved_backtest") as run, \
             patch("gb_backend.strategy.pg_backtest_reports.retain",return_value={"retained":True}) as save:
            for mutate in (
                lambda x:x.update(strategy_id=str(uuid4())),
                lambda x:x.update(snapshot_hash="0"*64),
                lambda x:x["dataset"].update(dataset_sha256="0"*64),
                lambda x:x["dataset"]["scope"].update(first="2026-11-26"),
                lambda x:x["dataset"]["scope"].update(spot_source="upstox_spot"),
                lambda x:x["dataset"]["scope"].update(option_archive="wrong"),
                lambda x:x["dataset"].update(reviewed_open_dates=["2026-11-27"]),
                lambda x:x.update(backtest_performed=False),
            ):
                broken=deepcopy(candidate);mutate(broken)
                self.prove.return_value=dict(self.coverage,_full_window_candidate=broken)
                with self.assertRaisesRegex(Denied,"archive_coverage_changed"):
                    self.host.backtest_saved_strategy("owner-token",body)
            run.assert_not_called();save.assert_not_called()
            self.prove.return_value=dict(self.coverage,_full_window_candidate=deepcopy(candidate))
            self.assertEqual(self.host.backtest_saved_strategy("owner-token",body),{"retained":True})
            self.assertEqual(save.call_args.args[-2]["dataset"],candidate["dataset"])
            self.assertNotIn("_completed_charts",save.call_args.args[-2])
            run.assert_not_called()

    def test_full_preview_and_run_share_fresh_evaluation_and_never_publish_private_proof(self):
        from datetime import date
        from contextlib import nullcontext
        from types import SimpleNamespace
        from gb_backend.database.derivative_plans import wall_timestamp
        from gb_backend.strategy import pg_backtest_reports as reports
        import sys
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
        import algo_builder as engine

        self.archive_proof.stop()
        day="2025-10-01";minute=engine.day_int(day)*1440+555;ts,_=wall_timestamp(minute)
        spot=[dict(minute=minute+i,open="24000",high="24002",low="23998",close="24001",volume=100)
              for i in range(375)]
        contracts=[dict(series_id="a"*64,expiry="2025-10-02",option_type="CE",strike="24000",lot_size=65)]
        options=[dict(series_id="a"*64,ts=ts+i*60,trade_day=date.fromisoformat(day),
                     open=str(px),high=str(px+1),low=str(px-1),close=str(px),volume=1000,oi=1000,
                     volume_zero_ambiguous=False,oi_zero_ambiguous=False)
                 for i in range(375) for px in [100 if i<20 else 102]]
        model_scope=dict(instrument="N50",first=day,last=day,spot_source=builder_history.SOURCE,
                         option_archive="upstox_option")
        # Actual engine receives the same exact fixture receipt on both reads.
        data,receipt=builder_history._dataset_receipt(model_scope,spot,contracts,
                          [dict(r,trade_day=day) for r in options],reviewed_open_dates=[day])
        self.saved["settings"]=dict(general=dict(tf=1,win_from="09:20",sqoff="09:35",
              max_trades=1,slip=0.0,brokerage=0,charges_pct=0),ind={},cases=[dict(on=True,
              trigger="time",entry_time="09:20",entry=[],exit=[],action="BUY",opt="CE",
              sl={"mode":"none","val":0},tp={"mode":"none","val":0})])
        self.saved["settings"]["general"].update({"from":day,"to":day})
        self.host.market_reader=SimpleNamespace(service="reader",transaction=lambda:nullcontext(
            SimpleNamespace(exec_driver_sql=lambda sql:None)))
        def eligibility(*args,**kwargs):
            self.assertTrue(kwargs["eligibility_counts"])
            self.assertEqual(kwargs["expiry_scope"],(date.fromisoformat(day),date.fromisoformat(day)))
            return contracts,{(date.fromisoformat(day),contracts[0]["series_id"]):375}
        with patch.object(revision_review,"owned_revision",return_value=self.saved), \
             patch("gb_backend.database.market_inspector.calendar_rows",return_value={}), \
             patch("gb_backend.market_data.chart_sessions.reviewed_calendar_day",
                   return_value=dict(status="open",spans=[[555,930]])), \
             patch.object(builder_history,"_option_rows",side_effect=eligibility), \
             patch.object(builder_history,"_spot_rows",return_value=spot), \
             patch.object(builder_history,"_automatic_history",return_value=(data,receipt)) as read, \
             patch.object(engine,"backtest",wraps=engine.backtest) as evaluate, \
             patch.object(engine,"completed_backtest_charts",wraps=engine.completed_backtest_charts) as chart, \
             patch.object(reports,"previous",return_value=None) as previous, \
             patch.object(reports,"retain",side_effect=lambda c,o,r,d,s,v,ch:dict(v,run_id=str(r))) as retain:
            body=dict(self.identity,archive_source="existing_archive",archive_end=day)
            coverage=self.host.backtest_saved_strategy("owner-token",body,coverage_only=True)
            self.assertEqual(coverage["state"],"verified")
            self.assertNotIn("_full_window_candidate",coverage)
            self.assertEqual((evaluate.call_count,read.call_count,chart.call_count),(1,1,0))
            request=dict(body,days=1,coverage_token=coverage["coverage_token"],run_id=str(uuid4()))
            result=self.host.backtest_saved_strategy("owner-token",request)
            self.assertEqual(result["result"]["stats"]["all"]["net"],130)
            self.assertEqual(result["dataset"]["dataset_sha256"],coverage["dataset_sha256"])
            self.assertNotIn("_completed_charts",result)
            self.assertEqual((evaluate.call_count,read.call_count,chart.call_count),(2,2,1))
            self.assertTrue(retain.call_args.args[-1]["0:0"]["prem"])
            previous.return_value=result
            self.assertEqual(self.host.backtest_saved_strategy("owner-token",request),result)
            self.assertEqual((evaluate.call_count,read.call_count,chart.call_count),(2,2,1))
            previous.return_value=None
            with self.assertRaisesRegex(Denied,"archive_coverage_changed"):
                self.host.backtest_saved_strategy("owner-token",dict(request,run_id=str(uuid4()),coverage_token="0"*64))
            self.assertEqual((evaluate.call_count,read.call_count,chart.call_count),(3,3,1))
            retain.assert_called_once()

    @unittest.skipUnless(shutil.which("node"),"Node is required for browser-state verification")
    def test_saved_report_reopen_reads_only_original_run(self):
        from gb_backend.web.desk.client import BACKTEST_JS
        scenario=r"""
const assert=require('node:assert/strict');let epoch=1;
function node(tag,text){return {tag,textContent:text,children:[],isConnected:true,value:'',validity:{valid:true},
 append(...xs){this.children.push(...xs)},replaceChildren(...xs){this.children=[...xs]},setAttribute(){},contains(x){return this.children.includes(x)}}}
function labTable(host,heads,rows){host.append(node('p',JSON.stringify(rows)))}
const calls=[],id={strategy_id:'s',snapshot_hash:'a'.repeat(64),instrument:'N50'},run='fixture-run';
const report={...id,run_id:run,input_snapshot:{general:{tf:1},cases:[{}],ind:{}},backtest_performed:true,
 execution_eligible:false,live_orders_enabled:false,dataset:{scope:{},spot_rows:2,option_rows:2},
 result:{stats:{all:{n:1,net:130,win:100,dd:0}},meta:{days:1},trades:[{date:'2025-10-01',side:'BUY CE',qty:65,net:130}]},limitations:['No broker fills']};
async function api(path,body){calls.push([path,body]);
 if(path.endsWith('/reports'))return {items:[{run_id:run,created_at:'2025-10-01',stats:{net:130}}]};
 if(path.endsWith('/report'))return report;
 if(path.endsWith('/chart'))return {spot:[{t:1,o:1,h:2,l:1,c:2}],prem:[{t:1,o:1,h:2,l:1,c:2}]};
 throw Error('unexpected '+path);}
(async()=>{
 const row=node('div',''),panel=savedBacktestPanel(id,row);row.append(panel);panel.open=true;
 const history=panel.children[3];await history.children[0].onclick();
 const open=history.children[1].children[0];await open.onclick();
 const output=panel.children[2];
 const texts=n=>[n.textContent,...n.children.flatMap(texts)];
 assert.ok(texts(output).some(x=>String(x).includes('Net ₹130')));
 assert.ok(texts(output).some(x=>String(x).includes('Exact saved input snapshot')));
 assert.ok(texts(output).some(x=>String(x).includes('No broker fills')));
 assert.ok(calls.every(([p])=>!p.endsWith('/saved')));
 assert.deepEqual(calls.map(c=>c[0]),['/api/workspace/backtest/reports','/api/workspace/backtest/report']);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        result=subprocess.run(["node","-"],input=BACKTEST_JS+scenario,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)

    @unittest.skipUnless(shutil.which("node"),"Node is required for browser-state verification")
    def test_date_picker_discards_stale_coverage_and_sends_cutoff_on_submit(self):
        from gb_backend.web.desk.client import BACKTEST_JS
        scenario=r"""
const assert=require('node:assert/strict');
let epoch=7;
function node(tag,text){
 return {tag,textContent:text,children:[],value:'',validity:{valid:true},isConnected:true,
  append(...items){this.children.push(...items);},replaceChildren(...items){this.children=[...items];},
  setAttribute(k,v){this[k]=v;},contains(item){return this.children.includes(item);}};
}
const requests=[], waiting=[];
const id={strategy_id:'known',snapshot_hash:'f'.repeat(64),instrument:'BN'};
function api(path,scope){
 requests.push({path,scope});
 if(path.endsWith('/saved')){
  return Promise.resolve({...id,archive_source:scope.archive_source,execution_eligible:false,live_orders_enabled:false,
    backtest_performed:false,result:null,dataset:{scope:{},gaps:[]}});
 }
 return new Promise(resolve=>waiting.push([resolve,scope]));
}
function proof(which,max){
 const [resolve,scope]=waiting[which];
 resolve({...id,archive_end:scope.archive_end,archive_source:scope.archive_source,execution_eligible:false,live_orders_enabled:false,
  state:'verified',max_days:max,coverage_token:String(max).repeat(64),through_date:scope.archive_end??'2026-11-23'});
}
(async()=>{
 const row=node('div',''),panel=savedBacktestPanel(id,row);
 row.append(panel);panel.open=true;const form=panel.children[1];
 const cutoff=form.children[1].children[0], archive=form.children[0].children[0], days=form.children[4].children[0], run=form.children[5];
 panel.ontoggle();
 cutoff.value='2022-01-10';cutoff.onchange();
 cutoff.value='2022-03-04';cutoff.onchange();
 proof(2,5);await new Promise(setImmediate);
 proof(0,3);proof(1,2);await new Promise(setImmediate);
 assert.equal(days.max,'5');
 assert.equal(run.disabled,false);
 days.value='5';
 await form.onsubmit({preventDefault(){}});
 const req=requests.at(-1);
 assert.equal(req.path,'/api/workspace/backtest/saved');
 assert.equal(req.scope.archive_end,'2022-03-04');
 assert.equal(req.scope.coverage_token,'5'.repeat(64));
 assert.equal(req.scope.archive_source,'existing_archive');
 archive.value='private_legacy';archive.onchange();
 assert.equal(run.disabled,true);
 assert.equal(requests.at(-1).scope.archive_source,'private_legacy');
 assert.equal(cutoff.disabled,false);
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        result=subprocess.run(["node","-"],input=BACKTEST_JS+scenario,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__=="__main__":unittest.main()
