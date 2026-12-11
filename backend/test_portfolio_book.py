from copy import deepcopy
from unittest import TestCase
from uuid import uuid4
from gb_backend.ai.portfolio_book import validate_book,imported_book,decimal_text,validated_close_history
from gb_backend.ai.lab_layout import validate
from decimal import Decimal


def member(symbol,exchange="NSE"):
    return dict(exchange=exchange,symbol=symbol,weight="1")


def position(symbol,quantity="2",price="100",sector=None):
    return dict(instrument="NSE:"+symbol,quantity=quantity,entry_price=price,sector=sector)


def book(*positions):
    return dict(cash="100",positions=list(positions),scenarios=[])


class PositionBookValidationTests(TestCase):
    def test_order_and_exact_decimal_values(self):
        members=[member("A"),member("B")]
        b=book(position("B","0.123456","1.234567","  Finance "),position("A"))
        r=validate_book("portfolio",members,b)
        self.assertEqual([p["instrument"] for p in r["positions"]],["NSE:A","NSE:B"])
        self.assertEqual(r["positions"][1]["quantity"],"0.123456")
        self.assertEqual(r["positions"][1]["entry_price"],"1.234567")
        self.assertEqual(r["positions"][1]["sector"],"Finance")
        self.assertEqual(r,validate_book("portfolio",members,r))

    def test_reject_foreign_duplicate_and_credential_fields(self):
        members=[member("A")]
        for b in (book(position("B")),book(position("A"),position("A")),
                  book(dict(position("A"),account_id="private")),dict(book(),token="secret")):
            with self.subTest(b=b):
                with self.assertRaises(ValueError):validate_book("portfolio",members,b)

    def test_invalid_decimals(self):
        for value in ("NaN","Infinity","1e2","-1","0","0.0000001","100000000000000",1.2):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):validate_book("portfolio",[member("A")],book(position("A",value)))
        for value in ("-1","1.001","1000000000001","NaN"):
            with self.assertRaises(ValueError):validate_book("portfolio",[],dict(book(),cash=value))
        self.assertEqual(decimal_text("0.00",Decimal(0),Decimal(1),2),"0.00")

    def test_optional_cost_and_user_classification(self):
        p=position("A",price=None)
        r=validate_book("portfolio",[member("A")],book(p))
        self.assertIsNone(r["positions"][0]["entry_price"])
        for value in ("<script>","x"*61,"\n","?"):
            with self.assertRaises(ValueError):
                validate_book("portfolio",[member("A")],book(dict(p,sector=value)))

    def test_scenario_bounds(self):
        b=book(position("A"))
        b["scenarios"]=[dict(name="Bear case",shocks={"NSE:A":"-100"},cost="2.50")]
        r=validate_book("portfolio",[member("A")],b)
        self.assertEqual(r["scenarios"],b["scenarios"])
        for changes in (dict(shocks={"NSE:B":"-10"}),dict(shocks={"NSE:A":"-101"}),
                        dict(shocks={"NSE:A":"200.01"}),dict(cost="-1"),dict(name="")):
            bad=deepcopy(b);bad["scenarios"][0].update(changes)
            with self.assertRaises(ValueError):validate_book("portfolio",[member("A")],bad)
        bad=deepcopy(b);bad["scenarios"]*=2
        with self.assertRaises(ValueError):validate_book("portfolio",[member("A")],bad)
        bad=deepcopy(b);bad["scenarios"]=[dict(b["scenarios"][0],name=str(i)) for i in range(7)]
        with self.assertRaises(ValueError):validate_book("portfolio",[member("A")],bad)

    def test_import_drops_owner_and_holding_identifiers(self):
        raw=[dict(exchange="NSE",symbol="A",quantity="2.123456",average_price="100.100000",
                  holding_id="private",revision=7,cost_basis="212.5579456")]
        b=imported_book(raw)
        self.assertEqual(b,dict(cash="0",positions=[position("A","2.123456","100.1")],scenarios=[]))
        self.assertEqual(validate_book("portfolio",[member("A")],b),b)

    def test_persisted_context_and_pinned_selection(self):
        m=[member("A")];b=book(position("A"))
        lab_id=str(uuid4());group_id=str(uuid4())
        context=dict(members=m,strategy=None,book=b)
        lab=dict(id=lab_id,name="Book",kind="portfolio",members=m,strategy=None,book=b,
                 groups=[dict(id=group_id,name="Pinned group",context=context)],
                 panels=[dict(id=str(uuid4()),tool="allocation",wide=False,note="",group_id=group_id),
                         dict(id=str(uuid4()),tool="performance",wide=True,note="",context=context)])
        layout=dict(active=lab_id,labs=[lab])
        self.assertEqual(validate(layout),layout)
        broken=deepcopy(layout);broken["labs"][0]["members"]=[]
        with self.assertRaises(ValueError):validate(broken)
        broken=deepcopy(layout);broken["labs"][0]["kind"]="stock"
        with self.assertRaises(ValueError):validate(broken)
        broken=deepcopy(layout);broken["labs"][0]["panels"][1]["context"]["book"]["positions"][0]["instrument"]="NSE:B"
        with self.assertRaises(ValueError):validate(broken)


    def test_broker_portfolio_keeps_accounts_separate_and_partial(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from gb_backend.workspace.portfolio import PortfolioMixin
        owner,a,b=uuid4(),uuid4(),uuid4()
        selected={a:dict(provider="dhan",canonical_account_id="A",envelope=b"a"),
                  b:dict(provider="upstox",canonical_account_id="B",envelope=None)}
        def query(c,sql,**kw):
            self.assertEqual(kw["u"],owner)
            result=Mock();result.mappings.return_value.first.return_value=selected[kw["i"]]
            return result
        host=SimpleNamespace(workspace=lambda _:nullcontext((object(),owner)),native_account_snapshot=Mock(
            return_value=dict(provider="dhan",account_id=str(a),account_ucc_matched=True,complete=False,
                live_orders_enabled=False,reports={"holdings":{"state":"observed","complete":True,"data":[]}})))
        with patch("gb_backend.workspace.portfolio.q",side_effect=query):
            out=PortfolioMixin.broker_portfolio(host,"fixture",{"account_ids":[str(a),str(b)]})
        host.native_account_snapshot.assert_called_once_with("fixture",{"id":str(a)})
        self.assertFalse(out["complete"])
        self.assertEqual(out["accounts"][0]["reports"]["holdings"]["data"],[])
        self.assertEqual(out["accounts"][0]["reports"]["orders"]["state"],"unavailable")
        self.assertEqual(out["accounts"][1]["reason"],"credentials_missing")
        self.assertIsNone(out["account_total_pnl"])
        self.assertFalse(out["execution_eligible"])


    def test_kotak_portfolio_opens_a_missing_read_only_session_once(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from gb_backend.workspace.portfolio import PortfolioMixin
        from desk_auth import Denied
        owner,account=uuid4(),uuid4()
        request={"account_ids":[str(account)]}
        book=dict(ok=True,complete=True,data=[])
        report=dict(provider="kotak",account_id=str(account),complete=True,account_independently_verified=True,
            live_orders_enabled=False,observed_at="2026-12-10T09:00:00+05:30",
            reports={**{kind:book for kind in ("holdings","positions","orders","trades")},
                     "limits":dict(ok=True,complete=True,data={"available_margin":"50000"})})
        def query(c,sql,**values):
            self.assertEqual(values,dict(u=owner,i=account))
            out=Mock()
            out.mappings.return_value.first.return_value=dict(provider="kotak",canonical_account_id="FIXTURE",envelope=b"fixture")
            return out
        host=SimpleNamespace(workspace=lambda _:nullcontext((object(),owner)),
            kotak_session_refresh=Mock(side_effect=Denied("kotak_session_required")),
            _kotak_snapshot=Mock(return_value=report))
        with patch("gb_backend.workspace.portfolio.q",side_effect=query):
            result=PortfolioMixin.broker_portfolio(host,"fixture",request)
            host.kotak_session_refresh.assert_called_once_with("fixture",{"id":str(account)})
            host._kotak_snapshot.assert_called_once_with("fixture",{"id":str(account)},"auto")
            self.assertTrue(result["complete"])
            self.assertEqual(result["accounts"][0]["reports"]["limits"]["data"]["available_margin"],"50000")
            host._kotak_snapshot.reset_mock()
            host.kotak_session_refresh.side_effect=Denied("rate_limited")
            result=PortfolioMixin.broker_portfolio(host,"fixture",request)
            self.assertEqual(result["accounts"][0]["reason"],"rate_limited")
            host._kotak_snapshot.assert_not_called()
            self.assertFalse(result["live_orders_enabled"])

    def test_unified_broker_portfolio_never_certifies_truncated_or_untimed_data(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock,patch
        from gb_backend.workspace.portfolio import PortfolioMixin
        owner,account=uuid4(),uuid4()
        stored=dict(provider="dhan",canonical_account_id="DHANFIXTURE",envelope=b"fixture")
        def query(c,sql,**params):
            self.assertEqual((params["u"],params["i"]),(owner,account))
            result=Mock()
            result.mappings.return_value.first.return_value=stored
            return result
        report=dict(provider="dhan",account_id=str(account),account_ucc_matched=True,
            complete=True,live_orders_enabled=False,observed_at="2026-12-10T09:00:00+05:30",
            reports={kind:dict(state="observed",complete=True,data=[])
                for kind in ("holdings","positions","orders","trades")})
        report["reports"]["limits"]=dict(state="observed",complete=True,data={"available_margin":"50000"})
        reports=report["reports"]
        host=SimpleNamespace(workspace=lambda _:nullcontext((object(),owner)),
            native_account_snapshot=Mock(return_value=report))
        def read():
            with patch("gb_backend.workspace.portfolio.q",side_effect=query):
                return PortfolioMixin.broker_portfolio(host,"fixture",{"account_ids":[str(account)]})["accounts"][0]
        self.assertTrue(read()["complete"])
        reports["orders"]["count"]=30  # few retained rows are not an empty order book
        result=read()
        self.assertFalse(result["complete"])
        self.assertEqual(result["reports"]["orders"]["state"],"partial")
        self.assertEqual(result["reports"]["orders"]["count"],30)
        del reports["orders"]["count"]
        report["observed_at"]="2026-12-10T09:00:00"
        result=read()
        self.assertFalse(result["complete"])
        self.assertIsNone(result["observed_at"])
        self.assertEqual(result["reason"],"observation_time_unavailable")
        report["observed_at"]="2026-12-10T09:00:00+05:30"
        reports["limits"]={"applicable":False,"state":"observed","data":{"fake":"unsupported"}}
        reports["extra"]={"state":"observed","data":{"should_not_leave_adapter":"fixture"}}
        result=read()
        self.assertFalse(result["complete"])
        self.assertNotIn("extra",result["reports"])
        self.assertEqual(result["reports"]["limits"]["state"],"unavailable")
        self.assertIsNone(result["reports"]["limits"]["data"])


    def test_only_verified_groww_segment_omissions_are_not_applicable(self):
        from gb_backend.workspace.portfolio import _portfolio_book
        inactive=dict(ok=False,error="segment_not_active",applicable=False)
        self.assertEqual(_portfolio_book("groww","trades_fno",inactive)["state"],"not_applicable")
        self.assertEqual(_portfolio_book("groww","holdings",inactive)["state"],"unavailable")
        self.assertEqual(_portfolio_book("kotak","orders",inactive)["state"],"unavailable")
        self.assertEqual(_portfolio_book("groww","trades_fno",dict(inactive,error="unavailable"))["state"],"unavailable")
        wrong_type=dict(ok=True,complete=True,data={"orders":[]})
        self.assertEqual(_portfolio_book("dhan","orders",wrong_type)["state"],"unavailable")
        over_limit=dict(ok=True,complete=True,data=[{}]*201)
        book=_portfolio_book("groww","positions_cash",over_limit)
        self.assertEqual((book["state"],book["count"],len(book["data"])),("partial",201,200))

    def test_import_exact_without_decimal_context_rounding(self):
        from decimal import localcontext
        raw=[dict(exchange="NSE",symbol="A",quantity="123456789.123456",average_price="100.100000")]
        with localcontext() as ctx:
            ctx.prec=6
            self.assertEqual(imported_book(raw)["positions"][0]["quantity"],"123456789.123456")
        for bad in ([raw[0],raw[0]],[dict(raw[0],quantity="1e10000")],
                    [dict(raw[0],average_price="NaN")],[dict(raw[0],symbol="bad symbol")]):
            with self.subTest(bad=bad),self.assertRaises(ValueError):imported_book(bad)

    def test_selected_history_rejects_wrong_identity_dates_and_prices(self):
        m=member("A")
        row=dict(day="2025-01-01",close="100")
        evidence=dict(exchange="NSE",symbol="A",bars=[row])
        self.assertEqual(validated_close_history(evidence,m),{"2025-01-01":Decimal("100")})
        for bad in (dict(evidence,symbol="B"),dict(evidence,live=True),dict(evidence,bars=[row,row]),
                    dict(evidence,bars=[dict(row,day="20250101")]),dict(evidence,bars=[dict(row,close="0")]),
                    dict(evidence,bars=[dict(row,close="NaN")])):
            with self.subTest(bad=bad),self.assertRaises(ValueError):validated_close_history(bad,m)
        with self.assertRaises(ValueError):validate_book("portfolio",[m,m],book(position("A")))

    def test_shared_price_contract_and_observed_interval_durations(self):
        from gb_backend.ai.lab_layout import portfolio
        from gb_backend.ai.portfolio_book import interval_coverage
        m=member("A")
        rows=[dict(day="2025-01-01",close="100"),dict(day="2025-01-03",close="110")]
        evidence=dict(exchange="NSE",symbol="A",bars=rows)
        self.assertEqual(portfolio([m],[evidence])["return_pct"],"10.0000")
        for bad in (dict(evidence,live=0),dict(evidence,execution_eligible=0),
                    *[dict(evidence,bars=[dict(rows[0],close=x)]) for x in
                      ("1_00"," 100 ","1e00000001",True,["100"],"1"*65)]):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                validated_close_history(bad,m)
            with self.assertRaises(ValueError):portfolio([m],[bad])
        self.assertEqual(portfolio([m],[dict(bars=rows)])["return_pct"],"10.0000")
        coverage=interval_coverage(["2025-01-01","2025-01-03","2025-01-06"])
        self.assertEqual(coverage,dict(first_day="2025-01-01",last_day="2025-01-06",
            observed_intervals=2,elapsed_calendar_days=5,shortest_calendar_days=2,
            longest_calendar_days=3,equal_duration=False))
        self.assertIsNone(interval_coverage(["2025-01-01"])["equal_duration"])
        with self.assertRaises(ValueError):interval_coverage(["2025-01-02","2025-01-01"])


    def test_pinned_book_quantities_are_detached_when_master_changes(self):
        from gb_backend.ai.lab_analytics import context_snapshot, accepts_context_result
        owner,lid,follow,pin=(str(uuid4()) for _ in range(4))
        selection=[member("A")]
        baseline=book(position("A","2.000001","100.50"))
        layouts=dict(active=lid,labs=[dict(id=lid,name="Positions",kind="portfolio",members=selection,
            strategy=None,book=deepcopy(baseline),panels=[
                dict(id=follow,tool="allocation",wide=False,note=""),
                dict(id=pin,tool="performance",wide=False,note="",
                     context=dict(members=selection,strategy=None,book=deepcopy(baseline)))])])
        settings=dict(owner_id=owner,lab_id=lid,timeframe="1d")
        a=context_snapshot(layouts,revision=4,**settings)
        layouts["labs"][0]["book"]["positions"][0]["quantity"]="4.125001"
        b=context_snapshot(layouts,revision=5,**settings)
        get=lambda snap, panel:snap["panels"][panel]["scope"]["selection"]["book"]["positions"][0]["quantity"]
        self.assertEqual(get(b,follow),"4.125001")
        self.assertEqual(get(a,follow),get(b,pin))
        self.assertEqual(get(b,pin),"2.000001")
        self.assertFalse(accepts_context_result(b,pin,a["panels"][pin]["ticket"]))
        self.assertFalse(b["execution_eligible"])


class BrokerPortfolioHTTPTests(TestCase):
    def test_report_endpoint_requires_an_explicit_same_origin_owned_selection(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from starlette.testclient import TestClient
        from gb_backend.web.desk_identity_api import COOKIE,create_app
        from gb_backend.security.desk_auth import Denied

        origin="https://desk.example"
        owned,other=str(uuid4()),str(uuid4())
        endpoint="/api/workspace/brokers/portfolio"
        unsupported=lambda *a,**kw: None
        shape={name:unsupported for name in ("notes","add_note","delete_note","deactivate",
               "admin_users","reactivate","imports","import_snapshot","holdings")}

        def fetch(token, request):
            if request["account_ids"] != [owned]:
                raise Denied("not_found")
            self.assertEqual(token,"fixture-session")
            return {"source":"selected_broker_observations",
                    "accounts":[{"account_id":owned,"provider":"dhan","state":"partial","reports":{}}],
                    "complete":False,"live_orders_enabled":False}

        report=Mock(side_effect=fetch)
        app=create_app(None,origin,auth=SimpleNamespace(**shape,broker_portfolio=report))
        with TestClient(app,base_url=origin) as client:
            self.assertEqual(client.get(endpoint).status_code,405)
            self.assertEqual(client.post(endpoint,headers={"Origin":"https://other.example"},
                                         json={"account_ids":[owned]}).status_code,403)
            self.assertEqual(client.post(endpoint,headers={"Origin":origin},
                                         json={"account_ids":[owned]}).status_code,401)
            client.cookies.set(COOKIE,"fixture-session",domain="desk.example")
            for value in ([],[owned,owned],["not-a-uuid"],[owned]*7):
                self.assertEqual(client.post(endpoint,headers={"Origin":origin},
                                             json={"account_ids":value}).status_code,400)
            self.assertEqual(client.post(endpoint,headers={"Origin":origin},
                            json={"account_ids":[owned],"access_token":"not-accepted"}).status_code,400)
            report.assert_not_called()
            inaccessible=client.post(endpoint,headers={"Origin":origin},json={"account_ids":[other]})
            self.assertEqual(inaccessible.status_code,404)
            self.assertEqual(inaccessible.json(),{"error":"not_found"})
            response=client.post(endpoint,headers={"Origin":origin},json={"account_ids":[owned]})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.headers["cache-control"],"no-store")
            self.assertEqual(response.json()["accounts"][0]["account_id"],owned)
            self.assertFalse(response.json()["live_orders_enabled"])


class ResearchBookBrowserChecks(TestCase):
    def test_decimal_inputs_and_missing_observations(self):
        import subprocess,shutil
        from pathlib import Path
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        js=Path(__file__).parent/"gb_backend"/"web"/"desk"/"portfolio_book_view.py"
        script=r"""
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const raw=fs.readFileSync(process.argv[1],'utf8');
const at=(a,b)=>{const i=raw.indexOf('function '+a+'('),j=raw.indexOf('function '+b+'(',i);assert.ok(i>=0&&j>i,'Exact quantity and missing-value validation required');return raw.slice(i,j);};
const c=vm.createContext({});vm.runInContext(at('bookScaled','dockPositionBook')+at('bookPlotNumber','bookChart'),c);
const dec=vm.runInContext('bookDecimal',c),plot=vm.runInContext('bookPlotNumber',c);
const input={min:'0.000001',max:'99999999999999.999999',step:'0.000001',getAttribute:()=>'research qty'};
assert.equal(dec({...input,value:'99999999999999.999999'}),'99999999999999.999999');
for(const value of ['100000000000000.000000','0','0.0000011','1e-6','NaN',''])
 assert.throws(()=>dec({...input,value}));
assert.equal(dec({...input,value:''},true),null);
assert.equal(plot(null),null);assert.equal(plot(false),null);assert.equal(plot(''),null);
assert.equal(plot('0'),0);assert.equal(plot('100.000000'),100);
"""
        result=subprocess.run([node,"-e",script,str(js)],capture_output=True,text=True,check=False)
        self.assertEqual(result.returncode,0,result.stderr)
