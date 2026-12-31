"""Conservative finite operand coverage and JSON-safe spot-condition evidence."""
import math

OPS=frozenset(("above","below","rising","falling","cross_above","cross_below"))
SLOT_KEYS=("on","join","l","ls","op","r","rs","mul","num","group_open","group_close")


def slot_definition(slot):
    """Serialize exact groups and preserve decimal text in browser receipts."""
    groups={key:slot.get(key,0) for key in ("group_open","group_close")}
    if any(type(value) is not int or not 0<=value<=8 for value in groups.values()):
        raise ValueError("invalid condition group boundary")
    return dict(on=bool(slot["on"]),join=str(slot["join"]),l=str(slot["l"]),
                ls=str(slot["ls"]),op=str(slot["op"]),r=str(slot["r"]),rs=str(slot["rs"]),
                mul=str(slot["mul"]),num=str(slot["num"]),**groups,
                **{k:slot[k] for k in ("left_formula","right_formula") if k in slot})


def slot_supported(slot,available):
    if slot.get("left_formula") or slot.get("right_formula"):
        from .setup_scan import engine_module
        engine=engine_module()
        names=set(engine.slot_source_names(slot,"left"))
        if slot["op"] not in ("rising","falling"):
            names.update(engine.slot_source_names(slot,"right"))
        supported=names<=available
    else:
        # A saved editor row retains a RHS selection even when changed to a
        # unary operator. Canonical Builder slot_operands returns no RHS for
        # rising/falling: unavailable unused data must not change that rule.
        supported=slot["l"] in available and (slot["op"] in ("rising","falling")
                                              or slot["r"] in available|{"number"})
    return (supported
            and slot["op"] in OPS and slot["join"] in ("AND","OR")
            and math.isfinite(slot["num"]) and math.isfinite(slot["mul"])
            and 0<=slot["ls"]<=375 and 0<=slot["rs"]<=375)


def operands(engine,sources,slot,n):
    # Use exactly the Builder operand implementation for every slot, not just
    # formula rows. In particular unary operators produce no right operand.
    left,right=engine.slot_operands(sources,slot,n)
    return left,right if right is not None else engine.np.full(n,engine.np.nan)


def known_slots(engine,sources,slots,n):
    """Require actual operands; unknown is never equated to a failed rule."""
    np=engine.np
    known=np.ones(n,dtype=bool)
    values=[]
    for slot_index,slot in enumerate(slots):
        if not slot["on"]:continue
        left,right=operands(engine,sources,slot,n)
        op=slot["op"]
        valid=np.isfinite(left)
        if op in ("rising","falling"):
            valid &= np.isfinite(engine.shift_arr(left,1))
        else:
            valid &= np.isfinite(right)
            if op in ("cross_above","cross_below"):
                valid &= np.isfinite(engine.shift_arr(left,1))
                # Conservative: do not label a crossing when prior RHS is unavailable.
                valid &= np.isfinite(engine.shift_arr(right,1))
        known &= valid
        values.append((slot_index,slot,left,right,valid))
    return known,values


def sample_conditions(engine,sources,values,index,n):
    def fmt(v):return str(float(v)) if math.isfinite(v) else None
    result=[]
    for slot_index,slot,left,right,valid in values:
        result.append(dict(slot_index=slot_index,left=fmt(left[index]),right=fmt(right[index]),
                           state=("match" if bool(engine.eval_slot(sources,slot,n)[index]) else "no_match")
                                 if bool(valid[index]) else "unknown"))
    return result
