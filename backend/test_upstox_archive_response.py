"""Upstox historical response boundaries, using fake HTTP transport only."""
import datetime as dt
from unittest import TestCase
from unittest.mock import Mock,patch
import upstox

DAY=dt.date(2025,10,21)
KEY="NSE_FO|fixture"
BAR=["2025-10-21T09:15:00+05:30",100,101,99,100,0,0]


class UpstoxArchiveResponseTests(TestCase):
    def test_option_windows_distinguish_failure_from_empty_success(self):
        success=dict(status="success",data=dict(candles=[BAR]))
        empty=dict(status="success",data=dict(candles=[]))
        for body in ({},dict(status="error",data=dict(candles=[])),
                     dict(status="success",data=dict(candles=None)),
                     dict(status="success",data=dict(candles=["bad"])),
                     dict(status="success",data=dict(candles=[[1,2]]))):
            with self.subTest(body=body),patch.object(upstox,"get",return_value=(200,body)):
                self.assertEqual(upstox.fetch_option_1m(KEY,DAY,DAY),(False,[]))
        with patch.object(upstox,"get",return_value=(200,empty)):
            self.assertEqual(upstox.fetch_option_1m(KEY,DAY,DAY),(True,[]))
        with patch.object(upstox,"get",side_effect=[(200,success),(500,success)]):
            self.assertEqual(upstox.fetch_option_1m(KEY,DAY,DAY+dt.timedelta(days=28)),(False,[BAR]))

    def test_catalog_errors_never_become_successful_empty_lists(self):
        for body in ({},dict(status="error",data=[]),dict(status="success",data=[1])):
            with self.subTest(body=body),patch.object(upstox,"get",return_value=(200,body)):
                self.assertIsNone(upstox.get_expiries(KEY))
                self.assertEqual(upstox.get_contracts(KEY,DAY),(0,[]))
                self.assertEqual(upstox.get_futures(KEY,DAY),(0,[]))
        with patch.object(upstox,"get",return_value=(200,dict(status="success",data=[]))):
            self.assertEqual(upstox.get_expiries(KEY),[])
            self.assertEqual(upstox.get_contracts(KEY,DAY),(200,[]))
        with patch.object(upstox,"get",return_value=(200,dict(status="success",data=[DAY.isoformat()]))):
            self.assertEqual(upstox.get_expiries(KEY),[DAY])
        with patch.object(upstox,"get",return_value=(401,{})):
            with self.assertRaises(upstox.TokenError):
                upstox.get_futures(KEY,DAY)

    def test_transport_does_not_follow_redirect(self):
        session=Mock()
        session.get.return_value=Mock(status_code=302,json=lambda:{})
        with patch.object(upstox,"_session_obj",return_value=session),patch.object(upstox.time,"sleep"):
            self.assertEqual(upstox.get("https://api.upstox.com/v2/expired-instruments/fixture"),(302,{}))
        session.get.assert_called_once_with("https://api.upstox.com/v2/expired-instruments/fixture",timeout=40,allow_redirects=False)
