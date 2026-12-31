"""Review Builder entry and exit conditions on one private historical Dhan series."""
from contextlib import closing
from datetime import date, datetime, time, timezone, timedelta
from hashlib import sha256
import json
import math
import re
import sqlite3

from .setup_evidence import known_slots, slot_supported
from .setup_sources import ORB, session_sources, source_plan
from .mapped_model import simulate, mapped_volume_count

IST = timezone(timedelta(hours=5, minutes=30))
SEGMENTS = {
    "INDEX": ("IDX_I",), "EQUITY": ("NSE_EQ", "BSE_EQ"),
    **dict.fromkeys(("FUTIDX", "FUTSTK", "OPTIDX", "OPTSTK"), ("NSE_FNO", "BSE_FNO")),
}


def _specs(kind, segment, security, interval):
    # dhan_ingest.plan keys each exact endpoint and canonical spec by SHA256.
    # Indexed lookups avoid scanning rolling selectors or unrelated securities.
    if (not isinstance(kind,str) or kind not in SEGMENTS or segment not in SEGMENTS[kind] or not isinstance(security,str)
            or not re.fullmatch(r"[0-9]{1,20}",security) or int(security)==0
            or type(interval) is not int or interval not in (1,5,15,25)):
        raise ValueError("Choose an exact supported segment, security ID and candle interval")
    candidates = {}
    for sid in {security, int(security)}:
        if str(sid) != security:
            continue
        for flag in (None, True, False):
            spec = dict(instrument=kind, exchangeSegment=segment, securityId=sid, interval=str(interval))
            if flag is not None:
                spec["oi"] = flag
            raw = json.dumps(spec, sort_keys=True, separators=(",", ":"))
            candidates[sha256(("intraday"+raw).encode()).hexdigest()] = raw
    return candidates


def validate_binding(binding):
    fields = {"source","instrument","segment","security_id","interval","series_id"}
    if not isinstance(binding,dict) or set(binding)!=fields or binding["source"]!="dhan_intraday":
        raise ValueError("Invalid mapped instrument binding")
    candidates = _specs(binding["instrument"],binding["segment"],binding["security_id"],binding["interval"])
    if not isinstance(binding["series_id"],str) or binding["series_id"] not in candidates:
        raise ValueError("Instrument binding does not match the archive identity")


def _read(home, kind, segment, security, interval, day):
    candidates = _specs(kind, segment, security, interval)
    path = home / "gb_dhan.db"
    if path.is_symlink() or not path.is_file():
        return {"state": "archive_unavailable"}, []
    start = int(datetime.combine(day, time(9, 15), IST).timestamp())
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
        db.execute("BEGIN")
        keys = ",".join("?" for _ in candidates)
        mapped = db.execute(f"SELECT id,endpoint,spec FROM series WHERE id IN ({keys})",
                            tuple(candidates)).fetchall()
        if not mapped:
            return {"state": "unmapped"}, []
        if len(mapped) != 1:
            return {"state": "ambiguous_mapping"}, []
        key, endpoint, raw = mapped[0]
        if endpoint != "intraday" or raw != candidates[key]:
            return {"state": "invalid_mapping"}, []
        rows = db.execute("""SELECT ts,o,h,l,c,volume FROM bars
            WHERE series_id=? AND ts>=? AND ts<? ORDER BY ts LIMIT 376""",
            (key, start, start+375*60)).fetchall()
    result = dict(series_id=key, source="dhan_intraday", bars=len(rows))
    state=session_row_state(rows,start,interval)
    return (dict(result,state=state),[]) if state else (result,rows)


def session_row_state(rows,start,interval):
    """Shared nominal-grid and finite-OHLC contract for archive and replay."""
    if not isinstance(rows,(list,tuple)) or any(not isinstance(r,(list,tuple)) or len(r)!=6 for r in rows):
        return "invalid_candles"
    if any(type(r[0]) is not int for r in rows):
        return "invalid_candles"
    if [r[0] for r in rows] != list(range(start, start+375*60, interval*60)):
        return "incomplete_session" if rows else "missing_session"
    for _, o, h, l, c, vol in rows:
        # Finite numeric but invalid count (negative, fractional, unsafe
        # REAL) remains raw in the export and unknown to count evidence;
        # it must not discard otherwise valid OHLC for price-only modeling.
        if (any(type(p) not in (float, int) or not math.isfinite(p) or p <= 0 for p in (o,h,l,c))
                or h < max(o,l,c) or l > min(o,c)
                or vol is not None and (type(vol) not in (float,int) or not math.isfinite(vol))):
            return "invalid_candles"
    return None


def session_view(engine, rows, interval):
    arrays=engine.np.asarray(rows,dtype=float).T
    minutes=arrays[0].astype("int64")//60+330
    data=engine.contract_view(None,(minutes,*arrays[1:5]))
    # Never turn an unrepresentable exact count into a rounded strategy input.
    # Preserve the original source row for the private export and liquidity.
    counts=[mapped_volume_count(r[5]) for r in rows]
    data.v=engine.np.array([float(v) if v is not None and v<=2**53-1 else engine.np.nan for v in counts])
    data.base=interval
    return data


def _case(engine, case, general, sources, bars, available, interval):
    result = {"name": case["name"]}
    for part in ("entry", "exit"):
        slots = [s for s in case[part] if s["on"]]
        timed = part == "entry" and case["trigger"] == "time"
        if not timed and not slots:
            result[part+"_state"] = "no_condition"
            continue
        if not timed and any(not slot_supported(s,available) for s in slots):
            result[part+"_state"] = "unavailable_source_or_operator"
            continue
        known = engine.np.ones(bars.n,dtype=bool)
        signals = None
        if not timed:
            known, _ = known_slots(engine,sources,slots,bars.n)
            signals = engine.eval_cond(sources,slots,bars.n)
        if part == "entry":
            delay = general["delay"] * interval
            signals = engine.case_entry_signals(general,case,bars,signals,delay=delay)
            if general["fresh"] and not timed:
                known = known & engine.np.r_[True, known[:-1]]
            start, end = engine.case_entry_bounds(general,case)
            window = (bars.e % 1440 >= start) & (bars.e % 1440 <= end)
            if case.get("entry_end"):
                window &= bars.e % 1440 + delay <= end
        else:
            window = engine.np.ones(bars.n,dtype=bool)
        times = [engine.hm_str(t) for t in bars.e[window & known & signals]]
        result.update({part+"_state": "evaluated", part+"_matches": len(times),
                       part+"_unknown": int((window & ~known).sum()), part+"_times": times})
    return result


def review(engine, home, request):
    kind, segment, security, interval = (request[k] for k in ("instrument","segment","security_id","interval"))
    day = date.fromisoformat(request["day"])
    if day.isoformat()!=request["day"] or day >= datetime.now(IST).date():
        raise ValueError("Choose a completed historical date")
    raw = request["settings"]
    cases = raw["cases"]
    if (not isinstance(cases,list) or not 1<=len(cases)<=32
            or any(len(c.get(p,[]))>16 for c in cases for p in ("entry","exit"))):
        raise ValueError("Choose 1–32 cases with up to 16 conditions per group")
    result, rows = _read(home, kind, segment, security, interval, day)
    result.update(day=day.isoformat(), instrument=kind, segment=segment, security_id=security,
                  interval=interval, scope="historical_conditions", execution_eligible=False)
    if not rows:
        return result
    binding = {k:result[k] for k in ("source","instrument","segment","security_id","interval","series_id")}
    if "mapped_series" in raw["general"] and raw["general"]["mapped_series"] != binding:
        raise ValueError("Instrument binding differs from the reviewed archive series")
    settings = engine.norm_settings(raw,mapped_binding=binding,source_interval=interval)
    g = settings["general"]
    tf = g["tf"]
    if tf < interval or tf % interval or 375 % tf:
        raise ValueError("Chart timeframe must group complete source candles within the session")
    if day.weekday() not in g["dows"] or (g["from"] and day.isoformat()<g["from"]) or (g["to"] and day.isoformat()>g["to"]):
        return dict(result, state="outside_strategy_dates")
    data=session_view(engine,rows,interval)
    params, available = source_plan(engine,settings)
    if params["orb"]["mins"] % interval:
        available = available - ORB
    sources, bars = session_sources(engine,data,tf,params,available)
    if "model_units" in request:
        result["model"] = simulate(engine, settings, binding, rows, data, sources, bars, available, request["model_units"])
        # Preserve the producer's exact JSON number representations and full
        # integer precision: browser JSON.stringify can turn 1.0 into 1 or
        # round large archived volume values, invalidating receipt hashes.
        result["model_export"] = json.dumps(result["model"],sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
    return dict(result,state="reviewed",binding=binding,cases=[
        _case(engine,c,g,sources,bars,available,interval) for c in settings["cases"] if c["on"]])
