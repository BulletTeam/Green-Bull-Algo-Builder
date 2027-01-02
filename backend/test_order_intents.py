import unittest
from datetime import datetime,timezone
from order_intents import same_intent,public_intent

class Tests(unittest.TestCase):
    def test_cash_protection_preview_normalizes_without_changing_intent(self):
        from decimal import Decimal
        from desk_auth import Denied
        from gb_backend.workspace.execution import _protection_preview
        partial = dict(stop_loss="095.5500",target1="110.00",target2=None,
                       trail_distance="3.250",break_even_trigger="105.000")
        self.assertEqual(_protection_preview(partial,"buy",Decimal("100")),dict(
            stop_loss="95.55",target1="110",target2=None,trail_distance="3.25",break_even_trigger="105"))
        invalid = (dict(partial,stop_loss="100"),dict(partial,target1="99"),
                   dict(partial,target2="109"),dict(partial,target1=None,target2="120"),
                   dict(partial,trail_distance="100"),dict(partial,trail_distance="0"),
                   dict(partial,break_even_trigger="NaN"),dict(partial,stop_loss=95),
                   dict(partial,stop_loss="95.1234567"),dict(partial,stop_loss="1e1"),
                   dict(partial,target1="999999999999999"),dict(partial,execute=True),None)
        for fields in invalid:
            with self.subTest(fields=fields),self.assertRaisesRegex(Denied,"invalid_protection"):
                _protection_preview(fields,"buy",Decimal("100"))
        sell = dict(stop_loss="106",target1="95",target2="90",trail_distance="5",break_even_trigger="98")
        self.assertEqual(_protection_preview(sell,"sell",Decimal("100")),sell)
        for field,value in (("stop_loss","99"),("target1","101"),("target2","97"),("break_even_trigger","100")):
            with self.subTest(field=field),self.assertRaisesRegex(Denied,"invalid_protection"):
                _protection_preview(dict(sell,**{field:value}),"sell",Decimal("100"))

    def test_canonical_retry_and_changed_payload(self):
        row=dict(account_id="a",symbol="TEST",exchange="NSE",side="buy",quantity=2,limit_price="1.250000")
        self.assertTrue(same_intent(row,{**row,"limit_price":"1.25"}))
        self.assertFalse(same_intent(row,{**row,"quantity":3}))
        self.assertFalse(same_intent(row,{**row,"account_id":"b"}))
    def test_record_is_not_executable(self):
        row=dict(request_id="r",account_id="a",symbol="TEST",exchange="NSE",side="buy",quantity=2,
                 limit_price="1.25",safety_at_record={"execution_eligible":False},created_at=datetime.now(timezone.utc))
        result=public_intent(row)
        self.assertEqual(result["gross_value"],"2.50")
        self.assertEqual(result["state"],"recorded_not_sent")
        self.assertFalse(result["execution_eligible"])

    def test_mode_neutral_execution_reducer_matches_paper(self):
        from types import SimpleNamespace
        from decimal import Decimal
        from order_intents import reduce_execution_transition,apply_order_transition
        intent=SimpleNamespace(quantity=3,side="buy",limit_price="100")
        common=dict(intent=intent,filled_quantity=0,filled_notional=Decimal(0),version=0)
        paper=dict(common,state="simulated_accepted",execution_mode="paper")
        neutral=dict(common,state="accepted")
        for kind,qty,price in [("fill",1,"99"),("unknown",0,None),
                               ("reconcile_fill",1,"100"),("confirm_open",0,None),
                               ("fill",1,"98")]:
            event=SimpleNamespace(kind=kind,quantity=qty,price=price)
            paper=apply_order_transition(paper,event)
            neutral=reduce_execution_transition(neutral,event)
            self.assertEqual(paper["state"],"simulated_"+neutral["state"])
            for k in ("version","filled_quantity","filled_notional"):
                self.assertEqual(paper[k],neutral[k])
        self.assertEqual(neutral["filled_notional"],Decimal("297"))
        self.assertEqual(neutral["state"],"filled")
        with self.assertRaisesRegex(ValueError,"paper execution mode"):
            apply_order_transition(dict(common,state="simulated_accepted",execution_mode="live"),
                                   SimpleNamespace(kind="fill",quantity=1,price="100"))
        self.assertNotIn("execution_eligible",neutral)

    def test_neutral_reducer_rejects_bad_fill(self):
        from types import SimpleNamespace
        from decimal import Decimal
        from order_intents import reduce_execution_transition
        r=dict(intent=SimpleNamespace(quantity=2,side="sell",limit_price="100"),
               state="accepted",filled_quantity=0,filled_notional=Decimal(0),version=0)
        for n,p in [(0,"100"),(3,"100"),(1,"99"),(1,"NaN")]:
            with self.assertRaises(ValueError):
                reduce_execution_transition(r,SimpleNamespace(kind="fill",quantity=n,price=p))
        self.assertEqual(r["filled_quantity"],0)


    def test_shared_position_accounting_buy_sell_partial_and_overexit(self):
        from decimal import Decimal
        from order_intents import apply_position_fill,position_totals
        for entry_side,exit_side,exit_price in [("buy","sell",110),("sell","buy",90)]:
            p=apply_position_fill(None,phase="entry",side=entry_side,quantity=2,notional=Decimal(198))
            p=apply_position_fill(p,phase="entry",side=entry_side,quantity=2,notional=Decimal(202))
            closed=apply_position_fill(p,phase="exit",side=exit_side,quantity=1,notional=Decimal(exit_price))
            totals=position_totals(closed)
            self.assertEqual(totals,dict(entry_quantity=4,remaining_quantity=3,closed_quantity=1,
                 average_entry_price=Decimal(100),remaining_cost=Decimal(300),realized_gross=Decimal(10)))
            self.assertEqual(p["remaining_quantity"],4)
            with self.assertRaisesRegex(ValueError,"over-exit"):
                apply_position_fill(closed,phase="exit",side=exit_side,quantity=4,notional=Decimal(400))
            with self.assertRaisesRegex(ValueError,"entry after"):
                apply_position_fill(closed,phase="entry",side=entry_side,quantity=1,notional=Decimal(100))
            flat=apply_position_fill(closed,phase="exit",side=exit_side,quantity=3,notional=Decimal(exit_price*3))
            self.assertEqual(position_totals(flat)["realized_gross"],Decimal(40))
            self.assertEqual(position_totals(flat)["remaining_quantity"],0)
        with self.assertRaisesRegex(ValueError,"exit without"):
            apply_position_fill(None,phase="exit",side="sell",quantity=1,notional=Decimal(100))


    def test_unknown_partial_cancel_reconcile_parity_and_terminal_fence(self):
        from decimal import Decimal
        from types import SimpleNamespace
        from order_intents import reduce_execution_transition,apply_order_transition
        intent=SimpleNamespace(quantity=5,side="sell",limit_price="100")
        base=dict(intent=intent,filled_quantity=0,filled_notional=Decimal(0),version=0)
        for apply,prefix in ((reduce_execution_transition,""),(apply_order_transition,"simulated_")):
            rec=dict(base,state=prefix+"accepted")
            for kind,quantity,price,state in (
                ("fill",2,"101","partially_filled"),("unknown",0,None,"unknown"),
                ("reconcile_fill",1,"102","unknown"),("confirm_cancelled",0,None,"cancelled")):
                rec=apply(rec,SimpleNamespace(kind=kind,quantity=quantity,price=price))
                self.assertEqual(rec["state"],prefix+state)
            self.assertEqual((rec["filled_quantity"],rec["filled_notional"],rec["version"]),
                             (3,Decimal("304"),4))
            for kind in ("fill","reconcile_fill","confirm_open","unknown","cancel"):
                with self.subTest(kind=kind,prefix=prefix),self.assertRaises(ValueError):
                    apply(rec,SimpleNamespace(kind=kind,quantity=1,price="102"))
            self.assertEqual(rec["filled_quantity"],3)

    def test_pending_and_wrong_side_exit_are_never_eligible(self):
        from order_intents import validate_confirmed_exit
        for side,quantity,pending in (("buy",1,False),("sell",6,False),("sell",1,True),
                                      ("sell",0,False),("sell",True,False)):
            with self.subTest(side=side,quantity=quantity,pending=pending),self.assertRaises(ValueError):
                validate_confirmed_exit("buy",5,side,quantity,pending=pending)


class LiveInitialCaseBindingTests(unittest.TestCase):
    def setUp(self):
        import json
        from uuid import uuid4,uuid5

        self.owner,self.run,self.account,self.strategy=(uuid4() for _ in range(4))
        self.revision="a"*64
        self.contract=dict(groww_symbol="NSE-FIXTURE",expiry="2026-12-10",option_type="CE",
                           strike="24000",lot_size=65,tick_size="0.05",exchange="NSE")
        trade_key=json.dumps([555,1,"BUY","NSE-FIXTURE","2026-12-10"],separators=(",",":"))
        self.leg=uuid5(self.run,trade_key+":0")
        self.binding=dict(version=1,owner_id=str(self.owner),run_id=str(self.run),
            account_id=str(self.account),strategy_id=str(self.strategy),strategy_revision=self.revision,
            case_index=1,legs={str(self.leg):dict(trade_key=trade_key,side="buy",quantity=65,
                                           contract=self.contract,signal_minute=555)})
        self.row=dict(execution_account_id=self.account,strategy_id=self.strategy,strategy_revision=self.revision,
            instrument="N50",execution_mode="live",status="interrupted",stop_requested=True,
            route_binding={"providers":{"execution_account_id":"groww"}},
            snapshot=dict(source="live_observation_only",_confirmed_case_binding=self.binding))

    def test_live_scope_reads_only_pinned_case_owner_and_revision(self):
        from unittest.mock import patch
        from uuid import uuid4
        from gb_backend.execution import pg_order_lifecycle as ledger

        with patch.object(ledger,"q") as q:
            q.return_value.mappings.return_value.first.return_value=self.row
            self.assertEqual(ledger._live_run(None,self.owner,self.run),self.row)
            for key in ("owner_id","run_id","account_id","strategy_id","strategy_revision","version","case_index"):
                saved=self.binding[key]
                self.binding[key]=True if key in ("version","case_index") else str(uuid4())
                with self.subTest(field=key),self.assertRaisesRegex(ValueError,"invalid confirmed case binding"):
                    ledger._live_run(None,self.owner,self.run)
                self.binding[key]=saved
            leg=self.binding["legs"][str(self.leg)]
            bad=leg.pop("trade_key")
            leg["trade_key"]=bad.replace('"BUY"','"SELL"')
            with self.assertRaisesRegex(ValueError,"invalid confirmed case leg"):
                ledger._live_run(None,self.owner,self.run)
            del self.row["snapshot"]["_confirmed_case_binding"]
            legacy=ledger._live_run(None,self.owner,self.run)
            self.assertNotIn("_confirmed_case_binding",legacy["snapshot"])

    def test_leg_scope_conflict_stops_before_fill_projection(self):
        from unittest.mock import patch
        from uuid import uuid4
        from gb_backend.execution import pg_order_lifecycle as ledger

        event=dict(leg_id=self.leg,event_index=0,original=dict(side="buy",quantity=65),
                   contract=dict(self.contract,strike="24100"),terms=None,provider=None,
                   attempt_id=uuid4(),target_tag=None,target_quantity=None,
                   version=None,observation=None,dispatch_claim=None,dispatch_outcome=None,local_retired_at=None)
        with patch.object(ledger,"_live_run",return_value=self.row),patch.object(ledger,"q") as q,                 patch("gb_backend.execution.order_intents.project_observed_basket",
                      return_value={"legs":[]}) as project:
            q.return_value.mappings.return_value.all.return_value=[event]
            with self.assertRaisesRegex(ValueError,"confirmed case attempt binding mismatch"):
                ledger.read_live_run_state(None,self.owner,self.run)
            project.assert_not_called()

    def test_existing_case_bound_run_can_be_registered_idempotently(self):
        from unittest.mock import patch
        from gb_backend.execution import pg_order_lifecycle as ledger

        route=dict(data_mode="own",data_account_id=str(self.account),backup_account_id=None,
            execution_account_id=str(self.account),revision=1,source_role="primary",scope="saved_default",
            live_orders_enabled=False,providers={"data_account_id":"groww","execution_account_id":"groww"})
        snap=dict(id=str(self.run),name="Fixture",execution_mode="live",source="live_observation_only",
                  session_day="2026-12-10",live_orders_enabled=False,execution_eligible=False)
        prior=dict(self.row,dataset_digest="0"*64,route_binding=route,
                   snapshot=dict(snap,_confirmed_case_binding=self.binding))
        with patch.object(ledger,"q") as q:
            q.return_value.scalar.return_value="groww"
            q.return_value.mappings.return_value.first.return_value=prior
            result=ledger.register_live_observation_run(None,self.owner,self.run,strategy_id=self.strategy,
                strategy_revision=self.revision,dataset_digest="0"*64,instrument="N50",name="Fixture",
                route=route,session_day="2026-12-10")
            self.assertEqual(result,snap)
            self.assertFalse(any("INSERT" in call.args[1] for call in q.call_args_list))

    def test_basket_pin_requires_complete_distinct_model_indices(self):
        import json
        from uuid import uuid5
        from gb_backend.execution import pg_order_lifecycle as ledger
        self.binding["legs"]={}
        def add(index,symbol):
            key=json.dumps([555,1,"BUY",symbol,"2026-12-10","basket",555,index],separators=(",",":"))
            lid=str(uuid5(self.run,key+":0"))
            self.binding["legs"][lid]=dict(trade_key=key,side="buy",quantity=65,
                contract=dict(self.contract,groww_symbol=symbol),signal_minute=555)
            return lid
        add(0,"NSE-A");bad=add(0,"NSE-B")
        with self.assertRaisesRegex(ValueError,"invalid confirmed case leg indices"):
            ledger._require_pinned_case_scope(self.row["snapshot"],self.owner,self.run,self.account,self.strategy,self.revision)
        del self.binding["legs"][bad]
        add(1,"NSE-B")
        ledger._require_pinned_case_scope(self.row["snapshot"],self.owner,self.run,self.account,self.strategy,self.revision)
