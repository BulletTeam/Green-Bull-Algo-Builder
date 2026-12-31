"""Optional bounded restart cache of strictly typed public research math.

This is never source-of-truth, private account state, or execution authority.
Callers still read and authorize every exact normalized observation set first.
Only two known numerical output schemas may be written; raw inputs are not saved.
The OS owner is trusted, and corruption/permissions/contended IO are cache misses.
"""
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
try:
    import fcntl
except ImportError:  # Windows development retains the in-memory path
    fcntl=None
import json
import os
from pathlib import Path
import re
import stat
from time import time

METHODS = frozenset(('daily-metrics-v1','chart-sma-v1'))
SUMMARY = frozenset(('bar_count','latest_close','last_observation_change_pct',
 'change_5_observations_pct','change_20_observations_pct','sma20','sma50','rsi14','range20_high','range20_low'))
RISK_KEYS = ('atr14','bollinger20_mid','bollinger20_upper','bollinger20_lower',
 'return_volatility20_pct','sample_max_drawdown_pct','current_drawdown_pct','current_underwater_observations',
 'longest_underwater_observations','ulcer_index_pct','downside_deviation_pct','lower_tail_5pct_boundary_return_pct',
 'lower_tail_5pct_mean_return_pct','lower_tail_observations','return_observations')
RISK=frozenset(RISK_KEYS)
COUNTS = frozenset(('bar_count','current_underwater_observations','longest_underwater_observations',
 'lower_tail_observations','return_observations'))
ENTRY = re.compile(r'[a-f0-9]{64}\.json\Z')


def _encode(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('ascii')


def _number(value):
    if value is None:return True
    if not isinstance(value,str) or not 0<len(value)<=64:return False
    try:return Decimal(value).is_finite()
    except InvalidOperation:return False


def allowed_result(method,value):
    if method=='daily-metrics-v1':
        return (isinstance(value,dict) and set(value)==SUMMARY|RISK and
                all((v is None or type(v) is int and 0<=v<=120) if k in COUNTS else _number(v)
                    for k,v in value.items()) and type(value['bar_count']) is int)
    if method=='chart-sma-v1':
        if not isinstance(value,list) or len(value)>120:return False
        prior=''
        for row in value:
            if not isinstance(row,dict) or set(row)!={'day','sma20','sma50'}:return False
            try:
                day=row['day']
                if date.fromisoformat(day).isoformat()!=day or day<=prior:return False
            except (ValueError,TypeError):return False
            if not _number(row['sma20']) or not _number(row['sma50']):return False
            prior=day
        return True
    return False


class PublicPreparedStore:
    """Private-directory atomic bounded entries, no raw sources or owner IDs."""
    MAX_ENTRY=32768
    def __init__(self, directory, *, max_entries=64, ttl_seconds=24*3600, clock=time):
        if type(max_entries) is not int or not 1<=max_entries<=64 or type(ttl_seconds) is not int or not 1<=ttl_seconds<=24*3600:
            raise ValueError('invalid public prepared disk limits')
        if fcntl is None or not hasattr(os,"getuid") or not hasattr(os,"O_NOFOLLOW"):
            raise OSError("platform does not support private prepared disk cache")
        p=Path(directory).absolute()
        parent=p.parent.lstat()
        if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=os.getuid() or parent.st_mode&0o077:
            raise PermissionError("public prepared cache parent is not private")
        p.mkdir(mode=0o700,exist_ok=True)
        st=p.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
            raise PermissionError('public prepared cache directory is not private')
        self.directory=p;self.max_entries=max_entries;self.ttl=ttl_seconds;self.clock=clock

    def _dirfd(self):
        fd=os.open(self.directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        st=os.fstat(fd)
        if st.st_uid!=os.getuid() or st.st_mode&0o077:
            os.close(fd);raise PermissionError('public prepared cache directory changed')
        return fd

    @staticmethod
    def _name(key):
        if type(key) is not bytes or len(key)!=32:raise ValueError('invalid prepared key')
        return key.hex()+'.json'

    def get(self,method,key):
        if method not in METHODS:return None
        dfd=None;fd=None
        try:
            dfd=self._dirfd();fd=os.open(self._name(key),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=dfd)
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>self.MAX_ENTRY:return None
            with os.fdopen(fd,'rb',closefd=False) as src:raw=src.read(self.MAX_ENTRY+1)
            if len(raw)>self.MAX_ENTRY:return None
            data=json.loads(raw)
            if raw!=_encode(data):return None
            if (not isinstance(data,dict) or set(data)!={'schema','method','key','at','payload','sha256'} or
                    type(data['schema']) is not int or data['schema']!=1 or data['method']!=method or data['key']!=key.hex() or
                    type(data['at']) is not int or not 0<=self.clock()-data['at']<=self.ttl or
                    sha256(_encode(data['payload'])).hexdigest()!=data['sha256'] or
                    not allowed_result(method,data['payload'])):return None
            return data['payload']
        except (OSError,ValueError,TypeError,RecursionError,OverflowError):return None
        finally:
            if fd is not None:os.close(fd)
            if dfd is not None:os.close(dfd)

    def put(self,method,key,value):
        if method not in METHODS or not allowed_result(method,value):return False
        dfd=None;temp=False
        try:
            name=self._name(key);body=_encode(value)
            raw=_encode(dict(schema=1,method=method,key=key.hex(),at=int(self.clock()),payload=value,
                             sha256=sha256(body).hexdigest()))
            if len(raw)>self.MAX_ENTRY:return False
            dfd=self._dirfd()
            # Do not block foreground work or permit multi-process writers to
            # escape the entry budget. Atomic replacement allows lock-free reads.
            fcntl.flock(dfd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            entries=[]
            with os.scandir(dfd) as it:
                for entry in it:
                    if entry.name=='.pending':
                        # A prior process may have crashed; never follow links.
                        if not entry.is_file(follow_symlinks=False):return False
                        os.unlink(entry.name,dir_fd=dfd);continue
                    if not ENTRY.fullmatch(entry.name) or not entry.is_file(follow_symlinks=False):return False
                    st=entry.stat(follow_symlinks=False)
                    if st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>self.MAX_ENTRY:return False
                    entries.append((st.st_mtime,entry.name))
                    if len(entries)>64:return False
            now=self.clock()
            for mtime,old in entries[:]:
                if mtime>now or now-mtime>self.ttl:
                    os.unlink(old,dir_fd=dfd);entries.remove((mtime,old))
            entries=[item for item in entries if item[1]!=name]
            for _,old in sorted(entries)[:max(0,len(entries)-self.max_entries+1)]:os.unlink(old,dir_fd=dfd)
            fd=os.open('.pending',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=dfd);temp=True
            with os.fdopen(fd,'wb') as dst:dst.write(raw);dst.flush();os.fsync(dst.fileno())
            os.utime('.pending',(now,now),dir_fd=dfd,follow_symlinks=False)
            os.replace('.pending',name,src_dir_fd=dfd,dst_dir_fd=dfd);temp=False;os.fsync(dfd)
            return True
        except (OSError,ValueError,TypeError,RecursionError,OverflowError):return False
        finally:
            if dfd is not None:
                if temp:
                    try:os.unlink('.pending',dir_fd=dfd)
                    except OSError:pass
                os.close(dfd)
