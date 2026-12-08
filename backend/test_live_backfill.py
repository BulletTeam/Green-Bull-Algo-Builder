"""Replay real public Groww WIPRO minutes through the private chart transport contract."""
import ast
import datetime as dt
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import Mock
from uuid import uuid4

from dedicated_feed_worker import FeedKey
from market_data_engine import MarketDataEngine
from test_market_data_engine import Feed, until


# Captured from https://groww.in/v1/api/charting_service/v2/chart/exchange/NSE/segment/CASH/WIPRO
# ?startTimeInMillis=1796615100000&endTimeInMillis=1796615700000&intervalInMinutes=1.
# Preserve provider OHLCV. Convert the public epoch to the private historical API's IST timestamp.
MINUTES = [
    [1796615100,196.51,197.8,196.51,197.47,491628],
    [1796615160,197.31,198.17,197.31,198.15,756918],
    [1796615220,198.22,198.9,198.07,198.74,959122],
    [1796615280,198.71,199.3,198.71,199.0,1221628],
    [1796615340,198.96,199.49,198.96,199.31,1401495],
]
IST = dt.timezone(dt.timedelta(hours=5,minutes=30))
REV = 'a'*64
INSTR = dict(exchange='NSE',segment='CASH',exchange_token='3787')


def body(rows):
    return dict(interval_in_minutes=1,candles=[
        [dt.datetime.fromtimestamp(r[0],IST).replace(tzinfo=None).isoformat(),*r[1:]]
        for r in rows])


class ReplayFeed(Feed):
    def get_ltp(self):
        data=super().get_ltp()
        cash=data['ltp']['NSE']['CASH']
        cash[INSTR['exchange_token']]=cash.pop('2885')
        return data


class Reconnect(unittest.TestCase):
    def replay(self,reader,limit=2):
        engine=MarketDataEngine(history_limit=limit)
        self.addCleanup(engine.close)
        key=FeedKey(uuid4(),uuid4(),'groww')
        first,last=MINUTES[0],MINUTES[-1]
        feeds=iter([ReplayFeed([(first[0]*1000,first[1]),ConnectionError()]),
                    ReplayFeed([(last[0]*1000,last[1])])])
        engine.start_groww(key,REV,[INSTR],lambda _:(next(feeds),lambda:None),
            wall_clock=lambda:last[0]*1000,max_age_ms=300000,poll_ms=50,retry_ms=100,
            interval_seconds=60,backfill=reader)
        def completed():
            chart=engine.candles(key,REV,'nse_cm',INSTR['exchange_token'],60000)
            return chart if chart and chart['generation']==2 and chart['gaps']['items'] and chart['gaps']['items'][-1].get('backfill',{}).get('state')!='pending' else None
        chart=until(completed)
        self.assertIsNotNone(chart)
        return chart,chart['gaps']['items'][-1]['backfill']

    def test_bounded_account_history_and_evidence(self):
        payload=body(MINUTES[2:4])
        reader=Mock(return_value=payload)
        chart,proof=self.replay(reader)
        reader.assert_called_once_with('nse_cm','3787',MINUTES[2][0]*1000,MINUTES[4][0]*1000)
        self.assertEqual((proof['state'],proof['requested_buckets'],proof['omitted_buckets']),('partial',2,1))
        self.assertEqual(proof['response_sha256'],hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest())
        self.assertEqual([c['close'] for c in chart['closed']],[str(r[4]) for r in MINUTES[2:4]])
        self.assertTrue(chart['gaps']['backfill_applied'])
        for c in chart['closed']:
            self.assertFalse(c['execution_eligible'])
            self.assertEqual(c['source'],'groww_historical_candles')
        self.assertEqual(chart['current']['source'],'groww_sdk_snapshot')

    def test_empty_invalid_partial_and_complete(self):
        for rows,state,count in (([], 'empty',0),([MINUTES[0]],'failed',0),
                                 ([MINUTES[2]],'partial',1),(MINUTES[1:4],'applied',3)):
            with self.subTest(state=state):
                chart,proof=self.replay(Mock(return_value=body(rows)),limit=4)
                self.assertEqual((proof['state'],len(chart['closed'])),(state,count))
        chart,proof=self.replay(None)
        self.assertEqual(proof['state'],'unavailable')
        self.assertFalse(chart['gaps']['backfill_applied'])

    def test_attempt_limits_and_retry_bounds(self):
        for n,delay in ((1,30000),(5,100)):
            engine=MarketDataEngine()
            self.addCleanup(engine.close)
            key=FeedKey(uuid4(),uuid4(),'groww')
            factory=Mock(side_effect=ConnectionError())
            engine.start_groww(key,REV,[INSTR],factory,attempts=n,retry_ms=delay)
            self.assertTrue(until(lambda:engine.status(key,REV)['state']=='failed'))
            self.assertEqual(factory.call_count,n)
            self.assertEqual(engine.status(key,REV)['error'],'feed_adapter_failed')
        for n,delay in ((0,100),(6,100),(1,99),(1,30001)):
            with self.assertRaises(ValueError):
                engine.start_groww(key,REV,[INSTR],factory,attempts=n,retry_ms=delay)


class BuilderChart(unittest.TestCase):
    def setUp(self):
        src=Path(__file__).resolve().parents[1]/'builder/src_py'
        names={'_chart_meta','_chart_clock','_chart_session','_pick_feed','selected_chart_provider'}
        code=[]
        for f in ('97_livechart.py','98b_live_feed.py'):
            code.extend(n for n in ast.parse((src/f).read_text()).body if isinstance(n,ast.FunctionDef) and n.name in names)
        self.ns={'dt':dt,'get_current_user':lambda:'owner','STORE':Mock()}
        exec(compile(ast.Module(code,type_ignores=[]),'chart','exec'),self.ns)

    def test_selected_profile_and_stale_transport(self):
        self.ns['STORE'].get_profile_secret.return_value={'brokers':{'active':'groww'}}
        self.ns['_chart_session']=lambda *args:True
        self.assertEqual(self.ns['_pick_feed']('auto'),'groww')
        self.ns['STORE'].get_profile_secret.assert_called_once_with('owner')
        now=dt.datetime(2026,12,7,10,10,tzinfo=IST)
        minute=(now.replace(tzinfo=None)-dt.datetime(1970,1,1))//dt.timedelta(minutes=1)
        meta=self.ns['_chart_meta']
        self.assertFalse(meta('groww',[minute],1,now,feed_state='receiving')['stale'])
        self.assertTrue(meta('groww',[minute],1,now,feed_state='connecting')['stale'])
        self.assertTrue(meta('groww',[minute-20],1,now,feed_state='receiving')['stale'])
