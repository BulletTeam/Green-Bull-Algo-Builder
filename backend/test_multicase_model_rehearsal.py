"""Actual canonical evaluator + explicitly synthetic lifecycle/restart evidence."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4,UUID
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
import algo_builder as gb

from gb_backend.execution.multicase_model_rehearsal import MulticaseModelRehearsal,_digest
from gb_backend.execution.model_order_projection import model_orders
from gb_backend.execution.priority_order_worker import SimulationEvent


class MulticaseModelRehearsalTests(TestCase):
    def setUp(self):
        d=gb.day_int("2026-12-03");e=gb.day_int("2026-12-10");self.te=te=d*1440+556
        D=gb.Data();D.t=gb.np.arange(te-1,te+4,dtype="int64")
        D.o=D.c=gb.np.full(5,24000.);D.h=D.o+1;D.l=D.o-1;D.v=gb.np.full(5,10.)
        D._bars={};D._cache={};gb._spot_finish(D,lambda *args:None,view=True);D.base=1
        def series(o,c):
            o=gb.np.array(o,dtype=float);c=gb.np.array(c,dtype=float)
            return (D.t[1:],o,gb.np.maximum(o,c),gb.np.minimum(o,c),c)
        D.opt={(e,"CE",24000.):series([100,50,51,52],[50,50,51,52]),
               (e,"CE",23900.):series([160,180,105,105],[160,180,105,105]),
               (e,"CE",24100.):series([10]*4,[10]*4),
               (e,"PE",24000.):series([100]*4,[120,100,100,100]),
               (e,"PE",23900.):series([10]*4,[10]*4),
               (e,"PE",24100.):series([150]*4,[150]*4)}
        D.opt_liq={k:(gb.np.full(4,100.),None,1) for k in D.opt}
        D.opt_contract_lot={k:65 for k in D.opt};D.exp_lot={e:65}
        D.exp_range={e:(te,te+3)};D.strikes={};gb._opt_finish(D,lambda *args:None)
        D._strict_paper=True;D._basket_catalog_strikes=D.strikes.copy();self.D=D
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(dict(general=dict(tf=1,lots=4,win_from="09:16",win_to="09:20",
                sqoff="09:25",slip=0,brokerage=0,charges_pct=0),
                cases=[dict(on=True,name="A Roll",trigger="time",entry_time="09:16",
                    basket=dict(adjust=True,adj_ratio=2.,adj_max=1,auto_hedge=True,hedge_prem=10,
                                adjust_search_steps=1,on_leg_sl="none"),
                    legs=[dict(action="SELL",opt="CE",sl=dict(mode="none"),tp=dict(mode="none"),
                               tg=dict(on=True,t1=dict(val=40,qty=50),a1=dict(mode="none"))),
                          dict(action="SELL",opt="PE",sl=dict(mode="none"),tp=dict(mode="none"))]),
                    dict(on=False,name="disabled"),
                    dict(on=True,name="B Reentry",trigger="time",entry_time="09:16",
                         basket=dict(reentry=1,on_leg_sl="none"),
                         legs=[dict(action="BUY",opt="CE",sl=dict(mode="pts",val=20),tp=dict(mode="none")),
                               dict(action="BUY",opt="PE",sl=dict(mode="none"),tp=dict(mode="none"))])]))
        self.settings=gb.clean(st)
        self.owner,self.account,self.run,self.strategy=(str(uuid4()) for _ in range(4))
        self.scope=dict(owner=self.owner,account=self.account,run_id=self.run,strategy_id=self.strategy,
            settings=self.settings,revision=_digest(self.settings),exchange="NSE",contracts=[
                dict(expiry=gb.day_str(ex),option_type=typ,strike=strike,lot_size=65,
                    groww_symbol="NSE-FIX"+typ+str(int(strike)),exchange_token=str(i+1),tick_size=".05")
                for i,(ex,typ,strike) in enumerate(D.opt)])
        self.fixture=MulticaseModelRehearsal(**self.scope)

    def snapshot(self,offset):
        now=self.te+offset
        return dict(strategy_id=self.strategy,strategy_revision=self.scope["revision"],settings=self.settings,
            now=now,execution_started_minute=self.te,closed=[],today=gb.clean(gb.paper_eval(self.D,self.settings,now)))

    def orders(self,snapshot):
        return {str(k):v for k,v in model_orders(UUID(self.run),snapshot,self.scope["contracts"],"NSE").items()}

    def event(self,rid,version,kind,quantity=0,price=None,event_id=None,account=None):
        return SimulationEvent(UUID(self.owner),UUID(account or self.account),UUID(rid),event_id or uuid4(),
                               version,kind,quantity,price)

    def restore(self,path):
        return MulticaseModelRehearsal.restore(path.read_text(),expected_owner=self.owner,expected_account=self.account,
            expected_run=self.run,expected_revision=self.scope["revision"],expected_scope_sha256=_digest(self.scope))

    def drain(self,orders):
        result=[]
        while (rid:=self.fixture.review()["next_synthetic_step_id"]) is not None:
            self.fixture.reserve_synthetic(rid);o=orders[rid]
            self.fixture.record_synthetic(self.event(rid,0,"fill",o["quantity"],o["price"]))
            result.append(rid)
        self.assertEqual(self.fixture.review()["state"],"model_prefix_settled")
        return result

    def test_actual_two_case_lifecycle_roll_reentry_restart_and_dedup(self):
        first=self.snapshot(1);orders=self.orders(first)
        self.assertEqual({t["case_index"] for t in first["today"]},{0,2})
        self.fixture.observe_model(first)
        rid=self.fixture.review()["next_synthetic_step_id"];o=orders[rid]
        self.fixture.reserve_synthetic(rid)
        event=self.event(rid,0,"fill",65,o["price"])
        self.fixture.record_synthetic(event)
        before=self.fixture.export_journal()
        self.fixture.record_synthetic(event);self.fixture.reserve_synthetic(rid)
        self.assertEqual(self.fixture.export_journal(),before)
        self.assertIsNone(self.fixture.review()["next_synthetic_step_id"])
        # Crash/reopen with actual partial synthetic evidence. No redispatch:
        # existing reservation becomes unknown, all other cases remain held.
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"fixture.json";path.write_text(before)
            self.fixture=self.restore(path)
            self.assertEqual(self.fixture.review()["state"],"pending_synthetic_reconciliation")
            self.assertEqual(self.fixture.review()["recorded_step_count"],1)
            with self.assertRaisesRegex(ValueError,"scope conflict"):
                self.fixture.record_synthetic(self.event(rid,2,"reconcile_fill",o["quantity"]-65,o["price"],account=str(uuid4())))
            self.fixture.record_synthetic(self.event(rid,2,"reconcile_fill",o["quantity"]-65,o["price"]))
            self.drain(orders)
            # Persist/restart exact terminal state without introducing events.
            path.write_text(self.fixture.export_journal());after=self.restore(path)
            self.assertEqual(after.review(),self.fixture.review())
        previous=orders
        for offset in range(2,5):
            current=self.snapshot(offset);now=self.orders(current)
            self.assertEqual({k:now[k] for k in previous},previous)
            self.fixture.observe_model(current)
            sent=self.drain(now);self.assertEqual(set(sent),set(now)-set(previous))
            previous=now
        legs={group["case_index"]:group["legs"] for group in self.fixture.review()["case_states"]}
        self.assertEqual(set(legs),{0,2})
        for ci,want in ((0,"roll"),(2,"reentry")):
            replacement=next(x for x in legs[ci] if x["model_transition"]==want)
            original=next(x for x in legs[ci] if x["model_leg_id"]==replacement["modeled_parent_leg_id"])
            self.assertEqual(original["synthetic_remaining_quantity"],0)
        rolled=next(x for x in legs[0] if x["model_transition"]=="roll")
        reentered=next(x for x in legs[2] if x["model_transition"]=="reentry")
        self.assertEqual(rolled["synthetic_entry_quantity"],130)
        self.assertEqual(reentered["synthetic_entry_quantity"],260)
        self.assertFalse(self.fixture.review()["execution_eligible"] or self.fixture.review()["live_orders_enabled"])
        self.assertFalse(self.fixture.review()["account_risk_verified"])

    def test_abort_and_invalid_lineage_fail_closed(self):
        first=self.snapshot(1);self.fixture.observe_model(first)
        rid=self.fixture.review()["next_synthetic_step_id"];o=self.orders(first)[rid]
        self.fixture.reserve_synthetic(rid);self.fixture.record_synthetic(self.event(rid,0,"unknown"))
        self.fixture.abort()
        self.assertEqual(self.fixture.review()["state"],"abort_latched")
        self.fixture.record_synthetic(self.event(rid,1,"reconcile_fill",o["quantity"],o["price"]))
        self.fixture.observe_model(self.snapshot(2))
        self.assertIsNone(self.fixture.review()["next_synthetic_step_id"])
        self.assertEqual(self.fixture.review()["recorded_step_count"],1)
        # No legacy report predecessor inference from token or strike.
        raw=self.snapshot(2);roll=next(t for t in raw["today"] if t["case_index"]==0)
        child=next(x for x in roll["legs"] if x["model_leg_transition"]=="roll")
        child.pop("model_leg_parent_index")
        with self.assertRaisesRegex(ValueError,"lineage unavailable"):
            MulticaseModelRehearsal(**self.scope).observe_model(raw)
        raw=self.snapshot(2);roll=next(t for t in raw["today"] if t["case_index"]==0)
        child=next(x for x in roll["legs"] if x["model_leg_transition"]=="roll")
        child["model_leg_parent_index"]=0
        with self.assertRaisesRegex(ValueError,"parent conflict"):
            MulticaseModelRehearsal(**self.scope).observe_model(raw)

    def test_wrong_revision_prefix_and_rejected_or_divergent_fill_never_continue(self):
        first=self.snapshot(1)
        wrong=deepcopy(first);wrong["strategy_revision"]="f"*64
        with self.assertRaisesRegex(ValueError,"revision mismatch"):self.fixture.observe_model(wrong)
        self.fixture.observe_model(first)
        rid=self.fixture.review()["next_synthetic_step_id"];o=self.orders(first)[rid]
        self.fixture.reserve_synthetic(rid)
        self.fixture.record_synthetic(self.event(rid,0,"reject"))
        self.assertEqual(self.fixture.review()["state"],"synthetic_failure_requires_abort")
        ch=deepcopy(first);ch["today"][0]["legs"][0]["entry"]+=1
        with self.assertRaisesRegex(ValueError,"immutable model prefix changed"):self.fixture.observe_model(ch)
        self.fixture=MulticaseModelRehearsal(**self.scope)
        self.fixture.observe_model(first);self.fixture.reserve_synthetic(rid)
        # First canonical step is a buy. Improved synthetic price is still
        # divergence from the model fill basis; future model exits are not
        # a verified actual-fill policy.
        self.assertEqual(o["side"],"buy")
        self.fixture.record_synthetic(self.event(rid,0,"fill",o["quantity"],str(float(o["price"])-1)))
        self.assertEqual(self.fixture.review()["state"],"model_price_divergence_requires_review")
        self.assertIsNone(self.fixture.review()["next_synthetic_step_id"])

    def test_journal_scope_anchor_and_digest_reject_corruption(self):
        self.fixture.observe_model(self.snapshot(1))
        snapshot=self.fixture.export_journal()
        def decode(raw,scope_hash=_digest(self.scope)):
            return MulticaseModelRehearsal.restore(raw,expected_owner=self.owner,expected_account=self.account,
                 expected_run=self.run,expected_revision=self.scope["revision"],expected_scope_sha256=scope_hash)
        with self.assertRaisesRegex(ValueError,"scope or digest"):
            decode(snapshot,"0"*64)
        doc=json.loads(snapshot);doc["body"]["operations"][0]["snapshot"]["now"]+=1
        with self.assertRaisesRegex(ValueError,"scope or digest"):
            decode(json.dumps(doc))
        self.assertEqual(decode(snapshot).review(),self.fixture.review())

    def test_legacy_recovery_allows_only_missing_both_fields(self):
        modern=self.snapshot(3)["today"];legacy=deepcopy(modern)
        for t in legacy:
            for x in t["legs"]:
                x.pop("model_leg_transition");x.pop("model_leg_parent_index")
        self.assertTrue(gb.paper_recovery_receipt_matches(modern,legacy))
        partial=deepcopy(legacy);partial[0]["legs"][0]["model_leg_transition"]="initial"
        self.assertFalse(gb.paper_recovery_receipt_matches(modern,partial))
        wrong=deepcopy(modern);wrong[0]["legs"][0]["model_leg_parent_index"]=1
        self.assertFalse(gb.paper_recovery_receipt_matches(modern,wrong))
        changed=deepcopy(legacy);changed[0]["legs"][0]["qty"]+=65
        self.assertFalse(gb.paper_recovery_receipt_matches(modern,changed))
