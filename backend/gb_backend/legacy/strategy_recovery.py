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
            if self.db.execute('PRAGMA quick_check(1)').fetchone()[0]!='ok':
                raise RecoveryError('checkpoint integrity unavailable')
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
            self.db.execute("INSERT INTO runs(owner,run_id,strategy_id,revision,state) VALUES(?,?,?,?,'ready') ON CONFLICT(owner,run_id) DO NOTHING", key)
            row=self.status(owner,run_id)
            if (row["strategy_id"],row["revision"])!=key[2:]:
                raise RecoveryError("run identity conflict")
        return row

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

    def recovery_plan(self,owner,run_id,evidence):
        """Assess a bounded paper resume without changing disk or starting work."""
        base=dict(mode="paper",live_orders_enabled=False,eligible=False)
        row=self.status(owner,run_id)
        if row is None or row["state"]!="recovery_required":
            return dict(base,state="not_recoverable")
        if (not isinstance(evidence,dict) or evidence.get("mode")!="paper"
                or evidence.get("dependencies_healthy") is not True
                or evidence.get("checkpoint_verified") is not True
                or evidence.get("pending_execution") is not False):
            return dict(base,state="recovery_evidence_unavailable")
        keys=("owner","run_id","revision","cursor","version")
        if (any(evidence.get(k)!=row[k] for k in keys)
                or any(type(evidence.get(k)) is not int for k in ("cursor","version"))):
            return dict(base,state="recovery_checkpoint_changed")
        failures=evidence.get("failure_count")
        if type(failures) is not int or not 0<=failures<3:
            return dict(base,state="retry_budget_exhausted")
        return dict(base,state="resume_verified_checkpoint",eligible=True,cursor=row["cursor"],
                    version=row["version"],revision=row["revision"])

    def resume_verified(self,owner,run_id,evidence):
        plan=self.recovery_plan(owner,run_id,evidence)
        if not plan["eligible"]:
            raise RecoveryError(plan["state"])
        # The actual claim performs a version CAS and issues a fresh lease.
        return self.claim(owner,run_id,plan["revision"],recover=True,expected_version=plan["version"])

    def checkpoint(self, owner, run_id, lease, cursor, *, expected_version=None):
        if type(cursor) is not int or not 0 <= cursor <= 2**63-1:
            raise ValueError('invalid cursor')
        if expected_version is not None and (type(expected_version) is not int or expected_version<0):
            raise ValueError('invalid checkpoint version')
        scope=(_uid(owner),_uid(run_id),_uid(lease))
        with self.db:
            r=self.db.execute("SELECT cursor,version FROM runs WHERE owner=? AND run_id=? AND lease=? AND state='running'",scope).fetchone()
            if r is None or r["cursor"]>cursor or (expected_version is not None and r["version"]!=expected_version):
                raise RecoveryError('checkpoint denied')
            if r["cursor"]==cursor:
                return self.status(owner,run_id)
            result = self.db.execute("UPDATE runs SET cursor=?,version=version+1 WHERE owner=? AND run_id=? AND lease=? AND state='running' AND version=?",
                (cursor,*scope,r["version"]))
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
