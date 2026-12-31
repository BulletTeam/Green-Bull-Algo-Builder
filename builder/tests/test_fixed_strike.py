"""Absolute strike selection must never substitute an ATM or nearest option."""
import unittest
from unittest.mock import patch
import algo_builder as gb

class FixedStrike(unittest.TestCase):
    def setUp(self):
        self.day=gb.day_int("2026-12-03")
        start=self.day*1440+555
        self.start=start
        self.exp=self.day+7
        d=self.d=gb.Data()
        d.t=gb.np.arange(start,start+6)
        d.o=d.h=d.l=d.c=gb.np.full(6,24000.)
        d.v=gb.np.ones(6)
        d._bars,d._cache={},{}
        d.opt,d.opt_liq,d.opt_contract_lot,d.strikes={},{},{},{}
        for typ in ("CE","PE"):
            for strike in (23950.,24000.,24050.):
                p=gb.np.arange(100.,106.)+abs(strike-24000)/5
                key=(self.exp,typ,strike)
                d.opt[key]=(d.t,p.copy(),p.copy(),p.copy(),p.copy())
                d.opt_contract_lot[key]=10
        d.exp_lot={self.exp:10};d.exp_range={self.exp:(start,start+5)}
        gb._spot_finish(d,lambda *_:None,view=True)
        gb._opt_finish(d,lambda *_:None)
        d.base=1
        self.raw=dict(general=dict(tf=1,win_from="09:15",sqoff="09:20",max_trades=1,
                                   slip=0,brokerage=0,charges_pct=0),
                      cases=[dict(trigger="time",entry_time="09:16",entry_end="09:17",entry=[],exit=[],
                                  sl=dict(mode="none"),tp=dict(mode="none"),
                                  strike=dict(mode="fixed",fixed=24050),action="BUY",opt="CE")])
    def test_single_spot_and_premium_pick_absolute_not_atm(self):
        for chart in ("spot","prem"):
            self.raw["general"]["chart"]=chart
            with patch.object(gb,"BASE_TF",1):
                trade,=gb.backtest(self.d,self.raw,light="trades")["trades"]
                self.assertEqual(trade["option_strike"],24050)
                if chart=="spot":self.assertEqual(gb.paper_eval(self.d,self.raw,self.start+6),[trade])
    def test_basket_fixed_hedge_and_replay(self):
        case=self.raw["cases"][0]
        case["legs"]=[dict(action="BUY",opt="CE",role="hedge",strike=dict(mode="fixed",fixed=24050),sl=dict(mode="none"),tp=dict(mode="none")),
                      dict(action="SELL",opt="PE",strike=dict(mode="fixed",fixed=23950),sl=dict(mode="none"),tp=dict(mode="none"))]
        with patch.object(gb,"BASE_TF",1):
            trade,=gb.backtest(self.d,self.raw,light="trades")["trades"]
            self.assertEqual([l["strike"] for l in trade["legs"]],[24050,23950])
            self.assertEqual(gb.paper_eval(self.d,self.raw,self.start+6),[trade])
            st=gb.norm_settings(self.raw)
            self.assertEqual(gb.bound_basket_fixed(st),[("CE",24050.,"near"),("PE",23950.,"near")])
            with self.assertRaisesRegex(ValueError,"Unsupported"):
                gb.bound_basket_offsets(st)
            self.assertEqual(gb.bound_basket_offsets(st,allow_fixed=True),[])
    def test_missing_and_invalid_strike_fail_closed(self):
        case=self.raw["cases"][0]
        with patch.object(gb,"BASE_TF",1):
            for target in (0,-1,None,True,float("nan")):
                case["strike"]["fixed"]=target
                with self.assertRaises(ValueError):gb.norm_settings(self.raw)
            case["strike"]["fixed"]=24025
            with self.assertRaisesRegex(ValueError,"Fixed strike unavailable"):
                gb.backtest(self.d,self.raw,light="trades")
