from unittest import TestCase

from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.scan_receipts import observation_digest, seal_page


class ScanReceiptTests(TestCase):
    def test_digest_binds_observations_in_order_and_revision(self):
        first = dict(day="2025-10-01", close="10", fetched_at="2025-10-01T18:00:00+05:30")
        second = dict(day="2025-10-02", close="11", fetched_at="2025-10-02T18:00:00+05:30")
        self.assertEqual(observation_digest([first, second]), canonical([first, second])[1])
        self.assertNotEqual(observation_digest([first, second]), observation_digest([second, first]))
        self.assertNotEqual(observation_digest([first]), observation_digest([dict(first, close="12")]))

    def test_reseal_does_not_hash_stale_digest(self):
        page = dict(items=[dict(symbol="ABC", state="match")], scanned=1)
        sealed = seal_page(page)
        self.assertNotIn("evidence_sha256", page)
        self.assertEqual(sealed, seal_page(sealed))
        changed = seal_page(dict(sealed, scanned=2))
        self.assertNotEqual(changed["evidence_sha256"], sealed["evidence_sha256"])
        self.assertEqual(changed["evidence_sha256"], canonical(dict(page, scanned=2))[1])

    def test_sealed_page_is_independent_of_nested_caller_values(self):
        page={'items':[{'state':'match','conditions':[{'matched':True}]}],
              'coverage':{'unknown':0}}
        first=seal_page(page)
        digest=first['evidence_sha256']
        page['items'][0]['conditions'][0]['matched']=False
        page['coverage']['unknown']=1
        self.assertIs(first['items'][0]['conditions'][0]['matched'],True)
        self.assertEqual(first['coverage']['unknown'],0)
        self.assertEqual(seal_page(first)['evidence_sha256'],digest)
        self.assertNotEqual(seal_page(page)['evidence_sha256'],digest)

    def test_input_hash_requires_ordered_rows_not_a_mapping(self):
        with self.assertRaises(ValueError):
            observation_digest({'day':'2026-01-02'})
        with self.assertRaises(ValueError):
            seal_page([])

    def test_historical_replay_receipt_preserves_sealed_pages_after_working_refresh(self):
        criteria = {"condition": {"field": "close", "limit": "100"}}
        page = seal_page({"cutoff": "2025-10-01", "items": [
            {"instrument_id": "fixture", "state": "unknown", "observation_sha256": None}]})
        replay = seal_page({"criteria": criteria, "pages": [page], "execution_eligible": False})
        original_child = page["evidence_sha256"]
        original_replay = replay["evidence_sha256"]
        page["items"][0]["state"] = "match"
        page["items"][0]["observation_sha256"] = "b"*64
        criteria["condition"]["limit"] = "120"
        self.assertEqual(replay["pages"][0]["items"][0]["state"], "unknown")
        self.assertIsNone(replay["pages"][0]["items"][0]["observation_sha256"])
        self.assertEqual(replay["criteria"]["condition"]["limit"], "100")
        self.assertEqual(seal_page(replay["pages"][0])["evidence_sha256"], original_child)
        self.assertEqual(seal_page(replay)["evidence_sha256"], original_replay)
        self.assertFalse(replay["execution_eligible"])
