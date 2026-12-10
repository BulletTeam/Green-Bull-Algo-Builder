"""Provider request semantics and central acquisition behavior, no network or broker orders."""
import datetime as dt
import unittest
from unittest.mock import Mock,patch
import downloader
import upstox
from gb_backend.database import pg_index_minutes as pg
from gb_backend.database import market_inspector as inspector

DAY='2025-10-21'
FIRST=dt.date.fromisoformat(DAY)

class SpotAcquisitionTests(unittest.TestCase):
    def test_strict_response_does_not_treat_http_failure_as_empty(self):
        end=FIRST+dt.timedelta(days=28)
        ok=dict(status='success',data=dict(candles=[[DAY+'T13:45:00+05:30',100,101,99,100,0,0]]))
        with patch.object(upstox,'get',side_effect=[(200,ok),(500,{})]) as get:
            with self.assertRaises(ValueError):
                upstox.fetch_spot_1m('NSE_INDEX|Nifty 50',FIRST,end)
            self.assertEqual(get.call_count,2)
        with patch.object(upstox,'get',return_value=(200,dict(status='success',data=dict(candles=[])))):
            self.assertEqual(upstox.fetch_spot_1m('NSE_INDEX|Nifty 50',FIRST,FIRST),[])
        with patch.object(upstox,'get',return_value=(200,dict(status='success',data={}))) as get:
            with self.assertRaises(ValueError):upstox.fetch_spot_1m('NSE_INDEX|Nifty 50',FIRST,FIRST)

    def test_provider_plan_preserves_exact_time_and_separate_source(self):
        raw=[[DAY+'T08:15:00+00:00',100,101,99,100,None,0],
             [DAY+'T13:46:00+05:30',100,101,99,100,0,0]]
        p=pg.provider_plan('N50',DAY,DAY,raw)
        self.assertEqual(p['source'],'upstox_spot')
        self.assertEqual(p['request']['instrument_key'],'NSE_INDEX|Nifty 50')
        self.assertEqual(p['request']['source_url'],pg.UPSTOX_DOC)
        self.assertEqual([x['minute']%1440 for x in p['rows']],[825,826])
        self.assertEqual([x['volume'] for x in p['rows']],[None,0])
        for bad in ([raw[0],raw[0]],[[DAY+'T13:45:00',100,101,99,100,0]],
                    [['2025-10-22T13:45:00+05:30',100,101,99,100,0]]):
            with self.assertRaises(ValueError):pg.provider_plan('N50',DAY,DAY,bad)
        self.assertEqual(inspector.validate_scope(dict(first=DAY,last=DAY,isins=[],indices=['N50'],index_source='upstox_spot'))['index_source'],'upstox_spot')

    def test_failed_window_does_not_advance_and_pause_records_stop(self):
        pool=Mock();fetch=Mock(side_effect=upstox.SpotFetchError('provider failure'))
        with patch.object(pg,'spot_acquisition_state',return_value=dict(last=None,repair=None)),patch.object(pg,'record_spot_attempt') as record,patch.object(pg,'apply_plan') as publish:
            with self.assertRaises(upstox.SpotFetchError):
                downloader.acquire_spot('N50',pool=pool,first=DAY,max_windows=1,fetch=fetch,guard=lambda:None)
            self.assertEqual(record.call_args.args[6:8],('failed',0));publish.assert_not_called()
            fetch.reset_mock()
            with self.assertRaises(InterruptedError):
                downloader.acquire_spot('N50',pool=pool,first=DAY,max_windows=1,fetch=fetch,guard=lambda:'low_storage')
            self.assertEqual(record.call_args.args[6:8],('low_storage',0));fetch.assert_not_called()

    def test_resume_and_reviewed_exact_day_repair_use_central_state(self):
        pool=Mock();fetch=Mock(return_value=[])
        central=dict(last=FIRST,repair=FIRST)
        with patch.object(pg,'spot_acquisition_state',return_value=central),patch.object(pg,'record_spot_attempt') as record,patch.object(pg,'apply_plan') as publish,patch.object(downloader.store,'conn',side_effect=AssertionError('local cache accessed')):
            r=downloader.acquire_spot('N50',pool=pool,first=DAY,max_windows=1,fetch=fetch,guard=lambda:None)
            self.assertEqual(r['windows'],2);self.assertFalse(r['coverage_verified'])
            calls=[x.args[1:] for x in fetch.call_args_list]
            self.assertEqual(calls,[(FIRST+dt.timedelta(days=1),FIRST+dt.timedelta(days=28)),(FIRST,FIRST)])
            self.assertEqual([x.args[4] for x in record.call_args_list],[False,True])
            self.assertEqual([x.args[6] for x in record.call_args_list],['source_empty','source_empty'])
            publish.assert_not_called()


    def test_scoped_upstox_portfolio_rechecks_profile(self):
        from uuid import uuid4
        from kotak_readonly import NeoError
        profile=dict(status="success",data=dict(user_id="TEST",is_active=True,broker="UPSTOX"))
        from test_kotak_readonly import Response
        session=Mock()
        session.request.side_effect=[Response(profile)]+[Response(dict(status="success",data=[]))]*4+[Response(dict(status="success",data={"equity":{"available_margin":100}})),Response(profile)]
        out=upstox.account_snapshot(session,uuid4(),uuid4(),"TEST","fixture")
        self.assertTrue(out["complete"])
        self.assertFalse(out["execution_eligible"])
        self.assertEqual(out["reports"]["limits"]["data"]["equity"]["available_margin"],"100")
        self.assertTrue(all(c.args[0]=="GET" for c in session.request.call_args_list))
        with patch.object(upstox,"_session_obj") as transport:
            with self.assertRaises(upstox.SpotFetchError):upstox.get("https://evil.example/")
            transport.assert_not_called()
