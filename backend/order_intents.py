"""Immutable intent serialization and comparison; never dispatch to a broker."""
from decimal import Decimal,localcontext

def same_intent(row,preview):
    return (str(row["account_id"])==preview["account_id"] and
            all(row[k]==preview[k] for k in ("symbol","exchange","side","quantity")) and
            Decimal(row["limit_price"])==Decimal(preview["limit_price"]))

def public_intent(row):
    with localcontext() as ctx:
        ctx.prec=32
        gross=Decimal(row["limit_price"])*row["quantity"]
    return {"request_id":str(row["request_id"]),"account_id":str(row["account_id"]),
            "symbol":row["symbol"],"exchange":row["exchange"],"side":row["side"],
            "quantity":row["quantity"],"limit_price":str(row["limit_price"]),
            "gross_value":format(gross,"f"),"safety_at_record":row["safety_at_record"],
            "created_at":row["created_at"].isoformat(),"state":"recorded_not_sent",
            "execution_eligible":False,"live_orders_enabled":False}
