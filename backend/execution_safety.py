"""Shared fail-closed configured order limits; no execution authority."""
from decimal import Decimal

def describe(row):
    return {"max_quantity":row["max_quantity"] if row else None,
            "max_gross":str(row["max_gross"]) if row and row["max_gross"] is not None else None,
            "emergency_latched":bool(row and row["emergency_latched"]),
            "live_orders_enabled":False}

def policy_blockers(policy,quantity,gross):
    """Common paper/live-intent policy, independent of execution adapter.
    Callers must supply validated order quantities and exact Decimal gross.
    Live readiness and broker evidence are separate additional gates.
    """
    blockers=[]
    if policy["emergency_latched"]:blockers.append("emergency_latched")
    if policy["max_quantity"] is None or policy["max_gross"] is None:
        blockers.append("risk_limits_unconfigured")
    else:
        if quantity>policy["max_quantity"]:blockers.append("quantity_limit_exceeded")
        if gross>Decimal(policy["max_gross"]):blockers.append("gross_limit_exceeded")
    return blockers

def assess(policy,quantity,gross):
    blockers=policy_blockers(policy,quantity,gross)
    return {"configured_limits_pass":not blockers,
            "policy_blockers":blockers,
            "execution_eligible":False,
            "execution_blockers":["live_routing_disabled","account_identity_unverified",
                "reconciliation_not_certified","market_price_not_execution_verified",
                "live_liquidity_and_executable_depth_unverified","spread_and_slippage_not_verified",
                "funds_exposure_and_daily_loss_not_verified","idempotent_execution_ledger_missing"]}
