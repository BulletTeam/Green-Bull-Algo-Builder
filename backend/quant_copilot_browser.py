"""Actual mobile browser witness for an explicitly reviewed local Copilot proposal."""
from decimal import Decimal
from playwright.sync_api import expect


def exercise_quant_copilot(p, origin, uid, symbol):
    p.locator("#dockTools").get_by_role("button",name="Market Microscope",exact=True).click()
    expect(p.locator("#dockCanvas")).to_contain_text("OHLC anatomy")
    canvas=p.locator("#dockCanvas .dock-panel")
    count=canvas.count()
    p.locator("#dockProjectName").fill("Phone Copilot fixture")
    p.locator("#dockSaveAs").click()
    expect(p.locator("#dockProjectStatus")).to_contain_text("Saved project Phone Copilot fixture")
    autosave=p.get_by_label("Autosave this named project",exact=True)
    autosave.check()
    p.locator("#gbCopilot summary").click()
    p.locator("#gbCopilotList").click()
    p.locator("#gbCopilotTool").select_option(label="Market Microscope · 1")
    p.locator("#gbCopilotMember").select_option("NSE:"+symbol)
    with p.expect_response(lambda r:r.url==origin+"/api/workspace/labs/evidence" and len(r.request.post_data_json["members"])==1) as receipt:
        p.locator("#gbCopilotRead").click()
    assert receipt.value.ok,receipt.value.text()
    assert receipt.value.request.header_value("x-gb-principal")==uid
    assert receipt.value.request.post_data_json["members"][0]["symbol"]==symbol
    expect(p.locator("#gbCopilotResult")).to_contain_text("Evidence SHA-256")
    expect(canvas).to_have_count(count)
    p.get_by_role("button",name="Apply formula tool",exact=True).click()
    expect(canvas).to_have_count(count+1)
    expect(autosave).not_to_be_checked()
    expect(p.locator("#dockAutoStatus")).to_contain_text("Autosave paused")
    sheet=canvas.last
    expect(sheet.get_by_label("Cell C3",exact=True)).to_have_value("=(B3/B2-1)*100")
    assert len(sheet.get_by_label("Cell D1",exact=True).input_value())==64
    first=Decimal(sheet.get_by_label("Cell B2",exact=True).input_value())
    last=Decimal(sheet.get_by_label("Cell B3",exact=True).input_value())
    sheet.get_by_role("button",name="Calculate sheet",exact=True).click()
    output=sheet.get_by_label("Cell C3",exact=True).locator("..").locator("output")
    expect(output).not_to_be_empty()
    assert abs(Decimal(output.inner_text())-(last/first-1)*100)<Decimal('0.0001')
    p.locator("#dockUpdateProject").click()
    expect(p.locator("#dockProjectStatus")).to_contain_text("revision 2")
    p.locator("#dockListProjects").click()
    expect(p.locator("#dockProjectStatus")).to_contain_text("saved projects")
    p.locator("#dockProjects").select_option(label="Phone Copilot fixture · revision 2")
    p.once("dialog",lambda dialog:dialog.accept())
    p.locator("#dockOpenProject").click()
    expect(p.locator("#dockProjectStatus")).to_contain_text("Opened project Phone Copilot fixture")
    expect(canvas.last.get_by_label("Cell C3",exact=True)).to_have_value("=(B3/B2-1)*100")
    # Clear only local fixture panels to preserve the caller's previous lab flow.
    canvas.last.get_by_role("button",name="Close",exact=True).click()
    canvas.last.get_by_role("button",name="Close",exact=True).click()
    p.locator("#gbCopilot summary").click()
    expect(p.locator("#gbCopilotResult")).to_be_empty()
    print("PHONE WORKSPACE COPILOT PASS: owner-selected evidence, no unreviewed mutation; explicit formula apply pauses autosave, manual project update/reopen retains formula")
