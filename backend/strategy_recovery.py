"""Local paper-strategy lifecycle checkpoints. Never starts a strategy or routes orders."""
import os
import re
import sqlite3
import fcntl
from pathlib import Path
from uuid import UUID, uuid4


class RecoveryError(RuntimeError):
    pass


def _uid(value):
    if not isinstance(value, UUID):
        raise ValueError('UUID required')
    return str(value)


def _revision(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('strategy revision digest required')
    return value


class StrategyRecovery:
    """Single supervisor, private local directory, paper-only, trusted callers.

    A cursor is a committed replay position, not proof of a broker fill or a
    complete strategy snapshot. Persist only identifiers and integer progress.
    """
    def __init__(self, directory):
        path = Path(directory)
        if path.is_symlink() or not path.is_dir() or path.stat().st_mode & 0o077:
            raise PermissionError('private directory required')
        self.fd = os.open(path / 'strategy.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        self.db = None
        try:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RecoveryError('supervisor already active') from None
            dbpath = path / 'strategy.db'
            fd = os.open(dbpath, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                if os.fstat(fd).st_mode & 0o077:
                    raise PermissionError('private database required')
            finally:
                os.close(fd)
            self.db = sqlite3.connect(dbpath, timeout=2)
            self.db.row_factory = sqlite3.Row
            self.db.execute('PRAGMA synchronous=FULL')
            with self.db:
                self.db.execute('''CREATE TABLE IF NOT EXISTS runs (
                    owner TEXT NOT NULL, run_id TEXT NOT NULL, strategy_id TEXT NOT NULL,
                    revision TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN
                    ('ready','running','recovery_required','stopped','finished')),
                    lease TEXT, cursor INTEGER NOT NULL DEFAULT 0 CHECK(cursor>=0),
                    version INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY(owner,run_id))''')
                self.db.execute("UPDATE runs SET state='recovery_required',lease=NULL,version=version+1 WHERE state='running'")
        except BaseException:
            self.close(); raise

    def create(self, owner, run_id, strategy_id, revision):
        key = (_uid(owner), _uid(run_id), _uid(strategy_id), _revision(revision))
        with self.db:
            self.db.execute("INSERT INTO runs(owner,run_id,strategy_id,revision,state) VALUES(?,?,?,?,'ready')", key)
        return self.status(owner, run_id)

    def status(self, owner, run_id):
        row = self.db.execute('SELECT owner,run_id,strategy_id,revision,state,cursor,version FROM runs WHERE owner=? AND run_id=?',
                              (_uid(owner), _uid(run_id))).fetchone()
        return {**dict(row), 'mode':'paper', 'live_orders_enabled':False} if row else None

    def claim(self, owner, run_id, revision, *, recover=False, expected_version):
        """Explicit claim; caller must restore/reconcile paper state before recover=True."""
        if type(recover) is not bool or type(expected_version) is not int or expected_version < 0:
            raise ValueError('invalid claim')
        lease = uuid4()
        state = 'recovery_required' if recover else 'ready'
        with self.db:
            result = self.db.execute("UPDATE runs SET state='running',lease=?,version=version+1 WHERE owner=? AND run_id=? AND revision=? AND state=? AND version=?",
                (str(lease), _uid(owner), _uid(run_id), _revision(revision), state, expected_version))
            if result.rowcount != 1:
                raise RecoveryError('claim denied')
        return lease

    def checkpoint(self, owner, run_id, lease, cursor):
        if type(cursor) is not int or not 0 <= cursor <= 2**63-1:
            raise ValueError('invalid cursor')
        with self.db:
            result = self.db.execute("UPDATE runs SET cursor=?,version=version+1 WHERE owner=? AND run_id=? AND lease=? AND state='running' AND cursor<=?",
                (cursor, _uid(owner), _uid(run_id), _uid(lease), cursor))
            if result.rowcount != 1:
                raise RecoveryError('checkpoint denied')
        return self.status(owner, run_id)

    def finish(self, owner, run_id, lease, *, stopped=False):
        if type(stopped) is not bool:
            raise ValueError('invalid outcome')
        with self.db:
            result = self.db.execute("UPDATE runs SET state=?,lease=NULL,version=version+1 WHERE owner=? AND run_id=? AND lease=? AND state='running'",
                ('stopped' if stopped else 'finished', _uid(owner), _uid(run_id), _uid(lease)))
            if result.rowcount != 1:
                raise RecoveryError('finish denied')
        return self.status(owner, run_id)

    def close(self):
        try:
            if self.db is not None:
                self.db.close(); self.db = None
        finally:
            if self.fd is not None:
                os.close(self.fd); self.fd = None

    def __enter__(self): return self
    def __exit__(self, *_): self.close()
