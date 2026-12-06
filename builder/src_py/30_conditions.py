# =====================================================================
#  কন্ডিশন
# =====================================================================

def eval_slot(S, sl, n):
    l, r = sl["l"], sl["r"]
    if l not in S:
        raise ValueError("অজানা বাম সোর্স: %s" % l)
    lv = shift_arr(S[l], sl.get("ls", 0))
    if r == "number":
        rv = np.full(n, float(sl.get("num", 0)))
    else:
        if r not in S:
            raise ValueError("অজানা ডান সোর্স: %s" % r)
        rv = shift_arr(S[r], sl.get("rs", 0)) * float(sl.get("mul", 1))
    op = sl["op"]
    with np.errstate(invalid="ignore"):
        if op == "above":
            return lv > rv
        if op == "below":
            return lv < rv
        lp = shift_arr(lv, 1)
        if op == "rising":
            return lv > lp
        if op == "falling":
            return lv < lp
        rp = shift_arr(rv, 1)
        rp = np.where(np.isnan(rp), rv, rp)     # লেভেল সবে তৈরি হলে (যেমন ORB) আগের মান = বর্তমান ধরা হয়
        if op == "cross_above":
            return (lv > rv) & (lp <= rp)
        if op == "cross_below":
            return (lv < rv) & (lp >= rp)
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

