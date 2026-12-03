"""Independent local broker key. No broker network calls or HTTP token readout."""
import argparse
import secrets
import sys
from pathlib import Path
from credential_vault import private_dir,read_private,create_private,seal,unseal

def load_key(directory):
    key=read_private(private_dir(directory)/"broker.key")
    if len(key)!=32:raise ValueError("Invalid broker key")
    return key

def init_key(directory):
    path=private_dir(directory)/"broker.key"
    # Explicit initialization only, no overwrite or automatic regeneration.
    create_private(path,secrets.token_bytes(32))

def scope(owner,account,provider):
    return "broker-token:"+str(owner)+":"+str(account)+":"+provider

def encrypt_token(key,owner,account,provider,token):
    if not isinstance(token,str) or not 1<=len(token)<=4096 or any(ord(c)<33 or ord(c)>126 for c in token):
        raise ValueError("Invalid access token")
    return seal(key,scope(owner,account,provider),{"access_token":token})

def decrypt_profile(key,owner,account,provider,envelope):
    value=unseal(key,scope(owner,account,provider),bytes(envelope))
    if not isinstance(value,dict) or not isinstance(value.get("access_token"),str):
        raise ValueError("Invalid broker profile")
    keys=set(value)
    if keys=={"access_token"}:return value
    expected={"access_token","totp_secret","auto_connect"}
    if provider=="kotak":expected|={"mobile","mpin"}
    if provider not in ("groww","kotak") or keys!=expected or value["auto_connect"] is not True:
        raise ValueError("Invalid broker profile")
    if any(not isinstance(value[k],str) for k in keys-{"auto_connect"}):
        raise ValueError("Invalid broker profile")
    return value

def decrypt_token(key,owner,account,provider,envelope):
    return decrypt_profile(key,owner,account,provider,envelope)["access_token"]

def encrypt_profile(key,owner,account,provider,access_token,totp_secret,mobile,mpin):
    from groww_auth import totp_code
    from kotak_readonly import login_inputs,NeoError
    if not isinstance(access_token,str) or not 1<=len(access_token)<=4096 or any(ord(c)<33 or ord(c)>126 for c in access_token):
        raise ValueError("Invalid access token")
    if not all(isinstance(x,str) for x in (totp_secret,mobile,mpin)):
        raise ValueError("Invalid broker profile")
    try:
        totp_code(totp_secret,0)
        value={"access_token":access_token,"totp_secret":totp_secret,"auto_connect":True}
        if provider=="kotak":
            _,mobile,_,_,mpin=login_inputs(access_token,mobile,"TEST","000000",mpin)
            value.update(mobile=mobile,mpin=mpin)
        elif provider!="groww" or mobile or mpin:raise ValueError("Invalid broker profile")
    except NeoError:raise ValueError("Invalid broker profile") from None
    return seal(key,scope(owner,account,provider),value)

def main():
    from pg_provision import DEFAULT_DIR
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=["init-key","check-key"])
    p.add_argument("--directory",type=Path,default=DEFAULT_DIR)
    p.add_argument("--confirm-new-key",action="store_true")
    a=p.parse_args()
    try:
        if a.command=="init-key":
            if not a.confirm_new_key:p.error("Only for first setup; requires --confirm-new-key")
            init_key(a.directory)
        load_key(a.directory)
    except Exception as exc:
        print("BROKER KEY FAILED:",type(exc).__name__,file=sys.stderr);return 1
    print("BROKER KEY FILE PASS")
    return 0

if __name__=="__main__":raise SystemExit(main())
