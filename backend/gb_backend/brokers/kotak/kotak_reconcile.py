"""Conservative, read-only broker-book consistency diagnostics. Never authorize orders."""
from collections import Counter,defaultdict

TERMINAL={"complete","cancelled","rejected"}
CASH={"nse_cm","bse_cm"}

def _identity(value):
    return isinstance(value,str) and 1<=len(value)<=128 and value==value.strip() and not any(ord(ch)<32 for ch in value)

def _trade_scope(row):
    return (_identity(row.get("segment")) and _identity(row.get("product")) and row.get("side") in ("B","S"))

def inspect(report):
    books=report.get("reports",{}) if isinstance(report,dict) else {}
    if not isinstance(books,dict):books={}
    issues=Counter()
    def usable(k):
        item=books.get(k)
        if (not isinstance(item,dict) or item.get("ok") is not True or
                ("complete" in item and item["complete"] is not True) or
                ("truncated" in item and item["truncated"] is not False)):return False
        data=item.get("data")
        return isinstance(data,dict) if k=="limits" else isinstance(data,list) and all(isinstance(r,dict) for r in data)
    missing=[k for k in ("holdings","limits","orders","trades","positions") if not usable(k)]
    def rows(k):
        return books.get(k,{}).get("data",[]) if k not in missing else []
    orders={}
    ambiguous_orders=set()
    unknown_order_identity=False
    for r in rows("orders"):
        oid=r.get("order_id")
        if not _identity(oid) or not _identity(r.get("status")) or type(r.get("quantity")) is not int or r["quantity"]<0 or not _identity(r.get("symbol")):
            issues["invalid_order_identity"]+=1
            if _identity(oid):ambiguous_orders.add(oid)
            else:unknown_order_identity=True
            continue
        if oid in orders:
            ambiguous_orders.add(oid)
            issues["duplicate_order_identity"]+=1
        if not _trade_scope(r):
            issues["order_scope_missing"]+=1
            ambiguous_orders.add(oid)
        elif r["segment"] not in CASH:
            # These diagnostics compare cash day-position aggregates only.
            # Even matched derivative order/fill quantities are not proof
            # of derivative account-position reconciliation.
            issues["noncash_order_not_reconciled"]+=1
        orders[oid]=r
    trades=rows("trades")
    positions=rows("positions")
    order_totals=Counter()
    cash_totals=Counter()
    seen=set()
    uncertain_orders=set(ambiguous_orders)
    uncertain_cash=False
    unknown_trade_order=False
    for trade in trades:
        oid=trade.get("order_id")
        if not _identity(oid) or not _identity(trade.get("symbol")):
            issues["invalid_trade_identity"]+=1
            if _identity(oid):uncertain_orders.add(oid)
            else:unknown_trade_order=True
            uncertain_cash=True
            continue
        fill=trade.get("fill_id")
        segment=trade.get("segment")
        if not _identity(fill) or not _identity(segment):
            issues["fill_identity_missing"]+=1
            uncertain_orders.add(oid)
            uncertain_cash=True
            continue
        key=(segment,oid,fill)
        if key in seen:
            issues["duplicate_fill_identity"]+=1
            uncertain_orders.add(oid)
            uncertain_cash=True
            continue
        seen.add(key)
        qty=trade.get("filled_quantity")
        if type(qty) is not int or qty<=0:
            issues["invalid_fill_quantity"]+=1
            uncertain_orders.add(oid)
            uncertain_cash=True
            continue
        if not _trade_scope(trade):
            issues["cash_fill_scope_missing" if segment in CASH else "noncash_fill_scope_missing"]+=1
            uncertain_orders.add(oid);uncertain_cash=True
            continue
        if segment not in CASH:issues["noncash_fill_not_reconciled"]+=1
        order_totals[oid]+=qty
        if "orders" not in missing:
            order=orders.get(oid)
            if order is None:
                issues["unmatched_trade_order"]+=1
                if segment in CASH:uncertain_cash=True
            elif _trade_scope(order) and any(trade[k]!=order[k] for k in ("symbol","segment","product","side")):
                issues["order_trade_identity_mismatch"]+=1
                # Identity disagreement taints both per-order aggregation
                # and cash scope attribution, even when quantity matches.
                uncertain_orders.add(oid)
                if segment in CASH or order["segment"] in CASH:uncertain_cash=True
            if (oid in ambiguous_orders and (segment in CASH or order is None or
                    not _identity(order.get("segment")) or order.get("segment") in CASH)
                    or segment in CASH and unknown_order_identity):
                uncertain_cash=True
        if segment in CASH:
            cash_totals[segment,trade["symbol"],trade["product"],trade["side"]]+=qty
    unresolved=0
    order_totals_checked=0
    for oid,order in orders.items():
        state=order["status"].strip().lower()
        if state not in TERMINAL:unresolved+=1
        filled=order.get("filled_quantity")
        valid_filled=(type(filled) is int and 0<=filled<=order["quantity"] and
                      (state!="complete" or filled==order["quantity"]))
        if filled is None:
            issues["order_fill_quantity_missing"]+=1
        elif not valid_filled:
            issues["order_fill_quantity_invalid"]+=1
        if ("trades" not in missing and oid not in uncertain_orders and valid_filled
                and not unknown_trade_order and not unknown_order_identity):
            order_totals_checked+=1
            if order_totals[oid]!=filled:issues["order_trade_quantity_difference"]+=1
    cash_checked=0
    position_keys=set()
    cash_positions=[]
    # Preflight all scopes first: a duplicate later in the book must
    # not cause an order-dependent arbitrary earlier comparison.
    for pos in positions:
        key=tuple(pos.get(k) for k in ("segment","symbol","product"))
        if any(not _identity(x) for x in key):
            issues["invalid_position_scope"]+=1
            uncertain_cash=True
            continue
        if key in position_keys:
            issues["duplicate_position_scope"]+=1
            uncertain_cash=True
        position_keys.add(key)
        if pos["segment"] not in CASH:
            issues["noncash_position_not_reconciled"]+=1
            continue
        cash_positions.append((key,pos))
    for key,pos in cash_positions:
        if "trades" in missing or uncertain_cash:continue
        if any(pos.get(k) is None for k in ("day_buy_quantity","day_sell_quantity")):
            issues["cash_position_day_quantity_missing"]+=1
            continue
        if any(type(pos.get(k)) is not int or pos[k]<0 for k in ("day_buy_quantity","day_sell_quantity")):
            issues["cash_position_day_quantity_invalid"]+=1
            continue
        cash_checked+=1
        if (pos["day_buy_quantity"]!=cash_totals[(*key,"B")] or
                pos["day_sell_quantity"]!=cash_totals[(*key,"S")]):
            issues["cash_position_trade_difference"]+=1
    if "positions" not in missing and not uncertain_cash:
        for key in {k[:3] for k in cash_totals} - position_keys:
            issues["cash_trade_position_missing"]+=1
    if missing:state="incomplete"
    elif issues or unresolved:state="review_required"
    else:state="no_detected_difference"
    return {"state":state,"missing_reports":missing,"issue_counts":dict(sorted(issues.items())),
            "orders_checked":len(orders),"trade_rows":len(trades),"cash_positions_checked":cash_checked,
            "order_total_comparisons":order_totals_checked,
            "order_total_comparisons_abstained":len(orders)-order_totals_checked,
            "cash_comparison_scope":("unavailable_missing_books" if "trades" in missing or "positions" in missing
                else "unavailable_disputed_lineage" if uncertain_cash else "qualified_cash_day_positions_only"),
            "unresolved_orders":unresolved,"full_reconciliation":False,
            "live_orders_enabled":False,"execution_eligible":False,
            "blockers":["live_routing_disabled","account_identity_unverified","non_atomic_reports",
                        "local_order_ledger_not_reconciled","risk_and_execution_gates_not_verified"]}
