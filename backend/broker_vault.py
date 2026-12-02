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

def decrypt_token(key,owner,account,provider,envelope):
    value=unseal(key,scope(owner,account,provider),bytes(envelope))
    return value["access_token"]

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
