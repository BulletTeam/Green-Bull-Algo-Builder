"""Actual authenticated mobile saved-revision Advisor on a disposable PG fixture.

Synthetic retained observations/coverage are the only substituted source. The
saved owner revision API, deterministic V4 model, normal Results controls,
authorization and receipt rendering/export are real. No provider/order path.
"""
from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect


def exercise_managed_advisor_browser(browser, origin, open_quant_page, *, password="ci-fixture-password-123"):
    if not origin.startswith("https://127.0.0.1:"):
        raise ValueError("loopback TLS fixture required")
    from test_managed_saved_advisor import ManagedAdvisorTests
    from gb_backend.database import builder_history as history, private_upstox_backtest as private

    fixture = ManagedAdvisorTests()
    fixture.setUp()
    window = dict(state="verified", max_days=len(fixture.days), coverage_token="c"*64,
                  covered_dates=list(reversed(fixture.days)), through_date=fixture.days[-1],
                  spot_source="legacy_gb_spot")

    def coverage(_pool, saved, **kwargs):
        return dict(window, strategy_id=saved["strategy_id"], snapshot_hash=saved["snapshot_hash"],
                    instrument=saved["instrument"], archive_end=kwargs.get("archive_end"),
                    execution_eligible=False, live_orders_enabled=False)

    def dataset(_pool, scope, first, last, _today, **kwargs):
        assert scope["instrument"] == "N50"
        assert (first.isoformat(),last.isoformat()) == (fixture.days[0],fixture.days[-1])
        assert not kwargs, kwargs
        return fixture.data,fixture.receipt

    ctx=browser.new_context(ignore_https_errors=True, viewport={"width":390,"height":844},
                            is_mobile=True,has_touch=True,accept_downloads=True)
    try:
        page=ctx.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(origin+"/quant-lab")
        expect(page.locator("#auth")).to_be_visible()
        page.locator("#login").get_by_label("Username").fill("alice")
        page.locator("#login").get_by_label("Password").fill(password)
        page.locator("#login").get_by_role("button",name="Sign in",exact=True).click()
        expect(page.locator("#t-home")).to_contain_text("ওয়াচলিস্ট",timeout=30000)
        uid=ctx.request.get(origin+"/api/auth/me").json()["uid"]
        headers={"Origin":origin,"X-GB-Principal":uid}

        def post(path,body):
            response=ctx.request.post(origin+path,headers=headers,data=body)
            assert response.ok,response.text()
            return response.json()

        saved=[]
        requests=[]
        try:
            for label,settings in (("V4 Advisor exact selected case",fixture.saved["settings"]),
                                   ("V4 Advisor insufficient sample",deepcopy(fixture.saved["settings"]))):
                if "insufficient" in label:settings["general"]["max_trades"]=1
                saved.append((label,post("/api/workspace/strategies/save",dict(name=label,instrument="N50",settings=settings))))
            assert saved[0][1]["snapshot_hash"]!=saved[1][1]["snapshot_hash"]
            page.on("request",lambda r:requests.append((r.url,r.method)))

            with patch.object(history,"saved_backtest_availability",side_effect=coverage), \
                 patch.object(history,"_automatic_history",side_effect=dataset) as observed_source, \
                 patch.object(private,"route",return_value=None) as binding_read:

                def open_and_run(label,item):
                    open_quant_page(page,"Library")
                    row=page.locator("#libraryItems article").filter(has_text=label)
                    expect(row).to_be_visible()
                    with page.expect_response(lambda r:r.url.endswith("/api/workspace/backtest/coverage")) as covered:
                        row.get_by_role("button",name="Open in Backtest Results",exact=True).click()
                    assert covered.value.ok,covered.value.text()
                    panel=page.locator("#quantResultsReport")
                    expect(panel).to_contain_text("Available: "+str(len(fixture.days))+" trading days")
                    panel.get_by_label("Trading days",exact=True).fill(str(len(fixture.days)))
                    panel.get_by_text("GB AI · Strategy Advisor research",exact=True).click()
                    expect(panel.get_by_role("button",name="Run GB AI Advisor",exact=True)).to_be_disabled()
                    before=sum(r[0].endswith("/api/workspace/backtest/advisor") for r in requests)
                    with page.expect_response(lambda r:r.url.endswith("/api/workspace/strategies/review")) as reviewed:
                        panel.get_by_role("button",name="Load eligible saved cases",exact=True).click()
                    ident={k:item[k] for k in ("strategy_id","snapshot_hash")}
                    assert reviewed.value.ok and reviewed.value.request.post_data_json==ident
                    selector=panel.get_by_label("Advisor saved case",exact=True)
                    expect(selector.locator("option")).to_have_count(2)
                    selector.select_option("0")
                    assert sum(r[0].endswith("/api/workspace/backtest/advisor") for r in requests)==before
                    prior=binding_read.call_count
                    with page.expect_response(lambda r:r.url.endswith("/api/workspace/backtest/advisor"),timeout=120000) as observed:
                        panel.get_by_role("button",name="Run GB AI Advisor",exact=True).click()
                    assert observed.value.ok,observed.value.text()
                    assert binding_read.call_count==prior,"existing archive Advisor read broker bindings"
                    body=observed.value.request.post_data_json
                    assert body==dict(ident,archive_source="existing_archive",days=len(fixture.days),
                                      coverage_token="c"*64,case_index=0)
                    assert observed.value.request.header_value("x-gb-principal")==uid
                    answer=observed.value.json()
                    assert all(answer[k]==v for k,v in ident.items())
                    assert answer["execution_eligible"] is False and answer["live_orders_enabled"] is False
                    return answer,panel,body

                a,panel,body=open_and_run(*saved[0])
                assert a["state"]=="completed" and a["sample"]["total_trades"]==66 and a["sample"]["train_trades"]==45
                assert a["dataset"]["dataset_sha256"]==fixture.receipt["dataset_sha256"] and a["assistant"]["llm_used"] is False
                assert [(p["key"],p["pack"]["all"]["n"],p["pack"]["all"]["net"]) for p in a["advisor"]["profiles"]]==[
                    ("safe",44,2214),("bal",44,2214),("agg",44,2214)]
                expect(panel).to_contain_text("Exact selected archive dataset SHA-256 "+fixture.receipt["dataset_sha256"])
                expect(panel).to_contain_text("2214")
                expect(panel).to_contain_text("Capped ≥99 or no losing trades")
                expect(panel).to_contain_text("No live approval, automatic apply or execution.")
                with page.expect_download() as receipt_export:
                    panel.get_by_role("button",name="Download Advisor research receipt JSON",exact=True).click()
                exported=json.loads(Path(receipt_export.value.path()).read_text(encoding="utf-8"))
                assert exported==a

                b,panel,_=open_and_run(*saved[1])
                assert b["state"]=="unavailable" and b["reason"]=="advisor_insufficient_total_trades" and b["advisor"] is None
                expect(panel).to_contain_text("advisor insufficient total trades")
                expect(panel).to_contain_text("min total trades: 40")
                other=browser.new_context(ignore_https_errors=True)
                try:
                    assert other.request.post(origin+"/api/auth/login",headers={"Origin":origin},
                        data={"username":"bob","password":password}).ok
                    assert other.request.post(origin+"/api/workspace/backtest/advisor",headers={"Origin":origin},data=body).status in (403,404)
                finally:other.close()
                assert ctx.request.post(origin+"/api/workspace/backtest/advisor",headers=headers,
                    data=dict(body,snapshot_hash="f"*64)).status in (403,404)
                for _,item in saved:
                    assert post("/api/workspace/backtest/reports",{k:item[k] for k in ("strategy_id","snapshot_hash")})["items"]==[]
                assert observed_source.call_count==2,observed_source.call_count
                assert not [x for x in requests if x[1]=="POST" and any(x[0].endswith(z) for z in
                    ("/api/workspace/strategies/save","/api/workspace/backtest/saved","/api/workspace/trading/start"))]
                assert not errors,errors
                print("MANAGED ADVISOR MOBILE PASS: exact owner/case/revision/archive, actual 66/45 sample, three 44-trade/2214 profiles, explicit export, insufficient sample, foreign/hash denial, no automatic run/apply/save/order",flush=True)
        finally:
            # Isolate these two disposable saved strategy fixtures from subsequent cases.
            for _,item in saved:
                post("/api/workspace/strategies/archive",{k:item[k] for k in ("strategy_id","visibility_revision")})
    finally:ctx.close()
