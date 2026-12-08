"""Bounded, read-only daily scanner using the existing research mathematics."""
from datetime import date
from decimal import Decimal,DecimalException,InvalidOperation,localcontext
from .instrument_research import _validated_ohlc
from .research_risk import risk_metrics
from .prepared_math import prepared_daily_metrics

FIELDS=("open","high","low","close","volume","last_observation_change_pct","change_5_observations_pct",
        "change_20_observations_pct","sma20","sma50","rsi14","range20_high","range20_low",
        "atr14","bollinger20_mid","bollinger20_upper","bollinger20_lower","return_volatility20_pct")
OPS=("gt","gte","lt","lte","eq","cross_above","cross_below")
VERSION="observed_scan_v6"
INDICATORS={"rsi":{"period":(14,2,60)},"adx":{"period":(14,2,60),"smooth":(14,2,60)},
            **{k:{"period":(20,2,60),"width":(2,0.1,5)} for k in ("bb_upper","bb_mid","bb_lower")},
            **{k:{"fast":(12,2,40),"slow":(26,3,80),"signal":(9,2,30)} for k in ("macd","macd_signal","macd_hist")}}

def indicator_operand(obj):
    if not isinstance(obj,dict) or set(obj)!={"indicator","params","offset"}:raise ValueError("invalid indicator operand")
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
    operand=indicator_operand(operand)
    _validated_ohlc(rows)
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
        if day>cutoff_day:raise ValueError("historical observation after cutoff")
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
DISPLAY_COLUMNS=("symbol","state","exchange","close","change_pct","volume","day","fetched_at")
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
    def operand(obj,depth=0):
        nonlocal operand_count
        operand_count+=1
        if operand_count>96 or depth>2 or not isinstance(obj,dict):raise ValueError("operand budget exceeded")
        if set(obj)=={"math","left","right"}:
            if obj["math"] not in MATH:raise ValueError("invalid arithmetic operator")
            return dict(math=obj["math"],left=operand(obj["left"],depth+1),right=operand(obj["right"],depth+1))
        if set(obj)=={"number"}:
            if type(obj["number"]) not in (int,float,str) or len(str(obj["number"]))>64:raise ValueError("invalid number")
            try:d=Decimal(str(obj["number"]))
            except InvalidOperation:raise ValueError("invalid number") from None
            if not d.is_finite() or d.copy_abs()>Decimal("1e15") or (d and d.adjusted() < -15):raise ValueError("invalid number")
            return {"number":str(d)}
        if set(obj)=={"indicator","params","offset"}:return indicator_operand(obj)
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

def evaluate(rows,tree):
    """Evaluate only a validated rule over chronologically validated closed bars."""
    tree=validate(tree)
    # The scanner requests 120 warm-up bars plus ten offsets and
    # one prior crossover observation. Keep every observation validated.
    if not isinstance(rows,(list,tuple)) or len(rows)>131:
        raise ValueError("invalid scan history bound")
    _validated_ohlc(rows[:120])
    _validated_ohlc(rows[120:])
    if len(rows)>120 and rows[119]["day"]>=rows[120]["day"]:
        raise ValueError("invalid scan day order")
    cache={}
    def values(offset):
        if offset not in cache:
            subset=rows[:max(0,len(rows)-offset)] if offset else rows
            if not subset:cache[offset]={}
            else:
                subset=subset[-120:]
                cache[offset]={**{k:subset[-1].get(k) for k in ("open","high","low","close","volume")},
                               **prepared_daily_metrics(subset)}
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
        if "indicator" in operand:
            end=max(0,len(rows)-operand["offset"]-shift)
            raw=indicator_value(rows[max(0,end-120):end],operand)
        else:raw=values(operand["offset"]+shift).get(operand["field"])
        try:
            v=Decimal(str(raw)) if raw is not None else None
            return v if v is not None and v.is_finite() else None
        except DecimalException:return None
    evidence=[]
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
        evidence.append(dict(path=path,left=str(a) if a is not None else None,right=str(b) if b is not None else None,
            previous_left=str(previous_a) if previous_a is not None else None,previous_right=str(previous_b) if previous_b is not None else None,
            op=op,matched=ok,left_operand=node["left"],right_operand=node["right"]))
        return ok
    result=visit(tree,[]) if rows else None
    return dict(state="unknown" if result is None else "match" if result else "no_match",conditions=evidence,
                observations=len(rows),day=rows[-1]["day"] if rows else None,
                fetched_at=rows[-1]["fetched_at"] if rows else None,close=rows[-1]["close"] if rows else None,
                volume=rows[-1]["volume"] if rows else None,
                change_pct=values(0).get("last_observation_change_pct") if rows else None)
