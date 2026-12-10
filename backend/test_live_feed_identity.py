import ast
import datetime as dt
import math
import unittest
from pathlib import Path
from unittest.mock import Mock
import pandas as pd


class LiveFeedIdentityTests(unittest.TestCase):
    def setUp(self):
        source=Path(__file__).resolve().parent.parent/'builder/src_py/98b_live_feed.py'
        module=ast.parse(source.read_text(encoding='utf-8'))
        names={'_cmin','_exp_date','paper_feed_rows','UpstoxFeed','LiveState'}
        self.ns=dict(pd=pd,dt=dt,math=math,EPOCH=pd.Timestamp('1970-01-01'),
                     OPEN_MIN=555,LIVE_KEYS={'N50':'NSE_INDEX|Nifty 50'})
        nodes=[n for n in module.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names]
        exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),'exec'),self.ns)

    def test_timestamp_offsets_are_same_instant(self):
        f=self.ns['_cmin']
        self.assertEqual(f('2026-12-03T09:15:00+05:30'),f('2026-12-03T03:45:00Z'))
        for stamp in ('2026-12-03T09:15:00','2026-12-03T03:45:01Z'):
            with self.assertRaises(ValueError):f(stamp)

    def test_missing_volume_is_not_zero(self):
        feed=self.ns['UpstoxFeed'].__new__(self.ns['UpstoxFeed'])
        feed.get=Mock(return_value=(200,{'data':{'candles':[
            ['2026-12-03T09:15:00+05:30',100,105,99,104,None],
            ['2026-12-03T09:16:00+05:30',100,105,99,104,0]]}}))
        status,rows=feed._candles('fixture')
        self.assertEqual(status,200)
        self.assertEqual([r[5] for r in rows],[None,0])

    def test_conflicting_rows_do_not_fill_missing_history(self):
        f=self.ns['paper_feed_rows']
        a=(555,100,105,99,104,None)
        b=(556,100,105,99,104,10)
        c=(556,100,110,99,108,10)
        self.assertEqual(f([c,b,a,a,(560,100,105,99,104,10)],557),[a])

    def test_cross_expiry_identity_is_exact_and_conflicts_rejected(self):
        state=self.ns['LiveState'](None,'N50',3,0)
        state.expiry_count=2
        day=(dt.date(2026,12,3)-dt.date(1970,1,1)).days
        def contract(exp,key):
            return dict(expiry=exp,instrument_type='CE',strike_price=24000,
                        instrument_key=key,lot_size=25)
        near=contract('2026-12-03','near')
        far=contract('2026-12-10','far')
        state.select_contracts([near,far],day)
        self.assertEqual(state.contracts[('CE',24000.0)],('near',25))
        self.assertEqual(state.contracts[('CE',24000.0,'2026-12-10')],('far',25))
        for bad in ([near,dict(near,instrument_key='other'),far],
                    [near,dict(far,instrument_key='near')]):
            with self.assertRaisesRegex(ValueError,'Ambiguous'):state.select_contracts(bad,day)
