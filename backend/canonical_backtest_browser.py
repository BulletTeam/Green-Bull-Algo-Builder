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
    fixture=ModelConditionBarEvidenceTests()
    big=1000000000000000128
    def dataset():
        # Exact representable model float, not a claim about provider raw count.
        D=fixture.fixture();key=next(iter(D.opt));n=len(D.opt[key][0])
        D.opt_liq={key:(engine.np.full(n,float(big)),engine.np.full(n,float(big)),1)}
        D.v[0]=float(big)  # unsafe count: must not become a chart observation
        D.v[1]=0.0        # observed zero: must remain distinct from unknown
        return D
    D=dataset()
    raw=fixture.raw({});raw["general"]["slip"]=1.0
    with patch.object(engine,"BASE_TF",1):
        result=engine.clean(engine.backtest(D,raw))
        result["report"]=engine.backtest_job_report(D,raw,{"inst":"N50"},result)
        chart=engine.completed_backtest_charts(D,raw,result)["0:0"]
    run_id="a"*32
    result["saved_run"]={"run_id":run_id,"strategy_id":"st_"+run_id,"snapshot_hash":result["report"]["settings_sha256"]}
    assert len(result["trades"])==1 and result["trades"][0]["liquidity"]["volume"]==big
    # The canonical report uses native Python integer bytes for the exact
    # synthetic model amount; the browser chart uses JSON/JS-safe evidence.
    # Every observed minute retains its timestamp. Unsafe volume is unknown,
    # zero is observed, and all ordinary positive controls are unchanged.
    expected=[None,0]+[100]*(len(D.t)-2)
    assert chart["volume_evidence_version"]==1
    assert [x["t"] for x in chart["vol"]]==[int(t)*60 for t in D.t]
    assert [x["v"] for x in chart["vol"]]==expected
    canonical_document=json.dumps(engine.backtest_export_document(result),ensure_ascii=False,allow_nan=False)

    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,**({"executable_path":executable_path} if executable_path else {}))
        for width in (390,1280):
            page=browser.new_page(viewport={"width":width,"height":850},accept_downloads=True)
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            local_requests=[]
            def local_route(route):
                if route.request.url.endswith("/api/vault/run_export"):
                    local_requests.append(route.request.post_data_json)
                    route.fulfill(content_type="application/json",body=canonical_document)
                else:route.fulfill(content_type="text/html",body='<div id="t-res"></div>')
            page.route("https://canonical-local-fixture.test/**",local_route)
            page.goto("https://canonical-local-fixture.test/")

            names=("00_core","01_icons","30_results","31_results_tabs","32_analytics")
            page.add_script_tag(content="\n".join(Path("builder/ui/js/"+n+".js").read_text() for n in names))
            page.evaluate("(result)=>renderResults(result)",result)
            button=page.get_by_role("button",name="রান রিপোর্ট JSON",exact=True)
            with page.expect_download() as info:
                button.click()
            download=info.value;assert download.suggested_filename=="gb-backtest-"+run_id+".json"
            assert Path(download.path()).read_text()==canonical_document
            document=json.loads(Path(download.path()).read_text())
            assert document["trades"][0]["liquidity"]["volume"]==big
            assert local_requests==[{"run_id":run_id}]
            receipt=document["receipt"]
            assert type(receipt["settings"]["general"]["slip"]) is float
            assert type(document["complete_result"]["report"]["settings"]["general"]["slip"]) is float
            exact=json.dumps(receipt["settings"],sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
            assert exact==receipt["settings_canonical_json"]
            assert hashlib.sha256(exact.encode()).hexdigest()==receipt["settings_sha256"]
            repeated=engine.reproduce_backtest_export(dataset(),document,instrument="N50")
            assert repeated["trades"]==result["trades"] and repeated["stats"]==result["stats"]
            page.evaluate("""()=>{LAST.report.settings.general.slip=2;renderResults(LAST);}""")
            page.get_by_role("button",name="রান রিপোর্ট JSON",exact=True).click()
            assert page.get_by_text("Recorded input envelope differs · download withheld. No backtest rerun.",exact=True).is_visible()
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
            desk_bytes=json.dumps(desk,ensure_ascii=False,allow_nan=False)
            chart_bytes=json.dumps(chart,ensure_ascii=False,allow_nan=False)
            exact_requests=[]
            def desk_route(route):
                path=route.request.url.split("canonical-desk-fixture.test",1)[-1]
                if path.endswith("/report"):
                    exact_requests.append((path,route.request.post_data_json))
                    route.fulfill(content_type="application/json",body=desk_bytes)
                elif path.endswith("/report/chart"):
                    exact_requests.append((path,route.request.post_data_json))
                    route.fulfill(content_type="application/json",body=chart_bytes)
                else:route.fulfill(content_type="text/html",body='<article id="row"></article>')
            page.route("https://canonical-desk-fixture.test/**",desk_route)
            page.goto("https://canonical-desk-fixture.test/")

            page.evaluate("""({ident,desk,chart})=>{
              window.fixtureIdentity=ident;window.fixtureReport=desk;window.fixtureChart=chart;window.requests=[];window.epoch=1;
              window.node=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el;};
              window.labTable=(panel,labels,rows)=>{const div=node('div','');div.append(node('p',labels.join(' ')));rows.forEach(r=>div.append(node('p',r.join(' '))));panel.append(div);};
              window.api=async(path,body)=>{requests.push(path);
                if(path.endsWith('/coverage'))return {...fixtureIdentity,archive_source:'existing_archive',state:'unavailable',execution_eligible:false,live_orders_enabled:false};
                if(path.endsWith('/reports'))return {items:[{run_id:'desk-fixture',created_at:'2026-12-31',stats:fixtureReport.result.stats.all}]};
                if(path.endsWith('/report'))return fixtureReport;
                if(path.endsWith('/report/chart'))return fixtureChart;
                throw Error('Unexpected historical run request');};
            }""",dict(ident=ident,desk=desk,chart=chart))
            page.add_script_tag(content=BACKTEST_JS)
            page.evaluate("""()=>{const row=document.getElementById('row');row.append(savedBacktestPanel(fixtureIdentity,row));}""")
            page.get_by_text("Backtest saved revision",exact=True).click()
            page.get_by_text("Saved completed backtest reports",exact=True).click()
            page.get_by_role("button",name="2026-12-31",exact=False).click()
            with page.expect_download() as info:
                page.get_by_role("button",name="Download full saved report JSON").click()
            assert Path(info.value.path()).read_text()==desk_bytes
            document=json.loads(Path(info.value.path()).read_text())
            assert document["result"]["trades"][0]["liquidity"]["volume"]==big
            assert type(document["input_snapshot"]["general"]["slip"]) is float
            assert type(document["result"]["report"]["settings"]["general"]["slip"]) is float
            assert hashlib.sha256(json.dumps(document["input_snapshot"],sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()==ident["snapshot_hash"]
            assert engine.reproduce_backtest_export(dataset(),document,instrument="N50")["trades"]==result["trades"]
            assert not any(x.endswith("/saved") for x in page.evaluate("requests"))
            page.get_by_role("button",name="Trade 1 · Saved chart").click()
            with page.expect_download() as info:
                page.get_by_role("button",name="Download exact saved chart JSON").click()
            assert Path(info.value.path()).read_text()==chart_bytes
            exported_chart=json.loads(Path(info.value.path()).read_text())
            assert [p["v"] for p in exported_chart["vol"]]==expected
            assert exact_requests==[("/api/workspace/backtest/report",{"run_id":"desk-fixture"}),
                ("/api/workspace/backtest/report/chart",{"run_id":"desk-fixture","trade_index":0,"leg_index":0})]
            page.evaluate("fixtureReport.input_snapshot.general.slip=3")
            page.get_by_role("button",name="Download full saved report JSON").click()
            assert page.get_by_text("Saved revision input envelope differs · download withheld.",exact=True).is_visible()
            assert not errors,errors
            page.close();print(width,"Builder + Desk saved report JSON exact >2^53 model report + safe chart unknown/zero/positive counts, model/revision digests, no rerun, independent supplied-archive replay PASS",flush=True)
        browser.close()


if __name__=="__main__":
    run()
