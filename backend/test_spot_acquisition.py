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

    def test_current_day_intraday_endpoint_and_failure_states(self):
        day=dt.date(2026,12,9)
        now=dt.datetime(2026,12,9,6,0,tzinfo=dt.timezone.utc)
        response=Mock(status_code=200)
        response.json.return_value=dict(status='success',data=dict(candles=[]))
        request=Mock(return_value=response)
        self.assertEqual(upstox.fetch_intraday_1m('NSE_INDEX|Nifty 50',day,request=request,now=now),[])
        request.assert_called_once_with('https://api.upstox.com/v3/historical-candle/intraday/NSE_INDEX%7CNifty%2050/minutes/1',timeout=(3,8),allow_redirects=False)
        for status,err in ((429,upstox.IntradayRateLimit),(401,upstox.IntradayUnavailable),(500,upstox.SpotFetchError)):
            response.status_code=status
            with self.assertRaises(err):
                upstox.fetch_intraday_1m('NSE_INDEX|Nifty 50',day,request=request,now=now)
        request.reset_mock()
        with self.assertRaises(ValueError):
            upstox.fetch_intraday_1m('NSE_INDEX|Nifty 50',day-dt.timedelta(days=1),request=request,now=now)
        request.assert_not_called()

    def test_repair_uses_canonical_queue(self):
        pool=Mock()
        guard=Mock(return_value=None)
        with patch('gap_recovery.recover_live_once',return_value={'state':'idle'}) as repair:
            self.assertEqual(downloader.recover_current_minutes(pool,guard=guard),{'state':'idle'})
            self.assertEqual(repair.call_args.args,(pool,'upstox',upstox.fetch_intraday_1m))
            self.assertIs(repair.call_args.kwargs['guard'],guard)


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


class IndexArchiveCoverageTests(unittest.TestCase):
    def _read(self, today, rows, calendar):
        from contextlib import nullcontext
        connection=Mock()
        connection.execute.return_value.scalar_one.return_value=rows[-1]["minute"] if rows else None
        connection.execute.return_value.mappings.return_value.all.return_value=rows
        pool=Mock()
        pool.transaction.return_value=nullcontext(connection)
        with patch.object(inspector,"calendar_rows",return_value=calendar) as reviewed:
            result=pg.research_minutes(pool,"N50",5,today)
        return result,reviewed

    def test_reviewed_and_unknown_gaps_stay_distinct(self):
        from gb_backend.database.reference_plans import session_row
        url="https://www.nseindia.com/market-data/holiday-calendar"
        closed=(FIRST-dt.timedelta(days=1)).isoformat()
        reviewed=session_row("NSE_EQ",DAY,"open",url,[("09:15","09:18",url)])
        holiday=session_row("NSE_EQ",closed,"closed",url,[])
        day_minute=(FIRST-pg.EPOCH).days*1440
        rows=[dict(minute=day_minute+offset,open=100,high=101,low=99,close=100,volume=v)
              for offset,v in ((555,None),(557,0))]
        today=FIRST+dt.timedelta(days=3)
        result,calendar=self._read(today,rows,{("NSE_EQ",DAY):reviewed,("NSE_EQ",closed):holiday})
        calendar.assert_called_once()
        coverage=result["session_coverage"]
        calendar_days={r["day"]:r for r in coverage["days"]}
        self.assertEqual(len(calendar_days),5)
        self.assertEqual(coverage["anchor"],"archived_day")
        self.assertEqual(coverage["uncovered_recent_calendar_days"],2)
        self.assertEqual(calendar_days[DAY]["missing_ranges"],[[556,557]])
        self.assertEqual(calendar_days[DAY]["unknown_volume_minutes"],1)
        self.assertEqual(calendar_days[DAY]["zero_volume_minutes"],1)
        self.assertEqual(calendar_days[closed]["state"],"closed")
        unknown=next(d for d in calendar_days.values() if d["state"]=="calendar_unknown")
        self.assertIsNone(unknown["expected_minutes"])
        self.assertFalse(result["execution_eligible"])

    def test_no_archive_does_not_synthesize_candles_or_a_last_session(self):
        today=FIRST+dt.timedelta(days=1)
        result,calendar=self._read(today,[],{})
        calendar.assert_called_once()
        self.assertEqual(result["status"],"no_history")
        self.assertEqual(result["chart_minutes"],[])
        coverage=result["session_coverage"]
        self.assertEqual(coverage["anchor"],"last_completed_day_no_archive")
        self.assertIsNone(coverage["uncovered_recent_calendar_days"])
        self.assertEqual(coverage["days"][-1]["day"],DAY)
        self.assertTrue(all(d["state"]=="calendar_unknown" for d in coverage["days"]))

    def test_setup_scan_rejects_uncompleted_day_before_reading(self):
        today=dt.datetime.now(pg.IST).date()
        pool=Mock()
        with self.assertRaisesRegex(ValueError,"closed date window"):
            pg.setup_scan_minutes(pool,"N50",today,today)
        pool.transaction.assert_not_called()
