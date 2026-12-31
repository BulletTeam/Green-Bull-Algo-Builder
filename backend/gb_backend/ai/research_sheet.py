"""Small deterministic spreadsheet with allowlisted arithmetic and Lab evidence.

No eval, macros, URLs, external links, imports or executable cells. Market
functions use only the caller's current authorized Lab selection.
"""
import ast
import re
from decimal import (Context,Decimal,DecimalException,DivisionByZero,InvalidOperation,
                     Overflow,ROUND_HALF_EVEN,localcontext)

ROWS=12
COLS=6
CELL=re.compile(r"[A-F](?:[1-9]|1[0-2])")
MAX_TEXT=96
# A sheet is a reproducible calculation receipt, not a continuation of the
# Decimal context left by a research, pricing, or scenario engine.
SHEET_CONTEXT=Context(prec=28,rounding=ROUND_HALF_EVEN,Emin=-999999,Emax=999999,
                      capitals=1,clamp=0,flags=[],traps=[InvalidOperation,DivisionByZero,Overflow])

def validate_cells(cells):
    if not isinstance(cells,dict) or len(cells)>ROWS*COLS:raise ValueError("invalid sheet")
    for key,value in cells.items():
        if not isinstance(key,str) or not CELL.fullmatch(key) or not isinstance(value,str) or len(value)>MAX_TEXT or any(ord(c)<32 for c in value):
            raise ValueError("invalid cell")
    return dict(cells)

class CellError(ValueError):pass

def evaluate_sheet(cells,results,settings=None,*,literal_lineage=None):
    # Include metadata validation, view ordering and display conversion in
    # the same private context; restore the caller's context after return.
    with localcontext(SHEET_CONTEXT):
        return prepare_sheet(cells,results,settings,literal_lineage=literal_lineage)["finish"]()


def prepare_sheet(cells,results,settings=None,*,literal_lineage=None,resolve_cross=None):
    """Internal lazy calculator; ordinary sheet callers never get cross-sheet scope."""
    from .research_sheet_settings import validate_settings,accepts,display,view_projection
    settings=validate_settings(settings)
    cells=validate_cells(cells);cache={};active=set();evidence={};dependencies={}
    # Internal-only verified mapping supplied by the server from an owned
    # immutable scan report. Never accepted through ordinary sheet API input.
    literal_lineage=literal_lineage or {}
    validation=settings.get("validation",{});named=settings.get("named_ranges",{})
    by={}
    for r in results:
        for key in (r["symbol"],r["exchange"]+":"+r["symbol"]):
            by.setdefault(key,[]).append(r)
    def bounded(v):
        if isinstance(v,Decimal):
            if not v.is_finite() or v.copy_abs()>Decimal("1e20"):raise CellError("NUM")
            # Fixed-point output must remain bounded even when tiny values
            # are repeatedly multiplied through dependent formula cells.
            if v.as_tuple().exponent < -128:
                if v.is_zero():return Decimal(0)
                raise CellError("NUM")
        return v
    def num(v):
        try:
            if isinstance(v,str) and not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?",v):raise CellError("VALUE")
            return bounded(v if isinstance(v,Decimal) else Decimal(str(v)))
        except DecimalException:raise CellError("VALUE") from None
    def read(key):
        if key in active:raise CellError("CYCLE")
        if key in cache:
            v=cache[key]
            if isinstance(v,CellError):raise v
            return v
        raw=cells.get(key,"")
        if not raw:
            if not accepts("",validation.get(key)):raise CellError("VALIDATION")
            return ""
        active.add(key)
        try:
            if raw.startswith("="):
                formula=raw[1:].strip()
                # Only rectangular ranges in the allowlisted aggregate functions.
                def expand(m):
                    a,b=m.group(2),m.group(3)
                    x1,x2=sorted((ord(a[0]),ord(b[0])));y1,y2=sorted((int(a[1:]),int(b[1:])))
                    return m.group(1)+"("+",".join(chr(x)+str(y) for y in range(y1,y2+1) for x in range(x1,x2+1))+")"
                # Named ranges are accepted only as the single argument to
                # allowlisted aggregates; arbitrary names/attribute access stay forbidden.
                def named_range(m):
                    pair=named.get(m.group(2))
                    if pair is None:raise CellError("NAME")
                    return f"{m.group(1)}({pair[0]}:{pair[1]})"
                formula=re.sub(r"\b(SUM|AVG|MIN|MAX|COUNT|STDEV|MEDIAN)\(\s*(R_[A-Z][A-Z0-9_]{0,19})\s*\)",named_range,formula)
                formula=re.sub(r"\b(SUM|AVG|MIN|MAX|COUNT|STDEV|MEDIAN)\(\s*([A-F](?:[1-9]|1[0-2]))\s*:\s*([A-F](?:[1-9]|1[0-2]))\s*\)",expand,formula)
                try:tree=ast.parse(formula,mode="eval")
                except (SyntaxError,ValueError):raise CellError("FORMULA") from None
                if sum(1 for _ in ast.walk(tree))>180:raise CellError("LIMIT")
                def visit(n):
                    if isinstance(n,ast.Constant) and type(n.value) in (int,float):
                        raw_num=ast.get_source_segment(formula,n)
                        return num(raw_num or n.value)
                    if isinstance(n,ast.Name) and CELL.fullmatch(n.id):
                        dependencies.setdefault(key,set()).add(n.id)
                        return read(n.id)
                    if isinstance(n,ast.UnaryOp) and type(n.op) in (ast.UAdd,ast.USub):
                        v=num(visit(n.operand));return v if isinstance(n.op,ast.UAdd) else -v
                    if isinstance(n,ast.BinOp) and type(n.op) in (ast.Add,ast.Sub,ast.Mult,ast.Div):
                        a,b=num(visit(n.left)),num(visit(n.right))
                        if isinstance(n.op,ast.Add):return bounded(a+b)
                        if isinstance(n.op,ast.Sub):return bounded(a-b)
                        if isinstance(n.op,ast.Mult):return bounded(a*b)
                        if not b:raise CellError("DIV0")
                        return bounded(a/b)
                    if isinstance(n,ast.Call) and not n.keywords:
                        if isinstance(n.func,ast.Name) and n.func.id in ("SUM","AVG","MIN","MAX","COUNT","STDEV","MEDIAN") and 1<=len(n.args)<=72:
                            values=[];fn=n.func.id
                            for argument in n.args:
                                value=visit(argument)
                                # Empty/text cells are not observations. Ignore
                                # them only as direct aggregate references;
                                # formula errors and missing market data still
                                # propagate rather than becoming zero.
                                if isinstance(argument,ast.Name) and CELL.fullmatch(argument.id) and not isinstance(value,Decimal):
                                    continue
                                values.append(num(value))
                            if fn=="COUNT":return Decimal(len(values))
                            if not values:raise CellError("UNAVAILABLE")
                            if fn=="MEDIAN":
                                ordered=sorted(values);mid=len(ordered)//2
                                return bounded(ordered[mid] if len(ordered)%2 else (ordered[mid-1]+ordered[mid])/2)
                            if fn=="STDEV":
                                if len(values)<2:raise CellError("VALUE")
                                avg=sum(values)/len(values)
                                return bounded((sum((v-avg)**2 for v in values)/(len(values)-1)).sqrt())
                            return bounded(sum(values) if fn=="SUM" else sum(values)/len(values) if fn=="AVG" else min(values) if fn=="MIN" else max(values))
                        if (isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name)
                            and n.func.value.id=="GB" and n.func.attr=="CELL"):
                            if resolve_cross is None:raise CellError("REF")
                            if (len(n.args)!=2 or any(not isinstance(a,ast.Constant) or not isinstance(a.value,str) for a in n.args)):
                                raise CellError("REF")
                            value,refs=resolve_cross(key,n.args[0].value,n.args[1].value)
                            if refs:
                                combined=evidence.get(key,[])+refs
                                # Canonical small evidence set; never amplify linked
                                # source provenance exponentially through references.
                                from .research_evidence import canonical
                                unique={canonical(x)[1]:x for x in combined}
                                if len(unique)>64:raise CellError("LIMIT")
                                evidence[key]=list(unique.values())
                            return value
                        if (isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name) and n.func.value.id=="GB"
                            and ((n.func.attr in ("PRICE","RSI","SMA20","VOLUME","IV") and len(n.args)==1) or (n.func.attr in ("CLOSEAT","VOLUMEAT") and len(n.args)==2))):
                            # IV permits one literal saved receipt ID; other market
                            # functions keep their existing cell-ref-only grammar.
                            symbol=n.args[0].value if n.func.attr=="IV" and isinstance(n.args[0],ast.Constant) and isinstance(n.args[0].value,str) else visit(n.args[0])
                            if not isinstance(symbol,str) or len(by.get(symbol,[]))!=1:raise CellError("UNAVAILABLE")
                            r=by[symbol][0];field=n.func.attr
                            if field=="IV":
                                # Explicit immutable model receipt ID, never an ordinary equity or latest quote.
                                if r.get("model_iv") is None or not r.get("model_iv_evidence"):raise CellError("UNAVAILABLE")
                                evidence.setdefault(key,[]).append(r["model_iv_evidence"])
                                return num(r["model_iv"])
                            bars=r.get("bars",[])
                            if not bars:raise CellError("UNAVAILABLE")
                            bar=bars[-1]
                            if field in ("CLOSEAT","VOLUMEAT"):
                                day=visit(n.args[1])
                                if not isinstance(day,str) or not r.get("report_id"):raise CellError("UNAVAILABLE")
                                bar=next((b for b in bars if b["day"]==day),None)
                                if bar is None:raise CellError("UNAVAILABLE")
                                v=bar.get("close" if field=="CLOSEAT" else "volume")
                            else:
                                v=bar.get("close" if field=="PRICE" else "volume") if field in ("PRICE","VOLUME") else r.get("metrics",{}).get("rsi14" if field=="RSI" else "sma20")
                            if v is None:raise CellError("UNAVAILABLE")
                            ref=dict(symbol=r["symbol"],exchange=r["exchange"],field=field,day=bar["day"],fetched_at=bar["fetched_at"],
                                     unit="index_0_100" if field=="RSI" else "reported_volume" if field in ("VOLUME","VOLUMEAT") else "INR")
                            if r.get("report_id"):ref.update(report_id=r["report_id"],evidence_sha256=r["evidence_sha256"])
                            evidence.setdefault(key,[]).append(ref)
                            return num(v)
                    raise CellError("FORMULA")
                value=bounded(visit(tree.body))
                if not isinstance(value,Decimal):raise CellError("VALUE")
            else:
                value=num(raw) if re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?",raw) else raw
            if not accepts(value,validation.get(key)):raise CellError("VALIDATION")
            if not raw.startswith("=") and key in literal_lineage:
                evidence.setdefault(key,[]).extend(literal_lineage[key])
            cache[key]=value;return value
        except CellError as e:cache[key]=e;raise
        except (DecimalException,OverflowError,RecursionError):cache[key]=CellError("NUM");raise cache[key] from None
        finally:active.remove(key)
    def inherited(key,seen):
        if key in seen:return []
        seen.add(key);found=list(evidence.get(key,[]))
        for dep in sorted(dependencies.get(key,set())):found.extend(inherited(dep,seen))
        return found
    def finish():
        out={};numeric={}
        with localcontext() as ctx:
            ctx.prec=28
            for key in dict.fromkeys([*cells,*validation]):
                try:
                    v=read(key)
                    out[key]=dict(value=format(v,"f") if isinstance(v,Decimal) else v,error=None)
                    if isinstance(v,Decimal):numeric[key]=v
                    formatted=display(v,settings.get("formats",{}).get(key))
                    if formatted is not None:out[key]["display"]=formatted
                except CellError as e:out[key]=dict(value=None,error=str(e))
        lineage={key:inherited(key,set()) for key in out}
        result=dict(cells=out,evidence=evidence,lineage={k:v for k,v in lineage.items() if v},
                    dependencies={k:sorted(v) for k,v in dependencies.items()},
                    live=False,execution_eligible=False,method="bounded_decimal_sheet_v3")
        if settings:
            result.update(sheet_settings=settings,view=view_projection(out,numeric,settings))
        return result
    return dict(read=read,lineage=lambda key:inherited(key,set()),finish=finish)
