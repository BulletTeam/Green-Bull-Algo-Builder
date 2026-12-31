"""Groww historical-minute adapter for the existing local Builder paper worker.

Only a caller-supplied, owner-scoped credential reader is accepted.
No orders, central sharing, secret persistence or automatic account substitution.
"""
from datetime import datetime, timedelta, timezone
from contextlib import nullcontext
from threading import Lock, RLock
from collections import OrderedDict
from hashlib import sha256
import hmac
import re
import time

from groww_instruments import download, parse
from groww_paper_mapping import resolve_options
from groww_paper_candles import bounds, _fetch_verified, IST, EPOCH
from groww_sdk_probe import verify_account
from kotak_readonly import NeoError

# Explicit known underlying identities; never guess a token or substitute an index.
INDEX_KEYS = {
    'NSE_INDEX|Nifty 50': ('NSE', 'NIFTY'),
    'NSE_INDEX|Nifty Bank': ('NSE', 'BANKNIFTY'),
    'BSE_INDEX|SENSEX': ('BSE', 'SENSEX'),
}


def _session():
    import requests
    s = requests.Session()
    s.trust_env = False
    return s


class PaperMinuteCache:
    """Bounded process-local complete candle cache for a pinned private session.

    Callers hold the existing provider transport guard for lookup/fetch/store.
    Returned rows are independent lists; no plaintext credential, partial result
    or cross-owner account sample is retained.
    """
    def __init__(self,capacity=192,ttl=75,clock=time.monotonic):
        if type(capacity) is not int or not 1<=capacity<=512 or not 1<=ttl<=120:
            raise ValueError("invalid paper cache budget")
        self.capacity,self.ttl,self.clock=capacity,ttl,clock
        self.lock=Lock()
        self.rows=OrderedDict()

    def get(self,key):
        with self.lock:
            item=self.rows.get(key)
            if item is None:return None
            age=self.clock()-item[0]
            if not 0<=age<self.ttl:
                self.rows.pop(key,None)
                return None
            self.rows.move_to_end(key)
            return list(item[1])

    def put(self,key,rows):
        with self.lock:
            self.rows[key]=(self.clock(),tuple(tuple(row) for row in rows))
            self.rows.move_to_end(key)
            while len(self.rows)>self.capacity:self.rows.popitem(last=False)


class GrowwPaperFeed:
    name = 'Groww'
    strict_complete = True

    def __init__(self, credentials, *, catalog_loader=None, candle_reader=None,
                 session_factory=_session, pause=time.sleep, transport_guard=nullcontext,
                 minute_cache=None,cache_scope=None):
        self.credentials = credentials
        self.catalog_loader = catalog_loader or self._catalog
        self.candle_reader = candle_reader
        self.session_factory = session_factory
        self.pause = pause
        self.transport_guard = transport_guard
        if (minute_cache is None)!=(cache_scope is None):
            raise ValueError('private cache scope required')
        self.minute_cache,self.cache_scope=minute_cache,cache_scope
        self.lock = RLock()
        self.now = None
        self._sample_digest = None
        self._sample_verified = False
        self.catalog = None
        self.catalog_day = None
        self.mapping = None
        self.exchange = None
        self.account = self._credential()[1]

    def _credential(self):
        token, ucc = self.credentials()
        if not isinstance(ucc,str) or not re.fullmatch('[A-Za-z0-9]{1,64}',ucc):
            raise ValueError('Groww account identity is missing')
        if not isinstance(token,str) or not token.strip():
            raise ValueError('Groww access token is missing')
        return token,ucc

    def has_token(self):
        try:
            return self._credential()[1] == self.account
        except ValueError:
            return False

    def set_minute(self, minute):
        if type(minute) is not int:
            raise ValueError('invalid paper minute')
        now = (EPOCH+timedelta(minutes=minute)).replace(tzinfo=IST)
        bounds(now)
        with self.lock:
            if self.now is not None and now < self.now:
                raise ValueError('Groww paper minute moved backwards')
            if now != self.now:
                if self.now is not None and now.date()!=self.now.date():
                    self.mapping = None
                    self.catalog = None
                    self.catalog_day = None
                    self.exchange = None
                self.now = now
                self._sample_digest = None
                self._sample_verified = False

    def _sample_credential(self):
        token, ucc = self._credential()
        if ucc != self.account:
            raise ValueError('Groww account changed')
        digest = sha256(token.encode('utf-8')).digest()
        if self._sample_digest is None:
            self._sample_digest = digest
        elif not hmac.compare_digest(self._sample_digest,digest):
            self._sample_verified = False
            raise ValueError('Groww credentials changed within paper minute')
        return token,ucc

    def _catalog(self):
        with self.session_factory() as session:
            return parse(download(session))[0]

    def contracts(self, key, *, min_dte=0, expiry_count=1, selected_expiries=()):
        # Select identities under the same lock as a candle sample; never
        # mix an old symbol with the newly selected exchange or minute.
        with self.lock:
            return self._select_contracts(key,min_dte=min_dte,expiry_count=expiry_count,selected_expiries=selected_expiries)

    def _select_contracts(self,key,*,min_dte,expiry_count,selected_expiries=()):
        # Failed selection must not leave old contracts eligible for reads.
        self.mapping = None
        if key not in INDEX_KEYS:
            raise ValueError('Groww underlying unsupported')
        if self.now is None:
            raise ValueError('paper minute required')
        self.exchange,symbol = INDEX_KEYS[key]
        if self.catalog_day != self.now.date():
            try:
                self.catalog = self.catalog_loader()
            except (NeoError, ValueError):
                raise ValueError('Groww catalog unavailable') from None
            self.catalog_day = self.now.date()
        spots = [r for r in self.catalog.values() if
                 (r['exchange'],r['segment'],r['trading_symbol'],r['instrument_type'])
                 == (self.exchange,'CASH',symbol,'INDEX')]
        if len(spots)!=1:
            raise ValueError('Groww exact index identity unavailable')
        mapping = resolve_options(self.catalog,exchange=self.exchange,spot_symbol=symbol,
                                  spot_token=spots[0]['exchange_token'],as_of=self.now.date(),
                                  min_dte=min_dte,expiry_count=expiry_count,selected_expiries=selected_expiries)
        options=mapping['options']
        lots_by_expiry={}
        for o in options:
            lots_by_expiry.setdefault(o['expiry'],set()).add(o['lot_size'])
        if any(len(lots)!=1 for lots in lots_by_expiry.values()):
            raise ValueError('inconsistent lot size at selected expiry')
        self.mapping=mapping
        return 200,[{'expiry':o['expiry'],'strike_price':o['strike'],'instrument_type':o['option_type'],
                     'instrument_key':o['groww_symbol'],'lot_size':o['lot_size']} for o in options]

    def _read(self, segment, symbol):
        with self.lock, self.transport_guard():
            if self.mapping is None or self.now is None or self.catalog_day!=self.now.date():
                raise ValueError('Groww contract mapping required for current session')
            token,ucc=self._sample_credential()
            cache_key=(self.cache_scope,self._sample_digest,ucc,self.now,self.exchange,segment,symbol)
            if self.minute_cache is not None and self.candle_reader is None:
                cached=self.minute_cache.get(cache_key)
                if cached is not None:
                    if self._sample_credential()!=(token,ucc):
                        raise ValueError('Groww credentials changed during cache read')
                    return 200,cached
            try:
                with self.session_factory() as session:
                    if self.candle_reader is None:
                        # Every minute and every changed credential starts with
                        # account verification. Reuse only within the pinned sample.
                        if not self._sample_verified:
                            verify_account(session,token,ucc)
                            if self._sample_credential()!=(token,ucc):
                                raise ValueError('Groww credentials changed during verification')
                            self._sample_verified = True
                        data=_fetch_verified(session,token,exchange=self.exchange,segment=segment,
                                             groww_symbol=symbol,now=self.now)
                    else:
                        # Explicit injected reader is responsible for its own verification.
                        data=self.candle_reader(session,token,ucc,exchange=self.exchange,segment=segment,
                                                groww_symbol=symbol,now=self.now)
            except (NeoError, ValueError):
                self._sample_verified = False
                raise ValueError('Groww candle request unavailable or invalid') from None
            finally:
                self.pause(.35)
            # Reject rotation between spot and options as well as during I/O.
            if self._sample_credential()!=(token,ucc):
                self._sample_verified = False
                raise ValueError('Groww credentials changed during sample')
            start,end=bounds(self.now)
            expected=int((end-start)//timedelta(minutes=1))
            rows=data['rows']
            first=int((start-EPOCH)//timedelta(minutes=1))
            if data['missing_minutes'] or len(rows)!=expected or any(row[0]!=first+i for i,row in enumerate(rows)):
                return 200,[]
            if self.minute_cache is not None and self.candle_reader is None:
                self.minute_cache.put(cache_key,rows)
            return 200,rows

    def spot_identity(self):
        with self.lock:
            if self.mapping is None or self.catalog is None:raise ValueError("Groww spot mapping required")
            row=self.catalog.get(self.mapping["spot_groww_symbol"])
            if row is None or row["segment"]!="CASH" or row["instrument_type"]!="INDEX":
                raise ValueError("Groww index identity unavailable")
            return {k:row[k] for k in ("exchange","segment","exchange_token","trading_symbol","groww_symbol")}

    def spot_today(self,key):
        with self.lock:
            if key not in INDEX_KEYS or INDEX_KEYS[key][0]!=self.exchange or self.mapping is None:
                raise ValueError('Groww spot mapping mismatch')
            if self.mapping['spot_groww_symbol'] != self.exchange+'-'+INDEX_KEYS[key][1]:
                raise ValueError('Groww spot symbol mismatch')
            return self._read('CASH',self.mapping['spot_groww_symbol'])

    def option_today(self,key):
        with self.lock:
            if self.mapping is None or key not in {o['groww_symbol'] for o in self.mapping['options']}:
                raise ValueError('Groww option mapping mismatch')
            return self._read('FNO',key)
