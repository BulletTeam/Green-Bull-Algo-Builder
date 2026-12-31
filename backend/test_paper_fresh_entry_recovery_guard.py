"""Affected old fresh-condition checkpoint cannot access a feed or claim."""
from unittest import TestCase
from unittest.mock import Mock
from gb_backend.workspace.trading import TradingMixin
from gb_backend.workspace.shared import Denied


class PaperFreshEntryRecoveryGuard(TestCase):
    def test_precredential_resume(self):
        workspace=Mock();bind=Mock(side_effect=AssertionError("must not bind provider"))
        row={"stop_requested":False,"snapshot":{"settings":{"general":{"gap_max":0,"fresh":True,"chart":"spot"},
                   "cases":[{"on":True,"trigger":"cond"}]}}}
        with self.assertRaises(Denied) as caught:
            TradingMixin._resume_paper_candidate(workspace,"owner",row,1,bind)
        self.assertIn("paper_fresh_entry_revision_incompatible",str(caught.exception))
        bind.assert_not_called();workspace.paper_warmup.assert_not_called()
