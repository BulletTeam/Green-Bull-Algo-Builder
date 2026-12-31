"""Normal Quant Lab HTTPS UI acceptance for the exact central archive snapshot."""
from pathlib import Path
import json
from playwright.sync_api import expect
from gb_backend.ai.research_evidence import canonical


def exercise_option_archive_browser(page,origin,open_page):
    # Caller is already authenticated in the real disposable PostgreSQL browser
    # fixture and on its Labs page. No actual broker session is available.
    page.locator("#dockKind").select_option("options")
    page.locator("#dockNew").click()
    page.locator("#dockTools").get_by_role("button",name="Historical LTP Accuracy Replay",exact=True).click()
    panel=page.locator("#dockCanvas article").filter(has=page.get_by_text("Historical LTP Accuracy Replay",exact=True))
    expect(panel.get_by_label("Historical data source",exact=True)).to_have_value("archive")
    panel.get_by_label("Underlying",exact=True).select_option("BANKNIFTY")
    panel.get_by_label("Expiry year",exact=True).fill("2026")
    panel.get_by_label("Expiry month",exact=True).fill("11")
    with page.expect_response(lambda r:r.url.endswith("/api/workspace/labs/options/history/expiries")) as response:
        panel.get_by_role("button",name="Load historical expiries",exact=True).click()
    assert response.value.ok and response.value.request.post_data_json["account_id"] is None,response.value.text()
    panel.get_by_label("Listed expiry",exact=True).select_option("2026-11-27")
    panel.get_by_label("Strike prefix",exact=True).fill("24000")
    with page.expect_response(lambda r:r.url.endswith("/api/workspace/labs/options/history/contracts")) as response:
        panel.get_by_role("button",name="Load listed contracts",exact=True).click()
    assert response.value.ok and response.value.request.post_data_json["account_id"] is None,response.value.text()
    panel.get_by_role("checkbox",name="BANKNIFTY 24000 CE",exact=True).check()
    panel.get_by_role("checkbox",name="BANKNIFTY 24000 PE",exact=True).check()
    panel.get_by_label("Historical session",exact=True).fill("2026-11-26")
    panel.get_by_label("Fixed assumed IV %",exact=True).fill("20")
    panel.get_by_label("Assumed rate %",exact=True).fill("5")
    with page.expect_response(lambda r:r.url.endswith("/api/workspace/labs/options/history/read")) as response:
        panel.get_by_role("button",name="Read completed historical session",exact=True).click()
    assert response.value.ok and response.value.request.post_data_json["account_id"] is None,response.value.text()
    snap_path=origin+"/api/workspace/labs/options/history/snapshot"
    with page.expect_response(lambda r:r.url==snap_path) as prepared:
        panel.get_by_role("button",name="Prepare retained option replay",exact=True).click()
    assert prepared.value.ok,prepared.value.text()
    preview=prepared.value.json();a=preview["report"]
    assert not a["point_in_time_verified"] and not a["execution_eligible"] and len(a["series"])==2
    assert len(a["pairs"][0]["points"])==3 and a["pairs"][0]["points"][0]["spot_close"] is None
    expect(panel.get_by_role("button",name="Save exact retained option snapshot",exact=True)).to_be_enabled()
    with page.expect_response(lambda r:r.url==snap_path) as saved:
        panel.get_by_role("button",name="Save exact retained option snapshot",exact=True).click()
    assert saved.value.ok,saved.value.text()
    receipt=saved.value.json();assert receipt["evidence_sha256"]==preview["evidence_sha256"]
    expect(panel).to_contain_text("Private immutable option snapshot saved")
    # Actual shell API rejects provider-account substitution before fetch.
    assert page.evaluate("""async()=>{try{await quantSession.request('/api/workspace/labs/options/history/read',{account_id:'forbidden-real-account'});return false;}catch(e){return e.message.includes('central archive history only');}}""")
    open_page(page,"Analysis")
    page.locator("#labLibraryRefresh").click()
    row=page.locator("#labLibrary article").filter(has_text=receipt["evidence_sha256"])
    expect(row).to_have_count(1)
    row.get_by_role("button",name="Replay retained option session",exact=True).click()
    dialog=page.locator("#optionArchiveReplay");expect(dialog).to_be_visible()
    expect(dialog).to_contain_text("1/"+str(len(a["timeline"]))+" shared retained observations")
    expect(dialog).to_contain_text("source "+a["source_snapshot_sha256"])
    page.locator("#optionReplaySeek").evaluate("(e,n)=>{e.value=n;e.dispatchEvent(new Event('input'));}",len(a["timeline"])-1)
    expect(dialog).to_contain_text("3 paired observations")
    expect(dialog.locator("svg.dock-curve").first).to_be_visible()
    page.locator("#optionReplayPin").click()
    page.locator("#optionReplaySeek").evaluate("e=>{e.value=0;e.dispatchEvent(new Event('input'));}")
    expect(page.locator("#optionReplayPins")).to_contain_text("Later than cursor; hidden")
    with page.expect_download() as download:page.locator("#optionReplayExport").click()
    raw=Path(download.value.path()).read_bytes();cp=json.loads(raw)
    assert cp["checkpoint_sha256"]==canonical(cp["checkpoint"])[1]
    assert cp["checkpoint"]["cursor_close_ms"]==a["timeline"][0]
    assert cp["checkpoint"]["pins"]==[a["timeline"][-1]]
    page.locator("#optionReplayClose").click()
    page.locator("#optionReplayImport").set_input_files(dict(name="replay.json",mimeType="application/json",buffer=raw))
    expect(dialog).to_be_visible();expect(page.locator("#optionReplayPins")).to_contain_text("Later than cursor; hidden")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.locator("#optionReplayClose").click()
    print("QUANT LAB OPTION ARCHIVE REPLAY PASS: central normal UI, exact archive save, private Library shared clock, paired prefix and fresh checkpoint",flush=True)
