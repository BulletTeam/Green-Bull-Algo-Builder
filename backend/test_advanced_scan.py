from datetime import date,timedelta
from unittest import TestCase
from gb_backend.ai.advanced_scan import validate,evaluate

def rows(closes):
    return [dict(day=(date(2025,1,1)+timedelta(days=i)).isoformat(),
        fetched_at="2025-03-01T18:00:00+05:30",open=str(v),high=str(v),low=str(v),close=str(v),
        volume=None) for i,v in enumerate(closes)]

def cond(field,op,number,offset=0):
    return dict(left=dict(field=field,offset=offset),op=op,right=dict(number=number))

class AdvancedScanTests(TestCase):
    def test_nested_groups_and_unknown(self):
        r=rows([100,105,110])
        unknown=cond("rsi14","gt","65")
        yes=cond("close","gt","100")
        no=cond("close","lt","100")
        for group,children,expected in [
            ("all",[yes,unknown],"unknown"),("any",[yes,unknown],"match"),
            ("all",[no,unknown],"no_match"),("any",[no,unknown],"unknown")]:
            tree=validate(dict(group=group,children=children))
            result=evaluate(r,tree)
            self.assertEqual(result["state"],expected)
            self.assertEqual(len(result["conditions"]),2)
            self.assertIsNone(result["conditions"][1]["matched"])
        tree=validate(dict(group="all",children=[yes,dict(group="any",children=[no,yes])]))
        self.assertEqual(evaluate(r,tree)["state"],"match")
    def test_cross_and_offset(self):
        r=rows([95,100,105])
        self.assertEqual(evaluate(r,validate(cond("close","cross_above","100")))["state"],"match")
        self.assertEqual(evaluate(r,validate(cond("close","cross_above","100",1)))["state"],"no_match")
        self.assertEqual(evaluate(r,validate(cond("close","gt","0",10)))["state"],"unknown")
        self.assertEqual(evaluate([],validate(cond("close","gt","0")))["state"],"unknown")
        self.assertEqual(evaluate(r,validate(cond("volume","gt","0")))["state"],"unknown")
    def test_reuse_shared_indicator_math(self):
        r=rows(range(100,160))
        self.assertEqual(evaluate(r,validate(cond("sma20","eq","149.5")))["state"],"match")
        self.assertEqual(evaluate(r,validate(cond("rsi14","gt","65")))["state"],"match")
        self.assertEqual(evaluate(r,validate(cond("bollinger20_upper","gt","149.5")))["state"],"match")
    def test_invalid_rules_rejected(self):
        for invalid in (cond("close","exec","100"),cond("unknown","gt","1"),
                        cond("close","gt","NaN"),cond("close","gt","1",11),
                        dict(group="all",children=[]),dict(group="any",children=[cond("close","gt","0")]*13)):
            with self.assertRaises(ValueError):validate(invalid)

    def test_arithmetic_crossover_and_disabled_evidence(self):
        r=rows([95,100,105])
        expr=dict(math="multiply",left=dict(field="close",offset=0),right=dict(number="2"))
        rule=dict(left=expr,op="cross_above",right=dict(number="200"))
        disabled=dict(cond("close","lt","1"),enabled=False)
        tree=validate(dict(group="all",children=[rule,disabled]))
        out=evaluate(r,tree)
        self.assertEqual(out["state"],"match")
        self.assertEqual(out["conditions"][0]["left"],"210")
        self.assertEqual(out["conditions"][0]["previous_left"],"200")
        self.assertTrue(out["conditions"][1]["disabled"])
        zero=dict(math="divide",left=expr,right=dict(number="0"))
        self.assertEqual(evaluate(r,validate(dict(left=zero,op="gt",right=dict(number="0"))))["state"],"unknown")
        with self.assertRaises(ValueError):validate(dict(group="all",children=[disabled]))
        with self.assertRaises(ValueError):validate(dict(left=dict(math="pow",left=expr,right=expr),op="gt",right=dict(number="0")))
    def test_view_validation(self):
        from gb_backend.ai.advanced_scan import validate_view
        v=dict(tags=["Momentum"],columns=["symbol","state","volume"],sort="volume",state="all")
        self.assertEqual(validate_view(v),v)
        for invalid in (dict(v,tags=["A","a"]),dict(v,columns=["symbol"]),dict(v,sort="other"),dict(v,columns=["symbol","state","state"])):
            with self.assertRaises(ValueError):validate_view(invalid)

    def test_explicit_universe(self):
        from gb_backend.ai.advanced_scan import validate_universe
        self.assertEqual(validate_universe(["XYZ","ABC"]),["ABC","XYZ"])
        self.assertEqual(validate_universe([]),[])
        for invalid in (["ABC","ABC"],["abc"],["A;B"],["X"]*51,"ABC"):
            with self.assertRaises(ValueError):validate_universe(invalid)

    def test_history_window_contiguous_and_coverage(self):
        from datetime import date
        from gb_backend.ai.advanced_scan import history_window,history_coverage
        start=date(2025,9,29);end=date(2025,10,8)
        last,next_start=history_window(start,end)
        self.assertEqual((last,next_start),(date(2025,10,5),date(2025,10,6)))
        self.assertEqual(history_window(next_start,end),(end,None))
        self.assertEqual(history_window(end,end),(end,None))
        with self.assertRaises(ValueError):history_window(end,start)
        rows=[dict(day="2025-10-01",state="match"),dict(day="2025-09-30",state="match"),dict(day="2025-10-01",state="no_match"),dict(day=None,state="unknown")]
        self.assertEqual(history_coverage(rows,"2025-10-01"),dict(observed_on_cutoff=2,older_observation=1,unavailable=1,matched_on_cutoff=1,matched_older=1))
        with self.assertRaises(ValueError):history_coverage([dict(day="2025-10-02",state="match")],"2025-10-01")

    def test_configurable_indicators_share_builder_math_and_prefix(self):
        from gb_backend.ai.advanced_scan import indicator_value,indicator_operand
        import numpy as np
        r=rows([100+i+(i%7)*2 for i in range(80)])
        c=np.array([float(x["close"]) for x in r]);import sys
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
        import algo_builder as engine
        cases=[("rsi",{"period":7},engine.rsi_calc(c,7)[-1]),("adx",{"period":7,"smooth":9},engine.dmi_calc(c,c,c,7,9)[0][-1]),("macd_hist",{"fast":5,"slow":15,"signal":4},engine.macd_calc(c,5,15,4)[2][-1]),("bb_upper",{"period":15,"width":2.5},engine.bb_calc(c,15,2.5)[0][-1])]
        for name,params,expected in cases:
            operand=indicator_operand(dict(indicator=name,params=params,offset=0))
            self.assertAlmostEqual(float(indicator_value(r,operand)),float(expected))
            rule=validate(dict(left=operand,op="gt",right={"number":"-10000"}))
            self.assertEqual(evaluate(r,rule)["state"],"match")
            self.assertEqual(evaluate(r[:2],rule)["state"],"unknown")
            operand["offset"]=1
            result=evaluate(r,validate(dict(left=operand,op="gt",right={"number":"-10000"})))
            self.assertEqual(result["conditions"][0]["left"],indicator_value(r[:-1],operand))
        for bad in (dict(indicator="rsi",params={"period":True},offset=0),dict(indicator="macd",params={"fast":20,"slow":10,"signal":9},offset=0),dict(indicator="bb_upper",params={"period":20,"width":float("nan")},offset=0)):
            with self.assertRaises(ValueError):indicator_operand(bad)


    def test_adjacent_cutoff_transitions_distinguish_unknown_and_old_revisions(self):
        from gb_backend.ai.advanced_scan import history_transitions
        def row(i,day,state):
            return dict(instrument_id=str(i),day=day,state=state,conditions=[{"matched":state=="match"}])
        before=[row(1,"2025-10-01","no_match"),row(2,"2025-10-01","match"),row(3,None,"unknown"),row(4,"2025-10-01","no_match")]
        after=[row(1,"2025-10-02","match"),row(2,"2025-10-02","match"),row(3,"2025-10-02","match"),row(4,"2025-10-01","match"),row(5,None,"unknown"),row(6,"2025-10-02","no_match")]
        items,counts=history_transitions(after,before,"2025-10-02")
        self.assertEqual(counts,dict.fromkeys(("new_observation_match","continuing_match","prior_unknown_match","older_match","no_match","unknown"),1))
        self.assertEqual(items[0]["transition"]["prior_conditions"],before[0]["conditions"])
        self.assertNotIn("transition",after[0])
        with self.assertRaises(ValueError):history_transitions(after+[after[0]],before,"2025-10-02")
        with self.assertRaises(ValueError):history_transitions(after,before,"2025-10-01")

    def test_late_daily_and_completed_week_advance_observation_identity(self):
        from gb_backend.ai.advanced_scan import history_transitions
        old=[dict(instrument_id="1",day="2025-09-26",state="no_match")]
        newer=[dict(instrument_id="1",day="2025-10-03",state="match")]
        items,counts=history_transitions(newer,old,"2025-10-05")
        self.assertEqual(counts["new_observation_match"],1)
        self.assertTrue(items[0]["transition"]["observation_advanced"])
        self.assertFalse(items[0]["transition"]["on_cutoff_observation"])
        same=[dict(instrument_id="1",day="2025-10-03",state="no_match")]
        items,counts=history_transitions(newer,same,"2025-10-06")
        self.assertEqual(counts["older_match"],1)
        self.assertFalse(items[0]["transition"]["observation_advanced"])
        with self.assertRaises(ValueError):
            history_transitions(newer,[dict(old[0],state="invalid")],"2025-10-05")
        with self.assertRaises(ValueError):
            history_transitions([dict(newer[0],day=None)],old,"2025-10-05")

    def test_integral_band_width_canonicalizes_for_browser_evidence(self):
        from gb_backend.ai.advanced_scan import indicator_operand
        from gb_backend.ai.research_evidence import canonical
        a=indicator_operand(dict(indicator="bb_upper",params={"period":20,"width":2.0},offset=0))
        b=indicator_operand(dict(indicator="bb_upper",params={"period":20,"width":2},offset=0))
        self.assertIs(type(a["params"]["width"]),int)
        self.assertEqual(canonical(a),canonical(b))

    def test_history_rejects_noncanonical_and_impossible_observation_dates(self):
        from gb_backend.ai.advanced_scan import history_coverage,history_transitions

        cutoff='2025-03-01'
        current=dict(instrument_id='fixture-current',state='match',day=cutoff)
        for day in ('2025-02-30','2025-02-00','20250228'):
            past=dict(instrument_id='fixture-other',state='match',day=day)
            with self.subTest(day=day):
                with self.assertRaises(ValueError):
                    history_coverage([past],cutoff)
                # Even a prior instrument absent from the current page is
                # evidence, not a reason to skip validation of the old row.
                with self.assertRaises(ValueError):
                    history_transitions([current],[past],cutoff)
        with self.assertRaises(ValueError):
            history_coverage([dict(current,day=None)],cutoff)
        self.assertEqual(history_coverage([dict(current,state='unknown',day=None)],cutoff)['unavailable'],1)

    def test_prior_cutoff_never_includes_same_day_or_future_even_for_unlisted_symbols(self):
        from gb_backend.ai.advanced_scan import history_coverage,history_transitions

        cutoff="2025-03-01"
        current=[dict(instrument_id="selected",day=cutoff,state="match")]
        def prior(day):
            return [dict(instrument_id="other",day=day,state="match")]
        for day in (cutoff,"2025-03-02"):
            with self.subTest(prior_day=day),self.assertRaisesRegex(ValueError,"after cutoff"):
                history_transitions(current,prior(day),cutoff)
        clean,counts=history_transitions(current,prior("2025-02-28"),cutoff)
        self.assertEqual(counts["prior_unknown_match"],1)
        self.assertEqual(sum(counts.values()),1)
        self.assertIsNone(clean[0]["transition"]["prior_observation_day"])
        # An empty page still has a cutoff; a malformed one cannot be sealed
        # as a legitimate no-data result.
        with self.assertRaises(ValueError):
            history_coverage([],"20250301")
        with self.assertRaises(ValueError):
            history_transitions([],[],"2025-02-29")


class ChartIndicatorTests(TestCase):
    @staticmethod
    def candles(n, *, start=1_740_000_000_000, step=60_000):
        return [dict(time_ms=start+i*step, open=100+i, high=102+i, low=99+i,
                     close=101+i, volume=10+i) for i in range(n)]

    def calculate(self, bars, keys, **kwargs):
        from gb_backend.ai.advanced_scan import calculate_chart_indicators
        requests = [dict(id=k) if isinstance(k, str) else k for k in keys]
        return calculate_chart_indicators(bars, requests, **kwargs)

    def test_full_catalog_groups_are_calculated_and_json_safe(self):
        import json
        from gb_backend.ai.advanced_scan import chart_indicator_catalog
        catalog = chart_indicator_catalog()
        catalog_ids = [item["id"] for item in catalog["indicators"] if "intraday" not in item["requires"]]
        candles = self.candles(60)
        result = {}
        for start in range(0, len(catalog_ids), catalog["max_selections"]):
            response = self.calculate(candles, catalog_ids[start:start+catalog["max_selections"]])
            json.dumps(response, allow_nan=False)
            self.assertEqual(response["timestamps_ms"], [r["time_ms"] for r in candles])
            result.update((item["id"], item) for item in response["indicators"])
        self.assertEqual(set(result), set(catalog_ids))
        self.assertTrue(all(item["state"] == "observed" for item in result.values()))
        self.assertEqual(result["sma"]["series"]["value"][-1], 150.5)
        self.assertEqual(result["ema"]["series"]["value"][18], None)
        self.assertEqual(result["rsi"]["series"]["value"][-1], 100)
        self.assertEqual(result["donchian"]["series"]["upper"][-1], 160)
        self.assertEqual(result["atr"]["series"]["value"][-1], 3)
        self.assertEqual(result["dmi"]["series"]["adx"][25], None)
        self.assertEqual(result["dmi"]["series"]["di_minus"][-1], 0)
        self.assertEqual(result["supertrend"]["series"]["direction"][-1], 1)
        macd = result["macd"]["series"]
        self.assertAlmostEqual(macd["line"][-1] - macd["signal"][-1], macd["histogram"][-1])
        bb = result["bollinger"]["series"]
        self.assertAlmostEqual(bb["upper"][-1] + bb["lower"][-1], 2*bb["middle"][-1])
        width = result["bb_width"]["series"]["value"]
        self.assertIsNone(width[18])
        self.assertAlmostEqual(width[-1], (bb["upper"][-1] - bb["lower"][-1])/bb["middle"][-1])

    def test_closed_series_and_config_validation(self):
        candles = self.candles(3)
        for bad in (list(reversed(candles)), [dict(candles[0], closed=False)],
                    [dict(candles[0], high=1)], [dict(candles[0], volume=-1)],
                    [dict(candles[0], open=float("inf"))]):
            with self.assertRaises(ValueError):
                self.calculate(bad, ["sma"])
        for bad in (["ADX"], ["sma", "sma"],
                    [dict(id="sma", params={"period": True})],
                    [dict(id="macd", params={"fast": 40, "slow": 26})],
                    [dict(id="bollinger", params={"width": float("nan")})]):
            with self.assertRaises(ValueError):
                self.calculate(candles, bad)
        response = self.calculate(candles, [{"id": "sma", "params": {"period": 2, "source": "high"}}])
        self.assertEqual(response["indicators"][0]["series"]["value"], [None, 102.5, 103.5])

    def test_unknown_volume_and_unreviewed_gap_stay_visible(self):
        candles = self.candles(6)
        candles[3]["volume"] = None
        candles[2]["volume"] = 0
        candles.pop(1)
        response = self.calculate(candles, ["volume", dict(id="rvol", params={"period": 2}),
                                         dict(id="sma", params={"period": 2}), "vwap"], timeframe_seconds=60)
        volume, rvol, sma, vwap = response["indicators"]
        self.assertEqual(volume["series"]["value"], [10, 0, None, 14, 15])
        self.assertEqual(rvol["series"]["value"][:4], [None]*4)
        self.assertEqual(sma["series"]["value"], [None, None, 103.5, 104.5, 105.5])
        self.assertEqual(vwap["state"], "unavailable")
        self.assertEqual(vwap["reason"], "reviewed_intraday_session_required")

    def test_reviewed_session_studies_no_lookahead_and_no_volume_fallback(self):
        start, dt = 1_740_000_000_000, 60_000
        later = start+300*dt
        opening = self.candles(8, start=start)
        next_day = self.candles(8, start=later)
        sessions = [(start, start+8*dt), (later, later+8*dt)]
        keys = ["vwap", dict(id="orb", params={"minutes": 3}), "pivots", "cpr", "smc"]
        response = self.calculate(opening+next_day, keys, timeframe_seconds=60, reviewed_sessions=sessions)
        vwap, orb, pivots, cpr, smc = response["indicators"]
        self.assertAlmostEqual(vwap["series"]["value"][0], (102+99+101)/3)
        self.assertAlmostEqual(vwap["series"]["value"][0], vwap["series"]["value"][8])
        self.assertEqual(orb["series"]["high"][:4], [None, None, 104, 104])
        self.assertEqual(pivots["series"]["pivot"][:8], [None]*8)
        self.assertAlmostEqual(pivots["series"]["pivot"][8], (109+99+108)/3)
        self.assertGreaterEqual(cpr["series"]["top"][8], cpr["series"]["bottom"][8])
        self.assertEqual(smc["series"]["bos"][:7], [None]*6+[0])
        self.assertIsNone(smc["series"]["bos"][8])
        self.assertTrue(all(item["state"] == "observed" for item in response["indicators"]))
        opening[1]["volume"] = None
        opening[0]["volume"] = 0
        response = self.calculate(opening[:3] + next_day, keys, timeframe_seconds=60, reviewed_sessions=sessions)
        self.assertEqual(response["indicators"][0]["series"]["value"][:3], [None]*3)
        self.assertEqual(response["indicators"][2]["state"], "unavailable")

    def test_structure_publishes_only_on_confirmation(self):
        start, dt = 1_740_000_000_000, 60_000
        candles = [dict(time_ms=start+i*dt, high=v+5, low=v-5, open=v, close=v)
                   for i, v in enumerate((100, 101, 102, 110, 103, 102, 101, 118))]
        result = self.calculate(candles, ["smc"], timeframe_seconds=60,
                                reviewed_sessions=[(start, start+8*dt)])["indicators"][0]
        self.assertEqual(result["series"]["swing_high"], [None]*6+[115, 115])
        self.assertEqual(result["series"]["bos"], [None]*6+[0, 1])

    def test_reviewed_short_final_bar_does_not_fake_full_opening_range(self):
        start, step = 1_740_000_000_000, 180_000
        later = start + 300*step
        candles = self.candles(2,start=start,step=step)
        candles[-1]["end_ms"] = start + step + 60_000
        nxt = self.candles(1,start=later,step=step)
        studies = self.calculate(candles+nxt, ["pivots", "cpr", dict(id="orb",params={"minutes":6})],
                                  timeframe_seconds=180,
                                  reviewed_sessions=[(start,candles[-1]["end_ms"]), (later,later+step)])
        pivots,cpr,orb = studies["indicators"]
        self.assertAlmostEqual(pivots["series"]["pivot"][-1], (103+99+102)/3)
        self.assertEqual(cpr["state"], "observed")
        self.assertEqual(orb["state"], "unavailable")
