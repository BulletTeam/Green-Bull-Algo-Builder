
# Immutable per-revision indicator instances. Output aliases are scoped to a
# single strategy, not global signal IDs or another calculation engine.
INDICATOR_INSTANCE_OUTPUTS = {
    "ma1": ("ma1",), "rsi": ("rsi",), "adx": ("adx","dip","dim"),
    "atr": ("atr","bodyatr"), "st1": ("st1","st1dir"),
    "macd": ("macd_l","macd_s","macd_h"), "bb": ("bbup","bbmid","bblow","bbw"),
    "orb": ("orbh","orbl","orbm","orbr"), "vol": ("volsma","rvol"),
    "don": ("donhi","donlo"), "vwap": ("vwap",),
    "pivot": ("pivp","r1","r2","r3","s1","s2","s3"),
    "cpr": ("cprt","cprb","cprw"), "swing": ("swh","swl"),
    "structure": ("bos","choch"), "fvg": ("fvgb","fvgs"),
    "insb": ("insb",), "nr7": ("nr7",), "vrpz": ("vrpz",),
}
MAX_INDICATOR_INSTANCES = 128


def normalize_indicator_instances(raw, defaults, base_tf):
    if not isinstance(raw,list) or len(raw)>MAX_INDICATOR_INSTANCES:
        raise ValueError("Invalid indicator instance list")
    seen=set(); positions=set(); out=[]
    for item in raw:
        if not isinstance(item,dict) or set(item)!={"id","family","ordinal","params"}:
            raise ValueError("Invalid indicator instance")
        iid,group,ordinal,params=(item[k] for k in ("id","family","ordinal","params"))
        if not isinstance(iid,str) or len(iid)!=33 or iid[0]!="i" or any(c not in "0123456789abcdef" for c in iid[1:]) or iid in seen:
            raise ValueError("Invalid or duplicate indicator instance ID")
        if type(ordinal) is not int or not 1<=ordinal<=100000 or ordinal in positions:
            raise ValueError("Invalid indicator instance number")
        if not isinstance(group,str) or group not in INDICATOR_INSTANCE_OUTPUTS:
            raise ValueError("Unknown indicator instance family")
        expected=defaults.get(group,{})
        if not isinstance(params,dict) or set(params)!=set(expected):
            raise ValueError("Invalid indicator instance parameters")
        clean={}
        for k,value in params.items():
            if k=="type":
                if value not in ("ema","sma","wma","rma","hma"):raise ValueError("Invalid average type")
            elif k=="src":
                if value not in ("close","open","high","low","hl2","hlc3","ohlc4"):raise ValueError("Invalid price source")
            elif k=="tf":
                if type(value) is not int or not 0<=value<=375 or (value and value%base_tf):
                    raise ValueError("Invalid indicator timeframe")
            elif k=="mult":
                if type(value) not in (int,float) or not math.isfinite(value) or not 0.01<=value<=20:
                    raise ValueError("Invalid indicator multiplier")
            elif type(value) is not int or not 1<=value<=(375 if k=="mins" else 1000):
                raise ValueError("Invalid indicator period")
            clean[k]=value
        if group=="macd" and clean["fast"]>=clean["slow"]:
            raise ValueError("MACD fast period must be shorter than slow period")
        seen.add(iid);positions.add(ordinal)
        out.append(dict(id=iid,family=group,ordinal=ordinal,params=clean))
    return out


def instance_indicator_outputs(instances):
    return {f'{i["id"]}:{key}':key for i in instances
            for key in INDICATOR_INSTANCE_OUTPUTS[i["family"]]}


def strategy_source_indicators(settings):
    """Compute only the new instances actually referenced by enabled rules."""
    ind=settings["ind"]
    if not ind.get("instances"):return ind
    refs={slot[field].partition(":")[0]
          for case in settings["cases"] if case["on"]
          for part in ("entry","exit") for slot in case[part] if slot["on"]
          for field in (("l",) if slot["op"] in ("rising","falling") else ("l","r"))}
    return {**ind,"instances":[row for row in ind["instances"] if row["id"] in refs]}


def add_indicator_instance_sources(D,B,S,instances):
    """Alias exact shared series; repeated identical configurations share arrays."""
    calculated={}
    for item in instances:
        group=item["family"];params=item["params"]
        if params:
            key=(group,tuple(sorted(params.items())))
            if key not in calculated:
                calculated[key]=indicator_family_arrays(D,B,group,params)
            arrays=calculated[key]
        else:
            arrays=S
        for name in INDICATOR_INSTANCE_OUTPUTS[group]:
            S[f'{item["id"]}:{name}']=arrays[name]
