"""Paper-only check of the shared evaluator's modeled terminal event evidence."""
from .paper_receipt import validate_trade_case_identity
from gb_backend.execution.strategy_model_orders import minute,positive


def _price(value):
    if type(value) not in (int,float):
        raise ValueError("invalid model price")
    return positive(value)


def _leg(leg,day,now):
    marked=leg["exit_is_mark"]
    qty,lot,lots=leg["qty"],leg["lot_size"],leg["lots"]
    end,why=leg["exit_minute"],leg["why"]
    price=_price(leg["exit"])
    if (type(marked) is not bool or type(qty) is not int or type(lot) is not int
            or type(lots) is not int or min(qty,lot,lots)<=0 or qty!=lot*lots
            or type(end) is not int or end!=minute(day,leg["out"])
            or type(leg["entry_minute"]) is not int or not leg["entry_minute"]<=end<now
            or not isinstance(why,str) or not 1<=len(why)<=256):
        raise ValueError("invalid terminal model leg")
    # Legacy all-or-nothing legs do not have an explicit event list; the
    # terminal summary itself is the existing model_orders evidence.
    if "exit_details" not in leg:
        if "rem" in leg:
            raise ValueError("partial model trace unavailable")
        return marked
    events=leg["exit_details"]
    if not isinstance(events,list) or not 1<=len(events)<=128:
        raise ValueError("invalid terminal model events")
    total=0
    for event in events:
        q,n,t=event["quantity"],event["lots"],event["minute"]
        if (type(q) is not int or type(n) is not int or min(q,n)<=0 or q!=n*lot
                or type(t) is not int or t!=minute(day,event["time"])
                or not leg["entry_minute"]<=t<now):
            raise ValueError("invalid terminal model event")
        _price(event["price"])
        total+=q
    final=events[-1]
    if (total!=qty or final["kind"]!=("mark" if marked else "exit")
            or final["minute"]!=end or _price(final["price"])!=price or final["why"]!=why):
        raise ValueError("contradictory terminal model event")
    return marked


def validate_paper_model_trace(snapshot):
    """Preserve true pending reentry, not an invented active mark or fill."""
    now=snapshot.get("now")
    cases=snapshot["settings"].get("cases")
    try:
        for field in ("closed","today"):
            for trade in snapshot.get(field,[]):
                if type(now) is not int or now<=0:
                    raise ValueError("invalid model time")
                if not trade.get("basket"):
                    # Single-leg summary exit is weighted; only the mark
                    # premium itself must be a finite positive model price.
                    for event in trade["exit_details"]:
                        if event["kind"]=="mark":
                            _price(event["price"])
                    continue
                index,_=validate_trade_case_identity(trade,cases)
                if type(trade["open"]) is not bool:
                    raise ValueError("invalid basket state")
                legs=trade["legs"]
                if not isinstance(legs,list) or not 2<=len(legs)<=128:
                    raise ValueError("invalid basket legs")
                marks=[_leg(leg,trade["date"],now) for leg in legs]
                if any(marks) and not trade["open"]:
                    raise ValueError("closed basket contains an open mark")
                expected=("modeled_open_mark" if any(marks) else
                          "modeled_pending_reentry" if trade["open"] else "modeled_closed")
                if trade["credit_state"]!=expected:
                    raise ValueError("contradictory basket credit state")
                if expected=="modeled_pending_reentry":
                    reentry=cases[index]["basket"]["reentry"]
                    if type(reentry) is not int or reentry<=0 or not any(leg["why"]=="Leg SL" for leg in legs):
                        raise ValueError("pending basket reentry lacks pinned case support")
    except (KeyError,TypeError,ValueError,OverflowError,AttributeError,IndexError):
        raise ValueError("invalid paper model terminal trace") from None
