"""Pure mapped-series timing and serial case parity against actual Backtest."""
import copy
from datetime import datetime
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from builder.tests import test_premium_contract_scope as fixture_module
from gb_backend.strategy import mapped_model,mapped_session
from gb_backend.strategy.setup_sources import source_plan,session_sources
gb=fixture_module.gb


class MappedSerialParity(unittest.TestCase):
    def setUp(self):
        self.day="2026-12-07"
        start=int(datetime.fromisoformat(self.day+"T09:15:00+05:30").timestamp())
        def px(i):return 100.+i%10
        self.rows=[(start+i*60,px(i),px(i)+1,px(i)-1,px(i),100) for i in range(375)]
        self.binding=dict(source="dhan_intraday",instrument="FUTSTK",segment="NSE_FNO",
                          security_id="13",interval=1,
                          series_id=sorted(mapped_session._specs("FUTSTK","NSE_FNO","13",1))[0])
        self.data=fixture_module.fixture()
        for key,ct in list(self.data.opt.items()):
            prices=gb.np.array([px(int(t)%1440-555) for t in ct[0]])
            self.data.opt[key]=(ct[0],prices,prices+1,prices-1,prices)
        raw=gb.default_settings()
        raw["general"].update(chart="spot",tf=1,win_from="09:15",win_to="09:30",sqoff="09:34",
                    fresh=False,delay=2,max_trades=2,lots=2,slip=0,brokerage=0,charges_pct=0,
                    size_mode="fixed",**{"from":self.day,"to":self.day})
        raw["ind"]={}
        raw["cases"][0].update(name="Same",trigger="cond",entry=[gb.slot("close","above","number",0)],
                              exit=[],time_stop=2,sl=dict(mode="none"),tp=dict(mode="none"))
        self.raw=raw

    def paired(self,raw):
        with patch.object(gb,"make_feed",side_effect=AssertionError("no provider")), \
             patch.object(gb,"BASE_TF",1):
            settings=gb.norm_settings(raw,mapped_binding=self.binding,source_interval=1)
            data=mapped_session.session_view(gb,self.rows,1)
            params,available=source_plan(gb,settings)
            sources,bars=session_sources(gb,data,1,params,available)
            mapped=mapped_model.simulate(gb,settings,self.binding,self.rows,data,sources,bars,available,5)
            historical=gb.backtest(self.data,raw,light="trades")["trades"]
        self.assertFalse(mapped["execution_eligible"] or mapped["broker_contract_metadata_verified"])
        self.assertEqual([(t["case_index"],t["case_name"],t["entry"],t["exit"],t["quantity"],t["side"],round(t["net"],2))
                          for t in mapped["trades"]],
                         [(t["case_index"],t["case"],t["in"],t["out"],t["qty"],t["side"].split()[0],t["net"])
                          for t in historical])
        self.assertEqual(mapped_model.reproduce(gb,mapped),mapped)
        return mapped["trades"]

    def test_delayed_signal_during_previous_trade_is_not_queued(self):
        trades=self.paired(self.raw)
        self.assertEqual([(t["signal_time"],t["entry"],t["exit"]) for t in trades],
                         [("09:16","09:18","09:20"),("09:21","09:23","09:25")])
        no_delay=copy.deepcopy(self.raw);no_delay["general"]["delay"]=0
        trades=self.paired(no_delay)
        self.assertEqual([t["entry"] for t in trades],["09:16","09:19"])

    def test_original_case_tie_serial_order_and_global_limits(self):
        raw=copy.deepcopy(self.raw)
        a=raw["cases"][0]
        b=copy.deepcopy(a);b["action"]="SELL"
        a["entry_end"]="09:18"
        raw["cases"]=[a,dict(on=False),b]
        trades=self.paired(raw)
        self.assertEqual([(t["case_index"],t["case_name"],t["signal_time"],t["entry"]) for t in trades],
                         [(0,"Same","09:16","09:18"),(2,"Same","09:21","09:23")])
        capped=copy.deepcopy(raw);capped["general"]["max_trades"]=1
        self.assertEqual([t["case_index"] for t in self.paired(capped)],[0])
        daily=copy.deepcopy(raw);daily["general"]["day_profit"]=1
        self.assertEqual([t["case_index"] for t in self.paired(daily)],[0])

    def test_simultaneous_basket_and_unsupported_model_modes_still_rejected(self):
        for kind in ("basket","compound"):
            raw=copy.deepcopy(self.raw)
            if kind=="basket":raw["cases"][0]["legs"]=[gb.default_leg(),gb.default_leg("SELL","PE")]
            else:raw["general"]["size_mode"]="compound"
            settings=gb.norm_settings(raw,mapped_binding=self.binding,source_interval=1)
            data=mapped_session.session_view(gb,self.rows,1)
            params,available=source_plan(gb,settings)
            sources,bars=session_sources(gb,data,1,params,available)
            with self.assertRaisesRegex(ValueError,"single-leg|outside this model"):
                mapped_model.simulate(gb,settings,self.binding,self.rows,data,sources,bars,available,5)


if __name__=="__main__":unittest.main()
