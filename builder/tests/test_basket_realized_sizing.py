"""Per-case basket whole-unit risk/compound sizing uses exact settled cents."""
import copy
import json
import unittest
from unittest.mock import patch

from builder.tests import test_premium_contract_scope as fixture_module
gb=fixture_module.gb


class BasketRealizedSizing(unittest.TestCase):
    def test_closed_case_cent_boundary_backtest_and_paper(self):
        D=fixture_module.fixture()
        first=gb.day_int("2026-12-07")
        for key,ct in list(D.opt.items()):
            t=ct[0];p=gb.np.full(len(t),100. if key[1]=="CE" else 50.)
            if key[1]=="CE":
                p[(t//1440==first)&(t%1440>=562)]=50.007
                p[(t//1440==first+1)&(t%1440>=562)]=299.986
            D.opt[key]=(t,p.copy(),p.copy(),p.copy(),p.copy())
        raw=dict(general=dict(chart="spot",tf=1,win_from="09:15",win_to="09:23",sqoff="09:24",
                 capital=1000,lots=2,size_mode="compound",max_lots=10,slip=0,brokerage=0,charges_pct=0),
                 ind={},cases=[dict(on=True,name="Basket threshold",trigger="time",entry_time="09:20",
                 time_stop=2,basket={},legs=[dict(action="BUY",opt=opt,strike=dict(mode="offset",off=0),
                 sl=dict(mode="none"),tp=dict(mode="none")) for opt in ("CE","PE")])])
        # Same display name and overlapping exact contracts, but separate
        # original case index and opposite CE exposure.
        b=copy.deepcopy(raw["cases"][0]);b["legs"][0]["action"]="SELL"
        raw["cases"]=[raw["cases"][0],dict(on=False),b]
        for mode in ("compound","risk"):
            with self.subTest(mode=mode),patch.object(gb,"BASE_TF",1), \
                 patch.object(gb,"make_feed",side_effect=AssertionError("no provider")):
                configured=copy.deepcopy(raw)
                configured["general"].update(size_mode=mode,risk_pct=10)
                if mode=="risk":
                    for case in configured["cases"]:
                        if case.get("on"):case["basket"]={"mtm_sl":50}
                trades=gb.backtest(D,configured,light="trades")["trades"]
                own=[t for t in trades if t["case_index"]==0]
                self.assertEqual([t["net"] for t in own],[-499.93,999.93,0])
                # Old float addition is 499.99999999999994. Equity must be
                # exactly 1500 -> 3 units (not 2) on the third day.
                self.assertEqual([t["lots"] for t in own],[2,1,3])
                self.assertTrue(any(t["case_index"]==2 and t["net"]!=own[0]["net"] for t in trades))
                prior=[]
                for d in range(first,first+3):
                    extra=[dict(own[0],open=True,net=900000),
                           dict(own[0],date=gb.day_str(d),net=900000)]
                    rows=gb.paper_eval(D,configured,d*1440+565,closed=prior+extra)
                    self.assertEqual(rows,[t for t in trades if t["date"]==gb.day_str(d)])
                    prior.extend(rows)
                    prior=json.loads(json.dumps(gb.clean(prior),allow_nan=False))
                self.assertEqual(prior,trades)
                for bad in ([dict(own[0],open=None)],[own[0],copy.deepcopy(own[0])],
                            [dict(own[0],net=-499.931)]):
                    with self.assertRaisesRegex(ValueError,"Exact prior basket realized evidence unavailable"):
                        gb.paper_eval(D,configured,(first+1)*1440+565,closed=bad)
