"""Authenticated disposable Quant Notebook attachment lifecycle witness."""
import hashlib
from pathlib import Path
from playwright.sync_api import expect
from pg_workspace_browser import _open_quant_page

BASE='/api/workspace/labs/attachments'


def exercise_notebook_attachments(browser,origin,password,username='alice',foreign='bob'):
    assert origin.startswith('https://127.0.0.1:')
    for width in (390,1280):
        ctx=browser.new_context(ignore_https_errors=True,viewport={'width':width,'height':844},
                                is_mobile=width==390,has_touch=width==390,accept_downloads=True)
        external=[]
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') else (external.append(r.request.url),r.abort()))
        page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        try:
            page.goto(origin+'/quant-lab')
            page.locator('#login').get_by_label('Username').fill(username)
            page.locator('#login').get_by_label('Password').fill(password)
            page.locator('#login').get_by_role('button',name='Sign in',exact=True).click()
            expect(page.locator('#auth')).to_be_hidden(timeout=30000)
            _open_quant_page(page,'Labs')
            page.locator('#dockLoad').click()
            expect(page.locator('#dockLoad')).to_be_enabled()
            for _ in range(page.locator('#dockTabs button').count()):
                page.once('dialog',lambda d:d.accept())
                page.get_by_role('button',name='Close Lab',exact=True).click()
            page.locator('#dockKind').select_option('stock')
            page.locator('#dockNew').click()
            page.locator('#dockTools').get_by_role('button',name='Research Notepad',exact=True).click()
            page.locator('#dockSave').click()
            expect(page.locator('#dockStatus')).to_contain_text('Saved revision')
            region=page.locator('[data-notebook-attachments]')
            field=region.get_by_label('Notebook attachment file')
            upload=region.get_by_role('button',name='Upload selected attachment',exact=True)
            field.set_input_files({'name':'too-big.txt','mimeType':'text/plain','buffer':b'x'*262145})
            upload.click()
            expect(region).to_contain_text('Unsupported file or size')
            raw=b'exact notebook fixture\n';digest=hashlib.sha256(raw).hexdigest()
            field.set_input_files({'name':'exact-note.txt','mimeType':'text/plain','buffer':raw})
            with page.expect_response(lambda r:r.url==origin+BASE+'/create') as reply:upload.click()
            assert reply.value.ok,reply.value.text()
            created=reply.value.json();uid=reply.value.request.header_value('x-gb-principal')
            assert uid and created['sha256']==digest and created['size_bytes']==len(raw)
            button=region.get_by_role('button',name='Download exact-note.txt',exact=True)
            expect(button).to_be_visible()
            # Capture the exact URL and metadata at the actual download click.
            page.evaluate("""()=>document.addEventListener('click',e=>{if(e.target instanceof HTMLAnchorElement&&e.target.download==='exact-note.txt'){window.notebookWitness={url:e.target.href,meta:window.gbVerifiedNotebookExports?.get(e.target.href)}}},true)""")
            with page.expect_download() as download:button.click()
            assert Path(download.value.path()).read_bytes()==raw
            evidence=page.evaluate('window.notebookWitness')
            assert evidence['meta']==dict(attachment_id=created['attachment_id'],filename='exact-note.txt',
                content_type='text/plain',size_bytes=len(raw),sha256=digest,download_only=True)
            assert page.evaluate('async url=>(await (await fetch(url)).blob()).type',evidence['url'])=='text/plain'
            scope={k:created[k] for k in ('project_id','lab_id','panel_id')}
            other=browser.new_context(ignore_https_errors=True)
            try:
                headers={'Origin':origin}
                assert other.request.post(origin+'/api/auth/login',headers=headers,data={'username':foreign,'password':password}).ok
                for path,body in [('read',{'attachment_id':created['attachment_id']}),('delete',{'attachment_id':created['attachment_id'],'sha256':digest})]:
                    result=other.request.post(origin+BASE+'/'+path,headers=headers,data=body)
                    assert result.status==404,(path,result.status,result.text())
                stale=other.request.post(origin+BASE+'/read',headers={**headers,'X-GB-Principal':uid},data={'attachment_id':created['attachment_id']})
                assert stale.status==409,stale.text()
            finally:other.close()
            malformed=ctx.request.post(origin+BASE+'/create',headers={'Origin':origin,'X-GB-Principal':uid},
              data={**scope,'revision':created['layout_revision'],'attachment_id':created['attachment_id'],'filename':'../unsafe.txt','content_type':'text/plain','data':'$$'})
            assert malformed.status==400,malformed.text()
            page.once('dialog',lambda d:d.accept());page.locator('#dockLoad').click()
            expect(page.locator('#dockStatus')).to_contain_text('Restored revision')
            region.get_by_role('button',name='Refresh attachments',exact=True).click()
            expect(button).to_be_visible()
            page.once('dialog',lambda d:d.accept())
            region.get_by_role('button',name='Delete exact-note.txt',exact=True).click()
            expect(region).to_contain_text('Attachment deleted')
            expect(button).to_have_count(0)
            region.get_by_role('button',name='Refresh attachments',exact=True).click()
            expect(region).to_contain_text('0 private attachment(s)')
            assert not errors and not external,(errors,external)
            print('QUANT NOTEBOOK ATTACHMENT PASS',width,'exact owner scope, typed verified blob, bytes/hash, restore, delete, foreign/stale/malformed/size denial',flush=True)
        finally:ctx.close()
