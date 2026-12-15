"""Server-side saved backtest authorization and post-compute revision recheck."""
from contextlib import contextmanager
from datetime import date
from unittest.mock import MagicMock,patch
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
        self.coverage=dict(state="verified",coverage_token="b"*64,max_days=2,
                           through_date="2026-11-27",covered_dates=["2026-11-27","2026-11-26"])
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

    def test_exact_revision_is_rechecked_before_release(self):
        result=dict(backtest_performed=True,execution_eligible=False,live_orders_enabled=False)
        with patch.object(revision_review,"owned_revision",return_value=self.saved) as select, \
             patch.object(builder_history,"run_saved_backtest",return_value=result) as run:
            self.assertIs(self.host.backtest_saved_strategy("owner-token",self.body),result)
        self.assertEqual(select.call_count,2)
        for call in select.call_args_list:
            self.assertEqual(call.args,(self.conn,self.owner,self.sid,self.digest))
        run.assert_called_once_with(self.reader,self.saved,dict(
            first="2026-11-26",last="2026-11-27",instrument="N50"))
        self.prove.assert_called_once_with(self.reader,self.saved)

    def test_normal_dates_recheck_revision_without_legacy_coverage_or_route(self):
        body=dict(self.identity,normal_from="2026-11-20",normal_to="2026-11-23")
        with patch.object(revision_review,"owned_revision",return_value=self.saved) as select, \
             patch.object(builder_history,"run_builder_normal_backtest",return_value={"backtest_performed":True}) as run:
            self.assertTrue(self.host.backtest_saved_strategy("owner-token",body)["backtest_performed"])
            self.assertEqual(select.call_count,2)
            run.assert_called_once_with(self.reader,self.saved,"2026-11-20","2026-11-23")
            with self.assertRaises(Denied):
                self.host.backtest_saved_strategy("other-token",body)
            with self.assertRaises(ValueError):
                self.host.backtest_saved_strategy("owner-token",dict(body,settings={}))
        self.prove.assert_not_called();self.route.assert_not_called()

    def test_normal_window_uses_exact_bounds_and_never_mutates_saved_settings(self):
        self.saved["settings"]["general"]["to"]="2026-11-03"
        reader=MagicMock(service="reader")
        with patch.object(builder_history,"run_saved_backtest",return_value={"backtest_performed":True}) as run:
            result=builder_history.run_builder_normal_backtest(reader,self.saved,"2026-11-20","2026-11-20",
                today=date(2026,11,23))
        self.assertEqual(result["normal_dates"],{"first":"2026-11-20","last":"2026-11-20"})
        self.assertEqual(run.call_args.args[2],{"instrument":"N50","first":"2026-11-20","last":"2026-11-20"})
        self.assertEqual(run.call_args.args[1]["settings"]["general"]["to"],"2026-11-20")
        self.assertEqual(self.saved["settings"]["general"]["to"],"2026-11-03")
        reader.transaction.assert_not_called()

    def test_blank_dates_cover_whole_observed_range_or_report_budget_limit(self):
        reader=MagicMock(service="reader")
        today=date(2026,11,26)
        with patch.object(builder_history,"q") as query, \
             patch.object(builder_history,"run_saved_backtest",return_value={"backtest_performed":True}) as run:
            rows=query.return_value.mappings.return_value
            rows.all.return_value=[{"option_type":"CE","first":date(2026,11,2),"last":date(2026,11,23)}]
            result=builder_history.run_builder_normal_backtest(reader,self.saved,"","",today=today)
            self.assertTrue(result["backtest_performed"])
            self.assertEqual(run.call_args.args[2],{"instrument":"N50","first":"2026-11-02","last":"2026-11-23"})
            run.reset_mock()
            rows.all.return_value=[{"option_type":"CE","first":date(2025,11,2),"last":date(2026,11,23)}]
            result=builder_history.run_builder_normal_backtest(reader,self.saved,"","",today=today)
            self.assertTrue(result["backtest_performed"])
            self.assertTrue(run.call_args.kwargs["continuous"])
            self.assertEqual(run.call_args.args[2]["first"],"2025-11-02")
            run.reset_mock()
            rows.all.return_value=[{"option_type":"CE","first":date(2019,11,2),"last":date(2026,11,23)}]
            result=builder_history.run_builder_normal_backtest(reader,self.saved,"","",today=today)
            self.assertFalse(result["backtest_performed"])
            self.assertEqual(result["dataset"]["state"],"whole_backtest_range_exceeds_engine_limit")
            run.assert_not_called()

    def test_existing_archive_remains_an_explicit_separate_choice(self):
        self.route.return_value=(uuid4(),7)
        with patch.object(revision_review,"owned_revision",return_value=self.saved):
            r=self.host.backtest_saved_strategy("owner-token",dict(self.identity,archive_source="existing_archive"),coverage_only=True)
        self.assertEqual(r["archive_source"],"existing_archive")
        self.prove.assert_called_once_with(self.reader,self.saved)

    def test_legacy_daily_proof_does_not_mutate_contract_identity(self):
        family="private_legacy_sqlite_paise"
        a={"series_id":"one","metadata":{"selection":family,"source_slice_sha256":"0"*64},"metadata_digest":"a"}
        b={"series_id":"one","metadata":{"selection":family,"source_slice_sha256":"1"*64},"metadata_digest":"b"}
        self.assertEqual(private_upstox_backtest.stable_contract(a,family),private_upstox_backtest.stable_contract(b,family))
        self.assertNotEqual(a["metadata"],b["metadata"])

    def test_private_selected_account_binds_proof_and_replay(self):
        account=uuid4()
        self.route.return_value=(account,7)
        result={"backtest_performed":True}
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
                             covered_dates=["2022-01-07","2022-01-06"])
        expected={"instrument":"N50","first":"2022-01-06","last":"2022-01-07"}
        with patch.object(revision_review,"owned_revision",return_value=self.saved), \
             patch.object(builder_history,"run_saved_backtest",return_value={"backtest_performed":True}) as run:
            self.host.backtest_saved_strategy("owner-token",dict(self.identity,archive_end=cutoff),coverage_only=True)
            self.host.backtest_saved_strategy("owner-token",dict(self.body,archive_end=cutoff))
        self.assertEqual(self.prove.call_count,2)
        for proof in self.prove.call_args_list:
            self.assertEqual(proof.args,(self.reader,self.saved))
            self.assertEqual(proof.kwargs,{"archive_end":cutoff})
        run.assert_called_once_with(self.reader,self.saved,expected)

    def test_tampering_with_the_requested_date_does_not_reuse_prior_proof(self):
        def proof(*_,archive_end=None):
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
