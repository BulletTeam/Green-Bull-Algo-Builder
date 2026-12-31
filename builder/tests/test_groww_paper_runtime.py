"""Exercise real Builder LiveState with the shared Groww adapter and fake data."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
from datetime import datetime
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'builder'))
sys.path.insert(0,str(ROOT/'backend'))
import algo_builder as gb
from groww_builder_feed import GrowwPaperFeed
from groww_paper_candles import EPOCH,bounds
from test_groww_builder_feed import catalog,Session


class GrowwBuilderTests(unittest.TestCase):
    def setUp(self):
        self.minute=int((datetime(2026,12,3,9,17)-EPOCH).total_seconds()/60)
        self.gap=False
        self.calls=[]
        def read(session,token,ucc,**kw):
            start,end=bounds(kw['now'])
            first=int((start-EPOCH).total_seconds()/60)
            n=int((end-start).total_seconds()/60)
            rows=[(first+i,24000,24001,23999,24000,10) for i in range(n)]
            missing=int(self.gap and kw['segment']=='FNO')
            self.calls.append(kw['groww_symbol'])
            return dict(rows=rows[missing:],missing_minutes=missing)
        self.feed=GrowwPaperFeed(lambda:('fixture-token','FIXTURE'),catalog_loader=catalog,
                                candle_reader=read,session_factory=Session,pause=lambda _:None)
        self.state=gb.LiveState(self.feed,'N50',0,0)
        self.state.slot={'stop':False}

    def test_runtime_refresh_and_restore(self):
        self.assertTrue(self.state.refresh(self.minute))
        self.assertEqual(len(self.state.spot),2)
        self.assertEqual(set(self.state.opt),{('CE',24000.),('PE',24000.)})
        saved=self.state.checkpoint()
        restored=gb.LiveState(self.feed,'N50',0,0)
        restored.slot={'stop':False}
        restored.restore(saved)
        self.assertTrue(restored.refresh(self.minute+1))
        self.assertEqual(len(restored.spot),3)
        self.assertTrue(all(len(rows)==3 for rows in restored.opt.values()))

    def test_prefetched_future_does_not_change_completed_replay_or_saved_payload(self):
        self.assertTrue(self.state.refresh(self.minute))
        history=gb.Data()
        history.t=gb.np.array([self.minute-1442,self.minute-1441],dtype="int64")
        history.day=history.t//1440
        history.o=history.h=history.l=history.c=gb.np.full(2,24000.)
        history.v=gb.np.ones(2)
        history.base=1
        before=self.state.build(history,self.minute)
        receipt=gb.replay_dataset_digest(before)
        self.assertTrue(self.state.refresh(self.minute+1))
        self.assertGreaterEqual(self.state.spot[-1][0],self.minute)
        for key in self.state.opt:
            stamp,*_=self.state.opt[key][-1]
            # Deliberately extreme candles already in the prefetch window.
            # The completed input passed to a replay must never see them.
            self.state.opt[key][-1]=(stamp,90000,90001,89999,90000,10)
        after=self.state.build(history,self.minute)
        self.assertEqual(gb.replay_dataset_digest(after),receipt)
        self.assertTrue(all(row[0]<self.minute for record in self.state.checkpoint(through=self.minute)["options"]
                            for row in record[-1]))
        self.assertTrue(all(gb.np.max(contract[0])<self.minute for contract in after.opt.values()))
        self.assertTrue(after._strict_paper)

    def test_missing_option_does_not_publish_partial_update(self):
        self.assertTrue(self.state.refresh(self.minute))
        saved=dict(self.state.opt)
        self.gap=True
        self.assertFalse(self.state.refresh(self.minute+1))
        self.assertEqual(self.state.opt,saved)

    def test_groww_account_is_bound_to_owner(self):
        session={'feed':'groww','_uid':'alice','inst':'N50'}
        with patch.object(gb,'groww_local_credentials',return_value=('secret1','ALICE')) as reader:
            first=gb.paper_feed_binding(session)
            reader.assert_called_once_with('alice')
        with patch.object(gb,'groww_local_credentials',return_value=('secret2','ALICE')):
            self.assertEqual(first,gb.paper_feed_binding(session))
        with patch.object(gb,'groww_local_credentials',return_value=('secret3','OTHER')):
            self.assertNotEqual(first,gb.paper_feed_binding(session))
        self.assertNotIn('ALICE',str(first))
        self.assertNotIn('secret1',str(first))

    def test_make_feed_uses_selected_owner(self):
        with patch.dict(gb.LIVE_FEEDS,{'groww':lambda uid:('fixture',uid)}):
            self.assertEqual(gb.make_feed('groww','alice'),('fixture','alice'))

    def test_two_expiry_same_strike_and_recovery(self):
        rows=catalog()
        for side,token in (("CE","102"),("PE","103")):
            far=dict(rows["NSE-FIXTURE-"+side],groww_symbol="NSE-FAR-"+side,
                     exchange_token=token,expiry_date_raw="2026-12-17",lot_size_raw="75")
            rows[far["groww_symbol"]]=far
        self.feed.catalog_loader=lambda:rows
        self.state.expiry_count=2
        self.state.basket_offsets=[("CE",0,"near"),("CE",0,"next")]
        self.assertTrue(self.state.refresh(self.minute))
        far_key=("CE",24000.,"2026-12-17")
        self.assertIn(far_key,self.state.opt)
        self.assertIn(("CE",24000.),self.state.opt)
        self.assertEqual(self.state.contracts[far_key],("NSE-FAR-CE",75))
        self.assertIn("NSE-FAR-CE",self.calls)
        saved=self.state.checkpoint()
        restored=gb.LiveState(self.feed,"N50",0,0)
        restored.expiry_count=2
        restored.basket_offsets=self.state.basket_offsets
        restored.slot={"stop":False}
        restored.restore(saved)
        restored.hold_keys={far_key}
        self.assertTrue(restored.refresh(self.minute+1))
        self.assertEqual(len(restored.opt[far_key]),3)
        self.assertEqual(restored.contracts[("CE",24000.)][1],65)
        with self.assertRaisesRegex(ValueError,"expiry selection changed"):
            gb.LiveState(self.feed,"N50",0,0).restore(saved)
        # Build the same dataset the authenticated supervisor hands to the
        # existing basket evaluator; equal strikes remain distinct by expiry.
        history=gb.Data()
        history.t=gb.np.array([self.minute-1442,self.minute-1441],dtype="int64")
        history.o=history.c=gb.np.array([24000.,24000.])
        history.h=history.o+1
        history.l=history.o-1
        history.v=gb.np.array([10.,10.])
        history.day=history.t//1440
        history.base=1
        D=restored.build(history,self.minute+1)
        near,far=map(gb.day_int,("2026-12-10","2026-12-17"))
        self.assertEqual(D.expiries,[near,far])
        self.assertEqual(D.opt_contract_lot[(near,"CE",24000.)],65)
        self.assertEqual(D.opt_contract_lot[(far,"CE",24000.)],75)
        raw={"entry":{"time":"09:16","max_dte":30},
             "exit":{"time":"09:17"},
             "general":{"slip":0,"brokerage":0,"charges_pct":0},
             "legs":[dict(act="SELL",opt="CE",exp=0,lots=1,strike={"mode":"atm","val":0}),
                     dict(act="BUY",opt="CE",exp=1,lots=1,strike={"mode":"atm","val":0})]}
        result=gb.sell_backtest(D,raw,only_day=self.minute//1440,now=self.minute+1)
        self.assertEqual(len(result["trades"]),1)
        legs=result["trades"][0]["legs"]
        self.assertEqual({(l["expiry"],l["qty"],l["lot_size"]) for l in legs},
                         {("2026-12-10",65,65),("2026-12-17",75,75)})
        self.assertTrue(all(l["liquidity"]["lot_status"]=="matches_stored_contract" for l in legs))
        del D.opt_contract_lot[(far,"CE",24000.)]
        with self.assertRaisesRegex(ValueError,"Exact basket contract lot unavailable"):
            gb.sell_backtest(D,raw,only_day=self.minute//1440,now=self.minute+1)

    def test_dynamic_window_fetches_all_candidates_and_honors_budget(self):
        rows=catalog()
        for i in range(1,25):
            item=dict(rows["NSE-FIXTURE-CE"],groww_symbol="NSE-CE-"+str(i),
                      exchange_token=str(200+i),strike_price_raw=str(24000+i*50))
            rows[item["groww_symbol"]]=item
        self.feed.catalog_loader=lambda:rows
        self.state.basket_dynamic=[("CE",2,"near")]
        self.assertTrue(self.state.refresh(self.minute))
        self.assertEqual({k for k in self.state.opt if k[0]=="CE"},
                         {("CE",24000.),("CE",24050.),("CE",24100.)})
        before=dict(self.state.opt)
        self.state.basket_dynamic=[("CE",45,"near")]
        self.calls.clear()
        with self.assertRaisesRegex(ValueError,"contract budget exceeded"):
            self.state.refresh(self.minute+1)
        self.assertEqual(self.state.opt,before)
        self.assertEqual(self.calls,["NSE-NIFTY"])

    def test_single_leg_dynamic_window_uses_bound_feed(self):
        st=gb.default_settings()
        st["cases"][0]["strike"].update(mode="prem",prem=100,search_steps=2)
        self.assertEqual(gb.bound_basket_offsets(st | {"cases":[dict(st["cases"][0],legs=[gb.leg_from_case(st["cases"][0])])]}),[])
        st["cases"][0]["legs"]=[gb.leg_from_case(st["cases"][0])]
        self.assertEqual(gb.bound_basket_dynamic(st),[("CE",2,"near")])
        st["cases"][0]["legs"][0]["strike"]["mode"]="delta"
        self.assertEqual(gb.bound_basket_dynamic(st),[("CE",2,"near")])
        st["cases"][0]["legs"][0]["strike"]["delta"]=2
        with self.assertRaisesRegex(ValueError,"Invalid single-leg dynamic"):
            gb.bound_basket_offsets(st)

    def test_selected_expiry_exact_bound_catalog_checkpoint_and_receipt(self):
        rows=catalog()
        for i,date in enumerate(("2026-12-17","2026-12-24")):
            for j,typ in enumerate(("CE","PE")):
                original=rows["NSE-FIXTURE-"+typ]
                sym="NSE-EXPLICIT-"+str(i)+"-"+typ
                rows[sym]=dict(original,groww_symbol=sym,exchange_token=str(300+i*2+j),
                               expiry_date_raw=date)
        self.feed.catalog_loader=lambda:rows
        raw={"general":{"tf":1,"sqoff":"09:17","win_from":"09:15","win_to":"09:17","max_trades":1},
             "cases":[{"name":"Selected","trigger":"time","entry_time":"09:16","entry":[],"exit":[],
                       "time_stop":1,"exp":"selected","expiry_date":"2026-12-24",
                       "sl":{"mode":"none"},"tp":{"mode":"none"}}]}
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(raw)
            with self.assertRaisesRegex(ValueError,"Unsupported single-leg expiry"):
                gb.bound_basket_offsets(st)
            self.state.selected_expiries=gb.bound_basket_selected(st)
            self.state.basket_offsets=gb.bound_basket_offsets(st,allow_fixed=True,allow_selected=True)
            self.assertTrue(self.state.refresh(self.minute+1))
            self.assertIn(("CE",24000.,"2026-12-24"),self.state.opt)
            self.assertIn("NSE-EXPLICIT-1-CE",self.calls)
            history=gb.Data()
            history.t=gb.np.array([self.minute-1442,self.minute-1441],dtype="int64")
            history.o=history.c=gb.np.array([24000.,24000.])
            history.h=history.o+1;history.l=history.o-1
            history.v=gb.np.ones(2);history.day=history.t//1440;history.base=1
            D=self.state.build(history,self.minute+1)
            date=gb.day_str(self.minute//1440)
            st["general"]["from"]=st["general"]["to"]=date
            paper,=gb.paper_eval(D,st,self.minute+1)
            self.assertEqual(paper["expiry"],"2026-12-24")
            self.assertEqual(paper["expiry"],gb.backtest(D,st,light="trades")["trades"][0]["expiry"])
            cache=self.state.checkpoint()
            restored=gb.LiveState(self.feed,"N50",0,0)
            with self.assertRaisesRegex(ValueError,"selected expiry identity changed"):
                restored.restore(cache)
            restored.selected_expiries=["2026-12-24"]
            restored.restore(cache)
            self.assertEqual(restored.contracts,self.state.contracts)
            self.state.selected_expiries=["2026-12-31"]
            with self.assertRaisesRegex(ValueError,"selected_expiry_unavailable"):
                self.state.refresh(self.minute+2)
            self.assertIsNone(self.feed.mapping)

    def test_fixed_strike_fetches_exact_distant_contract_and_rejects_missing(self):
        rows=catalog()
        far=dict(rows["NSE-FIXTURE-CE"],groww_symbol="NSE-CE-FIXED",
                 exchange_token="102",strike_price_raw="24100")
        rows[far["groww_symbol"]]=far
        self.feed.catalog_loader=lambda:rows
        raw={"general":{"tf":1,"sqoff":"09:17","win_from":"09:15","win_to":"09:17","max_trades":1},
             "cases":[{"name":"Fixed","trigger":"time","entry_time":"09:16","entry":[],"exit":[],
                       "time_stop":1,"strike":{"mode":"fixed","fixed":24100},
                       "sl":{"mode":"none"},"tp":{"mode":"none"}}]}
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(raw)
            self.state.basket_offsets=gb.bound_basket_offsets(st,allow_fixed=True)
            self.state.basket_fixed=gb.bound_basket_fixed(st)
            self.assertTrue(self.state.refresh(self.minute+1))
            self.assertIn(("CE",24100.),self.state.opt)
            self.assertIn("NSE-CE-FIXED",self.calls)
            history=gb.Data()
            history.t=gb.np.array([self.minute-1442,self.minute-1441],dtype="int64")
            history.o=history.c=gb.np.array([24000.,24000.])
            history.h=history.o+1;history.l=history.o-1
            history.v=gb.np.ones(2);history.day=history.t//1440;history.base=1
            D=self.state.build(history,self.minute+1)
            date=gb.day_str(self.minute//1440)
            st["general"]["from"]=st["general"]["to"]=date
            paper,=gb.paper_eval(D,st,self.minute+1)
            historical,=gb.backtest(D,st,light="trades")["trades"]
            self.assertEqual(paper["option_strike"],24100.)
            self.assertEqual(paper["option_strike"],historical["option_strike"])
            self.assertEqual(paper["qty"],historical["qty"])
            self.state.basket_fixed=[("CE",24125.,"near")]
            with self.assertRaisesRegex(ValueError,"Fixed strike unavailable"):
                self.state.refresh(self.minute+2)

    def test_single_leg_backtest_and_paper_select_same_premium(self):
        rows=catalog()
        far=dict(rows["NSE-FIXTURE-CE"],groww_symbol="NSE-CE-PLUS",
                 exchange_token="102",strike_price_raw="24100")
        rows[far["groww_symbol"]]=far
        self.feed.catalog_loader=lambda:rows
        original=self.feed.candle_reader
        def read(session,token,ucc,**kw):
            result=original(session,token,ucc,**kw)
            if kw["segment"]=="FNO":
                price=100 if kw["groww_symbol"]=="NSE-CE-PLUS" else 150
                result["rows"]=[(r[0],price,price+1,price-1,price,10) for r in result["rows"]]
            return result
        self.feed.candle_reader=read
        raw={"general":{"tf":1,"sqoff":"09:17","win_from":"09:15","win_to":"09:17",
                        "max_trades":1,"lots":1},
             "cases":[{"name":"Premium","trigger":"time","entry_time":"09:16",
                       "entry":[],"exit":[],"time_stop":1,
                       "strike":{"mode":"prem","prem":100,"search_steps":1},
                       "sl":{"mode":"none"},"tp":{"mode":"none"}}]}
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(raw)
            self.state.basket_offsets=gb.bound_basket_offsets(st)
            self.state.basket_dynamic=gb.bound_basket_dynamic(st)
            self.assertTrue(self.state.refresh(self.minute+1))
            history=gb.Data()
            history.t=gb.np.array([self.minute-1442,self.minute-1441],dtype="int64")
            history.o=history.c=gb.np.array([24000.,24000.])
            history.h=history.o+1
            history.l=history.o-1
            history.v=gb.np.array([10.,10.])
            history.day=history.t//1440
            history.base=1
            D=self.state.build(history,self.minute+1)
            date=gb.day_str(self.minute//1440)
            st["general"]["from"]=st["general"]["to"]=date
            back=gb.backtest(D,st,light="trades")["trades"]
            paper=gb.paper_eval(D,st,self.minute+1)
            self.assertEqual(len(back),1)
            self.assertEqual(len(paper),1)
            self.assertEqual(back[0]["option_strike"],24100.)
            self.assertEqual(back[0]["option_strike"],paper[0]["option_strike"])
            self.assertEqual(back[0]["qty"],paper[0]["qty"])
            # Removing the option quotes prevents an order/model trade, but
            # does not erase the strictly observed Builder spot-rule hit.
            D.opt={}
            D.expiries=[]
            observed=[]
            self.assertEqual(gb.paper_eval(D,st,self.minute+1,closed_rule_observations=observed),[])
            self.assertEqual(observed,[(0,self.minute-2,self.minute-1,1)])
            before_close=[]
            gb.paper_eval(D,st,self.minute-2,closed_rule_observations=before_close)
            self.assertEqual(before_close,[])

    def test_basket_partial_targets_retain_only_runner_and_tighten_stop(self):
        d=gb.day_int("2026-12-03")
        e=gb.day_int("2026-12-10")
        te=d*1440+556
        D=gb.Data()
        D.t=gb.np.arange(te,te+6,dtype="int64")
        D.o=D.c=gb.np.full(6,24000.)
        D.h=D.o+1;D.l=D.o-1;D.v=gb.np.full(6,10.)
        D._bars={};D._cache={}
        gb._spot_finish(D,lambda *args:None,view=True)
        D.base=1
        ce=(D.t,gb.np.array([100.,120.,135.,200.,245.,275.]),gb.np.array([125.,145.,135.,245.,285.,275.]),
            gb.np.array([99.,119.,110.,199.,241.,230.]),gb.np.array([120.,140.,115.,240.,280.,235.]))
        pe=(D.t,gb.np.full(6,100.),gb.np.full(6,101.),gb.np.full(6,99.),gb.np.full(6,100.))
        D.opt={(e,"CE",24000.):ce,(e,"PE",24000.):pe}
        D.opt_liq={key:(gb.np.full(6,100.),None,1) for key in D.opt}
        D.opt_contract_lot={key:65 for key in D.opt}
        D.exp_lot={e:65};D.exp_range={e:(te,te+5)};D.strikes={}
        gb._opt_finish(D,lambda *args:None)
        D._strict_paper=True
        raw={"entry":{"time":"09:16","max_dte":30},"exit":{"time":"09:25"},
             "size":{"lots":4},"general":{"slip":0,"brokerage":0,"charges_pct":0},
             "legs":[dict(act="BUY",opt="CE",exp=0,lots=1,strike={"mode":"atm","val":0},
                          tg={"on":True,"t1":{"val":20,"qty":50},
                              "t2":{"on":True,"val":40,"qty":25}}),
                     dict(act="BUY",opt="PE",exp=0,lots=1,strike={"mode":"atm","val":0})]}
        def result(now):
            return gb.sell_backtest(D,raw,only_day=d,now=now)["trades"][0]
        opened=result(te+2)
        leg=next(x for x in opened["legs"] if x["opt"]=="CE")
        self.assertEqual((leg["qty"],leg["rem"],leg["pnl"]),(260,1,7800))
        self.assertEqual([(x["kind"],x["quantity"],x["price"]) for x in leg["exit_details"]],
                         [("exit",130,120),("exit",65,140),("mark",65,140)])
        self.assertTrue(leg["exit_is_mark"])
        closed=result(te+3)
        leg=next(x for x in closed["legs"] if x["opt"]=="CE")
        self.assertEqual((leg["rem"],leg["exit_is_mark"],leg["pnl"]),(0,False,6500))
        self.assertEqual(leg["exit_details"][-1]["price"],120)
        self.assertEqual(leg["exit_details"][-1]["why"],"Leg SL")
        self.assertEqual(leg["exit_details"][1]["liquidity"]["quantity"],65)
        self.assertTrue(closed["open"])  # PE remains open.
        raw["rules"]={"reentry_max":1}
        before=result(te+3)
        self.assertEqual(len(before["legs"]),2)
        reopened=result(te+4)
        ce_legs=[x for x in reopened["legs"] if x["opt"]=="CE"]
        self.assertEqual(len(ce_legs),2)
        self.assertEqual(ce_legs[0],leg)  # closed original evidence never changes
        new=ce_legs[1]
        self.assertEqual((new["entry"],new["qty"],new["rem"]),(200,260,2))
        self.assertEqual([(x["kind"],x["quantity"],x["price"]) for x in new["exit_details"]],
                         [("exit",130,240),("mark",130,240)])
        final=result(te+6)
        ce_legs=[x for x in final["legs"] if x["opt"]=="CE"]
        self.assertEqual(len(ce_legs),2)
        self.assertEqual(ce_legs[0],leg)
        self.assertEqual([(x["quantity"],x["price"],x["why"]) for x in ce_legs[1]["exit_details"]],
                         [(130,240,"T1"),(65,280,"T2"),(65,240,"Leg SL")])
        self.assertEqual(ce_legs[1]["pnl"],13000)
        self.assertEqual(ce_legs[1]["rem"],0)
        # The committed model intents retain stable IDs and terms across every
        # prefix; a new entry and its exits are distinct from the old leg.
        from gb_backend.execution.strategy_model_orders import model_orders
        from uuid import uuid4
        rid=uuid4()
        contracts=[dict(expiry=gb.day_str(e),option_type=typ,strike=24000,lot_size=65,
                        groww_symbol="NSE-FIX"+typ,exchange_token=str(i+1),tick_size=".05")
                   for i,typ in enumerate(("CE","PE"))]
        previous={}
        for now in range(te+1,te+7):
            t=dict(result(now),basket=True,case_index=0,entry_minute=te)
            orders=model_orders(rid,dict(now=now,execution_started_minute=te,closed=[],today=[t]),contracts,"NSE")
            self.assertTrue(previous.keys()<=orders.keys())
            self.assertTrue(all(orders[k]==val for k,val in previous.items()))
            previous=orders
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(dict(general=dict(tf=1,lots=4),cases=[dict(name="Reentry",
                trigger="time",entry_time="09:16",basket=dict(reentry=1),
                legs=[dict(action="BUY",opt="CE",tg=raw["legs"][0]["tg"]),dict(action="BUY",opt="PE")])]))
            self.assertTrue(gb.bound_basket_offsets(st))
        # No short core pair: enabling rolling does not change the BUY legs.
        raw["rules"]["adjust"]=True
        self.assertEqual(result(te+6)["legs"],final["legs"])
        raw["rules"]={}
        raw["size"]={"mode":"risk","lots":1,"risk_pct":2,"max_lots":3}
        raw["general"]["capital"]=100000
        raw["exit"]["basket_sl"]=500
        sized=result(te+2)
        self.assertEqual(sized["lots"],3)
        self.assertTrue(all(x["qty"]==195 for x in sized["legs"]))
        reduced=gb.sell_backtest(D,raw,only_day=d,now=te+2,prior_realized=-50000)["trades"][0]
        self.assertEqual(reduced["lots"],2)
        blocked=gb.sell_backtest(D,raw,only_day=d,now=te+2,prior_realized=-99000)
        self.assertFalse(blocked["trades"])
        self.assertEqual(blocked["meta"]["skipped"]["Basket sizing budget below one unit"],1)
        raw["size"]={"mode":"compound","lots":2,"max_lots":5}
        self.assertEqual(gb.sell_backtest(D,raw,only_day=d,now=te+2,prior_realized=50000)["trades"][0]["lots"],3)
        # Paper re-evaluation includes only committed prior-day case returns.
        with patch.object(gb,"BASE_TF",1):
            settings=gb.norm_settings(dict(general=dict(tf=1,capital=100000,
                size_mode="compound",lots=2,max_lots=5,win_from="09:15",win_to="09:20",
                sqoff="09:25",slip=0,brokerage=0,charges_pct=0),
                cases=[dict(name="Sized",trigger="time",entry_time="09:17",
                    legs=[dict(action="BUY",opt="CE"),dict(action="BUY",opt="PE")])]))
            closed=[dict(basket=True,open=False,date="2026-12-02",case_index=0,net=50000),
                    dict(basket=True,open=True,date="2026-12-02",case_index=0,net=900000),
                    dict(basket=True,open=False,date="2026-12-03",case_index=0,net=900000)]
            with patch.object(gb,"backtest",wraps=gb.backtest) as evaluator:
                gb.paper_eval(D,settings,te+4,closed=closed)
                self.assertEqual(evaluator.call_args.kwargs["prior_basket_pnl"],{0:50000})


    def test_basket_roll_and_entry_hedge_use_exact_candidates_and_remaining_lots(self):
        d=gb.day_int("2026-12-03");e=gb.day_int("2026-12-10");te=d*1440+556
        D=gb.Data()
        D.t=gb.np.arange(te,te+4,dtype="int64")
        D.o=D.c=gb.np.full(4,24000.);D.h=D.o+1;D.l=D.o-1;D.v=gb.np.full(4,10.)
        D._bars={};D._cache={};gb._spot_finish(D,lambda *args:None,view=True);D.base=1
        def series(o,c):
            o=gb.np.array(o,dtype=float);c=gb.np.array(c,dtype=float)
            return (D.t,o,gb.np.maximum(o,c),gb.np.minimum(o,c),c)
        D.opt={(e,"CE",24000.):series([100,50,51,52],[50,50,51,52]),
               (e,"CE",23900.):series([160,180,105,105],[160,180,105,105]),
               (e,"CE",24100.):series([10,10,10,10],[10,10,10,10]),
               (e,"PE",24000.):series([100,100,100,100],[120,100,100,100]),
               (e,"PE",23900.):series([10,10,10,10],[10,10,10,10]),
               (e,"PE",24100.):series([150,150,150,150],[150,150,150,150])}
        D.opt_liq={k:(gb.np.full(4,100.),None,1) for k in D.opt}
        D.opt_contract_lot={k:65 for k in D.opt};D.exp_lot={e:65}
        D.exp_range={e:(te,te+3)};D.strikes={};gb._opt_finish(D,lambda *args:None)
        D._strict_paper=True;D._basket_catalog_strikes=D.strikes.copy()
        raw=dict(entry=dict(time="09:16",max_dte=30),exit=dict(time="09:25"),
            size=dict(lots=4),general=dict(slip=0,brokerage=0,charges_pct=0),
            rules=dict(adjust=True,adj_ratio=2.,adj_max=1,auto_hedge=True,
                       hedge_prem=10,adjust_search_steps=1,sl_to_cost=False),
            legs=[dict(act="SELL",opt="CE",lots=1,strike=dict(mode="atm",val=0),
                       tg=dict(on=True,t1=dict(val=40,qty=50),a1=dict(mode="none"))),
                  dict(act="SELL",opt="PE",lots=1,strike=dict(mode="atm",val=0))])
        before=gb.sell_backtest(D,raw,only_day=d,now=te+1)["trades"][0]
        self.assertEqual(len(before["legs"]),4)
        self.assertEqual({(x["opt"],x["strike"],x["qty"]) for x in before["legs"] if x["act"]=="BUY"},
                         {("CE",24100.,260),("PE",23900.,260)})
        # First open candidate 180 is nearer the previous 120 target than
        # current 50? 60 versus 70, so roll at next open, not signal close.
        after=gb.sell_backtest(D,raw,only_day=d,now=te+2)["trades"][0]
        old,new=[x for x in after["legs"] if x["act"]=="SELL" and x["opt"]=="CE"]
        self.assertEqual((old["qty"],old["why"],old["exit"]),(260,"Adjust (roll)",50))
        self.assertEqual((new["qty"],new["strike"],new["entry"],new["entry_minute"]),(130,23900.,180,te+1))
        self.assertEqual(old["exit_details"][0]["quantity"],130)
        self.assertEqual(old["exit_details"][-1]["quantity"],130)
        self.assertEqual(new["exit_details"][-1]["quantity"],130)
        self.assertEqual(old["chart_levels"],dict(raw_entry=100,initial_sl=None,target=None,
            partial_targets=[dict(price=60,lots=2,tag="T1")]))
        self.assertEqual(new["chart_levels"],dict(raw_entry=180,initial_sl=None,target=None,
            partial_targets=[dict(price=108,lots=1,tag="T1")]))
        with patch.object(gb,"BASE_TF",1):
            replacement_chart=gb.chart_data(D,{"general":{"tf":1},"cases":[]},
                dict(new,date=gb.day_str(d),side="SELL CE 23900",basket_leg=True))
        self.assertEqual(replacement_chart["level_evidence"],"recorded_basket_initial_plan")
        self.assertEqual({x["name"]:x["v"] for x in replacement_chart["lines"]},{"এন্ট্রি":180,"T1":108})
        final=gb.sell_backtest(D,raw,only_day=d,now=te+4)["trades"][0]
        self.assertEqual(old,final["legs"][2])
        # Explicit case cutoff permits the original entry and partial exit,
        # but not the replacement roll at the next minute.
        cutoff=dict(raw,entry=dict(raw["entry"],end_time="09:16"))
        limited=gb.sell_backtest(D,cutoff,only_day=d,now=te+2)["trades"][0]
        shorts=[x for x in limited["legs"] if x["act"]=="SELL" and x["opt"]=="CE"]
        self.assertEqual(len(shorts),1)
        self.assertEqual(shorts[0]["strike"],24000.)
        self.assertNotEqual(shorts[0]["why"],"Adjust (roll)")
        self.assertEqual(shorts[0]["exit_details"][0]["quantity"],130)
        # A signal scheduled after the explicit cutoff cannot open a basket.
        self.assertFalse(gb.sell_backtest(D,cutoff,only_day=d,now=te+2,
            etimes={d:te+1})["trades"])

        from gb_backend.execution.strategy_model_orders import model_orders
        from uuid import uuid4
        rid=uuid4()
        contracts=[dict(expiry=gb.day_str(ex),option_type=typ,strike=strike,lot_size=65,
                       groww_symbol="NSE-FIX"+typ+str(int(strike)),exchange_token=str(i+1),tick_size=".05")
                   for i,(ex,typ,strike) in enumerate(D.opt)]
        previous={}
        for now in range(te+1,te+5):
            t=dict(gb.sell_backtest(D,raw,only_day=d,now=now)["trades"][0],
                   basket=True,case_index=0,entry_minute=te)
            orders=model_orders(rid,dict(now=now,execution_started_minute=te,closed=[],today=[t]),contracts,"NSE")
            self.assertTrue(previous.keys()<=orders.keys())
            self.assertTrue(all(orders[k]==value for k,value in previous.items()))
            previous=orders
        # Catalog candidate absent: strict Paper cannot silently pick another.
        saved=D.opt.pop((e,"CE",24100.))
        with self.assertRaisesRegex(ValueError,"Incomplete basket adjustment"):
            gb.sell_backtest(D,raw,only_day=d,now=te+1)
        D.opt[(e,"CE",24100.)]=saved
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(dict(general=dict(tf=1),cases=[dict(name="Roll",
                basket=dict(adjust=True,auto_hedge=True,adjust_search_steps=1),
                legs=[dict(action="SELL",opt="CE"),dict(action="SELL",opt="PE")])]))
            self.assertTrue(gb.bound_basket_offsets(st))
            self.assertEqual(gb.bound_basket_dynamic(st),[("CE",1,"near"),("PE",1,"near")])

    def test_basket_points_rr_step_trailing_and_recost_controls(self):
        d=gb.day_int("2026-12-03");e=gb.day_int("2026-12-10");te=d*1440+556
        D=gb.Data();D.t=gb.np.arange(te,te+3,dtype="int64")
        D.o=D.c=gb.np.full(3,24000.);D.h=D.o+1;D.l=D.o-1;D.v=gb.np.full(3,10.)
        D._bars={};D._cache={};gb._spot_finish(D,lambda *args:None,view=True);D.base=1
        def series(o,h,l,c):
            return (D.t,*(gb.np.array(x,dtype=float) for x in (o,h,l,c)))
        D.opt={(e,"CE",24000.):series([100,125,110],[125,135,115],[99,110,90],[120,130,100]),
               (e,"PE",24000.):series([100,100,100],[101,101,101],[99,99,99],[100,100,100])}
        D.opt_liq={k:(gb.np.full(3,100.),None,1) for k in D.opt}
        D.opt_contract_lot={k:65 for k in D.opt};D.exp_lot={e:65}
        D.exp_range={e:(te,te+2)};D.strikes={};gb._opt_finish(D,lambda *args:None)
        D._strict_paper=True
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(dict(general=dict(tf=1,lots=1,win_from="09:16",sqoff="09:25",slip=0,
                                                brokerage=0,charges_pct=0),
                cases=[dict(name="Points",trigger="time",entry_time="09:16",basket=dict(reentry_mode="recost"),
                    legs=[dict(action="BUY",opt="CE",sl=dict(mode="pts",val=20),tp=dict(mode="rr",val=3),
                               trail=dict(mode="step",unit="pts",trig=10,move=10)),
                          dict(action="BUY",opt="PE",sl=dict(mode="none"),tp=dict(mode="none"))])]))
            self.assertTrue(gb.bound_basket_offsets(st))
            cfg=gb.unified_to_sell_cfg(st,st["cases"][0])
            self.assertEqual(cfg["rules"]["reentry_mode"],"recost")
            def trade(now):
                return gb.sell_backtest(D,cfg,only_day=d,now=now)["trades"][0]
            self.assertTrue(trade(te+2)["legs"][0]["exit_is_mark"])
            # Initial SL 80; first high 125 -> SL 100; second high
            # 135 -> SL 110. Only the third candle may hit 110.
            closed=trade(te+3)["legs"][0]
            self.assertEqual((closed["exit"],closed["why"],closed["pnl"]),(110,"Leg SL",650))
            cfg["legs"][0]["trail"]["mode"]="none"
            cfg["legs"][0]["tp_mode"]="pts";cfg["legs"][0]["tp"]=25
            self.assertEqual(trade(te+1)["legs"][0]["exit"],125)
            cfg["legs"][0]["tp_mode"]="rr";cfg["legs"][0]["tp"]=3
            cfg["legs"][0]["sl_mode"]="none"
            with self.assertRaisesRegex(ValueError,"RR target requires"):
                trade(te+1)
            cfg["legs"][0]["sl_mode"]="pts"
            cfg["legs"][0]["trail"]=dict(mode="step",unit="pts",trig=10,move=11)
            with self.assertRaisesRegex(ValueError,"step trailing"):
                trade(te+1)

    def test_basket_sizing_uses_closed_case_equity_and_caps_whole_units(self):
        cfg=gb.sell_norm(dict(general=dict(capital=100000),
            size=dict(mode="risk",lots=2,risk_pct=2,max_lots=4),
            exit=dict(basket_sl=500)))
        self.assertEqual(gb.basket_size_multiplier(cfg),4)
        self.assertEqual(gb.basket_size_multiplier(cfg,-50000),2)
        self.assertEqual(gb.basket_size_multiplier(cfg,-90000),0)
        self.assertEqual(gb.basket_size_multiplier(cfg,100000),4)
        cfg["exit"]["basket_sl"]=0
        with self.assertRaisesRegex(ValueError,"positive basket SL"):
            gb.basket_size_multiplier(cfg)
        cfg["size"]["mode"]="compound"
        self.assertEqual(gb.basket_size_multiplier(cfg,50000),3)
        self.assertEqual(gb.basket_size_multiplier(cfg,-60000),0)
        self.assertEqual(gb.basket_size_multiplier(cfg,900000),4)
        cfg["size"]["mode"]="fixed"
        self.assertEqual(gb.basket_size_multiplier(cfg,-100000),2)
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(dict(general=dict(tf=1,capital=100000,size_mode="risk",risk_pct=2,max_lots=3),
                cases=[dict(name="Sized",trigger="time",entry_time="09:16",basket=dict(mtm_sl=500),
                            legs=[dict(action="BUY",opt="CE"),dict(action="BUY",opt="PE")])]))
            self.assertTrue(gb.bound_basket_offsets(st))
            self.assertEqual(gb.basket_size_multiplier(gb.unified_to_sell_cfg(st,st["cases"][0])),3)
            st["cases"][0]["basket"]["mtm_sl"]=0
            with self.assertRaisesRegex(ValueError,"positive basket SL"):
                gb.bound_basket_offsets(st)

    def test_same_day_open_position_recovery_catches_up_each_completed_minute(self):
        import copy
        import hashlib
        import json
        from uuid import uuid4
        from unittest.mock import Mock
        first=self.minute
        target=first+4  # More than the old one-minute recovery bound.
        owner=str(uuid4())
        route={"live_orders_enabled":False,"source_role":"primary",
               "providers":{"data_account_id":"groww"}}
        binding={"authority":"postgresql","provider":"groww","owner":owner,
                 "instrument":"N50","route":route}
        history=gb.Data()
        history.t=gb.np.array([first-1442,first-1441],dtype="int64")
        history.o=history.c=gb.np.array([24000.,24000.])
        history.h=history.o+1;history.l=history.o-1;history.v=gb.np.array([10.,10.])
        history.day=history.t//1440;history.du=gb.np.unique(history.day)
        history.base=1;history.opt={};history.exp_range={};history.exp_lot={}
        raw={"general":{"tf":1,"sqoff":"09:25","win_from":"09:15","win_to":"09:17",
                        "max_trades":1,"lots":2,"slip":0,"brokerage":0,"charges_pct":0},
             "cases":[{"name":"Recovery","trigger":"time","entry_time":"09:16",
                       "entry":[],"exit":[],"time_stop":4,
                       "strike":{"mode":"offset","off":0},"sl":{"mode":"none"},"tp":{"mode":"none"}}]}
        original=self.feed.candle_reader
        def read(session,token,ucc,**kw):
            result=original(session,token,ucc,**kw)
            if kw["segment"]=="FNO":
                result["rows"]=[(r[0],100.,101.,99.,100.,10) for r in result["rows"]]
            return result
        self.feed.candle_reader=read
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(raw)
            self.state.basket_offsets=gb.bound_basket_offsets(st)
            self.state.basket_dynamic=gb.bound_basket_dynamic(st)
            self.assertTrue(self.state.refresh(first))
            D=self.state.build(history,first)
            sess=dict(id=str(uuid4()),name="Recovery",_uid=owner,mode="live",execution_mode="paper",
                      status="running",live_orders_enabled=False,inst="N50",feed="groww",
                      settings=st,band=0,feed_binding=binding,feed_day=first//1440,
                      execution_started_minute=first-2,now=0,closed=[],today=[],open=None,
                      events=[],spot=[],mtm=[],day_pnl=0)
            sess["_checkpoint_store"]=Mock()  # suppress legacy alerts in fixture
            gb.paper_tick(sess,D,first)
            self.assertTrue(sess["open"]["open"])
            saved=copy.deepcopy({k:v for k,v in sess.items() if not k.startswith("_")})
            saved["_feed_cache"]={**self.state.checkpoint(),"binding":binding}
            saved.update(replay_data_sha256=gb.replay_dataset_digest(history),
                         strategy_revision=hashlib.sha256(json.dumps(st,sort_keys=True,
                         separators=(",",":"),allow_nan=False).encode()).hexdigest())
            # New transport object simulates process restart; same exact account.
            fresh=GrowwPaperFeed(lambda:("fixture-token","FIXTURE"),catalog_loader=catalog,
                                candle_reader=read,session_factory=Session,pause=lambda _:None)
            store=Mock()
            saved_steps=[]
            def save(candidate,**kwargs):
                for row in candidate["chart_bars"]:
                    self.assertLess(row[0],candidate["now"])
                for row in candidate["_feed_cache"]["options"]:
                    self.assertTrue(all(bar[0]<candidate["now"] for bar in row[-1]))
                saved_steps.append(copy.deepcopy({k:v for k,v in candidate.items() if not k.startswith("_")}))
            store.save.side_effect=save
            store.stop_requested.return_value=False
            # Exercise the actual recovery entrypoint and evaluator loop without
            # spawning a background thread or accessing any broker/database.
            resumed={}
            def launch(s,dataset,recovering=False):
                self.assertTrue(recovering)
                s["_slot"]={"stop":False}
                resumed.update(s=s)
                s["_data"]=dataset
                s["_sleep"]=lambda _ : s["_slot"].update(stop=True)
                gb.paper_live(s)
            with patch.object(gb,"launch_replay",side_effect=launch):
                gb.recover_bound_paper_run(owner,route,fresh,store,history,saved,7,
                                           clock=lambda:(target,59))
            store.claim_recovery.assert_called_once()
            self.assertEqual([s["now"] for s in saved_steps],list(range(first+1,target+1)))
            self.assertEqual(saved_steps[-1]["feed_recovery"]["result"],"caught_up")
            self.assertTrue(saved_steps[-1]["feed_recovery"]["synthetic_only"])
            self.assertFalse(saved_steps[-1]["live_orders_enabled"])
            self.assertIsNone(saved_steps[-1]["open"])
            self.assertEqual([e["k"] for e in saved_steps[-1]["events"]],["ENTRY","EXIT"])
            self.assertEqual(saved_steps[-1]["today"][0]["exit_details"][-1]["minute"],first+3)
            self.assertEqual(saved_steps[-1]["today"][0]["qty"],saved["open"]["qty"])

    def test_recovery_window_rejects_nonrecovery_cross_day_and_unbounded_gap(self):
        m=self.minute
        self.assertEqual(list(gb.paper_recovery_minutes(m,m+4,bound=True,restoring=True)),
                         list(range(m+1,m+5)))
        for end,bound,restoring in [(m+4,True,False),(m+4,False,True),
                                     (m+31,True,True),(m+1440,True,True),(m-1,True,True)]:
            with self.assertRaises(ValueError):
                gb.paper_recovery_minutes(m,end,bound=bound,restoring=restoring)

class VolumeEvidenceTests(unittest.TestCase):
    def test_only_active_rule_operands_require_volume(self):
        # Use normalized settings as supplied to the server-owned worker.
        case=gb.default_case()
        case.update(trigger="time",name="vwap",entry=[gb.slot("volume")],
                    exit=[gb.slot("close","rising","volsma"),gb.slot("rvol",on=False)])
        settings={"cases":[case,{**case,"on":False,"exit":[gb.slot("volume")]}]}
        self.assertFalse(gb.paper_needs_spot_volume(settings))
        case["trigger"]="both"
        self.assertTrue(gb.paper_needs_spot_volume(settings))
        case.update(trigger="time",exit=[gb.slot("close","below","vwap")])
        self.assertTrue(gb.paper_needs_spot_volume(settings))


class PaperContractContinuityTests(unittest.TestCase):
    def test_case_binding_and_far_expiry_survive_quote_reselection(self):
        near=gb.dt.date(2026,12,10)
        far=gb.dt.date(2026,12,17)
        state=gb.LiveState(None,"N50",0,0)
        state.expiry=near;state.next_expiry=far
        settings={"cases":[dict(on=True,name="Same",basket={"reentry":1}),
                           dict(on=True,name="Same",basket={"reentry":0})]}
        sold=dict(opt="CE",strike=24000,expiry=near.isoformat(),exit_is_mark=False)
        hedge=dict(opt="CE",strike=24000,expiry=far.isoformat(),exit_is_mark=True)
        basket=dict(basket=True,open=True,case="Same",case_index=1,legs=[sold,hedge])
        self.assertEqual(gb.paper_hold_contracts([basket],settings,state,bound=True),
                         {("CE",24000.,far.isoformat())})
        basket["case_index"]=0
        self.assertEqual(gb.paper_hold_contracts([basket],settings,state,bound=True),
                         {("CE",24000.),("CE",24000.,far.isoformat())})
        basket["case_index"]=2
        with self.assertRaisesRegex(ValueError,"case evidence"):
            gb.paper_hold_contracts([basket],settings,state,bound=True)

    def test_bound_single_uses_contract_fields_not_display_label(self):
        state=gb.LiveState(None,"N50",0,0)
        state.expiry=gb.dt.date(2026,12,10)
        leg={"open":True,"side":"Untranslated study label","option_type":"PE",
             "option_strike":24100,"expiry":"2026-12-10"}
        self.assertEqual(gb.paper_hold_contracts([leg],{"cases":[]},state,bound=True),{("PE",24100.)})
        del leg["expiry"]
        with self.assertRaisesRegex(ValueError,"Open Paper contract evidence"):
            gb.paper_hold_contracts([leg],{"cases":[]},state,bound=True)
