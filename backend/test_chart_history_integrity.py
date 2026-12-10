import ast
import datetime as dt
import math
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


class ChartHistoryIntegrityTests(unittest.TestCase):
    def setUp(self):
        source=Path(__file__).resolve().parent.parent/'builder/src_py/97_livechart.py'
        module=ast.parse(source.read_text(encoding='utf-8'))
        names={'ChartFeed','DBChartFeed','UpstoxChartFeed','_bucket','_agg','_chart_clock','_chart_session','_chart_meta'}
        self.ns=dict(dt=dt,math=math,OPEN_MIN=555)
        nodes=[n for n in module.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names]
        exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),'exec'),self.ns)

    def test_sorted_session_buckets_and_conflicting_duplicate(self):
        agg=self.ns['_agg']
        rows=[(559,105,106,104,105,3),(555,100,101,99,100,2),
              (555,100,101,99,100,2),(556,101,102,100,101,1),
              (556,111,112,110,111,1),(554,90,91,89,90,20)]
        self.assertEqual(agg(rows,5),{555:[100,106,99,105,5]})
        self.assertEqual(agg(list(reversed(rows)),5),agg(rows,5))
        self.assertEqual(agg([(560,100,100,100,100,None)],5)[560][4],None)

    def test_history_age_and_missing_state(self):
        now=dt.datetime(2026,12,3,10,0,tzinfo=dt.timezone(dt.timedelta(hours=5,minutes=30)))
        minute=(now.date()-dt.date(1970,1,1)).days*1440+600
        meta=self.ns['_chart_meta']
        self.assertEqual(meta('db',[],5,now)['data_state'],'missing')
        fresh=meta('db',[minute-1],5,now)
        self.assertEqual((fresh['data_state'],fresh['source_age_ms']),('available',60000))
        self.assertFalse(fresh['execution_eligible'])
        self.assertEqual(meta('db',[minute+1],5,now)['data_state'],'stale')

    def test_earlier_candle_correction_is_not_suppressed(self):
        cls=self.ns['UpstoxChartFeed']
        f=cls.__new__(cls)
        f.key='fixture';f.sig=None;f.note=''
        first=[(555,100,101,99,100,1),(556,100,101,99,100,1)]
        revised=[(555,100,105,99,104,2),first[-1]]
        feed=Mock()
        feed.spot_today.side_effect=[(200,first),(200,first),(200,revised)]
        f.feed=feed
        self.assertEqual(f.poll(),first)
        self.assertIsNone(f.poll())
        self.assertEqual(f.poll(),revised)
