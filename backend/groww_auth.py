"""Interactive Groww token exchange; no persistence or automatic approval."""
import hashlib
import re
import time
from kotak_readonly import request,secret,NeoError

URL="https://api.groww.in/v1/token/api/access"

def exchange(session,api_key,mode,proof,clock=time.time):
    key=secret(api_key)
    if mode=="approval":
        stamp=str(int(clock()))
        if not re.fullmatch(r"[0-9]{10}",stamp):raise NeoError("invalid_clock")
        checksum=hashlib.sha256((secret(proof)+stamp).encode("utf-8")).hexdigest()
        body={"key_type":"approval","checksum":checksum,"timestamp":stamp}
    elif mode=="totp":
        if not isinstance(proof,str) or not re.fullmatch(r"[0-9]{6}",proof):
            raise NeoError("invalid_totp_format")
        body={"key_type":"totp","totp":proof}
    else:raise NeoError("invalid_auth_mode")
    # Official token exchange only. The shared transport rejects redirects,
    # bounds the response, and never logs request/response credentials.
    response=request(session,"POST",URL,{"Authorization":"Bearer "+key,
                     "Content-Type":"application/json","Accept":"application/json"},json=body)
    if response.get("isActive") is not True:raise NeoError("token_exchange_not_active")
    return secret(response.get("token"))
