"""Witness the exact input export through the shared mobile/Desk Screener."""
from hashlib import sha256
from pathlib import Path

from playwright.sync_api import expect
from gb_backend.ai.scan_reproduction import reproduce


def exercise_scan_reproduction_browser(page, origin, expected_page):
    button=page.locator("#scanReproduction")
    expect(button).to_be_enabled()
    with page.expect_response(lambda r:r.url==origin+"/api/workspace/scans/reproduction") as exported:
        with page.expect_download() as download:
            button.click()
    response=exported.value
    assert response.ok,response.text()
    data=response.json()
    raw=Path(download.value.path()).read_bytes()
    assert sha256(raw).hexdigest()==data["file_sha256"]
    assert len(raw)==data["byte_count"] and raw.decode("utf-8")==data["export_json"]
    result=reproduce(raw.decode("utf-8"))
    assert result["evaluated_page"]==expected_page
    assert result["evidence_sha256"]==data["evidence_sha256"]
    assert result["catalog_membership_verified"] is False and result["execution_eligible"] is False
    expect(page.locator("#scanReproductionStatus")).to_contain_text(data["file_sha256"])
    print("ADVANCED SCAN EXACT REPRODUCTION BROWSER PASS: retained input hash, file digest, independent canonical page",flush=True)
    return result
