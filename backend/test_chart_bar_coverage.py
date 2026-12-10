"""Regular-session bar coverage; no fabricated candles and no strategy mutation."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace
import numpy as np


class ChartBarCoverageTests(unittest.TestCase):
    def setUp(self):
        source=Path(__file__).resolve().parent.parent/'builder/src_py/20_indicators.py'
        module=ast.parse(source.read_text(encoding='utf-8'))
        self.ns=dict(np=np,OPEN_MIN=555)
        nodes=[n for n in module.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))
               and n.name in ('Bars','get_bars')]
        exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),'exec'),self.ns)

    def data(self,minutes):
        t=np.array(minutes,dtype='int64')
        x=np.full(len(t),100.0)
        return SimpleNamespace(t=t,day=t//1440,mod=t%1440,o=x,h=x,l=x,c=x,v=x,base=1,_bars={})

    def test_gap_and_warm_identity(self):
        d=self.data([555,556,558,559,560,561,562,563,564])
        b=self.ns['get_bars'](d,5)
        self.assertEqual(b.anchor_t.tolist(),[555,560])
        self.assertEqual(b.anchor_end.tolist(),[560,565])
        self.assertEqual(b.observed.tolist(),[4,5])
        self.assertEqual(b.expected.tolist(),[5,5])
        self.assertEqual(b.coverage_complete.tolist(),[False,True])
        self.assertIs(b,self.ns['get_bars'](d,5))

    def test_duplicate_cannot_hide_gap_and_empty_is_safe(self):
        d=self.data([555,556,556,558,559])
        self.assertEqual(self.ns['get_bars'](d,5).coverage_complete.tolist(),[False])
        self.assertEqual(self.ns['get_bars'](self.data([]),5).n,0)
        with self.assertRaises(ValueError):self.ns['get_bars'](d,0)

    def test_session_close_clips_last_bucket(self):
        d=self.data(list(range(915,930)))
        b=self.ns['get_bars'](d,60)
        self.assertEqual((b.anchor_t.tolist(),b.anchor_end.tolist()),([915],[930]))
        self.assertEqual(b.coverage_complete.tolist(),[True])
