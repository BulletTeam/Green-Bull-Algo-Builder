"""Bounded process-local Kotak read-only sessions; no disk persistence."""
from dataclasses import dataclass
import time
from threading import Lock
from desk_auth import Denied,digest
from hashlib import sha256

TTL=900
COOLDOWN=30
CAPACITY=16

@dataclass(repr=False)
class Entry:
    owner: object
    credential: bytes
    base: str
    headers: dict
    expires: float
    next_fetch: float

class KotakSessions:
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.lock=Lock()
        self.entries={}

    def key(self,token,account):
        return digest(token),account

    def auto_key(self,owner,account):
        return ("auto",owner),account

    def prune(self,now):
        for k,v in list(self.entries.items()):
            if v.expires<=now:del self.entries[k]

    def put(self,token,account,owner,envelope,base,headers,*,auto=False):
        with self.lock:
            now=self.clock()
            self.prune(now)
            k=self.auto_key(owner,account) if auto else self.key(token,account)
            self.entries.pop(k,None)
            if len(self.entries)>=CAPACITY:
                del self.entries[min(self.entries,key=lambda x:self.entries[x].expires)]
            self.entries[k]=Entry(owner,sha256(envelope).digest(),base,dict(headers),now+TTL,now+COOLDOWN)

    def auto_remaining(self,owner,account,envelope):
        """Status only, after caller authenticates owner and reads current envelope."""
        with self.lock:
            now=self.clock()
            self.prune(now)
            k=self.auto_key(owner,account)
            v=self.entries.get(k)
            if v is None:return None
            if v.credential!=sha256(envelope).digest():
                del self.entries[k]
                return None
            return max(0,int(v.expires-now))

    def take(self,token,account,owner,envelope):
        with self.lock:
            now=self.clock()
            self.prune(now)
            k=self.key(token,account)
            if k not in self.entries:k=self.auto_key(owner,account)
            v=self.entries.get(k)
            if not v or v.owner!=owner or v.credential!=sha256(envelope).digest():
                self.entries.pop(k,None)
                raise Denied("kotak_session_required")
            if now<v.next_fetch:raise Denied("rate_limited")
            v.next_fetch=now+COOLDOWN
            return v

    def valid(self,token,account,entry):
        with self.lock:
            self.prune(self.clock())
            return (self.entries.get(self.key(token,account)) is entry or
                    self.entries.get(self.auto_key(entry.owner,account)) is entry)

    def discard(self,token=None,account=None,owner=None):
        with self.lock:
            self.prune(self.clock())
            hashed=digest(token) if token is not None else None
            for k,v in list(self.entries.items()):
                if (hashed is None or k[0]==hashed) and (account is None or k[1]==account) and (owner is None or v.owner==owner):
                    del self.entries[k]
