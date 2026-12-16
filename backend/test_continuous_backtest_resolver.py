from contextlib import contextmanager
from dataclasses import replace
from datetime import date, timedelta
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from desk_auth import Denied
from gb_backend.workspace import continuous_backtest_plan as m
from gb_backend.database.continuous_history_plan import ContinuousHistoryPlan, ExactSeries, HistoryGap, Session

FIRST=date(2025,10,13)
LAST=date(2025,10,17)
TODAY=date(2025,11,15)
NEAR=date(2025,10,23)
NEXT=date(2025,10,30)
REV="e"*64
FAMILY="private_legacy_sqlite_paise"
S=ExactSeries("a"*64,NEAR,"CE")
T=ExactSeries("b"*64,NEXT,"PE")
OTHER=ExactSeries("c"*64,NEXT,"CE")
NORMAL={"general":{"max_trades":10,"from":"","to":"","min_dte":0,"max_dte":45}}
CASES=[{"legs":[{"exp":"near","opt":"CE"},{"exp":"next","opt":"PE"}]}]


class ResolverTests(TestCase):
    def setUp(self):
        self.owner,self.account=uuid4(),uuid4()
        self.conn=Mock()
        self.read=Mock()
        self.ws=Mock()
        self.candidate=m.ReviewedContractCatalog("d"*64,"BN",FAMILY,(NEAR,NEXT),((FIRST,(S,T,OTHER)),))
        self.catalog=Mock(return_value=self.candidate)
        self.saved={"instrument":"BN","settings":{}}
        self.proof=ContinuousHistoryPlan(FIRST,LAST,"0"*64,
            tuple(Session(FIRST+timedelta(days=i),"1"*64,"2"*64,True,(S,T),
                          ((555,930),),((555,930),)) for i in range(5)),
            "3"*64,1)

    @contextmanager
    def workspace(self,token):
        if token!="signed-in":raise Denied("authentication_required")
        yield self.conn,self.owner

    def run_plan(self, source="private_legacy"):
        return m.plan_saved_private_history(self.workspace,"signed-in",self.read,self.ws,"save",REV,
            source,FIRST,LAST,TODAY,catalog_resolver=self.catalog)

    def test_near_next_stay_one_scope_and_exact_saved_revision_is_rechecked(self):
        with patch.object(m,"owned_revision",return_value=self.saved) as owns, \
             patch.object(m,"route",return_value=(self.account,7)), \
             patch.object(m,"_settings",return_value=(NORMAL,CASES)), \
             patch.object(m,"seal_private_archive",return_value=self.proof) as seal:
            result=self.run_plan()
        self.assertEqual(owns.call_count,2)
        self.assertTrue(all(k.args==(self.conn,self.owner,"save",REV) for k in owns.call_args_list))
        self.catalog.assert_called_once_with(self.owner,(self.account,7),"BN",FAMILY,FIRST,LAST)
        seal.assert_called_once_with(self.read,self.ws,self.owner,self.account,7,"BN",{FIRST:(S,T)},FIRST,LAST,TODAY,family=FAMILY)
        self.assertEqual(list(result.pages()),[self.proof.sessions])
        self.assertEqual(result.archive_source,"private_legacy")

    def test_route_change_blocks_release(self):
        with patch.object(m,"owned_revision",return_value=self.saved), \
             patch.object(m,"route",side_effect=[(self.account,7),None]), \
             patch.object(m,"_settings",return_value=(NORMAL,CASES)), \
             patch.object(m,"seal_private_archive",return_value=self.proof):
            with self.assertRaises(Denied):self.run_plan()

    def test_mixed_archive_family_does_not_reach_seal(self):
        self.catalog.return_value=replace(self.candidate,family="private_provider_exact")
        with patch.object(m,"owned_revision",return_value=self.saved), \
             patch.object(m,"route",return_value=(self.account,7)), \
             patch.object(m,"_settings",return_value=(NORMAL,CASES)), \
             patch.object(m,"seal_private_archive") as seal:
            with self.assertRaisesRegex(ValueError,"catalog evidence"):self.run_plan()
        seal.assert_not_called()

    def test_missing_next_right_or_outside_immutable_dates_blocks(self):
        with self.assertRaisesRegex(HistoryGap,"lacks candidate"):
            m._schedule(NORMAL,CASES,replace(self.candidate,candidates=((FIRST,(S,OTHER)),)),FIRST,LAST,TODAY)
        invalid={"general":{**NORMAL["general"],"from":"2025-10-14"}}
        with self.assertRaisesRegex(ValueError,"saved strategy date bounds"):
            m._schedule(invalid,CASES,self.candidate,FIRST,LAST,TODAY)

    def test_legacy_shared_choice_explicitly_excluded_from_draft(self):
        with self.assertRaisesRegex(ValueError,"explicit private"):self.run_plan("existing_archive")
        self.catalog.assert_not_called()
