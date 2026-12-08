"""Read-only executor IP matching for Kotak; never verifies broker registration by itself."""
import datetime as dt
from hashlib import sha256
from hmac import compare_digest
import ipaddress
import re
from dataclasses import dataclass
from types import MappingProxyType
from zoneinfo import ZoneInfo

from kotak_readonly import NeoError, authenticate, base_url, request, secret

CLIENT_IP_URL="https://mis.kotaksecurities.com/login/1.0/get-client-ip"
IST=ZoneInfo("Asia/Kolkata")
MAX_PROBE_SECONDS=5


@dataclass(frozen=True,repr=False)
class ExecutorSession:
    """Host-private authenticated session and local egress evidence."""
    base: str
    headers: MappingProxyType
    _session: object
    _registered: ipaddress.IPv4Address
    _day: dt.date
    _consumer_digest: bytes
    _account_digest: bytes


def _account_fingerprint(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9]{1,64}",value):
        raise NeoError("kotak_executor_account_unverified")
    return sha256(value.encode("ascii")).digest()


def _public_ip(value):
    if not isinstance(value,str) or value!=value.strip() or len(value)>15:
        raise NeoError("kotak_unverified_public_ipv4")
    try:
        ip=ipaddress.IPv4Address(value)
    except ValueError:
        raise NeoError("kotak_unverified_public_ipv4") from None
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback:
        raise NeoError("kotak_unverified_public_ipv4")
    return ip


def _direct_session(session):
    if getattr(session,"trust_env",None) is not False or getattr(session,"proxies",None)!={}:
        raise NeoError("kotak_executor_transport_unverified")


def _aware(clock):
    now=clock()
    if not isinstance(now,dt.datetime) or now.utcoffset() is None:
        raise NeoError("kotak_executor_clock_unverified")
    return now


def _observe(session,consumer,headers,expected,clock):
    _direct_session(session)
    started=_aware(clock)
    raw=request(session,"GET",CLIENT_IP_URL,{"Authorization":secret(consumer),
        "Sid":secret(headers.get("Sid")),"Auth":secret(headers.get("Auth")),"Accept":"application/json"})
    finished=_aware(clock)
    if (not 0<=(finished-started).total_seconds()<=MAX_PROBE_SECONDS
            or finished.astimezone(IST).date()!=started.astimezone(IST).date()):
        raise NeoError("kotak_executor_probe_stale")
    rows=raw.get("data") if isinstance(raw,dict) else None
    if (not isinstance(rows,list) or len(rows)!=1 or not isinstance(rows[0],dict)
            or raw.get("status")!="success" or type(raw.get("stCode")) is not int or raw["stCode"]!=1000
            or raw.get("error") or raw.get("Error")):
        raise NeoError("kotak_executor_ip_unavailable")
    # The broker's example timestamp has no zone. Don't use it as clock proof.
    stamp=rows[0].get("time")
    if not isinstance(stamp,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d{1,6})?",stamp):
        raise NeoError("kotak_executor_ip_unavailable")
    try:dt.datetime.fromisoformat(stamp)
    except ValueError:raise NeoError("kotak_executor_ip_unavailable") from None
    if _public_ip(rows[0].get("ip"))!=expected:
        raise NeoError("kotak_executor_ip_mismatch")
    return finished.astimezone(IST).date()


def open_executor_session(session,consumer,mobile,ucc,totp,mpin,registered_ip,*,clock):
    """Open and probe from the same direct execution client, not a restored token.

    registered_ip is the trusted operator's deployment setting. This checks the
    egress Kotak sees against it, not whether Kotak saved it in its allowlist.
    """
    _direct_session(session)
    expected=_public_ip(registered_ip)
    consumer_hash=sha256(secret(consumer).encode('ascii')).digest()
    account_hash=_account_fingerprint(ucc)
    started=_aware(clock)
    base,headers,account_verified=authenticate(session,consumer,mobile,ucc,totp,mpin,with_account_proof=True)
    if account_verified is not True:raise NeoError("kotak_executor_account_unverified")
    day=_observe(session,consumer,headers,expected,clock)
    if (day!=started.astimezone(IST).date() or
            not 0<=(_aware(clock)-started).total_seconds()<=30):
        raise NeoError("kotak_executor_session_open_stale")
    return ExecutorSession(base_url(base),MappingProxyType(dict(headers)),session,expected,day,consumer_hash,account_hash)


def recheck_executor_egress(lease,session,consumer,registered_ip,*,clock):
    """Re-probe the same session and declared IP before any separate authorization."""
    if (not isinstance(lease,ExecutorSession) or lease._session is not session
            or lease._registered!=_public_ip(registered_ip)
            or not compare_digest(lease._consumer_digest,sha256(secret(consumer).encode('ascii')).digest())
            or lease._day!=_aware(clock).astimezone(IST).date()):
        raise NeoError("kotak_executor_session_reopen_required")
    if _observe(session,consumer,lease.headers,lease._registered,clock)!=lease._day:
        raise NeoError("kotak_executor_session_reopen_required")
    return {"configured_ip_matches":True,"session_opened_by_this_executor":True,
            "broker_whitelist_verified":False,"execution_eligible":False,"live_orders_enabled":False}


def recheck_bound_account_egress(lease,session,consumer,registered_ip,ucc,*,clock):
    """Compare the selected account before probing its exact executor session."""
    if (not isinstance(lease,ExecutorSession)
            or not compare_digest(lease._account_digest,_account_fingerprint(ucc))):
        raise NeoError("kotak_executor_account_changed")
    # Matching egress alone still never proves a saved allowlist entry or a
    # permission to send. The caller must establish those independently.
    return recheck_executor_egress(lease,session,consumer,registered_ip,clock=clock)
