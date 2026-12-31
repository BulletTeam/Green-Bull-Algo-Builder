"""Bounded, read-only daily scanner using the existing research mathematics."""
from datetime import date
from decimal import Decimal,DecimalException,InvalidOperation,localcontext
from .instrument_research import summarize
from .research_risk import risk_metrics
from .prepared_math import prepared_daily_metrics
from .pattern_scan import validate_pattern, pattern_distance, window_evidence

FIELDS=("open","high","low","close","volume","last_observation_change_pct","change_5_observations_pct",
        "change_20_observations_pct","sma20","sma50","rsi14","range20_high","range20_low",
        "atr14","bollinger20_mid","bollinger20_upper","bollinger20_lower","return_volatility20_pct")
OPS=("gt","gte","lt","lte","eq","cross_above","cross_below")
VERSION="observed_scan_v6"
INDICATORS={"rsi":{"period":(14,2,60)},"adx":{"period":(14,2,60),"smooth":(14,2,60)},
            **{k:{"period":(20,2,60),"width":(2,0.1,5)} for k in ("bb_upper","bb_mid","bb_lower")},
            **{k:{"fast":(12,2,40),"slow":(26,3,80),"signal":(9,2,30)} for k in ("macd","macd_signal","macd_hist")}}

def indicator_operand(obj):
    name=obj.get("indicator");params=obj.get("params");offset=obj.get("offset")
    if not isinstance(name,str) or name not in INDICATORS or not isinstance(params,dict) or set(params)!=set(INDICATORS[name]) or type(offset) is not int or not 0<=offset<=10:
        raise ValueError("invalid indicator operand")
    out={}
    for k,(_,lo,hi) in INDICATORS[name].items():
        v=params[k]
        if k=="width":
            if type(v) not in (int,float) or not lo<=v<=hi:raise ValueError("invalid band width")
            # Preserve canonical JSON digest across browser number serialization.
            if int(v)==v:v=int(v)
        elif type(v) is not int or not lo<=v<=hi:raise ValueError("invalid indicator period")
        out[k]=v
    if "fast" in out and (out["fast"]>=out["slow"] or out["slow"]+out["signal"]>120):raise ValueError("invalid MACD periods")
    if name=="adx" and out["period"]+out["smooth"]>120:raise ValueError("invalid ADX periods")
    return dict(indicator=name,params=out,offset=offset)

def indicator_value(rows,operand):
    """Reuse canonical Builder formulas on the same bounded closed observed OHLC."""
    import math,sys
    from pathlib import Path
    from .prepared_math import PUBLIC_MATH
    name,p=operand["indicator"],operand["params"]
    if not rows:return None
    def compute():
        builder=str(Path(__file__).resolve().parents[3]/"builder")
        if builder not in sys.path:sys.path.insert(0,builder)
        import algo_builder as engine
        import numpy as np
        c=np.array([float(r["close"]) for r in rows]);h=np.array([float(r["high"]) for r in rows]);l=np.array([float(r["low"]) for r in rows])
        required=p.get("period",0)
        if name=="rsi":required+=1
        elif name=="adx":required+=p["smooth"]
        elif name.startswith("macd"):required=p["slow"]+p["signal"]-1
        if len(c)<required:return None
        if name=="rsi":v=engine.rsi_calc(c,p["period"])[-1]
        elif name=="adx":v=engine.dmi_calc(h,l,c,p["period"],p["smooth"])[0][-1]
        elif name.startswith("bb_"):v=engine.bb_calc(c,p["period"],p["width"])[("bb_upper","bb_mid","bb_lower").index(name)][-1]
        else:v=engine.macd_calc(c,p["fast"],p["slow"],p["signal"])[("macd","macd_signal","macd_hist").index(name)][-1]
        return str(float(v)) if math.isfinite(v) else None
    return PUBLIC_MATH.get("scan-configurable-indicator-v1",[rows,name,p],compute)


HISTORY_WINDOW_DAYS=7

def history_window(start,end):
    """Bounded inclusive cutoff window; the next window has no gaps or overlap."""
    from datetime import timedelta
    if end<start:raise ValueError("invalid historical range")
    last=min(end,start+timedelta(days=HISTORY_WINDOW_DAYS-1))
    return last,(last+timedelta(days=1) if last<end else None)

def _observation_day(value):
    if not isinstance(value,str) or date.fromisoformat(value).isoformat()!=value:
        raise ValueError("invalid cutoff date")
    return value


def _cutoff_row(row,cutoff_day,*,prior=False):
    if not isinstance(row,dict) or row.get("state") not in ("match","no_match","unknown"):
        raise ValueError("invalid cutoff evidence")
    day=row.get("day")
    if day is None:
        if row["state"]!="unknown":raise ValueError("missing matched observation")
    else:
        _observation_day(day)
        if day>cutoff_day or (prior and day==cutoff_day):
            raise ValueError("historical observation after cutoff")
    return day


def history_coverage(items,cutoff_day):
    """Age of the latest known observation, not an exchange-session or trade claim."""
    _observation_day(cutoff_day)
    result=dict(observed_on_cutoff=0,older_observation=0,unavailable=0,matched_on_cutoff=0,matched_older=0)
    for row in items:
        day=_cutoff_row(row,cutoff_day)
        if day is None:result["unavailable"]+=1;continue
        same=day==cutoff_day
        result["observed_on_cutoff" if same else "older_observation"]+=1
        if row["state"]=="match":result["matched_on_cutoff" if same else "matched_older"]+=1
    return result


TRANSITIONS=("new_observation_match","continuing_match","prior_unknown_match","older_match","no_match","unknown")

def history_transitions(items,previous,cutoff_day):
    """Adjacent acquisition cutoffs, not verified sessions or trade signals."""
    _observation_day(cutoff_day)
    for row in previous:_cutoff_row(row,cutoff_day,prior=True)
    for row in items:_cutoff_row(row,cutoff_day)
    old={row["instrument_id"]:row for row in previous}
    if len(old)!=len(previous) or len({r["instrument_id"] for r in items})!=len(items):
        raise ValueError("ambiguous instrument identity")
    counts=dict.fromkeys(TRANSITIONS,0)
    result=[]
    for row in items:
        prior=old.get(row["instrument_id"])
        prior_state=prior["state"] if prior else "unknown"
        prior_day=prior.get("day") if prior else None
        day=row.get("day")
        # A completed weekly bar or a late-acquired daily bar may first become
        # available after its observation day. Compare the observed bar identity,
        # not the calendar cutoff. Revisions of the same bar are not new bars.
        advanced=bool(day and (not prior_day or day>prior_day))
        if row["state"]!="match":status=row["state"]
        elif not advanced:status="older_match"
        elif prior_state=="no_match":status="new_observation_match"
        elif prior_state=="match":status="continuing_match"
        else:status="prior_unknown_match"
        counts[status]+=1
        result.append(dict(row,transition=dict(state=status,observation_advanced=advanced,
            on_cutoff_observation=day==cutoff_day,prior_state=prior_state,prior_observation_day=prior_day,
            prior_fetched_at=prior.get("fetched_at") if prior else None,
            prior_conditions=prior.get("conditions",[]) if prior else [])))
    return result,counts


def validate_universe(symbols):
    import re
    if not isinstance(symbols,list) or len(symbols)>50:raise ValueError("select at most 50 explicit symbols")
    if any(not isinstance(s,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",s) for s in symbols):raise ValueError("invalid scan symbol")
    if len(set(symbols))!=len(symbols):raise ValueError("duplicate scan symbol")
    return sorted(symbols)
MATH=("add","subtract","multiply","divide")
DISPLAY_COLUMNS=("symbol","state","exchange","close","change_pct","volume","day","fetched_at","matched_conditions")
DISPLAY_SORTS=("symbol","close","change_pct","volume")
DISPLAY_STATES=("all","match","no_match","unknown")

def validate_view(view):
    if not isinstance(view,dict) or set(view)!={"tags","columns","sort","state"}:raise ValueError("invalid scan view")
    tags,columns=view["tags"],view["columns"]
    if not isinstance(tags,list) or len(tags)>8:raise ValueError("invalid scan tags")
    if any(not isinstance(t,str) or not 1<=len(t.strip())<=24 or any(ord(c)<32 for c in t) for t in tags):raise ValueError("invalid scan tag")
    tags=[t.strip() for t in tags]
    if len(set(t.casefold() for t in tags))!=len(tags):raise ValueError("duplicate scan tag")
    if not isinstance(columns,list) or not 2<=len(columns)<=len(DISPLAY_COLUMNS) or any(c not in DISPLAY_COLUMNS for c in columns) or len(set(columns))!=len(columns) or not {"symbol","state"}.issubset(columns):raise ValueError("invalid scan columns")
    if view["sort"] not in DISPLAY_SORTS or view["state"] not in DISPLAY_STATES:raise ValueError("invalid scan display settings")
    return dict(tags=tags,columns=list(columns),sort=view["sort"],state=view["state"])

def validate(tree):
    """No expression evaluation or silently dropped conditions."""
    count=0
    operand_count=0
    pattern_count=0
    def operand(obj,depth=0):
        nonlocal operand_count,pattern_count
        operand_count+=1
        if operand_count>96 or depth>2 or not isinstance(obj,dict):raise ValueError("operand budget exceeded")
        if set(obj)=={"math","left","right"}:
            if obj["math"] not in MATH:raise ValueError("invalid arithmetic operator")
            return dict(math=obj["math"],left=operand(obj["left"],depth+1),right=operand(obj["right"],depth+1))
        if set(obj)=={"number"}:
            if type(obj["number"]) not in (int,float,str):raise ValueError("invalid number")
            try:d=Decimal(str(obj["number"]))
            except InvalidOperation:raise ValueError("invalid number") from None
            if not d.is_finite() or d.copy_abs()>Decimal("1e15") or (d and d.adjusted() < -15):raise ValueError("invalid number")
            return {"number":str(d)}
        if set(obj)=={"indicator","params","offset"}:return indicator_operand(obj)
        if set(obj)=={"pattern","offset"}:
            pattern_count+=1
            if pattern_count>4:raise ValueError("at most four pattern operands allowed")
            return validate_pattern(obj)
        if set(obj)!={"field","offset"} or obj["field"] not in FIELDS or type(obj["offset"]) is not int or not 0<=obj["offset"]<=10:
            raise ValueError("invalid field or observation offset")
        return dict(obj)
    def visit(obj,depth):
        nonlocal count
        count+=1
        if count>24 or depth>3 or not isinstance(obj,dict):raise ValueError("filter budget exceeded")
        if set(obj)=={"group","children"}:
            if obj["group"] not in ("all","any") or not isinstance(obj["children"],list) or not 1<=len(obj["children"])<=12:
                raise ValueError("invalid group")
            children=[visit(x,depth+1) for x in obj["children"]]
            if all(x.get("enabled") is False for x in children):raise ValueError("group requires an enabled condition")
            return dict(group=obj["group"],children=children)
        if set(obj) not in ({"left","op","right"},{"left","op","right","enabled"}) or obj["op"] not in OPS or type(obj.get("enabled",True)) is not bool:raise ValueError("invalid condition")
        condition=dict(left=operand(obj["left"]),op=obj["op"],right=operand(obj["right"]))
        if obj.get("enabled") is False:condition["enabled"]=False
        return condition
    normalized=visit(tree,0)
    if normalized.get("enabled") is False:raise ValueError("scan requires an enabled condition")
    return normalized

def evaluate(rows,tree,*,intraday_price_only=False):
    # Intraday callers must use the same comparator, without attributing daily
    # metrics/indicators to a minute grid. The canonical source qualifies bars.
    if type(intraday_price_only) is not bool:raise ValueError('invalid evaluator scope')
    if intraday_price_only and (set(tree)!={"left","op","right"} or set(tree["left"])!={"field","offset"}
            or tree["left"]["field"] not in ("open","high","low","close","volume")
            or tree["left"]["offset"]!=0 or set(tree["right"])!={"number"} or validate(tree)!=tree):
        raise ValueError('intraday evaluator accepts literal price/volume only')
    cache={}
    def values(offset):
        if offset not in cache:
            subset=rows[:max(0,len(rows)-offset)] if offset else rows
            if not subset:cache[offset]={}
            else:
                subset=subset[-120:]
                cache[offset]={**{k:subset[-1].get(k) for k in ("open","high","low","close","volume")},
                               **({} if intraday_price_only else prepared_daily_metrics(subset))}
        return cache[offset]
    def val(operand,shift=0):
        if "number" in operand:return Decimal(operand["number"])
        if "math" in operand:
            a,b=val(operand["left"],shift),val(operand["right"],shift)
            if a is None or b is None:return None
            try:
                with localcontext() as ctx:
                    ctx.prec=40
                    op=operand["math"]
                    if op=="add":v=a+b
                    elif op=="subtract":v=a-b
                    elif op=="multiply":v=a*b
                    elif b==0:return None
                    else:v=a/b
                    return v if v.is_finite() and abs(v)<=Decimal("1e15") else None
            except DecimalException:return None
        if "pattern" in operand:
            raw=pattern_distance(rows,operand,shift)
        elif "indicator" in operand:
            end=max(0,len(rows)-operand["offset"]-shift)
            raw=indicator_value(rows[max(0,end-120):end],operand)
        else:raw=values(operand["offset"]+shift).get(operand["field"])
        try:
            v=Decimal(str(raw)) if raw is not None else None
            return v if v is not None and v.is_finite() else None
        except DecimalException:return None
    evidence=[]
    def patterns(operand,path):
        if "pattern" in operand:return [dict(path=path,**window_evidence(rows,operand))]
        if "math" in operand:return patterns(operand["left"],path+["left"])+patterns(operand["right"],path+["right"])
        return []
    def visit(node,path):
        if "group" in node:
            children=[]
            for i,x in enumerate(node["children"]):
                if x.get("enabled") is False:
                    evidence.append(dict(path=path+[i],left=None,right=None,previous_left=None,previous_right=None,
                                         op=x["op"],matched=None,disabled=True,left_operand=x["left"],right_operand=x["right"]))
                else:children.append(visit(x,path+[i]))
            if node["group"]=="all":
                return False if False in children else None if None in children else True
            return True if True in children else None if None in children else False
        a,b=val(node["left"]),val(node["right"]);op=node["op"]
        previous_a=previous_b=None;ok=None
        if a is not None and b is not None:
            if op=="gt":ok=a>b
            elif op=="gte":ok=a>=b
            elif op=="lt":ok=a<b
            elif op=="lte":ok=a<=b
            elif op=="eq":ok=a==b
            else:
                previous_a,previous_b=val(node["left"],1),val(node["right"],1)
                if previous_a is not None and previous_b is not None:
                    ok=(a>b and previous_a<=previous_b) if op=="cross_above" else (a<b and previous_a>=previous_b)
        condition=dict(path=path,left=str(a) if a is not None else None,right=str(b) if b is not None else None,
            previous_left=str(previous_a) if previous_a is not None else None,previous_right=str(previous_b) if previous_b is not None else None,
            op=op,matched=ok,left_operand=node["left"],right_operand=node["right"])
        pattern_details=patterns(node["left"],["left"])+patterns(node["right"],["right"])
        if pattern_details:condition["pattern_windows"]=pattern_details
        evidence.append(condition)
        return ok
    result=visit(tree,[]) if rows else None
    return dict(state="unknown" if result is None else "match" if result else "no_match",conditions=evidence,
                observations=len(rows),day=rows[-1]["day"] if rows and not intraday_price_only else None,
                fetched_at=rows[-1]["fetched_at"] if rows and not intraday_price_only else None,close=rows[-1]["close"] if rows else None,
                volume=rows[-1]["volume"] if rows else None,
                change_pct=values(0).get("last_observation_change_pct") if rows else None)


# A separate chart registry: grouped outputs, not scanner filter operands.
_CHART_PRICE = ("close", "open", "high", "low", "hl2", "hlc3", "ohlc4")
_CHART_LEN = (20, 2, 250)
_CHART_SOURCE = _CHART_PRICE
_CHART_MA = {"period": _CHART_LEN, "source": _CHART_SOURCE}
_CHART_CATALOG = {
    **{key: (label, "Trend", "price", _CHART_MA, ("value",), ())
       for key, label in (
           ("sma", "Simple moving average"), ("ema", "Exponential moving average"),
           ("wma", "Weighted moving average"), ("rma", "Wilder moving average"),
           ("hma", "Hull moving average"),
       )},
    "rsi": ("Relative strength index", "Momentum", "rsi",
            {"period": (14, 2, 250), "source": _CHART_SOURCE}, ("value",), ()),
    "macd": ("MACD", "Momentum", "macd",
             {"fast": (12, 2, 100), "slow": (26, 3, 200), "signal": (9, 2, 100)},
             ("line", "signal", "histogram"), ()),
    "bollinger": ("Bollinger Bands", "Volatility", "price",
                  {**_CHART_MA, "width": (2.0, .1, 8.0)}, ("upper", "middle", "lower"), ()),
    "atr": ("Average true range", "Volatility", "atr",
            {"period": (14, 2, 250)}, ("value",), ()),
    "dmi": ("ADX and directional movement", "Trend", "dmi",
            {"period": (14, 2, 150), "smooth": (14, 2, 150)}, ("adx", "di_plus", "di_minus"), ()),
    "supertrend": ("Supertrend", "Trend", "price",
                   {"period": (10, 2, 250), "multiplier": (3.0, .1, 20.0)}, ("line", "direction"), ()),
    "donchian": ("Donchian channel (prior bars)", "Volatility", "price",
                {"period": _CHART_LEN}, ("upper", "middle", "lower"), ()),
    "volume": ("Observed volume", "Participation", "volume", {}, ("value",), ("observed_volume",)),
    "volume_sma": ("Volume moving average", "Participation", "volume", {"period": _CHART_LEN},
                   ("value",), ("observed_volume",)),
    "rvol": ("Relative volume", "Participation", "rvol", {"period": _CHART_LEN},
             ("value",), ("observed_volume",)),
    "vwap": ("Session VWAP (bar HLC3 approximation)", "Participation", "price", {},
             ("value",), ("observed_volume", "reviewed_session_open", "intraday")),
    "orb": ("Opening range", "Session levels", "price", {"minutes": (15, 1, 120)},
            ("high", "middle", "low"), ("reviewed_session_open", "intraday")),
    "pivots": ("Classic session pivots", "Session levels", "price", {},
               ("pivot", "r1", "r2", "r3", "s1", "s2", "s3"), ("previous_complete_session", "intraday")),
    "cpr": ("Central pivot range", "Session levels", "price", {},
            ("top", "pivot", "bottom"), ("previous_complete_session", "intraday")),
    "smc": ("Confirmed market structure", "Structure", "price", {},
            ("swing_high", "swing_low", "bos", "choch", "bullish_fvg_pct", "bearish_fvg_pct"),
            ("reviewed_session_open", "intraday")),
}
_CHART_MAX_BARS = 1500
_CHART_MAX_SELECTIONS = 12
_CHART_INTRADAY = frozenset((60, 180, 300, 900, 1800, 3600))


def chart_indicator_catalog():
    """Return the built-in read-only chart catalog and safe settings."""
    indicators = []
    for key, (label, group, pane, schema, series, requires) in _CHART_CATALOG.items():
        params = {}
        for name, spec in schema.items():
            if name == "source":
                params[name] = dict(type="choice", default=spec[0], choices=list(spec))
            else:
                default, low, high = spec
                params[name] = dict(type="integer" if type(default) is int else "number",
                                    default=default, min=low, max=high)
        indicators.append(dict(id=key, label=label, group=group, pane=pane, params=params,
                               series=list(series), requires=list(requires)))
    return dict(max_bars=_CHART_MAX_BARS, max_selections=_CHART_MAX_SELECTIONS, indicators=indicators)


def validate_chart_indicator_selections(selections):
    """Return canonical bounded selections, with defaults resolved before fetching data."""
    if not isinstance(selections, (list, tuple)) or len(selections) > _CHART_MAX_SELECTIONS:
        raise ValueError("invalid chart indicator selections")
    out = []
    seen = set()
    for item in selections:
        if not isinstance(item, dict) or set(item) - {"id", "params"}:
            raise ValueError("invalid chart indicator selection")
        key, params = item.get("id"), item.get("params", {})
        if not isinstance(key, str) or key not in _CHART_CATALOG or not isinstance(params, dict):
            raise ValueError("unknown chart indicator or settings")
        schema = _CHART_CATALOG[key][3]
        if set(params) - set(schema):
            raise ValueError("unknown chart indicator settings")
        clean = {}
        for name, spec in schema.items():
            value = params.get(name, spec[0])
            if name == "source":
                valid = isinstance(value, str) and value in spec
            else:
                allowed = (int,) if type(spec[0]) is int else (int, float)
                valid = type(value) in allowed and spec[1] <= value <= spec[2]
            if not valid:
                raise ValueError("invalid chart indicator setting")
            clean[name] = value
        if key == "macd" and clean["fast"] >= clean["slow"]:
            raise ValueError("MACD fast period must be shorter than slow period")
        fingerprint = (key, tuple(clean.items()))
        if fingerprint in seen:
            raise ValueError("duplicate chart indicator selection")
        seen.add(fingerprint)
        out.append(dict(id=key, params=clean))
    return out


def _chart_series_input(rows, timeframe_seconds):
    """Accept only a bounded, ascending, canonical closed series from the chart service."""
    import math
    if not isinstance(rows, (list, tuple)) or len(rows) > _CHART_MAX_BARS:
        raise ValueError("invalid chart series length")
    if timeframe_seconds is not None and (
        type(timeframe_seconds) is not int or timeframe_seconds not in _CHART_INTRADAY
    ):
        raise ValueError("invalid canonical intraday timeframe")
    stamps, bars = [], []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid chart candle")
        stamp = row.get("time_ms")
        if (type(stamp) is not int or not 0 < stamp <= 9_007_199_254_740_991
                or stamps and stamp <= stamps[-1] or row.get("closed", True) is not True):
            raise ValueError("chart candles must be closed and ordered")
        values = []
        for name in ("open", "high", "low", "close", "volume"):
            x = row.get(name)
            if x is None and name == "volume":
                values.append(float("nan"))
                continue
            if not isinstance(x, (int, float, str, Decimal)) or type(x) is bool:
                raise ValueError("invalid candle number")
            try:
                value = float(x)
            except (ValueError, OverflowError):
                raise ValueError("invalid candle number") from None
            if not math.isfinite(value) or not 0 <= value <= 1e100 or name != "volume" and not value:
                raise ValueError("invalid candle number")
            values.append(value)
        o, h, l, c, _ = values
        if not l <= min(o, c) <= max(o, c) <= h:
            raise ValueError("invalid candle price geometry")
        stamps.append(stamp)
        bars.append(values)
    return stamps, bars


def _chart_sessions(stamps, ends, dt, sessions):
    """Bind single-span, reviewed sessions supplied by the authorized chart loader."""
    if not isinstance(sessions, (list, tuple)) or len(sessions) > _CHART_MAX_BARS:
        raise ValueError("invalid reviewed chart sessions")
    if sessions and dt is None:
        raise ValueError("reviewed intraday sessions require a timeframe")
    groups = []
    pos = 0
    last_end = 0
    for session in sessions:
        if not isinstance(session, (list, tuple)) or len(session) != 2:
            raise ValueError("invalid reviewed chart session")
        start, end = session
        if (type(start) is not int or type(end) is not int or not last_end <= start < end
                or end - start > 86_400_000 or end > 9_007_199_254_740_991):
            raise ValueError("invalid reviewed chart session")
        last_end = end
        while pos < len(stamps) and stamps[pos] < start:
            pos += 1
        first = pos
        while pos < len(stamps) and stamps[pos] < end:
            offset = stamps[pos] - start
            if offset % dt or ends[pos] != min(stamps[pos] + dt, end):
                raise ValueError("chart candle is not aligned to its reviewed session")
            pos += 1
        prefix = first
        while prefix < pos and stamps[prefix] == start + (prefix - first) * dt:
            prefix += 1
        complete = prefix == pos and prefix > first and ends[prefix-1] == end
        groups.append((first, prefix, complete))
    return groups


def _chart_session_values(key, p, arrays, stamps, ends, dt, groups):
    import numpy as np
    _, h, l, c, v = arrays
    names = _CHART_CATALOG[key][4]
    out = {name: np.full(len(c), np.nan) for name in names}
    if not groups:
        return out, "reviewed_intraday_session_required"
    if key == "orb" and p["minutes"] * 60_000 % dt:
        return out, "opening_range_not_aligned_to_timeframe"

    previous = None
    for first, stop, complete in groups:
        if key == "vwap":
            if stop > first:
                invalid = np.flatnonzero(~np.isfinite(v[first:stop]))
                end = first + int(invalid[0]) if invalid.size else stop
                vols = np.cumsum(v[first:end])
                weighted = np.cumsum((h[first:end] + l[first:end] + c[first:end]) / 3 * v[first:end])
                np.divide(weighted, vols, where=vols > 0, out=out["value"][first:end])
        elif key == "orb":
            n = p["minutes"] * 60_000 // dt
            if stop - first >= n and ends[first+n-1] == stamps[first] + p["minutes"] * 60_000:
                hi, lo = float(max(h[first:first+n])), float(min(l[first:first+n]))
                # Assign first to the candle that closes the opening range; no future exposure.
                for name, value in zip(names, (hi, (hi + lo) / 2, lo)):
                    out[name][first+n-1:stop] = value
        elif key == "smc":
            _chart_structure_values(out, h, l, c, first, stop)
        elif previous is not None:
            ph, pl, pc = previous
            pivot, middle = (ph + pl + pc) / 3, (ph + pl) / 2
            edge = 2 * pivot - middle
            values = (
                (pivot, 2*pivot-pl, pivot+ph-pl, ph+2*(pivot-pl), 2*pivot-ph, pivot-ph+pl, pl-2*(ph-pivot))
                if key == "pivots" else (max(middle, edge), pivot, min(middle, edge))
            )
            for name, value in zip(names, values):
                out[name][first:stop] = value
        previous = (max(h[first:stop]), min(l[first:stop]), c[stop-1]) if complete else None
    return out, ("previous_complete_session_required" if key in ("cpr", "pivots")
                 else "positive_complete_session_volume_required" if key == "vwap"
                 else "insufficient_contiguous_session_candles")


def _chart_structure_values(out, high, low, close, start, stop):
    """Builder's 3-left/3-right, session-reset structure. Emit on confirmation only."""
    import math
    current_h = current_l = math.nan
    used_h = used_l = False
    trend = 0
    for i in range(start, stop):
        k = i - 3
        if k - 3 >= start:
            if high[k] == max(high[k-3:i+1]) and high[k] > max(high[k-3:k]):
                current_h, used_h = high[k], False
            if low[k] == min(low[k-3:i+1]) and low[k] < min(low[k-3:k]):
                current_l, used_l = low[k], False
            out["swing_high"][i], out["swing_low"][i] = current_h, current_l
            out["bos"][i] = out["choch"][i] = 0
            if not used_h and close[i] > current_h:
                out["bos"][i] = 1
                if trend == -1:
                    out["choch"][i] = 1
                used_h, trend = True, 1
            elif not used_l and close[i] < current_l:
                out["bos"][i] = -1
                if trend == 1:
                    out["choch"][i] = -1
                used_l, trend = True, -1
        if i >= start + 2:
            out["bullish_fvg_pct"][i] = out["bearish_fvg_pct"][i] = 0
            if low[i] > high[i-2]:
                out["bullish_fvg_pct"][i] = 100 * (low[i] - high[i-2]) / close[i]
            if high[i] < low[i-2]:
                out["bearish_fvg_pct"][i] = 100 * (low[i-2] - high[i]) / close[i]


def _chart_standard_values(key, p, arrays):
    import numpy as np
    import pandas as pd
    import algo_builder as engine
    o, h, l, c, v = arrays
    period = p.get("period")
    source = p.get("source", "close")
    price = {"open": o, "high": h, "low": l, "close": c, "hl2": (h+l)/2,
             "hlc3": (h+l+c)/3, "ohlc4": (o+h+l+c)/4}[source]
    if key in ("sma", "ema", "wma", "rma", "hma"):
        return (engine.ma_calc(price, key, period),)
    if key == "rsi":
        return (engine.rsi_calc(price, period),)
    if key == "macd":
        return engine.macd_calc(price, p["fast"], p["slow"], p["signal"])
    if key == "bollinger":
        return engine.bb_calc(price, period, p["width"])
    if key == "atr":
        return (engine.rma_arr(engine.tr_calc(h, l, c), period),)
    if key == "dmi":
        adx, plus, minus = engine.dmi_calc(h, l, c, period, p["smooth"])
        # The Builder internally zero-seeds DX. Do not expose that seed as a fully warmed ADX.
        adx[:period + p["smooth"] - 2] = np.nan
        adx[~(plus + minus > 0)] = np.nan
        return adx, plus, minus
    if key == "supertrend":
        return engine.supertrend_calc(h, l, c, period, p["multiplier"])
    if key == "donchian":
        hi = pd.Series(h).rolling(period).max().shift(1).to_numpy()
        lo = pd.Series(l).rolling(period).min().shift(1).to_numpy()
        return hi, (hi + lo)/2, lo
    if key == "volume":
        return (v,)
    mean = engine.ma_calc(v, "sma", period)
    if key == "volume_sma":
        return (mean,)
    out = np.full(len(v), np.nan)
    np.divide(v, mean, where=mean > 0, out=out)
    return (out,)


def calculate_chart_indicators(rows, selections, *, timeframe_seconds=None, reviewed_sessions=(), break_before=()):
    """Calculate read-only traces on server-verified, closed chart bars, never fetch data.

    For non-intraday charts the loader must have verified the canonical period sequence.
    For intraday charts, indicator state resets on unresolved time gaps. The loader must
    supply reviewed, consecutive single-span sessions for session-dependent studies;
    a missing session must be represented by its reviewed interval, even with no bars.
    """
    import math
    import sys
    from pathlib import Path
    import numpy as np

    requested = validate_chart_indicator_selections(selections)
    stamps, values = _chart_series_input(rows, timeframe_seconds)
    dt = timeframe_seconds * 1000 if timeframe_seconds is not None else None
    ends = [row.get("end_ms", stamp + dt) for stamp, row in zip(stamps, rows)] if dt is not None else []
    if any(type(end) is not int or not stamp < end <= stamp + dt for stamp, end in zip(stamps, ends)):
        raise ValueError("invalid closed bucket end")
    groups = _chart_sessions(stamps, ends, dt, reviewed_sessions)
    # Keep known complete session transitions; never bridge an unreviewed or missing interval.
    permitted = {right[0] for left, right in zip(groups, groups[1:])
                 if left[2] and right[0] < right[1] and left[1] == right[0]}
    if any(type(index) is not int or not 0<index<len(stamps) for index in break_before):
        raise ValueError("invalid indicator history boundaries")
    breaks = set(break_before) | {i for i in range(1,len(stamps)) if dt is not None
                                  and stamps[i] != ends[i-1] and i not in permitted}
    cuts = [0, *sorted(breaks), len(stamps)]
    if dt is not None and any(a > b for a, b in zip(ends, stamps[1:])):
        raise ValueError("overlapping chart candles")
    arrays = np.array(values, dtype=float).reshape((-1, 5)).T
    if requested and stamps:
        builder = str(Path(__file__).resolve().parents[3] / "builder")
        if builder not in sys.path:
            sys.path.insert(0, builder)
    results = []
    for item in requested:
        key, p = item["id"], item["params"]
        names = _CHART_CATALOG[key][4]
        reason = "insufficient_closed_candles"
        if key in ("vwap", "orb", "pivots", "cpr", "smc"):
            out, reason = _chart_session_values(key, p, arrays, stamps, ends, dt, groups)
        else:
            out = {name: np.full(len(stamps), np.nan) for name in names}
            if "observed_volume" in _CHART_CATALOG[key][5]:
                reason = "insufficient_observed_volume"
            with np.errstate(all="ignore"):
                for first, stop in zip(cuts, cuts[1:]):
                    if stop > first:
                        for name, trace in zip(names, _chart_standard_values(key, p, arrays[:, first:stop])):
                            out[name][first:stop] = trace
        series = {name: [float(v) if math.isfinite(v) else None for v in trace]
                  for name, trace in out.items()}
        observed = any(v is not None for trace in series.values() for v in trace)
        latest = bool(stamps) and any(trace[-1] is not None for trace in series.values())
        state = "observed" if latest else "partial" if observed else "unavailable"
        results.append(dict(id=key, params=p, state=state, reason=None if latest else reason, series=series))
    return dict(timestamps_ms=stamps, indicators=results)
