"""Research-grid aggregate semantics, missing evidence and units."""
from unittest import TestCase
from gb_backend.ai.research_sheet import evaluate_sheet


class AggregateTests(TestCase):
    def test_blank_and_text_references_are_not_numeric_observations(self):
        cells={"A1":"3","A2":"label","A4":"9","A5":"0",
               "B1":"=COUNT(A1 : A5)","B2":"=SUM(A1:A5)",
               "B3":"=AVG(A1:A5)","B4":"=MIN(A1:A5)",
               "B5":"=MAX(A1:A5)","B6":"=MEDIAN(A1:A5)",
               "B7":"=STDEV(A1:A5)","B8":"=COUNT(F1:F12)",
               "B9":"=SUM(F1:F12)","B10":"=A3+1"}
        out=evaluate_sheet(cells,[])
        values={k:v["value"] for k,v in out["cells"].items()}
        for key,value in {"B1":"3","B2":"12","B3":"4","B4":"0",
                          "B5":"9","B6":"3","B8":"0"}.items():
            self.assertEqual(values[key],value)
        self.assertAlmostEqual(float(values["B7"]),21**.5)
        self.assertEqual(out["cells"]["B9"]["error"],"UNAVAILABLE")
        self.assertEqual(out["cells"]["B10"]["error"],"VALUE")
        self.assertEqual(out["dependencies"]["B1"],["A1","A2","A3","A4","A5"])

    def test_missing_market_evidence_propagates_through_aggregates(self):
        cells={"A1":"NSE:FIXTURE","A2":"=GB.PRICE(A1)","A3":"1",
               "B1":"=COUNT(A2:A3)","B2":"=SUM(A2:A3)"}
        out=evaluate_sheet(cells,[])
        for key in ("A2","B1","B2"):
            self.assertEqual(out["cells"][key]["error"],"UNAVAILABLE")

    def test_market_formula_lineage_contains_units_and_exact_source(self):
        source=dict(exchange="NSE",symbol="FIXTURE",
            bars=[dict(day="2026-12-07",fetched_at="2026-12-07T11:00:00Z",
                       close="120",volume="0")],metrics={"rsi14":"60","sma20":"100"})
        cells={"A1":"NSE:FIXTURE","A2":"=GB.PRICE(A1)","A3":"=GB.VOLUME(A1)",
               "A4":"=GB.RSI(A1)","A5":"=GB.SMA20(A1)","B1":"=SUM(A2:A2)"}
        out=evaluate_sheet(cells,[source])
        for key,unit in {"A2":"INR","A3":"reported_volume","A4":"index_0_100","A5":"INR"}.items():
            self.assertEqual(out["evidence"][key][0]["unit"],unit)
            self.assertEqual(out["evidence"][key][0]["day"],"2026-12-07")
        self.assertEqual(out["cells"]["A3"]["value"],"0")
        self.assertEqual(out["lineage"]["B1"],out["evidence"]["A2"])
        self.assertFalse(out["execution_eligible"])
        self.assertFalse(out["live"])

    def test_fixed_point_output_bound_and_decimal_source_validation(self):
        from decimal import Decimal
        small="0."+"0"*69+"1"
        cells={"A1":small,"A2":"=A1*A1","A3":"=A2+1","A4":"=A1*0",
               "B1":"NSE:FIXTURE","B2":"=GB.PRICE(B1)*0"}
        source=dict(exchange="NSE",symbol="FIXTURE",bars=[dict(
            day="2026-12-07",fetched_at="2026-12-07T11:00:00Z",
            close=Decimal("1e21"))],metrics={})
        out=evaluate_sheet(cells,[source])["cells"]
        self.assertEqual(out["A1"]["value"],small)
        self.assertEqual(out["A2"]["error"],"NUM")
        self.assertEqual(out["A3"]["error"],"NUM")
        self.assertEqual(Decimal(out["A4"]["value"]),Decimal(0))
        self.assertEqual(out["B2"]["error"],"NUM")
        source["bars"][0]["close"]=Decimal("0e-9999")
        self.assertEqual(evaluate_sheet({"B1":"NSE:FIXTURE","B2":"=GB.PRICE(B1)"},[source])["cells"]["B2"]["value"],"0")

    def test_formula_display_and_view_are_independent_of_caller_decimal_context(self):
        from decimal import Inexact,ROUND_UP,ROUND_DOWN,localcontext
        cells={"A1":"=1/3","A2":"=2/3","A3":"=AVG(A1:A2)",
               "B1":"123456","B2":"=B1*2","C1":"NSE:FIXTURE",
               "C2":"=GB.PRICE(C1)/3"}
        settings={"formats":{"A1":{"kind":"percent","decimals":2},"C2":{"kind":"number","decimals":3}},
                  "view":{"sort_column":"A","direction":"asc","chart_column":"A"}}
        source=dict(exchange="NSE",symbol="FIXTURE",bars=[dict(day="2025-01-01",
                    fetched_at="2025-01-02T00:00:00Z",close="100",volume="10")],metrics={})
        expected=evaluate_sheet(cells,[source],settings)
        self.assertEqual(expected["cells"]["A1"]["value"],"0.3333333333333333333333333333")
        self.assertEqual(expected["cells"]["A1"]["display"],"33.33%")
        self.assertEqual(expected["cells"]["B2"]["value"],"246912")
        self.assertEqual(expected["cells"]["C2"]["display"],"33.333")
        self.assertEqual(expected["lineage"]["C2"],expected["evidence"]["C2"])
        for rounding in (ROUND_UP,ROUND_DOWN):
            with self.subTest(rounding=rounding),localcontext() as caller:
                caller.prec=9;caller.rounding=rounding;caller.Emax=4;caller.traps[Inexact]=True
                self.assertEqual(evaluate_sheet(cells,[source],settings),expected)
                self.assertEqual((caller.prec,caller.rounding,caller.Emax,caller.traps[Inexact]),
                                 (9,rounding,4,True))
