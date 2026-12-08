"""Exact historical research catalog and completed candles from Groww.

Uses the documented /historical/expiries, /historical/contracts and existing
/historical/candles routes. The caller owns the authenticated account lease.
Never synthesizes an unlisted contract or requests an order. Historical
contract list does not certify lot size, tick size or exchange session status.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import re
from .groww_paper_candles import IST, EPOCH, _fetch_verified
from .groww_readonly import payload
from gb_backend.ai.lab_analytics import INDEXES
from gb_backend.ai.market_workbench import iso_day,decimal

MONTHS=('Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec')


def headers(token):
    return {'Authorization':'Bearer '+token,'Accept':'application/json','X-API-VERSION':'1.0'}


def expiry_list(session,token,underlying,year,month,today):
    if (type(today) is not date or underlying not in INDEXES or type(year) is not int or not 2020<=year<=today.year
            or type(month) is not int or not 1<=month<=12 or (year,month)>(today.year,today.month)):
        raise ValueError('invalid historical expiry selection')
    exchange,symbol=INDEXES[underlying]
    r=payload(session,headers(token),'/historical/expiries',dict(exchange=exchange,underlying_symbol=symbol,year=year,month=month))
    values=r.get('expiries')
    if not isinstance(values,list) or len(values)>62:raise ValueError('invalid historical expiry response')
    result=[]
    for raw in values:
        d=date.fromisoformat(iso_day(raw))
        if (d.year,d.month)!=(year,month):raise ValueError('expiry outside selected month')
        result.append(raw)
    if len(set(result))!=len(result):raise ValueError('duplicate historical expiry')
    return sorted(result)


def contract_list(session,token,underlying,expiry):
    if underlying not in INDEXES:raise ValueError('unsupported underlying')
    d=date.fromisoformat(iso_day(expiry));exchange,symbol=INDEXES[underlying]
    # Exact identity must be confirmed by the provider list. The constructed
    # prefix is a validator, NOT permission to fetch an invented symbol.
    prefix=f'{exchange}-{symbol}-{d.day:02}{MONTHS[d.month-1]}{d.year%100:02}-'
    r=payload(session,headers(token),'/historical/contracts',dict(exchange=exchange,underlying_symbol=symbol,expiry_date=expiry))
    values=r.get('contracts')
    if not isinstance(values,list) or len(values)>10000:raise ValueError('invalid historical contract response')
    result=[];seen=set();symbols=set()
    for raw in values:
        if not isinstance(raw,str) or len(raw)>120 or not raw.startswith(prefix):raise ValueError('historical contract scope mismatch')
        if raw in symbols:raise ValueError('duplicate historical contract symbol')
        symbols.add(raw)
        suffix=raw[len(prefix):]
        if suffix=='FUT':continue
        match=re.fullmatch(r'([0-9]{1,12}(?:\.[0-9]{1,6})?)-(CE|PE)',suffix)
        if not match:raise ValueError('invalid historical option symbol')
        strike=decimal(match[1],'.01',10000000);side=match[2];key=(strike,side)
        if key in seen:raise ValueError('ambiguous historical option identity')
        seen.add(key);result.append(dict(symbol=raw,expiry=expiry,strike=str(strike),option_type=side,exchange=exchange,lot_size=None,tick_size=None))
    return sorted(result,key=lambda r:(Decimal(r['strike']),r['option_type']))


def completed_sample(sample,session_day,*,option=False):
    """Bind the transport's rows and coverage to the exact completed session."""
    if (not isinstance(sample,dict) or sample.get("execution_eligible") is not False
            or sample.get("continuity_verified") is not False):
        raise ValueError("invalid historical sample authority")
    rows=sample.get("rows")
    if (not isinstance(rows,list) or len(rows)>375 or type(sample.get("expected_minutes")) is not int
            or sample["expected_minutes"]!=375 or type(sample.get("missing_minutes")) is not int
            or sample["missing_minutes"]!=375-len(rows)):
        raise ValueError("invalid historical sample coverage")
    first=(datetime.combine(session_day,time(9,15))-EPOCH)//timedelta(minutes=1)
    previous=first-1
    for row in rows:
        if (not isinstance(row,(list,tuple)) or len(row)!=(7 if option else 6)
                or type(row[0]) is not int or not first<=row[0]<first+375 or row[0]<=previous):
            raise ValueError("historical sample outside selected session")
        previous=row[0]
    return sample


def completed_session(session,token,underlying,expiry,selected,day,now):
    """One completed nominal session, at most four exact option symbols.

    Fetch spot once and each option through the shared strict candle parser.
    No missing minute is forward-filled; OI is retained only for FNO.
    """
    if underlying not in INDEXES:raise ValueError('unsupported underlying')
    expiry_date=date.fromisoformat(iso_day(expiry));session_day=date.fromisoformat(iso_day(day))
    if not isinstance(now,datetime) or now.utcoffset() is None:raise ValueError("aware clock required")
    today=now.astimezone(IST).date()
    if not date(2020,1,1)<=session_day<today or session_day>expiry_date or session_day.weekday()>=5:
        raise ValueError('choose a completed nominal historical weekday before or on expiry')
    if not isinstance(selected,list) or not 1<=len(selected)<=4 or any(not isinstance(x,str) or len(x)>120 for x in selected) or len(set(selected))!=len(selected):
        raise ValueError('select one to four exact historical contracts')
    if expiry not in expiry_list(session,token,underlying,expiry_date.year,expiry_date.month,today):raise ValueError('unlisted historical expiry')
    catalog={r['symbol']:r for r in contract_list(session,token,underlying,expiry)}
    if set(selected)-set(catalog):raise ValueError('unlisted historical contract')
    exchange,symbol=INDEXES[underlying];cutoff=datetime.combine(session_day,time(15,30),tzinfo=IST)
    spot=completed_sample(_fetch_verified(session,token,exchange=exchange,segment='CASH',groww_symbol=f'{exchange}-{symbol}',now=cutoff),session_day)
    items=[]
    for name in selected:
        sample=completed_sample(_fetch_verified(session,token,exchange=exchange,segment='FNO',groww_symbol=name,now=cutoff,include_oi=True),session_day,option=True)
        items.append(dict(contract=catalog[name],sample=sample))
    return dict(underlying=underlying,day=day,expiry=expiry,spot=spot,items=items,source='groww_completed_minute_history',calendar_verified=False,live=False,execution_eligible=False)
