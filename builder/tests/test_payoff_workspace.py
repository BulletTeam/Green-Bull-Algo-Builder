"""Historical preview selection is explicit and does not change strategy settings."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class PayoffWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.d = gb.day_int("2026-12-03")
        self.a, self.b = self.d + 1, self.d + 8
        self.t = self.d * 1440 + 560
        self.D = SimpleNamespace(du=gb.np.array([self.d]),
            t=gb.np.array([self.t]), expiries=[self.a,self.b],
            exp_range={e:(self.t,self.t) for e in [self.a,self.b]},
            exp_lot={self.a:65,self.b:50},
            opt_contract_lot={(self.a,"CE",24000.):25},
            strikes={(e,"CE"):gb.np.array([24000.,24100.]) for e in [self.a,self.b]})
        self.raw = {"entry":{"time":"09:20","min_dte":0},"size":{"lots":2}}

    def test_historical_expiry_coverage(self):
        self.assertEqual(gb.payoff_expiry_choices(self.D),(self.d,[self.a,self.b]))
        with self.assertRaises(ValueError):
            gb.payoff_expiry_choices(self.D,"2026-12-02")
        with self.assertRaises(ValueError):
            gb.sell_preview(self.D,self.raw,expiry_str="2026-12-20")

    def test_no_future_option_bar_and_lot_multiplier(self):
        def setup(view,cfg,d,ex,te):
            self.assertTrue(view._strict_paper)
            self.assertFalse(hasattr(self.D,"_strict_paper"))
            self.assertEqual(ex,self.a)
            ct=(gb.np.array([te]),gb.np.array([100.]))
            return [{"act":"BUY","opt":"CE","strike":24000.,"lots":3,
                     "ex":ex,"role":"core","ct":ct,"j0":0}],24000.
        with patch.object(gb,"_sell_day_setup",side_effect=setup):
            r=gb.sell_preview(self.D,self.raw)
        self.assertEqual((r["expiry"],r["time"],r["source"]), (gb.day_str(self.a),"09:20","historical_dataset"))
        self.assertEqual((r["legs"][0]["lots"],r["legs"][0]["qty"],r["legs"][0]["lot_size"]),(6,150,25))
        self.assertEqual(r["legs"][0]["lot_source"],"contract")
        ct=(gb.np.array([self.t+1]),gb.np.array([100.]))
        leg={"act":"BUY","opt":"CE","strike":24000.,"lots":1,"ex":self.a,"role":"core","ct":ct,"j0":0}
        with patch.object(gb,"_sell_day_setup",return_value=([leg],24000.)):
            with self.assertRaises(ValueError):
                gb.sell_preview(self.D,self.raw)

    def test_manual_expiry_and_later_leg(self):
        def setup(view,cfg,d,ex,te):
            self.assertEqual(ex,self.a)
            ct=(gb.np.array([te]),gb.np.array([100.]))
            return [dict(act="BUY",opt="CE",strike=24000.,lots=1,ex=self.b,role="core",ct=ct,j0=0)],24000.
        with patch.object(gb,"_sell_day_setup",side_effect=setup):
            r=gb.sell_preview(self.D,self.raw,expiry_str=gb.day_str(self.a))
        self.assertTrue(r["mixed_expiry"])
        self.assertIsNone(r["margin"])
        self.assertEqual(r["legs"][0]["qty"],100)
        self.assertEqual(r["legs"][0]["ex"],gb.day_str(self.b))


class DynamicBasketStrikeTests(unittest.TestCase):
    def test_historical_coarse_grid_uses_latest_candle_at_or_before_entry(self):
        e=gb.day_int("2026-12-10")
        t=gb.day_int("2026-12-03")*1440+560
        strikes=gb.np.array([23900.,24000.,24100.])
        D=SimpleNamespace(strikes={(e,"CE"):strikes},opt={})
        # Candles are 2 minutes before entry (coarse grid) or after it (future).
        for k,when,price in [(23900.,t-2,120.),(24000.,t-2,100.),(24100.,t+2,100.)]:
            D.opt[e,"CE",k]=(gb.np.array([when]),gb.np.array([price]))
        spec={"mode":"prem","val":100,"search_steps":1}
        self.assertEqual(gb._pick_strike(D,e,"CE",spec,t,24000.),24000.)

    def test_exact_window_and_no_future_premium(self):
        e=gb.day_int("2026-12-10")
        t=gb.day_int("2026-12-03")*1440+560
        strikes=gb.np.array([23900.,24000.,24100.,24200.])
        D=SimpleNamespace(strikes={(e,"CE"):strikes},opt={})
        for k,when,price in [(23900.,t,101.),(24000.,t,90.),(24100.,t+1,100.),(24200.,t,100.)]:
            D.opt[e,"CE",k]=(gb.np.array([when]),gb.np.array([price]))
        spec={"mode":"prem","val":100,"search_steps":1}
        self.assertEqual(gb._pick_strike(D,e,"CE",spec,t,24000.),23900.)
        D._strict_paper=True
        D._basket_catalog_strikes={(e,"CE"):strikes}
        with self.assertRaisesRegex(ValueError,"Incomplete dynamic"):
            gb._pick_strike(D,e,"CE",spec,t,24000.)
        D.opt[e,"CE",24100.]=(gb.np.array([t]),gb.np.array([100.]))
        self.assertEqual(gb._pick_strike(D,e,"CE",spec,t,24000.),24100.)
        for invalid in (True,-1,46,1.5,float("nan"),"3"):
            with self.assertRaises(ValueError):gb.basket_search_steps(invalid)

    def test_invalid_iv_never_selects_arbitrary_delta(self):
        e=gb.day_int("2026-12-10")
        t=gb.day_int("2026-12-03")*1440+560
        D=SimpleNamespace(strikes={(e,"CE"):gb.np.array([24000.])},
                          opt={(e,"CE",24000.):(gb.np.array([t]),gb.np.array([100.]))})
        spec={"mode":"delta","val":.25,"search_steps":0}
        with patch.object(gb,"bs_iv",return_value=gb.np.array([gb.np.nan])):
            self.assertIsNone(gb._pick_strike(D,e,"CE",spec,t,24000.))
        with patch.object(gb,"bs_iv",return_value=gb.np.array([.2])):
            self.assertEqual(gb._pick_strike(D,e,"CE",spec,t,24000.),24000.)


class BasketEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.d=gb.day_int("2026-12-03")
        self.e=self.d+7
        self.t=self.d*1440+560
        self.key=(self.e,"CE",100.)
        self.D=SimpleNamespace(t=gb.np.array([self.t-1,self.t]),o=gb.np.array([99.,100.]),
            c=gb.np.array([99.,100.]),du=gb.np.array([self.d]),expiries=[self.e],
            strikes={(self.e,"CE"):gb.np.array([100.])},exp_lot={self.e:65},
            exp_range={self.e:(self.t,self.t+1)},opt={})

    def test_exact_entry_cannot_use_future_option_bar(self):
        self.D.opt[self.key]=(gb.np.array([self.t+1]),gb.np.array([5.]))
        self.assertIsNone(gb._find_ct(self.D,*self.key,self.t))
        cfg=gb.sell_norm({"legs":[dict(act="BUY",opt="CE",strike=dict(mode="atm",val=0))]})
        self.assertIsNone(gb._sell_day_setup(self.D,cfg,self.d,self.e,self.t)[0])
        self.D.opt[self.key]=(gb.np.array([self.t]),gb.np.array([5.]))
        self.assertIsNotNone(gb._sell_day_setup(self.D,cfg,self.d,self.e,self.t)[0])

    def test_spot_must_be_same_session_finite_and_recent(self):
        self.assertEqual(gb._spot_at(self.D,self.t),100.)
        self.assertEqual(gb._spot_at(self.D,self.t+1),100.)
        self.assertIsNone(gb._spot_at(self.D,self.t+11))
        self.assertIsNone(gb._spot_at(self.D,self.t+1440))
        self.D._strict_paper=True
        self.assertIsNone(gb._spot_at(self.D,self.t+1))
        self.D.o[-1]=gb.np.nan
        self.assertIsNone(gb._spot_at(self.D,self.t))

    def test_invalid_basket_controls_are_not_reinterpreted(self):
        for field,value in (("act","HOLD"),("opt","XX"),("lots",1.5),("lots",True),
                            ("exp",-1),("exp",2),("role","unknown"),
                            ("strike",dict(mode="delta",val=1.1)),
                            ("strike",dict(mode="atm",val=0.5)),
                            ("strike",dict(mode="prem",val=0))):
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                gb.sell_norm({"legs":[{field:value}]})
        with self.assertRaises(ValueError):gb.sell_norm({"legs":[]})

    def test_discounted_no_arbitrage_bounds_and_expired_iv(self):
        T=.5;r=.07
        # A European put may trade below raw intrinsic due to discounting.
        px=float(gb.bs_price(50,100,T,.25,"PE",r))
        self.assertLess(px,50)
        self.assertAlmostEqual(float(gb.bs_iv(px,50,100,T,"PE",r)),.25,places=5)
        for args in ((10,100,100,0,"CE"),(100,100,100,T,"CE"),
                     (1,100,50,T,"CE"),(10,gb.np.nan,100,T,"CE")):
            self.assertTrue(gb.np.isnan(gb.bs_iv(*args)))

    def test_preview_preserves_unknown_iv_and_strike_step(self):
        ct=(gb.np.array([self.t]),gb.np.array([101.]))
        leg=dict(act="BUY",opt="CE",strike=100.,lots=1,ex=self.e,role="core",ct=ct,j0=0)
        with patch.object(gb,"_sell_day_setup",return_value=([leg],100.)):
            result=gb.sell_preview(self.D,{"entry":{"time":"09:20"}})
        self.assertIsNone(result["atm_iv"])
        self.assertIsNone(result["iv_basis"])
        self.assertIsNone(result["strike_step"])
        for field in ("iv","delta","theta","vega","gamma"):
            self.assertIsNone(result["legs"][0][field])


if __name__=="__main__":
    unittest.main()

class ContemporaneousBasketTests(unittest.TestCase):
    def test_basket_mtm_refuses_stale_other_leg_and_uses_joint_exit(self):
        d=gb.day_int("2026-12-03")
        t=d*1440+560
        ex=d+7
        def contract(minutes,prices):
            a=gb.np.array(prices,dtype=float)
            return gb.np.array(minutes),a,a,a,a
        ce=contract([t,t+1,t+2],[100,80,100])
        pe=contract([t,t+2],[100,100])
        data=SimpleNamespace(du=gb.np.array([d]),expiries=[ex],exp_range={ex:(t,t+2)},
            exp_lot={ex:65},opt={(ex,"CE",100.):ce,(ex,"PE",100.):pe})
        def leg(opt,ct):
            return dict(act="BUY",opt=opt,strike=100.,lots=1,ex=ex,role="core",ct=ct,j0=0,sl=0,tp=0)
        raw=dict(entry={"time":"09:20"},exit={"time":"09:22","basket_sl":1000},
                 general={"slip":0,"brokerage":0,"charges_pct":0})
        with patch.object(gb,"_iv_hist_all",return_value={}),              patch.object(gb,"_sell_day_setup",return_value=([leg("CE",ce),leg("PE",pe)],100.)):
            result=gb.sell_backtest(data,raw)["trades"][0]
        self.assertEqual(result["reason"],"Square-off")
        self.assertEqual({x["exit_minute"] for x in result["legs"]},{t+2})
        self.assertEqual(result["gross"],0)
        self.assertEqual(result["mtm_low"],0)

    def test_historical_payoff_does_not_move_to_future_spot(self):
        d=gb.day_int("2026-12-03")
        t=d*1440+560
        data=SimpleNamespace(du=gb.np.array([d]),t=gb.np.array([t+1]),expiries=[d+1],
                             exp_range={d+1:(t+1,t+1)})
        with patch.object(gb,"_sell_day_setup") as setup:
            with self.assertRaisesRegex(ValueError,"Exact historical spot bar"):
                gb.sell_preview(data,{"entry":{"time":"09:20"}})
            setup.assert_not_called()

    def test_open_marks_report_each_contract_observation_without_invented_fill(self):
        d=gb.day_int("2026-12-03")
        t=d*1440+560
        near,far=d+7,d+14
        def contract(minutes,prices):
            a=gb.np.array(prices,dtype=float)
            return gb.np.array(minutes),a,a,a,a
        ce=contract([t,t+1,t+2],[100,100,90])
        pe=contract([t,t+1],[100,100])
        data=SimpleNamespace(du=gb.np.array([d]),expiries=[near,far],exp_range={near:(t,t+2),far:(t,t+1)},
            exp_lot={near:65,far:50},opt={(near,"CE",100.):ce,(far,"PE",100.):pe},
            opt_contract_lot={(near,"CE",100.):65,(far,"PE",100.):50},_strict_paper=True)
        legs=[dict(act=act,opt=opt,strike=100.,lots=1,ex=ex,role=role,ct=ct,j0=0,sl=0,tp=0)
              for act,opt,ex,role,ct in (("SELL","CE",near,"core",ce),("BUY","PE",far,"hedge",pe))]
        raw=dict(entry={"time":"09:20"},exit={"time":"09:24"},
                 general={"slip":0,"brokerage":0,"charges_pct":0})
        with patch.object(gb,"_iv_hist_all",return_value={}),              patch.object(gb,"_sell_day_setup",return_value=(legs,100.)):
            modeled=gb.sell_backtest(data,raw,now=t+3)
            incomplete=gb.sell_backtest(data,raw)
        self.assertEqual(incomplete["trades"],[])
        self.assertEqual(incomplete["meta"]["skipped"]["Incomplete contemporaneous basket marks"],1)
        opened=modeled["trades"][0]
        self.assertEqual((opened["open"],opened["reason"]),(True,"OPEN"))
        self.assertEqual([(x["qty"],x["expiry"],x["exit_minute"],x["exit_is_mark"]) for x in opened["legs"]],
                         [(65,gb.day_str(near),t+2,True),(50,gb.day_str(far),t+1,True)])
        from uuid import uuid4
        from gb_backend.execution.strategy_model_orders import model_orders
        opened.update(basket=True,entry_minute=t,case_index=0)
        contracts=[dict(expiry=lg["expiry"],option_type=lg["opt"],strike=lg["strike"],
                        lot_size=lg["lot_size"],tick_size="0.05",groww_symbol="NSE-FIXTURE-"+lg["opt"],
                        exchange_token=str(i+100)) for i,lg in enumerate(opened["legs"])]
        orders=model_orders(uuid4(),dict(now=t+3,execution_started_minute=t,closed=[],today=[opened]),
                            contracts,"NSE")
        self.assertEqual([item["event"]["phase"] for item in orders.values()],["entry","entry"])
