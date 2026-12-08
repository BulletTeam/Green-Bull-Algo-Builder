from unittest import TestCase
from uuid import uuid4
from gb_backend.ai.lab_layout import validate,portfolio

def lab(kind="portfolio"):
    return dict(id=str(uuid4()),name="Research",kind=kind,members=[
        dict(exchange="NSE",symbol="ABC",weight="1"),dict(exchange="NSE",symbol="XYZ",weight="3")
    ] if kind!="options" else [],strategy=None,panels=[dict(id=str(uuid4()),tool="notes",wide=False,note="Private")])

class LabTests(TestCase):
    def test_independent_labs_and_validation(self):
        a,b=lab(),lab("stock")
        layout=dict(active=a["id"],labs=[a,b])
        self.assertEqual(validate(layout),layout)
        a["members"].append(a["members"][0])
        with self.assertRaises(ValueError):validate(layout)
        a["members"].pop()
        b["panels"][0]["tool"]="allocation"
        with self.assertRaises(ValueError):validate(layout)
    def test_portfolio_fixed_weights_and_missing_dates(self):
        a=lab()
        results=[dict(bars=[dict(day="2025-01-01",close="100"),dict(day="2025-01-02",close="120")]),
                 dict(bars=[dict(day="2025-01-01",close="100"),dict(day="2025-01-02",close="80")])]
        r=portfolio(a["members"],results)
        self.assertEqual(r["return_pct"],"-10.0000")
        self.assertEqual(r["drawdown_pct"],"-10.0000")
        self.assertEqual(r["allocation"][0]["weight_pct"],"25.0000")
        results[1]["bars"]=[]
        self.assertIsNone(portfolio(a["members"],results)["return_pct"])
    def test_reject_credentials_and_bad_weight(self):
        a=lab()
        layout=dict(active=a["id"],labs=[a])
        a["members"][0]["weight"]="NaN"
        with self.assertRaises(ValueError):validate(layout)
        a["members"][0]["weight"]="1"
        a["token"]="secret"
        with self.assertRaises(ValueError):validate(layout)

    def test_pinned_context_validation_and_references(self):
        from gb_backend.ai.lab_layout import strategy_references
        a=lab()
        p=dict(id=str(uuid4()),tool="metrics",wide=True,note="",collapsed=True,
               context={"members":[dict(exchange="BSE",symbol="OTHER",weight="1")],"strategy":None})
        a["panels"].append(p)
        state=dict(active=a["id"],labs=[a])
        self.assertEqual(validate(state),state)
        p["context"]["members"][0]["weight"]="NaN"
        with self.assertRaises(ValueError):validate(state)
        p["context"]["members"][0]["weight"]="1"
        p["context"]["token"]="not_allowed"
        with self.assertRaises(ValueError):validate(state)
        del p["context"]["token"]
        p["tool"]="notes"
        with self.assertRaises(ValueError):validate(state)
        b=lab("options");strategy=dict(strategy_id=str(uuid4()),snapshot_hash="a"*64)
        b["panels"].append(dict(id=str(uuid4()),tool="strategy",wide=False,note="",context=dict(members=[],strategy=strategy)))
        state=dict(active=b["id"],labs=[b])
        self.assertEqual(list(strategy_references(validate(state))),[strategy])

    def test_canonical_registry_and_research_tools(self):
        from gb_backend.ai.lab_layout import TOOLS,tool_registry
        registry=tool_registry()
        self.assertEqual(set(registry),set(TOOLS))
        self.assertTrue(all(x["execution_eligible"] is False for x in registry.values()))
        a=lab("stock")
        for key in ("microscope","timeline","replay","workbench","financial","scenario"):
            a["panels"].append(dict(id=str(uuid4()),tool=key,wide=False,note=""))
        state=dict(active=a["id"],labs=[a])
        self.assertEqual(validate(state),state)

    def test_relative_strength_registry_scope(self):
        from gb_backend.ai.lab_layout import tool_registry
        self.assertEqual(tool_registry()["relative_strength"]["kinds"],["stock","portfolio"])
        a=lab("stock")
        a["panels"].append(dict(id=str(uuid4()),tool="relative_strength",wide=False,note=""))
        self.assertEqual(validate(dict(active=a["id"],labs=[a]))["labs"][0],a)


    def test_named_context_groups_scope_and_strategy_references(self):
        from gb_backend.ai.lab_layout import strategy_references
        a=lab("stock");gid=str(uuid4())
        scope=dict(timeframe="weekly",window=60)
        a["engine_scope"]=scope
        a["groups"]=[dict(id=gid,name="Compare",context=dict(members=a["members"],strategy=None,engine_scope=scope))]
        a["panels"].append(dict(id=str(uuid4()),tool="fundamental_engine",wide=False,note="",group_id=gid))
        state=dict(active=a["id"],labs=[a])
        self.assertEqual(validate(state),state)
        a["panels"][-1]["group_id"]=str(uuid4())
        with self.assertRaises(ValueError):validate(state)
        a["panels"][-1]["group_id"]=gid
        a["panels"][-1]["context"]=a["groups"][0]["context"]
        with self.assertRaises(ValueError):validate(state)
        del a["panels"][-1]["context"]
        a["panels"][0]["group_id"]=gid
        with self.assertRaises(ValueError):validate(state)
        b=lab("options")
        strategy=dict(strategy_id=str(uuid4()),snapshot_hash="b"*64)
        b["groups"]=[dict(id=gid,name="Selected",context=dict(members=[],strategy=strategy))]
        b["panels"].append(dict(id=str(uuid4()),tool="payoff",wide=False,note="",group_id=gid))
        self.assertEqual(list(strategy_references(validate(dict(active=b["id"],labs=[b])))),[strategy])

    def test_panel_height_bounds(self):
        a=lab("stock")
        a["panels"][0]["height"]="tall"
        state=dict(active=a["id"],labs=[a])
        self.assertEqual(validate(state),state)
        a["panels"][0]["height"]="100000px"
        with self.assertRaises(ValueError):validate(state)

    def test_benchmark_context_persists_and_is_scoped(self):
        a=lab()
        reference=dict(exchange="NSE",symbol="INDEXETF")
        a["benchmark"]=reference
        a["panels"].append(dict(id=str(uuid4()),tool="performance",wide=True,note="",
            context=dict(members=a["members"],strategy=None,benchmark=reference)))
        state=dict(active=a["id"],labs=[a])
        self.assertEqual(validate(state),state)
        a["benchmark"]=dict(reference,token="secret")
        with self.assertRaises(ValueError):validate(state)
        a["benchmark"]=reference;a["kind"]="stock"
        with self.assertRaises(ValueError):validate(state)

    def test_portfolio_rejects_ambiguous_evidence_before_calculation(self):
        from copy import deepcopy
        a=lab()
        bars=[dict(day="2025-01-01",close="100"),dict(day="2025-01-02",close="110")]
        results=[dict(exchange=m["exchange"],symbol=m["symbol"],bars=deepcopy(bars))
                 for m in a["members"]]
        self.assertEqual(portfolio(a["members"],results)["return_pct"],"10.0000")
        for invalid in (
            results[:1],
            results+[deepcopy(results[0])],
            list(reversed(results)),
            [dict(results[0],execution_eligible=True),results[1]],
            [dict(results[0],bars=bars+[bars[-1]]),results[1]],
            [dict(results[0],bars=list(reversed(bars))),results[1]],
            [dict(results[0],bars=[dict(day="2025-01-01",close="0"),bars[1]]),results[1]],
            [dict(results[0],bars=[dict(day="2025-01-01",close="NaN"),bars[1]]),results[1]],
            [dict(results[0],bars=[dict(day="20250101",close="100"),bars[1]]),results[1]],
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):portfolio(a["members"],invalid)

    def test_layout_untyped_active_and_tool_rejected(self):
        a=lab()
        state=dict(active=a["id"],labs=[a])
        for value in ([],{},None,"invalid"):
            with self.subTest(active=value):
                with self.assertRaises(ValueError):validate(dict(state,active=value))
        for value in ([],{},None):
            a["panels"][0]["tool"]=value
            with self.subTest(tool=value):
                with self.assertRaises(ValueError):validate(state)
