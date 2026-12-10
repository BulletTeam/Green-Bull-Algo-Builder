"""RFC 6238 TOTP, no storage, network, logging or implicit clock."""
import base64
import binascii
import hmac
import math
import re
import struct

def generate(seed,now,*,digits=6,period=30,algorithm="sha1"):
    if not isinstance(seed,str) or not 16<=len(seed)<=256:
        raise ValueError("invalid_totp_secret_format")
    value=seed.strip().upper()
    if not re.fullmatch(r"[A-Z2-7]+={0,6}",value):
        raise ValueError("invalid_totp_secret_format")
    bare=value.rstrip("=")
    padding="="*((-len(bare))%8)
    if "=" in value and value!=bare+padding:raise ValueError("invalid_totp_secret_format")
    try:key=base64.b32decode(bare+padding)
    except (ValueError,binascii.Error):raise ValueError("invalid_totp_secret_format") from None
    if len(key)<10 or base64.b32encode(key).decode().rstrip("=")!=bare:
        raise ValueError("invalid_totp_secret_format")
    if type(now) not in (int,float) or not 0<=now<2**63 or not math.isfinite(now):
        raise ValueError("invalid_clock")
    if type(digits) is not int or digits not in (6,8) or type(period) is not int or not 15<=period<=120 or algorithm not in ("sha1","sha256","sha512"):
        raise ValueError("invalid_totp_policy")
    digest=hmac.digest(key,struct.pack(">Q",int(now)//period),algorithm)
    value=(struct.unpack_from(">I",digest,digest[-1]&15)[0]&0x7fffffff)%10**digits
    return str(value).zfill(digits)
