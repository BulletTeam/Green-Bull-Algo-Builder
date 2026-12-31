"""Bounded private research sheet metadata; view controls never mutate cells."""
import re
from decimal import Decimal, DecimalException, localcontext

CELL = re.compile(r"[A-F](?:[1-9]|1[0-2])")
NAME = re.compile(r"R_[A-Z][A-Z0-9_]{0,19}")
NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")


def _num(value):
    if not isinstance(value,str) or len(value)>32 or not NUMBER.fullmatch(value):
        raise ValueError("invalid validation bound")
    d=Decimal(value)
    if not d.is_finite() or abs(d)>Decimal("1e20"):raise ValueError("invalid validation bound")
    return d


def validate_settings(value):
    if value is None:return {}
    if not isinstance(value,dict) or set(value)-{"named_ranges","formats","validation","view"}:
        raise ValueError("invalid sheet settings")
    result={}
    if "named_ranges" in value:
        names=value["named_ranges"]
        if not isinstance(names,dict) or len(names)>8:raise ValueError("invalid named ranges")
        out={}
        for key,pair in names.items():
            if (not isinstance(key,str) or not NAME.fullmatch(key) or not isinstance(pair,list)
                    or len(pair)!=2 or any(not isinstance(c,str) or not CELL.fullmatch(c) for c in pair)):
                raise ValueError("invalid named range")
            out[key]=list(pair)
        result["named_ranges"]=out
    if "formats" in value:
        formats=value["formats"]
        if not isinstance(formats,dict) or len(formats)>24:raise ValueError("invalid sheet formats")
        out={}
        for key,f in formats.items():
            if (not isinstance(key,str) or not CELL.fullmatch(key) or not isinstance(f,dict)
                    or set(f)!={"kind","decimals"} or f["kind"] not in ("number","percent")
                    or type(f["decimals"]) is not int or not 0<=f["decimals"]<=6):
                raise ValueError("invalid sheet format")
            out[key]=dict(f)
        result["formats"]=out
    if "validation" in value:
        rules=value["validation"]
        if not isinstance(rules,dict) or len(rules)>24:raise ValueError("invalid sheet validation")
        out={}
        for key,rule in rules.items():
            if (not isinstance(key,str) or not CELL.fullmatch(key) or not isinstance(rule,dict)
                    or "kind" not in rule or rule["kind"] not in ("number","text","nonempty")):
                raise ValueError("invalid cell validation")
            kind=rule["kind"]
            if set(rule)-({"kind","min","max"} if kind=="number" else {"kind"}):
                raise ValueError("invalid cell validation")
            lo=_num(rule["min"]) if "min" in rule else None
            hi=_num(rule["max"]) if "max" in rule else None
            if lo is not None and hi is not None and lo>hi:raise ValueError("inverted validation bounds")
            out[key]=dict(rule)
        result["validation"]=out
    if "view" in value:
        view=value["view"]
        if (not isinstance(view,dict) or set(view)-{"filter_column","contains","sort_column","direction","chart_column"}):
            raise ValueError("invalid sheet view")
        if ("filter_column" in view)!=("contains" in view) or ("sort_column" in view)!=("direction" in view):
            raise ValueError("incomplete sheet view")
        if any(not isinstance(view[k],str) or len(view[k])!=1 or view[k] not in "ABCDEF"
               for k in ("filter_column","sort_column","chart_column") if k in view):
            raise ValueError("invalid sheet view column")
        if "contains" in view and (not isinstance(view["contains"],str) or len(view["contains"])>64
                                    or any(ord(c)<32 for c in view["contains"])):
            raise ValueError("invalid sheet filter")
        if "direction" in view and view["direction"] not in ("asc","desc"):raise ValueError("invalid sheet sort")
        result["view"]=dict(view)
    return result


def accepts(value,rule):
    if not rule:return True
    kind=rule["kind"]
    if kind=="nonempty":return value!=""
    if kind=="text":return isinstance(value,str) and bool(value)
    if not isinstance(value,Decimal):return False
    return (("min" not in rule or value>=_num(rule["min"])) and
            ("max" not in rule or value<=_num(rule["max"])))


def display(value,fmt):
    if not fmt or not isinstance(value,Decimal):return None
    with localcontext() as ctx:
        ctx.prec=40
        if fmt["kind"]=="percent":value*=100
        return format(value,f".{fmt['decimals']}f")+("%" if fmt["kind"]=="percent" else "")


def view_projection(cells, numeric, settings):
    """Filter/sort by original rows; chart only exact numeric values, no gaps filled."""
    view=settings.get("view",{})
    rows=list(range(1,13))
    if "filter_column" in view:
        col=view["filter_column"];needle=view["contains"].casefold()
        rows=[i for i in rows if needle in str(cells.get(col+str(i),{}).get("value") or "").casefold()]
    if "sort_column" in view:
        col=view["sort_column"]
        known=[i for i in rows if col+str(i) in numeric]
        missing=[i for i in rows if col+str(i) not in numeric]
        # Stable numeric ordering, unavailable/text rows kept at end.
        rows=sorted(known,key=lambda i:numeric[col+str(i)],reverse=view["direction"]=="desc")+missing
    result={"rows":rows}
    if "chart_column" in view:
        col=view["chart_column"]
        result["chart"]={"column":col,"points":[{"row":i,"cell":col+str(i),
                        "value":format(numeric[col+str(i)],"f") if col+str(i) in numeric else None}
                        for i in rows],"method":"exact_calculated_cells_no_interpolation"}
    return result
