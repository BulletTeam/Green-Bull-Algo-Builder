"""Scoped stopped multicase review: exact complete revision, no order candidates."""
from copy import deepcopy
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4, uuid5

from desk_auth import Denied
from groww_paper_candles import IST
from gb_backend.execution import pg_order_lifecycle as ledger

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
import algo_builder as gb


class MulticaseObservationReviewTests(TestCase):
    def setUp(self):
        self.owner,self.run,self.account,self.strategy=(uuid4() for _ in range(4))
        self.date="2026-12-09";self.now=datetime(2026,12,9,9,19,tzinfo=IST)
        self.entry=(date.fromisoformat(self.date)-date(1970,1,1)).days*1440+556
        a=dict(on=True,name="Case A",entry=[],exit=[],trigger="time",entry_time="09:16",
               basket=dict(mtm_tp=20),legs=[dict(action="BUY",opt="CE",role="hedge",sl={"mode":"none"},tp={"mode":"none"}),
                                          dict(action="SELL",opt="PE",role="main",sl={"mode":"none"},tp={"mode":"none"})])
        b=deepcopy(a);b["name"]="Case B";b["basket"]["mtm_tp"]=100
        self.settings=dict(general=dict(tf=1,win_from="09:15",sqoff="09:25",size_mode="fixed"),
                           ind={},cases=[a,dict(on=False),b])
        self.revision=self.digest(self.settings)
        self.state=dict(multicase_observation_only=True,source="live_run_broker_evidence",execution_mode="live",
                        account_id=str(self.account),run_id=str(self.run),session_day=self.date,
                        checkpoint_status="interrupted",stop_requested=True,legs=[],markers=[],pending_bindings=[],
                        basket_abort_requested=False,first_roll_recorded=False,basket_reentry_enabled=False,
                        basket_mixed_roll_enabled=False,execution_eligible=False,live_orders_enabled=False)
        self.groups=[];self.samples={}
        for ci in (0,2):
            group=dict(version=1,owner_id=str(self.owner),run_id=str(self.run),account_id=str(self.account),
                       strategy_id=str(self.strategy),strategy_revision=self.revision,case_index=ci,legs={})
            for i,(opt,side,symbol,expiry) in enumerate((
                    ("CE","buy",f"NSE-CE{ci}","2026-12-10" if ci==0 else "2026-12-17"),
                    ("PE","sell","NSE-PE","2026-12-10"))):
                identity=[self.entry,ci,side.upper(),symbol,expiry,"basket",self.entry,i]
                key=json.dumps(identity,separators=(",",":"));lid=str(uuid5(self.run,key+":0"))
                contract=dict(data_provider="groww",exchange="NSE",segment="FNO",groww_symbol=symbol,
                               exchange_token="1" if opt=="PE" else str(ci+2),expiry=expiry,option_type=opt,
                               strike="24000",lot_size=10,tick_size="0.05")
                group["legs"][lid]=dict(trade_key=key,side=side,quantity=10,contract=contract,signal_minute=self.entry)
                self.state["legs"].append(dict(leg_id=lid,entry_side=side,entry_quantity=10,closed_quantity=0,
                    remaining_quantity=10,remaining_cost="1000",average_entry_price="100",target_progress={},
                    exit_attempts=[],pending_bindings=[],contract_identity=dict(contract,trading_symbol=symbol[4:])))
                self.state["markers"].append(dict(leg_id=lid,kind="entry",timestamp=self.date+"T09:16:30+05:30",
                                                 quantity=10,premium="100"))
                px=105. if opt=="CE" else 100.
                self.samples[("NSE",symbol)]=[(m,px,px,px,px,1) for m in (self.entry+1,self.entry+2)]
            self.groups.append(group)
        self.snapshot=dict(source="live_observation_only",session_day=self.date,
                           _multicase_observation_only=True,_confirmed_case_groups=self.groups)
        self.run_row=dict(snapshot=self.snapshot,execution_account_id=self.account,strategy_id=self.strategy,
                          strategy_revision=self.revision)

    @staticmethod
    def digest(s):
        return hashlib.sha256(json.dumps(s,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

    def scope(self,c,owner,run,settings):
        self.assertEqual((owner,run),(self.owner,self.run))
        if self.digest(settings)!=self.revision:raise ValueError("strategy revision mismatch")
        self.assertEqual(settings,self.settings) # never filtered or re-hashed per case
        self.state["confirmed_case_groups"]=[dict(case_index=g["case_index"],strategy_id=g["strategy_id"],
            strategy_revision=g["strategy_revision"],legs=[l for l in self.state["legs"] if l["leg_id"] in g["legs"]],
            markers=[m for m in self.state["markers"] if m["leg_id"] in g["legs"]]) for g in self.groups]
        return self.state

    def review(self,settings=None):
        with patch.object(ledger,"_confirmed_review_state",side_effect=self.scope), \
             patch.object(ledger,"_live_run",return_value=self.run_row), \
             patch.object(ledger,"_confirmed_observations_at",return_value=True):
            return ledger.review_multicase_observation_exits(None,self.owner,self.run,engine=gb,
                    settings=self.settings if settings is None else settings,samples=self.samples,now=self.now)

    def test_different_case_risk_uses_same_observed_prefix_without_candidates(self):
        result=self.review()
        self.assertEqual(result["state"],"multicase_observation_review")
        self.assertEqual(result["candidates"],[])
        self.assertFalse(result["execution_eligible"] or result["live_orders_enabled"])
        a,b=result["case_reviews"]
        self.assertEqual([a["case_index"],b["case_index"]],[0,2])
        self.assertEqual((a["state"],a["reason"],a["trigger_minute"]),
                         ("observed_case_exit_signal","Basket TP",self.entry+1))
        self.assertEqual(b["state"],"awaiting_basket_exit_signal")
        for case in (a,b):
            self.assertEqual(case["strategy_revision"],self.revision)
            self.assertEqual(case["candidates"],[])
            self.assertFalse(case["execution_eligible"] or case["live_orders_enabled"])
            for forbidden in ("legs","side","quantity","contract","model_threshold","price"):
                self.assertNotIn(forbidden,case)

    def test_case_journal_hash_binds_shared_review_fence_not_other_case_fills(self):
        from gb_backend.execution.multicase_review_journal import case_projection_digest
        self.review()  # populate the actual per-case projection in this fixture
        a,b=self.state["confirmed_case_groups"]
        digest=case_projection_digest(a,self.state)
        changed=deepcopy(self.state)
        changed["confirmed_case_groups"][1]["legs"][0]["remaining_quantity"]=1
        self.assertEqual(case_projection_digest(changed["confirmed_case_groups"][0],changed),digest)
        changed["basket_abort_requested"]=True
        self.assertNotEqual(case_projection_digest(changed["confirmed_case_groups"][0],changed),digest)

    def test_wrong_revision_and_pending_case_never_infer_fills(self):
        edited=deepcopy(self.settings);edited["cases"][0]["basket"]["mtm_tp"]=999
        with self.assertRaisesRegex(ValueError,"strategy revision mismatch"):
            self.review(edited)
        b_leg=next(x for x in self.state["legs"] if x["leg_id"] in self.groups[1]["legs"])
        b_leg["pending_bindings"]=["PENDING"]
        self.state["pending_bindings"]=["PENDING"]
        a,b=self.review()["case_reviews"]
        self.assertEqual(a["state"],"observed_case_exit_signal")
        self.assertEqual(b["state"],"pending_reconciliation")
        self.assertEqual(b["candidates"],[])

    def test_exact_single_case_exit_reuses_model_without_order_terms(self):
        # Keep original index 0, change only fixture saved settings and its
        # corresponding immutable pin to a single-leg case; B remains a basket.
        self.settings["cases"][0]=dict(on=True,name="A single",trigger="time",entry_time="09:16",
            action="BUY",opt="CE",entry=[],exit=[],sl=dict(mode="none"),tp=dict(mode="pct",val=4))
        self.revision=self.digest(self.settings)
        self.run_row["strategy_revision"]=self.revision
        for group in self.groups:group["strategy_revision"]=self.revision
        group=self.groups[0]
        old,pin=next((lid,p) for lid,p in group["legs"].items() if p["side"]=="buy")
        removed=next(lid for lid in group["legs"] if lid!=old)
        key=json.dumps(json.loads(pin["trade_key"])[:5],separators=(",",":"))
        lid=str(uuid5(self.run,key+":0"))
        group["legs"]={lid:dict(pin,trade_key=key)}
        self.state["legs"]=[dict(l,leg_id=lid) if l["leg_id"]==old else l
                            for l in self.state["legs"] if l["leg_id"]!=removed]
        self.state["markers"]=[dict(m,leg_id=lid) if m["leg_id"]==old else m
                               for m in self.state["markers"] if m["leg_id"]!=removed]
        a,b=self.review()["case_reviews"]
        self.assertEqual(a["state"],"observed_case_exit_signal",a)
        self.assertEqual(a["reason"],"Target (gap)",a)
        self.assertEqual(a["candidates"],[])
        self.assertNotIn("quantity",a)
        self.assertEqual(b["state"],"awaiting_basket_exit_signal")

    def test_existing_readonly_review_uses_groups_but_coordinator_never_does(self):
        from gb_backend.execution import confirmed_run_review as project
        from types import SimpleNamespace
        from unittest.mock import Mock
        with patch.object(ledger,"_confirmed_review_state",side_effect=self.scope), \
             patch.object(ledger,"_live_run",return_value=self.run_row), \
             patch.object(ledger,"_confirmed_observations_at",return_value=True), \
             patch.object(project,"q",return_value=SimpleNamespace(scalar=lambda:self.settings)), \
             patch.object(project,"confirmed_monitor",return_value={"fixture":True}):
            result=project.project_confirmed_review(None,self.owner,self.run,self.state,self.samples,self.now,engine=gb)
            self.assertEqual(result["case_reviews"][0]["state"],"observed_case_exit_signal")
            coord=Mock()
            denied=project.project_confirmed_review(None,self.owner,self.run,self.state,self.samples,self.now,
                                                   engine=gb,_coordinate=coord)
            self.assertEqual(denied["state"],"multicase_observation_only")
            self.assertEqual(denied["candidates"],[])
            coord.assert_not_called()
            stale=deepcopy(self.state);stale["legs"][0]["remaining_quantity"]=9
            result=project.project_confirmed_review(None,self.owner,self.run,stale,self.samples,self.now,engine=gb)
            self.assertEqual(result["state"],"review_evidence_unavailable")
            self.assertEqual(result["candidates"],[])

    def test_dynamic_and_conditional_scopes_remain_explicitly_unavailable(self):
        self.settings["cases"][0]["basket"]["adjust"]=True
        self.settings["cases"][2]["exit"]=[dict(on=True,l="close",op="above",r="number",num=24000)]
        self.revision=self.digest(self.settings);self.run_row["strategy_revision"]=self.revision
        for group in self.groups:group["strategy_revision"]=self.revision
        a,b=self.review()["case_reviews"]
        self.assertEqual(a["state"],"dynamic_case_review_unavailable")
        self.assertEqual(b["state"],"condition_exit_evidence_required")
        self.assertEqual(a["candidates"],[]);self.assertEqual(b["candidates"],[])
        self.state["multicase_observation_only"]=False
        with self.assertRaisesRegex(Denied,"multicase_observation_required"):self.review()

    def test_missing_source_and_corrupt_case_binding_fail_closed(self):
        self.samples.pop(("NSE","NSE-CE2"))
        a,b=self.review()["case_reviews"]
        self.assertEqual(a["state"],"observed_case_exit_signal")
        self.assertEqual(b["state"],"incomplete_basket_marks")
        self.groups[1]["case_index"]=0
        with self.assertRaises(ValueError):self.review()
