"""Provider request semantics and central acquisition behavior, no network or broker orders."""
import datetime as dt
import json
from contextlib import nullcontext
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

    def test_writer_keeps_reviewed_grid_and_drops_cas_closed_and_unknown_bars(self):
        from gb_backend.database.reference_plans import session_row

        regular,unknown,closed,special=('2026-12-07','2026-12-08','2026-12-09','2026-12-10')
        url="https://www.nseindia.com/market-data/holiday-calendar"
        calendar={("NSE_EQ",day):session_row("NSE_EQ",day,state,url,[(*span,url) for span in spans])
                  for day,state,spans in ((regular,"open",[("09:15","15:30")]),
                                          (closed,"closed",[]),
                                          (special,"open",[("18:15","18:17"),("18:25","18:27")]))}

        def candle(day,minute):
            return [f'{day}T{minute//60:02d}:{minute%60:02d}:00+05:30',100,101,99,100,0]

        raw=[candle(regular,m) for m in range(555,940)]
        raw.extend(candle(day,m) for day,m in ((unknown,555),(closed,555),(special,1094),
                   (special,1095),(special,1096),(special,1097),(special,1105),(special,1106),(special,1107)))
        plan=pg.provider_plan('BN',regular,special,raw)
        conn=Mock()
        inserted=[]
        receipt={}
        def execute(stmt,params=None):
            sql=str(stmt)
            result=Mock()
            if 'INSERT INTO gb_market.index_minute_bars' in sql:inserted.extend(json.loads(params['p']))
            elif 'SELECT count(*)' in sql:result.scalar_one.return_value=len(json.loads(params['p']))
            elif 'SELECT 1 FROM gb_market.import_batches' in sql:result.scalar.return_value=None
            elif 'INSERT INTO gb_market.import_batches' in sql:receipt.update(params)
            return result
        conn.execute.side_effect=execute
        pool=Mock(service='ingest')
        pool.transaction.return_value=nullcontext(conn)
        digest=pg.report(plan)['sha256']
        with patch.object(inspector,'calendar_rows',return_value=calendar) as reviewed:
            out=pg.apply_plan(pool,plan,digest)
        reviewed.assert_called_once_with(conn,regular,special)
        self.assertEqual((out['state'],out['observations'],out['calendar_unknown'],out['outside_reviewed_session']),
                         ('imported',379,1,14))
        self.assertEqual([x['minute']%1440 for x in inserted],list(range(555,930))+[1095,1096,1105,1106])
        self.assertEqual(receipt,{'d':out['publish_sha256'],'n':379})
        self.assertNotEqual(receipt['d'],digest)
        self.assertEqual(len(plan["rows"]),394)
        self.assertFalse(out['calendar_verified'])

    def test_writer_unknown_and_corrupt_evidence_never_insert(self):
        from gb_backend.database.reference_plans import session_row
        conn=Mock()
        pool=Mock(service='ingest')
        pool.transaction.return_value=nullcontext(conn)
        plan=pg.provider_plan('BN',DAY,DAY,[[DAY+'T13:45:00+05:30',100,101,99,100,0]])
        digest=pg.report(plan)['sha256']
        with patch.object(inspector,'calendar_rows',return_value={}):
            out=pg.apply_plan(pool,plan,digest)
        self.assertEqual((out['state'],out['error_code'],out['observations']),
                         ('source_unavailable','calendar_unavailable',0))
        self.assertEqual(conn.execute.call_count,1)  # transaction lock, not a write
        conn.reset_mock()
        url='https://www.nseindia.com/market-data/holiday-calendar'
        row=session_row('NSE_EQ',DAY,'open',url,[('13:45','14:45',url)])
        row['evidence_digest']='broken'
        with patch.object(inspector,'calendar_rows',return_value={('NSE_EQ',DAY):row}):
            with self.assertRaisesRegex(ValueError,'calendar evidence mismatch'):
                pg.apply_plan(pool,plan,digest)
        self.assertEqual(conn.execute.call_count,1)

    def test_downloader_receipt_counts_only_persisted_bars_and_preserves_rejection(self):
        pool=Mock();fetch=Mock(return_value=[[DAY+'T13:45:00+05:30',100,101,99,100,0]])
        with (patch.object(pg,'spot_acquisition_state',return_value=dict(last=None,repair=None)),
              patch.object(pg,'record_spot_attempt') as record,
              patch.object(pg,'apply_plan',return_value=dict(state='source_unavailable',observations=0,
                  error_code='calendar_unavailable'))):
            out=downloader.acquire_spot('BN',pool=pool,first=DAY,max_windows=1,fetch=fetch,guard=lambda:None)
        self.assertEqual(out['observations'],0)
        self.assertEqual(record.call_args.args[6:8],('source_unavailable',0))
        self.assertEqual(len(record.call_args.args[8]),64)
        self.assertEqual(record.call_args.args[9],'calendar_unavailable')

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

    def test_exact_repair_requires_trusted_shared_capability_before_fetch(self):
        from dataclasses import replace

        pool=Mock(service='ingest')
        guard=Mock(return_value=None)
        review=dict(evidence_digest='a'*64,spans=[[825,827]])
        preflight=dict(state='partial',review=review,expected_minutes=2,existing_minutes=1)
        request=pg.spot_request('N50',DAY,DAY)
        metered=Mock(return_value=(200,dict(status='success',data=dict(candles=[
            [DAY+'T13:45:00+05:30',100,101,99,100,None],
            [DAY+'T13:46:00+05:30',101,102,100,101,0]]))))
        good=downloader.SharedSpotRepairGrant('upstox','licensed_shared_market_data','b'*64,
            downloader.spot_repair_scope_sha256(request,review),metered,Mock(return_value=True))
        with (patch.object(pg,'spot_repair_preflight',return_value=preflight) as inspect,
              patch.object(pg,'apply_plan',return_value=dict(state='imported',inserted_minutes=1)) as apply,
              patch.object(upstox,'get',side_effect=AssertionError('unmetered transport')) as unmetered):
            out=downloader.repair_spot_day('N50',FIRST,pool=pool,guard=guard)
            self.assertEqual(out['state'],'shared_upstox_budget_unavailable');inspect.assert_not_called()
            for grant in (None,replace(good,principal_kind='owner_private'),
                          replace(good,principal_sha256='0'*64),
                          replace(good,scope_sha256='0'*64),
                          replace(good,metered_get=unmetered)):
                with self.subTest(grant=grant):
                    result=downloader.repair_spot_day('N50',FIRST,pool=pool,guard=guard,
                        shared_authority=lambda *_:nullcontext(grant))
                    self.assertEqual(result['state'],'shared_upstox_budget_unavailable')
                    metered.assert_not_called();apply.assert_not_called()
            with self.assertRaisesRegex(InterruptedError,'budget_unavailable'):
                downloader.repair_spot_day('N50',FIRST,pool=pool,guard=guard,
                    shared_authority=lambda *_:nullcontext(replace(good,current=lambda:False)))
            metered.assert_not_called();apply.assert_not_called()
            for state in ('no_shared_overlap','already_complete'):
                inspect.return_value=dict(preflight,state=state)
                auth=Mock()
                out=downloader.repair_spot_day('N50',FIRST,pool=pool,guard=guard,shared_authority=auth)
                self.assertEqual(out['state'],state);auth.assert_not_called()
            inspect.return_value=preflight
            authority=Mock(return_value=nullcontext(good))
            out=downloader.repair_spot_day('N50',FIRST,pool=pool,guard=guard,shared_authority=authority)
            self.assertEqual((out['state'],out['inserted_minutes']),('imported',1))
            authority.assert_called_once_with(request,review)
            metered.assert_called_once_with('https://api.upstox.com/v3/historical-candle/NSE_INDEX%7CNifty%2050/minutes/1/'+DAY+'/'+DAY)
            self.assertEqual(apply.call_args.kwargs['repair_review'],review)
            self.assertEqual(apply.call_args.args[1]['request'],request)
            self.assertFalse(out['coverage_verified'])
            unmetered.assert_not_called()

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
        from gb_backend.database.reference_plans import session_row,calendar_source_review
        url="https://www.nseindia.com/market-data/holiday-calendar"
        closed=(FIRST-dt.timedelta(days=1)).isoformat()
        source=dict(fetched_at="2025-10-22T18:00:00+05:30",valid_from=closed,valid_through=DAY)
        reviewed=dict(session_row("NSE_EQ",DAY,"open",url,[("09:15","09:18",url)]),
                      source_review=calendar_source_review(DAY,source))
        holiday=dict(session_row("NSE_EQ",closed,"closed",url,[]),
                     source_review=calendar_source_review(closed,source))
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
        cycle_days={r["day"]:r for r in result["cycle_evidence"]["coverage"]}
        self.assertEqual(list(cycle_days),list(calendar_days))
        self.assertEqual(cycle_days[DAY]["missing_minutes"],1)
        self.assertEqual(cycle_days[closed]["expected_minutes"],0)
        for day,row in calendar_days.items():
            if row["state"]=="calendar_unknown":
                self.assertEqual(cycle_days[day],dict(day=day,calendar="nominal_unverified",
                    calendar_digest=None,observations=0,expected_minutes=None,missing_minutes=None))
        self.assertFalse(result["execution_eligible"])

    def test_cycle_report_keeps_unreviewed_calendar_as_nominal(self):
        from gb_backend.database.reference_plans import session_row
        url="https://www.nseindia.com/market-data/holiday-calendar"
        unqualified=dict(session_row("NSE_EQ",DAY,"closed",url,[]),source_review=None)
        day_minute=(FIRST-pg.EPOCH).days*1440
        row=dict(minute=day_minute+555,open=100,high=101,low=99,close=100,volume=0)
        result,_=self._read(FIRST+dt.timedelta(days=1),[row],{("NSE_EQ",DAY):unqualified})
        cycle=result["cycle_evidence"]
        selected=next(x for x in cycle["coverage"] if x["day"]==DAY)
        self.assertEqual(selected,dict(day=DAY,calendar="nominal_unverified",calendar_digest=None,
            observations=1,expected_minutes=None,missing_minutes=None))
        self.assertEqual(cycle["excluded_minutes"],0)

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
        cycle=result["cycle_evidence"]
        self.assertEqual([r["day"] for r in cycle["coverage"]],[r["day"] for r in coverage["days"]])
        self.assertTrue(all(r["observations"]==0 and r["calendar"]=="nominal_unverified"
                            and r["expected_minutes"] is None and r["missing_minutes"] is None
                            for r in cycle["coverage"]))
        self.assertEqual(cycle["observed_minutes"],0)
        self.assertEqual(cycle["buckets"],[])


    def test_setup_scan_rejects_uncompleted_day_before_reading(self):
        today=dt.datetime.now(pg.IST).date()
        pool=Mock()
        with self.assertRaisesRegex(ValueError,"closed date window"):
            pg.setup_scan_minutes(pool,"N50",today,today)
        pool.transaction.assert_not_called()
