"""Mapped retained-value report reconciliation without changing decisions."""
from fractions import Fraction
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


class MappedReportReconciliation(unittest.TestCase):
    def setUp(self):
        self.binding=dict(source="dhan_intraday",instrument="EQUITY",segment="NSE_EQ",
            security_id="13",interval=1,
            series_id=sorted(mapped_session._specs("EQUITY","NSE_EQ","13",1))[0])
        raw=gb.default_settings()
        raw["general"].update(chart="spot",tf=1,win_from="09:15",win_to="15:10",sqoff="15:15",
                    fresh=False,delay=0,max_trades=100,lots=1,slip=0,brokerage=.01,charges_pct=0,
                    size_mode="fixed",**{"from":"2026-12-07","to":"2026-12-08"})
        raw["ind"]={}
        raw["cases"][0].update(trigger="cond",entry=[gb.slot("close","above","number",0)],
                              exit=[],time_stop=1,sl=dict(mode="none"),tp=dict(mode="none"))
        self.settings=gb.norm_settings(raw,mapped_binding=self.binding,source_interval=1)

    def session(self,day,phase=0):
        start=int(datetime.fromisoformat(day+"T09:15:00+05:30").timestamp())
        def price(i):
            return 100. if i%2 else 99.9 if ((i//2+phase)%3)==1 else 100.1
        rows=[(start+i*60,price(i),price(i)+.01,price(i)-.01,price(i),100) for i in range(375)]
        with patch.object(gb,"make_feed",side_effect=AssertionError("no provider")):
            data=mapped_session.session_view(gb,rows,1)
            params,available=source_plan(gb,self.settings)
            sources,bars=session_sources(gb,data,1,params,available)
            out=mapped_model.simulate(gb,self.settings,self.binding,rows,data,sources,bars,available,1)
        self.assertEqual(len(out["trades"]),100)
        self.assertTrue(any(t["net"]<0 for t in out["trades"]) and any(t["net"]>0 for t in out["trades"]))
        return out

    def assert_curve(self,report,trades):
        total=peak=worst=Fraction(0)
        expected=[]
        for t in trades:
            total+=Fraction(str(t["net"]))
            peak=max(peak,total);worst=max(worst,peak-total)
            expected.append((float(total),float(peak-total)))
        self.assertEqual(report["net"],float(total))
        self.assertEqual(report["gross"],float(sum((Fraction(str(t["gross"])) for t in trades),Fraction(0))))
        self.assertEqual(report["costs"],float(sum((Fraction(str(t["costs"])) for t in trades),Fraction(0))))
        self.assertEqual([(e["net"],e["drawdown"]) for e in report["chart"]["equity"]],expected)
        self.assertEqual(report["chart"]["drawdown"],float(worst))

    def test_single_day_retained_curve_agrees_with_one_session_aggregate(self):
        first=self.session("2026-12-07")
        trades=first["trades"]
        # The actual fixture reaches the rounding-sensitive path, rather
        # than relying on synthetic report dictionaries.
        naive=0.;exact=Fraction(0);drift=False
        for trade in trades:
            naive+=trade["net"]  # The previous model_charts accumulation.
            exact+=Fraction(str(trade["net"]))
            drift |= naive!=float(exact)
        self.assertTrue(drift,"fixture must exercise sequential float drift")
        self.assert_curve(first,trades)
        one=mapped_model.aggregate_completed_sessions(gb,[first])
        self.assert_curve(one,trades)
        for key in ("gross","costs","net"):
            self.assertEqual(first[key],one[key])
        self.assertEqual(mapped_model.reproduce(gb,first),first)
        self.assertEqual(mapped_model.reproduce(gb,one),one)

    def test_multi_session_curve_reuses_retained_values_and_exact_reproduction(self):
        first=self.session("2026-12-07")
        second=self.session("2026-12-08",phase=1)
        both=mapped_model.aggregate_completed_sessions(gb,[first,second])
        self.assert_curve(both,first["trades"]+second["trades"])
        self.assertEqual(both["trade_count"],200)
        self.assertEqual(mapped_model.reproduce(gb,both),both)
        self.assertFalse(both["execution_eligible"] or both["broker_contract_metadata_verified"])


if __name__=="__main__":unittest.main()
