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

    def test_sealed_receipt_does_not_alias_nested_inputs(self):
        page=dict(items=[dict(symbol="ABC",state="match",evidence={"prices":["100"]})])
        sealed=seal_page(page)
        page["items"][0]["evidence"]["prices"].append("200")
        self.assertEqual(sealed["items"][0]["evidence"]["prices"],["100"])
        self.assertEqual(sealed,seal_page(sealed))
        sealed["items"][0]["state"]="changed"
        self.assertEqual(page["items"][0]["state"],"match")
        self.assertNotEqual(sealed["evidence_sha256"],seal_page(sealed)["evidence_sha256"])

    def test_invalid_receipt_and_nonsequence_observations(self):
        for invalid in (None,True,"rows",{"day":"2025-01-01"}):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):observation_digest(invalid)
        with self.assertRaises(ValueError):seal_page([])
