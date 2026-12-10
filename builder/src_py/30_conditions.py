# =====================================================================
#  কন্ডিশন
# =====================================================================

def eval_slot(S, sl, n):
    """Use only observed finite samples; a newly available line cannot cross
    retrospectively. This evaluator is shared by historical and runtime review.
    """
    def series(key, lag):
        if key not in S:
            raise ValueError("অজানা কন্ডিশন সোর্স: %s" % key)
        if type(lag) is not int or lag<0:
            raise ValueError("Condition shift must be a nonnegative integer")
        values=np.asarray(S[key],dtype=float)
        if values.shape!=(n,):
            raise ValueError("Condition series length mismatch")
        return shift_arr(values,lag)
    l,r,op=sl["l"],sl["r"],sl["op"]
    lv=series(l,sl.get("ls",0))
    with np.errstate(invalid="ignore",over="ignore"):
        if op in ("rising","falling"):
            lp=shift_arr(lv,1)
            return np.isfinite(lv)&np.isfinite(lp)&(lv>lp if op=="rising" else lv<lp)
        if r=="number":
            rv=np.full(n,float(sl.get("num",0)),dtype=float)
        else:
            rv=series(r,sl.get("rs",0))*float(sl.get("mul",1))
        finite=np.isfinite(lv)&np.isfinite(rv)
        if op=="above":return finite&(lv>rv)
        if op=="below":return finite&(lv<rv)
        lp,rp=shift_arr(lv,1),shift_arr(rv,1)
        known=finite&np.isfinite(lp)&np.isfinite(rp)
        if op=="cross_above":return known&(lv>rv)&(lp<=rp)
        if op=="cross_below":return known&(lv<rv)&(lp>=rp)
    raise ValueError("অজানা অপারেটর: %s" % op)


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


def eval_cond(S, slots, n):
    validate_condition_groups(slots)
    acc=None
    stack=[]
    def combine(left,right,join):
        if left is None:return right
        return left|right if join=="OR" else left&right
    for sl in slots:
        if not sl.get("on",True):
            continue
        join=sl.get("join","AND")
        for _ in range(sl.get("group_open",0)):
            stack.append((acc,join))
            acc=None
            join="AND"
        acc=combine(acc,eval_slot(S,sl,n),join)
        for _ in range(sl.get("group_close",0)):
            previous,join=stack.pop()
            acc=combine(previous,acc,join)
    return acc

