"""Actual Chromium controls and exact secondary receipt rendering, no provider."""
from pathlib import Path
from playwright.sync_api import sync_playwright


def run(*,executable_path=None):
    from test_paired_index_setup import PairedIndexSetupTests
    from gb_backend.web.desk import setup_scan_view
    fixture=PairedIndexSetupTests();fixture.setUp()
    receipt=fixture.run_scan();item=dict(strategy_id=receipt["strategy_id"],snapshot_hash=receipt["snapshot_hash"],
        instrument="N50",secondary_index="BN",name="Paired")
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,**({"executable_path":executable_path} if executable_path else {}))
        for width in (390,1280):
            page=browser.new_page(viewport={"width":width,"height":850})
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.route("https://paired-fixture.test/**",lambda route:route.fulfill(
                content_type="text/html",body='<div id="t-build"></div><p id="status"></p>'))
            page.goto("https://paired-fixture.test/")
            page.add_script_tag(content="\n".join(Path("builder/ui/js/"+name+".js").read_text() for name in ("00_core","10_build","20_jobs")))
            page.evaluate("""() => {
                META={info:{inst:'N50'},sources:[['close','Close','Price'],['ref_close','Secondary Close','Reference'],['number','Number','Value']],ops:[['above','Is Above']]};
                S={general:{tf:5},cases:[{name:'Fixture',entry:[{on:true,join:'AND',l:'close',op:'above',r:'number',num:0,mul:1}],exit:[]}]};
                renderBuild=()=>document.getElementById('t-build').replaceChildren(pairedIndexPanel(),condRow('cases.0.entry',S.cases[0].entry,0,'Fixture','Entry'));
                renderBuild();
            }""")
            select=page.get_by_label("Pinned secondary index (historical research only)")
            assert select.locator("option[value=N50]").count()==0
            assert 'ref_close' not in page.evaluate("conditionSourceCatalog().map(r=>r[0])")
            select.select_option("BN")
            assert page.evaluate("JSON.parse(localStorage.getItem('ab_S2')).general.secondary_index")=="BN"
            assert 'ref_close' in page.evaluate("conditionSourceCatalog().map(r=>r[0])")
            assert page.get_by_text("Standard Backtest, Paper and Live are unavailable",exact=False).is_visible()
            assert not errors,errors
            page.close()
            page=browser.new_page(viewport={"width":width,"height":850})
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.set_content('<main id="workspace">'+setup_scan_view.HTML+'</main>')
            page.evaluate("""({item,receipt})=>{
                window.fixtureItem=item;window.fixtureReceipt=receipt;window.lastScanRequest=null;
                window.$=id=>document.getElementById(id);window.epoch=1;
                window.node=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el;};
                window.labTable=(host,cols,rows)=>{const table=node('table','');const head=node('tr','');cols.forEach(c=>head.append(node('th',c)));table.append(head);
                    rows.forEach(row=>{const tr=node('tr','');row.forEach(c=>tr.append(node('td',c)));table.append(tr)});host.append(table);};
                window.api=async(path,body)=>{if(path==='/api/workspace/strategies')return {items:[fixtureItem]};window.lastScanRequest=body;return fixtureReceipt;};
            }""",dict(item=item,receipt=receipt))
            page.add_script_tag(content=setup_scan_view.JS)
            page.get_by_text("Refresh strategy revisions",exact=True).click()
            page.get_by_label("Saved strategy revision").select_option(item["strategy_id"])
            page.get_by_label("From date").fill(receipt["start"])
            page.get_by_label("Through date").fill(receipt["end"])
            page.get_by_text("Check saved entry conditions",exact=True).click()
            assert page.get_by_text("Pinned secondary index BN · legacy_gb_spot",exact=True).is_visible()
            assert page.get_by_text("Secondary stored minutes 374 / 375 · missing 1 · complete chart buckets 74 / 75",exact=False).is_visible()
            assert page.get_by_text("Secondary closed bucket",exact=True).is_visible()
            assert page.evaluate("lastScanRequest")==dict(strategy_id=item["strategy_id"],snapshot_hash=item["snapshot_hash"],start=receipt["start"],end=receipt["end"],spot_source="legacy_gb_spot")
            assert not errors,errors
            page.close()
            print(width,"paired historical research selector, receipt, missing minutes PASS",flush=True)
        browser.close()


if __name__=="__main__":
    run()
