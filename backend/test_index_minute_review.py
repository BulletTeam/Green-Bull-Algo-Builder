from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

from gb_backend.database import index_minute_review as review
from gb_backend.database.reference_plans import session_row

DAY=date(2025,10,21)
URL="https://nsearchives.nseindia.com/content/circulars/CMTR70319.pdf"


class ReviewPlanTests(TestCase):
    def test_complete_grid_preserves_explicit_split_and_detects_mutation(self):
        stamp=DAY.isoformat()
        row=session_row("NSE_EQ",stamp,"open",URL,[("13:45","13:46",URL),("14:44","14:45",URL)])
        row["source_review"]=dict(fetched_at="2025-10-22T09:00:00+00:00",valid_from=stamp,valid_through=stamp)
        lo=(DAY-review.EPOCH).days*1440
        rows=[[lo+m,"100","101","99","100",None] for m in (824,825,850,884,885)]
        with patch.object(review,"calendar_rows",return_value={("NSE_EQ",stamp):row}), patch.object(review,"_rows",return_value=rows):
            plan=review.preview(Mock(),"BN",DAY,today=date(2026,12,15))
            self.assertEqual((plan["raw_count"],plan["canonical_count"],plan["excluded_count"]),(5,2,3))
            rows[0][-1]=0
            self.assertNotEqual(plan["digest"],review.preview(Mock(),"BN",DAY,today=date(2026,12,15))["digest"])
            rows.pop(1)
            with self.assertRaisesRegex(ValueError,"incomplete"):
                review.preview(Mock(),"BN",DAY,today=date(2026,12,15))

    def test_unknown_day_cannot_become_an_approved_review(self):
        with patch.object(review,"calendar_rows",return_value={}), patch.object(review,"_rows") as rows:
            with self.assertRaisesRegex(ValueError,"reviewed open"):
                review.preview(Mock(),"BN",DAY,today=date(2026,12,15))
            rows.assert_not_called()
