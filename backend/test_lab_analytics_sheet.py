from datetime import datetime,timezone
from unittest import TestCase
from gb_backend.ai.research_sheet import evaluate_sheet,validate_cells
from gb_backend.ai.lab_analytics import catalog_groups,validate_draft,portfolio_extras,model,inverse_model_value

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
        self.assertIsNone(r["correlation"][0]["relative_strength"][0]["relative_pct"])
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

class PricingTests(TestCase):
    def test_forward_reverse_and_signed_five_greeks(self):
        import sys
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
        import algo_builder as engine
        t=(30+.25)/365
        spot,strike,iv,rate=26000,26000,.2,.07
        for kind in ("CE","PE"):
            target=float(engine.bs_price(spot,strike,t,iv,kind,r=rate))
            args=dict(target=target,spot=spot,strike=strike,years=t,iv=iv,kind=kind,rate=rate)
            self.assertAlmostEqual(inverse_model_value(engine,**args,variable="spot")["value"],spot,places=5)
            self.assertAlmostEqual(inverse_model_value(engine,**args,variable="iv")["value"],20,places=5)
            self.assertIsNone(inverse_model_value(engine,**dict(args,target=0),variable="spot")["value"])
            leg=dict(expiry="2026-12-31",option_type=kind,strike=strike,quantity=65,side="BUY",entry=target,iv_pct=20,exchange_token="2")
            draft=dict(underlying="NIFTY",spot=spot,valuation_day="2026-12-01",rate_pct=7,legs=[leg,dict(leg,side="SELL")])
            result=model(draft,engine)
            self.assertTrue(result["model_only"])
            self.assertFalse(result["execution_eligible"])
            self.assertEqual(set(result["greeks"]),{"delta","gamma","vega","theta","rho"})
            self.assertTrue(all(v==0 for v in result["greeks"].values()))
            self.assertAlmostEqual(result["net_entry_cash"],0)
            self.assertAlmostEqual(result["legs"][0]["model_price"],target,places=5)
            self.assertAlmostEqual(result["legs"][0]["model_time_value"]+result["legs"][0]["intrinsic"],target,places=5)
            self.assertGreater(result["legs"][0]["greeks"]["rho"]*(1 if kind=="CE" else -1),0)
            self.assertEqual(result["legs"][0]["greeks"]["rho"],-result["legs"][1]["greeks"]["rho"])

    def test_mixed_call_put_exposure_and_parity(self):
        import sys
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
        import algo_builder as engine
        leg=dict(expiry="2026-12-31",option_type="CE",strike=26000,quantity=65,side="BUY",entry=100,iv_pct=20,exchange_token="2")
        put=dict(leg,option_type="PE",quantity=130,side="SELL",entry=90,exchange_token="3")
        draft=dict(underlying="NIFTY",spot=26000,valuation_day="2026-12-01",rate_pct=7,legs=[leg,put])
        r=model(draft,engine)
        self.assertEqual(r["net_entry_cash"],5200)
        self.assertAlmostEqual(r["model_pnl"],r["signed_model_value"]+r["net_entry_cash"],places=3)
        self.assertEqual((r["exposure"][0]["ce_units"],r["exposure"][0]["pe_units"]),(65,-130))
        self.assertAlmostEqual(r["comparisons"][0]["model_parity_residual"],0,places=2)
        self.assertEqual(r["comparisons"][0]["assumed_straddle"],190)
        self.assertTrue(r["comparisons"][0]["same_iv"])
        for key in r["greeks"]:
            self.assertAlmostEqual(sum(l["greeks"][key] for l in r["legs"]),r["greeks"][key],places=4)
        ambiguous=model(dict(draft,legs=[leg,leg,put]),engine)
        self.assertEqual(ambiguous["comparisons"][0]["state"],"unavailable")
        cross=model(dict(draft,legs=[leg,dict(put,expiry="2027-01-07")]),engine)
        self.assertTrue(all(x["state"]=="unavailable" for x in cross["comparisons"]))

    def test_sheet_lineage_and_statistics(self):
        r=dict(symbol="ABC",exchange="NSE",bars=[dict(day="2025-01-01",fetched_at="2025-01-02T00:00:00Z",close="10",volume="4")],metrics={})
        out=evaluate_sheet({"A1":"NSE:ABC","B1":"=GB.PRICE(A1)","B2":"=B1*2","C1":"=MEDIAN(B1:B2)","C2":"=COUNT(B1:B2)"},[r])
        self.assertEqual(out["cells"]["C1"]["value"],"15")
        self.assertEqual(out["cells"]["C2"]["value"],"2")
        self.assertEqual(out["lineage"]["C1"][0]["symbol"],"ABC")
        self.assertEqual(out["dependencies"]["C1"],["B1","B2"])
    def test_equity_what_if(self):
        from gb_backend.ai.lab_analytics import scenario_compare
        assumptions=dict(spot_shift_pct=-10,iv_shift_pp=0,elapsed_days=0,rate_shift_pp=0,cost=0)
        members=[dict(exchange="NSE",symbol="ABC",weight="1")]
        out=scenario_compare("stock",members,None,assumptions)
        self.assertEqual(out["after_return_pct"],-10)
        self.assertFalse(out["execution_eligible"])
        with self.assertRaises(ValueError):scenario_compare("stock",members,None,dict(assumptions,iv_shift_pp=1))


class DepthAndSurfaceTests(TestCase):
    def test_top_book_depth_cost_coverage_and_staleness(self):
        from gb_backend.ai.lab_analytics import depth_impact
        from kotak_readonly import NeoError
        from decimal import Decimal
        from datetime import timedelta
        now=datetime(2026,12,1,4,tzinfo=timezone.utc);ms=int(now.timestamp()*1000)
        contract=dict(exchange="NSE",segment="FNO",exchange_token="2",tick_size="0.05")
        depth=dict(source="groww_sdk_market_depth",exchange="NSE",segment="FNO",exchange_token="2",broker_time_ms=ms-100,received_time_ms=ms,bid="100.00",ask="100.20",bid_quantity=100,ask_quantity=50)
        out=depth_impact(depth,contract,"BUY",50,now)
        self.assertEqual(Decimal(out["estimated_cost_to_mid"]),Decimal("5"))
        self.assertIsNone(out["executed_order_flow"]);self.assertFalse(out["execution_eligible"])
        self.assertIsNone(depth_impact(depth,contract,"BUY",51,now)["estimated_top_price"])
        self.assertEqual(Decimal(depth_impact(depth,contract,"SELL",100,now)["estimated_cost_to_mid"]),Decimal("10"))
        for changed in (dict(depth,exchange_token="3"),dict(depth,bid="101"),dict(depth,broker_time_ms=ms-3000)):
            with self.assertRaises(NeoError):depth_impact(changed,contract,"BUY",1,now)
        with self.assertRaises(NeoError):depth_impact(depth,contract,"BUY",1,now+timedelta(seconds=3))
        with self.assertRaises(ValueError):depth_impact(depth,contract,"BUY",True,now)

    def test_surface_and_strikes_keep_assumptions_and_observed_separate(self):
        from gb_backend.ai.lab_analytics import model,expiry_intelligence
        from datetime import date
        leg=dict(expiry="2026-12-31",option_type="CE",strike=26000,quantity=65,side="BUY",entry=100,iv_pct=20,exchange_token="2")
        d=dict(underlying="NIFTY",spot=26000,valuation_day="2026-12-01",rate_pct=7,legs=[leg,dict(leg,expiry="2027-01-07",iv_pct=24,exchange_token="3"),dict(leg,strike=26100,iv_pct=22,exchange_token="4")])
        r=model(d);surface=r["surface"];self.assertEqual(len(surface["forward_curve"]),2)
        self.assertEqual(surface["term"][0]["assumed_iv_difference_pp"],4)
        self.assertEqual(surface["skew"][0]["assumed_iv_difference_pp"],2)
        self.assertTrue(all(x["observed_iv_pct"] is None for x in surface["points"]))
        self.assertEqual(r["strike_comparison"]["rows"][0]["moneyness"],"ATM")
        self.assertEqual(r["strike_comparison"]["rows"][1]["moneyness"],"OTM")
        self.assertTrue(all(x["observed_premium"] is None for x in r["strike_comparison"]["rows"]))
        conflict=model(dict(d,legs=[leg,dict(leg,iv_pct=25)]))
        self.assertIsNone(conflict["surface"]["points"][0]["assumed_iv_pct"])
        summary=expiry_intelligence({"2026-12-31":[dict(strike="100",option_type="CE"),dict(strike="100",option_type="PE"),dict(strike="105",option_type="CE")]},date(2026,12,1))[0]
        self.assertEqual((summary["nominal_dte"],summary["strikes"],summary["paired_strikes"]),(30,2,1))
        self.assertEqual(summary["strike_gaps"],["5"])


class ScenarioReceiptAndPortfolioIdentityTests(TestCase):
    def test_scenario_receipt_determinism_and_branch_independence(self):
        from gb_backend.ai.lab_analytics import scenario_compare
        members=[dict(exchange="NSE",symbol="ABC",weight="1")]
        a=dict(spot_shift_pct=-10,iv_shift_pp=0,elapsed_days=0,rate_shift_pp=0,cost=0)
        x=scenario_compare("stock",members,None,a,source_as_of="2026-12-01T10:00:00+05:30")
        y=scenario_compare("stock",members,None,a,source_as_of="2026-12-01T04:30:00Z")
        self.assertEqual(x["version"],y["version"])
        self.assertEqual(x["source_state"],"user_assumed")
        self.assertFalse(x["observed"])
        self.assertFalse(x["execution_eligible"])
        self.assertNotEqual(x["version"],scenario_compare("stock",members,None,dict(a,spot_shift_pct=-20),source_as_of="2026-12-01T04:30:00Z")["version"])
        x["scenario"][0]["weight"]="99"
        a["spot_shift_pct"]=50
        self.assertEqual(x["baseline"][0]["weight"],"1")
        self.assertEqual(x["assumptions"]["spot_shift_pct"],-10)
        self.assertEqual(members[0]["weight"],"1")
        self.assertEqual(scenario_compare("stock",members,None,a)["source_state"],"missing")
        with self.assertRaises(ValueError):
            scenario_compare("stock",members,None,a,source_as_of="2026-12-01")

    def test_portfolio_exact_history_alignment_and_missing_identity(self):
        from gb_backend.ai.lab_analytics import _aligned_histories
        members=[dict(exchange="NSE",symbol="ABC",weight="1"),dict(exchange="BSE",symbol="ABC",weight="3")]
        a=dict(symbol="ABC",exchange="NSE",bars=[dict(day="2026-12-01",close="10")])
        b=dict(symbol="ABC",exchange="BSE",bars=[dict(day="2026-12-01",close="20")])
        rows,verified=_aligned_histories(members,[b,a])
        self.assertEqual(rows,[a,b])
        self.assertTrue(verified)
        for bad in ([a], [a,a], [a,dict(symbol="ABC",bars=[])],
                    [a,dict(b,bars=[dict(day="2026-12-01",close="0")])],
                    [a,dict(b,bars=b["bars"]*2)]):
            with self.assertRaises(ValueError):
                _aligned_histories(members,bad)
        rows,verified=_aligned_histories(members[:1],[dict(symbol="ABC",bars=[])])
        self.assertFalse(verified)
        out=portfolio_extras(members[:1],rows)
        self.assertEqual(out["history_identity_state"],"exchange_unverified")
        self.assertEqual(out["coverage_state"],"insufficient_common_history")


class SelectedContractEvidenceTests(TestCase):
    def test_exact_token_expiry_side_strike_lots_and_freshness(self):
        from gb_backend.ai.lab_analytics import selected_contracts
        from datetime import timedelta
        now=datetime(2026,12,1,4,tzinfo=timezone.utc)
        spot=dict(exchange="NSE",segment="CASH",exchange_token="1",trading_symbol="NIFTY",instrument_type="INDEX",groww_symbol="NSE-NIFTY")
        def opt(typ,token):
            return dict(exchange="NSE",segment="FNO",exchange_token=token,trading_symbol="FIXTURE",instrument_type=typ,
                groww_symbol="NSE-"+typ,underlying_symbol_raw="NIFTY",underlying_exchange_token_raw="1",
                expiry_date_raw="2026-12-31",strike_price_raw="26000",lot_size_raw="65",tick_size_raw="0.05")
        catalog={"spot":spot,"ce":opt("CE","2"),"pe":opt("PE","3")}
        leg=dict(expiry="2026-12-31",option_type="CE",strike=26000,quantity=130,side="SELL",entry=100,iv_pct=20,exchange_token="2")
        draft=dict(underlying="NIFTY",spot=26000,valuation_day="2026-12-01",rate_pct=7,legs=[leg])
        def resolve(d=draft,cat=catalog,age=0):
            return selected_contracts(d,cat,catalog_acquired_at=(now-timedelta(seconds=age)).isoformat(),as_of=now)
        row=resolve()["legs"][0]
        self.assertEqual((row["state"],row["lots"],row["signed_units"]),("catalog_matched",2,-130))
        self.assertIsNone(row["observed_premium"])
        self.assertFalse(row["execution_eligible"])
        for change in (dict(exchange_token="3"),dict(strike=26100),dict(option_type="PE"),dict(expiry="2027-01-07")):
            self.assertEqual(resolve(dict(draft,legs=[dict(leg,**change)]))["legs"][0]["state"],"unresolved_contract")
        self.assertEqual(resolve(dict(draft,legs=[dict(leg,quantity=66)]))["legs"][0]["state"],"quantity_not_whole_lots")
        self.assertEqual(resolve(age=121)["catalog_state"],"stale")
        self.assertEqual(resolve(dict(draft,valuation_day="2026-11-30"))["catalog_state"],"historical_catalog_unavailable")
        self.assertEqual(resolve(cat={})["catalog_state"],"failed")
        self.assertEqual(selected_contracts(draft)["catalog_state"],"missing")
        with self.assertRaises(ValueError):resolve(age=-1)
        self.assertEqual(model(draft)["contract_evidence"]["legs"][0]["state"],"missing")
        self.assertEqual(model(draft,catalog=catalog,catalog_acquired_at=now.isoformat(),as_of=now)["contract_evidence"]["legs"][0]["state"],"catalog_matched")


class ExtendedScenarioTests(TestCase):
    def setUp(self):
        self.a=dict(spot_shift_pct=0,iv_shift_pp=0,elapsed_days=0,rate_shift_pp=0,cost=0)
        self.members=[dict(exchange="NSE",symbol="ABC",weight="1"),dict(exchange="NSE",symbol="XYZ",weight="3")]

    def test_equity_valuation_and_volume_are_independent(self):
        from gb_backend.ai.lab_analytics import scenario_compare
        e=dict(eps=10,pe=20,volume=1000,earnings_shift_pct=10,multiple_shift_pct=-20,volume_shift_pct=50)
        out=scenario_compare("stock",self.members[:1],None,dict(self.a,equity_inputs=e))
        self.assertAlmostEqual(out["after_return_pct"],-12)
        self.assertAlmostEqual(out["valuation"]["scenario_model_price"],176)
        self.assertEqual(out["valuation"]["scenario_volume"],1500)
        self.assertFalse(out["valuation"]["volume_affects_price"])
        self.assertFalse(out["execution_eligible"])
        for a in (dict(self.a,spot_shift_pct=10,equity_inputs=e),
                  dict(self.a,equity_inputs=dict(earnings_shift_pct=10)),
                  dict(self.a,equity_inputs=dict(volume_shift_pct=5))):
            with self.assertRaises(ValueError):
                scenario_compare("stock",self.members[:1],None,a)

    def test_portfolio_cash_weights_member_scope_and_no_mutation(self):
        from gb_backend.ai.lab_analytics import scenario_compare
        p=dict(cash_weight_pct=20,member_shocks={"NSE:ABC":10,"NSE:XYZ":-10},cash_shock_pct=0)
        out=scenario_compare("portfolio",self.members,None,dict(self.a,portfolio_inputs=p))
        self.assertAlmostEqual(out["after_return_pct"],-4)
        self.assertAlmostEqual(sum(x["weight_pct"] for x in out["contributions"]),100)
        self.assertAlmostEqual(sum(x["contribution_pp"] for x in out["contributions"]),-4)
        self.assertEqual(self.members[0]["weight"],"1")
        out=scenario_compare("portfolio",self.members,None,dict(self.a,portfolio_inputs=dict(p,member_weights={"NSE:ABC":3,"NSE:XYZ":1})))
        self.assertAlmostEqual(out["after_return_pct"],4)
        with self.assertRaises(ValueError):
            scenario_compare("portfolio",self.members,None,dict(self.a,portfolio_inputs=dict(member_shocks={"BSE:ABC":20})))

    def test_options_changed_strike_drops_identity_and_reconciles_waterfall(self):
        from gb_backend.ai.lab_analytics import scenario_compare
        leg=dict(expiry="2026-12-31",option_type="CE",strike=26000,quantity=65,side="BUY",entry=100,iv_pct=20,exchange_token="2")
        draft=dict(underlying="NIFTY",spot=26000,valuation_day="2026-12-01",rate_pct=7,legs=[leg])
        a=dict(self.a,cost=30,option_overrides=[dict(leg=1,strike=26100,entry=90,quantity=130)])
        out=scenario_compare("options",[],draft,a)
        self.assertEqual(out["baseline"]["legs"][0]["exchange_token"],"2")
        self.assertIsNone(out["scenario"]["legs"][0]["exchange_token"])
        self.assertEqual(draft["legs"][0]["quantity"],65)
        self.assertEqual(out["scenario"]["legs"][0]["quantity"],130)
        self.assertAlmostEqual(sum(x["delta_pnl"] for x in out["waterfall"]),out["delta_pnl"],places=3)
        self.assertTrue(out["sensitivity"]["spot"])
        self.assertFalse(out["execution_eligible"])
        with self.assertRaises(ValueError):
            scenario_compare("options",[],draft,dict(self.a,option_overrides=[dict(leg=1,strike=26100)]))


class ContextGenerationTests(TestCase):
    def test_shared_context_pinned_group_revision_and_lab_isolation(self):
        from uuid import UUID
        from gb_backend.ai.lab_analytics import context_snapshot,accepts_context_result
        def uid(i):return str(UUID(int=i))
        def selection(symbol):return dict(members=[dict(exchange="NSE",symbol=symbol,weight="1")],strategy=None)
        def panel(i,tool,**kw):return dict(id=uid(i),tool=tool,wide=False,note="",**kw)
        lab=dict(id=uid(1),name="Lab",kind="stock",**selection("ABC"),
                 groups=[dict(id=uid(4),name="Linked",context=selection("XYZ"))],
                 panels=[panel(10,"chart"),panel(11,"metrics"),panel(12,"chart",context=selection("PIN")),
                         panel(13,"chart",group_id=uid(4)),panel(14,"notes")])
        other=dict(id=uid(2),name="Other",kind="stock",**selection("ABC"),panels=[panel(10,"chart")])
        layout=dict(active=uid(1),labs=[lab,other])
        def snap(rev=1,lid=1,owner=99,stamp="2026-12-01T10:00:00+05:30"):
            return context_snapshot(layout,owner_id=uid(owner),lab_id=uid(lid),revision=rev,timeframe="1m",as_of=stamp)
        a=snap()
        p=a["panels"]
        self.assertEqual(p[uid(10)]["subscription"],p[uid(11)]["subscription"])
        self.assertEqual(p[uid(10)]["scope"]["as_of"],"2026-12-01T04:30:00+00:00")
        self.assertEqual(p[uid(12)]["scope"]["selection"]["members"][0]["symbol"],"PIN")
        self.assertEqual(p[uid(13)]["scope"]["selection"]["members"][0]["symbol"],"XYZ")
        self.assertEqual(p[uid(14)]["state"],"not_subscribed")
        self.assertNotEqual(p[uid(10)]["subscription"],snap(lid=2)["panels"][uid(10)]["subscription"])
        self.assertNotEqual(p[uid(10)]["subscription"],snap(owner=98)["panels"][uid(10)]["subscription"])
        self.assertTrue(accepts_context_result(a,uid(10),p[uid(10)]["ticket"]))
        self.assertFalse(accepts_context_result(snap(rev=2),uid(10),p[uid(10)]["ticket"]))
        self.assertEqual(p[uid(10)]["subscription"],snap(rev=2)["panels"][uid(10)]["subscription"])
        lab["members"][0]["symbol"]="NEW"
        b=snap(rev=3)["panels"]
        self.assertEqual(b[uid(10)]["scope"]["selection"]["members"][0]["symbol"],"NEW")
        self.assertEqual(p[uid(10)]["scope"]["selection"]["members"][0]["symbol"],"ABC")
        self.assertEqual(b[uid(12)]["subscription"],p[uid(12)]["subscription"])
        self.assertEqual(b[uid(13)]["subscription"],p[uid(13)]["subscription"])
        lab["members"]=[]
        self.assertEqual(snap(rev=4)["panels"][uid(10)]["state"],"missing_members")
        with self.assertRaises(ValueError):snap(stamp="2026-12-01T10:00:00")
        with self.assertRaises(ValueError):snap(lid=3)


class DeskResearchRenderReceipts(__import__("unittest").TestCase):
    def test_research_model_and_sheet_require_bounded_matching_receipts(self):
        import shutil,subprocess
        from pathlib import Path
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        src=Path(__file__).parent/"gb_backend"/"web"/"desk"/"lab_tools.py"
        code=r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const raw=fs.readFileSync(process.argv[1],'utf8'),a=raw.indexOf('function modelDraftMatches('),b=raw.indexOf('function dockOptionMaster(',a);
assert.ok(a>=0&&b>a,'Model and sheet UI receipt checks missing');
const c=vm.createContext({});vm.runInContext(raw.slice(a,b),c);
const model=vm.runInContext('modelDraftMatches',c),sheet=vm.runInContext('sheetEvidenceForGrid',c);
const leg={option_type:'CE',side:'SELL',strike:'26000',expiry:'2026-12-30',quantity:65,exchange_token:'fixture'};
const draft={legs:[leg]},base={model_only:true,execution_eligible:false,quotes_available:false,legs:[{...leg,strike:26000,signed_units:-65}]};
assert.equal(model(base,draft),true);
assert.equal(model({...base,legs:[{...leg,signed_units:65}]},draft),false);
assert.equal(model({...base,quotes_available:true},draft),false);
const result={execution_eligible:false,live:false,cells:{A1:{value:'0'}},lineage:{}};
assert.equal(Object.keys(sheet(result,{A1:{}})).length,0);
assert.throws(()=>sheet({...result,lineage:{B1:[]}},{A1:{}}));
assert.throws(()=>sheet({...result,lineage:{A1:[null]}},{A1:{}}));
"""
        result=subprocess.run([node,"-e",code,str(src)],capture_output=True,text=True,check=False)
        self.assertEqual(result.returncode,0,result.stderr)

class WorkspaceScenarioBoundaryTests(TestCase):
    def test_context_tickets_bind_scenario_selection_and_signed_modeled_legs(self):
        from uuid import uuid4
        from gb_backend.ai.lab_analytics import context_snapshot, accepts_context_result
        owner,lid,first,second=(str(uuid4()) for _ in range(4))
        leg=dict(expiry="2026-12-31",option_type="CE",strike="26000",quantity=130,side="SELL",entry="100",iv_pct="20",exchange_token="20")
        draft=dict(underlying="NIFTY",spot="26100",valuation_day="2026-12-01",rate_pct="7",
                   legs=[leg,dict(leg,option_type="PE",side="BUY",quantity=65,exchange_token="21")])
        panels=[dict(id=pid,tool=tool,wide=False,note="") for pid,tool in ((first,"payoff"),(second,"greeks"))]
        state=dict(active=lid,labs=[dict(id=lid,name="Options",kind="options",members=[],strategy=None,draft=draft,panels=panels)])
        def snapshot(version):
            return context_snapshot(state,owner_id=owner,lab_id=lid,revision=1,timeframe="1d",
                                    as_of="2026-12-01T10:00:00+05:30",scenario_version=version)
        a,b=(snapshot(x*64) for x in ("a","b"))
        self.assertEqual(len(a["subscriptions"]),1)
        self.assertEqual(a["panels"][first]["scope"]["selection"],a["panels"][second]["scope"]["selection"])
        self.assertFalse(accepts_context_result(b,first,a["panels"][first]["ticket"]))
        self.assertTrue(accepts_context_result(b,first,b["panels"][first]["ticket"]))
        observed=model(a["panels"][first]["scope"]["selection"]["draft"])
        self.assertEqual([x["signed_units"] for x in observed["legs"]],[-130,65])
        self.assertFalse(observed["execution_eligible"])
        self.assertFalse(observed["quotes_available"])
        self.assertEqual(observed["contract_evidence"]["catalog_state"],"missing")
