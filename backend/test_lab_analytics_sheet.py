from datetime import datetime,timezone
from unittest import TestCase
from gb_backend.ai.research_sheet import evaluate_sheet,validate_cells
from gb_backend.ai.lab_analytics import catalog_groups,validate_draft,portfolio_extras

class ResearchSheetTests(TestCase):
    def test_arithmetic_references_ranges_and_market_data(self):
        r=dict(symbol="FIXTURE",exchange="NSE",bars=[dict(day="2025-01-01",fetched_at="2025-01-02T00:00:00Z",close="120",volume="50")],metrics={"rsi14":"60","sma20":"100"})
        cells={"A1":"NSE:FIXTURE","B1":"=GB.PRICE(A1)","B2":"=GB.RSI(A1)","C1":"=SUM(B1:B2)","C2":"=AVG(B1:B2)","D1":"=(C1-C2)*2","D2":"=GB.VOLUME(A1)"}
        out=evaluate_sheet(cells,[r])
        self.assertEqual(out["cells"]["C1"]["value"],"180")
        self.assertEqual(out["cells"]["C2"]["value"],"90")
        self.assertEqual(out["cells"]["D1"]["value"],"180")
        self.assertEqual(out["evidence"]["B1"][0]["day"],"2025-01-01")
        self.assertEqual(evaluate_sheet(cells,[])["cells"]["B1"]["error"],"UNAVAILABLE")
    def test_cycles_errors_and_disallowed_code(self):
        cells={"A1":"=B1","B1":"=A1","C1":"=1/0","D1":"=__import__('os')","D2":"=2**100","A2":"=GB.PRICE('OTHER')"}
        r=evaluate_sheet(cells,[])["cells"]
        self.assertEqual(r["A1"]["error"],"CYCLE")
        self.assertEqual(r["B1"]["error"],"CYCLE")
        self.assertEqual(r["C1"]["error"],"DIV0")
        for k in ("D1","D2","A2"):self.assertEqual(r[k]["error"],"FORMULA")
        with self.assertRaises(ValueError):validate_cells({"Z99":"1"})
    def test_portfolio_weights_and_missing_correlation(self):
        members=[dict(exchange="NSE",symbol="A",weight="1"),dict(exchange="NSE",symbol="B",weight="3")]
        result=[dict(symbol="A",bars=[]),dict(symbol="B",bars=[])]
        r=portfolio_extras(members,result)
        self.assertEqual(r["concentration"]["hhi"],"0.6250")
        self.assertIsNone(r["correlation"][0]["correlation"])
        self.assertEqual(r["isolated_stress"][0]["basket_return_pct"],"-5.0000")

class CatalogTests(TestCase):
    def test_exact_catalog_identity_and_sides(self):
        spot=dict(exchange="NSE",segment="CASH",exchange_token="1",trading_symbol="NIFTY",instrument_type="INDEX",groww_symbol="NSE-NIFTY")
        def option(typ,token):
            return dict(exchange="NSE",segment="FNO",exchange_token=token,trading_symbol="FIXTURE",instrument_type=typ,
                groww_symbol="NSE-"+typ,underlying_symbol_raw="NIFTY",underlying_exchange_token_raw="1",
                expiry_date_raw="2026-12-31",strike_price_raw="26000",lot_size_raw="65",tick_size_raw="0.05")
        catalog={"spot":spot,"ce":option("CE","2"),"pe":option("PE","3")}
        now=datetime(2026,12,1,4,tzinfo=timezone.utc)
        rows=catalog_groups("NIFTY",catalog,now)["2026-12-31"]
        self.assertEqual({r["option_type"] for r in rows},{"CE","PE"})
        self.assertEqual({r["lot_size"] for r in rows},{65})
        catalog["ce"]["underlying_exchange_token_raw"]="999"
        with self.assertRaises(ValueError):catalog_groups("NIFTY",catalog,now)
    def test_model_draft_validation(self):
        draft=dict(underlying="NIFTY",spot="26000",valuation_day="2026-12-01",rate_pct="7",legs=[
            dict(expiry="2026-12-31",option_type="CE",strike="26000",quantity=65,side="BUY",entry="100",iv_pct="20",exchange_token="2")])
        self.assertEqual(validate_draft(draft)["legs"][0]["quantity"],65)
        draft["legs"][0]["iv_pct"]="NaN"
        with self.assertRaises(ValueError):validate_draft(draft)
