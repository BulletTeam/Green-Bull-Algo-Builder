"""Read-only broker probe; accepts a token through stdin, returns status only."""
import datetime as dt
import sys
from zoneinfo import ZoneInfo
from deploy_check import sample_days, dhan_probe, upstox_probe


def probe(broker, token, requests, today):
    if broker not in ('upstox','dhan') or not token or len(token)>16384: return 'probe_failed'
    try:
        lo,hi=sample_days(today)
        return {'upstox':upstox_probe,'dhan':dhan_probe}[broker](requests,token,lo,hi)
    except Exception: return 'probe_failed'


def main():
    import requests
    if len(sys.argv)!=2: return 2
    status=probe(sys.argv[1],sys.stdin.read(16385).strip(),requests,dt.datetime.now(ZoneInfo('Asia/Kolkata')).date())
    print(status)
    return 0 if status.startswith('ok:') else 1

if __name__=='__main__': raise SystemExit(main())
