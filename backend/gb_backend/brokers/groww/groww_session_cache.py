"""Encrypted Groww session on the owner's existing PostgreSQL credential row."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256

from broker_session_policy import groww_deadline
from credential_vault import seal, unseal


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
        if self.key is None or deadline is None:
            return None
        return seal(self.key, self.scope(owner, account, envelope), {
            "access": access, "verified": now.isoformat(), "expires": deadline.isoformat(),
        })

    def read(self, owner, account, envelope, ciphertext):
        if self.key is None or ciphertext is None:
            return None
        try:
            data = unseal(self.key, self.scope(owner, account, envelope), bytes(ciphertext))
            start = datetime.fromisoformat(data["verified"])
            end = datetime.fromisoformat(data["expires"])
            if start <= self.clock() < end:
                return IssuedSession(start, end, data["access"])
        except (ValueError, TypeError, KeyError):
            pass
        return None
