"""Bounded, single-process Upstox hosted authorization for private onboarding."""
from hashlib import sha256
import hmac
import json
import re
from secrets import token_urlsafe
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urlsplit

from ...security.credential_vault import read_private, unseal

AUTHORIZE = "https://api.upstox.com/v2/login/authorization/dialog"
TOKEN = "https://api.upstox.com/v2/login/authorization/token"
CALLBACK = "/api/workspace/brokers/upstox/callback"
STATE_TTL = 300
MAX_PENDING = 128


class OAuthDenied(ValueError):
    """A bounded reason, never provider response text or credentials."""


def _bounded(s, limit):
    return isinstance(s, str) and 0 < len(s) <= limit and all(32 < ord(c) < 127 for c in s)


def load_config(vault):
    try:
        key = read_private(vault.key_path)
        raw = read_private(vault.directory / "upstox-oauth.aes")
        return unseal(key, "upstox-hosted-oauth", raw)
    except (OSError, ValueError):
        raise OAuthDenied("upstox_oauth_not_configured") from None


class HostedOAuth:
    def __init__(self, config, origin, clock=monotonic):
        self.lock = Lock()
        self.pending = {}
        self.clock = clock
        if not isinstance(origin, str):
            raise OAuthDenied("upstox_oauth_not_configured")
        url = urlsplit(origin)
        if (not isinstance(config, dict) or set(config) != {"client_id","client_secret","redirect_uri"}
                or not _bounded(config["client_id"], 256) or not _bounded(config["client_secret"], 512)
                or url.scheme != "https" or not url.hostname or url.username is not None
                or origin != f"https://{url.netloc}" or config["redirect_uri"] != origin + CALLBACK):
            raise OAuthDenied("upstox_oauth_not_configured")
        self.config = dict(config)

    @staticmethod
    def _session(cookie):
        if not _bounded(cookie, 512):
            raise OAuthDenied("upstox_oauth_state_invalid")
        return sha256(cookie.encode("ascii")).digest()

    def begin(self, owner, cookie):
        # The caller has just independently authenticated an active owner.
        bound = self._session(cookie)
        now = self.clock()
        state = token_urlsafe(32)
        with self.lock:
            self.pending = {k:v for k,v in self.pending.items() if v[2] > now}
            if any(v[0]==owner and hmac.compare_digest(v[1],bound) for v in self.pending.values()):
                raise OAuthDenied("upstox_oauth_already_pending")
            if len(self.pending) >= MAX_PENDING:
                raise OAuthDenied("upstox_oauth_busy")
            self.pending[state] = (owner, bound, now + STATE_TTL)
        return AUTHORIZE + "?" + urlencode({"response_type":"code","client_id":self.config["client_id"],
            "redirect_uri":self.config["redirect_uri"],"state":state})

    def consume(self, owner, cookie, state):
        if not isinstance(state, str) or re.fullmatch(r"[A-Za-z0-9_-]{43}", state) is None:
            raise OAuthDenied("upstox_oauth_state_invalid")
        bound = self._session(cookie)
        with self.lock:
            record = self.pending.get(state)
            if record is None or record[0]!=owner or not hmac.compare_digest(record[1],bound):
                raise OAuthDenied("upstox_oauth_state_invalid")
            del self.pending[state]
        if record[2] <= self.clock():
            raise OAuthDenied("upstox_oauth_state_expired")

    def exchange(self, session, code):
        if not _bounded(code, 1024):
            raise OAuthDenied("upstox_oauth_code_invalid")
        try:
            with session.post(TOKEN, data=dict(self.config,code=code,grant_type="authorization_code"),
                headers={"Accept":"application/json","Content-Type":"application/x-www-form-urlencoded"},
                timeout=(3,6),allow_redirects=False,stream=True) as response:
                if response.status_code != 200:
                    raise OAuthDenied("upstox_oauth_exchange_rejected")
                body = response.raw.read(16385, decode_content=True)
                if len(body)>16384:
                    raise OAuthDenied("upstox_oauth_exchange_rejected")
                receipt = json.loads(body)
        except OAuthDenied:
            raise
        except Exception:
            raise OAuthDenied("upstox_oauth_exchange_unavailable") from None
        if not isinstance(receipt, dict):
            raise OAuthDenied("upstox_oauth_identity_unverified")
        uid = receipt.get("user_id")
        access = receipt.get("access_token")
        if (receipt.get("broker") != "UPSTOX" or receipt.get("is_active") is not True
                or not isinstance(uid,str) or re.fullmatch(r"[A-Z0-9][A-Z0-9_.-]{0,127}",uid) is None
                or not _bounded(access,4096)):
            raise OAuthDenied("upstox_oauth_identity_unverified")
        return uid, access
