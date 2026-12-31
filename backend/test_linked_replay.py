"""Linked saved-report retrospective replay: exact owner/snapshot, shared clock."""
import json
from copy import deepcopy
from datetime import date
from unittest import TestCase
from uuid import UUID

from desk_auth import Denied
from gb_backend.ai.research_evidence import canonical


def uid(i):return str(UUID(int=i))
PROJECT=uid(100);LAB=uid(101);GROUP=uid(102)
PANEL_A=uid(103);PANEL_B=uid(104);PANEL_C=uid(105)
REPORT_A=uid(201);REPORT_B=uid(202)
ACQUIRED="2026-12-01T12:00:00+00:00"


def fixtures():
    members=[dict(exchange="NSE",symbol="ALPHA",weight="1"),dict(exchange="NSE",symbol="BETA",weight="1")]
    def panel(i,tool):return dict(id=i,tool=tool,wide=False,note="",group_id=GROUP)
    layout=dict(active=LAB,labs=[dict(id=LAB,name="Linked historical Lab",kind="portfolio",
        members=members,strategy=None,groups=[dict(id=GROUP,name="Replay group",context=dict(members=members,strategy=None))],
        panels=[panel(PANEL_A,"chart"),panel(PANEL_B,"table"),panel(PANEL_C,"microscope")])])
    project=dict(project_id=PROJECT,name="Exact project",revision=3,layout=layout,saved_at=ACQUIRED,live=False,execution_eligible=False)
    project=dict(project,evidence_sha256=canonical(project)[1],current=False)
    def receipt(i,symbol,isin,dates):
        bars=[dict(day=d,open=str(100+n),high=str(102+n),low=str(99+n),close=str(101+n),
                   volume=None if n==0 else str(n),fetched_at=ACQUIRED,price_basis="unknown") for n,d in enumerate(dates)]
        report=dict(exchange="NSE",symbol=symbol,instrument=dict(id=uid(i+1000),isin=isin),timeframe="daily",window=20,
                    as_of=dates[-1],source="stored_yahoo_daily",status="stored_history",bars=bars,
                    live=False,execution_eligible=False)
        raw,digest=canonical(report)
        return dict(report_id=uid(i),created_at=ACQUIRED,evidence_sha256=digest,canonical_json=raw,report=report,private=True)
    a=receipt(201,"ALPHA","INE000A01001",["2025-01-01","2025-01-03","2025-01-08"])
    b=receipt(202,"BETA","INE000B01002",["2025-01-02","2025-01-05"])
    return project,{REPORT_A:a,REPORT_B:b}


class LinkedReplayTests(TestCase):
    def setUp(self):
        self.project,self.reports=fixtures()
        self.calls=[]
        self.spec=dict(project_id=PROJECT,project_revision=3,project_sha256=self.project["evidence_sha256"],
            lab_id=LAB,group_id=GROUP,panels=[dict(panel_id=PANEL_A,report_id=REPORT_A,report_sha256=self.reports[REPORT_A]["evidence_sha256"]),
                                             dict(panel_id=PANEL_B,report_id=REPORT_B,report_sha256=self.reports[REPORT_B]["evidence_sha256"])])
    def project_read(self,project_id,revision):
        self.calls.append(("project",project_id,revision))
        if project_id!=PROJECT or revision!=3:raise Denied("not_found")
        return deepcopy(self.project)
    def report_read(self,report_id):
        self.calls.append(("report",report_id))
        if report_id not in self.reports:raise Denied("not_found")
        return deepcopy(self.reports[report_id])
    def prepare(self,spec=None):
        from gb_backend.ai.linked_replay import prepare
        return prepare(self.spec if spec is None else spec,self.project_read,self.report_read)
    def reopen(self,checkpoint,digest=None):
        from gb_backend.ai.linked_replay import reopen
        return reopen(json.dumps(dict(checkpoint=checkpoint,checkpoint_sha256=digest or canonical(checkpoint)[1])),
                      self.project_read,self.report_read)

    def test_ui_comparison_pins_never_show_future_close(self):
        import shutil, subprocess
        from pathlib import Path
        if not shutil.which("node"): self.skipTest("Node required")
        source=(Path(__file__).parent/"gb_backend/web/desk/lab_linked_replay.py").read_text()
        render=source[source.index("function linkedReplayRender()"):source.index("function linkedReplayStep(")]
        r=self.prepare()
        fixture=r"""
const assert=require('node:assert/strict'), nodes=new Map(), LINKED_REPLAY_ENGINES=new Set();
function node(){return {replaceChildren(){this.rows=[]},append(){},setAttribute(){}};}
const $=id=>{if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);};
const labTable=(host,head,rows)=>{host.rows=rows;};
const dockButton=()=>node();
const linkedReplayViews=[{info:node(),content:node()},{info:node(),content:node()}];
"""
        check=r"""
linkedReplayRender();
for(const row of $('linkedReplayPins').rows){
 assert.equal(row[1],'Later than cursor; hidden');assert.equal(row[2],'Later than cursor; hidden');
}
linkedReplayState.cursor=4;linkedReplayRender();
assert.match($('linkedReplayPins').rows[1][1],/close 103/);
"""
        js=fixture+"let linkedReplayState="+json.dumps(dict(receipt=r,cursor=0,pins=[r['timeline'][1],r['timeline'][-1]]))+";"+render+check
        result=subprocess.run(["node","-"],input=js,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_staggered_date_clock_frozen_sources_and_exact_reopen(self):
        r=self.prepare()
        self.assertEqual(r["timeline"],["2025-01-01","2025-01-02","2025-01-03","2025-01-05","2025-01-08"])
        self.assertEqual(r["prefix_counts"],[[1,0],[1,1],[2,1],[2,2],[3,2]])
        self.assertEqual(r["checkpoint"]["cursor_day"],"2025-01-01")
        self.assertFalse(r["point_in_time_verified"])
        self.assertFalse(r["execution_eligible"])
        self.assertEqual(r["panels"][0]["rows"],self.reports[REPORT_A]["report"]["bars"])
        self.assertEqual(r["panels"][1]["rows"][0]["fetched_at"],ACQUIRED)
        self.assertEqual(r["checkpoint"]["panels"][0]["tool_revision"],"stored_chart_prefix_v1")
        self.assertEqual(r["checkpoint_sha256"],canonical(r["checkpoint"])[1])
        self.assertEqual(self.calls,[("project",PROJECT,3),("report",REPORT_A),("report",REPORT_B)])
        checkpoint=dict(r["checkpoint"],cursor_day="2025-01-05",pins=["2025-01-02","2025-01-05"])
        # Reader still returns the same immutable project/report revisions;
        # there is intentionally no market data provider in this contract.
        self.calls.clear()
        restored=self.reopen(checkpoint)
        self.assertEqual(restored["checkpoint"],checkpoint)
        self.assertEqual(restored["timeline"],r["timeline"])
        self.assertEqual(restored["prefix_counts"],r["prefix_counts"])
        self.assertEqual(restored["panels"],r["panels"])
        self.assertEqual(self.calls,[("project",PROJECT,3),("report",REPORT_A),("report",REPORT_B)])

    def test_reject_tamper_wrong_owner_report_scope_and_unsupported_tools(self):
        r=self.prepare();checkpoint=r["checkpoint"]
        with self.assertRaises(ValueError):self.reopen(dict(checkpoint,cursor_day="2025-01-05"),r["checkpoint_sha256"])
        with self.assertRaises(ValueError):self.reopen(dict(checkpoint,cursor_day="2025-01-04"))
        with self.assertRaises(ValueError):self.reopen(dict(checkpoint,pins=["2025-01-02"]*2))
        change=deepcopy(checkpoint);change["panels"][0]["tool_revision"]="future_unknown"
        with self.assertRaises(ValueError):self.reopen(change)
        # Even recomputing the outer digest cannot substitute another source.
        change=deepcopy(checkpoint);change["panels"][0]["report_sha256"]="0"*64
        with self.assertRaises((ValueError,Denied)):self.reopen(change)
        foreign=deepcopy(self.spec);foreign["panels"][1]["report_id"]=uid(999)
        with self.assertRaises(Denied):self.prepare(foreign)
        unsupported=deepcopy(self.spec);unsupported["panels"][0]["panel_id"]=PANEL_C
        with self.assertRaises(ValueError):self.prepare(unsupported)
        bad=deepcopy(self.spec);bad["panels"][0]["panel_id"]=PANEL_B
        with self.assertRaises(ValueError):self.prepare(bad)
        bad=deepcopy(self.spec);bad["group_id"]=uid(999)
        with self.assertRaises(ValueError):self.prepare(bad)
        bad=deepcopy(self.spec);bad["project_id"]=uid(999)
        with self.assertRaises(Denied):self.prepare(bad)

    def test_maximum_staggered_grid_matches_clock_without_per_date_clock_rebuild(self):
        from datetime import timedelta
        from unittest.mock import patch
        from gb_backend.ai.linked_replay import prepare
        from gb_backend.ai.research_replay import Observation,ReplayClock
        from hashlib import sha256
        project,base=fixtures()
        lab=project["layout"]["labs"][0]
        members=[];panels=[];refs=[];reports={};sources=[]
        for i in range(8):
            symbol=f"FIXTURE{i}";pid=uid(400+i);rid=uid(500+i)
            members.append(dict(exchange="NSE",symbol=symbol,weight="1"))
            panels.append(dict(id=pid,tool="chart" if i%2==0 else "table",wide=False,note="",group_id=GROUP))
            rows=[];observations=[]
            for j in range(120):
                day=(date(2024,1,1)+timedelta(days=8*j+i)).isoformat()
                row=dict(day=day,open="100",high="102",low="99",close=str(100+i%2),volume="7",fetched_at=ACQUIRED,price_basis="unknown")
                raw=canonical(row)[0].encode()
                rows.append(row);observations.append(Observation(day+"T00:00:00Z",ACQUIRED,None,raw,sha256(raw).hexdigest()))
            report=dict(base[REPORT_A]["report"],symbol=symbol,as_of=rows[-1]["day"],bars=rows,window=120,
                        instrument=dict(id=uid(600+i),isin=f"INE000{i}01001"))
            raw,digest=canonical(report)
            reports[rid]=dict(report_id=rid,created_at=ACQUIRED,evidence_sha256=digest,canonical_json=raw,report=report,private=True)
            refs.append(dict(panel_id=pid,report_id=rid,report_sha256=digest))
            sources.append((pid,tuple(observations)))
        lab.update(members=members,panels=panels);lab["groups"][0]["context"]["members"]=members
        project["evidence_sha256"]=canonical({k:v for k,v in project.items() if k not in ("current","evidence_sha256")})[1]
        spec=dict(self.spec,project_sha256=project["evidence_sha256"],panels=refs)
        with patch.object(ReplayClock,"seek",side_effect=AssertionError("must not rebuild for each date")):
            receipt=prepare(spec,lambda *_:project,lambda rid:reports[rid])
        timeline=receipt["timeline"];counts=receipt["prefix_counts"]
        self.assertEqual(len(timeline),960)
        self.assertEqual(counts[0],[1,0,0,0,0,0,0,0]);self.assertEqual(counts[-1],[120]*8)
        # Actual frame semantics independently checked at sparse boundaries.
        clock=ReplayClock(tuple(sources),timeline[0]+"T00:00:00Z",basis="retrospective_observed")
        for index in (0,1,7,8,119,300,601,958,959):
            f=clock.seek(timeline[index]+"T00:00:00Z").frame()
            want=[next((k+1 for k,row in enumerate(values) if row is f[pid]["observation"]),0) for pid,values in sources]
            self.assertEqual(counts[index],want)

    def test_retrospective_clock_preserves_acquisition_without_certifying_as_of(self):
        import hashlib
        from gb_backend.ai.research_replay import Observation,ReplayClock,reopen_checkpoint
        raw=b'{"close":"101"}'
        row=Observation("2025-01-01T00:00:00Z",ACQUIRED,None,raw,hashlib.sha256(raw).hexdigest())
        clock=ReplayClock((("p",(row,)),),"2025-01-01T00:00:00Z",basis="retrospective_observed")
        frame=clock.frame()["p"]
        self.assertEqual(frame["observation"].acquired_at[:10],"2026-12-01")
        self.assertFalse(frame["point_in_time_verified"])
        self.assertEqual(frame["status"],"unverified")
        payload,digest=clock.checkpoint(inputs={},layout={},tool_revisions={})
        restored,_=reopen_checkpoint(payload,digest)
        self.assertEqual(restored,clock)


def exercise_linked_browser(api,project_id,report_ids,expected,acquired=None):
    """Real mobile Chromium controls against supplied explicit fixture API.
    
    Business/ownership acceptance is the actual PostgreSQL HTTP test in
    pg_market_ci; this drives the same rendered UI and validates downloaded
    bytes, independent SHA-256, frozen chart prefix, comparison and fresh page.
    """
    import hashlib
    import os
    import threading
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    from pathlib import Path
    from playwright.sync_api import sync_playwright,expect
    from lab_artifacts_browser import HTML

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path!="/":self.send_error(404);return
            raw=HTML.encode();self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8");self.send_header("Content-Length",str(len(raw)))
            self.end_headers();self.wfile.write(raw)
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}/"
    errors=[]
    try:
        with sync_playwright() as pw:
            binary=os.environ.get("GB_CHROMIUM")
            browser=pw.chromium.launch(headless=True,**(dict(executable_path=binary,args=["--no-sandbox","--disable-gpu","--disable-dev-shm-usage","--no-zygote"]) if binary else {}))
            def new_page():
                page=browser.new_page(viewport=dict(width=390,height=844),has_touch=True,accept_downloads=True)
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.route("**/*",lambda r:r.continue_() if r.request.url.startswith((base,"blob:"+base,"data:")) else r.abort())
                page.expose_function("fixtureApi",api);page.goto(base)
                assert page.evaluate("Boolean(crypto.subtle)")
                return page
            page=new_page();page.locator("#dockListProjects").click()
            page.locator("#dockProjects").select_option(project_id);page.locator("#dockOpenProject").click()
            expect(page.locator("#dockProjectStatus")).to_contain_text("Opened project")
            page.locator("#linkedReplayLoad").click()
            selections=page.locator("#linkedReplaySelection select");expect(selections).to_have_count(len(report_ids))
            for i,rid in enumerate(report_ids):selections.nth(i).select_option(rid)
            page.locator("#linkedReplayPrepare").click()
            expect(page.locator("#linkedReplayDate")).to_contain_text(expected["timeline"][0])
            panels=page.locator("#linkedReplayPanels article");expect(panels).to_have_count(len(report_ids))
            for j,n in enumerate(expected["prefix_counts"][0]):
                expect(panels.nth(j)).to_contain_text(f"{n} observations" if n else "No stored observation")
            # Step by the shared date, not matching row indices.
            page.locator("#linkedReplayNext").click()
            expect(page.locator("#linkedReplayDate")).to_contain_text(expected["timeline"][1])
            for j,n in enumerate(expected["prefix_counts"][1]):
                expect(panels.nth(j)).to_contain_text(f"{n} observations" if n else "No stored observation")
            page.locator("#linkedReplayPin").click()
            # Seek to the final stored date. Chart object must contain exactly
            # the selected report bars, not a current-market read or table-only mock.
            page.locator("#linkedReplaySeek").evaluate("(e,n)=>{e.value=n;e.dispatchEvent(new Event('input'));}",len(expected["timeline"])-1)
            expect(page.locator("#linkedReplayDate")).to_contain_text(expected["timeline"][-1])
            assert page.evaluate("linkedReplayViews[0].chart.bars.length")==expected["prefix_counts"][-1][0]
            for j,p in enumerate(expected["panels"]):
                if "engine_frames" in p:
                    expect(panels.nth(j)).to_contain_text(p["engine_frames"][-1]["source_prefix_sha256"])
                    expect(panels.nth(j)).to_contain_text("Metric")
            page.locator("#linkedReplayPin").click()
            with page.expect_download() as event:page.locator("#linkedReplayExport").click()
            raw=Path(event.value.path()).read_bytes();export=json.loads(raw)
            checkpoint=export["checkpoint"]
            assert hashlib.sha256(canonical(checkpoint)[0].encode()).hexdigest()==export["checkpoint_sha256"]
            assert checkpoint["cursor_day"]==expected["timeline"][-1] and checkpoint["pins"]==[expected["timeline"][1],expected["timeline"][-1]]
            assert checkpoint["panels"]==expected["checkpoint"]["panels"]
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),"mobile replay overflow"
            # Fresh browser context, not existing memory. Import exact bytes.
            page.close();page=new_page()
            page.locator("#linkedReplayImport").set_input_files(dict(name="checkpoint.json",mimeType="application/json",buffer=raw))
            expect(page.locator("#linkedReplayDate")).to_contain_text(expected["timeline"][-1])
            assert page.evaluate("linkedReplayViews[0].chart.bars.length")==expected["prefix_counts"][-1][0]
            expect(page.locator("#linkedReplayPins")).to_contain_text(expected["timeline"][1])
            expect(page.locator("#linkedReplayPins")).to_contain_text(expected["timeline"][-1])
            # Seeking backwards must keep comparison timestamp references but
            # not expose close values that were unavailable at this cursor.
            page.locator("#linkedReplaySeek").evaluate("e=>{e.value=0;e.dispatchEvent(new Event('input'));}")
            expect(page.locator("#linkedReplayDate")).to_contain_text(expected["timeline"][0])
            pin_rows=page.locator("#linkedReplayPins tbody tr")
            expect(pin_rows).to_have_count(2)
            for row in pin_rows.all():
                expect(row).to_contain_text("Later than cursor; hidden")
                expect(row).not_to_contain_text("· close ")
            page.locator("#linkedReplaySeek").evaluate("(e,n)=>{e.value=n;e.dispatchEvent(new Event('input'));}",len(expected["timeline"])-1)
            expect(pin_rows.last).to_contain_text("· close ")
            # A new invalid import must clear every old panel before refusal.
            tamper=json.loads(raw);tamper["checkpoint"]["cursor_day"]=expected["timeline"][0]
            page.locator("#linkedReplayImport").set_input_files(dict(name="tamper.json",mimeType="application/json",buffer=canonical(tamper)[0].encode()))
            expect(page.locator("#linkedReplayStatus")).not_to_contain_text("immutable owned sources")
            expect(page.locator("#linkedReplayPanels article")).to_have_count(0)
            expect(page.locator("#linkedReplayControls")).to_be_hidden()
            if acquired is not None:
                page.locator("#dockListProjects").click()
                page.locator("#dockProjects").select_option(project_id);page.locator("#dockOpenProject").click()
                expect(page.locator("#dockProjectStatus")).to_contain_text("Opened project")
                page.locator("#acquiredReplayLoad").click()
                selections=page.locator("#acquiredReplaySelection select");expect(selections).to_have_count(len(acquired["panels"]))
                for k,p in enumerate(acquired["panels"]):selections.nth(k).select_option(p["report_id"])
                page.locator("#acquiredReplayPrepare").click()
                expect(page.locator("#acquiredReplayCursor")).to_contain_text(acquired["timeline"][0])
                panels=page.locator("#acquiredReplayPanels article");expect(panels).to_have_count(2)
                for j,n in enumerate(acquired["prefix_counts"][0]):
                    expect(panels.nth(j)).to_contain_text(f"{n} known acquired observations" if n else "No known acquisition")
                page.locator("#acquiredReplaySeek").evaluate("(e,n)=>{e.value=n;e.dispatchEvent(new Event('input'));}",len(acquired["timeline"])-1)
                expect(page.locator("#acquiredReplayCursor")).to_contain_text(acquired["timeline"][-1])
                actual=page.evaluate("acquiredReplayViews[0].chart.bars.map(b=>new Date(b.t).toISOString().slice(0,10))")
                assert actual==sorted(row["day"] for row in acquired["panels"][0]["rows"])
                page.locator("#acquiredReplayPin").click()
                page.locator("#acquiredReplaySeek").evaluate("e=>{e.value=0;e.dispatchEvent(new Event('input'));}")
                expect(page.locator("#acquiredReplayCursor")).to_contain_text(acquired["timeline"][0])
                if len(acquired["timeline"])>1:expect(page.locator("#acquiredReplayPins")).to_contain_text("Later than cursor; hidden")
                with page.expect_download() as ac:page.locator("#acquiredReplayExport").click()
                ar_raw=Path(ac.value.path()).read_bytes();ar_checkpoint=json.loads(ar_raw)
                assert ar_checkpoint["checkpoint_sha256"]==canonical(ar_checkpoint["checkpoint"])[1]
                assert ar_checkpoint["checkpoint"]["cursor_at"]==acquired["timeline"][0]
                page.close();page=new_page()
                page.locator("#acquiredReplayImport").set_input_files(dict(name="acquisition.json",mimeType="application/json",buffer=ar_raw))
                expect(page.locator("#acquiredReplayCursor")).to_contain_text(acquired["timeline"][0])
                print("ACQUIRED LINKED REPLAY MOBILE PASS: exact owner source acquisition clock, observed-date sort, future pins hidden and fresh checkpoint",flush=True)
            assert not errors,errors;browser.close()
    finally:
        server.shutdown();server.server_close()
    print("LINKED REPLAY MOBILE CHROMIUM PASS: actual two-panel shared clock, chart data, comparison pins, independently verified export, fresh-page reopen and tamper refusal",flush=True)


if __name__=="__main__":
    from gb_backend.ai.linked_replay import prepare,reopen
    from lab_artifacts_browser import Fixture
    project,reports=fixtures()
    spec=dict(project_id=PROJECT,project_revision=3,project_sha256=project["evidence_sha256"],lab_id=LAB,group_id=GROUP,
              panels=[dict(panel_id=pid,report_id=rid,report_sha256=reports[rid]["evidence_sha256"]) for pid,rid in ((PANEL_A,REPORT_A),(PANEL_B,REPORT_B))])
    project_read=lambda pid,rev:project if pid==PROJECT and rev==3 else None
    report_read=lambda rid:reports[rid]
    class BrowserFixture(Fixture):
        def api(self,path,body):
            try:
                if path.endswith("/projects"):return dict(items=[dict(project_id=PROJECT,name=project["name"],revision=3)])
                if path.endswith("/projects/read"):return dict(project_id=PROJECT,name=project["name"],revision=3,layout=project["layout"],
                    chart_preferences=dict(mode="independent",crosshair=True,timeframe=True))
                if path.endswith("/projects/revision"):return project_read(body["project_id"],body["revision"])
                if path.endswith("/research/library"):return dict(private=True,items=[dict(report_id=rid,digest=r["evidence_sha256"],exchange=r["report"]["exchange"],symbol=r["report"]["symbol"],timeframe="daily",as_of=r["report"]["as_of"]) for rid,r in reports.items()])
                if path.endswith("/replay/prepare"):return prepare(body,project_read,report_read)
                if path.endswith("/replay/reopen"):return reopen(body["file"],project_read,report_read)
                if path.endswith("/data"):return dict(kind=body["kind"],results=[],live=False,execution_eligible=False)
                if path.endswith("/evidence"):return dict(items=[],live=False,execution_eligible=False)
                return super().api(path,body)
            except (ValueError,Denied,KeyError) as e:return dict(error=str(e))
    exercise_linked_browser(BrowserFixture().api,PROJECT,[REPORT_A,REPORT_B],prepare(spec,project_read,report_read))
