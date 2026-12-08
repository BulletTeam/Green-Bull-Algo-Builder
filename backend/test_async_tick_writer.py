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

    def test_finish_seals_queue_before_returning_to_producer(self):
        from threading import Thread
        sealed=Event();release=Event()
        class InterleavedWriter(AsyncTickWriter):
            def _submit(self,kind,payload,n):
                super()._submit(kind,payload,n)
                if kind=="finish":
                    sealed.set()
                    if not release.wait(3):raise AssertionError("test interleave timeout")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ticks.db";w=InterleavedWriter(p)
            errors=[]
            def finish():
                try:w.finish(1)
                except Exception as exc:errors.append(exc)
            w.lifecycle(1,"attempt_started");w.lifecycle(1,"authenticated")
            w.ticks([tick()]);w.lifecycle(1,"attempt_ended")
            t=Thread(target=finish)
            t.start()
            try:
                self.assertTrue(sealed.wait(2))
                with self.assertRaisesRegex(WriterError,"writer_closed"):
                    w.ticks([tick()])
            finally:
                release.set();t.join(5);w.close()
            self.assertFalse(t.is_alive())
            self.assertEqual(errors,[])
            self.assertTrue(w.metrics()["complete"])
            self.assertEqual(w.metrics()["pending_events"],0)
            self.assertEqual([k for k,_ in events(p)],["attempt_started","authenticated","tick","attempt_ended","probe_finished"])

    def test_invalid_timeout_does_not_mutate_capture(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ticks.db";w=AsyncTickWriter(p)
            try:
                for timeout in (True,0,float("nan"),float("inf"),61):
                    with self.subTest(timeout=timeout),self.assertRaises(ValueError):
                        w.finish(1,timeout=timeout)
                w.lifecycle(1,"attempt_started");w.lifecycle(1,"attempt_ended")
                w.finish(1)
                self.assertTrue(w.metrics()["complete"])
            finally:w.close()
