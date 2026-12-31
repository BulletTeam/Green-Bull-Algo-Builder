"""Real Builder retained-report UI: opposite leg plans and legacy chart guard."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlsplit
import os
import sys
from playwright.sync_api import sync_playwright, expect

sys.path[:0]=[str(Path("builder").resolve()),str(Path("builder/tests").resolve())]
import algo_builder as gb
from test_basket_chart_levels import complete_basket, EXPECTED


def exercise(browser):
    old=gb.DATA.copy()
    with TemporaryDirectory() as root:
        db=str(Path(root)/"app.db")
        store=gb.SQLiteStore(db)
        try:
            run,_=complete_basket(root,store)
            owner=store.active_user()
            # Pre-feature retained artifact: parent-case levels previously
            # stored for a SELL leg; no immutable per-leg evidence in report.
            original=store.read_completed_backtest(owner,run)["result"]
            legacy=deepcopy(original)
            for leg in legacy["trades"][0]["legs"]:leg.pop("chart_levels")
            charts={}
            for i in range(2):
                chart=store.read_completed_backtest_chart(owner,run,0,i)
                chart.pop("level_evidence")
                chart["lines"]=[dict(name="এন্ট্রি",v=100,color="#4f9cff"),
                   dict(name="SL",v=60,color="#ff6161"),dict(name="টার্গেট",v=160,color="#2ecc71")]
                charts["0:"+str(i)]=chart
            legacy_id=gb.uuid.uuid4().hex
            store.save_completed_backtest(owner,legacy_id,"N50",legacy,charts)
        finally:store.db.close()
        fresh=gb.SQLiteStore(db)
        server=gb.ThreadingHTTPServer(("127.0.0.1",0),gb.BuilderRequestHandler)
        origin="http://127.0.0.1:"+str(server.server_address[1])
        thread=Thread(target=server.serve_forever,daemon=True)
        try:
            with patch.object(gb,"STORE",fresh),patch.object(gb,"backtest",side_effect=AssertionError("No rerun")),patch.object(gb,"chart_data",side_effect=AssertionError("No chart recalculation")),patch.object(gb,"make_feed",side_effect=AssertionError("No provider feed")):
                thread.start()
                for width in (390,1280):
                    for rid in (run,legacy_id):
                        errors,reads=[],[]
                        with browser.new_context(viewport={"width":width,"height":850},
                                                 is_mobile=width==390,has_touch=width==390) as ctx:
                            def route(r):
                                parsed=urlsplit(r.request.url)
                                if r.request.url.startswith(origin+"/") and (parsed.path in ("/","/api/meta") or
                                    parsed.path.startswith(("/api/vault/","/api/profile/"))):
                                    if parsed.path=="/api/vault/run_chart":reads.append(r.request.post_data_json)
                                    r.continue_()
                                else:r.abort()
                            ctx.route("**/*",route)
                            page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
                            page.goto(origin+"/#pre")
                            item=page.get_by_role("button",name="Show strategy Backtest N50 "+rid[:8],exact=True)
                            expect(item).to_be_visible(timeout=15000);item.click()
                            page.get_by_role("button",name="Open saved backtest report").click()
                            page.get_by_role("tab",name="Trades",exact=True).click()
                            table=page.get_by_role("table",name="Backtest trade results table")
                            expect(table.locator("tbody")).to_contain_text("460")
                            table.locator("tbody tr").first.click()
                            dropdown=page.get_by_label("Backtest basket leg",exact=True)
                            for leg in (0,1):
                                if leg:dropdown.select_option(str(leg))
                                canvas=page.get_by_label("Historical option premium chart",exact=True)
                                expect(canvas).to_be_visible()
                                note=page.locator("#gbTradechartLegLevels")
                                if rid==run:
                                    expect(note).to_contain_text("recorded initial modeled plan")
                                    want=EXPECTED[leg]
                                    assert canvas.evaluate("c=>Object.fromEntries(c._o.hlines.map(x=>[x.name,x.v]))")=={
                                        "এন্ট্রি":want["raw_entry"],"SL":want["initial_sl"],
                                        "টার্গেট":want["target"],"T1":want["partial_targets"][0]["price"]}
                                else:
                                    expect(note).to_contain_text("parent-case levels are not substituted")
                                    assert canvas.evaluate("c=>c._o.hlines.length")==0
                            assert reads==[dict(run_id=rid,trade_index=0,leg_index=i) for i in (0,1)],reads
                            assert not errors,errors
                        print(f"Saved basket {'exact' if rid==run else 'legacy'} {width}px opposite leg selection PASS",flush=True)
        finally:
            if thread.is_alive():server.shutdown();thread.join(timeout=5)
            server.server_close();fresh.db.close();gb.DATA.update(old)


if __name__=="__main__":
    with sync_playwright() as pw:
        args={"headless":True}
        if os.environ.get("GB_CHROMIUM_EXECUTABLE"):args["executable_path"]=os.environ["GB_CHROMIUM_EXECUTABLE"]
        browser=pw.chromium.launch(**args)
        try:exercise(browser)
        finally:browser.close()
