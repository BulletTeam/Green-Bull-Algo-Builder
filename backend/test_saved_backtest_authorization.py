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
from gb_backend.database import builder_history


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

    def test_explicit_range_requires_every_day_and_uses_same_proven_run(self):
        window={"archive_start":"2026-10-01","archive_end":"2026-11-27"}
        result=dict(backtest_performed=True,execution_eligible=False,live_orders_enabled=False)
        proof=dict(state="verified",coverage_token="c"*64,max_days=42)
        with patch.object(revision_review,"owned_revision",return_value=self.saved) as select, \
             patch.object(builder_history,"exact_saved_backtest",return_value=(proof,result)) as compute, \
             patch.object(builder_history,"run_saved_backtest") as trailing:
            scope=dict(self.identity,**window)
            self.assertIs(self.host.backtest_saved_strategy("owner-token",scope,coverage_only=True),proof)
            with self.assertRaisesRegex(Denied,"backtest_duration_exceeds_archive"):
                self.host.backtest_saved_strategy("owner-token",dict(scope,days=41,coverage_token="c"*64))
            with self.assertRaisesRegex(Denied,"archive_coverage_changed"):
                self.host.backtest_saved_strategy("owner-token",dict(scope,days=42,coverage_token="b"*64))
            self.assertIs(self.host.backtest_saved_strategy("owner-token",
                dict(scope,days=42,coverage_token="c"*64)),result)
            for c in compute.call_args_list:
                self.assertEqual(c.args,(self.reader,self.saved,window["archive_start"],window["archive_end"]))
            trailing.assert_not_called()
            self.prove.assert_not_called()
            self.assertEqual(select.call_count,6)
        with self.assertRaises(ValueError):
            self.host.backtest_saved_strategy("owner-token",
                dict(self.identity,archive_start=window["archive_start"]),coverage_only=True)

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
  return Promise.resolve({...id,execution_eligible:false,live_orders_enabled:false,
    backtest_performed:false,result:null,dataset:{scope:scope.archive_start?
      {first:scope.archive_start,last:scope.archive_end}:{},dataset_sha256:'d'.repeat(64),gaps:[]}});
 }
 return new Promise(resolve=>waiting.push([resolve,scope]));
}
function proof(which,max){
 const [resolve,scope]=waiting[which];
 resolve({...id,archive_start:scope.archive_start,archive_end:scope.archive_end,execution_eligible:false,live_orders_enabled:false,
  state:'verified',max_days:max,dataset_sha256:'d'.repeat(64),coverage_token:(max===42?'a':String(max)).repeat(64),through_date:scope.archive_end??'2026-11-23'});
}
(async()=>{
 const row=node('div',''),panel=savedBacktestPanel(id,row);
 row.append(panel);panel.open=true;const form=panel.children[1];
 const [cutoff,start,days]=form.children.filter(x=>x.tag==='label').map(x=>x.children[0]);
 const run=form.children.find(x=>x.tag==='button');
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
 assert.equal(cutoff.disabled,false);
 start.value='2022-01-03';start.onchange();
 proof(3,42);await new Promise(setImmediate);
 assert.equal(days.value,'42');
 assert.equal(days.disabled,true);
 assert.equal(run.disabled,false);
 await form.onsubmit({preventDefault(){}});
 const range=requests.at(-1);
 assert.equal(range.scope.archive_start,'2022-01-03');
 assert.equal(range.scope.archive_end,'2022-03-04');
 assert.equal(range.scope.days,42);
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        result=subprocess.run(["node","-"],input=BACKTEST_JS+scenario,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)


if __name__=="__main__":unittest.main()
