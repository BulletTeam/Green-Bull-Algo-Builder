"""Model normalization: stable event IDs, exact contract, no MTM-as-fill."""
from datetime import date
from uuid import uuid4
import unittest
import copy
from unittest.mock import MagicMock, patch
from decimal import Decimal
from gb_backend.execution.strategy_model_orders import model_orders, commit_model_orders, verify_model_checkpoint

class ModelOrders(unittest.TestCase):
    def setUp(self):
        self.start=(date(2026,12,3)-date(1970,1,1)).days*1440+556
        self.run=uuid4()
        self.contracts=[dict(expiry="2026-12-10",option_type="CE",strike="24000",
                             lot_size=65,tick_size="0.05",groww_symbol="NSE-FIXTURE-CE",exchange_token="100")]
        self.t={"date":"2026-12-03","case_index":0,"side":"BUY CE 24000","expiry":"2026-12-10",
                "option_type":"CE","option_strike":24000,"entry_minute":self.start,"in":"09:16",
                "qty":130,"lot_size":65,"entry":100.5,"open":True,"rem":1,
                "exit_details":[dict(kind="exit",minute=self.start+1,quantity=65,price=104.5),
                                dict(kind="mark",minute=self.start+1,quantity=65,price=103)]}
        self.s=dict(now=self.start+2,execution_started_minute=self.start,closed=[],today=[self.t])

    def plan(self):return model_orders(self.run,self.s,self.contracts,"NSE")

    def test_entry_partial_and_mark(self):
        first=self.plan()
        self.assertEqual([r["event"]["phase"] for r in first.values()],["entry","partial"])
        self.assertEqual([r["side"] for r in first.values()],["buy","sell"])
        self.t["exit_details"][-1]["price"]=108
        self.assertEqual(first,self.plan())
        self.t["exit_details"][-1].update(kind="exit",price=108)
        self.t["open"]=False
        final=self.plan()
        self.assertEqual(len(final),3)
        self.assertTrue(first.keys()<=final.keys())

    def test_remaining_position_uses_reconciled_fill_not_mark(self):
        c=MagicMock()
        c.execute.return_value.mappings.return_value.all.return_value=[]
        def filled(_c,_owner,event):
            return {"state":"simulated_filled","filled_quantity":event.quantity,
                    "filled_notional":str(Decimal(event.price)*event.quantity),
                    "request_id":str(event.request_id),"account_id":str(event.account),
                    "remaining_quantity":0,"execution_mode":"paper",
                    "synthetic_only":True,"execution_eligible":False,"live_orders_enabled":False}
        module="gb_backend.execution.strategy_model_orders"
        with patch(module+".begin_paper_intent",return_value={"state":"simulated_accepted"}), \
             patch(module+".record_paper_event",side_effect=filled):
            summary=commit_model_orders(c,uuid4(),self.run,uuid4(),
                {"execution_started_minute":self.start},self.s,self.contracts,"NSE")
        self.assertEqual(summary["open_legs"],[dict(act="BUY",opt="CE",strike=24000.,
            expiry="2026-12-10",qty=65,lot_size=65,premium=100.5)])

        markers=summary["committed_markers"]
        self.assertEqual([m["kind"] for m in markers],["entry","partial"])
        self.assertEqual([m["quantity"] for m in markers],[130,65])
        self.assertEqual([m["premium"] for m in markers],[100.5,104.5])
        self.assertEqual({m["id"] for m in markers},{str(k) for k in self.plan()})
        # The owner-scoped chart consumes committed evidence, not the mutable
        # model trade list. Invalid evidence must not fall back to model markers.
        from gb_backend.strategy.pg_paper_checkpoints import checkpoint_chart
        snapshot=dict(self.s,id=str(self.run),execution_mode="paper",execution_evidence=summary)
        row=dict(snapshot=snapshot,execution_mode="paper",instrument="N50",
                 route_binding={},status="running",version=1)
        snapshot["today"]=[]
        chart=checkpoint_chart(row,self.run)
        self.assertEqual(chart["marker_source"],"paper_model_ledger")
        self.assertEqual([m["quantity"] for m in chart["markers"]],[130,65])
        snapshot["today"]=[self.t]
        markers[1]["id"]=markers[0]["id"]
        chart=checkpoint_chart(row,self.run)
        self.assertEqual(chart["marker_source"],"unavailable")
        self.assertEqual(chart["markers"],[])
        del summary["committed_markers"]
        chart=checkpoint_chart(row,self.run)
        self.assertEqual(chart["marker_source"],"legacy_model_snapshot")
        self.assertEqual(len(chart["markers"]),2)

    def test_reject_retroactive_or_wrong_contract(self):
        self.s["execution_started_minute"]+=1
        with self.assertRaises(ValueError):self.plan()
        self.s["execution_started_minute"]-=1
        self.contracts[0]["option_type"]="PE"
        with self.assertRaises(ValueError):self.plan()

    def test_model_refuses_expired_exact_mapping_at_ledger_boundary(self):
        # A stale saved catalog could still contain an exact matching token.
        # Neither its entry nor its partial exit may become simulated fills.
        self.contracts[0]["expiry"]=self.t["expiry"]="2026-12-02"
        with self.assertRaisesRegex(ValueError,"expired model contract"):
            self.plan()
        # Same-day expiry is valid; skip-expiry-day is evaluator policy,
        # not a ledger assumption.
        self.contracts[0]["expiry"]=self.t["expiry"]="2026-12-03"
        order_plan=self.plan()
        self.assertEqual(len(order_plan),2)
        self.assertTrue(all(r["contract"]["expiry"]=="2026-12-03"
                            for r in order_plan.values()))

    def test_mark_quantity_and_current_minute_rejected(self):
        self.t["exit_details"][-1]["quantity"]=130
        with self.assertRaises(ValueError):self.plan()
        self.t["exit_details"][-1]["quantity"]=65
        self.t["exit_details"][0]["minute"]=self.s["now"]
        with self.assertRaises(ValueError):self.plan()


    def test_unobserved_marks_and_reused_contract_tokens_fail_closed(self):
        mark=self.t["exit_details"][-1]
        for minute in (self.start,self.s["now"],None):
            mark["minute"]=minute
            with self.subTest(minute=minute),self.assertRaisesRegex(ValueError,"open model mark"):
                self.plan()
        mark["minute"]=self.start+1
        self.contracts.append(dict(self.contracts[0],option_type="PE",groww_symbol="NSE-FIXTURE-PE"))
        with self.assertRaisesRegex(ValueError,"ambiguous contract"):self.plan()
        self.contracts.pop()
        self.t["entry"]="1e-100"
        with self.assertRaisesRegex(ValueError,"invalid model number"):self.plan()

    def test_basket_two_sides_and_independent_exits(self):
        self.contracts.append(dict(self.contracts[0],option_type="PE",groww_symbol="NSE-FIXTURE-PE",exchange_token="101"))
        legs=[dict(act="SELL",opt=typ,strike=24000,expiry="2026-12-10",qty=65,lots=1,lot_size=65,
                   in_="09:16",entry_minute=self.start,exit_minute=self.start+1,entry=100,
                   exit=90,exit_is_mark=(typ=="PE"),why="Square-off" if typ=="PE" else "Leg TP")
              for typ in ("CE","PE")]
        for lg in legs:lg["in"]=lg.pop("in_")
        basket=dict(basket=True,date="2026-12-03",case_index=0,entry_minute=self.start,
                    open=True,legs=legs)
        self.s["today"]=[basket]
        first=self.plan()
        self.assertEqual(len(first),3)
        self.assertEqual({r["contract"]["option_type"] for r in first.values()},{"CE","PE"})
        self.assertEqual(sum(r["side"]=="sell" for r in first.values()),2)
        legs[1].update(exit_is_mark=False,exit=85)
        basket["open"]=False
        final=self.plan()
        self.assertEqual(len(final),4)
        self.assertTrue(first.keys()<=final.keys())
        self.assertEqual({r["event"]["basket_leg_index"] for r in final.values()},{0,1})
        self.assertEqual(sum(r["side"]=="buy" for r in final.values()),2)

    def test_basket_partial_exit_uses_same_order_evidence(self):
        self.contracts.append(dict(self.contracts[0],option_type="PE",groww_symbol="NSE-FIXTURE-PE",exchange_token="101"))
        legs=[]
        for typ in ("CE","PE"):
            legs.append(dict(act="BUY",opt=typ,strike=24000,expiry="2026-12-10",
                qty=130,lots=2,lot_size=65,entry_minute=self.start,entry=100,
                exit_minute=self.start+1,exit=105,exit_is_mark=True,why="OPEN",
                rem=1 if typ=="CE" else 2,
                exit_details=([dict(kind="exit",minute=self.start+1,quantity=65,price=104)]
                              if typ=="CE" else [])+
                             [dict(kind="mark",minute=self.start+1,quantity=65 if typ=="CE" else 130,price=105)],
                **{"in":"09:16"}))
        self.s["today"]=[dict(basket=True,date="2026-12-03",case_index=0,
                             entry_minute=self.start,open=True,legs=legs)]
        first=self.plan()
        self.assertEqual([d["event"]["phase"] for d in first.values()],["entry","partial","entry"])
        legs[0]["exit_details"][-1]["price"]=110
        self.assertEqual(first,self.plan())
        legs[0]["rem"]=2
        with self.assertRaisesRegex(ValueError,"remaining quantity mismatch"):self.plan()
        legs[0]["rem"]=1
        legs[0]["exit_details"][-1].update(kind="exit",price=110)
        legs[0].update(rem=0,exit_is_mark=False)
        final=self.plan()
        self.assertTrue(first.keys()<=final.keys())
        self.assertEqual(len(final),4)

    def test_cross_expiry_roll_keeps_old_fills_stable_and_requires_exact_lineage(self):
        self.contracts.extend([
            dict(self.contracts[0],option_type="PE",expiry="2026-12-17",
                 groww_symbol="NSE-FIXTURE-PE",exchange_token="101"),
            dict(self.contracts[0],strike="24100",expiry="2026-12-17",
                 groww_symbol="NSE-FIXTURE-ROLL",exchange_token="102")])
        def leg(act,opt,strike,expiry,offset,qty,closed,reason):
            entry=self.start+offset
            return dict(act=act,opt=opt,strike=strike,expiry=expiry,qty=qty,lots=qty//65,
                        lot_size=65,entry_minute=entry,entry=100,
                        exit_minute=entry+1,exit=105,exit_is_mark=not closed,why=reason,
                        **{"in":f"09:{16+offset:02d}"})
        a=leg("SELL","CE",24000,"2026-12-10",0,65,True,"Adjust (roll)")
        b=leg("BUY","PE",24000,"2026-12-17",0,130,False,"OPEN")
        c=leg("SELL","CE",24100,"2026-12-17",2,65,False,"OPEN")
        basket=dict(basket=True,date="2026-12-03",case_index=0,entry_minute=self.start,
                    open=True,legs=[a,b])
        self.s.update(now=self.start+4,today=[basket])
        before=self.plan()
        basket["legs"].append(c)
        after=self.plan()
        self.assertEqual({k:after[k] for k in before},before)
        added=[v for k,v in after.items() if k not in before]
        self.assertEqual(len(added),1)
        self.assertEqual((added[0]["contract"]["expiry"],added[0]["event"]["phase"],added[0]["side"]),
                         ("2026-12-17","entry","sell"))
        basket["entry_minute"]=self.start+1
        with self.assertRaisesRegex(ValueError,"invalid basket lineage"):self.plan()

    def test_recovery_reconciles_open_runner_without_replaying_prior_fills(self):
        owner,account=uuid4(),uuid4()
        module="gb_backend.execution.strategy_model_orders"
        c=MagicMock()
        c.execute.return_value.mappings.return_value.all.return_value=[]
        states={}
        def filled(_c,_owner,event):
            state={"state":"simulated_filled","filled_quantity":event.quantity,
                   "filled_notional":str(Decimal(event.price)*event.quantity),
                   "request_id":str(event.request_id),"account_id":str(account),
                   "remaining_quantity":0,"execution_mode":"paper",
                   "synthetic_only":True,"execution_eligible":False,"live_orders_enabled":False}
            states[event.request_id]=state
            return state
        with patch(module+".begin_paper_intent",return_value={"state":"simulated_accepted"}), \
             patch(module+".record_paper_event",side_effect=filled):
            summary=commit_model_orders(c,owner,self.run,account,
                 {"execution_started_minute":self.start},self.s,self.contracts,"NSE")
        self.s["execution_evidence"]=summary
        rows=[dict(request_id=rid,account_id=account,segment="FNO",symbol=d["contract"]["groww_symbol"],
                   exchange="NSE",side=d["side"],quantity=d["quantity"],limit_price=Decimal(d["price"]),
                   contract_identity=d["contract"],model_event=d["event"]) for rid,d in self.plan().items()]
        c.reset_mock()
        c.execute.return_value.mappings.return_value.all.return_value=rows
        with patch(module+".read_paper_intent",side_effect=lambda _c,_o,rid:states[rid]), \
             patch(module+".begin_paper_intent") as begin, patch(module+".record_paper_event") as fill:
            verified=verify_model_checkpoint(c,owner,self.run,account,self.s,self.contracts,"NSE")
            self.assertEqual(verified,summary)
            self.assertEqual(verified["open_legs"][0]["qty"],65)
            begin.assert_not_called();fill.assert_not_called()
            self.assertFalse(any("INSERT" in str(call.args[0]) for call in c.execute.call_args_list))
            # Missing historical evidence cannot be repaired by a new simulated fill.
            c.execute.return_value.mappings.return_value.all.return_value=rows[:-1]
            with self.assertRaisesRegex(ValueError,"missing an order"):
                verify_model_checkpoint(c,owner,self.run,account,self.s,self.contracts,"NSE")
            c.execute.return_value.mappings.return_value.all.return_value=rows
            tampered=copy.deepcopy(self.s)
            tampered["execution_evidence"]["open_legs"][0]["qty"]=130
            with self.assertRaisesRegex(ValueError,"position or marker"):
                verify_model_checkpoint(c,owner,self.run,account,tampered,self.contracts,"NSE")
            rid=rows[0]["request_id"];states[rid]["synthetic_only"]=False
            with self.assertRaisesRegex(ValueError,"scope or provenance"):
                verify_model_checkpoint(c,owner,self.run,account,self.s,self.contracts,"NSE")
            states[rid]["synthetic_only"]=True
            begin.assert_not_called();fill.assert_not_called()

        # After a verified recovery, only the next new exit is committed;
        # prior entry/partial event IDs and quantities are unchanged.
        candidate=copy.deepcopy(self.s)
        candidate["now"]+=1
        candidate["today"][0]["open"]=False
        candidate["today"][0]["rem"]=0
        candidate["today"][0]["exit_details"][-1].update(kind="exit",minute=self.start+2,price=110)
        # A normal tick must refuse invalid provenance before committing
        # the next exit even when numerical fill totals are correct.
        rid=rows[0]["request_id"]
        for field,bad in (("execution_mode","live"),("synthetic_only",False),
                          ("execution_eligible",True),("live_orders_enabled",True),
                          ("request_id",str(uuid4())),("account_id",str(uuid4())),
                          ("remaining_quantity",False),("filled_quantity",True)):
            original=states[rid][field]
            states[rid][field]=bad
            with patch(module+".read_paper_intent",side_effect=lambda _c,_o,rid:states[rid]), \
                 patch(module+".begin_paper_intent") as begin, \
                 patch(module+".record_paper_event") as fill:
                with self.subTest(field=field), self.assertRaisesRegex(ValueError,"scope or provenance"):
                    commit_model_orders(c,owner,self.run,account,self.s,candidate,self.contracts,"NSE")
                begin.assert_not_called();fill.assert_not_called()
            states[rid][field]=original
        with patch(module+".read_paper_intent",side_effect=lambda _c,_o,rid:states[rid]), \
             patch(module+".begin_paper_intent",return_value={"state":"simulated_accepted"}) as begin, \
             patch(module+".record_paper_event",side_effect=filled) as fill:
            final=commit_model_orders(c,owner,self.run,account,self.s,candidate,self.contracts,"NSE")
        self.assertEqual(final["open_legs"],[])
        self.assertEqual(final["committed_orders"],3)
        self.assertEqual(final["committed_markers"][:2],summary["committed_markers"])
        begin.assert_called_once();fill.assert_called_once()

    def test_postgres_claim_open_runner_then_exactly_once_exit(self):
        """Real checkpoint + model ledger logic; a disposable simulated SQL boundary."""
        from contextlib import contextmanager
        from types import SimpleNamespace
        from gb_backend.strategy.pg_paper_checkpoints import PgPaperCheckpoints
        from desk_auth import Denied
        import json

        owner,account=uuid4(),uuid4()
        route={"live_orders_enabled":False,"execution_account_id":str(account)}
        from gb_backend.strategy.setup_scan import engine_module
        from hashlib import sha256
        gb=engine_module()
        settings=gb.clean(gb.norm_settings(dict(general=dict(size_mode="fixed",lots=2))))
        settings["cases"][0].update(on=True,name="Recovery case")
        self.t["case"]="Recovery case"
        revision=sha256(json.dumps(settings,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        self.s.update(id=str(self.run),_uid=str(owner),execution_mode="paper",mode="live",
                      status="running",live_orders_enabled=False,
                      feed_binding={"owner":str(owner),"route":route},saved_strategy_revision="a"*64,
                      strategy_id=str(uuid4()),strategy_revision=revision,settings=settings,inst="N50",
                      replay_data_sha256="c"*64,feed_day=self.start//1440)
        module="gb_backend.execution.strategy_model_orders"
        c=MagicMock()
        c.execute.return_value.mappings.return_value.all.return_value=[]
        states={}
        def filled(_c,u,event):
            self.assertEqual(u,owner)
            self.assertEqual(event.account,account)
            state=dict(state="simulated_filled",filled_quantity=event.quantity,
                       filled_notional=str(Decimal(event.price)*event.quantity),
                       request_id=str(event.request_id),account_id=str(account),remaining_quantity=0,
                       execution_mode="paper",synthetic_only=True,execution_eligible=False,
                       live_orders_enabled=False)
            states[event.request_id]=state
            return state
        with patch(module+".begin_paper_intent",return_value={"state":"simulated_accepted"}), \
             patch(module+".record_paper_event",side_effect=filled):
            summary=commit_model_orders(c,owner,self.run,account,
                {"execution_started_minute":self.start},self.s,self.contracts,"NSE")
        self.assertEqual(summary["open_legs"][0]["qty"],65)
        self.s["execution_evidence"]=summary
        rows=[dict(request_id=rid,account_id=account,segment="FNO",symbol=d["contract"]["groww_symbol"],
                   exchange="NSE",side=d["side"],quantity=d["quantity"],limit_price=Decimal(d["price"]),
                   contract_identity=d["contract"],model_event=d["event"]) for rid,d in self.plan().items()]
        checkpoint=dict(snapshot=copy.deepcopy({k:v for k,v in self.s.items() if k!="_uid"}),
                        stop_requested=False,status="running",version=8,expired=True,
                        execution_mode="paper",route_binding=route,dataset_digest=self.s["replay_data_sha256"],
                        strategy_id=self.s["strategy_id"],strategy_revision=self.s["strategy_revision"],
                        instrument="N50")
        inserted=[]
        def execute(statement,params):
            sql=str(statement)
            result=MagicMock()
            if "pg_advisory_xact_lock" in sql:
                self.assertEqual(params["key"],"intent:"+str(owner))
            else:
                self.assertEqual(params["u"],owner)
                self.assertEqual(params.get("r",params.get("run")),self.run)
                if "SELECT" in sql and "gb_private.strategy_runs" in sql:
                    result.mappings.return_value.first.return_value=copy.deepcopy(checkpoint)
                elif "SELECT" in sql and "gb_private.order_intents" in sql:
                    result.mappings.return_value.all.return_value=copy.deepcopy(rows)
                elif "INSERT INTO gb_private.order_intents" in sql:
                    self.assertEqual(params["a"],account)
                    self.assertNotIn(params["id"],states)
                    inserted.append(params["id"])
                elif "UPDATE gb_private.strategy_runs" in sql:
                    self.assertEqual(params["v"],checkpoint["version"])
                    if "snapshot" in params:
                        checkpoint["snapshot"]=json.loads(params["snapshot"])
                    else:
                        self.assertTrue(checkpoint["expired"])
                        checkpoint["expired"]=False
                    checkpoint["version"]+=1
                    result.scalar.return_value=checkpoint["version"]
                else:
                    self.fail("unexpected SQL: "+sql)
            return result
        c.execute.side_effect=execute
        @contextmanager
        def transaction(u):
            self.assertEqual(u,owner)
            yield c
        auth=SimpleNamespace(paper_worker_workspace=transaction,
                             workspaces=SimpleNamespace(workspace=transaction))
        store=PgPaperCheckpoints(auth,owner,route)
        wrong=copy.deepcopy(self.s);wrong["_uid"]=str(uuid4())
        with self.assertRaisesRegex(ValueError,"scope mismatch"):
            store.claim_recovery(wrong,8)
        # An ambiguous synthetic legacy fixture without its immutable
        # settings is now denied before any version claim; known fixed
        # settings preserve the established exactly-once exit test below.
        missing=checkpoint["snapshot"].pop("settings")
        with self.assertRaisesRegex(Denied,"paper_model_revision_incompatible"):
            store.claim_recovery(self.s,8)
        self.assertEqual(checkpoint["version"],8)
        checkpoint["snapshot"]["settings"]=missing
        store.claim_recovery(self.s,8)
        self.assertEqual(store.version,9)
        self.assertTrue(store.recovery_pending)
        with self.assertRaisesRegex(Denied,"recovery_not_available"):
            PgPaperCheckpoints(auth,owner,route).claim_recovery(self.s,8)
        candidate=copy.deepcopy(self.s)
        candidate["now"]+=1
        candidate["today"][0].update(open=False,rem=0)
        candidate["today"][0]["exit_details"][-1].update(kind="exit",minute=self.start+2,price=110)
        lost=rows.pop()
        with patch(module+".read_paper_intent",side_effect=lambda _c,_o,rid:states[rid]), \
             patch(module+".begin_paper_intent") as begin, patch(module+".record_paper_event") as fill:
            with self.assertRaisesRegex(ValueError,"missing an order"):
                store.save(candidate,model_contracts=self.contracts,exchange="NSE")
            self.assertEqual((store.version,checkpoint["version"]),(9,9))
            self.assertTrue(store.recovery_pending)
            self.assertEqual(inserted,[])
            begin.assert_not_called();fill.assert_not_called()
        rows.append(lost)
        with patch(module+".read_paper_intent",side_effect=lambda _c,_o,rid:states[rid]), \
             patch(module+".begin_paper_intent",return_value={"state":"simulated_accepted"}) as begin, \
             patch(module+".record_paper_event",side_effect=filled) as fill:
            store.save(candidate,model_contracts=self.contracts,exchange="NSE")
            begin.assert_called_once();fill.assert_called_once()
        self.assertEqual(len(inserted),1)
        self.assertEqual(len(states),3)
        self.assertEqual((store.version,checkpoint["version"]),(10,10))
        self.assertFalse(store.recovery_pending)
        final=candidate["execution_evidence"]
        self.assertEqual(final["committed_markers"][:2],summary["committed_markers"])
        self.assertEqual(final["open_legs"],[])
        self.assertEqual(final["committed_orders"],3)
        self.assertEqual(candidate["checkpoint_reconciliation"],
                         {"state":"verified_model_ledger","claimed_version":9,"execution_eligible":False})
        self.assertEqual(checkpoint["snapshot"]["execution_evidence"],final)

    def test_uninitialized_recovery_rejects_unexpected_order_or_open_position(self):
        c=MagicMock()
        owner,account=uuid4(),uuid4()
        initial=dict(now=0,execution_started_minute=self.start,closed=[],today=[],open=None)
        c.execute.return_value.scalar.return_value=None
        self.assertIsNone(verify_model_checkpoint(c,owner,self.run,account,initial,self.contracts,"NSE"))
        c.execute.return_value.scalar.return_value=1
        with self.assertRaisesRegex(ValueError,"uninitialized run"):
            verify_model_checkpoint(c,owner,self.run,account,initial,self.contracts,"NSE")
        c.execute.return_value.scalar.return_value=None
        initial["today"]=[self.t]
        with self.assertRaisesRegex(ValueError,"uninitialized run"):
            verify_model_checkpoint(c,owner,self.run,account,initial,self.contracts,"NSE")
