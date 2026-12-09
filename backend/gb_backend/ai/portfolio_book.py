"""Typed portfolio position-book context, independent of recorded holdings.

Research positions are explicit assumptions. Nothing in this module can change
manual holdings, resolve broker orders or provide live account exposure.
"""
from datetime import date
from decimal import Decimal, InvalidOperation
from .instrument_research import MAX_BARS
import re

MAX_POSITIONS=8
MAX_SCENARIOS=6
MAX_CASH=Decimal("1000000000000")
MAX_QUANTITY=Decimal("99999999999999.999999")
MAX_PRICE=MAX_QUANTITY
MAX_SHOCK=Decimal("200")
MIN_SHOCK=Decimal("-100")
SECTOR_RE=re.compile(r"[A-Za-z0-9][A-Za-z0-9 &().,_/-]{0,59}\Z")


def decimal_text(value, lo, hi, places=4):
    """Accept decimal strings only; avoid browser float rounding and exponent abuse."""
    if not isinstance(value,str) or len(value)>32 or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?",value):
        raise ValueError("invalid decimal input")
    try:
        d=Decimal(value)
    except InvalidOperation:
        raise ValueError("invalid decimal input") from None
    if not d.is_finite() or not lo<=d<=hi or d.as_tuple().exponent < -places:
        raise ValueError("decimal outside research bounds")
    return format(d,"f")


def key(row):
    return row["exchange"]+":"+row["symbol"]


def validate_book(kind,members,value):
    if value is None:return None
    if kind!="portfolio" or not isinstance(value,dict) or set(value)!={"cash","positions","scenarios"}:
        raise ValueError("invalid position book")
    from .lab_layout import selection
    members,_=selection("portfolio",members,None)
    cash=decimal_text(value["cash"],Decimal(0),MAX_CASH,2)
    allowed={key(m) for m in members}
    raw=value["positions"]
    if not isinstance(raw,list) or len(raw)>MAX_POSITIONS:
        raise ValueError("invalid positions")
    positions=[]
    seen=set()
    for row in raw:
        if not isinstance(row,dict) or set(row)!={"instrument","quantity","entry_price","sector"}:
            raise ValueError("invalid position")
        identity=row["instrument"]
        if not isinstance(identity,str) or identity not in allowed or identity in seen:
            raise ValueError("position must identify a unique selected member")
        seen.add(identity)
        sector=row["sector"]
        if sector is not None:
            if not isinstance(sector,str) or not SECTOR_RE.fullmatch(sector.strip()):
                raise ValueError("invalid user sector classification")
            sector=sector.strip()
        positions.append(dict(instrument=identity,
            quantity=decimal_text(row["quantity"],Decimal("0.000001"),MAX_QUANTITY,6),
            entry_price=None if row["entry_price"] is None else decimal_text(row["entry_price"],Decimal("0.000001"),MAX_PRICE,6),
            sector=sector))
    raw_scenarios=value["scenarios"]
    if not isinstance(raw_scenarios,list) or len(raw_scenarios)>MAX_SCENARIOS:
        raise ValueError("invalid scenarios")
    scenarios=[]
    names=set()
    for row in raw_scenarios:
        if not isinstance(row,dict) or set(row)!={"name","shocks","cost"}:
            raise ValueError("invalid position scenario")
        name=row["name"]
        if not isinstance(name,str) or not 1<=len(name.strip())<=60 or any(ord(c)<32 for c in name):
            raise ValueError("invalid scenario name")
        name=name.strip()
        if name.casefold() in names:raise ValueError("duplicate scenario name")
        names.add(name.casefold())
        shocks=row["shocks"]
        if not isinstance(shocks,dict) or not set(shocks)<=seen:
            raise ValueError("shock references require selected positions")
        scenarios.append(dict(name=name,shocks={k:decimal_text(v,MIN_SHOCK,MAX_SHOCK,2) for k,v in shocks.items()},
            cost=decimal_text(row["cost"],Decimal(0),MAX_CASH,2)))
    # Use selected-member order, independent of client input order.
    by_key={p["instrument"]:p for p in positions}
    return dict(cash=cash,positions=[by_key[key(m)] for m in members if key(m) in by_key],
                scenarios=scenarios)


def validated_close_history(result,member):
    """Exact selected identity and strictly ordered stored price observations."""
    if (not isinstance(result,dict) or result.get("exchange")!=member["exchange"]
            or result.get("symbol")!=member["symbol"]
            or any(result.get(k) is not None and result.get(k) is not False
                   for k in ("live","execution_eligible"))):
        raise ValueError("portfolio price evidence scope mismatch")
    bars=result.get("bars")
    if not isinstance(bars,list) or len(bars)>MAX_BARS:
        raise ValueError("invalid portfolio observation bound")
    out={};last=None
    for bar in bars:
        try:
            day=bar["day"];parsed=date.fromisoformat(day)
            raw=bar["close"]
            if type(raw) not in (str,int,float,Decimal):raise ValueError("invalid price type")
            raw=str(raw)
            if len(raw)>64 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?",raw):
                raise ValueError("invalid price representation")
            value=Decimal(raw)
        except (KeyError,TypeError,ValueError,InvalidOperation) as exc:
            raise ValueError("invalid stored price evidence") from exc
        if (parsed.isoformat()!=day or (last is not None and day<=last)
                or not value.is_finite() or not Decimal("0.00000001")<=value<Decimal("1e12")):
            raise ValueError("invalid stored price evidence")
        out[day]=value;last=day
    return out


def interval_coverage(days):
    """Calendar durations of observed intervals, never inferred trading sessions."""
    parsed=[date.fromisoformat(d) for d in days]
    gaps=[(b-a).days for a,b in zip(parsed,parsed[1:])]
    if any(g<=0 for g in gaps):raise ValueError("invalid observation chronology")
    return dict(first_day=days[0] if days else None,last_day=days[-1] if days else None,
                observed_intervals=len(gaps),elapsed_calendar_days=sum(gaps) if gaps else None,
                shortest_calendar_days=min(gaps) if gaps else None,
                longest_calendar_days=max(gaps) if gaps else None,
                equal_duration=len(set(gaps))==1 if gaps else None)


def imported_book(evidence):
    """Copy exact bounded recorded quantities and cost basis, not identifiers."""
    if not isinstance(evidence,list) or len(evidence)>MAX_POSITIONS:
        raise ValueError("invalid imported positions")
    def exact(value,bound):
        # Database fixed-point strings may contain insignificant trailing
        # zeros. Strip those without Decimal.normalize() context rounding.
        if not isinstance(value,str) or len(value)>32 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",value):
            raise ValueError("invalid recorded holding decimal")
        value=value.rstrip("0").rstrip(".") if "." in value else value
        return decimal_text(value,Decimal("0.000001"),bound,6)
    members=[];positions=[]
    for row in evidence:
        if not isinstance(row,dict):raise ValueError("invalid recorded holding")
        try:
            members.append(dict(exchange=row["exchange"],symbol=row["symbol"],weight="1"))
            positions.append(dict(instrument=key(row),quantity=exact(row["quantity"],MAX_QUANTITY),
                entry_price=exact(row["average_price"],MAX_PRICE),sector=None))
        except (KeyError,TypeError) as exc:
            raise ValueError("invalid recorded holding") from exc
    return validate_book("portfolio",members,dict(cash="0",positions=positions,scenarios=[]))
