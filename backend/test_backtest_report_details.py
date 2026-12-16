"""Exercise typed report rendering from an engine receipt, with no broker or network."""
from pathlib import Path
import ast
import shutil
import subprocess
import unittest


class BacktestReportDetailTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node is needed for browser JS test")
    def test_panel_charts_use_only_observed_series_and_missing_not_zero(self):
        p = Path(__file__).parent/"gb_backend/web/desk/backtest_details.py"
        tree = ast.parse(p.read_text())
        src = next(ast.literal_eval(x.value) for x in tree.body if isinstance(x, ast.Assign)
                   and x.targets[0].id == "BACKTEST_DETAIL_JS")
        script = r"""
const assert=require('node:assert/strict');
class Element {
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.dataset={};this.attrs={};}
 append(...v){this.children.push(...v);}
 setAttribute(k,v){this.attrs[k]=String(v);}
}
const node=(tag,text='')=>new Element(tag,text);
const document={createElementNS:(_,tag)=>node(tag)};
const labTable=(target,headers,rows)=>{const table=node('table');table.headers=headers;table.rows=rows;target.append(table);};
const walk=(x)=>[x,...x.children.flatMap(walk)];
const tables=(x)=>walk(x).filter(z=>z.tag==='table');
const back=node('main');
appendBacktestDetails(back,{
 stats:{all:{n:3,win:66.67,net:-150,gross:75,costs:225,dd:-250,pf:0.5,profit_factor_state:'finite',avg_r:null},
        train:{n:2,net:50},test:{n:1,net:-200}},
 meta:{split_date:'2026-01-12'},equity:[100,50,-150],
 an:{dd:[0,-50,-250],dd_info:{peak_at_initial_capital:true,state:'unrecovered'},
  days:{n:2},by_case:[{k:'Case A',n:3,net:-150}],exc:{nw:0,nl:1,mae_w:[0,0,0,0],mae_l:[4,5,6,7]},
  adv:{sync:{dates:['2026-01-01','2026-01-05','2026-01-12'],eq:[100,50,-150],spot:[10,null,30]},
   heat_month:[{y:'2025',m:1,net:77},{y:'2026',m:2,net:0}],
   scatter:[[2,3,1],[5,7,0]],deployment_coverage:{observed:0,total:3}}},
 monthly:[{k:'2026-01',n:3,net:-150}],yearly:[{k:'2026',n:3,net:-150}]});
const result=back.children[0],buttons=result.children[0].children;
assert.equal(walk(back).filter(e=>e.tag==='svg').length,5);
assert.equal(result.children[1].hidden,false);
assert.equal(result.children[2].hidden,true);
buttons[2].onclick();
assert.equal(buttons[2].attrs['aria-pressed'],'true');
assert.equal(result.children[1].hidden,true);
assert(tables(result.children[3]).some(t=>t.rows?.[0]?.[0]==='Case A'));
const perf=tables(result.children[2]).find(t=>t.headers?.[0]==='হিসাব');
assert(perf.rows.some(r=>r[0]==='Gross P&L'&&r[1]==='₹75'));
assert(perf.rows.some(r=>r[0]==='গড় R'&&r[1]==='—'));
const sync=walk(result.children[1]).find(e=>e.attrs['aria-label']==='দৈনিক ইকুইটি ও স্পট বেঞ্চমার্ক');
assert.equal(sync.children.filter(e=>e.tag==='circle').length,2,'missing benchmark minute is not interpolated');
const heat=tables(result.children[5]).find(t=>t.children.length);
assert(walk(heat).some(e=>e.tag==='td'&&e.textContent==='—'));
assert(walk(heat).some(e=>e.tag==='td'&&e.textContent==='₹0'));
const empty=node('main');appendBacktestDetails(empty,{stats:{all:{n:0}},an:{}});
assert.equal(walk(empty).filter(e=>e.tag==='svg').length,0);
"""
        run=subprocess.run(["node"],input=src+script,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)

    def test_renderer_scoped_to_saved_report_not_quick_builder(self):
        root=Path(__file__).parent/"gb_backend/web/desk"
        text=(root/"client.py").read_text()
        self.assertIn("if(output.closest?.('#t-res'))appendBacktestDetails(output,r.result);",text)
        self.assertIn("tradeFilter.onchange=",text)


if __name__ == "__main__":
    unittest.main()
