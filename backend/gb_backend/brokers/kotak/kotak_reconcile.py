"""Conservative, read-only broker-book consistency diagnostics. Never authorize orders."""
from collections import Counter,defaultdict

TERMINAL={"complete","cancelled","rejected"}
CASH={"nse_cm","bse_cm"}

def inspect(report):
    books=report["reports"]
    issues=Counter()
    missing=[k for k in ("holdings","limits","orders","trades","positions")
             if not books.get(k,{}).get("ok")]
    def rows(k):
        return books.get(k,{}).get("data",[]) if k not in missing else []
    orders={r["order_id"]:r for r in rows("orders")}
    trades=rows("trades")
    positions=rows("positions")
    order_totals=Counter()
    cash_totals=Counter()
    seen=set()
    uncertain_orders=set()
    uncertain_cash=False
    for trade in trades:
        oid=trade["order_id"]
        fill=trade.get("fill_id")
        segment=trade.get("segment")
        if not fill or not segment:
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
        qty=trade["filled_quantity"]
        if qty<=0:
            issues["invalid_fill_quantity"]+=1
            uncertain_orders.add(oid)
            uncertain_cash=True
            continue
        order_totals[oid]+=qty
        if "orders" not in missing:
            order=orders.get(oid)
            if order is None:
                issues["unmatched_trade_order"]+=1
            elif (trade["symbol"]!=order["symbol"] or any(
                trade.get(k) and order.get(k) and trade[k]!=order[k]
                for k in ("segment","product","side"))):
                issues["order_trade_identity_mismatch"]+=1
        if segment in CASH:
            if trade.get("side") not in ("B","S") or not trade.get("product"):
                uncertain_cash=True
                issues["cash_fill_scope_missing"]+=1
            else:
                cash_totals[segment,trade["symbol"],trade["product"],trade["side"]]+=qty
    unresolved=0
    for oid,order in orders.items():
        state=order["status"].strip().lower()
        if state not in TERMINAL:unresolved+=1
        filled=order.get("filled_quantity")
        if filled is None:
            issues["order_fill_quantity_missing"]+=1
        elif filled>order["quantity"] or (state=="complete" and filled!=order["quantity"]):
            issues["order_fill_quantity_invalid"]+=1
        if "trades" not in missing and oid not in uncertain_orders and filled is not None:
            if order_totals[oid]!=filled:issues["order_trade_quantity_difference"]+=1
    cash_checked=0
    position_keys=set()
    for pos in positions:
        key=(pos["segment"],pos["symbol"],pos["product"])
        if key in position_keys:
            issues["duplicate_position_scope"]+=1
            uncertain_cash=True
        position_keys.add(key)
        if pos["segment"] not in CASH:
            issues["noncash_position_not_reconciled"]+=1
            continue
        if "trades" in missing or uncertain_cash:continue
        if any(pos.get(k) is None for k in ("day_buy_quantity","day_sell_quantity")):
            issues["cash_position_day_quantity_missing"]+=1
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
            "unresolved_orders":unresolved,"full_reconciliation":False,
            "live_orders_enabled":False,"execution_eligible":False,
            "blockers":["live_routing_disabled","account_identity_unverified","non_atomic_reports",
                        "local_order_ledger_not_reconciled","risk_and_execution_gates_not_verified"]}
