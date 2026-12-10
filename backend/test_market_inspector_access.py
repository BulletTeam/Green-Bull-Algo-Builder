import shutil
import subprocess
from unittest import TestCase, skipUnless
from gb_backend.web.desk.market_inspector_view import JS

class MarketInspectorAccessTests(TestCase):
    @skipUnless(shutil.which("node"), "JavaScript runtime required")
    def test_export_is_fenced_by_owner_view_epoch_and_attachment(self):
        script = r"""
const assert=require('node:assert/strict');
const vm=require('node:vm');
const admin={hidden:true},downloads=[];
const host={children:[],append(...children){this.children.push(...children)},contains(b){return this.children.includes(b)}};
const elements={admin};
const context={epoch:1,$:id=>elements[id]||(elements[id]={}),node:()=>({isConnected:true}),Blob,scanDownloadBlob:(...a)=>downloads.push(a)};
vm.createContext(context);vm.runInContext(process.argv[1],context);
const receipt={evidence_sha256:'fixture'};
context.marketExport(host,'fixture.json',receipt);
assert.equal(host.children.length,0);
admin.hidden=false;
context.marketExport(host,'fixture.json',receipt);
const button=host.children.at(-1);button.onclick();assert.equal(downloads.length,1);
admin.hidden=true;button.onclick();assert.equal(downloads.length,1);
admin.hidden=false;context.epoch++;button.onclick();assert.equal(downloads.length,1);
context.marketExport(host,'fixture.json',receipt);const fresh=host.children.at(-1);
host.children=[];fresh.onclick();assert.equal(downloads.length,1);
"""
        subprocess.run(["node", "-e", script, JS], check=True, timeout=15)
