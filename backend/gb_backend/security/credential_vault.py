"""Versioned AES-256-GCM envelope and private local files.
The OS account holding both key and ciphertext is trusted. This is not an
HSM, remote secret manager, or protection against a compromised OS account.
No migration from the legacy custom cipher is performed here.
"""
import base64
import json
import os
import secrets
import stat
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag

MAX_FILE=1024*1024

def private_dir(path,create=False):
    p=Path(path).expanduser().absolute()
    if create:p.mkdir(parents=True,mode=0o700,exist_ok=True)
    st=p.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
        raise PermissionError("Vault directory must be owned by the current user and private")
    return p

def read_private(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>MAX_FILE:
            raise PermissionError("Invalid private file")
        with os.fdopen(fd,"rb",closefd=False) as src:
            data=src.read(MAX_FILE+1)
        if len(data)>MAX_FILE:raise ValueError("Private file too large")
        return data
    finally:os.close(fd)

def create_private(path,data):
    """Publish once under a cooperative directory lock; never replace existing data."""
    import fcntl
    p=Path(path)
    private_dir(p.parent)
    if not isinstance(data,bytes) or len(data)>MAX_FILE:raise ValueError("Invalid private file data")
    dfd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(dfd,fcntl.LOCK_EX)
        # lstat also detects dangling symlinks. All writers must use this lock.
        try:p.lstat()
        except FileNotFoundError:pass
        else:raise FileExistsError(str(p))
        tmp=p.parent/(".pending-"+secrets.token_hex(16))
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            with os.fdopen(fd,"wb") as dst:
                dst.write(data);dst.flush();os.fsync(dst.fileno())
            os.replace(tmp,p)
            os.fsync(dfd)
        finally:tmp.unlink(missing_ok=True)
    finally:os.close(dfd)

def _unique_json(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError("Duplicate vault field")
        out[k]=v
    return out

def _reject_constant(value):
    raise ValueError("Invalid vault number")

def _aad(scope):
    if not isinstance(scope,str) or not 1<=len(scope)<=256 or any(ord(c)<32 for c in scope):raise ValueError("Invalid vault scope")
    return b"greenbull:vault:v1:"+scope.encode("utf-8")

def seal(key,scope,value):
    if not isinstance(key,bytes) or len(key)!=32:raise ValueError("AES-256 key required")
    plain=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    if len(plain)>MAX_FILE//2:raise ValueError("Vault payload too large")
    nonce=secrets.token_bytes(12)
    cipher=AESGCM(key).encrypt(nonce,plain,_aad(scope))
    return json.dumps({"v":1,"alg":"AES-256-GCM","nonce":base64.b64encode(nonce).decode(),"ciphertext":base64.b64encode(cipher).decode()},separators=(",",":")).encode()

def unseal(key,scope,envelope):
    if not isinstance(key,bytes) or len(key)!=32:raise ValueError("AES-256 key required")
    if not isinstance(envelope,bytes) or len(envelope)>MAX_FILE:raise ValueError("Invalid vault envelope")
    try:
        obj=json.loads(envelope,object_pairs_hook=_unique_json,parse_constant=_reject_constant)
        if type(obj.get("v")) is not int or obj["v"]!=1 or obj["alg"]!="AES-256-GCM" or set(obj)!={"v","alg","nonce","ciphertext"}:
            raise ValueError("Unsupported envelope")
        nonce=base64.b64decode(obj["nonce"],validate=True)
        cipher=base64.b64decode(obj["ciphertext"],validate=True)
        if len(nonce)!=12 or len(cipher)<16:raise ValueError("Invalid envelope")
        return json.loads(AESGCM(key).decrypt(nonce,cipher,_aad(scope)),object_pairs_hook=_unique_json,parse_constant=_reject_constant)
    except (InvalidTag,ValueError,TypeError,KeyError,AttributeError,RecursionError) as exc:
        raise ValueError("Vault authentication or format failed") from None

class LocalVault:
    def __init__(self,directory,create=False):
        self.directory=private_dir(directory,create)
        self.key_path=self.directory/"master.key"
        self.data_path=self.directory/"runtime.aes"
        if create and not self.key_path.exists():
            if self.data_path.exists() or self.data_path.is_symlink():
                raise ValueError("Existing vault has no key; restore the original key")
            try:
                create_private(self.key_path,secrets.token_bytes(32))
            except FileExistsError:
                pass  # a cooperating initializer published the key first
        self._key=read_private(self.key_path)
        if len(self._key)!=32:raise ValueError("Invalid master key")
    def save_new(self,value):
        create_private(self.data_path,seal(self._key,"postgres-runtime",value))
    def load(self):
        return unseal(self._key,"postgres-runtime",read_private(self.data_path))

    def verify_backup(self,directory):
        """Read and authenticate an existing private backup without writing either vault."""
        import hmac
        backup=LocalVault(directory)
        if not hmac.compare_digest(self._key,backup._key):raise ValueError("Backup key mismatch")
        if self.load()!=backup.load():raise ValueError("Backup contents differ")
        return True
