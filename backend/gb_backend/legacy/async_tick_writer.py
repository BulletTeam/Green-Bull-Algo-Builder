"""Bounded single-producer diagnostic writer; SQLite is owned by its worker."""
from collections import deque
from math import isfinite
from copy import deepcopy
from threading import Condition, Event, Thread
from tick_journal import TickJournal, MAX_BATCH


class WriterError(RuntimeError):
    pass


class AsyncTickWriter:
    def __init__(self, path, *, max_rows=4096, max_commands=64, factory=TickJournal):
        if type(max_rows) is not int or not 1 <= max_rows <= 16384:
            raise ValueError('invalid row limit')
        if type(max_commands) is not int or not 1 <= max_commands <= 256:
            raise ValueError('invalid command limit')
        self._cv = Condition()
        self._ready = Event()
        self._queue = deque()
        self._pending = 0
        self._high_water = 0
        self._max_rows = max_rows
        self._max_commands = max_commands
        self._error = None
        self._closing = False
        self._complete = False
        self._written = 0
        self._thread = Thread(target=self._run, args=(path, factory), daemon=True)
        self._thread.start()
        if not self._ready.wait(5):
            self._fail('writer_start_timeout')
            raise WriterError('writer_start_timeout')
        self.check()

    def _fail_locked(self, code):
        if self._error is None:
            self._error = code
        self._pending -= sum(n for _, _, n in self._queue)
        self._queue.clear()
        self._closing = True
        self._cv.notify_all()

    def _fail(self, code):
        with self._cv:
            self._fail_locked(code)

    def check(self):
        with self._cv:
            if self._error:
                raise WriterError(self._error)

    def _submit(self, kind, payload, n):
        with self._cv:
            if self._error:
                raise WriterError(self._error)
            if self._closing:
                raise WriterError('writer_closed')
            if len(self._queue) >= self._max_commands or self._pending + n > self._max_rows:
                self._fail_locked('writer_backpressure')
                raise WriterError('writer_backpressure')
            self._queue.append((kind, payload, n))
            # Seal under the same condition lock as enqueue. A producer must
            # never append events after the terminal lifecycle command.
            if kind == 'finish':self._closing = True
            self._pending += n
            self._high_water = max(self._high_water, self._pending)
            self._cv.notify()

    def lifecycle(self, attempt, state):
        if state == 'probe_finished':
            raise ValueError('use finish()')
        self._submit('lifecycle', (attempt, state), 1)

    def ticks(self, rows):
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_BATCH:
            self._fail('invalid_tick_batch')
            raise WriterError('invalid_tick_batch')
        # Internal validated decoder output only, copied before ownership transfer.
        if len(rows) > self._max_rows:
            self._fail('writer_backpressure')
            raise WriterError('writer_backpressure')
        self._submit('ticks', deepcopy(rows), len(rows))

    def _run(self, path, factory):
        journal = None
        try:
            journal = factory(path)
            self._ready.set()
            while True:
                with self._cv:
                    self._cv.wait_for(lambda: self._queue or self._closing)
                    if self._error or not self._queue:
                        break
                    kind, payload, n = self._queue.popleft()
                try:
                    if kind == 'ticks':
                        journal.ticks(payload)
                    else:
                        journal.lifecycle(*payload)
                    with self._cv:
                        self._written += n
                finally:
                    with self._cv:
                        self._pending -= n
                if kind == 'finish':
                    break
        except Exception:
            self._fail('writer_io_or_validation_failure')
        finally:
            if journal is not None:
                try:
                    journal.close()
                except Exception:
                    self._fail('writer_close_failure')
            self._ready.set()

    def finish(self, attempt, timeout=10):
        if type(timeout) not in (int,float) or not isfinite(timeout) or not 0<timeout<=60:
            raise ValueError('invalid finish timeout')
        self._submit('finish', (attempt, 'probe_finished'), 1)
        self._thread.join(timeout)
        if self._thread.is_alive():
            self._fail('writer_finish_timeout')
        with self._cv:
            if self._error:raise WriterError(self._error)
            if self._pending or self._queue:
                self._fail_locked('writer_incomplete_finish')
                raise WriterError(self._error)
            self._complete = True

    def close(self, timeout=10):
        if type(timeout) not in (int,float) or not isfinite(timeout) or not 0<timeout<=60:
            raise ValueError('invalid close timeout')
        # Abort is never a normal finish; an in-flight transaction may still commit.
        with self._cv:
            if not self._complete:
                self._fail_locked('writer_aborted')
        self._thread.join(timeout)

    def metrics(self):
        with self._cv:
            return {'pending_events': self._pending, 'high_water_events': self._high_water,
                    'committed_events': self._written, 'complete': self._complete,
                    'error': self._error, 'execution_eligible': False}
