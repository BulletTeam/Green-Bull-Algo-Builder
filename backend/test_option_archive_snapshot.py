from unittest import TestCase
from datetime import date,timedelta
from copy import deepcopy
from gb_backend.ai.option_archive_snapshot import prepare,KIND
from gb_backend.ai.research_evidence import canonical


class OptionArchiveSnapshotTests(TestCase):
    def setUp(self):
        day=date(2025,1,1);base=(day-date(1970,1,1)).days*1440+555
        self.base=base
        def sample(rows,option=False):
            value=dict(rows=rows,expected_minutes=4,missing_minutes=4-len(rows),calendar=dict(status="unknown"),excluded_outside_reviewed_grid=[])
            if option:value["source_evidence"]={str(x[0]):dict(batch_digest="a"*64,observed_at=None,revision_epoch=0) for x in rows}
            return value
        def contract(side,sid):
            return dict(symbol=sid,series_id=sid,label="Fixture "+side,expiry="2025-01-02",strike="100",option_type=side,
                exchange="NSE",metadata_digest="b"*64,identity_certified=False,lot_size=65,tick_size=None)
        def option(m,c,oi,volume=None):return (base+m,c,c,c,c,volume,oi)
        self.bundle=dict(underlying="NIFTY",day=day.isoformat(),expiry="2025-01-02",
            archive_session=True,source="central_upstox_option_archive",contract_source="upstox_option",spot_source="legacy_gb_spot",
            source_acquisition_available=False,calendar_verified=False,read_at="2026-01-01T00:00:00Z",batch_digests=["a"*64],
            spot=sample([(base+1,"100","100","100","100",None),(base+3,"101","101","101","101",100)]),
            items=[dict(contract=contract("CE","1"*64),sample=sample([option(0,"10",None),option(1,"11",20,9007199254740993),option(2,"12",25)],True)),
                   dict(contract=contract("PE","2"*64),sample=sample([option(0,"7",40),option(2,"8",50),option(3,"9",60)],True))])

    def test_shared_exact_clock_pairs_and_provenance(self):
        r=prepare(self.bundle)
        self.assertEqual(r["snapshot_kind"],KIND)
        self.assertEqual(len(r["timeline"]),4)
        self.assertEqual(r["series"][0]["points"][0]["spot_close"],None)
        self.assertEqual(r["series"][0]["points"][1]["volume"],"9007199254740993")
        self.assertIsNone(r["series"][0]["points"][1]["oi_delta"])
        self.assertEqual(r["series"][0]["points"][2]["oi_delta"],"5")
        self.assertIsNone(r["series"][1]["points"][1]["oi_delta"])  # gap
        self.assertEqual([p["observed_straddle"] for p in r["pairs"][0]["points"]],["17","20"])
        self.assertEqual(r["series"][0]["points"][0]["source_batch_sha256"],"a"*64)
        self.assertFalse(r["point_in_time_verified"])
        self.assertEqual(r["source_snapshot_sha256"],canonical(dict(scope=r["source_scope"],spot=r["bars"],series=r["series"],pairs=r["pairs"]))[1])
        changed=deepcopy(self.bundle);changed["read_at"]="2026-02-01T00:00:00Z"
        self.assertEqual(prepare(changed),r)
        changed["items"][0]["sample"]["rows"][0]=(self.base,"13","13","13","13",None,None)
        self.assertNotEqual(canonical(prepare(changed))[1],canonical(r)[1])

    def test_wrong_source_unknown_or_duplicate_contract_reject(self):
        for change in (dict(source="groww"),dict(source_acquisition_available=True),dict(items=[])):
            with self.assertRaises(ValueError):prepare(dict(self.bundle,**change))
        bad=deepcopy(self.bundle);bad["items"][0]["sample"]["source_evidence"][str(self.base)]["batch_digest"]="f"*64
        with self.assertRaises(ValueError):prepare(bad)
        bad=deepcopy(self.bundle);bad["items"][1]["contract"]["series_id"]="1"*64
        with self.assertRaises(ValueError):prepare(bad)

    def test_exact_ui_hash_and_common_prefix_no_future_rows(self):
        import json,shutil,subprocess
        from gb_backend.web.desk.option_archive_replay import JS,CAPTURE_JS
        from gb_backend.web.desk.lab_tools import JS as tools_js
        if not shutil.which("node"):self.skipTest("Node required")
        canonical_js=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        # Execute actual module functions with a minimal DOM and chart sink.
        declarations=JS[:JS.index("$('optionReplayPrev').onclick")]
        digest=CAPTURE_JS[:CAPTURE_JS.index("function dockOptionArchiveCapture")]
        fixture=prepare(self.bundle)
        setup=r"""
const assert=require('node:assert/strict'),nodes=new Map();
const node=(tag,text='')=>({tag,text,children:[],replaceChildren(){this.children=[]},append(...x){this.children.push(...x)},setAttribute(){}});
const $=id=>{if(!nodes.has(id))nodes.set(id,node(id));return nodes.get(id);};
const dockNumericChart=(host,rows,series,label)=>host.append({label,rows});
const labTable=(host,h,rows)=>host.append({h,rows});const dockButton=()=>node('button');
"""
        checks=r"""
(async()=>{
 await optionReplayValidate(report);
 const bad=structuredClone(report);bad.series[0].points[0].source_batch_sha256='f'.repeat(64);
 await assert.rejects(()=>optionReplayValidate(bad),/digest mismatch/);
 optionReplayState={report,cursor:0,pins:[report.timeline.at(-1)],active:()=>true};
 optionReplayRender();
 const premium=()=>$('optionReplayViews').children.filter(x=>x.label==='Exact contract premium prefix');
 assert.deepEqual(premium().map(x=>x.rows.length),[1,1]);
 assert.match(JSON.stringify($('optionReplayPins').children),/Later than cursor; hidden/);
 optionReplayState.cursor=report.timeline.length-1;optionReplayRender();
 assert.deepEqual(premium().map(x=>x.rows.length),[3,3]);
 assert.doesNotMatch(JSON.stringify($('optionReplayPins').children),/Later than cursor; hidden/);
 optionReplayState.cursor=0;optionReplayRender();
 assert.deepEqual(premium().map(x=>x.rows.length),[1,1]);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        run=subprocess.run(["node","-"],input="const report="+json.dumps(fixture)+";"+setup+canonical_js+digest+declarations+checks,text=True,capture_output=True)
        self.assertEqual(run.returncode,0,run.stderr)

    def test_typical_full_one_two_and_bounded_four_contract_sessions(self):
        from gb_backend.ai.option_archive_snapshot import MAX_BYTES
        bundle=deepcopy(self.bundle);base=self.base
        bundle["spot"].update(rows=[(base+i,"26000.00000000","26000.00000000","26000.00000000","26000.00000000",100000) for i in range(375)],expected_minutes=375,missing_minutes=0)
        items=deepcopy(bundle["items"])
        for item in items:
            item["sample"].update(rows=[(base+i,"100.00000000","101.00000000","99.00000000","100.00000000",12345678,12345678) for i in range(375)],
                expected_minutes=375,missing_minutes=0,source_evidence={str(base+i):dict(batch_digest="a"*64,observed_at=None,revision_epoch=0) for i in range(375)})
        for j in range(2):
            extra=deepcopy(items[j]);sid=str(j+3)*64
            extra["contract"].update(symbol=sid,series_id=sid,strike="101");items.append(extra)
        for n in (1,2,4):
            report=prepare(dict(bundle,items=items[:n]))
            self.assertLessEqual(len(canonical(report)[0].encode("utf-8")),MAX_BYTES)
            scope=report["source_scope"]
            self.assertEqual(scope["archive_union_observations"],375)
            self.assertEqual(scope["contract_ids"],[i["contract"]["series_id"] for i in items[:n]])
            self.assertEqual(len(report["series"]),n)
            self.assertEqual(scope["first_retained_close_ms"],report["timeline"][0])
            self.assertEqual(scope["last_retained_close_ms"],report["timeline"][-1])
            self.assertEqual(report["timeline"],[p["close_ms"] for p in report["bars"]])
            self.assertTrue(all([p["close_ms"] for p in s["points"]]==report["timeline"] for s in report["series"]))
            if n<4:
                self.assertEqual(len(report["timeline"]),375)
                self.assertEqual(scope["retention_reason"],"all_observed_minutes")
            else:
                self.assertTrue(0<len(report["timeline"])<375)
                self.assertEqual(scope["retention_reason"],"library_byte_bound")
