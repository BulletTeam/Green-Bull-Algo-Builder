"""Groww historical-minute adapter for the existing local Builder paper worker.

Only a caller-supplied, owner-scoped credential reader is accepted.
No orders, central sharing, secret persistence or automatic account substitution.
"""
from datetime import datetime, timedelta, timezone
from threading import Lock
import re
import time

from groww_instruments import download, parse
from groww_paper_mapping import resolve_options
from groww_paper_candles import bounds, fetch, IST, EPOCH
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


class GrowwPaperFeed:
    name = 'Groww'
    strict_complete = True

    def __init__(self, credentials, *, catalog_loader=None, candle_reader=fetch,
                 session_factory=_session, pause=time.sleep):
        self.credentials = credentials
        self.catalog_loader = catalog_loader or self._catalog
        self.candle_reader = candle_reader
        self.session_factory = session_factory
        self.pause = pause
        self.lock = Lock()
        self.now = None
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
        self.now = (EPOCH+timedelta(minutes=minute)).replace(tzinfo=IST)
        bounds(self.now)

    def _catalog(self):
        with self.session_factory() as session:
            return parse(download(session))[0]

    def contracts(self, key, *, min_dte=0):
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
        self.mapping = resolve_options(self.catalog,exchange=self.exchange,spot_symbol=symbol,
                                      spot_token=spots[0]['exchange_token'],as_of=self.now.date(),min_dte=min_dte)
        options=self.mapping['options']
        if len({o['lot_size'] for o in options}) != 1:
            raise ValueError('inconsistent lot size at selected expiry')
        return 200,[{'expiry':o['expiry'],'strike_price':o['strike'],'instrument_type':o['option_type'],
                     'instrument_key':o['groww_symbol'],'lot_size':o['lot_size']} for o in options]

    def _read(self, segment, symbol):
        if self.mapping is None:
            raise ValueError('Groww contract mapping required')
        with self.lock:
            token,ucc=self._credential()
            if ucc!=self.account:
                raise ValueError('Groww account changed')
            try:
                with self.session_factory() as session:
                    data=self.candle_reader(session,token,ucc,exchange=self.exchange,segment=segment,
                                            groww_symbol=symbol,now=self.now)
            except (NeoError, ValueError):
                raise ValueError('Groww candle request unavailable or invalid') from None
            finally:
                self.pause(.35)
            # Reject changed credentials during I/O. Same-account renewal can be
            # retried on a subsequent minute, but never mix samples silently.
            if self._credential()!=(token,ucc):
                raise ValueError('Groww credentials changed during sample')
            start,end=bounds(self.now)
            expected=int((end-start)//timedelta(minutes=1))
            rows=data['rows']
            first=int((start-EPOCH)//timedelta(minutes=1))
            if data['missing_minutes'] or len(rows)!=expected or any(row[0]!=first+i for i,row in enumerate(rows)):
                return 200,[]
            return 200,rows

    def spot_today(self,key):
        if key not in INDEX_KEYS or INDEX_KEYS[key][0]!=self.exchange or self.mapping is None:
            raise ValueError('Groww spot mapping mismatch')
        if self.mapping['spot_groww_symbol'] != self.exchange+'-'+INDEX_KEYS[key][1]:
            raise ValueError('Groww spot symbol mismatch')
        return self._read('CASH',self.mapping['spot_groww_symbol'])

    def option_today(self,key):
        if self.mapping is None or key not in {o['groww_symbol'] for o in self.mapping['options']}:
            raise ValueError('Groww option mapping mismatch')
        return self._read('FNO',key)
