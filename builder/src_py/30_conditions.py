# =====================================================================
#  কন্ডিশন
# =====================================================================

def model_bar_evidence(B):
    """Complete model bars and adjacency; no missing candle is inserted.

    Overnight transitions retain the existing semantics. A known missing or
    partial same-session bar breaks the observed condition timeline.
    """
    coverage=getattr(B,"coverage_complete",None)
    if coverage is None or not B.n:return None,None
    complete=np.asarray(coverage,dtype=bool)
    if complete.shape!=(B.n,):raise ValueError("Condition bar evidence length mismatch")
    contiguous=(B.day[1:] != B.day[:-1]) | (B.anchor_t[1:] == B.anchor_end[:-1])
    adjacent=np.r_[True,contiguous & complete[1:] & complete[:-1]]
    if complete.all() and adjacent.all():return None,None
    return complete,adjacent


def formula_tree(text):
    """Bounded arithmetic only; never execute evaluated Python code."""
    import ast
    import re
    if (not isinstance(text,str) or not 1<=len(text)<=200 or
            not re.fullmatch(r"[A-Za-z0-9_+*/(). \t-]+",text)):
        raise ValueError("Invalid condition formula syntax")
    try:
        tree=ast.parse(text.strip(),mode="eval").body
    except (SyntaxError,RecursionError,ValueError):
        raise ValueError("Invalid condition formula syntax") from None
    names=set();nodes=0
    def check(node,depth):
        nonlocal nodes
        nodes+=1
        if depth>8 or nodes>32:raise ValueError("Condition formula exceeds complexity limit")
        if isinstance(node,ast.Name):
            if node.id not in SRC_IDS or node.id=="number":
                raise ValueError("Unknown condition formula source: "+node.id)
            names.add(node.id);return
        if isinstance(node,ast.Constant):
            v=node.value
            if type(v) not in (int,float) or abs(v)>10**12 or not math.isfinite(v):
                raise ValueError("Invalid condition formula number")
            return
        if isinstance(node,ast.UnaryOp) and type(node.op) in (ast.UAdd,ast.USub):
            check(node.operand,depth+1);return
        if isinstance(node,ast.BinOp) and type(node.op) in (ast.Add,ast.Sub,ast.Mult,ast.Div):
            check(node.left,depth+1);check(node.right,depth+1);return
        raise ValueError("Condition formula supports only sources, finite numbers and + - * /")
    check(tree,1)
    if not names:raise ValueError("Condition formula requires at least one source")
    return tree,names


def condition_formula(sl,side):
    value=sl.get(side+"_formula","")
    if not isinstance(value,str):raise ValueError("Invalid condition formula")
    value=value.strip()
    if value:formula_tree(value)
    return value


def slot_source_names(sl,side):
    formula=condition_formula(sl,side)
    if formula:return sorted(formula_tree(formula)[1])
    key=sl["l" if side=="left" else "r"]
    return [] if key=="number" else [key]


def condition_has_formula(sl):
    return bool(condition_formula(sl,"left") or
                (sl["op"] not in ("rising","falling") and condition_formula(sl,"right")))


def formula_values(tree,series,lag,n):
    import ast
    def run(node):
        if isinstance(node,ast.Name):return series(node.id,lag)
        if isinstance(node,ast.Constant):return np.full(n,float(node.value))
        if isinstance(node,ast.UnaryOp):
            v=run(node.operand)
            return v if isinstance(node.op,ast.UAdd) else -v
        left,right=run(node.left),run(node.right)
        if isinstance(node.op,ast.Add):return left+right
        if isinstance(node.op,ast.Sub):return left-right
        if isinstance(node.op,ast.Mult):return left*right
        if isinstance(node.op,ast.Div):return np.divide(left,right)
        raise ValueError("Invalid condition formula operation")
    with np.errstate(all="ignore"):
        value=run(tree)
    return np.where(np.isfinite(value),value,np.nan)


def slot_operands(S, sl, n, *, complete=None, adjacent=None):
    """Exact shared operands with the existing gap/lag evidence contract."""

    if complete is not None:
        complete=np.asarray(complete,dtype=bool)
        if complete.shape!=(n,):raise ValueError("Condition bar evidence length mismatch")
    if adjacent is not None:
        adjacent=np.asarray(adjacent,dtype=bool)
        if adjacent.shape!=(n,):raise ValueError("Condition bar adjacency length mismatch")
    def series(key, lag):
        if key not in S:
            raise ValueError("অজানা কন্ডিশন সোর্স: %s" % key)
        if type(lag) is not int or lag<0:
            raise ValueError("Condition shift must be a nonnegative integer")
        values=np.asarray(S[key],dtype=float)
        if values.shape!=(n,):
            raise ValueError("Condition series length mismatch")
        if complete is not None:
            values=np.where(complete,values,np.nan)
        shifted=shift_arr(values,lag)
        if adjacent is not None and 0<lag<n:
            broken=np.r_[0,np.cumsum(~adjacent)]
            # A lag of k bars requires every one of the k intervening edges,
            # not merely the kth previous row that happened to be available.
            valid_path=(broken[lag+1:]-broken[1:n-lag+1])==0
            shifted[lag:]=np.where(valid_path,shifted[lag:],np.nan)
        if complete is not None and lag:
            shifted[~complete]=np.nan
        return shifted
    l,r,op=sl["l"],sl["r"],sl["op"]
    lf=condition_formula(sl,"left")
    rf=condition_formula(sl,"right")
    lv=formula_values(formula_tree(lf)[0],series,sl.get("ls",0),n) if lf else series(l,sl.get("ls",0))
    if op in ("rising","falling"):
        return lv,None
    with np.errstate(invalid="ignore",over="ignore"):
        if rf:
            rv=formula_values(formula_tree(rf)[0],series,sl.get("rs",0),n)
        elif r=="number":
            rv=np.full(n,float(sl.get("num",0)),dtype=float)
        else:
            rv=series(r,sl.get("rs",0))*float(sl.get("mul",1))
    return lv,rv


def eval_slot_evidence(S, sl, n, *, complete=None, adjacent=None):
    """Observed truth and knownness; an unknown operand is not observed false."""
    lv,rv=slot_operands(S,sl,n,complete=complete,adjacent=adjacent)
    op=sl["op"]
    with np.errstate(invalid="ignore",over="ignore"):
        if op in ("rising","falling"):
            lp=shift_arr(lv,1)
            known=np.isfinite(lv)&np.isfinite(lp)
            if adjacent is not None:known &= adjacent
            return known&(lv>lp if op=="rising" else lv<lp),known
        known=np.isfinite(lv)&np.isfinite(rv)
        if op=="above":return known&(lv>rv),known
        if op=="below":return known&(lv<rv),known
        lp,rp=shift_arr(lv,1),shift_arr(rv,1)
        known &= np.isfinite(lp)&np.isfinite(rp)
        if adjacent is not None:known &= adjacent
        if op=="cross_above":return known&(lv>rv)&(lp<=rp),known
        if op=="cross_below":return known&(lv<rv)&(lp>=rp),known
    raise ValueError("অজানা অপারেটর: %s" % op)


def eval_slot(S, sl, n, *, complete=None, adjacent=None):
    """Compatible boolean interface: only observed true is a signal."""
    return eval_slot_evidence(S,sl,n,complete=complete,adjacent=adjacent)[0]


def validate_condition_groups(slots):
    """Explicit parentheses on existing ordered slots; legacy rows stay flat.

    group_open/group_close are counts before/after a row. Disabled rows
    may not carry parentheses, since disabling a rule must never silently
    move a group boundary. The first row in each group has no left operand.
    """
    depth=0
    for sl in slots:
        if not isinstance(sl,dict):
            raise ValueError("Invalid condition row")
        opening=sl.get("group_open",0);closing=sl.get("group_close",0)
        if type(opening) is not int or type(closing) is not int or not 0<=opening<=8 or not 0<=closing<=8:
            raise ValueError("Condition parentheses must be integers from 0 to 8")
        if sl.get("join","AND") not in ("AND","OR"):
            raise ValueError("Invalid condition join")
        if not sl.get("on",True):
            if opening or closing:raise ValueError("Disabled condition cannot carry parentheses")
            continue
        depth+=opening
        if depth>8:raise ValueError("Condition group depth exceeds eight")
        depth-=closing
        if depth<0:raise ValueError("Unmatched closing condition parenthesis")
    if depth:raise ValueError("Unclosed condition group")


def eval_cond_evidence(S, slots, n, *, complete=None, adjacent=None):
    """Kleene group logic: known false AND unknown is false, known true OR
    unknown is true, otherwise uncertainty remains explicit. Existing ordered
    groups retain their evaluated truth mask for ordinary non-fresh entries.
    """
    validate_condition_groups(slots)
    acc=None
    stack=[]
    def combine(left,right,join):
        if left is None:return right
        lt,lk=left;rt,rk=right
        if join=="OR":return lt|rt,(lk&rk)|lt|rt
        return lt&rt,(lk&rk)|(lk&~lt)|(rk&~rt)
    for sl in slots:
        if not sl.get("on",True):continue
        join=sl.get("join","AND")
        for _ in range(sl.get("group_open",0)):
            stack.append((acc,join));acc=None;join="AND"
        acc=combine(acc,eval_slot_evidence(S,sl,n,complete=complete,adjacent=adjacent),join)
        for _ in range(sl.get("group_close",0)):
            previous,join=stack.pop();acc=combine(previous,acc,join)
    return (None,None) if acc is None else acc


def eval_cond(S, slots, n, *, complete=None, adjacent=None):
    """Legacy truth-mask API; unknown remains false only as a non-signal."""
    return eval_cond_evidence(S,slots,n,complete=complete,adjacent=adjacent)[0]

