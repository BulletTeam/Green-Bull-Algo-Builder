"""Bounded server-owned recovery of saved Live references and Paper checkpoints.

No order mutations, no browser sessions, no secret storage, no implicit provider
fallback. Explicit service configuration enables this worker; all existing
Live execution gates remain unchanged. PostgreSQL is the durable source.
"""
from datetime import datetime,timezone
from threading import Event,Thread
from uuid import UUID
from sqlalchemy import text
from desk_auth import Denied
from groww_paper_candles import IST
from .pg_order_lifecycle import next_pending_live_attempt


class LiveReconciliation:
    def __init__(self,auth,*,interval=60,clock=None,owner_page=None,reconcile_live=True,recover_paper=False):
        if type(interval) is not int or not 30<=interval<=3600:
            raise ValueError("invalid reconciliation interval")
        self.auth=auth
        self.interval=interval
        self.clock=clock or (lambda:datetime.now(timezone.utc))
        self.owner_page=owner_page or self._active_page
        if type(reconcile_live) is not bool or type(recover_paper) is not bool or not (reconcile_live or recover_paper):
            raise ValueError("invalid recovery configuration")
        self.reconcile_live,self.recover_paper=reconcile_live,recover_paper
        self.owner_cursor=None
        self.paper_cursor=None
        self.attempt_cursors={}
        self.paper_run_cursors={}
        self.paper_day=None
        self.day=None
        self.stop=Event()
        self.thread=None

    def _active_page(self,after):
        with self.auth.identity.transaction() as c:
            return list(c.execute(text("""SELECT uid FROM gb_identity.users
                WHERE active AND (CAST(:after AS uuid) IS NULL OR uid>CAST(:after AS uuid))
                ORDER BY uid LIMIT 16"""),dict(after=after)).scalars())

    def cycle(self):
        """At most 16 scoped owner reads and one provider observation.

        Rotate owners and attempts, including failures; no immediate retry of
        the same reference, no locks or identity transactions during I/O.
        """
        now=self.clock()
        if not isinstance(now,datetime) or now.tzinfo is None:
            raise ValueError("timezone-aware reconciliation clock required")
        day=now.astimezone(IST).date()
        if day!=self.day:
            self.day=day;self.attempt_cursors.clear();self.owner_cursor=None
        owners=self.owner_page(self.owner_cursor)
        if not owners and self.owner_cursor is not None:
            self.owner_cursor=None
            owners=self.owner_page(None)
        if len(owners)>16 or any(not isinstance(u,UUID) for u in owners):
            raise ValueError("invalid reconciliation owner page")
        for owner in owners:
            if self.stop.is_set():return "stopped"
            self.owner_cursor=owner
            try:
                with self.auth.paper_worker_workspace(owner) as c:
                    item=next_pending_live_attempt(c,owner,day,self.attempt_cursors.get(owner))
            except Denied:
                continue
            if item is None:continue
            # Bound process-only cursors; database stays authoritative.
            if len(self.attempt_cursors)>=1024 and owner not in self.attempt_cursors:
                self.attempt_cursors.pop(next(iter(self.attempt_cursors)))
            self.attempt_cursors[owner]=item["attempt_id"]
            if self.stop.is_set():return "stopped"
            try:
                self.auth.reconcile_saved_live_attempt(owner,item["run_id"],item["attempt_id"])
            except (Denied,ValueError):
                return "unavailable"
            return "observed"
        return "idle"

    def paper_cycle(self):
        """At most one expired Paper run per cycle. Existing evaluator performs
        all same-day, dataset digest, exact route, gap and CAS checks."""
        from gb_backend.strategy.pg_paper_checkpoints import next_expired_paper_run
        now=self.clock()
        if not isinstance(now,datetime) or now.utcoffset() is None:
            raise ValueError("timezone-aware recovery clock required")
        day=now.astimezone(IST).date()
        if day!=self.paper_day:
            self.paper_day=day;self.paper_run_cursors.clear();self.paper_cursor=None
        owners=self.owner_page(self.paper_cursor)
        if not owners and self.paper_cursor is not None:
            self.paper_cursor=None
            owners=self.owner_page(None)
        if len(owners)>16 or any(not isinstance(u,UUID) for u in owners):
            raise ValueError("invalid recovery owner page")
        for owner in owners:
            if self.stop.is_set():return "stopped"
            self.paper_cursor=owner
            try:
                with self.auth.paper_worker_workspace(owner) as c:
                    item=next_expired_paper_run(c,owner,day,self.paper_run_cursors.get(owner))
            except Denied:
                continue
            if item is None:continue
            # Advance even on failure: one unavailable pinned broker or
            # dataset must not starve the owner's other expired workers.
            if len(self.paper_run_cursors)>=1024 and owner not in self.paper_run_cursors:
                self.paper_run_cursors.pop(next(iter(self.paper_run_cursors)))
            self.paper_run_cursors[owner]=item["run_id"]
            if self.stop.is_set():return "stopped"
            try:self.auth.recover_saved_paper_run(owner,item["run_id"],item["version"])
            except (Denied,ValueError):return "unavailable"
            return "recovered"
        return "idle"

    def _loop(self):
        import logging
        logger=logging.getLogger(__name__)
        paper_turn=False
        while not self.stop.is_set():
            try:
                if self.recover_paper and (paper_turn or not self.reconcile_live):
                    self.paper_cycle()
                elif self.reconcile_live:
                    self.cycle()
            except Exception:
                # Never log credentials, owner IDs, raw broker errors or terms.
                logger.warning("Server recovery cycle unavailable")
            paper_turn=not paper_turn
            self.stop.wait(self.interval)

    def start(self):
        if self.thread is not None or self.stop.is_set():
            raise ValueError("reconciliation worker already used")
        self.thread=Thread(target=self._loop,name="gb-live-reconciliation",daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread is not None:self.thread.join()
