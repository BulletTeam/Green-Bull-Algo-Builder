"""Bounded process-local Kotak read-only sessions; no disk persistence."""
from dataclasses import dataclass, replace
import time
from threading import Lock
from desk_auth import Denied,digest
from hashlib import sha256
from types import MappingProxyType
from uuid import UUID

TTL=900
COOLDOWN=30
CAPACITY=16
RENEW_GRACE=120

@dataclass(repr=False)
class Entry:
    owner: object
    credential: bytes
    base: str
    headers: dict
    expires: float
    next_fetch: float
    account_verified: bool = False

@dataclass(frozen=True,repr=False)
class VerifiedWorkerLease:
    """Short-lived session copy for a trusted host, not an execution permit."""
    base: str
    headers: MappingProxyType
    expires: float
    _entry: Entry

class KotakSessions:
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.lock=Lock()
        self.entries={}
        # Expired automatic-session markers contain no broker session material.
        self.expired_auto={}

    def key(self,token,account):
        return digest(token),account

    def auto_key(self,owner,account):
        return ("auto",owner),account

    def prune(self,now):
        for k,(_,deadline) in list(self.expired_auto.items()):
            if deadline<=now:del self.expired_auto[k]
        for k,v in list(self.entries.items()):
            if v.expires<=now:
                del self.entries[k]
                if k==self.auto_key(v.owner,k[1]) and now<v.expires+RENEW_GRACE:
                    self.expired_auto[k]=(v.credential,v.expires+RENEW_GRACE)
        while len(self.expired_auto)>CAPACITY:
            del self.expired_auto[min(self.expired_auto,key=lambda k:self.expired_auto[k][1])]

    def claim_expired_auto(self,owner,account,envelope):
        """Consume exactly one expiry marker. Never renew a revoked session."""
        with self.lock:
            self.prune(self.clock())
            k=self.auto_key(owner,account)
            if k in self.entries:return False
            marker=self.expired_auto.pop(k,None)
            return marker is not None and marker[0]==sha256(envelope).digest()

    def put(self,token,account,owner,envelope,base,headers,*,auto=False,account_verified=False):
        with self.lock:
            now=self.clock()
            self.prune(now)
            k=self.auto_key(owner,account) if auto else self.key(token,account)
            self.entries.pop(k,None)
            self.expired_auto.pop(self.auto_key(owner,account),None)
            if len(self.entries)>=CAPACITY:
                del self.entries[min(self.entries,key=lambda x:self.entries[x].expires)]
            self.entries[k]=Entry(owner,sha256(envelope).digest(),base,dict(headers),now+TTL,now+COOLDOWN,
                                  account_verified is True)

    def auto_remaining(self,owner,account,envelope):
        status=self.auto_status(owner,account,envelope)
        return None if status is None else status[0]

    def auto_status(self,owner,account,envelope):
        """Only lifetime and identity evidence; never return session material."""
        with self.lock:
            now=self.clock()
            self.prune(now)
            k=self.auto_key(owner,account)
            v=self.entries.get(k)
            if v is None:
                marker=self.expired_auto.get(k)
                if marker and marker[0]!=sha256(envelope).digest():self.expired_auto.pop(k,None)
                return None
            if v.credential!=sha256(envelope).digest():
                del self.entries[k]
                return None
            return max(0,int(v.expires-now)),v.account_verified

    def take(self,token,account,owner,envelope):
        with self.lock:
            now=self.clock()
            self.prune(now)
            k=self.key(token,account)
            if k not in self.entries:k=self.auto_key(owner,account)
            v=self.entries.get(k)
            if not v or v.owner!=owner:
                raise Denied("kotak_session_required")
            if v.credential!=sha256(envelope).digest():
                self.entries.pop(k,None)
                raise Denied("kotak_session_required")
            if now<v.next_fetch:raise Denied("rate_limited")
            v.next_fetch=now+COOLDOWN
            # Return an isolated lease. Caller mutation cannot alter cached headers.
            lease=replace(v,headers=dict(v.headers))
            lease._entry=v
            return lease

    def _verified_worker_entry(self,owner,account,envelope):
        if not isinstance(owner,UUID) or not isinstance(account,UUID) or not isinstance(envelope,bytes):
            raise Denied("kotak_session_required")
        v=self.entries.get(self.auto_key(owner,account))
        if (v is None or v.owner!=owner or v.credential!=sha256(envelope).digest()
                or v.account_verified is not True):
            raise Denied("kotak_session_required")
        return v

    def borrow_verified_worker(self,owner,account,envelope):
        """Host-only: borrow an already verified opt-in auto session.

        Does not log in, extend expiry, fall back to a browser session or
        grant live authorization. Use the shared fetch lock around broker I/O.
        Recheck the lease and current profile after a read and immediately
        before any independently authorized mutation.
        """
        with self.lock:
            now=self.clock()
            self.prune(now)
            v=self._verified_worker_entry(owner,account,envelope)
            if now<v.next_fetch:raise Denied("rate_limited")
            v.next_fetch=now+COOLDOWN
            return VerifiedWorkerLease(v.base,MappingProxyType(dict(v.headers)),v.expires,v)

    def verified_worker_valid(self,owner,account,envelope,lease):
        """Reject discarded, superseded, expired or rotated session leases."""
        if not isinstance(lease,VerifiedWorkerLease):return False
        with self.lock:
            self.prune(self.clock())
            try:return self._verified_worker_entry(owner,account,envelope) is lease._entry
            except Denied:return False

    def valid(self,token,account,entry):
        with self.lock:
            self.prune(self.clock())
            original=getattr(entry,"_entry",None)
            return original is not None and (self.entries.get(self.key(token,account)) is original or
                    self.entries.get(self.auto_key(original.owner,account)) is original)

    def discard(self,token=None,account=None,owner=None):
        with self.lock:
            self.prune(self.clock())
            hashed=digest(token) if token is not None else None
            for k,v in list(self.entries.items()):
                if (hashed is None or k[0]==hashed) and (account is None or k[1]==account) and (owner is None or v.owner==owner):
                    del self.entries[k]
            if hashed is None:
                for k in list(self.expired_auto):
                    if (account is None or k[1]==account) and (owner is None or k[0][1]==owner):
                        del self.expired_auto[k]
