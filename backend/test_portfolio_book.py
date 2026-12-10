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
