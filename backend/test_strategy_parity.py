"""Exact archive -> backtest / paper -> confirmed review fixture comparisons.

The confirmed-review adapter receives scoped simulated ledger observations.
No provider, broker mutation, or live runtime is called or certified.
"""
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "builder"))
import algo_builder as gb
from gb_backend.execution import pg_order_lifecycle as ledger
from groww_paper_candles import IST


class StrategyParity(unittest.TestCase):
    date = "2026-12-03"

    def setUp(self):
        self.day = gb.day_int(self.date)
        self.start = self.day*1440+555
        self.near, self.next = map(gb.day_int, ("2026-12-10","2026-12-17"))
        d = self.d = gb.Data()
        self.previous = gb.BASE_TF
        self.addCleanup(setattr,gb,"BASE_TF",self.previous)
        d.t = gb.np.arange(self.start,self.start+6)
        d.o = d.h = d.l = d.c = gb.np.full(6,24000.)
        d.v = gb.np.full(6,100.)
        d._bars, d._cache = {}, {}
        d.exp_range = {exp:(self.start,self.start+5) for exp in (self.near,self.next)}
        d.exp_lot = {exp:10 for exp in d.exp_range}
        d.opt, d.opt_liq, d.opt_contract_lot, d.strikes = {},{},{},{}
        for exp in d.exp_range:
            for opt in ("CE","PE"):
                for strike in (23950.,24000.,24050.):
                    initial=(100 if opt=="CE" else 50) +(10 if exp==self.next else 0) + abs(strike-24000)/5
                    change=2 if opt=="CE" else -2
                    px = gb.np.array([initial,initial,initial+change,initial+change,
                                      initial+change,initial+change],float)
                    key=exp,opt,strike
                    d.opt[key]=(d.t,px.copy(),px.copy(),px.copy(),px.copy())
                    d.opt_contract_lot[key]=10
                    d.opt_liq[key]=(gb.np.full(6,100 if opt=="CE" else 80),gb.np.ones(6),1)
        gb._spot_finish(d,lambda _:None)
        gb._opt_finish(d,lambda _:None)
        gb._historical_input(d,"fixture",self.date,self.date,"observed")
        self.raw=dict(general=dict(tf=1,win_from="09:15",sqoff="09:20",
            **{"from":self.date,"to":self.date},slip=0,brokerage=0,charges_pct=0),
            cases=[dict(on=True,name="Paired fixture",entry=[],exit=[],trigger="time",entry_time="09:16",
                 basket=dict(mtm_tp=20),legs=[dict(action="BUY",opt="CE",role="hedge",sl={"mode":"none"},tp={"mode":"none"}),
                                            dict(action="SELL",opt="PE",role="main",sl={"mode":"none"},tp={"mode":"none"})])])

    def live_review(self,trade,*,missing=False,ohlc=False):
        owner,run=uuid4(),uuid4()
        legs,markers,keys,ids=[],[],{},[]
        entry=datetime.fromisoformat(self.date+"T"+trade["in"]).replace(tzinfo=IST)
        now=entry+timedelta(minutes=2)
        for l in trade["legs"]:
            lid=uuid4()
            ids.append(lid)
            symbol="fixture-"+l["opt"]+"-"+l["expiry"]+"-"+str(l["strike"])
            legs.append(dict(leg_id=str(lid),entry_side=l["act"].lower(),
                remaining_quantity=l["qty"],entry_quantity=l["qty"],closed_quantity=0,
                remaining_cost=str(l["entry"]*l["qty"]),average_entry_price=str(l["entry"]),
                exit_attempts=[],target_progress={},contract_identity=dict(
                    exchange="NSE",groww_symbol=symbol,option_type=l["opt"],lot_size=l["lot_size"])))
            markers.append(dict(leg_id=str(lid),kind="entry",timestamp=entry.isoformat(),
                                quantity=l["qty"],premium=l["entry"]))
            key=(gb.day_int(l["expiry"]),l["opt"],l["strike"])
            keys["NSE",symbol]=float(self.d.opt[key][4][2])
        snap=dict(account_id=str(uuid4()),session_day=self.date,pending_bindings=[],legs=legs,markers=markers)
        digest=hashlib.sha256(json.dumps(self.raw,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        query=SimpleNamespace(scalar=lambda:digest,scalars=lambda:SimpleNamespace(all=lambda:[entry.isoformat()]))
        with patch.object(ledger,"_live_run"),patch.object(ledger,"q",return_value=query), \
             patch.object(ledger,"read_live_run_state",return_value=snap):
            return ledger.review_confirmed_basket_exit(None,owner,run,engine=gb,settings=self.raw,
                       leg_ids=ids,bars=[] if missing else [(self.start+2,keys)],now=now,
                       leg_samples={key:[(self.start+2,v,v,v,v)] for key,v in keys.items()} if ohlc else None)

    def test_same_basket_input_closed_paper_and_confirmed_tp_review(self):
        with patch.object(gb,"make_feed",side_effect=AssertionError("no external feed")):
            result=gb.backtest(self.d,self.raw,light="trades")
            trade,=result["trades"]
            replay,=gb.paper_eval(self.d,self.raw,self.start+3)
            self.assertEqual(trade,replay)
            self.assertEqual((trade["reason"],trade["net"]),("Basket TP",40))
            review=self.live_review(trade)
            self.assertEqual((review["state"],review["reason"]),("basket_exit_signal_review",trade["reason"]))
            self.assertEqual(review["trigger_minute"],self.start+2)
            self.assertEqual([x["quantity"] for x in review["legs"]],[10,10])
            self.assertFalse(review["live_orders_enabled"] or review["execution_eligible"])
            self.assertEqual(self.live_review(trade,missing=True)["state"],"incomplete_basket_marks")

    def test_premium_next_expiry_and_receipt_round_trip(self):
        leg=self.raw["cases"][0]["legs"][0]
        leg.update(exp="next",strike=dict(mode="prem",prem=110,search_steps=3))
        result=gb.backtest(self.d,self.raw,light="trades")
        trade,=result["trades"]
        replay,=gb.paper_eval(self.d,self.raw,self.start+3)
        self.assertEqual(trade,replay)
        self.assertEqual((trade["legs"][0]["expiry"],trade["legs"][0]["strike"]),("2026-12-17",24000.))
        report=gb.backtest_job_report(self.d,self.raw,{"inst":"N50"},result)
        self.assertEqual(gb.backtest(self.d,report["settings"],light="trades"),result)
        self.assertEqual(report["archive"]["dataset_sha256"],gb.replay_dataset_digest(self.d))

    def test_basket_stop_for_identical_adverse_marks(self):
        self.raw["cases"][0]["basket"] = {"mtm_sl":20}
        for opt, price in (("CE",98),("PE",52)):
            for col in self.d.opt[(self.near,opt,24000.)][1:]:
                col[2:]=price
        trade,=gb.backtest(self.d,self.raw,light="trades")["trades"]
        self.assertEqual((trade["reason"],trade["net"]),("Basket SL",-40))
        self.assertEqual([trade],gb.paper_eval(self.d,self.raw,self.start+3))
        self.assertEqual(self.live_review(trade)["reason"],"Basket SL")

    def test_partial_booking_retains_runner_and_requires_full_review_candle(self):
        case=self.raw["cases"][0]
        case["basket"]={}
        leg=case["legs"][0]
        leg.update(lots=2,tg=dict(on=True,unit="pct",t1=dict(val=1,qty=50)))
        trade,=gb.backtest(self.d,self.raw,light="trades")["trades"]
        paper,=gb.paper_eval(self.d,self.raw,self.start+6)
        self.assertEqual(paper,trade)
        fills=trade["legs"][0]["exit_details"]
        self.assertEqual([(x["why"],x["quantity"]) for x in fills],
                         [("T1",10),("Square-off",10)])
        self.assertEqual(self.live_review(trade)["state"],"complete_basket_leg_ohlc_required")
        r=self.live_review(trade,ohlc=True)
        self.assertEqual((r["state"],r["target_tag"],r["target_quantity"]),
                         ("basket_exit_signal_review","T1",10))
        self.assertEqual(len(r["legs"]),1)
        self.assertFalse(r["live_orders_enabled"])

    def test_dynamic_roll_uses_only_next_contract_open_after_confirmed_signal(self):
        case=self.raw["cases"][0]
        case["basket"]={}
        case["legs"][0].update(action="SELL",role="main")
        original,=gb.backtest(self.d,self.raw,light="trades")["trades"]
        for col in self.d.opt[(self.near,"PE",23950.)][1:]:
            col[3:]=101
        case["basket"]=dict(adjust=True,adj_ratio=2.05,adj_delta=0,adj_max=1,adjust_search_steps=2)
        review=self.live_review(original)
        self.assertEqual((review["state"],review["trigger_minute"]),
                         ("basket_adjustment_signal_review",self.start+2))
        self.assertEqual((review["adjustment_target_premium"],review["adjustment_quantity"]),(102,10))
        modeled,=gb.backtest(self.d,self.raw,light="trades")["trades"]
        self.assertEqual([modeled],gb.paper_eval(self.d,self.raw,self.start+6))
        rolled=[l for l in modeled["legs"] if l["why"]=="Adjust (roll)"]
        self.assertEqual([(l["opt"],l["strike"],l["exit_minute"]) for l in rolled],
                         [("PE",24000.,self.start+3)])
        self.assertTrue(any(l["strike"]==23950. and l["entry_minute"]==self.start+3 for l in modeled["legs"]))
        self.assertEqual(review["legs"],[])

    def test_multicase_readonly_opening_review_keeps_immutable_case_scope(self):
        # Two enabled baskets run independently on the exact same observed prefix.
        # One disabled case between them proves that indices are original, not compacted.
        from copy import deepcopy
        from gb_backend.execution.strategy_model_orders import (
            review_initial_live_entry, reserve_initial_live_entry)
        a=deepcopy(self.raw["cases"][0]);a["name"]="A";a["basket"]={}
        b=deepcopy(a);b["name"]="B"
        a["legs"][0].update(exp="near",strike=dict(mode="fixed",fixed=24000))
        b["legs"][0].update(exp="next",strike=dict(mode="fixed",fixed=24000))
        self.raw["cases"]=[a,dict(on=False),b]
        self.d._strict_paper=True
        self.d._basket_catalog_strikes=self.d.strikes.copy()
        # Only completed spot minutes are permitted by the review boundary.
        self.d.t=self.d.t[:2]
        for name in ("o","h","l","c","v"):
            setattr(self.d,name,getattr(self.d,name)[:2])
        gb._spot_finish(self.d,lambda _:None)
        contracts=[]
        for i,(expiry,opt,strike) in enumerate(self.d.opt):
            contracts.append(dict(expiry=gb.day_str(expiry),option_type=opt,strike=strike,
                lot_size=10,tick_size="0.05",groww_symbol="NSE-FIXTURE-"+str(i),exchange_token=str(i+1)))
        owner,run,account,strategy=uuid4(),uuid4(),uuid4(),uuid4()
        digest=hashlib.sha256(json.dumps(self.raw,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        route={"fixture":True}
        row=dict(instrument="N50",route_binding=route,strategy_id=strategy,
                 strategy_revision=digest,settings=self.raw)
        state=dict(account_id=str(account),session_day=self.date,pending_bindings=[],
                   recorded_attempts=0,legs=[])
        db=SimpleNamespace(mappings=lambda:SimpleNamespace(first=lambda:row))
        now=datetime.fromisoformat(self.date+"T09:17:00").replace(tzinfo=IST)
        with patch.object(ledger,"_live_run",return_value={"snapshot":{}}),patch.object(ledger,"q",return_value=db) as q, \
             patch.object(ledger,"_confirmed_review_state",return_value=state), \
             patch.object(gb,"make_feed",side_effect=AssertionError("no network")):
            result=review_initial_live_entry(None,owner,run,engine=gb,dataset=self.d,
                route=route,contracts=contracts,now=now)
            self.assertEqual(result["state"],"multi_case_initial_model_review")
            self.assertEqual(result["candidates"],[])
            self.assertFalse(result["execution_eligible"] or result["live_orders_enabled"])
            cases=result["case_reviews"]
            self.assertEqual([case["case_index"] for case in cases],[0,2])
            for case in cases:
                self.assertEqual((case["owner_id"],case["run_id"],case["account_id"]),
                                 (str(owner),str(run),str(account)))
                self.assertEqual((case["strategy_id"],case["strategy_revision"]),(str(strategy),digest))
                self.assertEqual(len(case["legs"]),2)
                self.assertTrue(all(json.loads(x["trade_key"])[1]==case["case_index"]
                                    for x in case["legs"].values()))
            self.assertFalse(set(cases[0]["legs"]) & set(cases[1]["legs"]))
            self.assertEqual([next(leg["contract"]["expiry"] for leg in case["legs"].values()
                                   if leg["contract"]["option_type"]=="CE") for case in cases],
                             ["2026-12-10","2026-12-17"])
            # Existing persisted-case contract validates each group independently
            # and rejects a false join to the other case even if tokens overlap.
            for case in cases:
                ledger._require_pinned_case_scope({"_confirmed_case_binding":case},
                    owner,run,account,strategy,digest)
                with self.assertRaises(ValueError):
                    ledger._require_pinned_case_scope({"_confirmed_case_binding":dict(case,case_index=1)},
                        owner,run,account,strategy,digest)
            missing=[contract for contract in contracts
                     if contract["expiry"]!="2026-12-17"]
            denied=review_initial_live_entry(None,owner,run,engine=gb,dataset=self.d,
                route=route,contracts=missing,now=now)
            self.assertEqual(denied["state"],"entry_model_evidence_unavailable")
            self.assertEqual(denied["case_reviews"],[])
            self.assertEqual(denied["candidates"],[])
            self.assertFalse(denied["execution_eligible"])
            # Public read-only model review is not a reservation; the existing
            # active and stopped-ledger reservation entry still denies multi-case.
            r=reserve_initial_live_entry(None,owner,run,engine=gb,dataset=self.d,
                route=route,contracts=contracts,now=now,limit_evidence={},catalog={})
            self.assertEqual(r["state"],"initial_fixed_case_required")
            self.assertTrue(all("SELECT" in call.args[1] for call in q.call_args_list))

    def multicase_fixture(self):
        from copy import deepcopy
        a=self.raw["cases"][0];a["name"]="Same";a["basket"]={}
        a["legs"][0].update(lots=2,tg=dict(on=True,unit="pct",t1=dict(val=1,qty=50)))
        b=deepcopy(a);b["legs"][0].update(exp="next",lots=1,tg={"on":False},action="SELL",role="main")
        b["legs"][1]["action"]="BUY";b["time_stop"]=2
        self.raw["cases"]=[a,dict(on=False),b]
        st=gb.norm_settings(self.raw)
        revision=hashlib.sha256(json.dumps(self.raw,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        sess=dict(settings=st,closed=[],events=[],mode="replay",id="fixture",_uid="fixture-owner",
                  status="running",saved_strategy_revision=revision)
        return sess,revision

    def test_multicase_paper_public_totals_and_receipt_match_full_model(self):
        sess,revision=self.multicase_fixture()
        slots={("fixture-owner","fixture"):dict(sess=sess,thread=None,stop=False)}
        with patch.object(gb,"REPLAY_SLOTS",slots),patch.object(gb,"get_current_user",return_value="fixture-owner"), \
             patch.object(gb,"make_feed",side_effect=AssertionError("no provider")),patch.object(gb,"paper_save"):
            gb.paper_tick(sess,self.d,self.start+2)
            receipt=gb.paper_status("fixture")["sess"]
            self.assertEqual(receipt["live_pnl"],20)  # previously reports +60, misses B -40
            self.assertEqual(receipt["closed_trade_pnl"],0)
            self.assertEqual(receipt["open_trade_mtm"],20)
            self.assertEqual(receipt["open_trade_coverage"],"all_today")
            self.assertEqual(receipt["saved_strategy_revision"],revision)
            self.assertEqual([(t["case_index"],t["net"]) for t in receipt["open_trades"]],[(0,60),(2,-40)])
            self.assertEqual(receipt["mtm"][-1][1],receipt["live_pnl"])
            self.assertEqual(receipt["open_trades"][0]["legs"][0]["exit_details"][0]["why"],"T1")
            self.assertEqual(next(l["expiry"] for l in receipt["open_trades"][1]["legs"] if l["opt"]=="CE"),"2026-12-17")
            # Round-trip exact persisted data, as recovery rebuilds _prev.
            reopened=json.loads(json.dumps(gb.clean({k:v for k,v in sess.items() if not k.startswith("_")}),allow_nan=False))
            reopened["_uid"]="fixture-owner"
            reopened["_prev"]={gb._tkey(t):(bool(t["open"]),gb.paper_progress_count(t)) for t in reopened["today"]}
            slots[("fixture-owner","fixture")]["sess"]=reopened
            self.assertEqual(gb.paper_status("fixture")["sess"]["open_trades"],receipt["open_trades"])
            gb.paper_tick(reopened,self.d,self.start+3)
            mixed=gb.paper_status("fixture")["sess"]
            self.assertEqual((mixed["closed_trade_pnl"],mixed["open_trade_mtm"],mixed["live_pnl"]),(-40,60,20))
            self.assertEqual([t["case_index"] for t in mixed["trades"]],[2])
            self.assertEqual([t["case_index"] for t in mixed["open_trades"]],[0])
            gb.paper_tick(reopened,self.d,self.start+6)
            terminal=gb.paper_status("fixture")["sess"]
            expected=gb.backtest(self.d,self.raw,light="trades")["trades"]
            self.assertEqual(terminal["trades"],expected)
            self.assertEqual((terminal["closed_trade_pnl"],terminal["open_trade_mtm"],terminal["live_pnl"]),(20,0,20))
            self.assertEqual(terminal["open_trades"],[])
            gb.paper_finalize_day(reopened,reopened["today"])
            final=gb.paper_status("fixture")["sess"]
            self.assertEqual(final["trades"],expected)
            self.assertEqual(final["live_pnl"],20)
            # Previously archived summary-only checkpoint: never invent
            # additional open cases or certify complete totals.
            slots[("fixture-owner","fixture")]["sess"]=dict(reopened,today=[],open=receipt["open_trades"][0])
            legacy=gb.paper_status("fixture")["sess"]
            self.assertEqual(legacy["open_trade_coverage"],"legacy_single")
            self.assertEqual(legacy["open_trades"],[receipt["open_trades"][0]])

    def test_basket_target_events_are_distinct_per_case_and_retained_on_first_observation(self):
        from copy import deepcopy
        a=self.raw["cases"][0];a["name"]="Same";a["basket"]={}
        a["legs"][0].update(lots=4,tg=dict(on=True,unit="pct",t1=dict(val=1,qty=50),
                                         t2=dict(on=True,val=2,qty=25)))
        self.raw["cases"]=[a,dict(on=False),deepcopy(a)]
        with patch.object(gb,"make_feed",side_effect=AssertionError("no provider")):
            sess=dict(settings=gb.norm_settings(self.raw),closed=[],events=[],mode="replay",id="fixture")
            opened=gb.paper_tick(sess,self.d,self.start+2)
            self.assertEqual([x["case_index"] for x in opened],[0,2])
            parts=[(x["case_index"],e["why"],e["quantity"])
                   for x in opened for leg in x["legs"] for e in leg.get("exit_details",[])
                   if e["kind"]=="exit" and e["why"] in ("T1","T2")]
            self.assertEqual(parts,[(0,"T1",20),(0,"T2",10),(2,"T1",20),(2,"T2",10)])
            partials=[e for e in sess["events"] if e["k"]=="PARTIAL"]
            self.assertEqual(len(partials),4) # old first observation logs only ENTRY
            for idx,tag,qty in parts:
                self.assertTrue(any(f"Case {idx+1}" in x["msg"] and tag in x["msg"] and
                                    f"{qty} units" in x["msg"] for x in partials))
            first=deepcopy(sess["events"])
            recovered=json.loads(json.dumps(gb.clean({k:v for k,v in sess.items() if not k.startswith("_")}),allow_nan=False))
            recovered["_prev"]={gb._tkey(t):(bool(t["open"]),gb.paper_progress_count(t)) for t in recovered["today"]}
            gb.paper_tick(recovered,self.d,self.start+3)
            self.assertEqual(recovered["events"],first)
            gb.paper_tick(recovered,self.d,self.start+6)
            self.assertEqual([e["k"] for e in recovered["events"]].count("PARTIAL"),4)
            self.assertEqual([e["k"] for e in recovered["events"]].count("EXIT"),2)
            # A fresh first observation already contains each completed target
            # and terminal basket; none can disappear behind the EXIT event.
            closed=dict(settings=gb.norm_settings(self.raw),closed=[],events=[],mode="replay",id="fixture2")
            gb.paper_tick(closed,self.d,self.start+6)
            self.assertEqual([e["k"] for e in closed["events"]],
                ["ENTRY","PARTIAL","PARTIAL","EXIT","ENTRY","PARTIAL","PARTIAL","EXIT"])
            prior=deepcopy(closed["events"]);gb.paper_tick(closed,self.d,self.start+6)
            self.assertEqual(closed["events"],prior)
            # First target is observed individually. The second target occurs
            # on each case's terminal minute; it is not hidden by EXIT.
            for case in self.raw["cases"]:
                if case.get("on"):case["time_stop"]=2
            for key,ct in self.d.opt.items():
                if key[1]=="CE":
                    for col in ct[1:]:col[2]=col[1]*1.012
            terminal=dict(settings=gb.norm_settings(self.raw),closed=[],events=[],mode="replay",id="fixture3")
            with patch.object(gb,"paper_event",wraps=gb.paper_event) as events:
                gb.paper_tick(terminal,self.d,self.start+2)
                self.assertEqual([e["k"] for e in terminal["events"]],["ENTRY","PARTIAL","ENTRY","PARTIAL"])
                gb.paper_tick(terminal,self.d,self.start+3)
                self.assertEqual([e["k"] for e in terminal["events"]],
                    ["ENTRY","PARTIAL","ENTRY","PARTIAL","PARTIAL","EXIT","PARTIAL","EXIT"])
                keys=[c.kwargs["alert_key"] for c in events.call_args_list if c.args[2]=="PARTIAL"]
                self.assertEqual(len(keys),4);self.assertEqual(len(set(keys)),4)
                self.assertEqual([t["open"] for t in terminal["today"]],[False,False])

    def test_legacy_basket_target_identity_missing_is_incomplete_not_fabricated(self):
        from copy import deepcopy
        sess,_=self.multicase_fixture()
        actual=gb.paper_tick(sess,self.d,self.start+2)
        previous=deepcopy(actual)
        prior_target=next(e for l in previous[0]["legs"] for e in l.get("exit_details",[]) if e["why"]=="T1")
        prior_target.pop("minute") # legacy summary retained no exact time
        restored=dict(sess,today=previous,events=[],
                      _prev={gb._tkey(t):(bool(t["open"]),gb.paper_progress_count(t)) for t in previous})
        gb.paper_diff(restored,actual,self.start+3)
        self.assertEqual([e["k"] for e in restored["events"]],["EVIDENCE"])
        self.assertIn("no target booking inferred",restored["events"][0]["msg"])
        # The exact repeated target row does not represent an extra fill.
        duplicated=deepcopy(actual[0])
        leg=next(l for l in duplicated["legs"] if l.get("exit_details"))
        leg["exit_details"].insert(1,deepcopy(leg["exit_details"][0]))
        fresh=dict(events=[],mode="replay",today=[])
        gb.paper_diff(fresh,[duplicated],self.start+3)
        self.assertEqual([e["k"] for e in fresh["events"]],["ENTRY","PARTIAL"])

    def test_dynamic_live_without_checkpoint_does_not_infer_hedge_fills(self):
        self.raw["cases"][0]["basket"]["auto_hedge"]=True
        trade,=gb.backtest(self.d,self.raw,light="trades")["trades"]
        self.assertEqual(self.live_review(trade)["state"],"auto_hedge_completion_required")


if __name__ == "__main__":
    unittest.main()
