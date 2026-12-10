"""Hand-calculated valuation and publication-date regression evidence."""
import unittest
from copy import deepcopy
from datetime import date
from decimal import Decimal

from gb_backend.database.valuation_ratios import valuation_ratios


def statement(sid,kind,period,filed,basis,**values):
    return dict(statement_id=sid,statement_type=kind,period_end=period,
                filing_date=filed,period_type=basis,values=values)


class ValuationRatioTests(unittest.TestCase):
    def setUp(self):
        self.as_of="2025-07-01"
        self.filings=[
            statement("income-FY25","income","2025-03-31","2025-05-10","annual",
                      net_income="500000",ebitda="800000"),
            statement("balance-FY25","balance","2025-03-31","2025-05-10","instant",
                      book_equity="2000000",total_debt="1000000",cash_and_equivalents="200000"),
            statement("dividend-FY25","dividend","2025-03-31","2025-06-01","annual",
                      dividends_per_share="3.00"),
        ]

    def calc(self,**overrides):
        args=dict(as_of=self.as_of,price="100",shares_outstanding=100000,
                  filings=self.filings)
        args.update(overrides)
        return valuation_ratios(**args)

    def unavailable(self,result,reason):
        self.assertIsNone(result["value"])
        self.assertEqual(result["status"],"unavailable")
        self.assertIn(reason,result["reasons"])
        self.assertIsNotNone(result["reason"])

    def test_hand_calculated_ratios_and_evidence(self):
        result=self.calc()
        # Market cap = 10m; EV = 10m + 1m - 0.2m = 10.8m.
        expected=dict(pe="20",pb="5",ev_ebitda="13.5",dividend_yield="3")
        fields={"pe":{"net_income":0},"pb":{"book_equity":1},
                "ev_ebitda":{"total_debt":1,"cash_and_equivalents":1,"ebitda":0},
                "dividend_yield":{"dividends_per_share":2}}
        for key,value in expected.items():
            with self.subTest(ratio=key):
                metric=result[key]
                self.assertEqual(metric["value"],Decimal(value))
                self.assertEqual(metric["status"],"observed")
                self.assertIsNone(metric["reason"])
                self.assertEqual(metric["reasons"],[])
                self.assertEqual(metric["evidence"]["price"]["value"],Decimal(100))
                self.assertEqual(metric["evidence"]["price"]["as_of"],self.as_of)
                if key!="dividend_yield":
                    self.assertEqual(metric["evidence"]["shares_outstanding"]["value"],Decimal(100000))
                for field,index in fields[key].items():
                    proof=metric["evidence"][field]
                    filing=self.filings[index]
                    self.assertEqual(proof["statement_id"],filing["statement_id"])
                    self.assertEqual(proof["filing_date"],filing["filing_date"])
                    self.assertEqual(proof["period_end"],filing["period_end"])
                    self.assertEqual(proof["period_type"],filing["period_type"])
                    self.assertEqual(proof["value"],Decimal(filing["values"][field]))
        self.assertEqual(result["dividend_yield"]["unit"],"percent")

    def test_future_filing_and_future_restatement_never_leak(self):
        baseline=self.calc()
        late=[
            statement("late-restatement","income","2025-03-31","2025-07-02","annual",
                      net_income=1000000,ebitda=1600000),
            statement("future-balance","balance","2025-06-30","2025-07-02","instant",
                      book_equity=5000000,total_debt=0,cash_and_equivalents=0),
            statement("future-dividend","dividend","2025-03-31","2025-07-02","annual",
                      dividends_per_share=100),
            # Even malformed financial terms in a later filing cannot affect
            # the value, reason or evidence visible at the earlier date.
            statement("future-bad","income","bad","2025-07-03","annual",net_income="NaN"),
        ]
        self.assertEqual(self.calc(filings=late+self.filings),baseline)
        revised=self.calc(as_of="2025-07-02",filings=late+self.filings)
        self.assertEqual(revised["pe"]["value"],Decimal(10))
        self.assertEqual(revised["pe"]["evidence"]["net_income"]["statement_id"],"late-restatement")
        self.assertEqual(revised["pb"]["value"],Decimal(2))
        self.assertEqual(revised["dividend_yield"]["value"],Decimal(100))
        empty=self.calc(as_of="2025-05-09")
        self.unavailable(empty["pe"],"missing_income_filing_as_of")
        self.assertIsNone(empty["pe"]["evidence"]["net_income"]["filing_date"])

    def test_missing_latest_field_not_replaced_by_old_statement(self):
        older=deepcopy(self.filings[0])
        older.update(statement_id="old",period_end="2024-03-31",filing_date="2024-05-01")
        del self.filings[0]["values"]["net_income"]
        result=self.calc(filings=[older]+self.filings)
        self.unavailable(result["pe"],"missing_net_income")
        self.assertEqual(result["pe"]["evidence"]["net_income"]["statement_id"],"income-FY25")
        self.assertEqual(result["ev_ebitda"]["value"],Decimal("13.5"))
        del self.filings[1]["values"]["cash_and_equivalents"]
        result=self.calc()
        self.unavailable(result["ev_ebitda"],"missing_cash_and_equivalents")
        self.assertEqual(result["pb"]["value"],Decimal(5))

    def test_negative_zero_and_legitimate_zero_dividend(self):
        self.filings[0]["values"].update(net_income=-1,ebitda=0)
        self.filings[1]["values"]["book_equity"]=-10
        self.filings[2]["values"]["dividends_per_share"]=0
        result=self.calc()
        self.unavailable(result["pe"],"negative_net_income")
        self.unavailable(result["pb"],"negative_book_equity")
        self.unavailable(result["ev_ebitda"],"zero_ebitda")
        self.assertEqual(result["dividend_yield"]["value"],Decimal(0))
        self.assertIsNone(result["dividend_yield"]["reason"])
        self.filings[0]["values"].update(net_income=0,ebitda=-10)
        self.filings[2]["values"]["dividends_per_share"]=-1
        result=self.calc()
        self.unavailable(result["pe"],"zero_net_income")
        self.unavailable(result["ev_ebitda"],"negative_ebitda")
        self.unavailable(result["dividend_yield"],"negative_dividends_per_share")

    def test_missing_price_and_shares_affect_only_dependent_ratios(self):
        result=self.calc(shares_outstanding=None)
        for key in ("pe","pb","ev_ebitda"):
            self.unavailable(result[key],"missing_shares_outstanding")
        self.assertEqual(result["dividend_yield"]["value"],Decimal(3))
        result=self.calc(price=None)
        for key in ("pe","pb","ev_ebitda","dividend_yield"):
            self.unavailable(result[key],"missing_price")
        for invalid in (0,-1,True,"NaN","Infinity","abc",float("inf")):
            with self.subTest(price=invalid):
                self.unavailable(self.calc(price=invalid)["pe"],"invalid_price")
        for invalid in (False,"0","1.5","NaN"):
            self.unavailable(self.calc(shares_outstanding=invalid)["pe"],"invalid_shares_outstanding")

    def test_stale_statement_boundary_and_explicit_override(self):
        self.assertEqual(self.calc(max_statement_age_days=92)["pe"]["value"],Decimal(20))
        stale=self.calc(max_statement_age_days=91)
        self.unavailable(stale["pe"],"stale_income_statement")
        self.assertEqual(stale["pe"]["evidence"]["net_income"]["filing_date"],"2025-05-10")
        self.unavailable(stale["pb"],"stale_balance_statement")
        self.unavailable(stale["dividend_yield"],"stale_dividend_statement")
        self.assertEqual(self.calc(as_of="2027-07-01",max_statement_age_days=None)["pe"]["value"],Decimal(20))
        self.unavailable(self.calc(as_of="2027-07-01")["pe"],"stale_income_statement")

    def test_quarterly_and_ytd_flows_not_annualized(self):
        quarterly=statement("Q1","income","2025-06-30","2025-07-01","quarter",
                            net_income=5000000,ebitda=9000000)
        self.assertEqual(self.calc(filings=self.filings+[quarterly]),self.calc())
        result=self.calc(filings=[quarterly])
        self.unavailable(result["pe"],"missing_income_filing_as_of")

    def test_newest_period_before_filing_order_and_conflicts(self):
        older=statement("old-restatement","income","2024-03-31","2025-07-01","annual",
                        net_income=1,ebitda=1)
        self.assertEqual(self.calc(filings=[older]+self.filings)["pe"]["value"],Decimal(20))
        conflict=deepcopy(self.filings[0])
        conflict["statement_id"]="other"
        conflict["values"]["net_income"]=1
        for rows in ([conflict]+self.filings,self.filings+[conflict]):
            result=self.calc(filings=rows)
            self.unavailable(result["pe"],"conflicting_income_filings")
            self.assertEqual(result["pb"]["value"],Decimal(5))

    def test_malformed_statement_dates_and_invalid_amounts(self):
        for filed,reason in ((None,"invalid_income_filing_date"),("bad","invalid_income_filing_date"),
                             ("2025-03-01","invalid_income_statement")):
            rows=deepcopy(self.filings)
            rows[0]["filing_date"]=filed
            self.unavailable(self.calc(filings=rows)["pe"],reason)
        for amount in ("NaN","Infinity",True,"bad"):
            rows=deepcopy(self.filings)
            rows[0]["values"]["net_income"]=amount
            self.unavailable(self.calc(filings=rows)["pe"],"invalid_net_income")
        self.filings[1]["values"]["total_debt"]=-1
        self.unavailable(self.calc()["ev_ebitda"],"negative_total_debt")
        self.filings[1]["values"].update(total_debt=0,cash_and_equivalents=0)
        self.assertEqual(self.calc()["ev_ebitda"]["value"],Decimal("12.5"))

    def test_date_object_and_order_independence_no_mutation(self):
        before=deepcopy(self.filings)
        self.assertEqual(self.calc(as_of=date(2025,7,1),filings=reversed(self.filings)),self.calc())
        self.assertEqual(self.filings,before)
        for age in (-1,True,1.5):
            with self.assertRaises(ValueError):
                self.calc(max_statement_age_days=age)


if __name__=="__main__":
    unittest.main()
