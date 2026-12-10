"""Read-only deployment checks; live probes are opt-in and never place orders."""
import argparse
import datetime as dt
import importlib
import hashlib
import hmac
import json
import math
import os
import shutil
import re
import ssl
import subprocess
import sqlite3
from contextlib import closing
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path(os.environ.get('GB_HOME', str(Path.home() / 'greenbull-data')))
RESERVE = 5_000_000_000
DBS = ('gb.db','gb_opt.db','gb_equity.db','gb_dhan.db','gb_shareholding.db','gb_normalized.db','gb_gaps.db')
MODULES = ('numpy','pandas','requests','yfinance','starlette','uvicorn')


def private_token(home, name, env=None):
    if env and os.environ.get(env): return os.environ[env].strip()
    p = home/name
    if not p.is_file(): raise ValueError('token missing')
    if p.stat().st_mode & 0o077: raise ValueError('token file permissions must be 600')
    token = p.read_text().strip()
    if not token: raise ValueError('token empty')
    return token


def integrity(home):
    result = {}
    for name in DBS:
        p = home/name
        if not p.is_file():
            result[name] = 'not_initialized'
            continue
        try:
            with closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro', uri=True, timeout=2)) as c:
                result[name] = 'ok' if c.execute('PRAGMA quick_check(1)').fetchone() == ('ok',) else 'corrupt'
        except sqlite3.Error: result[name] = 'unavailable'
    return result


def sample_days(today):
    return (today-dt.timedelta(days=7)).isoformat(), today.isoformat()


def valid_ohlc(values):
    if len(values)!=4 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0 for v in values): return False
    o,h,l,c = values
    return h>=max(o,l,c) and l<=min(o,c)


def dhan_probe(requests, token, lo, hi):
    body = dict(securityId='13',exchangeSegment='IDX_I',instrument='INDEX',expiryCode=0,oi=False,fromDate=lo,toDate=hi)
    r = requests.post('https://api.dhan.co/v2/charts/historical', json=body, headers={'access-token':token}, timeout=30, allow_redirects=False)
    if r.status_code!=200: return 'http_'+str(r.status_code)
    from dhan_ingest import decode
    rows=decode(r.json(),'historical',body,lo,hi)
    return 'ok:'+str(len(rows)) if rows else 'empty'


def upstox_probe(requests, token, lo, hi):
    from urllib.parse import quote
    key=quote('NSE_INDEX|Nifty 50',safe='')
    end=(dt.date.fromisoformat(hi)-dt.timedelta(days=1)).isoformat()
    url='https://api.upstox.com/v3/historical-candle/'+key+'/days/1/'+end+'/'+lo
    r=requests.get(url,headers={'Authorization':'Bearer '+token,'Accept':'application/json'},timeout=30,allow_redirects=False)
    if r.status_code!=200: return 'http_'+str(r.status_code)
    rows=r.json()['data']['candles']
    if not isinstance(rows,list) or any(not isinstance(x,list) or len(x)<6 or not lo<=str(x[0])[:10]<hi or not valid_ohlc(x[1:5]) for x in rows):
        return 'invalid_response'
    return 'ok:'+str(len(rows)) if rows else 'empty'


def live(home, requests, today):
    lo,hi=sample_days(today)
    out={}
    for name,file,env,probe in [('dhan','dhan_access_token.txt','DHAN_ACCESS_TOKEN',dhan_probe),('upstox','upstox_token.txt',None,upstox_probe)]:
        try: out[name]=probe(requests,private_token(home,file,env),lo,hi)
        except Exception as exc: out[name]='error:'+type(exc).__name__
    return out



def file_digest(path, expected):
    """Compare an existing artifact to out-of-band release evidence."""
    if path is None:
        return "not_provided"
    if not isinstance(expected,str) or not re.fullmatch(r"[0-9a-fA-F]{64}",expected):
        return "expected_hash_missing_or_invalid"
    try:
        digest=hashlib.sha256()
        with Path(path).open("rb") as f:
            for chunk in iter(lambda:f.read(1024*1024),b""):
                digest.update(chunk)
    except OSError:
        return "unavailable"
    return "hash_verified" if hmac.compare_digest(digest.hexdigest(),expected.lower()) else "hash_mismatch"


def apk_evidence(path, expected, signer):
    status=file_digest(path,expected)
    if status!="hash_verified":
        return status
    if not isinstance(signer,str) or not re.fullmatch(r"[0-9a-fA-F]{64}",signer):
        return "expected_signer_missing_or_invalid"
    verify=shutil.which("apksigner")
    if not verify:
        return "signer_tool_unavailable"
    try:
        r=subprocess.run([verify,"verify","--print-certs",str(Path(path).resolve())],
                         capture_output=True,text=True,check=False,timeout=30)
    except (OSError,subprocess.TimeoutExpired):
        return "signer_check_unavailable"
    if r.returncode:
        return "signature_invalid"
    matches=re.findall(r"(?im)^Signer #[0-9]+ certificate SHA-256 digest:\s*([0-9a-f]{64})\s*$",r.stdout)
    if len(matches)!=1 or not hmac.compare_digest(matches[0].lower(),signer.lower()):
        return "signer_mismatch"
    return "hash_and_pinned_signer_verified"


def tls_evidence(cert, key):
    """Check the local pair without enabling a listener or exporting secrets."""
    if cert is None or key is None:
        return "not_provided"
    try:
        p=Path(key)
        if p.is_symlink() or not p.is_file() or p.stat().st_mode & 0o077:
            return "key_permissions_invalid"
        from cryptography import x509
        certificate=x509.load_pem_x509_certificate(Path(cert).read_bytes())
        now=dt.datetime.now(dt.timezone.utc)
        if not certificate.not_valid_before_utc <= now < certificate.not_valid_after_utc:
            return "certificate_not_current"
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        # An encrypted key may need a separate operator procedure; do not
        # prompt for secrets in a deployment check.
        ctx.load_cert_chain(str(cert),str(key),password=lambda: "")
        return "local_pair_valid"
    except (OSError,ValueError,ImportError):
        return "certificate_or_key_unavailable"


def release_review(home, *, apk=None, apk_hash=None, signer_hash=None,
                   tls_cert=None, tls_key=None, backup=None, backup_hash=None):
    """Evidence only. Never deploy, restore, probe trading, repair, or certify."""
    checks=dict(apk=apk_evidence(apk,apk_hash,signer_hash),
                tls=tls_evidence(tls_cert,tls_key),backup=file_digest(backup,backup_hash),
                databases=integrity(home))
    owner_verify=["authorized_broker_account_and_market_hours","physical_android_and_termux",
                  "deployed_tls_chain_and_hostname","backup_restore_rehearsal","approved_release"]
    findings={k:v for k,v in checks.items() if k!="databases" and v not in
              ("local_pair_valid","hash_and_pinned_signer_verified","hash_verified")}
    findings.update({k:v for k,v in checks["databases"].items() if v!="ok"})
    return dict(**checks,status="owner_verification_required",owner_verify=owner_verify,
                live_execution_verified=False,apk_device_verified=False,deployed=False,
                admin_review=findings)


def available_disk_home(home):
    for candidate in (home,*home.parents):
        if candidate.is_dir():
            return candidate
    return home


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--live',action='store_true',help='request a seven-day Nifty sample from each broker; do not store it')
    p.add_argument('--release-evidence',action='store_true',help='offline JSON release evidence, never certification')
    for arg in ('apk','apk-sha256','signer-sha256','tls-cert','tls-key','backup','backup-sha256'):
        p.add_argument('--'+arg)
    a=p.parse_args()
    if a.release_evidence:
        if a.live:
            p.error('--release-evidence is offline; do not combine it with --live')
        print(json.dumps(release_review(HOME,apk=a.apk,apk_hash=a.apk_sha256,signer_hash=a.signer_sha256,
              tls_cert=a.tls_cert,tls_key=a.tls_key,backup=a.backup,backup_hash=a.backup_sha256),sort_keys=True))
        return 1  # Signal that this check cannot authorize production deployment.
    if any((a.apk,a.apk_sha256,a.signer_sha256,a.tls_cert,a.tls_key,a.backup,a.backup_sha256)):
        p.error('artifact inputs require --release-evidence')
    ok=True
    try:
        free=shutil.disk_usage(available_disk_home(HOME)).free
    except OSError:
        print('Free bytes: unavailable')
        return 1
    print('Free bytes:',free)
    ok &= free>=RESERVE
    for name in MODULES:
        try: importlib.import_module(name); print(name,'ok')
        except Exception as exc: print(name,type(exc).__name__); ok=False
    for name,status in integrity(HOME).items():
        print(name,status); ok &= status in ('ok','not_initialized')
    if a.live:
        import requests
        for name,status in live(HOME,requests,dt.datetime.now(ZoneInfo('Asia/Kolkata')).date()).items():
            print(name,status); ok &= status.startswith('ok:')
    return 0 if ok else 1

if __name__=='__main__': raise SystemExit(main())
