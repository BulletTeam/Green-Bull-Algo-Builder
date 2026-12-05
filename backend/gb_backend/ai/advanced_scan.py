"""Bounded, read-only daily scanner using the existing research mathematics."""
from decimal import Decimal,InvalidOperation
from .instrument_research import summarize
from .research_risk import risk_metrics
from .prepared_math import prepared_daily_metrics

FIELDS=("open","high","low","close","volume","last_observation_change_pct","change_5_observations_pct",
        "change_20_observations_pct","sma20","sma50","rsi14","range20_high","range20_low",
        "atr14","bollinger20_mid","bollinger20_upper","bollinger20_lower","return_volatility20_pct")
OPS=("gt","gte","lt","lte","eq","cross_above","cross_below")
VERSION="observed_daily_v1"

def validate(tree):
    """No expression evaluation or silently dropped conditions."""
    count=0
    def operand(obj):
        if not isinstance(obj,dict):raise ValueError("invalid operand")
        if set(obj)=={"number"}:
            if type(obj["number"]) not in (int,float,str):raise ValueError("invalid number")
            try:d=Decimal(str(obj["number"]))
            except InvalidOperation:raise ValueError("invalid number") from None
            if not d.is_finite() or d.copy_abs()>Decimal("1e15") or (d and d.adjusted() < -15):raise ValueError("invalid number")
            return {"number":str(d)}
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
            return dict(group=obj["group"],children=[visit(x,depth+1) for x in obj["children"]])
        if set(obj)!={"left","op","right"} or obj["op"] not in OPS:raise ValueError("invalid condition")
        return dict(left=operand(obj["left"]),op=obj["op"],right=operand(obj["right"]))
    return visit(tree,0)

def evaluate(rows,tree):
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
        raw=values(operand["offset"]+shift).get(operand["field"])
        return None if raw is None else Decimal(str(raw))
    evidence=[]
    def visit(node,path):
        if "group" in node:
            children=[visit(x,path+[i]) for i,x in enumerate(node["children"])]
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
            op=op,matched=ok))
        return ok
    result=visit(tree,[]) if rows else None
    return dict(state="unknown" if result is None else "match" if result else "no_match",conditions=evidence,
                observations=len(rows),day=rows[-1]["day"] if rows else None,
                fetched_at=rows[-1]["fetched_at"] if rows else None,close=rows[-1]["close"] if rows else None,
                volume=rows[-1]["volume"] if rows else None,
                change_pct=values(0).get("last_observation_change_pct") if rows else None)
