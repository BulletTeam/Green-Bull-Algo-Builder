"""Network-free personal legacy intake fixtures."""
from datetime import date
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase

from gb_backend.database import private_upstox_archive as archive
from gb_backend.database.derivative_plans import wall_bounds
from private_upstox_legacy_import import legacy_plan
from store import OPT_SCHEMA

DAY = "2025-10-10"
EXPIRY = "2025-10-30"
KEY = "NSE_FO|47983|30-10-2025"
WITNESS = "1"*64
TODAY = date(2025,11,1)
D = date.fromisoformat(DAY)
MINUTE = wall_bounds(D,D)[0] + 555
REVIEW = (WITNESS, [[555,556]])


class PrivateLegacyTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"gb_opt.db"
        with sqlite3.connect(self.path) as c:
            for sql in OPT_SCHEMA:
                c.execute(sql)
            c.execute("INSERT INTO contracts VALUES (1,?,'BN',?,43000,'CE',0,30,'FIXTURE')",(KEY,EXPIRY))
            c.execute("INSERT INTO obars VALUES (1,?,12345,12500,12000,12456,0,0)",(MINUTE,))
            c.execute("INSERT INTO obars VALUES (1,?,11000,11000,11000,11000,1,2)",(MINUTE-1,))
        self.path.chmod(0o600)

    def plan(self, *, review=REVIEW):
        return legacy_plan(self.path,"BN",EXPIRY,KEY,DAY,review,today=TODAY)

    def test_integer_paise_and_zeros_are_not_falsely_proven(self):
        before = self.path.read_bytes()
        result = self.plan()
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(result["rows"][0][1:],["123.45000000","125.00000000","120.00000000","124.56000000",None,None])
        ident = result["identity"]
        self.assertEqual(ident["metadata"]["selection"],"private_legacy_sqlite_paise")
        self.assertEqual(len(ident["metadata"]["source_slice_sha256"]),64)
        native = archive.exact_option_identity(KEY,"BN",EXPIRY,43000,"CE",False,30,"FIXTURE")
        self.assertNotEqual(result["series_key"],native["series_id"])
        self.assertEqual(archive._verified_option(ident),ident)
        ident["metadata"]["source_slice_sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError,"evidence mismatch"):
            archive._verified_option(ident)

    def test_gapped_or_foreign_contract_rejected(self):
        with self.assertRaisesRegex(ValueError,"row count"):
            self.plan(review=(WITNESS,[[555,557]]))
        with self.assertRaisesRegex(ValueError,"contract missing"):
            legacy_plan(self.path,"N50",EXPIRY,KEY,DAY,REVIEW,today=TODAY)
        self.path.chmod(0o644)
        with self.assertRaisesRegex(ValueError,"owner-private"):
            self.plan()

    def test_source_digest_changes_with_archived_values(self):
        first = self.plan()["identity"]["metadata"]["source_slice_sha256"]
        with sqlite3.connect(self.path) as c:
            c.execute("UPDATE obars SET c=12457 WHERE t=?",(MINUTE,))
        self.assertNotEqual(self.plan()["identity"]["metadata"]["source_slice_sha256"],first)
