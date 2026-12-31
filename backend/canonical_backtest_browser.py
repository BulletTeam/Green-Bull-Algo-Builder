"""Real normal Results download, exact producer digest and independent model replay."""
from pathlib import Path
import hashlib
import json
import sys
from unittest.mock import patch
from playwright.sync_api import sync_playwright

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder/tests"))
from test_model_condition_bar_evidence import ModelConditionBarEvidenceTests
from gb_backend.web.desk.client import BACKTEST_JS
import algo_builder as engine


def run(executable_path=None):
    fixture=ModelConditionBarEvidenceTests();D=fixture.fixture()
    raw=fixture.raw({});raw["general"]["slip"]=1.0
    with patch.object(engine,"BASE_TF",1):
        result=engine.clean(engine.backtest(D,raw))
        result["report"]=engine.backtest_job_report(D,raw,{"inst":"N50"},result)
    result["saved_run"]={"run_id":"canonical-fixture"}
    assert len(result["trades"])==1
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,**({"executable_path":executable_path} if executable_path else {}))
        for width in (390,1280):
            page=browser.new_page(viewport={"width":width,"height":850},accept_downloads=True)
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.set_content('<div id="t-res"></div>')
            names=("00_core","01_icons","30_results","31_results_tabs","32_analytics")
            page.add_script_tag(content="\n".join(Path("builder/ui/js/"+n+".js").read_text() for n in names))
            page.evaluate("(result)=>renderResults(result)",result)
            button=page.get_by_role("button",name="রান রিপোর্ট JSON",exact=True)
            with page.expect_download() as info:
                button.click()
            download=info.value;assert download.suggested_filename=="gb-backtest-canonical-fixture.json"
            document=json.loads(Path(download.path()).read_text())
            receipt=document["receipt"]
            assert type(receipt["settings"]["general"]["slip"]) is float
            assert type(document["complete_result"]["report"]["settings"]["general"]["slip"]) is float
            exact=json.dumps(receipt["settings"],sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
            assert exact==receipt["settings_canonical_json"]
            assert hashlib.sha256(exact.encode()).hexdigest()==receipt["settings_sha256"]
            repeated=engine.reproduce_backtest_export(fixture.fixture(),document,instrument="N50")
            assert repeated["trades"]==result["trades"] and repeated["stats"]==result["stats"]
            page.evaluate("""()=>{LAST.report.settings.general.slip=2;renderResults(LAST);}""")
            page.get_by_role("button",name="রান রিপোর্ট JSON",exact=True).click()
            assert page.get_by_text("Recorded input envelope differs · download withheld.",exact=True).is_visible()
            assert not errors,errors
            page.close()
            # The Desk saved revision panel has its own export path. Reopen
            # through normal Library history controls; no simulated run request.
            snapshot=json.dumps(raw,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
            ident=dict(strategy_id="desk-strategy",snapshot_hash=hashlib.sha256(snapshot.encode()).hexdigest(),instrument="N50")
            desk=dict(ident,run_id="desk-fixture",input_snapshot=raw,input_snapshot_canonical_json=snapshot,
                      backtest_performed=True,execution_eligible=False,live_orders_enabled=False,
                      dataset=dict(scope=dict(spot_source="legacy_gb_spot",option_archive="upstox_option"),spot_rows=len(D.t),option_rows=sum(len(x[0]) for x in D.opt.values())),
                      result={k:v for k,v in result.items() if k!="saved_run"})
            page=browser.new_page(viewport={"width":width,"height":850},accept_downloads=True)
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.set_content('<article id="row"></article>')
            page.evaluate("""({ident,desk})=>{
              window.fixtureIdentity=ident;window.fixtureReport=desk;window.requests=[];window.epoch=1;
              window.node=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el;};
              window.labTable=(panel,labels,rows)=>{const div=node('div','');div.append(node('p',labels.join(' ')));rows.forEach(r=>div.append(node('p',r.join(' '))));panel.append(div);};
              window.api=async(path,body)=>{requests.push(path);
                if(path.endsWith('/coverage'))return {...fixtureIdentity,archive_source:'existing_archive',state:'unavailable',execution_eligible:false,live_orders_enabled:false};
                if(path.endsWith('/reports'))return {items:[{run_id:'desk-fixture',created_at:'2026-12-31',stats:fixtureReport.result.stats.all}]};
                if(path.endsWith('/report'))return fixtureReport;
                throw Error('Unexpected historical run request');};
            }""",dict(ident=ident,desk=desk))
            page.add_script_tag(content=BACKTEST_JS)
            page.evaluate("""()=>{const row=document.getElementById('row');row.append(savedBacktestPanel(fixtureIdentity,row));}""")
            page.get_by_text("Backtest saved revision",exact=True).click()
            page.get_by_text("Saved completed backtest reports",exact=True).click()
            page.get_by_role("button",name="2026-12-31",exact=False).click()
            with page.expect_download() as info:
                page.get_by_role("button",name="Download full saved report JSON").click()
            document=json.loads(Path(info.value.path()).read_text())
            assert type(document["input_snapshot"]["general"]["slip"]) is float
            assert type(document["result"]["report"]["settings"]["general"]["slip"]) is float
            assert hashlib.sha256(json.dumps(document["input_snapshot"],sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()==ident["snapshot_hash"]
            assert engine.reproduce_backtest_export(fixture.fixture(),document,instrument="N50")["trades"]==result["trades"]
            assert not any(x.endswith("/saved") for x in page.evaluate("requests"))
            page.evaluate("fixtureReport.input_snapshot.general.slip=3")
            page.get_by_role("button",name="Download full saved report JSON").click()
            assert page.get_by_text("Saved revision input envelope differs · download withheld.",exact=True).is_visible()
            assert not errors,errors
            page.close();print(width,"Builder + Desk saved report JSON exact model/revision digests, no rerun, independent supplied-archive replay PASS",flush=True)
        browser.close()


if __name__=="__main__":
    run()
