"""Regression of exact Quant route bridge, typed download and account cleanup."""
import re
import shutil
import subprocess
import unittest
from gb_backend.web.desk.quant_lab_shell import quant_lab_preview_document


class QuantNotebookTests(unittest.TestCase):
    def test_four_exact_attachment_operations(self):
        doc,_=quant_lab_preview_document()
        allow=doc.split("const postOperations=new Set([",1)[1].split("]);",1)[0]
        self.assertEqual(set(re.findall(r"'(labs/attachments/[^']+)'",allow)),
                         {'labs/attachments/'+x for x in ('create','list','read','delete')})
        self.assertIn("if(current(gen,k))dockVerifiedNotebookDownload(m,bytes);",doc)
        self.assertNotIn("dockDownload(m.filename,bytes,'application/octet-stream')",doc)
        self.assertIn("await dockAttachmentHash(bytes)!==m.sha256",doc)

    @unittest.skipUnless(shutil.which("node"),"Node required")
    def test_verified_blob_and_session_invalidates_private_url(self):
        doc,_=quant_lab_preview_document()
        producer=doc[doc.index("function dockVerifiedNotebookDownload("):doc.index("function dockEvidenceFill(")]
        start=doc.index("const quantSession=(()=>{")
        session=doc[start:doc.index("})();",doc.index("return {request,account:()=>principal",start))+5]
        fixture=r"""
const assert=require('node:assert/strict');
globalThis.window=globalThis;
let clicked=null,timeout=null;
const node=()=>({click(){clicked=this.href},remove(){}});
const document={body:{append(){}}};
const setTimeout=(f,ms)=>{assert.equal(ms,10000);timeout=f;};
"""
        test=r"""
(async()=>{
 quantSession.enable('alice');
 const bytes=new Uint8Array([97,98,99]);
 const metadata={attachment_id:'fixture-id',filename:'note.txt',content_type:'text/plain',size_bytes:3,sha256:'a'.repeat(64)};
 dockVerifiedNotebookDownload(metadata,bytes);
 const actual=gbVerifiedNotebookExports.get(clicked);
 assert.deepEqual(actual,{...metadata,download_only:true});
 assert(Object.isFrozen(actual));
 const blob=await (await fetch(clicked)).blob();
 assert.equal(blob.type,'text/plain');assert.equal(await blob.text(),'abc');
 const first=clicked;
 quantSession.enable('bob');
 assert(!gbVerifiedNotebookExports.has(first));await assert.rejects(fetch(first));
 dockVerifiedNotebookDownload(metadata,bytes);const second=clicked;
 timeout();assert(!gbVerifiedNotebookExports.has(second));await assert.rejects(fetch(second));
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        run=subprocess.run(["node","-"],input=fixture+producer+session+test,text=True,capture_output=True,timeout=15)
        self.assertEqual(run.returncode,0,run.stderr)


if __name__=="__main__":unittest.main()
