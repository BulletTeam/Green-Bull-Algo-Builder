"""Real retained chart UI cannot alias duplicate case names or legacy charts."""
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
from test_exact_chart_case_index import complete_duplicate_cases


def exercise(browser):
    old=gb.DATA.copy()
    with TemporaryDirectory() as root:
        db=str(Path(root)/"app.db")
        store=gb.SQLiteStore(db)
        try:
            run,_=complete_duplicate_cases(root,store)
            owner=store.active_user()
            result=store.read_completed_backtest(owner,run)["result"]
            charts=[store.read_completed_backtest_chart(owner,run,i,0) for i in range(2)]
            # Pre-fix artifact could retain the last same-name case's chart
            # overlays and levels even with a different trade.case_index.
            legacy=deepcopy(charts)
            for c in legacy:c.pop("case_evidence")
            legacy[0]["overlays"]=deepcopy(legacy[1]["overlays"])
            legacy[0]["lines"]=[dict(name="এন্ট্রি",v=101,color="#4f9cff"),
              dict(name="SL",v=71,color="#ff6161"),dict(name="টার্গেট",v=141,color="#2ecc71")]
            legacy_id=gb.uuid.uuid4().hex
            store.save_completed_backtest(owner,legacy_id,"N50",result,
                                          {f"{i}:0":chart for i,chart in enumerate(legacy)})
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
                            expect(table.locator("tbody tr")).to_have_count(2)
                            for i in (0,1):
                                table.locator("tbody tr").nth(i).click()
                                spot=page.get_by_label("Historical spot chart",exact=True)
                                premium=page.get_by_label("Historical option premium chart",exact=True)
                                expect(spot).to_be_visible();expect(premium).to_be_visible()
                                note=page.locator("#gbTradechartCaseEvidence")
                                if rid==run:
                                    expect(note).to_contain_text("Recorded strategy case #"+str(i+1))
                                    assert spot.evaluate("c=>c._o.lines.map(x=>x.name)")==[charts[i]["overlays"][0]["name"]]
                                    assert premium.evaluate("c=>Object.fromEntries(c._o.hlines.map(x=>[x.name,x.v]))")=={
                                        x["name"]:x["v"] for x in charts[i]["lines"]}
                                else:
                                    expect(note).to_contain_text("case identity is ambiguous")
                                    assert spot.evaluate("c=>c._o.lines.length")==0
                                    assert premium.evaluate("c=>c._o.hlines.length")==0
                                assert premium.evaluate("c=>c._o.marks.map(x=>x.k)")==["in","out"]
                                page.get_by_role("button",name="Close trade chart",exact=True).click()
                            assert reads==[dict(run_id=rid,trade_index=i,leg_index=0) for i in (0,1)],reads
                            assert not errors,errors
                        print(f"Saved duplicate-name {'exact' if rid==run else 'legacy'} case charts {width}px PASS",flush=True)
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
