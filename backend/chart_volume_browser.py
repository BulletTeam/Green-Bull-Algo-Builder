"""Actual local Builder UI -> retained Library chart, never recalculated."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlsplit
import os
import sys

from playwright.sync_api import sync_playwright, expect

sys.path[:0] = [str(Path("builder").resolve()), str(Path("builder/tests").resolve())]
import algo_builder as gb
from test_chart_volume_evidence import complete_runs


def exercise(browser):
    old = gb.DATA.copy()
    with TemporaryDirectory() as root:
        db = str(Path(root) / "app.db")
        store = gb.SQLiteStore(db)
        try:
            runs = complete_runs(root, store)
        finally:
            store.db.close()
        fresh = gb.SQLiteStore(db)
        server = gb.ThreadingHTTPServer(("127.0.0.1", 0), gb.BuilderRequestHandler)
        origin = "http://127.0.0.1:" + str(server.server_address[1])
        thread = Thread(target=server.serve_forever, daemon=True)
        try:
            with patch.object(gb, "STORE", fresh), patch.object(gb, "backtest", side_effect=AssertionError("No rerun")), patch.object(gb, "chart_data", side_effect=AssertionError("No chart recalculation")), patch.object(gb, "make_feed", side_effect=AssertionError("No provider feed")):
                thread.start()
                expected = {"mixed": "Positive 4 · Zero 1 · Unknown 1 · RVOL Unavailable",
                            "zero": "Positive 0 · Zero 6 · Unknown 0 · RVOL Unavailable",
                            "known": "Positive 6 · Zero 0 · Unknown 0 · RVOL 2.00×"}
                for width in [390, 1280]:
                    for name, run_id in runs.items():
                        errors, reads = [], []
                        with browser.new_context(viewport={"width":width, "height":850},
                                                 is_mobile=width==390, has_touch=width==390) as ctx:
                            def route(r):
                                parsed=urlsplit(r.request.url)
                                if r.request.url.startswith(origin+"/") and (
                                    parsed.path in ("/", "/api/meta") or
                                    parsed.path.startswith(("/api/vault/", "/api/profile/"))):
                                    if parsed.path == "/api/vault/run_chart":
                                        reads.append(r.request.post_data_json)
                                    r.continue_()
                                else:
                                    # Other optional market widgets and all external URLs
                                    # are not needed for this retained-report acceptance.
                                    r.abort()
                            ctx.route("**/*", route)
                            page=ctx.new_page()
                            page.on("pageerror", lambda e:errors.append(str(e)))
                            page.goto(origin + "/#pre")
                            button=page.get_by_role("button",name="Show strategy Backtest N50 "+run_id[:8],exact=True)
                            expect(button).to_be_visible(timeout=15000)
                            button.click()
                            page.get_by_role("button",name="Open saved backtest report").click()
                            page.get_by_role("tab",name="Trades",exact=True).click()
                            table=page.get_by_role("table",name="Backtest trade results table")
                            expect(table.locator("tbody")).to_contain_text("130")
                            table.locator("tbody tr").first.click()
                            evidence=page.locator("#gbTradechartVolumeEvidence")
                            expect(evidence).to_contain_text(expected[name])
                            expect(page.get_by_label("Historical spot chart",exact=True)).to_be_visible()
                            expect(page.get_by_label("vol",exact=True)).to_be_visible()
                            if name == "mixed":
                                page.get_by_label("Trade range").select_option("trade")
                                canvas=page.get_by_label("Historical spot chart",exact=True)
                                canvas.scroll_into_view_if_needed()
                                # Focus trade spans 4 + 40 + 40 = 84 minutes from the open.
                                # At phone width there is no ambiguous subpixel minute.
                                rect=canvas.bounding_box()
                                for m,value in [(1,"0"),(2,"Unavailable")]:
                                    x=rect["x"]+2+(m+.5)/84*(rect["width"]-54)
                                    page.mouse.click(x,rect["y"]+70)
                                    expect(page.get_by_label("Crosshair details").get_by_text(value,exact=True)).to_be_visible()
                            assert reads == [dict(run_id=run_id,trade_index=0,leg_index=0)], reads
                            # Unchanged old retained report with absent volume points:
                            # the display never fabricates observed zero counts.
                            assert page.evaluate("""() => {
                                const d={tf:1,open:60,spot:[{t:60,c:1,o:1}],vol:[]};
                                const e=chartVolumeEvidence(d);
                                return e.unknown===1&&e.zero===0&&e.positive===0&&rvolTxt(d,e)==='Unavailable';
                            }""")
                            assert not errors, errors
                        print(f"Saved chart {name} {width}px exact historical volume/RVOL PASS",flush=True)
        finally:
            if thread.is_alive():
                server.shutdown()
                thread.join(timeout=5)
            server.server_close()
            fresh.db.close()
            gb.DATA.update(old)


if __name__ == "__main__":
    with sync_playwright() as pw:
        args={"headless":True}
        if os.environ.get("GB_CHROMIUM_EXECUTABLE"):
            args["executable_path"]=os.environ["GB_CHROMIUM_EXECUTABLE"]
        browser=pw.chromium.launch(**args)
        try:exercise(browser)
        finally:browser.close()
