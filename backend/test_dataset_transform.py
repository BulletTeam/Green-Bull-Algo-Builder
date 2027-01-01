from unittest import TestCase
from uuid import uuid4
from copy import deepcopy
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.dataset_transform import transform


class DatasetTransformTests(TestCase):
    def setUp(self):
        self.raw=[
            dict(day=day,close=str(close),open=str(close),high=str(close),low=str(close),
                 volume=volume,fetched_at="2025-03-01T00:00:00Z")
            for day,close,volume in [("2025-01-01",100,"20"),("2025-01-02",120,None),("2025-02-01",110,"9007199254740993"),("2025-02-02",130,"2")]]
        report=dict(exchange="NSE",symbol="ABC",source="stored_yahoo_daily",timeframe="daily",bars=self.raw,as_of=self.raw[-1]["day"],live=False,execution_eligible=False)
        self.receipt=dict(report_id=str(uuid4()),evidence_sha256=canonical(report)[1],report=report,private=True)
        self.spec=dict(report_id=self.receipt["report_id"],report_sha256=self.receipt["evidence_sha256"],exchange="NSE",symbol="ABC",
            start="2025-01-01",end="2025-02-02",min_close="105",max_close="125",volume_state="all",group_by="month",metrics=["close_mean","known_volume_sum","change_mean_pct"])

    def test_month_pivot_uses_unfiltered_previous_observation_and_exact_lineage(self):
        result=transform(self.receipt,self.spec)
        self.assertEqual(result["source_observations"],4)
        self.assertEqual(result["selected_observations"],2)
        self.assertEqual(result["excluded_observations"],2)
        self.assertEqual(result["rows"][0]["preceding_day"],"2025-01-01")
        self.assertEqual(result["rows"][0]["change_from_previous_observed_pct"],"20.00000000")
        self.assertEqual(result["rows"][1]["change_from_previous_observed_pct"],"-8.33333333")
        self.assertEqual(result["rows"][0]["source_row_sha256"],canonical(self.raw[1])[1])
        self.assertEqual(result["rows"][0]["preceding_row_sha256"],canonical(self.raw[0])[1])
        self.assertEqual(result["pivot"][0]["values"]["known_volume_sum"],None)
        self.assertEqual(result["pivot"][0]["unknown_volume_count"],1)
        self.assertEqual(result["pivot"][1]["values"]["known_volume_sum"],"9007199254740993")
        self.assertEqual(result["pivot"][1]["input_rows_sha256"],canonical(result["rows"][1:])[1])
        self.assertEqual(result["evidence_sha256"],canonical({k:v for k,v in result.items() if k!="evidence_sha256"})[1])
        self.assertEqual(result,transform(self.receipt,self.spec))

    def test_unknown_filter_and_empty(self):
        result=transform(self.receipt,dict(self.spec,volume_state="unknown",group_by="all"))
        self.assertEqual(result["selected_observations"],1)
        self.assertEqual(result["pivot"][0]["known_volume_count"],0)
        result=transform(self.receipt,dict(self.spec,min_close="120",max_close="125",volume_state="known"))
        self.assertEqual(result["rows"],[]);self.assertEqual(result["pivot"],[])

    def test_mismatch_and_invalid_specs(self):
        for change in (dict(report_sha256="0"*64),dict(symbol="OTHER"),dict(start="2025-03-01"),
                dict(min_close="200"),dict(min_close="NaN"),dict(volume_state="zero"),dict(group_by="day"),
                dict(metrics=["close_mean","close_mean"]),dict(metrics=["sum_close"])):
            with self.subTest(change=change),self.assertRaises(ValueError):
                transform(self.receipt,dict(self.spec,**change))
        with self.assertRaises(ValueError):transform(dict(self.receipt,private=False),self.spec)
        bad=deepcopy(self.receipt);bad["report"]["bars"][0]["close"]="999"
        with self.assertRaises(ValueError):transform(bad,self.spec)

    def test_workbench_uses_exact_snapshot_then_transform_and_export(self):
        from gb_backend.web.desk.lab_dataset_transform import JS
        from gb_backend.web.desk.lab_tools import JS as tools_js
        from gb_backend.web.desk.lab_market_workbench import JS as chart_js
        import json, shutil, subprocess
        if not shutil.which("node"):self.skipTest("Node required")
        canonical_js=tools_js[tools_js.index("function replayCanonicalJSON("):tools_js.index("async function replayCheckpoint(")]
        spec=dict(self.spec,metrics=["close_mean","close_min","close_max","known_volume_sum","change_mean_pct"])
        numeric_chart=chart_js[chart_js.index("function dockChartNumeric("):chart_js.index("function dockEquation(")]
        complete=dict(spec,min_close=None,max_close=None)
        fixture=dict(result=transform(self.receipt,spec),receipt=self.receipt,spec=spec,
                     full_result=transform(self.receipt,complete),full_spec=complete)
        setup=r"""
const assert=require('node:assert/strict');
let epoch=1,picks,controls={},calls=[],download=null;
const node=(tag,text='')=>({tag,textContent:text,children:[],isConnected:true,attrs:{},style:{},classList:{add(){}},
 append(...x){this.children.push(...x)},prepend(...x){this.children.unshift(...x)},replaceChildren(...x){this.children=x},
 setAttribute(k,v){this.attrs[k]=String(v)},checkValidity(){return true}});
const document={createElementNS:(ns,tag)=>node(tag)};
const descendants=(element)=>[element,...(element.children||[]).flatMap(descendants)];
const dockField=(name,type,v)=>{const el=node('input');el.value=v;controls[name]=el;return [node('label',name),el];};
const dockChoice=(name,entries,v)=>dockField(name,'select',v);
const dockButton=(name,fn)=>({...node('button',name),fn});
const dockReportPicker=(host,cb)=>{const select={value:fixture.receipt.report_id};picks={select,choose:()=>cb(select.value)};return picks;};
const labTable=(host,h,rows)=>host.append({rows});
const dockDownload=(name,data)=>download=JSON.parse(data);
const api=async(path,body)=>{calls.push([path,body]);return path.endsWith('/read')?fixture.receipt:body.min_close===null&&body.max_close===null?fixture.full_result:fixture.result;};
"""
        checks=r"""
(async()=>{
 const host=node('div');
 dockDatasetTransform(host,{members:[{exchange:'NSE',symbol:'ABC'}]});
 controls['Transform first observation'].value=fixture.spec.start;
 controls['Transform last observation'].value=fixture.spec.end;
 controls['Minimum close (optional)'].value=fixture.spec.min_close;
 controls['Maximum close (optional)'].value=fixture.spec.max_close;
 await picks.choose();
 assert.equal(calls[0][0],'/api/workspace/research/read');
 assert.equal(calls[1][0],'/api/workspace/labs/dataset/transform');
 assert.deepEqual(calls[1][1],fixture.spec);
 const box=host.children[0],out=box.children.at(-1);
 assert.equal(out.children[1].rows.length,2);
 // The same actual SVG renderer must not draw a continuous line between
 // selected January 2 and February 1 observations as if they were adjacent.
 const svg=out.children.find(x=>x.tag==='svg');assert(svg);
 assert.equal(svg.attrs['aria-label'],'Filtered exact stored closes');
 assert.equal(svg.children.filter(x=>x.tag==='polyline').length,0,'missing dates must break the line');
 const markers=svg.children.filter(x=>x.tag==='circle');assert.equal(markers.length,2);
 assert.deepEqual(markers.map(x=>x.attrs.cx),['42','310']);
 const exportButtons=out.children.filter(x=>x.tag==='button'&&x.textContent==='Export exact filter/pivot receipt');
 assert.equal(exportButtons.length,1);assert.equal(typeof exportButtons[0].fn,'function');
 exportButtons[0].fn();assert.deepEqual(download,fixture.result);assert.equal(calls.length,2);
 // Edited inputs remove old receipt and export control immediately.
 controls['Minimum close (optional)'].value='';controls['Maximum close (optional)'].value='';
 controls['Minimum close (optional)'].oninput();assert.equal(out.children.length,0);
 await picks.choose();
 assert.deepEqual(calls.at(-1)[1],fixture.full_spec);
 const complete=out.children.find(x=>x.tag==='svg');assert(complete);
 const paths=complete.children.filter(x=>x.tag==='polyline');
 assert.equal(paths.length,2,'two consecutive date pairs, no bridge over missing days');
 assert(paths.every(p=>p.attrs.points.split(' ').length===2));
 assert(Number(paths[0].attrs.points.split(' ')[1].split(',')[0])<Number(paths[1].attrs.points.split(' ')[0].split(',')[0]));
 out.children.find(x=>x.tag==='button'&&x.textContent==='Export exact filter/pivot receipt').fn();
 assert.deepEqual(download,fixture.full_result);
 assert(fixture.full_result.rows.every(row=>!Object.hasOwn(row,'minute')));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        script="const fixture="+json.dumps(fixture)+";"+setup+canonical_js+numeric_chart+JS+checks
        r=subprocess.run(["node","-"],input=script,text=True,capture_output=True)
        self.assertEqual(r.returncode,0,r.stderr)
