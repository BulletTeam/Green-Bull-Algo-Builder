"""Point-in-time valuation from caller-supplied, filing-dated financial statements.

All amounts and prices must be in the same currency, absolute units (not
lakhs/crores), on a compatible ordinary-share basis. No DB, I/O, estimated
values, price fetching or trading authority. Income and dividend flows must
be full-year or trailing-twelve-month observations, not quarterly/YTD flows.
Each balance is a point-in-time amount. Price and shares are observations
asserted by the caller to apply at as_of, not independently verified quotes.

filings: iterable of mappings with statement_id, statement_type
("income", "balance", "dividend"), filing_date, period_end, period_type
("annual", "ttm" for flows; "instant" for balances), and values mapping.
Required value keys: net_income (ordinary-share attributable), book_equity
(ordinary-share attributable), total_debt (interest-bearing), cash_and_equivalents,
ebitda, dividends_per_share (ordinary cash dividends over the full period).
All ratios are Decimal or None; dividend_yield is a percentage.
"""
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, localcontext


def _day(value):
    if isinstance(value,date) and not isinstance(value,datetime):
        return value
    if isinstance(value,str):
        parsed=date.fromisoformat(value)
        if parsed.isoformat()==value:
            return parsed
    raise ValueError("expected ISO calendar date")


def _number(value):
    if isinstance(value,bool) or not isinstance(value,(Decimal,int,float,str)):
        raise ValueError("invalid numeric input")
    try:
        raw=str(value)
        if len(raw)>100:
            raise ValueError("numeric input too long")
        result=Decimal(raw)
    except (InvalidOperation,ValueError,OverflowError):
        raise ValueError("invalid numeric input") from None
    if not result.is_finite() or abs(result)>Decimal("1e30") or (result and abs(result)<Decimal("1e-18")):
        raise ValueError("numeric input outside finite supported range")
    return result


def _point_input(name,value,as_of,*,integer=False):
    proof={"source":"caller_as_of","as_of":as_of.isoformat(),"field":name,"value":None}
    if value is None:
        return None,"missing_"+name,proof
    try:
        number=_number(value)
        proof["value"]=number
        if number<=0 or (integer and number!=number.to_integral_value()):
            raise ValueError("nonpositive or fractional input")
    except ValueError:
        return None,"invalid_"+name,proof
    return number,None,proof


def _select(filings,kind,as_of,max_age):
    """Latest period, then latest known filing; never fall back past a bad filing."""
    candidates=[]
    for row in filings:
        if row.get("statement_type")!=kind:
            continue
        try:
            filed=_day(row.get("filing_date"))
        except (ValueError,TypeError,OverflowError):
            # Unknown publication time cannot be used or safely ordered.
            return None,"invalid_"+kind+"_filing_date"
        if filed>as_of:
            continue
        try:
            period=_day(row.get("period_end"))
            if period>filed:
                raise ValueError("filing predates period")
            sid=row.get("statement_id")
            if not isinstance(sid,str) or not sid.strip() or len(sid)>256:
                raise ValueError("missing statement identity")
            basis=row.get("period_type")
            if basis not in (("instant",) if kind=="balance" else ("annual","ttm")):
                # Quarterly/YTD records are not annual earnings or dividends.
                continue
            if not isinstance(row.get("values"),Mapping):
                raise ValueError("invalid statement values")
        except (ValueError,TypeError,OverflowError):
            return None,"invalid_"+kind+"_statement"
        candidates.append((period,filed,row))
    if not candidates:
        return None,"missing_"+kind+"_filing_as_of"
    latest=max((p,f) for p,f,_ in candidates)
    matches=[r for p,f,r in candidates if (p,f)==latest]
    # Equal period and publication date with different economic data is
    # ambiguous; input ordering or ID spelling must not choose a winner.
    first=matches[0]
    if any(r["period_type"]!=first["period_type"] or r["values"]!=first["values"]
           for r in matches[1:]):
        return None,"conflicting_"+kind+"_filings"
    selected=min(matches,key=lambda r:r["statement_id"])
    if max_age is not None and (as_of-latest[0]).days>max_age:
        return selected,"stale_"+kind+"_statement"
    return selected,None


def _field(selection,field,kind):
    row,error=selection
    proof={"source":"filing","statement_type":kind,"statement_id":None,
           "filing_date":None,"period_end":None,"period_type":None,
           "field":field,"value":None}
    if row is None:
        return None,error,proof
    proof.update(statement_id=row["statement_id"],filing_date=_day(row["filing_date"]).isoformat(),
                 period_end=_day(row["period_end"]).isoformat(),period_type=row["period_type"])
    raw=row["values"].get(field)
    if raw is None:
        return None,error or "missing_"+field,proof
    try:
        value=_number(raw)
        proof["value"]=value
    except ValueError:
        return None,error or "invalid_"+field,proof
    return (None,error,proof) if error else (value,None,proof)


def _ratio(inputs,formula,unit,compute,*,positive=(),nonnegative=()):
    evidence={name:triple[2] for name,triple in inputs.items()}
    reasons=[triple[1] for triple in inputs.values() if triple[1]]
    values={name:triple[0] for name,triple in inputs.items()}
    for field in positive:
        value=values[field]
        if value is not None and value<=0:
            reasons.append(("negative_" if value<0 else "zero_")+field)
    for field in nonnegative:
        value=values[field]
        if value is not None and value<0:
            reasons.append("negative_"+field)
    reasons=list(dict.fromkeys(reasons))
    result={"value":None,"reason":reasons[0] if reasons else None,
            "reasons":reasons,"status":"unavailable" if reasons else "observed",
            "formula":formula,"unit":unit,"evidence":evidence}
    if not reasons:
        with localcontext() as ctx:
            ctx.prec=50
            result["value"]=compute(values)
    return result


def valuation_ratios(*,as_of,price,shares_outstanding,filings,max_statement_age_days=550):
    """Calculate independent ratios with exact selected-input evidence.

    Default staleness: period_end more than 550 calendar days before as_of.
    Override the age threshold explicitly (None disables age checking).
    A newer eligible restatement supersedes an earlier one, but a filing
    after as_of is excluded before examining its period or financial values.
    No substitution of older statements when the chosen one lacks a field.
    EV is the simple debt-plus-market-cap-minus-cash definition; it excludes
    minority interest, preferred equity and other adjustments not provided.
    """
    as_of=_day(as_of)
    if max_statement_age_days is not None and (
            type(max_statement_age_days) is not int or max_statement_age_days<0):
        raise ValueError("invalid statement age threshold")
    rows=list(filings) if filings is not None else []
    if any(not isinstance(row,Mapping) or row.get("statement_type") not in
           ("income","balance","dividend") for row in rows):
        raise ValueError("invalid filing collection")
    income=_select(rows,"income",as_of,max_statement_age_days)
    balance=_select(rows,"balance",as_of,max_statement_age_days)
    dividend=_select(rows,"dividend",as_of,max_statement_age_days)
    px=_point_input("price",price,as_of)
    shares=_point_input("shares_outstanding",shares_outstanding,as_of,integer=True)
    earnings=_field(income,"net_income","income")
    equity=_field(balance,"book_equity","balance")
    debt=_field(balance,"total_debt","balance")
    cash=_field(balance,"cash_and_equivalents","balance")
    ebitda=_field(income,"ebitda","income")
    dps=_field(dividend,"dividends_per_share","dividend")
    common={"price":px,"shares_outstanding":shares}
    cap=lambda v:v["price"]*v["shares_outstanding"]
    return {
        "as_of":as_of.isoformat(),
        "max_statement_age_days":max_statement_age_days,
        "pe":_ratio(dict(common,net_income=earnings),"price * shares / net_income","multiple",
                    lambda v:cap(v)/v["net_income"],positive=("net_income",)),
        "pb":_ratio(dict(common,book_equity=equity),"price * shares / book_equity","multiple",
                    lambda v:cap(v)/v["book_equity"],positive=("book_equity",)),
        "ev_ebitda":_ratio(dict(common,total_debt=debt,cash_and_equivalents=cash,ebitda=ebitda),
                           "(price * shares + total_debt - cash_and_equivalents) / ebitda","multiple",
                           lambda v:(cap(v)+v["total_debt"]-v["cash_and_equivalents"])/v["ebitda"],
                           positive=("ebitda",),nonnegative=("total_debt","cash_and_equivalents")),
        "dividend_yield":_ratio({"price":px,"dividends_per_share":dps},"100 * dividends_per_share / price",
                                "percent",lambda v:Decimal(100)*v["dividends_per_share"]/v["price"],
                                nonnegative=("dividends_per_share",)),
    }
