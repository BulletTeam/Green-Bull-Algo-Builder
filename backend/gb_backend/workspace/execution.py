"""Owner-scoped execution workspace operations."""
from . import shared
from .shared import (
    Decimal,
    localcontext,
    Denied,
    describe,
    assess,
    same_intent,
    public_intent,
    json,
    q,
    uid,
    ticker,
    positive,
)


from ..reliability.stress import STRESS_MODES, stress_gate


_PROTECTION_FIELDS = ("stop_loss", "target1", "target2", "trail_distance", "break_even_trigger")


def _protection_preview(proposal, side, limit):
    """Validate a non-executable cash preview using the ticket's exact limit."""
    if not isinstance(proposal, dict) or set(proposal) != set(_PROTECTION_FIELDS):
        raise Denied("invalid_protection")
    def number(value):
        if value is None:
            return None
        try:
            return positive(value)
        except Denied:
            raise Denied("invalid_protection") from None
    parsed = {name: number(proposal[name]) for name in _PROTECTION_FIELDS}
    stop, first, second, trail, breakeven = (parsed[name] for name in _PROTECTION_FIELDS)
    # A buy's adverse side is lower; a sell reverses that relation.
    def favorable(price, entry):
        return price > entry if side == "buy" else price < entry
    if ((stop is not None and not favorable(limit, stop))
            or any(price is not None and not favorable(price, limit) for price in (first, second, breakeven))
            or (second is not None and (first is None or not favorable(second, first)))
            or (trail is not None and trail >= limit)):
        raise Denied("invalid_protection")
    def decimal_string(value):
        if value is None:
            return None
        fixed = format(value, "f")
        return fixed.rstrip("0").rstrip(".") if "." in fixed else fixed
    return {name: decimal_string(value) for name, value in parsed.items()}


class ExecutionMixin:
    def stress_policies(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"""SELECT a.account_id,p.mode,p.authorized FROM gb_private.broker_accounts a
              LEFT JOIN gb_private.stress_policy p ON p.owner_id=a.owner_id AND p.account_id=a.account_id
              WHERE a.owner_id=:u ORDER BY a.account_id LIMIT 100""",u=u).mappings().all()
            return {"items":[{"id":str(r["account_id"]),"mode":r["mode"] or "alert_only",
                              "authorized":bool(r["authorized"])} for r in rows],"default":"alert_only"}

    def save_stress_policy(self,token,b):
        mid=uid(b["id"])
        mode,authorized=b["mode"],b["authorized"]
        if mode not in STRESS_MODES or type(authorized) is not bool:raise Denied("invalid_stress_policy")
        if mode!="alert_only" and not authorized:raise Denied("authorization_required")
        with self.workspace(token) as (c,u):
            if q(c,"SELECT 1 FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:i",u=u,i=mid).scalar() is None:
                raise Denied("not_found")
            row=q(c,"""INSERT INTO gb_private.stress_policy(owner_id,account_id,mode,authorized)
              VALUES(:u,:i,:m,:a) ON CONFLICT(owner_id,account_id) DO UPDATE
              SET mode=excluded.mode,authorized=excluded.authorized,updated_at=clock_timestamp()
              RETURNING mode,authorized""",u=u,i=mid,m=mode,a=authorized).mappings().one()
            return {"id":str(mid),"mode":row["mode"],"authorized":row["authorized"]}

    def _stress_decision(self,connection,owner,account_id,*,evidence=None):
        policy=q(connection,"""SELECT mode,authorized FROM gb_private.stress_policy
            WHERE owner_id=:o AND account_id=:a""",o=owner,a=account_id).mappings().first()
        # Notifications are presentation-only. Manual tickets have no pinned
        # run, route, credential or instrument evidence and cannot clear protection.
        return stress_gate(dict(policy) if policy else None,evidence)

    def safety_policies(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"""SELECT a.account_id,s.max_quantity,s.max_gross,s.emergency_latched,
                s.max_account_gross,s.max_daily_loss,s.daily_cost_reserve,s.max_spread_bps
              FROM gb_private.broker_accounts a LEFT JOIN gb_private.execution_safety s
              ON s.owner_id=a.owner_id AND s.account_id=a.account_id
              WHERE a.owner_id=:u ORDER BY a.account_id LIMIT 100""",u=u).mappings().all()
            from gb_backend.execution.execution_safety import live_policy
            return {"items":[{"id":str(r["account_id"]),**describe(r),**live_policy(r)} for r in rows],"live_orders_enabled":False}


    def save_safety_policy(self,token,b):
        mid=uid(b["id"])
        qty=b["max_quantity"]
        if type(qty) is not int or not 1<=qty<=999999999:raise Denied("invalid_quantity_limit")
        gross=positive(b["max_gross"])
        from gb_backend.execution.execution_safety import LIVE_RISK_FIELDS,live_policy
        supplied=set(b)&set(LIVE_RISK_FIELDS)
        if supplied and supplied!=set(LIVE_RISK_FIELDS):raise Denied("incomplete_live_risk_policy")
        extra={k:positive(b[k]) for k in supplied}
        if extra and (extra["daily_cost_reserve"]>=extra["max_daily_loss"] or extra["max_spread_bps"]>10000
                or extra["max_spread_bps"]>=1000000):
            raise Denied("invalid_live_risk_policy")
        with self.workspace(token) as (c,u):
            if q(c,"SELECT 1 FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:i",u=u,i=mid).scalar() is None:
                raise Denied("not_found")
            row=q(c,"""INSERT INTO gb_private.execution_safety(owner_id,account_id,max_quantity,max_gross)
              VALUES(:u,:i,:n,:g) ON CONFLICT(owner_id,account_id) DO UPDATE
              SET max_quantity=excluded.max_quantity,max_gross=excluded.max_gross,updated_at=clock_timestamp()
              RETURNING max_quantity,max_gross,emergency_latched""",u=u,i=mid,n=qty,g=gross).mappings().one()
            if extra:
                row=q(c,"""UPDATE gb_private.execution_safety SET max_account_gross=:max_account_gross,
                    max_daily_loss=:max_daily_loss,daily_cost_reserve=:daily_cost_reserve,
                    max_spread_bps=:max_spread_bps,updated_at=clock_timestamp()
                    WHERE owner_id=:u AND account_id=:i RETURNING max_quantity,max_gross,emergency_latched,
                    max_account_gross,max_daily_loss,daily_cost_reserve,max_spread_bps""",u=u,i=mid,**extra).mappings().one()
                return {**describe(row),**live_policy(row)}
            return describe(row)


    def latch_emergency(self,token,b):
        mid=uid(b["id"])
        with self.workspace(token) as (c,u):
            if q(c,"SELECT 1 FROM gb_private.broker_accounts WHERE owner_id=:u AND account_id=:i",u=u,i=mid).scalar() is None:
                raise Denied("not_found")
            row=q(c,"""INSERT INTO gb_private.execution_safety(owner_id,account_id,emergency_latched)
              VALUES(:u,:i,true) ON CONFLICT(owner_id,account_id) DO UPDATE
              SET emergency_latched=true,updated_at=clock_timestamp()
              RETURNING max_quantity,max_gross,emergency_latched""",u=u,i=mid).mappings().one()
            return describe(row)


    def preview_order(self, token, body):
        with self.workspace(token) as (connection, owner):
            if body.get("asset_kind", "cash") != "cash":
                raise Denied("unsupported_asset_kind")
            preview = self._preview_order(connection,owner,body)
            if "protection" in body:
                preview["protection_preview"] = _protection_preview(
                    body["protection"], preview["side"], Decimal(preview["limit_price"]))
            return preview


    def _preview_order(self,connection,owner,body):
        account_id = uid(body["account_id"])
        provider = q(connection, """SELECT provider FROM gb_private.broker_accounts
            WHERE account_id=:account AND owner_id=:owner""",
            account=account_id, owner=owner).scalar()
        if provider is None:
            raise Denied("not_found")
        symbol, exchange = ticker(body["symbol"], body["exchange"])
        side = body["side"]
        quantity = body["quantity"]
        if side not in ("buy", "sell") or type(quantity) is not int or not 1 <= quantity <= 999999999:
            raise Denied("invalid_order")
        price = positive(body["limit_price"])
        with localcontext() as ctx:
            ctx.prec = 32
            gross = price * quantity
        policy=describe(q(connection,"""SELECT max_quantity,max_gross,emergency_latched FROM gb_private.execution_safety
            WHERE owner_id=:owner AND account_id=:account""",owner=owner,account=account_id).mappings().first())
        safety=assess(policy,quantity,gross)
        stress=self._stress_decision(connection,owner,account_id)
        if stress["blockers"]:
            safety=dict(safety,configured_limits_pass=False,
                        policy_blockers=[*safety["policy_blockers"],*stress["blockers"]])
        return {"safety":safety,"stress":stress,"mode": "preview", "account_id": str(account_id), "provider": provider,
                "symbol": symbol, "exchange": exchange, "side": side, "quantity": quantity,
                "limit_price": str(price), "gross_value": format(gross, "f"),
                "live_orders_enabled": False}


    def record_order_intent(self,token,body):
        request_id=uid(body["request_id"])
        with self.workspace(token) as (c,u):
            # Serialize journal appends per owner across server processes.
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:key,0))",key="intent:"+str(u))
            preview=self._preview_order(c,u,body)
            row=q(c,"SELECT * FROM gb_private.order_intents WHERE owner_id=:u AND request_id=:r",
                  u=u,r=request_id).mappings().first()
            if row:
                if not same_intent(row,preview):raise Denied("idempotency_conflict")
                return public_intent(row)
            if q(c,"SELECT count(*) FROM gb_private.order_intents WHERE owner_id=:u AND segment='CASH'",u=u).scalar_one()>=1000:
                raise Denied("intent_journal_limit")
            row=q(c,"""INSERT INTO gb_private.order_intents(owner_id,request_id,account_id,symbol,exchange,side,
                  quantity,limit_price,safety_at_record) VALUES(:u,:r,:a,:s,:e,:side,:n,:p,CAST(:safety AS jsonb))
                  RETURNING *""",u=u,r=request_id,a=uid(preview["account_id"]),s=preview["symbol"],
                  e=preview["exchange"],side=preview["side"],n=preview["quantity"],p=Decimal(preview["limit_price"]),
                  safety=json.dumps(preview["safety"])).mappings().one()
            return public_intent(row)


    def order_intents(self,token):
        with self.workspace(token) as (c,u):
            rows=q(c,"""SELECT * FROM gb_private.order_intents WHERE owner_id=:u AND segment='CASH'
                         ORDER BY created_at DESC,request_id LIMIT 101""",u=u).mappings().all()
            return {"items":[public_intent(row) for row in rows[:100]],"truncated":len(rows)>100,
                    "live_orders_enabled":False}
