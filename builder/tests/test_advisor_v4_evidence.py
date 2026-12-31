"""Known-answer regressions for the V4 Advisor, without broker or LLM calls."""
import copy
import math
from datetime import date, timedelta
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import algo_builder as gb


class AdvisorEvidenceTests(unittest.TestCase):
    def test_trials_and_work_are_distinct_on_warm_cache(self):
        cache, cold, warm, work = {}, set(), set(), []
        def evaluate(settings):
            work.append(settings)
            return {"trades": []}
        for settings in ({"x": 1}, {"x": 2}, {"x": 1.0}):
            gb.advisor_trial(settings, cache, cold, evaluate)
        self.assertEqual(len(cold), 2)
        self.assertEqual(len(work), 2)
        for settings in ({"x": 1}, {"x": 2}, {"x": 1.0}):
            gb.advisor_trial(settings, cache, warm, evaluate)
        self.assertEqual(cold, warm)
        self.assertEqual(len(work), 2, "warm cache must not rerun evaluations")

    def test_failed_attempt_is_counted_without_caching_a_result(self):
        cache, seen = {}, set()
        def fail(_):
            raise ValueError("failed evaluation")
        with self.assertRaises(ValueError):
            gb.advisor_trial({"x": 1}, cache, seen, fail)
        self.assertEqual(len(seen), 1)
        self.assertFalse(cache)

    def days(self):
        return [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(12)]

    def test_bootstrap_constant_loss_known_answer(self):
        days = self.days()
        r = gb.block_mc_fan([{"date": d, "net": -10} for d in days], 200,
                            n=300, observed_days=days)
        self.assertEqual(r["dd_p95"], -120)
        self.assertEqual(r["final"]["p50"], -120)
        self.assertEqual(r["cap20"], 600)
        self.assertEqual(r["p_profit"], 0)
        self.assertEqual(r["p_ruin"], 100)

    def test_bootstrap_preserves_observed_no_trade_days(self):
        days = self.days()
        trades = [{"date": days[0], "net": 10}]
        self.assertIsNone(gb.block_mc_fan(trades, 100))
        r = gb.block_mc_fan(trades, 100, n=300, observed_days=days)
        self.assertEqual(r["n_days"], 12)
        self.assertEqual(r["no_trade_days"], 11)
        self.assertEqual(r["probability_basis"], "historical_bootstrap_frequency_not_forecast")
        self.assertEqual(r["dd_p95"], 0)
        with self.assertRaises(ValueError):
            gb.block_mc_fan(trades, 100, observed_days=days[1:])

    def test_bootstrap_nonfinite_rejected(self):
        days = self.days()
        with self.assertRaises(ValueError):
            gb.block_mc_fan([{"date": days[0], "net": math.nan}], 100, observed_days=days)

    def evidence(self):
        return {"n_base": 300, "final": {"all": {"n": 105}, "test": {"n": 30, "net": 500}},
                "health": {"score": 80}, "quant": {"dsr": {"dsr": 0.95}},
                "wfo": {"oos": {"net": 1000}}, "slip2x_net": 500,
                "perturb": {"runs": 30, "profitable_pct": 80, "state": "observed"}}

    def test_gate_uses_recommended_trade_count_and_heldout(self):
        a = self.evidence()
        self.assertEqual(gb.promotion_gate(a)["status"], "VERIFIED")
        a["final"]["all"]["n"] = 20
        self.assertIn("trades", {f["id"] for f in gb.promotion_gate(a)["failed"]})
        a = self.evidence()
        a["final"]["test"]["net"] = -1
        self.assertIn("heldout", {f["id"] for f in gb.promotion_gate(a)["failed"]})
        a["final"]["test"] = {"n": 0, "net": 0}
        self.assertNotEqual(gb.promotion_gate(a)["status"], "VERIFIED")

    def test_incomplete_perturbation_blocks_verification(self):
        a = self.evidence()
        a["perturb"]["state"] = "incomplete"
        self.assertIn("perturb_complete", {f["id"] for f in gb.promotion_gate(a)["failed"]})

    def test_missing_or_nonfinite_evidence_never_verifies(self):
        a={}
        result=gb.promotion_gate(a)
        self.assertNotEqual(result["status"],"VERIFIED")
        self.assertIn("wfo",{row["id"] for row in result["failed"]})
        a=self.evidence()
        a["wfo"]["oos"]["net"]=math.inf
        self.assertNotEqual(gb.promotion_gate(a)["status"],"VERIFIED")
        a=self.evidence()
        a["wfo"]["oos"]["net"]=-1
        self.assertEqual(gb.promotion_gate(a)["status"],"REJECTED")

    def test_legacy_and_current_names_use_one_research_entry(self):
        from unittest.mock import patch
        kwargs={"case":0,"req":"fixture"}
        seeded=dict(self.evidence(),_bal_tr=[],_base_tr=[],_observed_days=[])
        with patch.object(gb,"_advise_core",side_effect=lambda *a,**kw:copy.deepcopy(seeded)) as core:
            with patch.object(gb,"norm_settings",return_value={"general":{"capital":1000}}):
                with patch.object(gb,"block_mc_fan",return_value=None):
                    current=gb.advise_v4(None,{},kwargs)
                    legacy=gb.advise3(None,{},kwargs)
        self.assertEqual(current,legacy)
        self.assertEqual(core.call_count,2)
        self.assertTrue(all(call.kwargs["v4"] is True for call in core.call_args_list))
        self.assertEqual(current["assistant"]["name"],"GB AI")
        self.assertFalse(current["assistant"]["llm_used"])
        self.assertFalse(current["execution_eligible"])
        self.assertNotIn("_observed_days",current)
        self.assertEqual(kwargs,{"case":0,"req":"fixture"})


class ConditionalPlanTests(unittest.TestCase):
    def equity(self):
        return {"c":[100+i/3 for i in range(60)],
                "h":[101+i/3 for i in range(60)],
                "l":[99+i/3 for i in range(60)]}

    def option(self):
        return {"ok":True,"regime":"TREND_EXPANSION","direction":"BULL","spot":1000,
                "lot":10,"dte":3,"T_years":0.01,"time":"11:00","strike_step":10,
                "vol_surface":{"available":True,"atm_iv":20,"expected_move":20,
                               "atm_strike":1000,"ce_prem":15,"pe_prem":14}}

    def test_equity_bad_history_and_risk_do_not_emit_plan(self):
        bars=self.equity()
        for field,bad in (("h",[101]),("l",[0]*60),("c",[math.nan]+bars["c"][1:])):
            with self.subTest(field=field):
                result=gb.build_equity_plan("FIXTURE",dict(bars,**{field:bad}),{},{},{})
                self.assertFalse(result["ok"])
                self.assertNotIn("sizing",result)
        for risk in (0,-1,101,math.inf,"bad"):
            with self.subTest(risk=risk):
                self.assertFalse(gb.build_equity_plan("FIXTURE",bars,{},{},{},risk_pct=risk)["ok"])

    def test_equity_ordered_conditional_levels_and_no_execution(self):
        r=gb.build_equity_plan("FIXTURE",self.equity(),{},{},{})
        self.assertTrue(r["ok"])
        self.assertLess(r["sl"],r["entry"])
        self.assertLess(r["entry"],r["t1"])
        self.assertLessEqual(r["t1"],r["t2"])
        self.assertFalse(r["execution_eligible"])
        self.assertEqual(r["evidence_state"],"historical_unverified")
        self.assertTrue(r["hold_conditions"] and r["exit_triggers"])

    def test_option_rejects_incomplete_or_invalid_inputs(self):
        st=self.option()
        for edit in ({"regime":"UNKNOWN"},{"lot":1.5},{"time":"09:95"},{"dte":-1},
                     {"vol_surface":dict(st["vol_surface"],ce_prem=0)},
                     {"vol_surface":dict(st["vol_surface"],atm_iv=math.nan)}):
            with self.subTest(edit=edit):
                r=gb.build_fno_plan("FIXTURE",dict(st,**edit))
                self.assertEqual(r["verdict"],"NO_TRADE")
                self.assertNotIn("sizing",r)
        self.assertEqual(gb.build_fno_plan("FIXTURE",st,style="nonsense")["verdict"],"NO_TRADE")
        good=gb.build_fno_plan("FIXTURE",st)
        self.assertTrue(good["ok"])
        self.assertFalse(good["execution_eligible"])
        self.assertEqual(good["evidence_state"],"model_only")

    def test_excursion_summary_does_not_widen_stop_or_translate_giveback(self):
        st=self.option()
        baseline=gb.build_fno_plan("FIXTURE",st)
        for basis in (None,"basket_model_margin_pct","single_entry_premium_pct"):
            diag=dict(excursion_basis=basis,mae_w=[30,50,90,100],give_med=25)
            candidate=gb.build_fno_plan("FIXTURE",st,bt_diag=diag)
            self.assertEqual(candidate["sl"],baseline["sl"])
            self.assertEqual(candidate["trail"],baseline["trail"])
            self.assertFalse(candidate["execution_eligible"])

    def test_short_risk_is_not_a_stop_sized_maximum(self):
        st=dict(self.option(),regime="MEAN_REVERT_RANGE",dte=1)
        naked=gb.build_fno_plan("FIXTURE",st,style="sell")
        self.assertEqual(naked["strategy"],"SHORT_STRADDLE")
        self.assertEqual(naked["loss_bound_state"],"unbounded")
        self.assertIsNone(naked["max_loss_per_lot"])
        self.assertEqual(naked["sizing"]["lots"],0)
        self.assertFalse(naked["execution_eligible"])

    def test_hedged_loss_handles_asymmetric_wings(self):
        from unittest.mock import patch
        st=dict(self.option(),regime="VOL_SHOCK")
        strikes={("CE",0.20):1020,("PE",0.20):980,("CE",0.08):1040,("PE",0.08):940}
        with patch.object(gb,"_ai_strike_for_delta",side_effect=lambda _,__,___,side,target,____:strikes[(side,target)]):
            with patch.object(gb,"bs_price",side_effect=lambda _,strike,*args:16 if strike in (1020,980) else 10):
                r=gb.build_fno_plan("FIXTURE",st,style="sell")
        self.assertEqual(r["strategy"],"IRON_CONDOR")
        self.assertEqual(r["max_loss_per_lot"],280.0)
        self.assertEqual(r["loss_bound_state"],"modeled_defined_risk")
        self.assertLessEqual(r["sizing"]["lots"]*280,r["sizing"]["risk_budget"])


class UnifiedAIRequestTests(unittest.TestCase):
    def test_chart_upload_uses_same_entry_without_memory_or_fabricated_data(self):
        import base64,struct,zlib
        from unittest.mock import patch
        def chunk(kind,data):
            return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data))
        blob=(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",64,64,8,2,0,0,0))
              +chunk(b"IDAT",zlib.compress(bytes((64*3+1)*64)))+chunk(b"IEND",b""))
        b64=base64.b64encode(blob).decode()
        with patch.object(gb,"STORE") as store:
            result,code=gb.ai_api("/api/ai/chat",{"chart_image":{"mime":"image/png","data":b64},
                                                  "ui_context":{"owner_id":"other"}},"fixture")
            self.assertEqual(code,200)
            self.assertEqual(result["quant_xray"]["chart_vision"]["status"],"image_received_unmatched")
            self.assertIsNone(result["execution_plan"])
            self.assertFalse(result["execution_eligible"])
            store.append_ai_chat.assert_not_called()
            self.assertNotIn(b64,str(result))
        self.assertEqual(gb.ai_api("/api/ai/chat",{"chart_image":{"mime":"image/png","data":"bad"}},"fixture")[1],400)

    def test_auth_is_required_and_llm_has_no_ambient_key(self):
        from unittest.mock import patch
        with patch.object(gb,"llm_key",side_effect=AssertionError("ambient key used")):
            self.assertEqual(gb.ai_api("/api/ai/chat",{},"")[1],401)
            with patch.object(gb.UnifiedGreenBullAI,"run",return_value={"ok":True}) as run:
                self.assertEqual(gb.ai_api("/api/ai/chat",{"message":"Guide","key":"not-for-logs"},"fixture")[1],200)
                self.assertIsNone(run.call_args.kwargs.get("key"))
        self.assertIsNone(gb.parse_order_intent("do not buy 10 shares order","FIXTURE"))

    def test_private_request_does_not_call_provider_or_recall_when_disabled(self):
        from unittest.mock import patch
        with patch.object(gb,"route_intent",return_value={"lenses":["PORTFOLIO_MANAGER"],"primary":"PORTFOLIO_MANAGER","symbol":None}):
            with patch.object(gb,"analyze_equity_portfolio_quant",return_value={"ok":True,"holdings_action":{"rows":[]}}):
                with patch.object(gb,"STORE") as store:
                    from unittest.mock import Mock
                    caller=Mock(return_value="private")
                    result=gb.UnifiedGreenBullAI("fixture").run("portfolio",key="fixture",caller=caller,remember=False)
                    caller.assert_not_called()
                    self.assertFalse(result["llm_used"])
                    store.append_ai_chat.assert_not_called()
                    store.search_ai_memory.assert_not_called()


class LocalAIMemoryTests(unittest.TestCase):
    def test_store_drops_secret_fields_and_requires_owner_scope(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            store=gb.SQLiteStore(str(Path(tmp)/"store.db"),master_key="local-fixture")
            self.addCleanup(store.db.close)
            alice=store.create_user("Alice",user_id="alice")
            bob=store.create_user("Bob",user_id="bob")
            store.save_ai_memory(alice,"note","FIXTURE","",{"text":"typed note","extra":{"api_key":"sentinel"}})
            self.assertEqual(store.search_ai_memory(bob),[])
            memory=store.search_ai_memory(alice)[0]
            self.assertEqual(memory["summary"],{"text":"typed note","extra":{}})
            for invalid in (None,"",{},["alice"]):
                with self.assertRaises(ValueError):store.search_ai_memory(invalid)

    def test_owner_and_thread_filters_survive_incorrect_adapter_output(self):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            store=gb.SQLiteStore(str(Path(tmp)/"store.db"),master_key="local-fixture")
            self.addCleanup(store.db.close)
            alice=store.create_user("Alice",user_id="alice")
            bob=store.create_user("Bob",user_id="bob")
            store.append_ai_chat(alice,"global","ai","user","own",{"nested":{"access_token":"sentinel"}})
            store.append_ai_chat(bob,"global","ai","user","private")
            store.append_ai_chat(alice,"other","ai","user","wrong thread")
            rows=store._chat_fetch(alice,"global",12)+store._chat_fetch(bob,"global",12)+store._chat_fetch(alice,"other",12)
            with patch.object(store,"_chat_fetch",return_value=rows):
                current=store.list_ai_chat(alice)
            self.assertEqual([r["content"] for r in current],["own"])
            self.assertEqual(current[0]["meta"],{"nested":{}})
            with self.assertRaises(ValueError):store.list_ai_chat(alice,limit=-1)


class GBAdvisorPanelTests(unittest.TestCase):
    def test_single_contextual_entry_and_read_only_chart_upload(self):
        import shutil,subprocess
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        source=Path(__file__).resolve().parents[1]/"ui"/"js"/"60_ai.js"
        harness=r"""
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const drafts=[],calls=[];
let cardCount=0;
const mk=(tag,attrs,...kids)=>({tag,attrs,kids:kids.flat(Infinity),append(...x){this.kids.push(...x);},isConnected:true});
const c=vm.createContext({h:mk,S:{cases:[{on:true}]},AIV4:{res:null},
 advV4Card:()=>cardCount++,openOmniAI:(q)=>drafts.push(q),collectAIContext:()=>({active_tab:'stock',symbol:'ABC',uid:'not-shared'}),
 api:async (p,b)=>{calls.push([p,b]);return {ok:true,summary_bn:'stored',quant_xray:{chart_vision:{status:'image_received_unmatched'}}};}});
vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),c);
(async()=>{
 const payload=vm.runInContext('gbAIChartPayload',c);
 class GoodReader {readAsDataURL(){this.result='data:image/png;base64,QUJD';this.onload();}}
 const body=await payload({name:'chart.png',type:'image/png',size:3},GoodReader);
 assert.equal(body.allow_llm,false);
 assert.equal(body.remember,false);
 assert.equal(body.chart_image.data,'QUJD');
 assert.deepEqual(Object.keys(body).sort(),['allow_llm','chart_image','remember']);
 await assert.rejects(payload({name:'bad.svg',type:'image/svg+xml',size:10},GoodReader));
 await assert.rejects(payload({name:'large.png',type:'image/png',size:2000000},GoodReader));
 c.card=mk('root',{});vm.runInContext('renderAI(card)',c);
 assert.equal(cardCount,1);
 const all=[];function walk(n){if(n&&typeof n==='object'){all.push(n);(n.kids||[]).forEach(walk);}}walk(c.card);
 const assist=all.find(n=>n.tag==='button'&&n.kids.includes('GB AI-কে জিজ্ঞাসা করুন'));
 assert.ok(assist);
 assist.attrs.on.click();
 assert.equal(drafts.length,1);
 assert.ok(drafts[0].includes('ABC'));
 assert.equal(calls.length,0);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        check=subprocess.run([node,"-e",harness,str(source)],capture_output=True,text=True,check=False)
        self.assertEqual(check.returncode,0,check.stderr)


if __name__ == "__main__":
    unittest.main()
