"""Shared basket risk decisions applied to scoped actual-fill evidence."""
import hashlib
import json
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"builder"))
sys.path.insert(0,str(ROOT/"backend"))
import algo_builder as gb
from groww_paper_candles import IST
from gb_backend.execution import pg_order_lifecycle as ledger


class ConfirmedBasketReviewTests(unittest.TestCase):
    def setUp(self):
        self.owner,self.run,self.short,self.long=(uuid4() for _ in range(4))
        self.entry=datetime(2026,12,3,10,0,tzinfo=IST)
        self.now=self.entry+timedelta(minutes=3)
        self.observed_at=None
        self.revision_override=None
        minute=(self.entry.date()-date(1970,1,1)).days*1440+600
        self.settings=dict(general=dict(tf=1,lots=1,size_mode="fixed"),
            cases=[dict(on=True,entry=[],exit=[],basket=dict(lock_at=200,lock_to=100),
                legs=[dict(action="BUY",opt="PE",sl=dict(mode="none"),tp=dict(mode="none")),
                      dict(action="SELL",opt="CE",sl=dict(mode="none"),tp=dict(mode="none"))])])
        def leg(lid,side,opt,cost):
            return dict(leg_id=str(lid),entry_side=side,remaining_quantity=10,entry_quantity=10,
                closed_quantity=0,remaining_cost=str(cost),contract_identity=dict(
                    exchange="NSE",groww_symbol="NSE-"+opt,option_type=opt,lot_size=10))
        self.state=dict(account_id=str(uuid4()),session_day="2026-12-03",pending_bindings=[],
            legs=[leg(self.short,"sell","CE",1000),leg(self.long,"buy","PE",500)],
            markers=[dict(leg_id=str(lid),kind="entry",timestamp=self.entry.isoformat(),quantity=10,premium=price)
                     for lid,price in ((self.short,"100"),(self.long,"50"))])
        self.bars=[(minute+1,{("NSE","CE"):80,("NSE","PE"):60}),
                   (minute+2,{("NSE","CE"):95,("NSE","PE"):55})]
        # The exact Groww contract key is required; use the persisted symbol.
        self.bars=[(m,{(exchange,"NSE-"+opt):v for (exchange,opt),v in prices.items()})
                   for m,prices in self.bars]

    def review(self,bars=None,spot_samples=None,leg_samples=None):
        digest=hashlib.sha256(json.dumps(self.settings,sort_keys=True,separators=(",",":"),
            allow_nan=False).encode()).hexdigest()
        def query(c,sql,**kw):
            return SimpleNamespace(scalar=lambda:self.revision_override or digest,scalars=lambda:
                SimpleNamespace(all=lambda:[(self.observed_at or self.now-timedelta(minutes=1)).isoformat()]))
        with patch.object(ledger,"_live_run"),patch.object(ledger,"q",side_effect=query), \
                patch.object(ledger,"read_live_run_state",return_value=self.state):
            return ledger.review_confirmed_basket_exit(None,self.owner,self.run,engine=gb,
                settings=self.settings,leg_ids=[self.long,self.short],
                bars=self.bars if bars is None else bars,now=self.now,spot_samples=spot_samples,leg_samples=leg_samples)

    def test_actual_profit_lock_returns_confirmed_close_candidates(self):
        result=self.review()
        self.assertEqual((result["state"],result["reason"],result["gross"],result["peak_gross"]),
            ("basket_exit_signal_review","Lock/Trail Profit","100","300"))
        self.assertEqual([(x["leg_id"],x["side"],x["quantity"]) for x in result["legs"]],
            [(str(self.short),"buy",10),(str(self.long),"sell",10)])
        self.assertFalse(result["execution_eligible"])
        self.assertFalse(result["live_orders_enabled"])

    def test_confirmed_profit_lock_stages_only_same_position_and_quantity(self):
        from gb_backend.execution import basket_close_coordination as coordination
        for leg in self.state["legs"]:
            ident=leg["contract_identity"]
            ident.update(trading_symbol=ident["groww_symbol"],segment="FNO")
            leg.update(exit_attempts=[],
                       contract=dict(symbol=ident["trading_symbol"],exchange="NSE",segment="FNO",product="MIS"))
        decision=self.review()
        self.assertEqual(decision["state"],"basket_exit_signal_review")
        self.assertEqual(decision["legs"][0]["leg_id"],str(self.short))
        candidate=decision["legs"][0]
        ev=dict(account_id=self.state["account_id"],contract=candidate["contract"],
                side=candidate["side"],quantity=candidate["quantity"],
                limit_price="95.05",observed_at=self.now)
        with patch.object(coordination,"stage_live_order_attempt",
                          side_effect=lambda *a,**k:dict(terms=a[6])) as stage:
            def reserve(evidence):
                return coordination._reserve_reviewed_exit(None,self.owner,self.run,self.state,
                    candidate,decision,self.now,evidence,{},namespace="basket-close")
            self.state["legs"][0]["remaining_quantity"]=5
            self.assertEqual(reserve(ev)["state"],"confirmed_exit_quantity_changed")
            self.state["legs"][0]["remaining_quantity"]=10
            self.assertEqual(reserve(dict(ev,observed_at=self.now-timedelta(seconds=8)))["state"],
                             "stale_or_mismatched_execution_limit")
            stage.assert_not_called()
            result=reserve(ev)
            self.assertEqual((result["state"],result["terms"]["limit_price"]),
                             ("reserved_for_review","95.05"))
            self.assertNotEqual(result["terms"]["limit_price"],decision["gross"])
            self.assertFalse(result["execution_eligible"])
            self.assertFalse(result["live_orders_enabled"])
            stage.assert_called_once()

    def test_missing_or_competing_evidence_blocks(self):
        self.assertEqual(self.review(self.bars[:1])["state"],"incomplete_basket_marks")
        self.state["pending_bindings"]=["pending"]
        self.assertEqual(self.review()["state"],"pending_reconciliation")
        self.state["pending_bindings"]=[]
        self.settings["cases"][0]["legs"][0]["sl"]=dict(mode="pct",val=10)
        self.assertEqual(self.review()["state"],"complete_basket_leg_ohlc_required")
        # The new supported static-leg path requires full OHLC, not just closes.
        for leg in self.state["legs"]:
            leg.update(average_entry_price="100" if leg["entry_side"]=="sell" else "50",
                       exit_attempts=[],target_progress={})
        samples={key:[(m,prices[key],prices[key],prices[key],prices[key]) for m,prices in self.bars]
                 for key in self.bars[0][1]}
        samples[("NSE","NSE-PE")][0]=(self.bars[0][0],50,60,40,60)
        result=self.review(leg_samples=samples)
        self.assertEqual((result["state"],result["reason"]),("basket_exit_signal_review","Leg SL"))
        self.assertEqual(result["legs"][0]["leg_id"],str(self.long))
        invalid={k:list(v) for k,v in samples.items()}
        invalid[("NSE","NSE-PE")][0]=(self.bars[0][0],50,60,40,55)
        self.assertEqual(self.review(leg_samples=invalid)["state"],"basket_leg_close_series_mismatch")
        self.settings["cases"][0]["basket"].update(adjust=True)
        self.assertEqual(self.review(leg_samples=samples)["state"],"competing_basket_rules_require_replay")

    def test_whole_basket_spot_condition_and_risk_precedence(self):
        case=self.settings["cases"][0]
        case["basket"]={}
        case["exit"]=[dict(l="close",op="above",r="number",num=24010)]
        first=self.bars[0][0]
        day=first//1440*1440
        rows=[(m,p,p,p,p,None) for m in range(day+555,first+2)
              for p in (24020. if m==first-1 else 24000.,)]
        self.assertEqual(self.review()["state"],"condition_history_incomplete")
        r=self.review(spot_samples=rows)
        self.assertEqual((r["state"],r["reason"],r["trigger_minute"],r["condition_evidence"]),
                         ("basket_exit_signal_review","Signal Exit",first,"completed_session_bars"))
        self.assertEqual([x["leg_id"] for x in r["legs"]],[str(self.short),str(self.long)])
        self.assertFalse(r["execution_eligible"])
        self.assertEqual(self.review(spot_samples=rows[1:])["state"],"condition_history_incomplete")
        case["basket"]={"mtm_tp":20}
        self.assertEqual(self.review(spot_samples=rows)["reason"],"Basket TP")
        case["basket"]={}
        case["exit"][0]["num"]=25000
        self.assertEqual(self.review(spot_samples=rows)["state"],"awaiting_basket_exit_signal")
        case["exit"][0]["l"]="rsi"
        self.assertEqual(self.review(spot_samples=rows)["state"],"condition_source_requires_warmup")
        case["exit"][0]["l"]="close"
        self.settings["general"]["chart"]="prem"
        self.assertEqual(self.review(spot_samples=rows)["state"],"basket_premium_condition_mapping_unavailable")

    def test_shared_rule_precedence_and_trailing(self):
        self.assertEqual(gb.basket_mtm_exit_reason(-100,300,100,500,200,100,50,25),"Basket SL")
        self.assertEqual(gb.basket_mtm_exit_reason(500,500,100,500,200,100,50,25),"Basket TP")
        self.assertEqual(gb.basket_mtm_exit_reason(150,300,100,500,200,100,50,25),"Lock/Trail Profit")
        self.assertIsNone(gb.basket_mtm_exit_reason(151,300,100,500,200,100,50,25))

    def test_residual_after_verified_trigger_survives_price_recovery(self):
        self.now=self.entry+timedelta(minutes=5)
        minute=self.bars[0][0]
        self.bars.extend([(minute+2,{("NSE","NSE-CE"):80,("NSE","NSE-PE"):60}),
                          (minute+3,{("NSE","NSE-CE"):75,("NSE","NSE-PE"):70})])
        self.state["legs"][0].update(remaining_quantity=0,closed_quantity=10,remaining_cost="0")
        self.state["markers"].append(dict(leg_id=str(self.short),kind="exit",quantity=10,
            premium="95",timestamp=(self.entry+timedelta(minutes=3)).isoformat()))
        result=self.review()
        self.assertEqual((result["state"],result["reason"],result["trigger_minute"]),
                         ("basket_exit_signal_review","Lock/Trail Profit",minute+1))
        self.assertTrue(result["residual_review"])
        self.assertEqual([(x["leg_id"],x["quantity"]) for x in result["legs"]],[(str(self.long),10)])
        # An exit in the trigger candle is not proven to occur AFTER it.
        self.state["markers"][-1]["timestamp"]=(self.entry+timedelta(minutes=2)).isoformat()
        self.assertEqual(self.review()["state"],"basket_reduction_before_verified_trigger")

    def test_reduced_quantity_must_be_supported_by_actual_markers(self):
        self.state["legs"][0].update(remaining_quantity=0,closed_quantity=10,remaining_cost="0")
        self.assertEqual(self.review()["state"],"basket_fill_timeline_conflict")

    def test_shared_revision_and_evidence_gates(self):
        self.revision_override="0"*64
        with self.assertRaisesRegex(ValueError,"strategy revision mismatch"):
            self.review()
        self.revision_override=None
        self.observed_at=self.now+timedelta(seconds=1)
        self.assertEqual(self.review()["state"],"broker_evidence_after_review")

    def test_shared_normalization_restores_timeframe_on_error(self):
        previous=gb.BASE_TF
        with patch.object(gb,"norm_settings",side_effect=ValueError("invalid settings")):
            with self.assertRaisesRegex(ValueError,"invalid settings"):
                ledger._normalized_review_settings(gb,self.settings)
        self.assertEqual(gb.BASE_TF,previous)


    def test_confirmed_first_adjustment_uses_shared_trigger_and_risk_precedence(self):
        case=self.settings["cases"][0]
        case["legs"][0]["action"]="SELL"
        self.state["legs"][1]["entry_side"]="sell"
        case["basket"]=dict(adjust=True,adj_ratio=2,adj_delta=0,adj_max=1)
        minute=self.bars[0][0]
        self.bars=[(minute,{("NSE","NSE-CE"):100,("NSE","NSE-PE"):40}),
                   (minute+1,{("NSE","NSE-CE"):100,("NSE","NSE-PE"):40})]
        result=self.review()
        self.assertEqual(result["state"],"basket_adjustment_signal_review",result)
        self.assertEqual(result["adjustment_leg_id"],str(self.long))
        self.assertEqual(result["adjustment_quantity"],10)
        self.assertEqual(result["adjustment_target_premium"],100)
        self.assertEqual(result["trigger_minute"],minute)
        self.assertTrue(result["historical_trigger"])
        self.assertEqual(result["legs"],[])
        self.assertFalse(result["live_orders_enabled"])
        self.assertFalse(result["execution_eligible"])
        case["basket"]["mtm_tp"]=50
        self.assertEqual(self.review()["reason"],"Basket TP")
        case["basket"]["mtm_tp"]=0
        case["basket"]["adj_delta"]=0.2
        self.assertEqual(self.review()["state"],"adjustment_delta_evidence_required")
        case["basket"]["adj_delta"]=0
        case["entry_end"]="10:01"
        self.assertEqual(self.review()["state"],"awaiting_basket_exit_signal")
        case.pop("entry_end")
        self.state["legs"][0].update(remaining_quantity=0,closed_quantity=10,remaining_cost="0")
        self.state["markers"].append(dict(leg_id=str(self.short),kind="exit",quantity=10,
            premium="100",timestamp=(self.entry+timedelta(minutes=1)).isoformat()))
        self.assertEqual(self.review()["state"],"adjustment_fill_replay_required")


    def test_confirmed_delta_review_uses_actual_contracts_and_complete_spot(self):
        case=self.settings["cases"][0]
        case["legs"][0]["action"]="SELL"
        self.state["legs"][1]["entry_side"]="sell"
        for leg in self.state["legs"]:
            leg["contract_identity"].update(expiry="2026-12-10",strike="24000")
        case["basket"]=dict(adjust=True,adj_ratio=1,adj_delta=0.01,adj_max=1)
        minute=self.bars[0][0]
        day=minute//1440*1440
        self.bars=[(m,{("NSE","NSE-CE"):100,("NSE","NSE-PE"):100})
                   for m in (minute,minute+1)]
        rows=[(m,24000.,24001.,23999.,24000.,10) for m in range(day+555,minute+2)]
        self.assertEqual(self.review(spot_samples=rows[1:])["state"],"adjustment_delta_evidence_required")
        # Deterministic IV/Greek fixture verifies actual signed quantities and
        # that the existing shared engine, not a duplicate delta rule, decides.
        with patch.object(gb,"bs_iv",return_value=0.2),patch.object(gb,"bs_greeks",
                side_effect=lambda spot,strike,t,iv,opt:{"delta":0.6 if opt=="CE" else -0.4}):
            result=self.review(spot_samples=rows)
        self.assertEqual(result["state"],"basket_adjustment_signal_review",result)
        self.assertEqual(result["adjustment_quantity"],10)
        with patch.object(gb,"bs_iv",return_value=float("nan")):
            self.assertEqual(self.review(spot_samples=rows)["state"],"adjustment_delta_evidence_required")
        self.state["legs"][1]["contract_identity"]["expiry"]="2026-12-17"
        self.assertEqual(self.review(spot_samples=rows)["state"],"adjustment_delta_evidence_required")

    def test_shared_roll_choice_tie_break(self):
        self.assertIsNone(gb.basket_roll_choice([],100))
        self.assertEqual(gb.basket_roll_choice([(24100,None,110),(23900,None,90)],100)[0],23900)


    def test_replacement_review_uses_exact_next_open_and_existing_choice(self):
        from gb_backend.execution import confirmed_run_review as projection
        case=self.settings["cases"][0]
        case["legs"][0]["action"]="SELL"
        self.state["legs"][1]["entry_side"]="sell"
        case["basket"]=dict(adjust=True,adj_ratio=2,adj_delta=0,adj_max=1,adjust_search_steps=1)
        minute=self.bars[0][0];day=minute//1440*1440
        expiry=gb.day_int("2026-12-10")
        for leg in self.state["legs"]:
            leg["contract_identity"].update(expiry="2026-12-10",strike="24000")
        self.bars=[(m,{("NSE","NSE-CE"):100,("NSE","NSE-PE"):40})
                   for m in (minute,minute+1)]
        D=gb.Data()
        D.t=gb.np.arange(day+555,minute+2,dtype="int64")
        n=len(D.t);D.o=D.c=gb.np.full(n,24000.)
        D.base=1;D._strict_paper=True
        def series(price):
            x=gb.np.full(n,float(price))
            return D.t,x,x,x,x
        D.opt={(expiry,"CE",24000.):series(100),(expiry,"PE",24000.):series(40),
               (expiry,"PE",23900.):series(100),(expiry,"PE",24100.):series(150)}
        D.strikes={(expiry,"PE"):gb.np.array([23900.,24000.,24100.]),
                   (expiry,"CE"):gb.np.array([24000.])}
        D._basket_catalog_strikes=D.strikes.copy()
        D.opt_contract_lot={k:10 for k in D.opt}
        rows=[(int(m),24000.,24001.,23999.,24000.,10) for m in D.t]
        route={"scope":"fixture"}
        def run(**kw):
            def query(c,sql,**params):
                digest=hashlib.sha256(json.dumps(self.settings,sort_keys=True,
                    separators=(",",":"),allow_nan=False).encode()).hexdigest()
                return SimpleNamespace(scalar=lambda:digest,scalars=lambda:
                    SimpleNamespace(all=lambda:[(self.now-timedelta(minutes=1)).isoformat()]))
            args=dict(engine=gb,settings=self.settings,leg_ids=[self.long,self.short],
                bars=self.bars,now=self.now,spot_samples=rows,dataset=D,route=route)
            args.update(kw)
            with patch.object(ledger,"_live_run"),patch.object(ledger,"q",side_effect=query), \
                    patch.object(ledger,"read_live_run_state",return_value=self.state), \
                    patch.object(projection,"q",return_value=SimpleNamespace(scalar=lambda:route)):
                return projection.review_confirmed_basket_replacement(None,self.owner,self.run,**args)
        result=run()
        self.assertEqual(result["state"],"basket_replacement_model_review",result)
        self.assertEqual(result["replacement"],dict(expiry="2026-12-10",option_type="PE",
            strike=23900.,side="sell",lot_size=10))
        self.assertEqual(result["selection_minute"],minute+1)
        self.assertEqual(result["quantity"],10)
        self.assertFalse(result["live_orders_enabled"])
        self.assertNotIn("price",result["replacement"])
        self.assertEqual(run(route={})["state"],"route_binding_changed")
        self.assertEqual(run(spot_samples=rows[1:])["state"],"replacement_spot_history_incomplete")
        D.opt_contract_lot[(expiry,"PE",23900.)]=3
        self.assertEqual(run()["state"],"replacement_lot_mismatch")
        D.opt_contract_lot[(expiry,"PE",23900.)]=10
        D.opt.pop((expiry,"PE",24100.))
        self.assertEqual(run()["state"],"replacement_evidence_unavailable")


    def test_post_roll_delta_reuses_current_confirmed_contracts(self):
        from gb_backend.execution import basket_close_coordination as coord
        from decimal import Decimal
        replacement_id=str(uuid4())
        old_id=str(self.long);ce_id=str(self.short)
        original=self.entry
        filled=self.entry+timedelta(minutes=3,seconds=4)
        self.now=self.entry+timedelta(minutes=6)
        case=self.settings["cases"][0]
        case["legs"][0]["action"]="SELL"
        case["basket"]=dict(adjust=True,adj_ratio=1,adj_delta=0.01,adj_max=2)
        old=self.state["legs"][1]
        old.update(entry_side="sell",remaining_quantity=0,closed_quantity=10,
                   remaining_cost="0",realized_gross="100",exit_attempts=[{}])
        ce=self.state["legs"][0]
        ce.update(exit_attempts=[],realized_gross="0")
        new=dict(old,leg_id=replacement_id,remaining_quantity=10,closed_quantity=0,
                 remaining_cost="1000",realized_gross="0",exit_attempts=[],
                 contract_identity=dict(old["contract_identity"],groww_symbol="NSE-NEWPE"))
        for leg in (ce,old,new):
            leg["contract_identity"].update(expiry="2026-12-10",strike="24000")
        new["contract_identity"]["strike"]="23900"
        self.state["legs"].append(new)
        self.state["markers"]=[dict(leg_id=ce_id,kind="entry",timestamp=original.isoformat(),quantity=10,premium="100"),
            dict(leg_id=old_id,kind="entry",timestamp=original.isoformat(),quantity=10,premium="50"),
            dict(leg_id=old_id,kind="exit",timestamp=(filled-timedelta(seconds=2)).isoformat(),quantity=10,premium="40"),
            dict(leg_id=replacement_id,kind="entry",timestamp=filled.isoformat(),quantity=10,premium="100")]
        self.state["recorded_attempts"]=4
        day=(original.date()-date(1970,1,1)).days*1440
        rows=[(m,24000.,24001.,23999.,24000.,10) for m in range(day+555,day+606)]
        marks=[(m,{("NSE","NSE-CE"):100,("NSE","NSE-NEWPE"):100}) for m in (day+604,day+605)]
        prefix=({ce_id,old_id},{ce_id,old_id,replacement_id},{old_id},original,filled)
        def review(samples):
            with patch.object(coord,"_live_run",return_value={"snapshot":{"_first_basket_roll":{"fixture":True}}}), \
                    patch.object(coord,"_confirmed_review_state",return_value=self.state), \
                    patch.object(coord,"_roll_history",return_value=prefix), \
                    patch.object(coord,"_confirmed_observations_at",return_value=True):
                return coord.review_post_roll_exit(None,self.owner,self.run,engine=gb,
                    settings=self.settings,bars=marks,now=self.now,spot_samples=samples)
        self.assertEqual(review(rows[1:])["state"],"adjustment_delta_evidence_required")
        seen=[]
        def greek(spot,strike,t,iv,opt):
            seen.append(strike)
            return {"delta":0.6 if opt=="CE" else -0.4}
        with patch.object(gb,"bs_iv",return_value=0.2),patch.object(gb,"bs_greeks",side_effect=greek):
            result=review(rows)
        self.assertEqual(result["state"],"basket_adjustment_signal_review",result)
        self.assertEqual(result["completed_rolls"],1)
        self.assertEqual(result["adjustment_leg_id"],replacement_id)
        self.assertEqual(Decimal(result["gross"]),Decimal("100"))
        self.assertIn(23900.,seen)
        with patch.object(gb,"bs_iv",return_value=float("nan")):
            self.assertEqual(review(rows)["state"],"adjustment_delta_evidence_required")
        new["contract_identity"]["lot_size"]=5
        self.assertEqual(review(rows)["state"],"adjustment_delta_evidence_required")
