"""Encrypted Groww session on the owner's existing PostgreSQL credential row."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256

from broker_session_policy import groww_deadline
from credential_vault import seal, unseal


def _access(value):
    return isinstance(value,str) and 1<=len(value)<=16384 and all(33<=ord(x)<=126 for x in value)

def _aware(value):
    return isinstance(value,datetime) and value.utcoffset() is not None


@dataclass(frozen=True)
class IssuedSession:
    verified_at: datetime
    expires_at: datetime
    access: str = field(repr=False)


class GrowwSessionCache:
    def __init__(self, key, clock=lambda: datetime.now(timezone.utc)):
        self.key = key
        self.clock = clock

    def revision(self, envelope):
        return sha256(envelope).hexdigest()

    def scope(self, owner, account, envelope):
        return f"groww-issued-session:{owner}:{account}:{self.revision(envelope)}"

    def encode(self, owner, account, envelope, access, expiry):
        now = self.clock()
        deadline = groww_deadline(now, expiry)
        if self.key is None or deadline is None or not _access(access):
            return None
        return seal(self.key, self.scope(owner, account, envelope), {
            "access": access, "verified": now.isoformat(), "expires": deadline.isoformat(),
        })

    def read(self, owner, account, envelope, ciphertext):
        if self.key is None or ciphertext is None:
            return None
        try:
            data = unseal(self.key, self.scope(owner, account, envelope), bytes(ciphertext))
            if not isinstance(data,dict) or set(data)!={"access","verified","expires"} or not _access(data["access"]):return None
            start = datetime.fromisoformat(data["verified"])
            end = datetime.fromisoformat(data["expires"])
            now=self.clock()
            if not all(_aware(x) for x in (start,end,now)):return None
            if groww_deadline(start,data["expires"])!=end:return None
            if start <= now < end:
                return IssuedSession(start, end, data["access"])
        except (ValueError, TypeError, KeyError):
            pass
        return None
