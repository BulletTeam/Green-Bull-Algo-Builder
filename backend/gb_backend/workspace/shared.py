"""Manual workspace and write-only credential configuration; no orders or quotes."""
import re
import uuid
from decimal import Decimal, localcontext
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from contextlib import contextmanager
from desk_auth import Denied,username
from broker_vault import encrypt_token,decrypt_token,encrypt_profile,decrypt_profile
from groww_auth import exchange as groww_exchange,totp_code
import time
from kotak_readonly import authenticate,fetch_reports,NeoError,login_inputs
from threading import Lock
from kotak_quotes import attach_quotes
from groww_readonly import fetch_reports as groww_reports,client_code
from groww_quotes import attach as attach_groww_quotes,attach_holding_quotes
from kotak_portfolio_report import portfolio_totals
GROWW_FETCH_LOCK=Lock()

def groww_saved_fetch_once(profile,ucc,cached=None,*,valuation_exchange=None):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        expiry=None
        access=cached
        if access is None:
            access,expiry=groww_exchange(session,profile["access_token"],"totp-secret",profile["totp_secret"],return_expiry=True)
        report=attach_groww_quotes(session,access,groww_reports(session,access,ucc))
        if valuation_exchange:attach_holding_quotes(session,access,report,valuation_exchange)
        return report,access,expiry

def groww_fetch_once(access_token,ucc,*,valuation_exchange=None):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        report=attach_groww_quotes(session,access_token,groww_reports(session,access_token,ucc))
        if valuation_exchange:attach_holding_quotes(session,access_token,report,valuation_exchange)
        return report

from execution_safety import describe,assess
from order_intents import same_intent,public_intent
from routing_preferences import parse as parse_routing, public as public_routing, resolve_probe_route
from dedicated_feed_worker import FeedKey
from groww_chart_transport import chart_factory, market_chart_factory
from groww_market_window import market_window_seconds
from chart_sessions import CHART_INTERVALS
from groww_stream import GrowwLtpSnapshots
from paper_feed_probe import selected_source, sample_groww
from groww_paper_candles import bounds as paper_candle_bounds, fetch as fetch_paper_candles
from groww_paper_mapping import resolve_options
from groww_builder_feed import GrowwPaperFeed,PaperMinuteCache
GROWW_PAPER_CACHE=PaperMinuteCache()
from groww_instruments import download as download_groww_catalog, parse as parse_groww_catalog

def groww_paper_probe_once(access,ucc,exchange,spot_symbol,spot_token,now,min_dte,*,credential_reader=None):
    import requests
    paper_candle_bounds(now)
    with requests.Session() as session:
        session.trust_env=False
        catalog,_=parse_groww_catalog(download_groww_catalog(session))
        def read(ex,seg,symbol):
            if credential_reader is not None and credential_reader()!=(access,ucc):
                raise ValueError("paper source changed")
            sample=fetch_paper_candles(session,access,ucc,exchange=ex,segment=seg,groww_symbol=symbol,now=now)
            if credential_reader is not None and credential_reader()!=(access,ucc):
                raise ValueError("paper source changed")
            return sample
        return sample_groww(catalog,exchange=exchange,spot_symbol=spot_symbol,spot_token=spot_token,
            now=now,min_dte=min_dte,read=read,resolve=resolve_options,bounds=paper_candle_bounds)

import json

# One interactive broker fetch at a time per process; no queued retries.
KOTAK_FETCH_LOCK=Lock()

def kotak_fetch_once(consumer,mobile,ucc,totp,mpin):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        base,headers=authenticate(session,consumer,mobile,ucc,totp,mpin)
        return attach_quotes(session,base,consumer,fetch_reports(session,base,headers))


def kotak_open_read_session(consumer,mobile,ucc,totp,mpin):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        base,headers=authenticate(session,consumer,mobile,ucc,totp,mpin)
        return base,headers,attach_quotes(session,base,consumer,fetch_reports(session,base,headers))

def kotak_refresh_read_session(base,headers,consumer):
    import requests
    with requests.Session() as session:
        session.trust_env=False
        return attach_quotes(session,base,consumer,fetch_reports(session,base,headers))


PROVIDERS=("upstox","dhan","angel","fyers","breeze","shoonya","kotak","zerodha","flattrade","groww")
def q(c,s,/,**p):return c.execute(text(s),p)
def uid(value):
    try:return uuid.UUID(value)
    except (ValueError,TypeError,AttributeError):raise Denied("invalid_id") from None
def ticker(symbol,exchange):
    if not isinstance(symbol,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",symbol) or exchange not in ("NSE","BSE"):
        raise Denied("invalid_instrument")
    return symbol,exchange
def positive(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,6})?",value):
        raise Denied("invalid_number")
    n=Decimal(value)
    if n<=0:raise Denied("invalid_number")
    return n
def revision(value):
    if type(value) is not int or not 1<=value<2147483647:raise Denied("invalid_revision")
    return value

