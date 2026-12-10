"""Bounded optional risk terms attached to an exact option research draft.

All costs and lot sizes here are user assumptions unless an independent current
catalog receipt confirms the identity. No execution or broker credentials.
"""
from decimal import Decimal, InvalidOperation
import re

ROLES=("primary","hedge","adjustment","research")
MAX_BRANCHES=6
MAX_CELLS=189
MAX_COST=Decimal("1000000000000")


def decimal_value(v,lo,hi,places=4):
    """JSON-safe exact decimal text. Reject exponents and nonfinite values."""
    if not isinstance(v,str) or len(v)>32 or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?",v):
        raise ValueError("invalid research decimal")
    try:d=Decimal(v)
    except InvalidOperation:raise ValueError("invalid research decimal") from None
    if not d.is_finite() or not Decimal(str(lo))<=d<=Decimal(str(hi)) or d.as_tuple().exponent < -places:
        raise ValueError("research decimal outside bounds")
    return format(d,"f")


def integer(v,lo,hi):
    if type(v) is not int or not lo<=v<=hi:raise ValueError("invalid research integer")
    return v


def identity(leg):
    # Draft normalization is shared with the existing options model.
    return dict(expiry=leg["expiry"],option_type=leg["option_type"],
                strike=format(Decimal(str(leg["strike"])).normalize(),"f"),
                side=leg["side"],quantity=leg["quantity"],exchange_token=leg["exchange_token"])


def default_terms(draft):
    return dict(legs=[dict(identity=identity(l),role="research",lot_size=None,
                           entry_cost="0",exit_cost="0") for l in draft["legs"]],
                branches=[],grid=dict(spot_min_pct=-20,spot_max_pct=20,spot_step_pct=5,
                                      iv_shifts_pp=[-10,-5,0,5,10],elapsed_days=0,rate_shift_pp="0"))


def name(v):
    if not isinstance(v,str) or not 1<=len(v.strip())<=60 or any(ord(c)<32 for c in v):
        raise ValueError("invalid research branch name")
    return v.strip()


def validate_terms(raw,draft):
    from .lab_analytics import validate_draft
    draft=validate_draft(draft)
    if raw is None:return default_terms(draft)
    if not isinstance(raw,dict) or set(raw)!={"legs","branches","grid"}:
        raise ValueError("invalid option risk terms")
    if not isinstance(raw["legs"],list) or len(raw["legs"])!=len(draft["legs"]):
        raise ValueError("risk terms must bind every exact selected leg")
    legs=[]
    for item,leg in zip(raw["legs"],draft["legs"]):
        if not isinstance(item,dict) or set(item)!={"identity","role","lot_size","entry_cost","exit_cost"}:
            raise ValueError("invalid leg risk terms")
        expected=identity(leg)
        supplied=item["identity"]
        if not isinstance(supplied,dict) or supplied!=expected or type(supplied.get("quantity")) is not int:
            raise ValueError("risk terms do not match selected leg identity")
        role=item["role"]
        if role not in ROLES:raise ValueError("invalid research leg role")
        size=item["lot_size"]
        if size is not None:
            integer(size,1,1000000)
            if leg["quantity"]%size:raise ValueError("research quantity not divisible by assumed lot size")
        legs.append(dict(identity=expected,role=role,lot_size=size,
                         entry_cost=decimal_value(item["entry_cost"],0,MAX_COST,2),
                         exit_cost=decimal_value(item["exit_cost"],0,MAX_COST,2)))
    branches=raw["branches"]
    if not isinstance(branches,list) or len(branches)>MAX_BRANCHES:
        raise ValueError("too many research branches")
    result=[];seen=set()
    for item in branches:
        if not isinstance(item,dict) or set(item)!={"name","spot_shift_pct","elapsed_days","rate_shift_pp","iv_shifts_pp"}:
            raise ValueError("invalid research branch")
        title=name(item["name"])
        if title.casefold() in seen:raise ValueError("duplicate branch name")
        seen.add(title.casefold())
        shifts=item["iv_shifts_pp"]
        if not isinstance(shifts,list) or len(shifts)!=len(legs):
            raise ValueError("one IV shift required for each exact leg")
        result.append(dict(name=title,spot_shift_pct=decimal_value(item["spot_shift_pct"],-90,200,2),
                           elapsed_days=integer(item["elapsed_days"],0,365),
                           rate_shift_pp=decimal_value(item["rate_shift_pp"],-20,20,2),
                           iv_shifts_pp=[decimal_value(v,-100,100,2) for v in shifts]))
    grid=raw["grid"]
    if not isinstance(grid,dict) or set(grid)!={"spot_min_pct","spot_max_pct","spot_step_pct","iv_shifts_pp","elapsed_days","rate_shift_pp"}:
        raise ValueError("invalid sensitivity grid")
    low=integer(grid["spot_min_pct"],-90,200)
    high=integer(grid["spot_max_pct"],-90,200)
    step=integer(grid["spot_step_pct"],1,50)
    if high<=low or (high-low)%step or (high-low)//step+1>21:
        raise ValueError("grid requires two to twenty-one equally spaced spot points")
    shifts=grid["iv_shifts_pp"]
    if not isinstance(shifts,list) or not 1<=len(shifts)<=9:
        raise ValueError("one to nine IV shifts required")
    shifts=[integer(v,-100,100) for v in shifts]
    if shifts!=sorted(set(shifts)) or ((high-low)//step+1)*len(shifts)>MAX_CELLS:
        raise ValueError("invalid or oversized sensitivity grid")
    return dict(legs=legs,branches=result,
                grid=dict(spot_min_pct=low,spot_max_pct=high,spot_step_pct=step,iv_shifts_pp=shifts,
                          elapsed_days=integer(grid["elapsed_days"],0,365),
                          rate_shift_pp=decimal_value(grid["rate_shift_pp"],-20,20,2)))


def normalize_context(kind,draft,terms):
    if kind!="options" or draft is None:raise ValueError("risk terms require an option draft")
    return validate_terms(terms,draft)


def total_cost(terms):
    return sum((Decimal(l["entry_cost"])+Decimal(l["exit_cost"]) for l in terms["legs"]),Decimal(0))


def decimal_draft(draft):
    """Canonical receipt representation; no float-dependent browser digests."""
    from .lab_analytics import validate_draft
    d=validate_draft(draft)
    return dict(underlying=d["underlying"],spot=str(d["spot"]),valuation_day=d["valuation_day"],
                rate_pct=str(d["rate_pct"]),legs=[dict(identity(l),entry=str(l["entry"]),
                iv_pct=str(l["iv_pct"])) for l in d["legs"]])
