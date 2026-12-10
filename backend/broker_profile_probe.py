"""Read-only broker probe; accepts a token through stdin, returns status only."""
import datetime as dt
import sys
import re
from zoneinfo import ZoneInfo
from deploy_check import sample_days, dhan_probe, upstox_probe


def probe(broker, token, requests, today):
    if (broker not in ('upstox','dhan') or not isinstance(token,str) or not 1<=len(token)<=16384
            or any(not 33<=ord(ch)<=126 for ch in token)): return 'probe_failed'
    try:
        lo,hi=sample_days(today)
        status={'upstox':upstox_probe,'dhan':dhan_probe}[broker](requests,token,lo,hi)
        if isinstance(status,str) and re.fullmatch(r'(?:ok:[1-9][0-9]{0,6}|http_[1-5][0-9]{2}|empty|invalid_response)',status):return status
        return 'probe_failed'
    except Exception: return 'probe_failed'


def account_probe(broker,token,expected_account,session):
    """Separate account identity evidence from historical data access.
    Never reports execution readiness or includes a token/account ID.
    """
    from gb_backend.brokers.common.native_execution import NativeExecution
    if broker not in ("dhan","upstox"):return "probe_failed"
    try:
        if NativeExecution(broker,session,expected_account,token=token).verify() is True:
            return "account_verified_read_only"
    except Exception:
        pass
    return "account_verification_failed"

def main():
    import requests
    if len(sys.argv)!=2: return 2
    with requests.Session() as session:
        session.trust_env=False
        status=probe(sys.argv[1],sys.stdin.read(16385).strip(),session,dt.datetime.now(ZoneInfo('Asia/Kolkata')).date())
    print(status)
    return 0 if status.startswith('ok:') else 1

if __name__=='__main__': raise SystemExit(main())
