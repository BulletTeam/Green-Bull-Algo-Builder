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


STRESS_MODES=("alert_only","block_new_orders")
STRESS_FRESH_SECONDS=300


def stress_gate(policy,evidence):
    """Pure per-account stress decision, identical for Paper and Live (no mode input).

    evidence is the server-observed worst state ("warning"/"critical") in the last
    STRESS_FRESH_SECONDS, or None when nothing was observed or the feed is not
    verified. Only an explicitly authorized block_new_orders policy plus CRITICAL
    evidence blocks; everything else is alert-only. It never closes positions.
    """
    mode=(policy or {}).get("mode","alert_only")
    authorized=bool((policy or {}).get("authorized"))
    if mode not in STRESS_MODES:raise ValueError("invalid stress mode")
    state=evidence if evidence in ("warning","critical") else "unavailable" if evidence is None else "normal"
    out=dict(mode=mode,authorized=authorized,state=state,action="none",blockers=[],
             note="alert_only_default" if mode=="alert_only" else None)
    if state not in ("warning","critical"):return out
    out["action"]="alert_only"
    if mode=="block_new_orders":
        if not authorized:out["note"]="policy_not_authorized"
        elif state=="critical":
            out.update(action="block",blockers=["stress_protection_block"],note=None)
        else:out["note"]="warning_does_not_block"
    return out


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

    def _stress_decision(self,connection,owner,account_id):
        policy=q(connection,"""SELECT mode,authorized FROM gb_private.stress_policy
            WHERE owner_id=:o AND account_id=:a""",o=owner,a=account_id).mappings().first()
        # Evidence = notices written by the authorized observed-price StressObserver only.
        worst=q(connection,"""SELECT CASE WHEN bool_or(severity='critical') THEN 'critical' ELSE 'warning' END
            FROM gb_private.notifications WHERE owner_id=:o AND category='market'
            AND event_id LIKE 'stress:%' AND severity IN ('warning','critical')
            AND recorded_at>clock_timestamp()-make_interval(secs=>:s)""",o=owner,s=STRESS_FRESH_SECONDS).scalar()
        return stress_gate(dict(policy) if policy else None,worst)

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
            return self._preview_order(connection,owner,body)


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
