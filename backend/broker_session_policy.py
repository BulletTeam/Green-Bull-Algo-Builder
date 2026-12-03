"""Broker validity policy, independent of the Green Bull sign-in session.
No credentials, network requests, or broker session material are handled here.
"""
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from threading import Lock

IST=timezone(timedelta(hours=5,minutes=30))
UTC=timezone.utc

def groww_deadline(now,expiry):
    """Conservative deadline: earlier of reported expiry and next 06:00 IST.
    Unrecognized/missing expiry cannot authorize reuse. A naive timestamp is
    interpreted as IST conservatively, not as a guaranteed broker timezone.
    """
    if not isinstance(now,datetime) or now.tzinfo is None:
        raise ValueError("aware current time required")
    try:
        if type(expiry) is int and 10**9 <= expiry < 10**10:
            exp=datetime.fromtimestamp(expiry, UTC)
        elif type(expiry) is int and 10**12 <= expiry < 10**13:
            seconds, millis = divmod(expiry, 1000)
            exp=datetime.fromtimestamp(seconds, UTC) + timedelta(milliseconds=millis)
        elif isinstance(expiry, str) and 1 <= len(expiry) <= 128:
            exp=datetime.fromisoformat(expiry.replace("Z","+00:00"))
            if exp.tzinfo is None:exp=exp.replace(tzinfo=IST)
        else:
            return None
    except (ValueError,OverflowError,OSError):return None
    local=now.astimezone(IST)
    cutoff=local.replace(hour=6,minute=0,second=0,microsecond=0)
    if cutoff<=local:cutoff+=timedelta(days=1)
    end=min(exp,cutoff).astimezone(UTC)
    return end if end>now else None

@dataclass(frozen=True)
class Validity:
    owner: str
    account: str
    provider: str
    credential_revision: str
    verified_at: datetime
    expires_at: datetime

class SessionValidity:
    """Bounded owner/account status metadata; never an authentication grant.
    Callers must separately validate the authenticated app user and actual
    broker-issued session. No session material is stored in this registry.
    """
    def __init__(self,capacity=256):
        if type(capacity) is not int or not 1<=capacity<=4096:raise ValueError("invalid capacity")
        self.capacity=capacity
        self.items={}
        self.lock=Lock()

    def _prune(self,now):
        for key,item in list(self.items.items()):
            if item.expires_at<=now:del self.items[key]

    def record(self,item,now):
        if not isinstance(item,Validity) or item.provider not in ("groww","kotak"):
            raise ValueError("invalid broker validity")
        if any(not isinstance(x,datetime) or x.tzinfo is None for x in (now,item.verified_at,item.expires_at)):
            raise ValueError("aware timestamps required")
        if not item.verified_at<=now<item.expires_at:
            raise ValueError("invalid validity interval")
        with self.lock:
            self._prune(now)
            key=(item.owner,item.account)
            if key not in self.items and len(self.items)>=self.capacity:
                raise ValueError("validity capacity reached")
            self.items[key]=item

    def get(self,owner,account,provider,revision,now):
        with self.lock:
            self._prune(now)
            item=self.items.get((owner,account))
            if item and item.provider==provider and item.credential_revision==revision and item.verified_at<=now:
                return item
            return None

    def discard(self,owner,account=None):
        with self.lock:
            for key in list(self.items):
                if key[0]==owner and (account is None or key[1]==account):del self.items[key]
