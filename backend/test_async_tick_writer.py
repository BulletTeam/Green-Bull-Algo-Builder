import sqlite3
import tempfile
import unittest
from pathlib import Path
from threading import Event
from async_tick_writer import AsyncTickWriter, WriterError
from tick_journal import TickJournal
from test_tick_journal import tick


def events(path):
    with sqlite3.connect(path) as db:
        return db.execute('SELECT kind,payload FROM events ORDER BY seq').fetchall()


class Tests(unittest.TestCase):
    def test_finish_order_and_copy(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ticks.db';w=AsyncTickWriter(p)
            try:
                w.lifecycle(1,'attempt_started');w.lifecycle(1,'authenticated')
                row=tick();w.ticks([row]);row['ltp']='999'
                w.lifecycle(1,'attempt_ended');w.finish(1)
                self.assertTrue(w.metrics()['complete'])
                self.assertEqual(w.metrics()['committed_events'],5)
                self.assertEqual([k for k,_ in events(p)],['attempt_started','authenticated','tick','attempt_ended','probe_finished'])
                self.assertIn('123.45',events(p)[2][1])
            finally:w.close()
    def test_backpressure_no_finish(self):
        entered=Event();release=Event()
        class Slow(TickJournal):
            def ticks(self,rows):
                entered.set();release.wait(3);super().ticks(rows)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ticks.db';w=AsyncTickWriter(p,max_rows=3,factory=Slow)
            try:
                w.lifecycle(1,'attempt_started');w.lifecycle(1,'authenticated');w.ticks([tick()])
                self.assertTrue(entered.wait(2))
                w.ticks([tick(),tick()])
                with self.assertRaisesRegex(WriterError,'backpressure'):w.ticks([tick()])
                with self.assertRaises(WriterError):w.finish(1)
            finally:release.set();w.close()
            self.assertFalse(w.metrics()['complete'])
            self.assertEqual(w.metrics()['error'],'writer_backpressure')
            self.assertNotIn('probe_finished',[k for k,_ in events(p)])
    def test_writer_error_propagates(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ticks.db';w=AsyncTickWriter(p)
            try:
                w.lifecycle(1,'attempt_started');w.lifecycle(1,'authenticated')
                w.ticks([{**tick(),'ltp':'NaN'}])
                with self.assertRaises(WriterError):
                    w.lifecycle(1,'attempt_ended');w.finish(1)
                self.assertFalse(w.metrics()['complete'])
            finally:w.close()
            self.assertNotIn('probe_finished',[k for k,_ in events(p)])
    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ticks.db';p.write_text('original')
            with self.assertRaises(WriterError):AsyncTickWriter(p)
            self.assertEqual(p.read_text(),'original')
    def test_abort_without_finish(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ticks.db';w=AsyncTickWriter(p)
            w.lifecycle(1,'attempt_started');w.close()
            self.assertFalse(w.metrics()['complete'])
            self.assertNotIn('probe_finished',[k for k,_ in events(p)])
    def test_reconnect_order(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ticks.db';w=AsyncTickWriter(p)
            try:
                w.lifecycle(1,'attempt_started');w.lifecycle(1,'attempt_ended')
                w.lifecycle(2,'attempt_started');w.lifecycle(2,'authenticated');w.ticks([tick()])
                w.lifecycle(2,'attempt_ended');w.finish(2)
                self.assertEqual(len(events(p)),7)
            finally:w.close()
