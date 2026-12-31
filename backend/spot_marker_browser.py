"""Real fresh Library replay preserves actual signal candle vs model execution."""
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
from test_spot_marker_source import complete_spot_marker_runs


def exercise(browser):
    old=gb.DATA.copy()
    with TemporaryDirectory() as root:
        db=str(Path(root)/"app.db");store=gb.SQLiteStore(db)
        try:runs,start=complete_spot_marker_runs(root,store)
        finally:store.db.close()
        fresh=gb.SQLiteStore(db)
        server=gb.ThreadingHTTPServer(("127.0.0.1",0),gb.BuilderRequestHandler)
        origin="http://127.0.0.1:"+str(server.server_address[1])
        thread=Thread(target=server.serve_forever,daemon=True)
        try:
            with patch.object(gb,"STORE",fresh),patch.object(gb,"backtest",side_effect=AssertionError("No rerun")),patch.object(gb,"chart_data",side_effect=AssertionError("No chart recalculation")),patch.object(gb,"make_feed",side_effect=AssertionError("No provider feed")):
                thread.start()
                for width in (390,1280):
                    for scope,run_id in runs.items():
                        errors,reads=[],[]
                        with browser.new_context(viewport={"width":width,"height":850},is_mobile=width==390,has_touch=width==390) as ctx:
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
                            item=page.get_by_role("button",name="Show strategy Backtest N50 "+run_id[:8],exact=True)
                            expect(item).to_be_visible(timeout=15000);item.click()
                            page.get_by_role("button",name="Open saved backtest report").click()
                            page.get_by_role("tab",name="Trades",exact=True).click()
                            table=page.get_by_role("table",name="Backtest trade results table")
                            expect(table.locator("tbody")).to_contain_text("455" if scope=="5m" else "715")
                            table.locator("tbody tr").first.click()
                            spot=page.get_by_label("Historical spot chart",exact=True)
                            premium=page.get_by_label("Historical option premium chart",exact=True)
                            expect(spot).to_be_visible();expect(premium).to_be_visible()
                            note=page.locator("#gbTradechartSpotReference")
                            tf=5 if scope=="5m" else 1
                            expect(note).to_contain_text("Spot signal close · source 09:15–"+("09:20" if tf==5 else "09:16")+
                                 " IST · premium entry "+("09:22" if tf==5 else "09:18")+" IST")
                            expect(note).to_contain_text(("1" if scope=="missing" else "0")+" spot reference(s) unavailable")
                            got=spot.evaluate("c=>c._o.marks.map(x=>[x.k,x.t,x.event_t,x.source_end,x.reference])")
                            assert got[0]==["in",start*60,(start+tf+2)*60,(start+tf)*60,"signal_close"],got
                            assert len(got)==(1 if scope=="missing" else 2),got
                            assert premium.evaluate("c=>c._o.marks.map(x=>[x.k,x.t])")==[
                                ["in",(start+tf+2)*60],["out",(start+14)*60]]
                            # A display-only time aggregation must not shift
                            # the signal marker or fabricate missing source.
                            display=5 if tf==1 else 10
                            page.get_by_label("Display timeframe").select_option(str(display))
                            page.wait_for_function("(step)=>document.querySelector('canvas[aria-label=\"Historical spot chart\"]')._o.step===step",arg=display*60)
                            assert spot.evaluate("c=>c._o.marks.find(x=>x.k==='in').t")==start*60
                            assert spot.evaluate("c=>c._o.marks.find(x=>x.k==='in').event_t")==(start+tf+2)*60
                            assert reads==[dict(run_id=run_id,trade_index=0,leg_index=0)],reads
                            assert not errors,errors
                        print(f"Saved {scope} spot source vs premium execution {width}px PASS",flush=True)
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
