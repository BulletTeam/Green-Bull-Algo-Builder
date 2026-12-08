"""Index archive projection validation without broker calls or synthetic fill bars."""
from datetime import date
from decimal import Decimal
from unittest import TestCase
from types import SimpleNamespace
from gb_backend.database.pg_index_minutes import checked_archive_rows, research_minutes, setup_scan_minutes


class IndexArchiveScopeTests(TestCase):
    def test_exact_counts_and_no_gap_fill(self):
        a=dict(minute=100,open="101",high="103",low="99",close="102",volume=None)
        b=dict(a,minute=102,volume=9007199254740993)
        rows=checked_archive_rows([a,b],100,103)
        self.assertEqual([r["minute"] for r in rows],[100,102])
        self.assertIsNone(rows[0]["volume"])
        self.assertEqual(rows[1]["volume"],9007199254740993)
        self.assertEqual(rows[0]["close"],Decimal("102"))
        for row in (dict(b,minute=99),dict(b,minute=100),dict(b,minute=103),
                    dict(b,minute=True),dict(b,volume=True),dict(b,volume=-1),
                    dict(b,volume=2**63),dict(b,high="100"),dict(b,close="NaN")):
            with self.subTest(row=row),self.assertRaises(ValueError):
                checked_archive_rows([a,row],100,103)

    def test_reader_service_is_required(self):
        pool=SimpleNamespace(service="ingest")
        day=date(2025,1,3)
        with self.assertRaisesRegex(ValueError,"reader service"):
            research_minutes(pool,"N50",5,day)
        with self.assertRaisesRegex(ValueError,"reader service"):
            setup_scan_minutes(pool,"N50",day,day)
