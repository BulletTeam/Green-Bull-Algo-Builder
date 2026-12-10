"""Transaction cost and execution-quality math. Pure and side-effect free.

No statutory rate is hardcoded: every component comes from a caller-supplied
schedule carrying its own source and effective date. A component absent from
the schedule is reported as unknown and never silently treated as zero.
"""
from datetime import date
from decimal import Decimal, InvalidOperation

SIDES = ('BUY', 'SELL')
COMPONENTS = ('brokerage', 'stt', 'exchange', 'sebi', 'stamp', 'other')
_BPS = Decimal(10000)
_MIN_POSITIVE = Decimal("0.0000000001")
_LIMIT = Decimal("1e30")
_HYPOTHETICAL = "not_applicable_hypothetical"


def _d(v, name, lo=Decimal(0)):
    if type(v) not in (int, float, str, Decimal):
        raise ValueError('invalid ' + name)
    raw=str(v)
    if not raw or len(raw)>96:
        raise ValueError('invalid ' + name)
    try:
        x = Decimal(raw)
    except InvalidOperation:
        raise ValueError('invalid ' + name) from None
    if not x.is_finite() or x < lo or x.copy_abs()>_LIMIT or (x and x.adjusted() < -18):
        raise ValueError('invalid ' + name)
    return x


def _rule(name, r):
    if not isinstance(r, dict) or set(r) - {'pct', 'flat', 'cap', 'sides', 'gst'}:
        raise ValueError('invalid rule ' + name)
    if 'pct' not in r and 'flat' not in r:
        raise ValueError('invalid rule ' + name)
    sides = r.get('sides', SIDES)
    if (not isinstance(sides,(tuple,list)) or not 1<=len(sides)<=2
            or any(side not in SIDES for side in sides) or len(set(sides))!=len(sides)):
        raise ValueError('invalid sides ' + name)
    if "gst" in r and type(r["gst"]) is not bool:
        raise ValueError("invalid GST flag "+name)
    return (_d(r.get('pct', 0), name + ' pct'), _d(r.get('flat', 0), name + ' flat'),
            None if r.get('cap') is None else _d(r['cap'], name + ' cap'), sides, bool(r.get('gst')))


def _day(value):
    if not isinstance(value,str) or len(value)!=10:
        raise ValueError("invalid fee date")
    try:result=date.fromisoformat(value)
    except ValueError:raise ValueError("invalid fee date") from None
    if result.isoformat()!=value:raise ValueError("invalid fee date")
    return result


def validate_schedule(s, *, as_of=None):
    if (not isinstance(s,dict) or not isinstance(s.get("source"),str)
            or not s["source"].strip() or len(s["source"])>400 or not s.get("effective_from")):
        raise ValueError('schedule needs source and effective_from')
    effective=s["effective_from"]
    day=None if effective==_HYPOTHETICAL else _day(effective)
    if as_of is not None and (day is None or day>_day(as_of)):
        raise ValueError("fee schedule not effective on the observation date")
    rules = s.get('rules')
    if not isinstance(rules, dict) or set(rules) - set(COMPONENTS):
        raise ValueError('invalid rules')
    parsed = {k: _rule(k, v) for k, v in rules.items()}
    gst = None if s.get('gst_pct') is None else _d(s['gst_pct'], 'gst_pct')
    if gst is None and any(p[4] for p in parsed.values()):
        raise ValueError('gst_pct required')
    return parsed, gst


def fill_cost(schedule, side, qty, price, *, as_of=None):
    """Cost of one fill. Returns components, total (known only) and unknowns."""
    parsed, gst = validate_schedule(schedule,as_of=as_of)
    if side not in SIDES:
        raise ValueError('invalid side')
    q, p = _d(qty, 'qty'), _d(price, 'price')
    if q == 0 or p == 0:
        raise ValueError('invalid fill')
    turnover = q * p
    comp, taxable = {}, Decimal(0)
    for name in COMPONENTS:
        rule = parsed.get(name)
        if rule is None:
            continue
        pct, flat, cap, sides, gst_on = rule
        v = Decimal(0) if side not in sides else turnover * pct / 100 + flat
        if cap is not None and v > cap:
            v = cap
        comp[name] = v
        if gst_on:
            taxable += v
    if gst is not None:
        comp['gst'] = taxable * gst / 100
    unknown = [n for n in COMPONENTS if n not in parsed]
    total = sum(comp.values(), Decimal(0))
    return {'turnover': turnover, 'components': comp, 'total': total, 'unknown': unknown,
            'cost_bps': total / turnover * _BPS, 'source': schedule['source'],
            'cost_coverage': 'partial' if unknown else 'configured',
            'effective_from': schedule['effective_from']}


def slippage_bps(side, reference, fill):
    """Signed adverse slippage in bps: positive means worse than reference."""
    if side not in SIDES:
        raise ValueError('invalid side')
    r,f=_d(reference,'reference',_MIN_POSITIVE),_d(fill,'fill',_MIN_POSITIVE)
    diff = f - r if side == 'BUY' else r - f
    return diff / r * _BPS


def execution_quality(schedule, side, qty, reference, fills, *, as_of=None):
    """fills: [(qty, price)]. Slippage vs reference, VWAP, shortfall and cost."""
    q=_d(qty,'qty',_MIN_POSITIVE)
    if side not in SIDES:raise ValueError('invalid side')
    if fills is not None and (not isinstance(fills,(list,tuple)) or len(fills)>1000):
        raise ValueError('invalid fill collection')
    if not fills:
        return {'status': 'no_fills', 'filled_qty': Decimal(0), 'unfilled_qty': q}
    n, val, cost = Decimal(0), Decimal(0), Decimal(0)
    unknown = None
    for row in fills:
        if not isinstance(row,(list,tuple)) or len(row)!=2:raise ValueError("invalid fill row")
        fq,fp=row
        c=fill_cost(schedule,side,fq,fp,as_of=as_of)
        n += _d(fq, 'qty')
        val += c['turnover']
        cost += c['total']
        unknown = c['unknown']
    if n > q:
        raise ValueError('overfilled')
    vwap = val / n
    ref = _d(reference, 'reference', _MIN_POSITIVE)
    sign = 1 if side == 'BUY' else -1
    shortfall = sign * (vwap - ref) * n
    return {'status': 'complete' if n == q else 'partial', 'filled_qty': n, 'unfilled_qty': q - n,
            'vwap': vwap, 'slippage_bps': slippage_bps(side, ref, vwap),
            'slippage_amount': shortfall, 'explicit_cost': cost,
            'implementation_shortfall': shortfall + cost, 'unknown_components': unknown,
            'cost_coverage': 'partial' if unknown else 'configured'}


def cost_stress(schedule, side, qty, reference, shocks_bps, *, as_of=None):
    """Model bounded adverse departures from a specified observed benchmark.

    Amounts are model values for a single hypothetical fill, never orders,
    statutory tariffs, broker fees, or forecasts. Unknown fees stay explicit.
    """
    if side not in SIDES:raise ValueError("invalid side")
    q,ref=_d(qty,"qty",_MIN_POSITIVE),_d(reference,"reference",_MIN_POSITIVE)
    if not isinstance(shocks_bps,(tuple,list)) or not 1<=len(shocks_bps)<=32:
        raise ValueError("provide one to 32 stress scenarios")
    levels=[_d(bps,"adverse slippage") for bps in shocks_bps]
    if len(set(levels))!=len(levels) or any(x>5000 for x in levels):
        raise ValueError("invalid or duplicate stress scenario")
    sign=1 if side=="BUY" else -1
    rows=[]
    for bps in sorted(levels):
        px=ref*(1+sign*bps/_BPS)
        fees=fill_cost(schedule,side,q,px,as_of=as_of)
        adverse=(px-ref)*q*sign
        rows.append({"shock_bps":bps,"modeled_fill":px,"known_fees":fees["total"],
                     "unknown_components":fees["unknown"],"slippage_amount":adverse,
                     "known_shortfall":fees["total"]+adverse,"cost_coverage":fees["cost_coverage"]})
    return {"basis":"single_hypothetical_fill","side":side,"reference":ref,"qty":q,
            "schedule_source":schedule["source"],"effective_from":schedule["effective_from"],
            "actual_fees":None,"execution_eligible":False,"scenarios":rows}


def round_trip_drag(gross_pnl, total_cost):
    """Cost as share of gross P&L; None when gross P&L is not positive."""
    g, c = _d(gross_pnl, 'gross_pnl', Decimal('-1e30')), _d(total_cost, 'total_cost')
    return {'net_pnl': g - c, 'cost_drag_pct': (c / g * 100) if g > 0 else None}
