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
    def test_project_metadata_is_bounded_and_owner_authored(self):
        a=lab();layout=dict(active=a['id'],labs=[a],project_meta=dict(tags=[' Research ','Risk'],favorite=True,checkpoint='Initial'))
        result=validate(layout);self.assertEqual(result['project_meta'],dict(tags=['Research','Risk'],favorite=True,checkpoint='Initial'))
        result['project_meta']['tags'].append('x');self.assertEqual(len(layout['project_meta']['tags']),2)
        for bad in (dict(tags=['X','x'],favorite=True,checkpoint=''),dict(tags=['x'],favorite=1,checkpoint=''),
                    dict(tags=['x'],favorite=True,checkpoint='a'*61),dict(tags=['x'],favorite=True,checkpoint='',token='secret')):
            with self.assertRaises(ValueError):validate(dict(layout,project_meta=bad))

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

    def test_validated_saved_layout_detaches_authored_cells_and_revisions(self):
        from gb_backend.ai.lab_layout import strategy_references
        a=lab("stock")
        cells={"A1":"=1+2"}
        a["panels"].append(dict(id=str(uuid4()),tool="sheet",wide=True,note="",cells=cells))
        b=lab("options")
        strategy=dict(strategy_id=str(uuid4()),snapshot_hash="a"*64)
        b["strategy"]=strategy
        state=dict(active=a["id"],labs=[a,b])
        saved=validate(state)
        cells["A1"]="changed"
        strategy["snapshot_hash"]="b"*64
        self.assertEqual(saved["labs"][0]["panels"][1]["cells"]["A1"],"=1+2")
        self.assertEqual(saved["labs"][1]["strategy"]["snapshot_hash"],"a"*64)
        refs=list(strategy_references(saved))
        refs[0]["snapshot_hash"]="c"*64
        self.assertEqual(saved["labs"][1]["strategy"]["snapshot_hash"],"a"*64)

    def test_invalid_json_identifier_and_tool_types_are_rejected(self):
        a=lab("stock");state=dict(active=a["id"],labs=[a])
        for invalid in ([],{},None,True,"abc"):
            state["active"]=invalid
            with self.assertRaises(ValueError):validate(state)
        state["active"]=a["id"]
        for invalid in ([],{},None,True):
            a["panels"][0]["tool"]=invalid
            with self.assertRaises(ValueError):validate(state)
        a["panels"][0]["tool"]="notes"
        for invalid in (True,[],{},"1"*100):
            a["members"][0]["weight"]=invalid
            with self.assertRaises(ValueError):validate(state)

    def test_tool_registry_requirements_do_not_claim_data_or_execution(self):
        from gb_backend.ai.lab_layout import tool_registry
        registry=tool_registry()
        self.assertEqual(registry["sheet"]["context_binding"],"explicit_reference")
        self.assertEqual(registry["strategy"]["required_inputs"],["authorized_strategy_revision"])
        self.assertIn("exact_contract_identity",registry["depth"]["required_inputs"])
        for key in ("option_risk","option_sensitivity"):
            self.assertEqual(registry[key]["required_inputs"],
                             ["compatible_selection","explicit_model_assumptions"])
        self.assertEqual(registry["transaction_cost"]["required_inputs"],
                         ["explicit_model_assumptions_or_authorized_run_receipt"])
        # The entire canonical registry is emitted to Desk before its adapter
        # JS; verify the same input contract is exposed, not a divergent copy.
        import json
        from gb_backend.web.desk import lab_dock
        prefix="const DOCK_REGISTRY="
        self.assertTrue(lab_dock.JS.startswith(prefix))
        emitted,end=json.JSONDecoder().raw_decode(lab_dock.JS[len(prefix):])
        self.assertEqual(emitted,registry)
        self.assertEqual(lab_dock.JS[len(prefix)+end],";")

        for tool in registry.values():
            self.assertEqual(tool["availability"],"conditional_on_authorized_inputs")
            self.assertEqual(tool["max_panels_per_lab"],8)
            self.assertFalse(tool["execution_eligible"])

    def test_stock_options_portfolio_restore_keep_master_and_panel_ids_separate(self):
        from gb_backend.ai.lab_analytics import context_snapshot, accepts_context_result
        from copy import deepcopy
        owner=str(uuid4())
        stock,options,weights=lab("stock"),lab("options"),lab("portfolio")
        chart=dict(id=str(uuid4()),tool="chart",wide=False,note="")
        opts=dict(id=str(uuid4()),tool="payoff",wide=False,note="")
        allocation=dict(id=str(uuid4()),tool="allocation",wide=True,note="")
        stock["panels"].append(chart);options["panels"].append(opts);weights["panels"].append(allocation)
        raw=dict(active=stock["id"],labs=[stock,options,weights])
        clean=validate(raw)
        args=dict(owner_id=owner,revision=7,timeframe="1d")
        snaps=[context_snapshot(clean,lab_id=l["id"],**args) for l in (stock,options,weights)]
        self.assertEqual(snaps[1]["panels"][opts["id"]]["state"],"missing_contracts")
        self.assertFalse(accepts_context_result(snaps[2],chart["id"],snaps[0]["panels"][chart["id"]]["ticket"]))
        self.assertFalse(snaps[2]["execution_eligible"])
        broken=deepcopy(raw);broken["labs"][1]["panels"].append(chart)
        with self.assertRaises(ValueError):validate(broken)
        broken=deepcopy(raw);broken["labs"][2]["panels"][-1]["context"]={"members":[],"strategy":None,"access_token":"not-a-setting"}
        with self.assertRaises(ValueError):validate(broken)
