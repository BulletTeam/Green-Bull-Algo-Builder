"""Actual Quant mobile linked workbook on isolated TLS/PG fixture."""
import re
from playwright.sync_api import expect

def exercise_sheet_graph_browser(browser,origin):
    from pg_workspace_browser import _open_quant_page
    ctx=browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    try:
        page=ctx.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(origin+"/quant-lab");expect(page.locator("#auth")).to_be_visible()
        page.locator("#login").get_by_label("Username").fill("bob")
        page.locator("#login").get_by_label("Password").fill("ci-fixture-password-123")
        page.locator("#login").get_by_role("button",name="Sign in",exact=True).click()
        expect(page.locator("#t-home")).to_contain_text("ওয়াচলিস্ট",timeout=10000)
        _open_quant_page(page,"Labs")
        page.locator("#dockKind").select_option("stock")
        page.locator("#dockNew").click()
        add=page.locator("#dockTools").get_by_role("button",name="Research Spreadsheet",exact=True)
        add.click();add.click()
        panels=page.locator("#dockCanvas .dock-panel").filter(has_text="Research Spreadsheet")
        expect(panels).to_have_count(2);source,target=panels.nth(0),panels.nth(1)
        source.get_by_label("Sheet name",exact=True).fill("Source")
        source.get_by_label("Sheet name",exact=True).press("Tab")
        source.get_by_label("Cell A1",exact=True).fill("13")
        target.get_by_label("Sheet name",exact=True).fill("Target")
        target.get_by_label("Sheet name",exact=True).press("Tab")
        target.get_by_label("Linked source cell",exact=True).fill("A1")
        target.get_by_label("Linked destination cell",exact=True).fill("A1")
        target.get_by_role("button",name="Insert exact sheet cell reference").click()
        expect(target.get_by_label("Cell A1",exact=True)).to_have_value(re.compile(r"^=GB.CELL"))
        target.get_by_label("Cell B1",exact=True).fill("=A1*2")
        with page.expect_response(lambda r:r.url.endswith("/api/workspace/labs/sheet/graph")) as first:
            target.get_by_role("button",name="Calculate sheet",exact=True).click()
        assert first.value.ok,first.value.text()
        expect(target).to_contain_text("Linked pinned workbook")
        expect(target.locator("output").filter(has_text="26")).to_be_visible()
        source.get_by_label("Cell A1",exact=True).fill("17")
        expect(target).to_contain_text("Edited · calculate")
        expect(target.locator("output").filter(has_text="26")).to_have_count(0)
        with page.expect_response(lambda r:r.url.endswith("/api/workspace/labs/sheet/graph")) as next_result:
            target.get_by_role("button",name="Calculate sheet",exact=True).click()
        assert next_result.value.ok
        digest=next_result.value.json()["evidence_sha256"]
        assert digest!=first.value.json()["evidence_sha256"]
        expect(target.locator("output").filter(has_text="34")).to_be_visible()
        with page.expect_download() as dl:target.get_by_role("button",name="Export linked workbook JSON",exact=True).click()
        assert dl.value.suggested_filename=="greenbull-linked-workbook.json"
        with page.expect_response(lambda r:r.url.endswith("/api/workspace/labs/sheet/graph/xlsx")) as exported:
            with page.expect_download() as xlsx:target.get_by_role("button",name="Export calculated XLSX",exact=True).click()
        assert xlsx.value.suggested_filename=="greenbull-linked-workbook.xlsx"
        assert exported.value.ok and exported.value.json()["evidence_sha256"]==digest
        page.locator("#dockProjectName").fill("Linked graph browser fixture")
        with page.expect_response(lambda r:r.url.endswith("/api/workspace/labs/projects/save")) as saved:
            page.locator("#dockSaveAs").click()
        assert saved.value.ok,saved.value.text()
        saved_project=saved.value.json()
        project,revision=saved_project["project_id"],saved_project["revision"]
        assert type(revision) is int and revision>=1
        with page.expect_response(lambda r:r.url.endswith("/api/workspace/labs/projects")) as listing:
            page.locator("#dockListProjects").click()
        assert listing.value.ok
        page.locator("#dockProjects").select_option(project)
        page.once("dialog",lambda d:d.accept())
        with page.expect_response(lambda r:r.url.endswith("/api/workspace/labs/projects/read")) as opened:
            page.locator("#dockOpenProject").click()
        assert opened.value.ok,opened.value.text()
        restored=opened.value.json()
        assert restored["project_id"]==project and restored["revision"]==revision
        # The network response alone does not prove the awaited client-side
        # restore has replaced the old workspace DOM. Old and saved cells are
        # identical here; wait for the actual UI restore-completion receipt,
        # emitted after dockChange() has remounted both Sheet panels.
        expect(page.locator("#dockProjectStatus")).to_have_text(
            f"Opened project Linked graph browser fixture · revision {revision}")
        expect(target.get_by_label("Cell B1",exact=True)).to_have_value("=A1*2")
        expect(target.locator("output").filter(has_text="34")).to_have_count(0)
        with page.expect_response(lambda r:r.url.endswith("/api/workspace/labs/sheet/graph")) as reopened:
            target.get_by_role("button",name="Calculate sheet",exact=True).click()
        assert reopened.value.ok and reopened.value.json()["evidence_sha256"]==digest
        expect(target.locator("output").filter(has_text="34")).to_be_visible()
        assert not errors,errors
        print("LINKED WORKBOOK MOBILE PASS: two exact sheet IDs, stale invalidation, JSON/XLSX graph hash and saved reopen",flush=True)
    finally:ctx.close()
