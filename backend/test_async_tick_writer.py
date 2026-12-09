import sqlite3
import tempfile
import unittest
from pathlib import Path
from threading import Event, Thread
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

    def test_finish_seals_queue_at_the_same_instant_as_the_marker(self):
        queued=Event();release=Event()
        class PausedFinish(AsyncTickWriter):
            def _submit(self,kind,payload,n):
                super()._submit(kind,payload,n)
                if kind=="finish":
                    queued.set()
                    if not release.wait(3):raise RuntimeError("fixture finish wait timeout")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ticks.db";writer=PausedFinish(p)
            errors=[]
            def finish():
                try:writer.finish(1)
                except Exception as exc:errors.append(exc)
            writer.lifecycle(1,"attempt_started");writer.lifecycle(1,"authenticated")
            writer.ticks([tick()])
            writer.lifecycle(1,"attempt_ended")
            thread=Thread(target=finish);thread.start()
            try:
                self.assertTrue(queued.wait(2))
                with self.assertRaisesRegex(WriterError,"writer_closed"):
                    writer.ticks([tick()])
            finally:
                release.set()
                thread.join(3)
                writer.close()
            self.assertFalse(errors)
            self.assertFalse(thread.is_alive())
            self.assertTrue(writer.metrics()["complete"])
            self.assertEqual(writer.metrics()["pending_events"],0)
            self.assertEqual([k for k,_ in events(p)],[
                "attempt_started","authenticated","tick","attempt_ended","probe_finished"])

    def test_invalid_wait_is_rejected_without_closing_writer(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ticks.db";writer=AsyncTickWriter(p)
            try:
                with self.assertRaisesRegex(ValueError,"invalid writer timeout"):
                    writer.close(timeout=-1)
                self.assertIsNone(writer.metrics()["error"])
                for timeout in (True,float("nan"),float("inf"),61):
                    with self.subTest(timeout=timeout),self.assertRaisesRegex(ValueError,"invalid writer timeout"):
                        writer.finish(1,timeout=timeout)
                    self.assertIsNone(writer.metrics()["error"])
                writer.lifecycle(1,"attempt_started");writer.lifecycle(1,"attempt_ended")
                writer.finish(1)
                self.assertTrue(writer.metrics()["complete"])
            finally:writer.close()

    def test_nonblocking_finish_timeout_discards_uncommitted_terminal_marker(self):
        entered=Event()
        release=Event()
        class BlockedTick(TickJournal):
            def ticks(self,rows):
                entered.set()
                if not release.wait(3):raise RuntimeError("fixture write wait timeout")
                super().ticks(rows)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ticks.db"
            writer=AsyncTickWriter(p,factory=BlockedTick)
            try:
                writer.lifecycle(1,"attempt_started")
                writer.lifecycle(1,"authenticated")
                writer.ticks([tick()])
                self.assertTrue(entered.wait(2))
                writer.lifecycle(1,"attempt_ended")
                with self.assertRaisesRegex(WriterError,"writer_finish_timeout"):
                    writer.finish(1,timeout=0)
                with self.assertRaisesRegex(WriterError,"writer_finish_timeout"):
                    writer.ticks([tick()])
                self.assertFalse(writer.metrics()["complete"])
            finally:
                release.set()
                writer.close()
            self.assertEqual(writer.metrics()["pending_events"],0)
            self.assertFalse(writer.metrics()["execution_eligible"])
            self.assertEqual([kind for kind,_ in events(p)],["attempt_started","authenticated","tick"])
