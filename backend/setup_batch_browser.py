"""Normal saved-revision batch UI exact source/identity acceptance."""
import json
from playwright.sync_api import expect
from gb_backend.ai.scan_receipts import seal_page
from pg_setup_batch_ci import batch_settings


def exercise_setup_batch_browser(page,origin):
    identity=page.request.get(origin+"/api/auth/me")
    assert identity.ok,identity.text()
    headers={"Origin":origin,"X-GB-Principal":identity.json()["uid"]}
    items=[]
    for name,instrument,limit in (("Browser batch N50","N50",150),("Browser batch BN","BN",250),("Browser batch SEN","SEN",1)):
        response=page.request.post(origin+"/api/workspace/strategies/save",headers=headers,
                                   data=dict(name=name,instrument=instrument,settings=batch_settings(limit)))
        assert response.ok,response.text()
        items.append(response.json())
    requests=[]
    def capture(r):
        if r.url==origin+"/api/workspace/scans/strategy-setup/batch":requests.append(r.post_data_json)
    page.on("request",capture)
    page.locator("#setupScanRefresh").click()
    expect(page.locator("#setupBatchChoices")).to_contain_text("Browser batch N50")
    for item in items:page.get_by_label("Select saved revision "+item["name"]+" "+item["snapshot_hash"][:12],exact=True).check()
    page.get_by_label("Retained source for Browser batch N50",exact=True).select_option("upstox_spot")
    page.locator("#setupBatchStart").fill("2023-02-02");page.locator("#setupBatchEnd").fill("2023-02-02")
    assert requests==[]
    with page.expect_response(lambda r:r.url==origin+"/api/workspace/scans/strategy-setup/batch") as response:
        page.locator("#setupBatchRun").click()
    assert response.value.ok,response.value.text()
    result=response.value.json();assert result==seal_page(result)
    assert result["receipt_available_revisions"]==3 and result["case_condition_occurrences"]==3 and not result["execution_eligible"]
    receipts={row["request"]["strategy_id"]:row for row in result["rows"]}
    assert receipts[items[0]["strategy_id"]]["receipt"]["instrument"]=="N50"
    assert receipts[items[1]["strategy_id"]]["receipt"]["instrument"]=="BN"
    assert receipts[items[2]["strategy_id"]]["receipt"]["days"][0]["cases"][0]["state"]=="missing_or_incomplete_nominal_session"
    expect(page.locator("#setupBatchResults")).to_contain_text("3 of 3 exact revision receipts")
    with page.expect_download() as download:page.locator("#setupBatchExport").click()
    with open(download.value.path(),encoding="utf-8") as stream:assert json.load(stream)==result
    page.get_by_label("Select saved revision "+items[0]["name"]+" "+items[0]["snapshot_hash"][:12],exact=True).uncheck()
    expect(page.locator("#setupBatchExport")).to_be_disabled()
    assert len(requests)==1
    page.remove_listener("request",capture)
    for item in items:
        response=page.request.post(origin+"/api/workspace/strategies/archive",headers=headers,
                                   data=dict(strategy_id=item["strategy_id"],visibility_revision=item["visibility_revision"]))
        assert response.ok,response.text()
    print("ACTUAL SAVED SETUP BATCH BROWSER PASS: distinct immutable revisions and sources, raw occurrences/unknown, manual run and exact export",flush=True)
