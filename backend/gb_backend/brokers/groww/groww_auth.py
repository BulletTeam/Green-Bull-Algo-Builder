"""Interactive Groww token exchange; no persistence or automatic approval."""
import hashlib
import math
import json
import re
import time
from kotak_readonly import secret,NeoError,unique,reject_constant
from ...security.totp import generate

URL="https://api.groww.in/v1/token/api/access"

class ExchangeError(NeoError):
    def __init__(self,error,status=None,code=None):
        super().__init__(error)
        self.http_status=status
        self.broker_code=code

def request(session,method,url,headers,**kwargs):
    """Bounded exchange-only transport. Never disclose response text."""
    try:
        with session.request(method,url,headers=headers,timeout=(5,15),stream=True,
                             allow_redirects=False,**kwargs) as r:
            status=r.status_code
            raw=bytearray()
            deadline=time.monotonic()+30
            for chunk in r.iter_content(4096):
                if time.monotonic()>deadline or len(raw)+len(chunk)>65536:
                    raise ExchangeError("token_exchange_response_limit",status)
                raw.extend(chunk)
            try:data=json.loads(raw,object_pairs_hook=unique,parse_constant=reject_constant)
            except (ValueError,NeoError,RecursionError):data=None
            if status!=200:
                error=data.get("error") if isinstance(data,dict) else None
                code=error.get("code") if isinstance(error,dict) else None
                if not isinstance(code,str) or code not in {"GA000","GA001","GA003","GA004","GA005","GA006","GA007"}:
                    code=None
                name="authentication_denied" if status in (401,403) else "rate_limited" if status==429 else "broker_http_failure"
                raise ExchangeError(name,status,code)
            if not isinstance(data,dict):raise ExchangeError("invalid_token_exchange_response",status)
            return data
    except NeoError:raise
    except Exception:raise ExchangeError("token_exchange_transport_failure") from None

def totp_code(seed,now):
    """Keep the broker's fixed SHA1/6-digit/30-second policy."""
    try:return generate(seed,now,digits=6,period=30,algorithm="sha1")
    except ValueError as exc:raise NeoError(str(exc)) from None


def exchange(session,api_key,mode,proof,clock=time.time,*,return_expiry=False):
    key=secret(api_key)
    if mode=="approval":
        now=clock()
        if type(now) not in (int,float) or not 10**9<=now<10**10 or not math.isfinite(now):
            raise NeoError("invalid_clock")
        stamp=str(int(now))
        if not re.fullmatch(r"[0-9]{10}",stamp):raise NeoError("invalid_clock")
        checksum=hashlib.sha256((secret(proof)+stamp).encode("utf-8")).hexdigest()
        body={"key_type":"approval","checksum":checksum,"timestamp":stamp}
    elif mode in ("totp","totp-secret"):
        if mode=="totp-secret":proof=totp_code(proof,clock())
        if not isinstance(proof,str) or not re.fullmatch(r"[0-9]{6}",proof):
            raise NeoError("invalid_totp_format")
        body={"key_type":"totp","totp":proof}
    else:raise NeoError("invalid_auth_mode")
    # Official token exchange only. No redirects or credential logging.
    response=request(session,"POST",URL,{"Authorization":"Bearer "+key,
                     "Content-Type":"application/json","Accept":"application/json"},json=body)
    if not isinstance(response,dict):raise NeoError("invalid_token_exchange_response")
    active=response.get("isActive")
    if response.get("error") or response.get("status")=="FAILURE":
        raise NeoError("token_exchange_not_active")
    if active is not True:
        # The approval response documents a boolean flag; TOTP does not
        # document that response schema. Real TOTP returned token + expiry
        # without a boolean true flag. Treat this as a candidate token only.
        expiry=response.get("expiry")
        expiry_present=(isinstance(expiry,str) and 0<len(expiry.strip())<=128
                        or type(expiry) is int and 0<expiry<10**16)
        if (mode not in ("totp","totp-secret") or not expiry_present or
                not (active is None or (type(active) is str and active=="true"))):
            raise NeoError("token_exchange_not_active")
    # The caller must authenticate against /user/detail and match UCC before
    # fetching portfolio data. This is not a verified session or execution grant.
    access=secret(response.get("token"))
    return (access,response.get("expiry")) if return_expiry else access
