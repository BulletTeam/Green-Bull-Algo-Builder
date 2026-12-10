from copy import deepcopy
from unittest import TestCase
from uuid import uuid4
from gb_backend.ai.lab_layout import validate,tool_registry
from gb_backend.ai.option_risk_terms import validate_terms,default_terms,identity,decimal_draft
from gb_backend.ai.lab_analytics import validate_draft


def leg(**overrides):
    base=dict(expiry="2026-12-31",option_type="CE",strike="100",
              quantity=10,side="BUY",entry="5",iv_pct="20",exchange_token="123")
    base.update(overrides)
    return base


def draft(*legs,**overrides):
    base=dict(underlying="NIFTY",spot="100",valuation_day="2026-12-01",rate_pct="7",legs=list(legs))
    base.update(overrides)
    return base


def terms(d):
    return default_terms(validate_draft(d))


def branch(n=1,**overrides):
    base=dict(name="Base shock",spot_shift_pct="-10",elapsed_days=3,
              rate_shift_pp="0.5",iv_shifts_pp=["5"]*n)
    base.update(overrides)
    return base


class OptionRiskTermsTests(TestCase):
    def setUp(self):
        self.d=draft(leg(),leg(strike="105",side="SELL",exchange_token="124"))
        self.t=terms(self.d)

    def test_exact_identity_and_decimal_receipt(self):
        self.assertEqual(validate_terms(self.t,self.d),self.t)
        normalized=decimal_draft(self.d)
        self.assertEqual(normalized["legs"][0]["strike"],"100")
        self.assertEqual(normalized["legs"][0]["quantity"],10)
        self.assertEqual(normalized["legs"][0]["entry"],"5.0")
        self.assertEqual(identity(validate_draft(self.d)["legs"][0]),self.t["legs"][0]["identity"])
        self.assertEqual(validate_terms(None,self.d),self.t)

    def test_roles_cost_and_lot_bounds(self):
        self.t["legs"][0].update(role="primary",lot_size=5,entry_cost="20.25",exit_cost="0")
        self.t["legs"][1].update(role="hedge",lot_size=10,entry_cost="0",exit_cost="2")
        self.assertEqual(validate_terms(self.t,self.d),self.t)
        for changes in (dict(role="admin"),dict(lot_size=3),dict(lot_size=True),
                        dict(entry_cost="-1"),dict(exit_cost="1e2"),dict(entry_cost="NaN"),
                        dict(exit_cost="0.001"),dict(account_id="secret")):
            t=deepcopy(self.t);t["legs"][0].update(changes)
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):validate_terms(t,self.d)

    def test_identity_cannot_be_reused_for_changed_contract_or_quantity(self):
        for field,value in (("strike","101"),("quantity",20),("side","SELL"),
                            ("exchange_token","456"),("expiry","2027-01-07"),("option_type","PE")):
            d=deepcopy(self.d);d["legs"][0][field]=value
            with self.subTest(field=field):
                with self.assertRaises(ValueError):validate_terms(self.t,d)
        d=deepcopy(self.d);d["legs"].reverse()
        with self.assertRaises(ValueError):validate_terms(self.t,d)
        d=deepcopy(self.d);d["legs"][0]["entry"]="6";d["legs"][0]["iv_pct"]="21"
        self.assertEqual(validate_terms(self.t,d),self.t)

    def test_branch_validation(self):
        self.t["branches"]=[branch(2)]
        self.assertEqual(validate_terms(self.t,self.d),self.t)
        for change in (dict(iv_shifts_pp=["1"]),dict(iv_shifts_pp=["101","0"]),
                       dict(spot_shift_pct="-91"),dict(rate_shift_pp="21"),
                       dict(elapsed_days=True),dict(elapsed_days=366),dict(name=" ")):
            t=deepcopy(self.t);t["branches"][0].update(change)
            with self.subTest(change=change):
                with self.assertRaises(ValueError):validate_terms(t,self.d)
        t=deepcopy(self.t);t["branches"]*=2
        with self.assertRaises(ValueError):validate_terms(t,self.d)
        t=deepcopy(self.t);t["branches"]=[branch(2,name=str(i)) for i in range(7)]
        with self.assertRaises(ValueError):validate_terms(t,self.d)

    def test_grid_validation(self):
        self.t["grid"].update(spot_min_pct=-10,spot_max_pct=10,spot_step_pct=1,
                             iv_shifts_pp=list(range(-4,5)))
        self.assertEqual(validate_terms(self.t,self.d),self.t)
        for changes in (dict(spot_min_pct=-11),dict(spot_step_pct=3),dict(spot_max_pct=-10),
                        dict(iv_shifts_pp=[0,0]),dict(iv_shifts_pp=[1,0]),
                        dict(iv_shifts_pp=[]),dict(iv_shifts_pp=[True]),
                        dict(rate_shift_pp="21"),dict(elapsed_days=-1)):
            t=deepcopy(self.t);t["grid"].update(changes)
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):validate_terms(t,self.d)

    def test_layout_master_pinned_group_validation(self):
        lid=str(uuid4());gid=str(uuid4())
        context=dict(members=[],strategy=None,draft=validate_draft(self.d),risk_terms=self.t)
        layout=dict(active=lid,labs=[dict(id=lid,name="Risk lab",kind="options",**context,
            groups=[dict(id=gid,name="Hedge group",context=context)],
            panels=[dict(id=str(uuid4()),tool="option_risk",wide=False,note="",group_id=gid),
                    dict(id=str(uuid4()),tool="option_sensitivity",wide=True,note="",context=context)])])
        self.assertEqual(validate(layout),layout)
        for tool in ("option_risk","option_sensitivity"):
            self.assertEqual(tool_registry()[tool]["kinds"],["options"])
        altered=deepcopy(layout)
        altered["labs"][0]["panels"][1]["context"]["draft"]["legs"].pop()
        with self.assertRaises(ValueError):validate(altered)
        altered=deepcopy(layout);del altered["labs"][0]["draft"]
        with self.assertRaises(ValueError):validate(altered)
        altered=deepcopy(layout);altered["labs"][0]["kind"]="stock"
        with self.assertRaises(ValueError):validate(altered)
