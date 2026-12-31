"""Local notebook search and field focus checks; no DB or external calls."""
from shutil import which
from subprocess import run
from unittest import TestCase, skipUnless

from gb_backend.web.desk.lab_notebook_search import JS

HARNESS = r'''
const assert=require('node:assert/strict');
let epoch=1,focused=[];
class Element{
 constructor(tag,text=''){this.tag=tag;this.textContent=text;this.children=[];this.dataset={};this.attrs={};this.parent=null;this.value='';this.root=false;}
 append(...items){for(const item of items){this.children.push(item);item.parent=this;}}
 replaceChildren(...items){for(const item of this.children)item.parent=null;this.children=[];this.append(...items);}
 setAttribute(key,value){this.attrs[key]=value;}
 get isConnected(){return this.root||!!this.parent?.isConnected;}
 focus(){focused.push(this);}
 scrollIntoView(){this.scrolled=true;}
 all(){return [this,...this.children.flatMap(c=>c.all())];}
 querySelectorAll(sel){assert.equal(sel,'[data-notebook-find-key]');return this.all().filter(e=>e.dataset.notebookFindKey!==undefined);}
}
const node=(tag,text)=>new Element(tag,text);
const dockButton=(text,fn)=>{const el=node('button',text);el.onclick=fn;return el;};
const base={title:'Bank notebook',tags:['BANK'],hypothesis:'bank hypothesis',decision:'Bank decision',
 tasks:[{text:'Bank checklist',done:true}],reports:['unsearchable-report-id'],
 blocks:[{kind:'heading',text:'Bank heading'},{kind:'paragraph',text:'bank paragraph'},
         {kind:'table',rows:[['Bank cell','<script>literal & text</script>']]}]};
'''
CASES = r'''
const got=dockNotebookFind('BANK note',base,' bank ');
assert.equal(got.state,'ready');
assert.equal(got.total,9);
assert.deepEqual(got.items.map(x=>x.key),['note','title','tags','hypothesis','decision','task-0','block-0','block-1','block-2-r-0-c-0']);
// Explicit list equality also ensures every authored category is included.
assert.deepEqual(got.items.map(x=>x.label),['Research note','Notebook title','Tag 1','Research hypothesis','Decision journal','Checklist 1 · done','Heading 1','Paragraph 2','Table 3 row 1 column 1']);
assert.equal(dockNotebookFind('',base,'unsearchable-report-id').total,0);
assert.equal(dockNotebookFind('',base,'<script>').items[0].text,'<script>literal & text</script>');
assert.equal(dockNotebookFind('',base,'[.*]').total,0);
assert.equal(dockNotebookFind('',base,' ').state,'empty');
assert.equal(dockNotebookFind('',base,'x'.repeat(81)).state,'query_limit');
assert.equal(dockNotebookFind('Cafe\u0301',base,'CAFÉ').total,1);
assert.equal(dockNotebookFind('😀'.repeat(1000),base,'😀').total,1);
const many={...base,blocks:Array.from({length:8},()=>({kind:'table',rows:Array.from({length:8},()=>Array(4).fill('Z'))}))};
const cap=dockNotebookFind('',many,'Z');
assert.equal(cap.total,256);assert.equal(cap.items.length,50);
const corrupt={...base,blocks:[{kind:'table',rows:[['bank'],['bank','two']]}]};
assert.deepEqual(dockNotebookFind('bank',corrupt,'bank'),{state:'invalid_notebook',total:0,items:[]});

// Actual UI helper with fresh field nodes; results are literal text and focus only.
const host=node('div','');host.root=true;
const p={note:'BANK note'};
const find=dockNotebookSearch(host,p,base);
for(const key of ['note','title','tags','hypothesis','decision','task-0','block-0','block-1','block-2-r-0-c-0','block-2-r-0-c-1']){
 const el=node('input','');el.dataset.notebookFindKey=key;host.append(el);
}
const query=host.all().find(e=>e.attrs['aria-label']==='Search this notebook');
const status=host.all().find(e=>e.attrs.role==='status');
const buttons=()=>host.all().filter(e=>e.tag==='button');
query.value='bank';query.oninput();
assert.equal(status.textContent,'9 matching fields');
const prior=buttons().find(b=>b.textContent==='Go to Table 3 row 1 column 1');
prior.onclick();
assert.equal(focused.at(-1).dataset.notebookFindKey,'block-2-r-0-c-0');
assert.equal(focused.at(-1).scrolled,true);
query.value='<script>';query.oninput();
assert.equal(status.textContent,'1 matching field');
assert.equal(host.all().find(e=>e.tag==='p'&&e.textContent.includes('<script>literal')).textContent,'<script>literal & text</script>');
prior.onclick();assert.equal(focused.length,1);
const jump=buttons().find(b=>b.textContent==='Go to Table 3 row 1 column 2');
jump.onclick();assert.equal(focused.at(-1).dataset.notebookFindKey,'block-2-r-0-c-1');
base.blocks[2].rows[0][1]='edited text';find.refresh();assert.equal(status.textContent,'0 matching fields');
jump.onclick();assert.equal(focused.length,2);
query.value='bank';query.oninput();const stale=buttons()[0];epoch++;stale.onclick();assert.equal(focused.length,2);
console.log('literal notebook search, bounds, editable field focus and stale scope PASS');
'''


class NotebookSearchTests(TestCase):
    def test_normal_notebook_renderer_includes_search_and_field_keys(self):
        from gb_backend.web.desk.lab_artifacts import JS as rendered
        self.assertIn('const find=dockNotebookSearch(host,p,m);',rendered)
        self.assertIn('function dockNotebookFind(',rendered)
        self.assertIn("area.dataset.notebookFindKey='note'",rendered)
        self.assertIn("input.dataset.notebookFindKey='block-'+i+'-r-'+r+'-c-'+c",rendered)

    @skipUnless(which("node"), "Node needed for notebook UI logic")
    def test_literal_local_search_and_scope(self):
        result=run(["node","-e",HARNESS+JS+CASES],capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn("PASS",result.stdout)
