import tempfile
import unittest
from unittest.mock import Mock,patch
from pathlib import Path
import central_sync as m

class PauseTests(unittest.TestCase):
    def test_pause_between_jobs(self):
        with tempfile.TemporaryDirectory() as d:
            state={}; path=Path(d)/'state.json'; calls=[]
            jobs=[('a',['a'],1,10,None),('b',['b'],1,10,None)]
            def run(args,timeout):
                calls.append(args[0]); return 'exited_zero'
            m.cycle(jobs,state,path,run,lambda:100000,paused=lambda:bool(calls))
            self.assertEqual(calls,['a']); self.assertEqual(list(state),['a'])
            m.cycle(jobs,state,path,run,lambda:100000,paused=lambda:False)
            self.assertEqual(calls,['a','b'])

    def test_running_worker_pause_and_immediate_resume(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);flag=home/'.central_sync.pause';path=home/'state.json'
            jobs=[('a',['a'],86400,10,None),('b',['b'],86400,10,None)]
            proc=Mock();proc.poll.return_value=None;proc.pid=123
            with patch.object(m.subprocess,'Popen',return_value=proc),patch.object(m.os,'killpg') as kill,patch.object(m.time,'sleep',side_effect=lambda _:flag.touch()):
                state={};m.cycle(jobs,state,path,lambda a,t:m.guarded(a,home,{},10**9,t),clock=lambda:100000)
                self.assertEqual(state,{'a':{'at':100000,'status':'paused'}})
                kill.assert_called_once_with(123,m.signal.SIGINT)
            flag.unlink();calls=[]
            m.cycle(jobs,state,path,lambda a,t:calls.append(a[0]) or 'exited_zero',clock=lambda:100001)
            self.assertEqual(calls,['a','b'])

    def test_postgres_storage_unavailable_stops_before_spawn(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);(home/'.pg_archive_sync.enabled').touch()
            with patch.object(m.subprocess,'Popen') as popen:
                self.assertEqual(m.guarded(['a'],home,{'GB_PG_DATA':str(home/'unavailable')},10**9,5),'low_storage')
                popen.assert_not_called()

    def test_live_pause_after_fetch_discards_response_before_publication(self):
        import datetime as dt
        import gap_recovery as recovery
        now=dt.datetime(2026,12,9,6,0,tzinfo=dt.timezone.utc)
        claim=dict(source_key='NSE_FO|12345',trade_day=now.astimezone(m.IST).date(),kind='option',
                   slots={now-dt.timedelta(minutes=2):1})
        fetch=Mock(return_value=[['fixture']])
        option_fetch=Mock(return_value=[['option fixture']])
        guard=Mock(side_effect=[None,None,'paused'])
        with patch.object(recovery,'claim_live_gaps',return_value=claim),patch.object(recovery,'validate_live_repair'),patch.object(
                recovery,'settle_live_repair',return_value=dict(requested=1,recovered=0,pending=1)) as settle:
            result=recovery.recover_live_once(object(),'upstox',fetch,option_fetch=option_fetch,guard=guard,clock=lambda:now)
            self.assertEqual(result,dict(state='paused',requested=1,recovered=0,pending=1))
            fetch.assert_not_called()
            option_fetch.assert_called_once_with(claim['source_key'],claim['trade_day'])
            self.assertEqual(settle.call_args.args[2],[])
            self.assertEqual(settle.call_args.kwargs['outcome'],'paused')

    def test_live_storage_stop_after_claim_skips_provider(self):
        import datetime as dt
        import gap_recovery as recovery
        now=dt.datetime(2026,12,9,6,0,tzinfo=dt.timezone.utc)
        claim=dict(source_key='NSE_EQ|INE000A01001',trade_day=now.astimezone(m.IST).date(),kind='equity',
                   slots={now-dt.timedelta(minutes=2):1})
        fetch=Mock()
        with patch.object(recovery,'claim_live_gaps',return_value=claim),patch.object(
                recovery,'settle_live_repair',return_value=dict(requested=1,recovered=0,pending=1)) as settle:
            result=recovery.recover_live_once(object(),'upstox',fetch,guard=Mock(side_effect=[None,'low_storage']),clock=lambda:now)
            self.assertEqual(result['state'],'low_storage')
            fetch.assert_not_called()
            self.assertEqual(settle.call_args.args[2],[])
            self.assertEqual(settle.call_args.kwargs['outcome'],'low_storage')

    def test_exact_option_adapter_never_uses_archive_or_nearby_contract(self):
        import datetime as dt
        from zoneinfo import ZoneInfo
        import options
        today=dt.datetime.now(ZoneInfo('Asia/Kolkata')).date()
        fetch=Mock(return_value=[])
        self.assertEqual(options.fetch_current_option_minutes('NSE_FO|12345',today,fetch=fetch),[])
        fetch.assert_called_once_with('NSE_FO|12345',today)
        fetch.reset_mock()
        for key,day in (('NSE_INDEX|Nifty 50',today),('NSE_FO|12345',today-dt.timedelta(days=1)),('NSE_FO|12345|CE',today)):
            with self.assertRaises(ValueError):options.fetch_current_option_minutes(key,day,fetch=fetch)
        fetch.assert_not_called()

