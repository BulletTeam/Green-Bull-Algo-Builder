from copy import deepcopy
from unittest import TestCase
from uuid import uuid4
from gb_backend.ai.portfolio_book import validate_book,imported_book,decimal_text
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

    def test_two_listings_keep_separate_costs_and_scenario_shocks_after_import(self):
        positions = [dict(exchange=exchange, symbol="INFY", quantity=qty, average_price=price)
                     for exchange, qty, price in (("BSE", "3", "1200.50"), ("NSE", "2", "1250.25"))]
        saved = deepcopy(positions)
        members = [member("INFY", "NSE"), member("INFY", "BSE")]
        imported = imported_book(positions)
        scenario = {"name": "NSE-only shock", "shocks": {"NSE:INFY": "-10.00"}, "cost": "0.50"}
        imported["scenarios"].append(scenario)
        valid = validate_book("portfolio", members, imported)
        self.assertEqual([(p["instrument"], p["quantity"], p["entry_price"]) for p in valid["positions"]],
                         [("NSE:INFY", "2", "1250.25"), ("BSE:INFY", "3", "1200.5")])
        valid["scenarios"][0]["shocks"]["NSE:INFY"] = "-30"
        self.assertEqual(imported["scenarios"][0]["shocks"], {"NSE:INFY": "-10.00"})
        self.assertEqual(positions, saved)
        with self.assertRaises(ValueError):
            validate_book("portfolio", members[:1], imported)
