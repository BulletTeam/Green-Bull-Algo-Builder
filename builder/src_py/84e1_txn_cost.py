# ============================================================
# Transaction cost + execution quality (GB-04-11). Same math as
# backend/gb_backend/execution/transaction_cost.py; parity is enforced by
# backend/test_transaction_cost.py. No statutory rate is hardcoded.
# ============================================================
from decimal import Decimal as _TcD, InvalidOperation as _TcInv

tc_SIDES = ('BUY', 'SELL')
tc_COMPONENTS = ('brokerage', 'stt', 'exchange', 'sebi', 'stamp', 'other')
tc_BPS = _TcD(10000)


def tc_d(v, name, lo=_TcD(0)):
    if isinstance(v, bool) or v is None:
        raise ValueError('invalid ' + name)
    try:
        x = _TcD(str(v))
    except _TcInv:
        raise ValueError('invalid ' + name) from None
    if not x.is_finite() or x < lo:
        raise ValueError('invalid ' + name)
    return x


def tc_rule(name, r):
    if not isinstance(r, dict) or set(r) - {'pct', 'flat', 'cap', 'sides', 'gst'}:
        raise ValueError('invalid rule ' + name)
    if 'pct' not in r and 'flat' not in r:
        raise ValueError('invalid rule ' + name)
    sides = tuple(r.get('sides', tc_SIDES))
    if not sides or any(s not in tc_SIDES for s in sides):
        raise ValueError('invalid sides ' + name)
    return (tc_d(r.get('pct', 0), name + ' pct'), tc_d(r.get('flat', 0), name + ' flat'),
            None if r.get('cap') is None else tc_d(r['cap'], name + ' cap'), sides, bool(r.get('gst')))


def tc_validate_schedule(s):
    if not isinstance(s, dict) or not s.get('source') or not s.get('effective_from'):
        raise ValueError('schedule needs source and effective_from')
    rules = s.get('rules')
    if not isinstance(rules, dict) or set(rules) - set(tc_COMPONENTS):
        raise ValueError('invalid rules')
    parsed = {k: tc_rule(k, v) for k, v in rules.items()}
    gst = None if s.get('gst_pct') is None else tc_d(s['gst_pct'], 'gst_pct')
    if gst is None and any(p[4] for p in parsed.values()):
        raise ValueError('gst_pct required')
    return parsed, gst


def tc_fill_cost(schedule, side, qty, price):
    """Cost of one fill. Returns components, total (known only) and unknowns."""
    parsed, gst = tc_validate_schedule(schedule)
    if side not in tc_SIDES:
        raise ValueError('invalid side')
    q, p = tc_d(qty, 'qty'), tc_d(price, 'price')
    if q == 0 or p == 0:
        raise ValueError('invalid fill')
    turnover = q * p
    comp, taxable = {}, _TcD(0)
    for name in tc_COMPONENTS:
        rule = parsed.get(name)
        if rule is None:
            continue
        pct, flat, cap, sides, gst_on = rule
        v = _TcD(0) if side not in sides else turnover * pct / 100 + flat
        if cap is not None and v > cap:
            v = cap
        comp[name] = v
        if gst_on:
            taxable += v
    if gst is not None:
        comp['gst'] = taxable * gst / 100
    unknown = [n for n in tc_COMPONENTS if n not in parsed]
    total = sum(comp.values(), _TcD(0))
    return {'turnover': turnover, 'components': comp, 'total': total, 'unknown': unknown,
            'cost_bps': total / turnover * tc_BPS, 'source': schedule['source'],
            'effective_from': schedule['effective_from']}


def tc_slippage_bps(side, reference, fill):
    """Signed adverse slippage in bps: positive means worse than reference."""
    if side not in tc_SIDES:
        raise ValueError('invalid side')
    r, f = tc_d(reference, 'reference', _TcD('0.0000000001')), tc_d(fill, 'fill')
    diff = f - r if side == 'BUY' else r - f
    return diff / r * tc_BPS


def tc_execution_quality(schedule, side, qty, reference, fills):
    """fills: [(qty, price)]. Slippage vs reference, VWAP, shortfall and cost."""
    q = tc_d(qty, 'qty', _TcD('0.0000000001'))
    if not fills:
        return {'status': 'no_fills', 'filled_qty': _TcD(0), 'unfilled_qty': q}
    n, val, cost = _TcD(0), _TcD(0), _TcD(0)
    unknown = None
    for fq, fp in fills:
        c = tc_fill_cost(schedule, side, fq, fp)
        n += tc_d(fq, 'qty')
        val += c['turnover']
        cost += c['total']
        unknown = c['unknown']
    if n > q:
        raise ValueError('overfilled')
    vwap = val / n
    ref = tc_d(reference, 'reference', _TcD('0.0000000001'))
    sign = 1 if side == 'BUY' else -1
    shortfall = sign * (vwap - ref) * n
    return {'status': 'complete' if n == q else 'partial', 'filled_qty': n, 'unfilled_qty': q - n,
            'vwap': vwap, 'tc_slippage_bps': tc_slippage_bps(side, ref, vwap),
            'slippage_amount': shortfall, 'explicit_cost': cost,
            'implementation_shortfall': shortfall + cost, 'unknown_components': unknown}


def tc_round_trip_drag(gross_pnl, total_cost):
    """Cost as share of gross P&L; None when gross P&L is not positive."""
    g, c = tc_d(gross_pnl, 'gross_pnl', _TcD('-1e30')), tc_d(total_cost, 'total_cost')
    return {'net_pnl': g - c, 'cost_drag_pct': (c / g * 100) if g > 0 else None}


def tc_backtest_scenarios(D, raw, scenarios, progress=None):
    """Re-run the shared evaluator on user-selected model assumptions, never optimize."""
    if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= 6:
        raise ValueError("Select one to six cost scenarios")
    baseline = norm_settings(raw, source_interval=D.base)
    g = baseline["general"]
    seen = {"baseline"}
    specs = [("Baseline", 1.0, 1.0, 1.0, 0)]
    keys = {"name", "slippage_multiplier", "brokerage_multiplier", "charges_multiplier", "extra_delay_bars"}
    for item in scenarios:
        if not isinstance(item, dict) or set(item) - keys:
            raise ValueError("Invalid cost scenario fields")
        name = item.get("name")
        if not isinstance(name, str) or not (0 < len(name.strip()) <= 60) or not name.isprintable():
            raise ValueError("Invalid cost scenario name")
        name = name.strip()
        if name.casefold() in seen:
            raise ValueError("Duplicate cost scenario name")
        seen.add(name.casefold())
        multipliers = []
        for key in ("slippage_multiplier", "brokerage_multiplier", "charges_multiplier"):
            n = tc_d(item.get(key, 1), key)
            if n > 10:
                raise ValueError(key + " must be between 0 and 10")
            multipliers.append(float(n))
        extra = item.get("extra_delay_bars", 0)
        if type(extra) is not int or not 0 <= extra <= 5 - g["delay"]:
            raise ValueError("Total delay must be between 0 and 5 source bars")
        specs.append((name, *multipliers, extra))

    rows = []
    for i, (name, slip, brokerage, charges, extra) in enumerate(specs):
        setting = copy.deepcopy(baseline)
        assumed = dict(slip=g["slip"]*slip, brokerage=g["brokerage"]*brokerage,
                       charges_pct=g["charges_pct"]*charges, delay=g["delay"]+extra)
        setting["general"].update(assumed)
        stats = backtest(D, setting, light=True)["stats"]["all"]
        row = {k: stats[k] for k in ("n", "gross", "costs", "net", "dd", "win", "pf", "profit_factor_state", "exp")}
        row.update(k=name, assumptions=assumed,
                   delta_net=round(row["net"]-rows[0]["net"],2) if rows else 0.0)
        rows.append(row)
        if progress:
            progress((i+1)/len(specs))
    return dict(rows=rows, basis="same_archive_shared_backtest_model", live_certified=False)
