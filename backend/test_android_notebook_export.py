"""Actual extracted WebView blob reader and fixed native entry source contract."""
from pathlib import Path
import subprocess
import unittest
ROOT = Path(__file__).resolve().parents[1]
DESK = (ROOT / "flutter_app/android_src/SecureDeskActivity.kt").read_text()


class NativeNotebookExport(unittest.TestCase):
    def test_fixed_managed_route_and_no_local_route_change(self):
        self.assertIn('origin(this) + if (isVps(this)) "/quant-lab" else "/"', DESK)
        self.assertEqual(DESK.count("web.loadUrl(home)"), 2)
        self.assertIn("handler.cancel()", DESK)

    def test_native_receipt_and_hash_required_before_saver(self):
        for token in ('meta.optString("attachment_id")', 'meta.optBoolean("download_only")',
                      'meta.optString("content_type") != mime', 'meta.optInt("size_bytes") != size',
                      'size !in 1..262144', 'extensionMime[filename.substringAfterLast',
                      'actualHash != attachment.sha256', 'attachment?.filename', 'hasAttachment && attachment == null'):
            self.assertIn(token, DESK)
        self.assertIn("window.gbVerifiedNotebookExports?.get(url) !== attachment", DESK)
        self.assertEqual(DESK.count("window.gbVerifiedNotebookExports?.get(x.attachmentUrl)!==x.attachment"), 2)
        self.assertNotIn('"application/octet-stream"', DESK)

    def test_exact_reader_rejects_opaque_binary_and_unverified_pdf_jpeg(self):
        script = DESK.split('val readScript = """', 1)[1].split('""".trimIndent()', 1)[0]
        script = script.replace('${JSONObject.quote(token)}', '"x"').replace('${JSONObject.quote(url)}', '"blob:https://desk.example/a"')
        script = script.replace('${JSONObject.quote(origin)}', '"https://desk.example"').replace('$maxExportBytes', '8388608')
        harness = """
const assert=require('node:assert/strict');const url='blob:https://desk.example/a';
global.window={};global.location={origin:'https://desk.example'};let fixture;
global.fetch=async()=>({ok:true,blob:async()=>fixture});
let revokeDuringRead=false;global.FileReader=class{readAsDataURL(blob){if(revokeDuringRead)window.gbVerifiedNotebookExports.clear();this.result='data:'+blob.type+';base64,'+blob.data.toString('base64');this.onload();}};
function start(){""" + script + """}
async function check(mime,metadata,size,expected){
  fixture={type:mime,size,data:Buffer.alloc(size)};window.gbVerifiedNotebookExports=new Map();
  if(metadata)window.gbVerifiedNotebookExports.set(url,metadata);
  start();await new Promise(r=>setImmediate(r));assert.equal(window.x.state,expected);
  if(expected==='ready'&&metadata)assert.deepEqual(window.x.attachment,metadata);
}
(async()=>{
  const meta={attachment_id:'00000000-0000-0000-0000-000000000001',filename:'note.pdf',
    content_type:'application/pdf',size_bytes:8,sha256:'a'.repeat(64),download_only:true};
  await check('application/octet-stream',null,8,'failed');
  await check('application/pdf',null,8,'failed');
  await check('image/jpeg',null,8,'failed');
  await check('application/pdf',meta,8,'ready');
  revokeDuringRead=true;await check('application/pdf',meta,8,'failed');revokeDuringRead=false;
  await check('application/pdf',{...meta,size_bytes:9},8,'failed');
  await check('application/pdf',{...meta,download_only:false},8,'failed');
  await check('application/pdf',{...meta,size_bytes:262145},262145,'failed');
  await check('application/octet-stream',{...meta,content_type:'application/octet-stream'},8,'failed');
  await check('application/json',null,8,'ready');
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node", "-e", harness], check=True)
