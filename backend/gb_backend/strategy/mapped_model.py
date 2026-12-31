"""Bounded historical price scenario using the existing single-leg evaluator.

Model quantities are explicit assumptions, never broker contract metadata.
One completed minute session; no option selection or execution authorization.
"""
import hashlib
import json
import math

from .setup_evidence import known_slots, slot_supported


def simulate(engine, settings, binding, rows, data, sources, bars, available, units):
    kind = binding["instrument"]
    if (type(units) is not int or not 1 <= units <= 100000 or
            kind not in ("EQUITY", "INDEX", "FUTIDX", "FUTSTK") or
            (kind in ("EQUITY", "INDEX") and units != 1) or binding["interval"] != 1):
        raise ValueError("Model requires a one-minute equity/index/future series and explicit units (equity/index = 1)")
    g = settings["general"]
    cases = [c for c in settings["cases"] if c["on"]]
    defaults = engine.default_settings()["general"]
    # Don't silently substitute a different strategy for unsupported settings.
    if len(cases) != 1 or len(cases[0]["legs"]) != 1:
        raise ValueError("Model requires exactly one enabled single-leg case")
    case = cases[0]
    if (g["chart"] != "spot" or g["size_mode"] != "fixed" or
            any(g[k] != defaults[k] for k in ("min_dte", "max_dte", "skip_expiry_day", "ivp_min", "ivp_max", "gap_max")) or
            case["basket"] != engine.default_case()["basket"] or
            case["legs"][0]["exp"] != "near" or case["strike"]["mode"] != "offset" or
            case["strike"]["off"] != 0):
        raise ValueError("Option selection, basket, margin-based sizing or derivative filters are outside this model")
    # Only a single observed series, not contract-specific option premiums.
    np = engine.np
    n = bars.n
    complete, adjacent = engine.model_bar_evidence(bars)
    signals = {}
    for part in ("entry", "exit"):
        active = [s for s in case[part] if s["on"]]
        if part == "entry" and case["trigger"] == "time":
            signals[part] = None
            continue
        if not active:
            signals[part] = None
            continue
        if any(not slot_supported(s, available) for s in active):
            raise ValueError("Selected condition requires unavailable historical source")
        known, _ = known_slots(engine, sources, active, n)
        # A missing operand must not become a false entry/exit or a false P/L.
        # This conservative single-session model refuses warmup uncertainty.
        if not known.all():
            raise ValueError("Historical condition includes unknown observations")
        signals[part] = engine.eval_cond(sources, active, n, complete=complete, adjacent=adjacent)
    ent = engine.case_entry_signals(g, case, bars, signals["entry"], delay=g["delay"],
                                   geometry=(complete, adjacent))
    xs = set(bars.e[signals["exit"]].tolist()) if signals["exit"] is not None else set()
    ct = (data.t, data.o, data.h, data.l, data.c)
    sq = engine.hm(g["sqoff"])
    day_end = int(data.t[0]) // 1440 * 1440 + 1440
    cursor = int(data.t[0]) - 1
    trades = []
    state = {"cum": 0.0}
    for i in np.flatnonzero(ent):
        te = int(bars.e[i]) + g["delay"]
        if te <= cursor:
            continue
        if (len(trades) >= g["max_trades"] or
                (g["day_loss"] and state["cum"] <= -g["day_loss"]) or
                (g["day_profit"] and state["cum"] >= g["day_profit"])):
            break
        j = int(np.searchsorted(data.t, te))
        if j >= len(data.t) or int(data.t[j]) != te:
            raise ValueError("Exact modeled entry minute is unavailable")
        r = engine.evaluate_leg_trade(case, xs, ct, j, te, day_end, units, g,
                                      state, None, sq, g["slip"], bool(g["sl_first"]))
        if "state" in r:
            raise ValueError("Modeled result unavailable: " + r["state"])
        if min(r["entry_eff"], r["exit_eff"], *(e["price"] for e in r["exit_events"])) <= 0:
            raise ValueError("Slippage produced a nonpositive modeled price")
        if not all(math.isfinite(r[k]) for k in ("gross", "costs", "net")):
            raise ValueError("Non-finite modeled result")
        cursor = r["exit_t"]
        state["cum"] += r["net"]
        def liquidity(minute):
            idx = int(np.searchsorted(data.t, minute))
            volume = rows[idx][5] if idx < len(rows) and int(data.t[idx]) == minute else None
            return "unknown" if volume is None else "observed_positive" if volume > 0 else "observed_zero"
        trades.append(dict(entry=engine.hm_str(te), exit=engine.hm_str(cursor),
                           entry_price=r["entry_eff"], exit_price=r["exit_eff"],
                           entry_minute=te, exit_minute=cursor, side=case["action"],
                           lots=r["qty"] // units, quantity=r["qty"], reason=r["reason"],
                           gross=r["gross"], costs=r["costs"], net=r["net"],
                           entry_liquidity=liquidity(te),
                           exits=[dict(e, liquidity=liquidity(e["minute"])) for e in r["exit_events"]]))
    payload = json.dumps({"binding": binding, "rows": rows}, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return dict(scope="historical_price_scenario", execution_eligible=False,
                quantity_basis="user_assumption_not_broker_metadata", units_per_lot=units,
                currency="model_points" if kind == "INDEX" else "model_INR",
                source_sha256=hashlib.sha256(payload.encode()).hexdigest(),
                input_snapshot=settings, trades=trades, gross=sum(t["gross"] for t in trades),
                costs=sum(t["costs"] for t in trades), net=state["cum"],
                limitations=["One completed session; one single-leg case; no portfolio or expiry selection.",
                             "Observed OHLC prices and assumed quantities/costs, not actual fills, margin or market depth.",
                             "Liquidity observations never filter, resize or modify modeled P/L."])
