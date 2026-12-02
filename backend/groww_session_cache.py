"""Process-local cache of broker-issued Groww sessions, not user passwords.
Only authenticated workspace callers may use it. All cached tokens are
encrypted, owner/account/credential-version bound, and never returned by HTTP.
"""
from datetime import datetime,timezone
from hashlib import sha256
from threading import Lock
from credential_vault import seal,unseal
from broker_session_policy import groww_deadline,Validity

class GrowwSessionCache:
    def __init__(self,key,clock=lambda:datetime.now(timezone.utc),capacity=128):
        self.key=key
        self.clock=clock
        self.capacity=capacity
        self.lock=Lock()
        self.items={}

    def revision(self,envelope):return sha256(envelope).hexdigest()

    def scope(self,owner,account,revision):
        return f"groww-issued-session:{owner}:{account}:{revision}"

    def _prune(self,now):
        for k,(v,_) in list(self.items.items()):
            if v.expires_at<=now:del self.items[k]

    def record(self,owner,account,envelope,access,expiry):
        now=self.clock()
        end=groww_deadline(now,expiry)
        if self.key is None or end is None:return False
        owner,account=str(owner),str(account)
        revision=self.revision(envelope)
        v=Validity(owner,account,"groww",revision,now,end)
        ciphertext=seal(self.key,self.scope(owner,account,revision),{"access_token":access})
        with self.lock:
            self._prune(now)
            k=(owner,account)
            if k not in self.items and len(self.items)>=self.capacity:return False
            self.items[k]=(v,ciphertext)
        return True

    def _lookup(self,owner,account,envelope):
        owner,account=str(owner),str(account)
        with self.lock:
            now=self.clock();self._prune(now)
            item=self.items.get((owner,account))
            if item and item[0].credential_revision==self.revision(envelope) and item[0].verified_at<=now:
                return item
        return None

    def status(self,owner,account,envelope):
        item=self._lookup(owner,account,envelope)
        return item[0] if item else None

    def access(self,owner,account,envelope):
        item=self._lookup(owner,account,envelope)
        if item is None:return None
        v,ciphertext=item
        return unseal(self.key,self.scope(v.owner,v.account,v.credential_revision),ciphertext)["access_token"]

    def discard(self,owner=None,account=None):
        with self.lock:
            for k in list(self.items):
                if (owner is None or k[0]==str(owner)) and (account is None or k[1]==str(account)):
                    del self.items[k]
