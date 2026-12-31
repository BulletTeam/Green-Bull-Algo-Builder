"""GB-08-04: exact selected dates must not become nearest listed expiry."""
import unittest
from unittest.mock import patch
import algo_builder as gb

class SelectedExpiry(unittest.TestCase):
    def setUp(self):
        self.d=gb.Data();d=self.d
        self.day=gb.day_int("2026-12-03");self.start=self.day*1440+555
        self.expiries=[self.day+7,self.day+14,self.day+21]
        d.t=gb.np.arange(self.start,self.start+6)
        d.o=d.h=d.l=d.c=gb.np.full(6,24000.)
        d.v=gb.np.ones(6)
        d._bars,d._cache={},{}
        d.opt,d.opt_liq,d.opt_contract_lot,d.strikes={},{},{},{}
        d.exp_lot={};d.exp_range={}
        for i,e in enumerate(self.expiries):
            d.exp_lot[e]=10+i
            d.exp_range[e]=(self.start,self.start+5)
            for typ in ("CE","PE"):
                p=gb.np.arange(100.,106.)+i*10
                key=(e,typ,24000.)
                d.opt[key]=(d.t,p.copy(),p.copy(),p.copy(),p.copy())
                d.opt_contract_lot[key]=10+i
        gb._spot_finish(d,lambda *_:None,view=True)
        gb._opt_finish(d,lambda *_:None)
        d.base=1
        self.raw=dict(general=dict(tf=1,win_from="09:15",sqoff="09:20",max_trades=1,
                                   slip=0,brokerage=0,charges_pct=0),
                      cases=[dict(trigger="time",entry_time="09:16",entry_end="09:17",entry=[],exit=[],
                                  sl=dict(mode="none"),tp=dict(mode="none"),action="BUY",opt="CE")])
    def test_complete_case_import_preserves_raw_single_legacy_expiry(self):
        for role in ("next","selected"):
            with self.subTest(role=role):
                # Full top-level LEG_KEYS plus an older raw canonical leg,
                # but no case-level expiry field.
                c=gb.default_case()
                c["legs"]=[gb.default_leg()]
                c["legs"][0]["exp"]=role
                if role=="selected":c["legs"][0]["expiry_date"]=gb.day_str(self.expiries[2])
                with patch.object(gb,"BASE_TF",1):
                    st=gb.norm_settings({"general":{"tf":1},"cases":[c]})
                    case=st["cases"][0]
                    self.assertEqual(case["exp"],role)
                    self.assertEqual(case["legs"][0]["exp"],role)
                    self.assertEqual(case.get("expiry_date"),case["legs"][0].get("expiry_date"))
                    self.assertEqual(gb.norm_settings(st),st)

    def test_skip_expiry_day_applies_to_actual_single_or_basket_leg(self):
        d=self.d;old=self.expiries[0];today=self.day
        for typ in ("CE","PE"):
            oldkey=(old,typ,24000.);newkey=(today,typ,24000.)
            d.opt[newkey]=d.opt.pop(oldkey)
            d.opt_contract_lot[newkey]=d.opt_contract_lot.pop(oldkey)
            d.strikes[today,typ]=d.strikes.pop((old,typ))
        d.exp_range[today]=d.exp_range.pop(old)
        d.exp_lot[today]=d.exp_lot.pop(old)
        d.expiries[0]=today
        self.raw["general"]["skip_expiry_day"]=True
        case=self.raw["cases"][0]
        with patch.object(gb,"BASE_TF",1):
            for chart in ("spot","prem"):
                self.raw["general"]["chart"]=chart
                for role,e in (("near",today),("next",self.expiries[1]),("selected",self.expiries[2])):
                    case["exp"]=role
                    if role=="selected":case["expiry_date"]=gb.day_str(e)
                    result=gb.backtest(d,self.raw,light="trades")
                    if role=="near":self.assertEqual(result["trades"],[])
                    else:
                        trade,=result["trades"]
                        self.assertEqual(trade["expiry"],gb.day_str(e))
            self.raw["general"]["chart"]="spot"
            case["legs"]=[dict(action="BUY",opt="CE",role="hedge",exp="selected",expiry_date=gb.day_str(self.expiries[2]),sl=dict(mode="none"),tp=dict(mode="none")),
                          dict(action="SELL",opt="PE",exp="next",sl=dict(mode="none"),tp=dict(mode="none"))]
            trade,=gb.backtest(d,self.raw,light="trades")["trades"]
            self.assertEqual([l["expiry"] for l in trade["legs"]],[gb.day_str(self.expiries[2]),gb.day_str(self.expiries[1])])
            case["legs"][1]["exp"]="near"
            self.assertEqual(gb.backtest(d,self.raw,light="trades")["trades"],[])
            self.raw["general"]["skip_expiry_day"]=False
            self.assertEqual(len(gb.backtest(d,self.raw,light="trades")["trades"]),1)

    def test_single_next_and_explicit_date_selection(self):
        case=self.raw["cases"][0]
        with patch.object(gb,"BASE_TF",1):
            for mode,e in (("near",self.expiries[0]),("next",self.expiries[1]),("selected",self.expiries[2])):
                case["exp"]=mode
                if mode=="selected":case["expiry_date"]=gb.day_str(e)
                for chart in ("spot","prem"):
                    self.raw["general"]["chart"]=chart
                    trade,=gb.backtest(self.d,self.raw,light="trades")["trades"]
                    self.assertEqual(trade["expiry"],gb.day_str(e))
                    self.assertEqual(trade["qty"],self.d.exp_lot[e])
                    if chart=="spot":self.assertEqual(gb.paper_eval(self.d,self.raw,self.start+6),[trade])
    def test_selected_archive_coverage_does_not_require_near_contract_bars(self):
        case=self.raw["cases"][0]
        e=self.expiries[2]
        case.update(exp="selected",expiry_date=gb.day_str(e))
        self.d.exp_range[self.expiries[0]]=(self.start-1440,self.start-1435)
        with patch.object(gb,"BASE_TF",1):
            trade,=gb.backtest(self.d,self.raw,light="trades")["trades"]
            self.assertEqual(trade["expiry"],gb.day_str(e))
            self.raw["general"]["max_dte"]=10
            result=gb.backtest(self.d,self.raw,light="trades")
            self.assertEqual(result["trades"],[])

    def test_selected_single_payoff_preserves_actual_expiry_horizon(self):
        case=self.raw["cases"][0]
        e=self.expiries[2]
        case.update(exp="selected",expiry_date=gb.day_str(e))
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(self.raw)
            cfg=gb.unified_to_sell_cfg(st,st["cases"][0])
            preview=gb.sell_preview(self.d,cfg,gb.day_str(self.day),gb.day_str(self.expiries[0]))
            self.assertEqual(preview["expiry"],gb.day_str(e))
            self.assertEqual(preview["base_expiry"],gb.day_str(self.expiries[0]))
            self.assertFalse(preview["mixed_expiry"])
            self.assertEqual(preview["legs"][0]["ex"],gb.day_str(e))

    def test_cross_expiry_exact_legs_and_round_trip(self):
        case=self.raw["cases"][0]
        case["legs"]=[dict(action="BUY",opt="CE",role="hedge",exp="selected",expiry_date=gb.day_str(self.expiries[2]),sl=dict(mode="none"),tp=dict(mode="none")),
                      dict(action="SELL",opt="PE",exp="next",sl=dict(mode="none"),tp=dict(mode="none"))]
        with patch.object(gb,"BASE_TF",1):
            st=gb.norm_settings(self.raw)
            trade,=gb.backtest(self.d,st,light="trades")["trades"]
            self.assertEqual([l["expiry"] for l in trade["legs"]],[gb.day_str(self.expiries[2]),gb.day_str(self.expiries[1])])
            self.assertEqual([l["qty"] for l in trade["legs"]],[12,11])
            self.assertEqual(gb.paper_eval(self.d,st,self.start+6),[trade])
            self.assertEqual(gb.norm_settings(st),st)
    def test_missing_invalid_date_fails_or_records_explicit_coverage(self):
        case=self.raw["cases"][0]
        case["exp"]="selected"
        with patch.object(gb,"BASE_TF",1):
            for date in (None,"2026-02-30","20261210","2026-1-3"):
                case["expiry_date"]=date
                with self.assertRaises(ValueError):gb.norm_settings(self.raw)
            case["expiry_date"]=gb.day_str(self.expiries[2]+1)
            with self.assertRaisesRegex(ValueError,"Selected expiry unavailable"):
                gb.backtest(self.d,self.raw,light="trades")
