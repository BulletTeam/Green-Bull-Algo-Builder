"""Secure Desk WebView export contract; physical Android acceptance remains separate."""
import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESK = (ROOT / "flutter_app/android_src/SecureDeskActivity.kt").read_text()


class AndroidDeskExport(unittest.TestCase):
    def test_download_is_user_mediated_and_does_not_expand_capabilities(self):
        self.assertIn("web.setDownloadListener", DESK)
        self.assertIn('url.startsWith("blob:$origin/")', DESK)
        self.assertIn("allowed(Uri.parse(deskUrl))", DESK)
        self.assertIn("Intent.ACTION_CREATE_DOCUMENT", DESK)
        self.assertIn("Intent.CATEGORY_OPENABLE", DESK)
        self.assertIn("resultCode != RESULT_OK", DESK)
        self.assertIn('uri?.scheme == "content"', DESK)
        self.assertIn('handler.cancel()', DESK)
        for unsupported in ("addJavascriptInterface(", "WRITE_EXTERNAL_STORAGE", "READ_EXTERNAL_STORAGE", "handler.proceed()"):
            self.assertNotIn(unsupported, DESK)

    def test_exact_payload_reader_and_fail_closed_checks(self):
        script = DESK.split('val readScript = """', 1)[1].split('""".trimIndent()', 1)[0]
        script = script.replace('${JSONObject.quote(token)}', '"testExport"')
        script = script.replace('${JSONObject.quote(url)}', 'testURL')
        script = script.replace('${JSONObject.quote(origin)}', '"https://desk.example"')
        script = script.replace('$maxExportBytes', '8388608')
        harness = """
        const assert = require('node:assert/strict');
        let fixture, requests=0;
        global.window={};global.location={origin:'https://desk.example'};
        global.fetch=async url=>{requests++; assert.equal(url,'blob:https://desk.example/abc');
          return {ok:true,blob:async()=>fixture};};
        global.FileReader=class{
          readAsDataURL(blob){this.result='data:'+blob.type+';base64,'+blob.data.toString('base64');this.onload();}
        };
        function start(testURL){""" + script + """}
        async function check(type,data,expected) {
          fixture={type,data,size:data.length}; delete window.testExport; start('blob:https://desk.example/abc');
          await new Promise(r=>setImmediate(r)); assert.equal(window.testExport.state,expected);
          if(expected==='ready') {assert.equal(window.testExport.size,data.length);
            assert.deepEqual(Buffer.from(window.testExport.bytes,'base64'),data);}
        }
        (async()=>{
          await check('application/json',Buffer.from('{"pnl":130}'),'ready');
          await check('text/csv;charset=utf-8',Buffer.from('দাম,130'),'ready');
          await check('image/png',Buffer.from([137,80,78,71,13,10,26,10]),'ready');
          await check('text/plain',Buffer.from('offline evidence'),'ready');
          await check('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',Buffer.from([80,75,3,4,0,127,255]),'ready');
          await check('text/html',Buffer.from('unsafe'),'failed');
          await check('application/json',Buffer.alloc(8388609),'failed');
          await check('application/json',Buffer.alloc(0),'failed');
          const n=requests; delete window.testExport;
          start('blob:https://foreign.example/abc');assert.equal(requests,n);assert.equal(window.testExport,undefined);
          location.origin='https://foreign.example';start('blob:https://desk.example/abc');
          assert.equal(requests,n);assert.equal(window.testExport,undefined);
        })().catch(e=>{console.error(e);process.exitCode=1;});
        """
        subprocess.run(["node", "-e", harness], check=True)

    def test_real_producer_retains_blob_for_download_listener_then_revokes(self):
        producer = (ROOT / "backend/gb_backend/web/desk/client.py").read_text()
        producer = producer[producer.index("function downloadBacktestJson("):
                            producer.index("// The shared evidence table")]
        harness = """
        const assert=require('node:assert/strict');
        let revoke, started, objectUrl;
        global.URL={createObjectURL:b=>{objectUrl=b;return 'blob:https://desk.example/abc';},
          revokeObjectURL:u=>{assert.equal(u,'blob:https://desk.example/abc');objectUrl=null;}};
        const fetchBlob=async()=>{if(!objectUrl)throw Error('revoked');return objectUrl;};
        global.setTimeout=(cb,ms)=>{assert.equal(ms,1000);revoke=cb;};
        global.document={createElement:()=>({click(){started=fetchBlob();},remove(){}}),body:{append(){}}};
        """ + producer + """
        (async()=>{
         downloadBacktestJson({pnl:130,trade_count:1},'fixture.json');
         assert(revoke);revoke();
         assert.deepEqual(JSON.parse(await (await started).text()),{pnl:130,trade_count:1});
         await assert.rejects(fetchBlob(),/revoked/);
        })().catch(e=>{console.error(e);process.exitCode=1;});
        """
        subprocess.run(["node", "-e", harness], check=True)

    def test_generated_desk_csp_allows_only_self_and_local_blobs(self):
        from gb_backend.web.desk.quant_lab_shell import quant_lab_preview_document
        from gb_backend.web.desk.routes import SECURITY_HEADERS
        policies = [quant_lab_preview_document()[1], SECURITY_HEADERS["Content-Security-Policy"]]
        for policy in policies:
            self.assertIn("connect-src 'self' blob:;", policy)
            self.assertIn("default-src 'none';", policy)
            self.assertIn("frame-ancestors 'none'", policy)

    def test_native_callbacks_bound_payload_and_clear_state(self):
        self.assertIn("8 * 1024 * 1024", DESK)
        self.assertIn("offset + 65536", DESK)
        self.assertIn("attempt >= 100", DESK)
        self.assertIn("bytes.size != size", DESK)
        self.assertIn("exportToken != token", DESK)
        self.assertIn("web.url != deskUrl", DESK)
        self.assertIn("delete window[", DESK)
        self.assertIn("pendingExport = null", DESK)
        self.assertIn("the selected document may be empty", DESK)


if __name__ == "__main__":
    unittest.main()
