from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from gb_backend.database.portfolio_speed_preview import fixed_holdings_speed,preview_speed,saved_book


def snapshot(data,*,count=None,complete=True,provider="kotak"):
    return dict(account_id="58719534-e757-4cd7-83c8-3fb0598cda59",provider=provider,
                observed_at="2026-12-11T18:00:00+05:30",account_identity_verified=True,
                reports={"holdings":dict(state="reported",complete=complete,data=data,count=len(data) if count is None else count)})


A=dict(symbol="AAA",segment="nse_cm",quantity=2)
B=dict(trading_symbol="BBB",exchange="BSE",segment="BSE_EQ",qty="1.0")
d0,d1,d2,d3=map(date.fromisoformat,("2026-12-08","2026-12-09","2026-12-11","2026-12-12"))


class Tests(TestCase):
    def test_full_scope_and_cutoff(self):
        state,holdings,total=saved_book(snapshot([A,B]))
        self.assertEqual((state,total),("available",2))
        holdings={k:Decimal(q) for k,q in holdings.items()}
        marks={("NSE","AAA"):{d0:Decimal(100),d1:Decimal(102),d2:Decimal(105),d3:Decimal(170)},
               ("BSE","BBB"):{d0:Decimal(100),d2:Decimal(100),d3:Decimal(170)}}
        state,covered,speed=fixed_holdings_speed(holdings,marks,d2)
        self.assertEqual((state,covered),("complete",2))
        self.assertEqual(speed["as_of"],d2.isoformat())
        self.assertEqual(speed["observation_count"],2)  # no imputed Dec 9 price
        self.assertEqual(speed["windows"]["1"]["value_change"],"10.0000")
        self.assertEqual(speed["windows"]["1"]["elapsed_units"],3)
        self.assertEqual(speed["windows"]["1"]["bps_per_unit"],"111.1111")

    def test_covered_subset_not_claimed_as_full(self):
        result=saved_book(snapshot([A,B]))
        state,covered,speed=fixed_holdings_speed(result[1],
           {("NSE","AAA"):{d0:Decimal(100),d1:Decimal(110)},("BSE","BBB"):{d2:Decimal(20)}},d2)
        self.assertEqual((state,covered),("covered_subset",1))
        self.assertEqual(speed["windows"]["1"]["return_bps"],"1000.0000")
        state,covered,speed=fixed_holdings_speed(result[1],
            {("NSE","AAA"):{d0:Decimal(100),d1:Decimal(110)},
             ("BSE","BBB"):{d2:Decimal(20),d3:Decimal(22)}},d3)
        self.assertEqual((state,covered,speed),("no_common_dates",2,None))

    def test_unknowns_failed_fenced_and_disclosed(self):
        for rows in ([A,A],[dict(A,exchange="BSE")],[dict(A,qty=3)],[dict(A,quantity=0)],
                     [dict(A,segment="fno")],[dict(A,symbol="")],[dict(A,quantity=True)]):
            with self.subTest(rows=rows):self.assertEqual(saved_book(snapshot(rows))[0],"unmapped_holdings")
        self.assertEqual(saved_book(snapshot([A],complete=False))[0],"incomplete_holdings")
        self.assertEqual(saved_book(snapshot([]))[0],"no_holdings")

    def test_single_stored_read_no_provider_and_separate_books(self):
        assigned=SimpleNamespace(service="reader")
        a=snapshot([A])
        b=snapshot([B],provider="dhan")
        b["account_id"]="99919534-e757-4cd7-83c8-3fb0598cda59"
        with patch("gb_backend.database.portfolio_speed_preview._stored_marks",return_value={
                ("NSE","AAA"):{d0:Decimal(100),d1:Decimal(110)},
                ("BSE","BBB"):{d0:Decimal(100),d2:Decimal(99)}}) as read:
            receipt=preview_speed(assigned,[a,b],now=datetime(2026,12,12,tzinfo=timezone.utc))
        read.assert_called_once_with(assigned,{("NSE","AAA"),("BSE","BBB")},d3)
        self.assertEqual([x["speed"]["windows"]["1"]["return_bps"] for x in receipt["accounts"]],["1000.0000","-100.0000"])
        self.assertFalse(receipt["broker_refreshed"])
        self.assertFalse(receipt["execution_eligible"])
        self.assertFalse(receipt["live"])

    def test_route_reuses_saved_reports_and_requires_bound_owner(self):
        from starlette.testclient import TestClient
        from desk_identity_api import create_app
        from pg_identity import PgIdentity

        auth=Mock(spec=PgIdentity)
        auth.market_reader=SimpleNamespace(service="reader")
        auth.me.return_value={"uid":"owner","role":"trader"}
        auth.portfolio_preview.return_value={"saved_reports":[]}
        origin="https://desk.example"
        app=create_app(None,origin,auth=auth,quant_test_build=True)
        path="/api/workspace/quant-lab/portfolio-speed"
        with TestClient(app,base_url=origin) as c:
            self.assertEqual(c.get(path,headers={"X-GB-Principal":"other"}).status_code,409)
            auth.portfolio_preview.assert_not_called()
            r=c.get(path,headers={"X-GB-Principal":"owner"})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["accounts"],[])
            self.assertFalse(r.json()["broker_refreshed"])
            self.assertEqual(r.headers["cache-control"],"no-store")
            auth.portfolio_preview.assert_called_once()
            auth.broker_portfolio.assert_not_called()
