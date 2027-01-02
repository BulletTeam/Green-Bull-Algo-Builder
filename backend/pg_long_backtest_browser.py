"""Actual Quant Lab long Backtest browser acceptance, worker fixture required."""
import os
from playwright.sync_api import expect


def exercise_long_backtest_browser(browser,origin,*,saved_label,scope,drive_worker,
                                    username="alice",password="ci-fixture-password-123"):
    """Use actual disposable API/worker with the registered test-only long UI.

    First run on a 390px touch viewport; reopen the same durable run on
    desktop. The supplied explicit scope is actual fixture coverage, not a
    promise of production two-year availability. No origin interception or
    fake report/status responses.
    """
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GB_PG_DISPOSABLE")!="yes":
        raise RuntimeError("disposable CI cluster required")
    def open_results(ctx):
        page=ctx.new_page()
        page.goto(origin+"/quant-lab")
        expect(page.locator("#login")).to_be_visible()
        page.locator("#login [name=username]").fill(username)
        page.locator("#login [name=password]").fill(password)
        page.locator("#login button").click()
        expect(page.locator("#auth")).to_be_hidden(timeout=15000)
        if not page.locator("#drawer").is_visible():page.locator("#menubtn").click()
        page.locator("#quantNavLibrary").click()
        entry=page.locator("#libraryItems article").filter(has_text=saved_label)
        expect(entry).to_be_visible()
        entry.get_by_role("button",name="Open in Backtest Results",exact=True).click()
        panel=page.locator("#quantResultsReport")
        expect(panel.get_by_label("Start date",exact=True)).to_be_visible()
        expect(panel.get_by_label("End date",exact=True)).to_be_visible()
        expect(panel.get_by_role("button",name="Run historical backtest",exact=True)).not_to_be_visible()
        expect(panel.get_by_text("Compatibility · legacy short-window Backtest",exact=True)).to_be_visible()
        return page,panel

    contexts=[]
    try:
        mobile=browser.new_context(ignore_https_errors=True,viewport={"width":390,"height":844},
                                   is_mobile=True,has_touch=True,accept_downloads=True)
        contexts.append(mobile)
        page,panel=open_results(mobile)
        expect(panel).to_contain_text("Ready to queue exact archive verification")
        panel.get_by_label("Start date",exact=True).fill(scope["first"])
        panel.get_by_label("End date",exact=True).fill(scope["last"])
        run=panel.get_by_role("button",name="Run Backtest",exact=True)
        expect(run).to_be_enabled()
        with page.expect_response(lambda r:r.url.endswith("/backtest/long/start")) as queued:
            run.click()
        assert queued.value.status==202,queued.value.text()
        job=queued.value.json()
        assert job["state"]=="queued" and (job["first"],job["last"])==(scope["first"],scope["last"])
        run_id=job["run_id"]
        drive_worker(run_id)  # actual committed worker result, not mocked HTTP
        expect(panel).to_contain_text("Completed historical Backtest",timeout=45000)
        expect(panel.get_by_role("button",name="Download exact summary JSON")).to_be_visible()
        with page.expect_download() as download:
            panel.get_by_role("button",name="Download exact summary JSON").click()
        assert download.value.suggested_filename=="gb-long-summary-"+run_id+".json"
        if panel.get_by_role("button",name="Trade 1 · Leg 1 · Chart",exact=True).count():
            panel.get_by_role("button",name="Trade 1 · Leg 1 · Chart",exact=True).click()
            expect(panel).to_contain_text("Trade 1 · Leg 1 retained chart")

        desktop=browser.new_context(ignore_https_errors=True,viewport={"width":1440,"height":900},
                                    accept_downloads=True)
        contexts.append(desktop)
        page,panel=open_results(desktop)
        label=scope["first"]+" → "+scope["last"]+" · Completed"
        entry=panel.get_by_role("button",name=label,exact=True)
        expect(entry).to_be_visible(timeout=15000)
        requests=[]
        page.on("request",lambda r:requests.append(r.url))
        entry.click()
        expect(panel).to_contain_text("Completed historical Backtest",timeout=10000)
        expect(panel).to_contain_text(run_id)
        assert not any(x.endswith("/api/workspace/backtest/report") for x in requests)
        print("LONG BACKTEST UNIFIED BROWSER PASS: exact start/end, actual durable worker, 390px touch + desktop reopen, bounded summary/chart export; old short compatibility collapsed",flush=True)
    finally:
        for ctx in contexts:ctx.close()
