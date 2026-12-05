"""Read-only saved-strategy spot-condition research on archived index minutes.

Never substitutes a daily scan for intraday rules, changes a strategy, resolves
an option contract, or treats a spot condition as an executable setup.
"""
from datetime import date, timedelta
from pathlib import Path
import math
import sys

from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.scan_receipts import seal_page

EPOCH = date(1970, 1, 1)
PRICE_FIELDS = frozenset(("open", "high", "low", "close"))
OPS = frozenset(("above", "below", "rising", "falling", "cross_above", "cross_below"))
MAX_DAYS = 7
MAX_SAMPLES = 10


def date_window(start, end, today):
    if not isinstance(start, str) or not isinstance(end, str):
        raise ValueError("invalid setup research dates")
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    if a.isoformat() != start or b.isoformat() != end or not 0 <= (b-a).days < MAX_DAYS or b >= today:
        raise ValueError("choose one to seven closed calendar days")
    return a, b


def engine_module():
    builder = str(Path(__file__).resolve().parents[3] / "builder")
    if builder not in sys.path:
        sys.path.insert(0, builder)
    import algo_builder as engine
    return engine


def normalized(engine, settings):
    from gb_backend.execution.pg_order_lifecycle import _normalized_review_settings
    result, _ = _normalized_review_settings(engine, settings)
    return result


def case_capability(case, general):
    """Conservatively support only observed price operands and time triggers."""
    if not case["on"]:
        return "disabled", 0
    if general["chart"] != "spot":
        return "premium_chart_requires_contract_history", 0
    if case["trigger"] == "time":
        return None, 0
    active = [slot for slot in case["entry"] if slot["on"]]
    if not active:
        return "no_enabled_entry_conditions", 0
    warmup = 0
    for slot in active:
        op = slot["op"]
        if (slot["l"] not in PRICE_FIELDS or slot["r"] not in PRICE_FIELDS | {"number"}
                or op not in OPS or slot["join"] not in ("AND", "OR")
                or not math.isfinite(slot["num"]) or not math.isfinite(slot["mul"])):
            return "condition_source_or_operator_unavailable", 0
        lag = max(slot["ls"], slot["rs"] if slot["r"] != "number" else 0)
        warmup = max(warmup, lag + int(op in ("rising", "falling", "cross_above", "cross_below")))
    # A fresh transition cannot be known if its preceding condition is unknown.
    return None, warmup + int(bool(warmup and general["fresh"]))


def complete_bars(engine, rows, day, timeframe):
    """Only complete nominal sessions; archive calendar/provider are unverified."""
    np = engine.np
    minute0 = (day-EPOCH).days * 1440
    if [r["minute"] for r in rows] != list(range(minute0+555, minute0+930)):
        return None
    a = np.asarray([[float(r[k]) for k in ("open","high","low","close")] for r in rows], dtype=float)
    if (not np.isfinite(a).all() or np.any(a <= 0)
            or np.any(a[:,2] > np.minimum(a[:,0],a[:,3]))
            or np.any(a[:,1] < np.maximum(a[:,0],a[:,3]))):
        raise ValueError("invalid archived OHLC")
    data = engine.Data()
    data.t = np.asarray([r["minute"] for r in rows], dtype="int64")
    data.o, data.h, data.l, data.c = (a[:,i].copy() for i in range(4))
    data.v = np.full(len(rows), np.nan)
    data.day, data.mod = data.t // 1440, data.t % 1440
    data._bars, data._cache = {}, {}
    return engine.get_bars(data, timeframe)


def signal_evidence(engine, case, general, bars, day, warmup):
    np = engine.np
    sources = {k: getattr(bars, k[0]) for k in PRICE_FIELDS}
    conditions = None if case["trigger"] == "time" else engine.eval_cond(sources, case["entry"], bars.n)
    signals = engine.case_entry_signals(general, case, bars, conditions, delay=general["delay"])
    start, end = engine.case_entry_bounds(general, case)
    window = (bars.e % 1440 >= start) & (bars.e % 1440 <= end)
    if case.get("entry_end"):
        window &= bars.e % 1440 + general["delay"] <= end
    known = np.arange(bars.n) >= warmup
    indices = np.flatnonzero(signals & known)
    def label(m):
        return day.isoformat() + "T%02d:%02d:00+05:30" % ((int(m)%1440)//60, int(m)%60)
    samples = [dict(closed_at=label(bars.e[i]), open=str(float(bars.o[i])), high=str(float(bars.h[i])),
                    low=str(float(bars.l[i])), close=str(float(bars.c[i])),
                    condition_state="time_trigger" if conditions is None else "spot_condition_true")
               for i in indices[:MAX_SAMPLES]]
    return dict(state="spot_condition_matches" if len(indices) else "unknown" if np.any(window & ~known) else "no_observed_spot_match",
                matches=int(len(indices)), unknown_bars=int(np.count_nonzero(window & ~known)),
                window_bars=int(np.count_nonzero(window)), samples=samples,
                samples_truncated=len(indices)>MAX_SAMPLES)


def scan(saved, rows, start, end, *, engine=None):
    engine = engine or engine_module()
    settings = normalized(engine, saved["settings"])
    general = settings["general"]
    tf = general["tf"]
    if type(tf) is not int or not 1 <= tf <= 75 or 375 % tf:
        raise ValueError("setup research requires an exact complete-session timeframe divisor")
    grouped = {}
    prev = None
    for row in rows:
        minute = row["minute"]
        d = EPOCH + timedelta(days=minute//1440)
        if not start <= d <= end or (prev is not None and minute <= prev):
            raise ValueError("invalid archived minute sequence")
        grouped.setdefault(d, []).append(row)
        prev = minute
    for key in ("from","to"):
        value=general[key]
        if value and (not isinstance(value,str) or date.fromisoformat(value).isoformat()!=value):
            raise ValueError("invalid saved date scope")
    cases = []
    definitions = []
    for i, case in enumerate(settings["cases"]):
        reason, warmup = case_capability(case, general)
        cases.append((i, case, reason, warmup))
        definitions.append(dict(case_index=i,name=str(case["name"])[:100],trigger=case["trigger"],
            enabled=bool(case["on"]),entry_conditions=[{k:slot[k] for k in
                ("on","join","l","ls","op","r","rs","mul","num")} for slot in case["entry"]],
            legs=[dict(action=leg["action"],option_type=leg["opt"],role=leg["role"],expiry=leg["exp"],
                       lots=leg["lots"],strike_mode=leg["strike"]["mode"]) for leg in case["legs"]]))
    days = []
    for offset in range((end-start).days+1):
        day = start + timedelta(days=offset)
        observed = grouped.get(day, [])
        bars = complete_bars(engine, observed, day, tf)
        daily = []
        for i, case, reason, warmup in cases:
            base = dict(case_index=i, full_setup_state="unknown_contract_and_execution_evidence")
            outside = ((general["from"] and day.isoformat() < general["from"]) or
                       (general["to"] and day.isoformat() > general["to"]) or day.weekday() not in general["dows"])
            if reason or outside or bars is None:
                state = reason or ("outside_saved_date_or_weekday_scope" if outside else "missing_or_incomplete_nominal_session")
                daily.append(dict(base,state=state,matches=0,unknown_bars=None,window_bars=None,samples=[],samples_truncated=False))
            else:
                daily.append(dict(base,**signal_evidence(engine,case,general,bars,day,warmup)))
        days.append(dict(day=day.isoformat(),minute_count=len(observed),nominal_grid_complete=bars is not None,
                         observation_sha256=canonical(observed)[1],cases=daily))
    return seal_page(dict(strategy_id=saved["strategy_id"],snapshot_hash=saved["snapshot_hash"],
                instrument=saved["instrument"],timeframe_minutes=tf,start=start.isoformat(),end=end.isoformat(),
                source="legacy_gb_spot",scope="spot_entry_condition_only",cases=definitions,days=days,
                contract_mapping_verified=False,calendar_verified=False,provider_verified=False,
                acquisition_cutoff_verified=False,live=False,execution_eligible=False,
                limitations=["Stored nominal minutes; no historical acquisition cutoff or exchange-session certification.",
                    "Only raw OHLC operands and time triggers are supported; preceding-session dependencies are unknown.",
                    "Expiry, DTE, IV percentile, gap eligibility, leg selection, liquidity, position state and risk gates are not resolved.",
                    "Spot condition occurrences are not complete strategy setups, backtest trades, orders or fill evidence."]))
