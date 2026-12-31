"""Actual mobile Chromium Paper polling/rendering of exact synthetic model receipts.

No network, broker execution or credentials; the API fixture is the real
paper_status projection from simultaneous near/next expiry model cases.
"""
from pathlib import Path
import os
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect
from test_strategy_parity import StrategyParity, gb


def exercise_multicase_paper_browser(browser):
    fixture=StrategyParity()
    fixture.setUp()
    sess,_=fixture.multicase_fixture()
    slots={("fixture-owner","fixture"):dict(sess=sess,thread=None,stop=False)}
    with patch.object(gb,"REPLAY_SLOTS",slots),patch.object(gb,"get_current_user",return_value="fixture-owner"), \
         patch.object(gb,"make_feed",side_effect=AssertionError("no provider")):
        gb.paper_tick(sess,fixture.d,fixture.start+2)
        both=gb.clean(gb.paper_status("fixture"))
        gb.paper_tick(sess,fixture.d,fixture.start+3)
        mixed=gb.clean(gb.paper_status("fixture"))
    assert both["sess"]["live_pnl"]==mixed["sess"]["live_pnl"]==20
    context=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
    requests=[];errors=[];external=[]
    context.route("**/*",lambda route:(external.append(route.request.url),route.abort())[-1])
    page=context.new_page()
    page.on("pageerror",lambda error:errors.append(str(error)))
    page.set_content('<meta name="viewport" content="width=device-width, initial-scale=1"><main id="t-paper"><div id="pp-active"></div><div id="pp-stat"></div></main>')
    ui=Path(__file__).resolve().parents[1]/"builder/ui/js"
    for module in ("00_core.js","30_results.js","70_paper.js"):
        page.add_script_tag(content=(ui/module).read_text())
    page.evaluate("""() => {
      window.fixtureCalls=[];window.fixtureReceipt=null;
      window.api=async (path)=>{fixtureCalls.push(path);
        if(path!=='/api/paper/status?id=fixture')throw Error('unexpected call '+path);
        return fixtureReceipt;
      };
      PP.selected='fixture';PP.run=false;
    }""")
    def draw(receipt):
        page.evaluate("(r)=>{fixtureReceipt=r;paperPoll();}",receipt)
    # Both open cases have the same user label and different immutable indices.
    draw(both)
    expect(page.locator("#pp-stat .hero b")).to_have_text("₹20")
    expect(page.locator("#pp-stat tr[data-case-index='0']")).to_contain_text("Case 1 · Same")
    expect(page.locator("#pp-stat tr[data-case-index='2']")).to_contain_text("Case 3 · Same")
    expect(page.locator("#pp-stat tr[data-case-index='0'] td:last-child")).to_have_text("₹60")
    expect(page.locator("#pp-stat tr[data-case-index='2'] td:last-child")).to_have_text("−₹40")
    expect(page.locator("#pp-stat")).to_contain_text("Closed trade P&L ₹0 · Open trade MTM ₹20")
    expect(page.locator("#pp-stat")).to_contain_text("Case 1 | BUY CE 24000.0 2026-12-10 | T1 10 units")
    # Same aggregate but one closes. Poll must refresh all identities rather
    # than leave stale rows merely because P&L stayed unchanged.
    draw(mixed)
    expect(page.locator("#pp-stat tr[data-case-index='2']")).to_have_count(0)
    expect(page.locator("#pp-stat tr[data-case-index='0']")).to_have_count(1)
    expect(page.locator("#pp-stat")).to_contain_text("Closed trade P&L −₹40 · Open trade MTM ₹60")
    expect(page.locator("#pp-stat .hero b")).to_have_text("₹20")
    # Stored event labels are display text, not executable markup.
    from copy import deepcopy
    literal=deepcopy(mixed);literal["sess"]["now"]+=1
    literal["sess"]["events"].append(dict(t="09:19",day="2026-12-03",k="ENTRY",
        msg='<img id="unsafe-paper-event" src="https://invalid.example/not-fetched">'))
    draw(literal)
    expect(page.locator("#pp-stat")).to_contain_text('<img id="unsafe-paper-event"')
    expect(page.locator("#unsafe-paper-event")).to_have_count(0)
    requests=page.evaluate("fixtureCalls")
    assert requests and all(x=="/api/paper/status?id=fixture" for x in requests)
    assert not errors and not external,(errors,external)
    context.close()
    fixture.doCleanups()
    print("MULTICASE PAPER MOBILE PASS: exact model +60/-40 -> 20, both case rows; mixed closed/open unchanged aggregate; no provider or order requests",flush=True)


if __name__=="__main__":
    with sync_playwright() as pw:
        # Local disposable preflight may point at an already provisioned
        # Chromium executable. CI uses its Playwright-installed browser.
        executable=os.environ.get("GB_TEST_CHROMIUM")
        browser=pw.chromium.launch(headless=True,**({"executable_path":executable} if executable else {}))
        try:exercise_multicase_paper_browser(browser)
        finally:browser.close()
