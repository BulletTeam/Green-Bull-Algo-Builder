"""Actual phone/desktop Results tabs with engine-derived excursion metrics."""
from pathlib import Path
import sys
import csv
import json
from unittest.mock import patch
from playwright.sync_api import sync_playwright

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
import algo_builder as gb


def fixture():
    base=dict(date="2026-01-05",net=10,gross=11,costs=1,hold=5,mae=2,mfe=8,ret=1.,rret=1.,
        entry=100,exit=101,qty=10,lots=1,lot_size=10,r=None,dte=3,case="Single",reason="Square-off",
        dow=gb.DOWN[0],side="BUY CE 100",**{"in":"09:20","out":"09:25"})
    rows=[base,{**base,"net":-5,"gross":-4,"case":"Basket","side":"BASKET","basket":True,"margin":1000,
                    "mtm_low":-100,"mtm_peak":200,"mae":10,"mfe":20},
          {**base,"net":0,"gross":1,"case":"Missing margin","side":"BASKET","basket":True,"margin":0,
                    "mtm_low":-10,"mtm_peak":100,"mae":None,"mfe":None}]
    analysis=gb.analyze(rows,10000,1)
    analysis["adv"]=gb.advanced_stats(rows,10000,["2026-01-05"])
    return dict(stats={"all":gb.calc_stats(rows,10000)},meta=dict(from_="2026-01-05",to="2026-01-05",days=1,skipped={}),
                an=analysis,trades=rows,saved_run={"run_id":"fixture"},yearly=[],monthly=[])



def actual_no_margin():
    from builder.tests.test_basket_summary_evidence import BasketSummaryEvidenceTests
    D,raw=BasketSummaryEvidenceTests().fixture()
    raw["general"].update(margin_naked=0,margin_hedged=0)
    with patch.object(gb,"BASE_TF",1):
        result=gb.clean(gb.backtest(D,raw))
        result["report"]=gb.backtest_job_report(D,raw,{"inst":"N50"},result)
    result["saved_run"]={"run_id":"unknown-margin-fixture"}
    assert result["stats"]["all"]["net"]==25
    assert result["trades"][0]["margin"]==0 and result["trades"][0]["mae"] is None
    assert result["an"]["exc"]["state"]=="unavailable"
    return result

def run(executable_path=None):
    result=fixture();result["meta"]["from"]=result["meta"].pop("from_")
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,**({"executable_path":executable_path} if executable_path else {}))
        for width in (390,1280):
            page=browser.new_page(viewport={"width":width,"height":850},accept_downloads=True)
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.set_content('<div id="t-res"></div>')
            names=("00_core","01_icons","30_results","31_results_tabs","32_analytics","34_tradechart")
            page.add_script_tag(content="\n".join(Path("builder/ui/js/"+n+".js").read_text() for n in names))
            page.evaluate("(result)=>renderResults(result)",result)
            page.get_by_role("tab",name="Risk Lab").click()
            assert page.get_by_text("Single leg · entry premium % · 1 observed trades",exact=True).is_visible()
            assert page.get_by_text("Basket · modeled margin % · 1 observed trades",exact=True).is_visible()
            assert page.get_by_text("Observed 2 / 3 trades · unknown 1.",exact=True).first.is_visible()
            assert page.get_by_text("Single leg · entry premium % · E-ratio 4.00 · 1 observations",exact=True).is_visible()
            assert page.get_by_text("Basket · modeled margin % · E-ratio 2.00 · 1 observations",exact=True).is_visible()
            assert page.get_by_role("img",name="Single leg · entry premium % MAE/MFE scatter").is_visible()
            assert page.get_by_role("img",name="Basket · modeled margin % MAE/MFE scatter").is_visible()
            page.get_by_role("tab",name="Trades").click()
            last=page.get_by_role("row",name="Replay trade 3").locator("td")
            assert last.nth(13).inner_text()=="–" and last.nth(14).inner_text()=="–"
            assert not errors,errors
            # Old mixed summary must not become a single comparable plot.
            page.evaluate("""()=>{const legacy=JSON.parse(JSON.stringify(LAST));delete legacy.an.exc.groups;delete legacy.an.adv.excursion_evidence;
                         legacy.an.adv.eratio=99;legacy.an.adv.scatter=[[50,50,1]];renderResults(legacy);}""")
            page.get_by_role("tab",name="Risk Lab").click()
            assert page.get_by_text("Legacy mixed-basis or incomplete excursion aggregation is unavailable.",exact=False).is_visible()
            assert page.get_by_role("img",name="Single leg · entry premium % MAE/MFE scatter").count()==0
            assert not errors,errors
            page.evaluate("(result)=>renderResults(result)",actual_no_margin())
            page.get_by_role("tab",name="Overview").click()
            with page.expect_download() as info:
                page.get_by_role("button",name="রান রিপোর্ট JSON",exact=True).click()
            export=json.loads(Path(info.value.path()).read_text())
            assert export["stats"]["all"]["net"]==25
            for field in ("mae","mfe","ret","rret"):assert export["trades"][0][field] is None
            assert export["analytics"]["exc"]["unknown"]==1
            page.get_by_role("tab",name="Trades").click()
            with page.expect_download() as info:
                page.get_by_role("button",name="Download all result trades CSV").click()
            row,=list(csv.DictReader(Path(info.value.path()).read_text(encoding="utf-8-sig").splitlines()))
            assert float(row["net"])==25
            for field in ("mae","mfe","ret","rret"):assert row[field]==""
            assert row["excursion_basis"]=="basket_model_margin_pct"
            assert not errors,errors
            # Retained report display-only projections: synthetic legacy metadata
            # is deliberately incomplete, unlike the actual model above. No
            # P/L or saved receipt is changed by formatting the evidence.
            variants=[("Legacy cap",None,99,"Unavailable",None),("Explicit finite 99","finite",99,"99.00",99),
                ("Explicit unbounded","unbounded",99,"∞ (no losses)",None),("Explicit capped","capped",99,"99+ (display cap)",None),
                ("Legacy finite",None,2.25,"2.25",2.25)]
            for name,state,pf,visible,measured in variants:
                projection=json.loads(json.dumps(result));summary=projection["stats"]["all"]
                summary["pf"]=pf
                if state is None:summary.pop("profit_factor_state",None)
                else:summary["profit_factor_state"]=state
                projection["an"]["adv"]["regime"]={"fixture":[dict(k=name,n=summary["n"],pf=pf,
                    win=summary["win"],net=summary["net"],exp=summary["exp"],
                    **({"profit_factor_state":state} if state is not None else {}))]}
                page.evaluate("(value)=>renderResults(value)",projection)
                page.get_by_role("tab",name="Overview").click()
                pf_card=page.locator(".kpi").filter(has=page.get_by_text("Profit Factor",exact=True))
                assert pf_card.locator("b").inner_text()==visible,(name,pf_card.inner_text())
                assert page.evaluate("()=>backtestVaultSummary(LAST).pf")==measured
                assert page.evaluate("()=>LAST.stats.all.net")==result["stats"]["all"]["net"]
                page.get_by_role("tab",name="Risk Lab").click()
                regime=page.get_by_role("row").filter(has=page.get_by_text(name,exact=True))
                assert regime.locator("td").nth(4).inner_text()==visible,(name,regime.inner_text())
                assert not errors,errors
            print(width,"Results PF: exact finite vs unbounded/capped/unknown legacy, regime and Vault summary; unchanged P/L PASS",flush=True)
            print(width,"Results tab: exact separate excursion groups, E-ratios, unknown trade, legacy guarded PASS",flush=True)
            page.close()
        browser.close()


if __name__=="__main__":
    run()
