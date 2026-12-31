"""Normal mobile Workspace adapter acceptance, using disposable exact index fixture."""
import json
from playwright.sync_api import expect
from gb_backend.ai.scan_receipts import seal_page


def exercise_docked_setup_browser(page,origin):
    # Save two exact revisions with distinct inputs. The existing PG index
    # fixture has 24,000 on 2026-11-26.
    items=[]
    me=page.request.get(origin+"/api/auth/me")
    assert me.ok,me.text()
    headers={"Origin":origin,"X-GB-Principal":me.json()["uid"]}
    for name,threshold in (("Dock setup A",23000),("Dock setup B",25000)):
        response=page.request.post(origin+"/api/workspace/strategies/save",headers=headers,data=dict(name=name,instrument="N50",
            settings=dict(general=dict(tf=5,fresh=False,win_from="09:20",win_to="09:30"),ind={},
              cases=[dict(name="Exact saved condition",entry=[dict(l="close",op="above",r="number",num=threshold)])])))
        assert response.ok,response.text()
        items.append(response.json())
    a,b=items
    requests=[]
    def capture(request):
        if request.url==origin+"/api/workspace/scans/strategy-setup":requests.append(request.post_data_json)
    page.on("request",capture)
    page.locator("#dockKind").select_option("options")
    page.locator("#dockNew").click()
    page.locator("#dockTools").get_by_role("button",name="Saved Strategy Historical Entry Conditions",exact=True).click()
    panel=page.locator("#dockCanvas .dock-panel").filter(has=page.get_by_text("Saved Strategy Historical Entry Conditions",exact=True))
    expect(panel).to_contain_text("Choose an authorized saved strategy revision")
    assert requests==[]
    def select(item):
        page.locator("#dockSelection").get_by_role("button",name="Load Strategy Library",exact=True).click()
        page.locator("#dockSelection").get_by_role("button",name=item["name"]+" · "+item["snapshot_hash"][:10],exact=True).click()
    def run(item,expected):
        expect(panel).to_contain_text(item["snapshot_hash"])
        panel.get_by_label("Saved setup from date",exact=True).fill("2026-11-26")
        panel.get_by_label("Saved setup through date",exact=True).fill("2026-11-26")
        with page.expect_response(lambda r:r.url==origin+"/api/workspace/scans/strategy-setup") as result:
            panel.get_by_role("button",name="Check saved entry conditions",exact=True).click()
        assert result.value.ok,result.value.text()
        body=result.value.request.post_data_json
        assert body==dict(strategy_id=item["strategy_id"],snapshot_hash=item["snapshot_hash"],start="2026-11-26",end="2026-11-26")
        receipt=result.value.json()
        assert receipt==seal_page(receipt) and receipt["days"][0]["cases"][0]["matches"]==expected and not receipt["execution_eligible"]
        expect(panel).to_contain_text("Historical condition evidence ready")
        with page.expect_download() as download:panel.get_by_role("button",name="Export exact saved setup evidence",exact=True).click()
        with open(download.value.path(),encoding="utf-8") as stream:assert json.load(stream)==receipt
        return receipt
    select(a);assert requests==[]
    initial=run(a,3)
    panel.get_by_role("button",name="Pin selection",exact=True).click()
    select(b);assert len(requests)==1
    expect(panel.locator(".dock-context")).to_contain_text("Pinned selection")
    expect(panel.get_by_role("button",name="Export exact saved setup evidence",exact=True)).to_be_disabled()
    assert run(a,3)==initial
    panel.get_by_role("button",name="Follow Lab",exact=True).click()
    assert len(requests)==2
    expect(panel.locator(".dock-context")).to_contain_text("Following Lab")
    assert run(b,0)["snapshot_hash"]==b["snapshot_hash"]
    page.remove_listener("request",capture)
    page.locator("#dockSelection").get_by_role("button",name="Close Lab",exact=True).click()
    for item in items:
        archived=page.request.post(origin+"/api/workspace/strategies/archive",headers=headers,
          data=dict(strategy_id=item["strategy_id"],visibility_revision=item["visibility_revision"]))
        assert archived.ok,archived.text()
    print("DOCKED SAVED SETUP PASS: normal mobile exact inherited/pinned strategy, manual run, no cross-revision result, receipt export",flush=True)
