from unittest import TestCase
from gb_backend.ai.advanced_scan import validate, evaluate
from gb_backend.ai.pattern_scan import pattern_distance
from test_advanced_scan import rows


class ReversePatternScanTests(TestCase):
    def test_normalized_shape_not_price_level(self):
        rule=validate(dict(left=dict(pattern=[1,2,4,2],offset=0),op="lte",right=dict(number="0.01")))
        result=evaluate(rows([100,110,130,110]),rule)
        self.assertEqual(result["state"],"match")
        self.assertEqual(result["conditions"][0]["left"],"0E-12")
        self.assertEqual(result["conditions"][0]["left_operand"],rule["left"])
        from gb_backend.ai.research_evidence import canonical
        evidence=result["conditions"][0]["pattern_windows"][0]
        self.assertEqual(evidence["candidate_sha256"],canonical(rows([100,110,130,110]))[1])
        self.assertEqual(evidence["available_observations"],4)
        self.assertFalse(evidence["session_coverage_verified"])
        self.assertEqual(evaluate(rows([130,110,100,110]),rule)["state"],"no_match")
        self.assertEqual(evaluate(rows([100,110,130]),rule)["state"],"unknown")

    def test_offset_uses_earlier_window_not_latest(self):
        source=rows([100,110,130,110,150])
        query=dict(pattern=[1,2,4,2],offset=1)
        self.assertEqual(pattern_distance(source,query),"0.000000000000")
        self.assertNotEqual(pattern_distance(source,dict(query,offset=0)),"0.000000000000")
        source[0]["close"]=None
        self.assertIsNone(pattern_distance(source,query))

    def test_bounds_and_malformed_values(self):
        for points in ([1,2,3], [1]*61, [True,2,3,4], [1,2,float("nan"),4], [1,2,3,"1e13"], [1,2,3,{}]):
            with self.assertRaises(ValueError):
                validate(dict(left=dict(pattern=points,offset=0),op="lte",right=dict(number="0.1")))
        source=rows([100,110,130,110])
        source[2]["day"]=source[1]["day"]
        self.assertIsNone(pattern_distance(source,dict(pattern=[1,2,4,2],offset=0)))

    def test_flat_and_translation_scaling(self):
        self.assertEqual(pattern_distance(rows([90]*4),dict(pattern=[0]*4,offset=0)),"0.000000000000")
        self.assertEqual(pattern_distance(rows([110,120,140,120]),dict(pattern=[-2,-1,1,-1],offset=0)),"0.000000000000")

    def test_draw_and_upload_ui_build_exact_editable_numeric_operand(self):
        import shutil, subprocess
        from gb_backend.web.desk.research import SCAN_JS
        if not shutil.which("node"): self.skipTest("Node required")
        source=SCAN_JS[SCAN_JS.index("function scanPatternEditor("):SCAN_JS.index("function renderScanFilters(")]
        setup=r"""
const assert=require('node:assert/strict');
let scanRevision=0;
function invalidateScan(){scanRevision++;}
function node(tag,text=''){return {tag,textContent:text,children:[],style:{},isConnected:true,
 append(...x){this.children.push(...x)},setAttribute(){},getContext(){return null},
 setPointerCapture(){},getBoundingClientRect(){return {left:0,top:0,width:300,height:120}}};}
const scanLabel=(text,el)=>({text,el});
"""
        checks=r"""
(async()=>{
 const v={pattern:[],offset:0},box=scanPatternEditor(v);
 const input=box.children[1].el,file=box.children[2].el,canvas=box.children[3];
 input.value='1, 2, 4, 2';input.oninput();
 assert.deepEqual(v.pattern,['1','2','4','2']);
 file.files=[{size:9,text:async()=>JSON.stringify([5,4,3,2])}];await file.onchange();
 assert.deepEqual(v.pattern,['5','4','3','2']);
 file.files=[{size:6,text:async()=>'{bad'}];await file.onchange();
 assert.deepEqual(v.pattern,[]);
 const event=(x,y)=>({pointerId:1,clientX:x,clientY:y});
 canvas.onpointerdown(event(10,100));canvas.onpointermove(event(100,20));
 canvas.onpointermove(event(200,30));canvas.onpointerup(event(290,100));
 assert.equal(v.pattern.length,20);assert.ok(Number(v.pattern[8])>Number(v.pattern[0]));
 assert.ok(Number(v.pattern[19])<Number(v.pattern[8]));
 const off=box.children[5].el;off.value='2';off.oninput();assert.equal(v.offset,2);
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        run=subprocess.run(["node","-"],input=setup+source+checks,text=True,capture_output=True)
        self.assertEqual(run.returncode,0,run.stderr)
