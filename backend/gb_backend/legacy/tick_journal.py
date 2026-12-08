"""Bounded private SQLite capture of normalized broker updates, not a live price authority."""
import json
import os
import sqlite3
import stat
from datetime import datetime, timezone
from pathlib import Path
from decimal import Decimal, InvalidOperation

MAX_EVENTS = 200_000
MAX_BATCH = 4096
SEGMENTS = frozenset(('nse_cm', 'nse_fo', 'bse_cm', 'bse_fo'))
STATES = frozenset(('attempt_started', 'authenticated', 'attempt_ended', 'probe_finished'))
FIELDS = frozenset(('source','segment','index','token','value','ltp','last_trade_qty',
    'exchange_time_raw','received_at','sequence_raw','freshness','continuity_verified',
    'execution_eligible','volume_today','open','previous_close','high','low','open_interest',
    'exchange_update_time_raw','bids','asks'))


def _normalize(row):
    if not isinstance(row,dict) or set(row)-FIELDS:
        raise ValueError('invalid_tick_fields')
    if row.get('segment') not in SEGMENTS or row.get('execution_eligible') is not False:
        raise ValueError('invalid_tick_provenance')
    token=row.get('token')
    if not isinstance(token,str) or not token.isascii() or not token.isdecimal() or len(token)>10 or not 0<int(token)<=0xffffffff:
        raise ValueError('invalid_tick_token')
    if row.get('freshness')!='unverified_exchange_timestamp' or row.get('continuity_verified',False) is not False:
        raise ValueError('invalid_tick_provenance')
    stamp=row.get('received_at')
    if not isinstance(stamp,str) or len(stamp)>64:
        raise ValueError('invalid_receipt_time')
    try:
        if datetime.fromisoformat(stamp).utcoffset() is None:raise ValueError('invalid_receipt_time')
    except (ValueError,OverflowError):raise ValueError('invalid_receipt_time') from None
    price=row.get('ltp',row.get('value'))
    try:
        if not isinstance(price,str) or len(price)>64 or not Decimal(price).is_finite() or Decimal(price)<=0:
            raise ValueError('invalid_tick_price')
    except InvalidOperation:raise ValueError('invalid_tick_price') from None
    if 'index' in row:
        expected={'Nifty 50':'nse_cm','Nifty Bank':'nse_cm','SENSEX':'bse_cm'}
        if not isinstance(row['index'],str) or expected.get(row['index'])!=row['segment']:
            raise ValueError('invalid_index_identity')
    if row.get('source','kotak_native_batch')!='kotak_native_batch':raise ValueError('invalid_tick_source')
    # Keep only approved scalar fields and numeric depth rows, never arbitrary metadata.
    for key,value in row.items():
        if key in ('bids','asks'):
            if not isinstance(value,list) or len(value)>100:raise ValueError('invalid_depth')
            for item in value:
                if not isinstance(item,dict) or set(item)!={'price','quantity','orders'}:
                    raise ValueError('invalid_depth')
                if type(item['quantity']) is not int or type(item['orders']) is not int or min(item['quantity'],item['orders'])<0:
                    raise ValueError('invalid_depth')
                if not isinstance(item['price'],str) or len(item['price'])>64:raise ValueError('invalid_depth')
                try:
                    if not Decimal(item['price']).is_finite() or Decimal(item['price'])<0:raise ValueError('invalid_depth')
                except InvalidOperation:raise ValueError('invalid_depth') from None
        elif type(value) not in (str,int,bool) or isinstance(value,str) and len(value)>128:
            raise ValueError('invalid_tick_field')
    return {**row,'source':'kotak_native_batch','continuity_verified':False,'execution_eligible':False}


class TickJournal:
    """Single writer, new file per probe; local sequence does not prove exchange continuity."""
    def __init__(self,path,capacity=MAX_EVENTS):
        if type(capacity) is not int or not 1<=capacity<=MAX_EVENTS:raise ValueError('invalid_capacity')
        path=Path(path).expanduser().absolute()
        parent=path.parent
        info=parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
            raise PermissionError('private existing directory required (0700)')
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        os.close(fd)
        self.db=sqlite3.connect(path)
        self.capacity=capacity
        self.count=0
        self.attempt=None
        self.state='idle'
        try:
            self.db.execute('CREATE TABLE events (seq INTEGER PRIMARY KEY, attempt INTEGER NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL)')
            self.db.commit()
        except BaseException:
            self.db.close();raise

    def _write(self,attempt,kind,rows):
        if not rows:return
        if self.count+len(rows)>self.capacity:raise ValueError('tick_journal_capacity_reached')
        values=[(attempt,kind,json.dumps(row,separators=(',',':'),allow_nan=False)) for row in rows]
        with self.db:
            self.db.executemany('INSERT INTO events(attempt,kind,payload) VALUES(?,?,?)',values)
        self.count+=len(rows)

    def lifecycle(self,attempt,state):
        if type(attempt) is not int or not 1<=attempt<=2 or state not in STATES:
            raise ValueError('invalid_feed_state')
        if state=='attempt_started':
            if self.state not in ('idle','attempt_ended') or attempt!=(self.attempt or 0)+1:raise ValueError('invalid_feed_transition')
        elif attempt!=self.attempt or (self.state,state) not in (
            ('attempt_started','authenticated'),('attempt_started','attempt_ended'),
            ('authenticated','attempt_ended'),('attempt_ended','probe_finished')):
            raise ValueError('invalid_feed_transition')
        self._write(attempt,state,[{'received_at':datetime.now(timezone.utc).isoformat(), 'execution_eligible':False}])
        self.attempt=attempt;self.state=state

    def ticks(self,rows):
        if self.state!='authenticated':raise ValueError('feed_not_authenticated')
        if not isinstance(rows,list) or len(rows)>MAX_BATCH:raise ValueError('invalid_tick_batch')
        self._write(self.attempt,'tick',[_normalize(row) for row in rows])

    def read_after(self,seq=0,limit=1000):
        if type(seq) is not int or seq<0 or type(limit) is not int or not 1<=limit<=1000:
            raise ValueError('invalid_replay_cursor')
        result=[];previous=seq
        for n,a,k,p in self.db.execute('SELECT seq,attempt,kind,payload FROM events WHERE seq>? ORDER BY seq LIMIT ?',(seq,limit)):
            if type(n) is not int or n!=previous+1 or type(a) is not int or not 1<=a<=2 or k not in STATES|{'tick'}:
                raise ValueError('invalid_stored_event_identity')
            if not isinstance(p,str) or len(p)>32768:
                raise ValueError('invalid_stored_event_payload')
            try:payload=json.loads(p)
            except (ValueError,RecursionError):raise ValueError('invalid_stored_event_payload') from None
            if k=='tick':
                checked=_normalize(payload)
                if json.dumps(checked,sort_keys=True,allow_nan=False)!=json.dumps(payload,sort_keys=True,allow_nan=False):
                    raise ValueError('invalid_stored_tick_provenance')
            else:
                if (not isinstance(payload,dict) or set(payload)!={'received_at','execution_eligible'}
                        or payload['execution_eligible'] is not False or not isinstance(payload['received_at'],str)
                        or len(payload['received_at'])>64 or datetime.fromisoformat(payload['received_at']).utcoffset() is None):
                    raise ValueError('invalid_stored_lifecycle')
            result.append(dict(seq=n,attempt=a,kind=k,payload=payload))
            previous=n
        return result

    def close(self):self.db.close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
