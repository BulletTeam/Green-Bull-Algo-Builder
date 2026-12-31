"""Bounded historical price scenario using the existing single-leg evaluator.

Model quantities are explicit assumptions, never broker contract metadata.
One completed minute session; no option selection or execution authorization.
"""
import hashlib
import json
import math
from pathlib import Path
from datetime import date, datetime, time

from .setup_evidence import known_slots, slot_supported


def digest(value):
    raw=json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def file_digest(path):
    try:return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except (TypeError,OSError):return None


def component_digests(engine):
    from . import mapped_session,setup_sources,setup_evidence
    return dict(engine=file_digest(getattr(engine,"__file__",None)),mapped_model=file_digest(__file__),
                mapped_session=file_digest(mapped_session.__file__),setup_sources=file_digest(setup_sources.__file__),
                setup_evidence=file_digest(setup_evidence.__file__))


def report_inputs(engine, settings, binding):
    """Export only inputs the shared evaluator consumes, not arbitrary extras."""
    def select(value,schema):
        return {k:(select(value[k],shape) if isinstance(shape,dict) and isinstance(value[k],dict)
                   else value[k]) for k,shape in schema.items() if k in value}
    defaults=engine.default_settings()
    result=select(settings,{k:v for k,v in defaults.items() if k!="cases"})
    result["general"]["mapped_series"]=dict(binding)
    result["cases"]=[]
    case_schema={k:v for k,v in engine.default_case().items() if k not in ("entry","exit","legs")}
    leg_schema=engine.leg_from_case(engine.default_case())
    condition_schema=dict(engine.slot(),group_open=0,group_close=0,left_formula="",right_formula="")
    for case in settings["cases"]:
        kept=select(case,case_schema)
        for part in ("entry","exit"):
            kept[part]=[select(row,condition_schema) for row in case[part]]
        kept["legs"]=[select(leg,leg_schema) for leg in case["legs"]]
        result["cases"].append(kept)
    return result


def mapped_volume_count(value):
    """Retained integer or safe integral REAL only; never round an unsafe count.

    Dhan's ordinary SQLite archive uses REAL affinity. A REAL at/above 2^53
    cannot prove the original integer, unlike a retained INTEGER from an
    exact typed archive. This is source evidence, not order-book depth.
    """
    if type(value) is int:
        return value if 0<=value<2**63 else None
    if type(value) is float and math.isfinite(value) and 0<=value<2**53 and value.is_integer():
        return int(value)
    return None


def mapped_liquidity_evidence(engine,rows,data,minute):
    previous=int(minute)-1
    idx=int(engine.np.searchsorted(data.t,previous))
    observed=(previous//1440==int(minute)//1440 and idx<len(rows) and int(data.t[idx])==previous)
    raw=rows[idx][5] if observed else None
    count=mapped_volume_count(raw)
    return dict(state="unknown" if count is None else "observed_positive" if count>0 else "observed_zero",
                basis="previous_completed_source_minute",expected_minute=previous,
                source_minute=previous if observed else None,volume=count,
                volume_exact=str(count) if count is not None else None,
                count_origin=("retained_integer" if type(raw) is int else "safe_integral_real") if count is not None else None)


def model_charts(engine, rows, data, trades):
    """Observed minute close/OHLC plus explicitly modeled trade markers/payoff."""
    candles=[dict(minute=int(m),time=engine.hm_str(int(m)),open=r[1],high=r[2],low=r[3],close=r[4],volume=mapped_volume_count(r[5]))
             for m,r in zip(data.t,rows)]
    markers=[];payoffs=[];equity=[];running=peak=drawdown=0.
    lo=min(r[3] for r in rows);hi=max(r[2] for r in rows)
    for i,t in enumerate(trades):
        markers.append(dict(trade_index=i,kind="model_entry",minute=t["entry_minute"],
                            price=t["entry_price"],quantity=t["quantity"]))
        for event in t["exits"]:
            markers.append(dict(trade_index=i,kind="model_exit",minute=event["minute"],
                                price=event["price"],quantity=event["quantity"]))
        running+=t["net"];peak=max(peak,running);drawdown=max(drawdown,peak-running)
        equity.append(dict(trade_index=i,minute=t["exit_minute"],net=running,drawdown=peak-running))
        side=1 if t["side"]=="BUY" else -1
        # This is a static initial-position gross payoff at hypothetical
        # effective exit prices within observed session bounds, not a future
        # target, partial exits, net fee prediction or margin calculation.
        payoffs.append(dict(trade_index=i,basis="initial_quantity_gross_no_future_costs",
                            break_even_gross=t["entry_price"],observed_low=lo,observed_high=hi,
                            points=[dict(price=p,gross=(p-t["entry_price"])*side*t["quantity"])
                                    for p in sorted({lo,hi})]))
    return dict(candles=candles,markers=markers,equity=equity,drawdown=drawdown,
                drawdown_basis="closed_trade_cumulative_net",payoffs=payoffs)


def simulate(engine, settings, binding, rows, data, sources, bars, available, units):
    kind = binding["instrument"]
    premium_option=kind in ("OPTIDX","OPTSTK")
    if (type(units) is not int or not 1 <= units <= 100000 or
            kind not in ("EQUITY", "INDEX", "FUTIDX", "FUTSTK", "OPTIDX", "OPTSTK") or
            (kind in ("EQUITY", "INDEX") and units != 1) or binding["interval"] != 1):
        raise ValueError("Model requires an exact one-minute equity/index/future/option premium series and explicit units (equity/index = 1)")
    g = settings["general"]
    cases = [(ci,c) for ci,c in enumerate(settings["cases"]) if c["on"]]
    defaults = engine.default_settings()["general"]
    # Exact mapped series is still a serial single-leg model, not a basket,
    # portfolio, option selector or simultaneous execution simulator.
    if not 1<=len(cases)<=32 or any(len(c["legs"])!=1 for _,c in cases):
        raise ValueError("Model requires enabled single-leg cases")
    if (g["chart"] != "spot" or g["size_mode"] != "fixed" or
            any(g[k] != defaults[k] for k in ("min_dte", "max_dte", "skip_expiry_day", "ivp_min", "ivp_max", "gap_max"))
            or any(case["basket"] != engine.default_case()["basket"] or
                   case["legs"][0]["exp"] != "near" or case["strike"]["mode"] != "offset" or
                   case["strike"]["off"] != 0 for _,case in cases)):
        raise ValueError("Option selection, basket, margin-based sizing or derivative filters are outside this model")
    # Use the same completed-bar signals and serial ordering as the shared
    # Backtest single-leg lane: earliest signal, then original case index.
    # Delayed fills do not queue a signal emitted while another trade was open.
    np = engine.np
    n = bars.n
    complete, adjacent = engine.model_bar_evidence(bars)
    candidates = []
    for ci, case in cases:
        # Compute every potentially eligible completed signal with precisely
        # the shared entry clock/window, before testing condition truth.
        # Fresh rules also depend on the preceding operand (except the
        # canonical first completed bar of a session).
        first=np.r_[True,bars.day[1:]!=bars.day[:-1]]
        potential=engine.case_entry_signals(dict(g,fresh=False),case,bars,np.ones(n,dtype=bool),
                                            delay=g["delay"],geometry=(complete,adjacent))
        if g["fresh"] and case["trigger"]!="time":
            potential &= (adjacent|first)
        possible=bars.e[potential]
        earliest=int(possible.min())+g["delay"] if len(possible) else None
        exit_scope=(complete & (bars.e>=earliest) & (bars.e%1440<=engine.hm(g["sqoff"]))
                    if earliest is not None else np.zeros(n,dtype=bool))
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
            # Unknown warmup before the possible trade window is irrelevant,
            # but an unknown inside that window must never become a false rule.
            # For a fresh entry the previous condition can change the edge;
            # exit coverage is conservative through every possible open minute.
            scope=potential if part=="entry" else exit_scope
            if part=="entry" and g["fresh"]:
                known=known & (first|np.r_[False,known[:-1]])
            if not known[scope].all():
                raise ValueError("Historical condition includes unknown observations in possible trade window")
            signals[part] = engine.eval_cond(sources, active, n, complete=complete, adjacent=adjacent)
        ent = engine.case_entry_signals(g, case, bars, signals["entry"], delay=g["delay"],
                                       geometry=(complete, adjacent))
        xs = set(bars.e[signals["exit"]].tolist()) if signals["exit"] is not None else set()
        candidates.extend((int(bars.e[i]),ci,case,xs) for i in np.flatnonzero(ent))
    candidates.sort(key=lambda candidate:(candidate[0],candidate[1]))
    ct = (data.t, data.o, data.h, data.l, data.c)
    sq = engine.hm(g["sqoff"])
    day_end = int(data.t[0]) // 1440 * 1440 + 1440
    cursor = int(data.t[0]) - 1
    trades = []
    state = {"cum": 0.0}
    for signal_minute,ci,case,xs in candidates:
        if signal_minute <= cursor:
            continue
        te = signal_minute + g["delay"]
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
        if r.get("is_open") or r.get("missing_exit_evidence") or sum(e["quantity"] for e in r["exit_events"])!=r["qty"]:
            raise ValueError("Completed mapped session requires exact modeled position closure")
        if min(r["entry_eff"], r["exit_eff"], *(e["price"] for e in r["exit_events"])) <= 0:
            raise ValueError("Slippage produced a nonpositive modeled price")
        if not all(math.isfinite(r[k]) for k in ("gross", "costs", "net")):
            raise ValueError("Non-finite modeled result")
        cursor = r["exit_t"]
        state["cum"] += r["net"]
        entry_evidence=mapped_liquidity_evidence(engine,rows,data,te)
        exits=[]
        for e in r["exit_events"]:
            evidence=mapped_liquidity_evidence(engine,rows,data,e["minute"])
            exits.append(dict(e,liquidity=evidence["state"],liquidity_evidence=evidence))
        trades.append(dict(case_index=ci,case_name=case["name"],
                           signal_minute=signal_minute,signal_time=engine.hm_str(signal_minute),
                           entry=engine.hm_str(te), exit=engine.hm_str(cursor),
                           entry_price=r["entry_eff"], exit_price=r["exit_eff"],
                           entry_minute=te, exit_minute=cursor, side=case["action"],
                           lots=r["qty"] // units, quantity=r["qty"], reason=r["reason"],
                           gross=r["gross"], costs=r["costs"], net=r["net"],
                           entry_liquidity=entry_evidence["state"],entry_liquidity_evidence=entry_evidence,
                           exits=exits))
    from .mapped_session import IST
    source=dict(binding=dict(binding),rows=[list(r) for r in rows])
    charts=model_charts(engine,rows,data,trades)
    components=component_digests(engine)
    receipt=dict(schema_version=1,scope="historical_price_scenario", execution_eligible=False,
                quantity_basis="user_assumption_not_broker_metadata", units_per_lot=units,
                liquidity_basis="previous_completed_source_minute",
                price_basis="exact_mapped_option_premium" if premium_option else "exact_mapped_ohlc",
                expiry_payoff_available=False, broker_contract_metadata_verified=False,
                currency="model_points" if kind == "INDEX" else "model_INR",
                day=datetime.fromtimestamp(rows[0][0],IST).date().isoformat(),
                engine_sha256=components["engine"],model_code_sha256=components["mapped_model"],component_sha256=components,
                reproduction_eligible=all(components.values()),
                source_sha256=digest(source),source_snapshot=source,
                input_snapshot=report_inputs(engine,settings,binding), trades=trades,
                gross=sum(t["gross"] for t in trades),costs=sum(t["costs"] for t in trades),net=state["cum"],
                chart=charts,limitations=["One completed session; serial single-leg cases on the same mapped series; no simultaneous positions, basket, portfolio or expiry selection.",
                    "Observed OHLC prices and assumed quantities/costs, not actual fills, margin or market depth.",
                    "Previous completed minute count evidence only; invalid/unsafe counts unknown; never order-book depth or actual fills.",
                    "Liquidity observations never filter, resize or modify modeled P/L.",
                    "Gross payoff is static initial quantity within observed price bounds; no future fees, fills or predictions.",
                    "Stored observations, not independently certified acquisition history; export is an integrity receipt, not broker authority."] +
                    (["Selected exact Dhan security premium only. No underlying spot, expiry, strike, CE/PE classification or actual lot metadata is inferred from the series.",
                      "Linear gross P/L varies hypothetical exit premium within the observed session range; this is NOT an option expiry payoff, maximum loss, margin or exercise settlement model."] if premium_option else []))
    return dict(receipt,receipt_sha256=digest(receipt))


def aggregate_completed_sessions(engine, receipts):
    """Canonical cumulative closed P/L from independently evaluated sessions."""
    if not isinstance(receipts,list) or not 1<=len(receipts)<=10:
        raise ValueError("Invalid mapped session receipt count")
    first=receipts[0]
    binding=first["source_snapshot"]["binding"]
    days=[r["day"] for r in receipts]
    if days!=sorted(set(days)) or any(r.get("scope")!="historical_price_scenario" or
            r["source_snapshot"]["binding"]!=binding or r["input_snapshot"]!=first["input_snapshot"] or
            r["units_per_lot"]!=first["units_per_lot"] or r["execution_eligible"] is not False or
            r["component_sha256"]!=first["component_sha256"] or r["price_basis"]!=first["price_basis"] or
            r["currency"]!=first["currency"] for r in receipts):
        raise ValueError("Mapped session set identity differs")
    from fractions import Fraction
    # Exact arithmetic over the retained nominal model decimal values;
    # chart/display floats are a rendering of that cumulative series.
    running=peak=drawdown=Fraction(0)
    equity=[];summary=[]
    for r in receipts:
        summary.append(dict(day=r["day"],bars=len(r["source_snapshot"]["rows"]),trades=len(r["trades"]),
                            gross=r["gross"],costs=r["costs"],net=r["net"],drawdown=r["chart"]["drawdown"],
                            receipt_sha256=r["receipt_sha256"]))
        for t in r["trades"]:
            running+=Fraction(str(t["net"]))
            peak=max(peak,running)
            drawdown=max(drawdown,peak-running)
            equity.append(dict(day=r["day"],trade_index=len(equity),minute=t["exit_minute"],
                               net=float(running),drawdown=float(peak-running)))
    components=component_digests(engine)
    source=dict(binding=dict(binding),sessions=[dict(day=r["day"],source_sha256=r["source_sha256"]) for r in receipts])
    aggregate=dict(schema_version=1,scope="independent_historical_session_set",execution_eligible=False,
                   daily_context_reset=True,calendar_coverage_certified=False,dates=days,
                   source_binding=dict(binding),source_set_sha256=digest(source),sessions=receipts,
                   input_snapshot=first["input_snapshot"],units_per_lot=first["units_per_lot"],
                   currency=first["currency"],price_basis=first["price_basis"],
                   expiry_payoff_available=False,broker_contract_metadata_verified=False,
                   quantity_basis=first["quantity_basis"],liquidity_basis=first["liquidity_basis"],
                   engine_sha256=components["engine"],model_code_sha256=components["mapped_model"],component_sha256=components,
                   reproduction_eligible=all(components.values()) and all(r["reproduction_eligible"] for r in receipts),
                   session_summary=summary,gross=math.fsum(t["gross"] for r in receipts for t in r["trades"]),
                   costs=math.fsum(t["costs"] for r in receipts for t in r["trades"]),
                   net=float(running),trade_count=len(equity),chart=dict(equity=equity,drawdown=float(drawdown),
                       drawdown_basis="selected_sessions_closed_trade_cumulative_net"),
                   limitations=["Explicit selected complete sessions only; no continuous date range or verified trading calendar.",
                     "Each date is evaluated independently with reset source context, fixed assumed quantity and closed intraday positions; no cross-session warmup or compounding.",
                     "Daily limits reset each session; no multi-leg, rolling options, Paper, live execution or broker contract certification.",
                     "Cumulative drawdown uses only modeled closed trades of the selected sessions; dates not selected or unavailable make no assertion.",
                     "Each embedded session retains exact source rows and private model receipt; independent reproduction requires exact code identity."])
    return dict(aggregate,receipt_sha256=digest(aggregate))


def reproduce_completed_sessions(engine,receipt):
    if not isinstance(receipt,dict) or receipt.get("schema_version")!=1 or receipt.get("scope")!="independent_historical_session_set":
        raise ValueError("Unsupported mapped session set receipt")
    if receipt.get("receipt_sha256")!=digest({k:v for k,v in receipt.items() if k!="receipt_sha256"}):
        raise ValueError("Mapped session set receipt digest differs")
    components=component_digests(engine)
    if receipt.get("reproduction_eligible") is not True or receipt.get("component_sha256")!=components:
        raise ValueError("Exact mapped session set code revision unavailable")
    from .mapped_session import selected_completed_dates
    dates=selected_completed_dates(receipt["dates"])
    daily=receipt.get("sessions")
    if not isinstance(daily,list) or len(daily)!=len(dates) or any(not isinstance(r,dict) or
            r.get("scope")!="historical_price_scenario" or r.get("day")!=d.isoformat() for r,d in zip(daily,dates)):
        raise ValueError("Mapped session set source dates differ")
    recreated=[reproduce(engine,r) for r in daily]
    result=aggregate_completed_sessions(engine,recreated)
    if result!=receipt:raise ValueError("Mapped session set independent reproduction differs")
    return result


def reproduce(engine, receipt):
    """Independent re-evaluation from exported exact rows, without DB/provider access."""
    if isinstance(receipt,dict) and receipt.get("scope")=="independent_historical_session_set":
        return reproduce_completed_sessions(engine,receipt)
    from .mapped_session import IST,session_row_state,session_view,validate_binding
    from .setup_sources import source_plan,session_sources
    if not isinstance(receipt,dict) or receipt.get("schema_version")!=1 or receipt.get("scope")!="historical_price_scenario":
        raise ValueError("Unsupported mapped model receipt")
    if receipt.get("receipt_sha256")!=digest({k:v for k,v in receipt.items() if k!="receipt_sha256"}):
        raise ValueError("Mapped model receipt digest differs")
    components=component_digests(engine)
    if (receipt.get("reproduction_eligible") is not True or not all(components.values()) or receipt.get("component_sha256")!=components or
            receipt.get("engine_sha256")!=components["engine"] or receipt.get("model_code_sha256")!=components["mapped_model"]):
        raise ValueError("Exact mapped model code revision unavailable")
    source=receipt["source_snapshot"];binding=source["binding"];rows=source["rows"]
    validate_binding(binding)
    day=date.fromisoformat(receipt["day"])
    start=int(datetime.combine(day,time(9,15),IST).timestamp())
    if (day.isoformat()!=receipt["day"] or day>=datetime.now(IST).date() or
            binding["interval"]!=1 or session_row_state(rows,start,1) or
            receipt["source_sha256"]!=digest(source)):
        raise ValueError("Mapped model source evidence differs")
    settings=engine.norm_settings(receipt["input_snapshot"],mapped_binding=binding,source_interval=1)
    general=settings["general"];tf=general["tf"]
    if (day.weekday() not in general["dows"] or
            general["from"] and day.isoformat()<general["from"] or
            general["to"] and day.isoformat()>general["to"]):
        raise ValueError("Mapped model date is outside the saved strategy scope")
    if tf<1 or 375%tf:
        raise ValueError("Invalid mapped model timeframe")
    data=session_view(engine,rows,1)
    params,available=source_plan(engine,settings)
    sources,bars=session_sources(engine,data,tf,params,available)
    result=simulate(engine,settings,binding,rows,data,sources,bars,available,receipt["units_per_lot"])
    if result!=receipt:
        raise ValueError("Mapped model independent reproduction differs")
    return result
