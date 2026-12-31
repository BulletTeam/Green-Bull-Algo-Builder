"""Authenticated actual HTTPS/PG Library multi-expiry acceptance."""
import json
import re
from pathlib import Path
from playwright.sync_api import expect
from gb_backend.ai.research_evidence import canonical


def exercise_option_term_browser(page,origin):
    host=page.locator('#labLibrary section').filter(has=page.get_by_text('Retained multi-expiry option term comparison',exact=True))
    expect(host).to_be_visible()
    for expiry in ('2026-11-26','2026-11-27'):
        host.get_by_role('checkbox',name=re.compile('BANKNIFTY · session 2026-11-26 · expiry '+expiry)).check()
    host.get_by_label('Term comparison strike',exact=True).fill('24000')
    host.get_by_label('Term comparison assumed rate %',exact=True).fill('5')
    host.get_by_label('Use nominal 15:30 IST expiry cutoff (not reviewed exchange time)',exact=True).check()
    with page.expect_response(lambda r:r.url.endswith('/api/workspace/labs/options/history/term')) as response:
        host.get_by_role('button',name='Compare exact retained expiries',exact=True).click()
    assert response.value.ok,response.value.text()
    result=response.value.json();refs=response.value.request.post_data_json['reports']
    assert {r['report_id']:r['evidence_sha256'] for r in refs}=={r['report_id']:r['report_sha256'] for r in result['rows']}
    expect(host).to_contain_text('2 shared matched minutes')
    expect(host).to_contain_text(result['evidence_sha256'])
    with page.expect_download() as download:host.get_by_role('button',name='Export exact term comparison',exact=True).click()
    exported=json.loads(Path(download.value.path()).read_bytes())
    assert exported==result and result['evidence_sha256']==canonical({k:v for k,v in result.items() if k!='evidence_sha256'})[1]
    host.get_by_label('Term comparison strike',exact=True).fill('24001')
    expect(host.get_by_role('button',name='Export exact term comparison',exact=True)).to_be_disabled()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    print('RETAINED MULTI-EXPIRY TERM BROWSER PASS: private Library exact report IDs/hash, common minute, model scope, export and edit invalidation',flush=True)
