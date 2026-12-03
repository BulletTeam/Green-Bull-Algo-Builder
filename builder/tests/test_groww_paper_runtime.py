"""Exercise real Builder LiveState with the shared Groww adapter and fake data."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
from datetime import datetime
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'builder'))
sys.path.insert(0,str(ROOT/'backend'))
import algo_builder as gb
from groww_builder_feed import GrowwPaperFeed
from groww_paper_candles import EPOCH,bounds
from test_groww_builder_feed import catalog,Session


class GrowwBuilderTests(unittest.TestCase):
    def setUp(self):
        self.minute=int((datetime(2026,12,3,9,17)-EPOCH).total_seconds()/60)
        self.gap=False
        self.calls=[]
        def read(session,token,ucc,**kw):
            start,end=bounds(kw['now'])
            first=int((start-EPOCH).total_seconds()/60)
            n=int((end-start).total_seconds()/60)
            rows=[(first+i,24000,24001,23999,24000,10) for i in range(n)]
            missing=int(self.gap and kw['segment']=='FNO')
            self.calls.append(kw['groww_symbol'])
            return dict(rows=rows[missing:],missing_minutes=missing)
        self.feed=GrowwPaperFeed(lambda:('fixture-token','FIXTURE'),catalog_loader=catalog,
                                candle_reader=read,session_factory=Session,pause=lambda _:None)
        self.state=gb.LiveState(self.feed,'N50',0,0)
        self.state.slot={'stop':False}

    def test_runtime_refresh_and_restore(self):
        self.assertTrue(self.state.refresh(self.minute))
        self.assertEqual(len(self.state.spot),2)
        self.assertEqual(set(self.state.opt),{('CE',24000.),('PE',24000.)})
        saved=self.state.checkpoint()
        restored=gb.LiveState(self.feed,'N50',0,0)
        restored.slot={'stop':False}
        restored.restore(saved)
        self.assertTrue(restored.refresh(self.minute+1))
        self.assertEqual(len(restored.spot),3)
        self.assertTrue(all(len(rows)==3 for rows in restored.opt.values()))

    def test_missing_option_does_not_publish_partial_update(self):
        self.assertTrue(self.state.refresh(self.minute))
        saved=dict(self.state.opt)
        self.gap=True
        self.assertFalse(self.state.refresh(self.minute+1))
        self.assertEqual(self.state.opt,saved)

    def test_groww_account_is_bound_to_owner(self):
        session={'feed':'groww','_uid':'alice','inst':'N50'}
        with patch.object(gb,'groww_local_credentials',return_value=('secret1','ALICE')) as reader:
            first=gb.paper_feed_binding(session)
            reader.assert_called_once_with('alice')
        with patch.object(gb,'groww_local_credentials',return_value=('secret2','ALICE')):
            self.assertEqual(first,gb.paper_feed_binding(session))
        with patch.object(gb,'groww_local_credentials',return_value=('secret3','OTHER')):
            self.assertNotEqual(first,gb.paper_feed_binding(session))
        self.assertNotIn('ALICE',str(first))
        self.assertNotIn('secret1',str(first))

    def test_make_feed_uses_selected_owner(self):
        with patch.dict(gb.LIVE_FEEDS,{'groww':lambda uid:('fixture',uid)}):
            self.assertEqual(gb.make_feed('groww','alice'),('fixture','alice'))

    def test_two_expiry_same_strike_and_recovery(self):
        rows=catalog()
        for side,token in (("CE","102"),("PE","103")):
            far=dict(rows["NSE-FIXTURE-"+side],groww_symbol="NSE-FAR-"+side,
                     exchange_token=token,expiry_date_raw="2026-12-17",lot_size_raw="75")
            rows[far["groww_symbol"]]=far
        self.feed.catalog_loader=lambda:rows
        self.state.expiry_count=2
        self.state.basket_offsets=[("CE",0,"near"),("CE",0,"next")]
        self.assertTrue(self.state.refresh(self.minute))
        far_key=("CE",24000.,"2026-12-17")
        self.assertIn(far_key,self.state.opt)
        self.assertIn(("CE",24000.),self.state.opt)
        self.assertEqual(self.state.contracts[far_key],("NSE-FAR-CE",75))
        self.assertIn("NSE-FAR-CE",self.calls)
        saved=self.state.checkpoint()
        restored=gb.LiveState(self.feed,"N50",0,0)
        restored.expiry_count=2
        restored.basket_offsets=self.state.basket_offsets
        restored.slot={"stop":False}
        restored.restore(saved)
        restored.hold_keys={far_key}
        self.assertTrue(restored.refresh(self.minute+1))
        self.assertEqual(len(restored.opt[far_key]),3)
        self.assertEqual(restored.contracts[("CE",24000.)][1],65)
        with self.assertRaisesRegex(ValueError,"expiry selection changed"):
            gb.LiveState(self.feed,"N50",0,0).restore(saved)
