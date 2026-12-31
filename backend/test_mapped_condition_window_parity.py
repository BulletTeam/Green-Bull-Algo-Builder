"""Mapped finite-window rules agree with actual shared historical evaluator."""
from copy import deepcopy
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


class MappedConditionWindowParity(unittest.TestCase):
    def setUp(self):
        self.day="2026-12-07"
        start=int(datetime.fromisoformat(self.day+"T09:15:00+05:30").timestamp())
        def price(i):return (98.,99.,100.,101.,102.,99.)[i%6]
        self.rows=[(start+i*60,price(i),price(i)+.1,price(i)-.1,price(i),100) for i in range(375)]
        self.binding=dict(source="dhan_intraday",instrument="FUTSTK",segment="NSE_FNO",
                          security_id="13",interval=1,
                          series_id=sorted(mapped_session._specs("FUTSTK","NSE_FNO","13",1))[0])
        self.data=fixture_module.fixture()
        p=gb.np.array([price(int(t)%1440-555) for t in self.data.t])
        self.data.o=p.copy();self.data.h=p+.1;self.data.l=p-.1;self.data.c=p.copy()
        gb._spot_finish(self.data,lambda *_:None,view=True);self.data.base=1
        for key,ct in list(self.data.opt.items()):
            p=gb.np.array([price(int(t)%1440-555) for t in ct[0]])
            self.data.opt[key]=(ct[0],p,p+.1,p-.1,p)
        self.raw=gb.default_settings()
        self.raw["general"].update(chart="spot",tf=1,win_from="09:25",win_to="09:40",sqoff="09:50",
                  fresh=False,delay=0,max_trades=2,lots=1,slip=0,brokerage=0,charges_pct=0,
                  size_mode="fixed",**{"from":self.day,"to":self.day})
        self.raw["cases"][0].update(trigger="cond",entry=[],exit=[],time_stop=3,
                                     sl=dict(mode="none"),tp=dict(mode="none"))

    def mapped(self,raw,rows=None):
        rows=self.rows if rows is None else rows
        settings=gb.norm_settings(raw,mapped_binding=self.binding,source_interval=1)
        data=mapped_session.session_view(gb,rows,1)
        params,available=source_plan(gb,settings)
        sources,bars=session_sources(gb,data,1,params,available)
        with patch.object(gb,"make_feed",side_effect=AssertionError("no provider")):
            return mapped_model.simulate(gb,settings,self.binding,rows,data,sources,bars,available,5)

    def test_completed_warmup_shared_sma_rising_and_crossing(self):
        for kind in ("sma","rising","cross"):
            with self.subTest(kind=kind):
                raw=deepcopy(self.raw)
                if kind=="sma":
                    raw["ind"]["ma1"]=dict(type="sma",len=5,tf=0,src="close")
                    raw["cases"][0]["entry"]=[gb.slot("close","above","ma1")]
                    raw["general"]["fresh"]=True
                elif kind=="rising":
                    raw["cases"][0]["entry"]=[gb.slot("close","rising","number",0)]
                else:
                    raw["cases"][0]["entry"]=[gb.slot("close","cross_above","number",100)]
                # A unary exit also has an unavoidable first-bar unknown,
                # but all potentially active exit candles here are known.
                raw["cases"][0]["exit"]=[gb.slot("close","falling","number",0)]
                report=self.mapped(raw)
                trades=report["trades"]
                self.assertTrue(trades,kind)
                with patch.object(gb,"BASE_TF",1):
                    expected=gb.backtest(self.data,raw,light="trades")["trades"]
                self.assertEqual([(t["entry"],t["exit"],t["quantity"],round(t["net"],2)) for t in trades],
                                 [(t["in"],t["out"],t["qty"],t["net"]) for t in expected])
                self.assertEqual(mapped_model.reproduce(gb,report),report)

    def rows_missing_volume(self,i):
        rows=list(self.rows);rows[i]=(*rows[i][:-1],None)
        return rows

    def test_unknown_only_outside_window_does_not_hide_active_unknown(self):
        raw=deepcopy(self.raw)
        raw["cases"][0]["entry"]=[gb.slot("volume","above","number",0)]
        before=self.mapped(raw,self.rows_missing_volume(0))
        self.assertTrue(before["trades"])
        self.assertEqual(before["trades"],self.mapped(raw)["trades"])
        with self.assertRaisesRegex(ValueError,"unknown observations in possible trade window"):
            self.mapped(raw,self.rows_missing_volume(10))

    def test_fresh_previous_operand_and_possible_exit_unknown_fail_closed(self):
        raw=deepcopy(self.raw)
        raw["cases"][0]["entry"]=[gb.slot("volume","above","number",0)]
        raw["general"]["fresh"]=True
        # Source minute 09:23 closes at 09:24, immediately before the
        # first eligible 09:25 signal. Unknown previous truth can fake a fresh edge.
        with self.assertRaisesRegex(ValueError,"unknown observations in possible trade window"):
            self.mapped(raw,self.rows_missing_volume(8))
        raw=deepcopy(self.raw)
        raw["cases"][0].update(trigger="time",entry_time="09:25",exit=[gb.slot("volume","above","number",0)])
        # Unknown in irrelevant pre-entry history is fine. Unknown after
        # earliest possible entry is never assumed to be a no-exit signal.
        self.assertTrue(self.mapped(raw,self.rows_missing_volume(0))["trades"])
        with self.assertRaisesRegex(ValueError,"unknown observations in possible trade window"):
            self.mapped(raw,self.rows_missing_volume(11))


if __name__=="__main__":unittest.main()
