"""Shared fail-closed configured order limits; no execution authority."""
from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext


def valid_contract_size(quantity, lot_size, *, freeze_quantity=None):
    """Exact lot and independently observed provider freeze limit."""
    return (type(quantity) is int and type(lot_size) is int
            and 1 <= lot_size <= quantity <= 999999999 and quantity % lot_size == 0
            and (freeze_quantity is None or type(freeze_quantity) is int
                 and quantity <= freeze_quantity <= 999999999))


def valid_contract_price(limit_price, tick_size):
    """Reject off-grid prices instead of rounding them into an order."""
    if (not isinstance(limit_price, Decimal) or not isinstance(tick_size, Decimal)
            or not limit_price.is_finite() or not tick_size.is_finite()
            or not 0 < limit_price <= Decimal("1e15") or not 0 < tick_size <= Decimal("1e15")):
        return False
    try:
        with localcontext() as ctx:
            ctx.prec=40
            ctx.traps[InvalidOperation]=True
            return limit_price % tick_size == 0
    except InvalidOperation:
        return False


def stress_entry_boundary(policy, evidence, *, owner, account, instrument, sector, market, now, increasing):
    """Provider-independent, never a mutation permit or a liquidation rule.

    Caller supplies server-observed, owner-scoped evidence, never the browser
    or an old alert. Missing feed evidence is separately labeled. Strict entry
    protection only applies when an operator explicitly authorizes the policy.
    """
    if (not isinstance(now,datetime) or now.utcoffset() is None
            or type(increasing) is not bool):
        raise ValueError("invalid stress evaluation context")
    p={} if policy is None else policy
    if not isinstance(p,dict) or p.get("mode","alert_only") not in ("alert_only","block_new_orders"):
        raise ValueError("invalid stress policy")
    mode=p.get("mode","alert_only")
    strict=mode=="block_new_orders" and p.get("authorized") is True and increasing
    state="unavailable"
    direction=None
    age=None
    if isinstance(evidence,dict) and evidence.get("verified") is True and evidence.get("owner")==owner and evidence.get("account")==account:
        scopes={"market":market,"sector":sector,"instrument":instrument,"account":account}
        expected=scopes.get(evidence.get("scope"))
        if isinstance(expected,str) and expected and evidence.get("scope_key")==expected:
            try:
                stamp=datetime.fromisoformat(evidence["observed_at"])
                freshness=(now-stamp).total_seconds() if stamp.utcoffset() is not None else -1
                present=evidence.get("state")
                move=evidence.get("direction")
                if (0<=freshness<=300 and (present=="normal" and move is None
                        or present in ("warning","critical") and move in ("up","down"))):
                    state,direction,age=present,move,freshness
            except (TypeError,ValueError,KeyError,OverflowError):
                pass
    blockers=[]
    if strict:
        if state=="critical":
            blockers.append("stress_protection_block")
        elif state=="unavailable":
            blockers.append("stress_evidence_unavailable")
    return dict(state=state,direction=direction,evidence_age_seconds=age,
                action="block_new_orders" if blockers else "alert_only" if state in ("warning","critical") else "none",
                blockers=blockers,execution_eligible=False,live_orders_enabled=False)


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
    if not isinstance(policy,dict):
        return ["risk_policy_invalid"]
    if policy.get("emergency_latched") is True:
        blockers.append("emergency_latched")
    elif policy.get("emergency_latched") is not False:
        blockers.append("risk_policy_invalid")
    try:
        units=_risk_units(quantity)
        notional=_risk_decimal(gross)
        # Zero notional is supported for the existing readiness probe.
        if units<=0 or notional<0:raise ValueError("invalid order")
    except (ValueError,TypeError):
        blockers.append("invalid_order_risk_input")
        return blockers
    if policy.get("max_quantity") is None or policy.get("max_gross") is None:
        blockers.append("risk_limits_unconfigured")
    else:
        try:
            max_units=_risk_units(policy["max_quantity"])
            max_gross=_risk_decimal(policy["max_gross"],positive=True)
            if max_units<=0:raise ValueError("invalid limit")
        except (ValueError,TypeError):
            blockers.append("risk_policy_invalid")
            return blockers
        if units>max_units:blockers.append("quantity_limit_exceeded")
        if notional>max_gross:blockers.append("gross_limit_exceeded")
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


# Conservative dedicated intraday account policy. No implied defaults, and no
# offset credit between option legs. Broker margin remains a separate check.
LIVE_RISK_FIELDS=("max_account_gross","max_daily_loss","daily_cost_reserve","max_spread_bps")


def live_policy(row):
    return {k:str(row[k]) if row and row.get(k) is not None else None for k in LIVE_RISK_FIELDS}


def _risk_decimal(value,*,positive=False):
    from decimal import InvalidOperation
    if isinstance(value,bool) or not isinstance(value,(str,int,float,Decimal)):
        raise ValueError("invalid account risk number")
    try:n=Decimal(str(value))
    except InvalidOperation:raise ValueError("invalid account risk number") from None
    if not n.is_finite() or abs(n)>Decimal("1e20") or positive and n<=0:
        raise ValueError("invalid account risk number")
    return n


def _risk_units(value):
    n=_risk_decimal(value)
    if n!=n.to_integral_value() or abs(n)>999999999:
        raise ValueError("invalid account risk quantity")
    return int(n)


def _risk_identity(value):
    if not isinstance(value,str) or not value.strip() or value!=value.strip() or len(value)>256:
        raise ValueError("invalid account evidence identity")
    return value


def account_risk_basis(observations,orders,positions):
    """Reconcile *all* FNO day orders and positions against actual fill evidence.
    No unknown/manual orders, carried contracts or incomplete reports allowed.
    Caller independently checks complete pagination, CASH and active segments.
    """
    if not isinstance(observations,list) or not isinstance(orders,list) or not isinstance(positions,list):
        raise ValueError("account evidence missing")
    if max(len(observations),len(orders),len(positions))>512:
        raise ValueError("account risk capacity")
    known={};net={};cash=Decimal(0);seen_fills=set()
    from decimal import localcontext
    with localcontext() as ctx:
        ctx.prec=60
        for row in observations:
            terms=row["terms"];obs=row["observation"]
            if (not isinstance(obs,dict) or obs.get("state") not in ("filled","cancelled","rejected")
                    or obs.get("order_binding")!=terms or terms["product"]!="MIS" or terms["segment"]!="FNO"
                    or terms["side"] not in ("buy","sell") or terms["exchange"] not in ("NSE","BSE")):
                raise ValueError("unreconciled account order")
            oid=_risk_identity(terms["order_id"])
            _risk_identity(terms["symbol"])
            if oid in known:raise ValueError("duplicate account order")
            n=_risk_units(obs["filled_quantity"]);qty=_risk_units(terms["quantity"])
            if (not 0<=n<=qty or qty<=0 or (obs["state"]=="filled" and n!=qty)
                    or (obs["state"]=="rejected" and n!=0)):
                raise ValueError("invalid confirmed quantity")
            total=Decimal(0);count=0
            if not isinstance(obs["fills"],list) or len(obs["fills"])>4096:
                raise ValueError("invalid confirmed fills")
            for fill in obs["fills"]:
                key=(terms["exchange"],_risk_identity(fill["exchange_trade_id"]))
                if key in seen_fills:raise ValueError("duplicate account fill")
                seen_fills.add(key)
                units=_risk_units(fill["quantity"])
                if units<=0:raise ValueError("invalid account fill")
                count+=units;total+=units*_risk_decimal(fill["price"],positive=True)
            if count!=n or total!=_risk_decimal(obs["filled_notional"]):
                raise ValueError("account fill totals mismatch")
            sign=1 if terms["side"]=="buy" else -1
            key=(terms["exchange"],terms["symbol"])
            net[key]=net.get(key,0)+sign*n
            cash-=sign*total
            known[oid]=(terms["symbol"],qty,n,obs["broker_status"])
        actual={}
        for row in orders:
            oid=_risk_identity(row["order_id"])
            _risk_identity(row["symbol"])
            if oid in actual or row["segment"]!="FNO":raise ValueError("duplicate or mismatched broker order")
            actual[oid]=(row["symbol"],_risk_units(row["quantity"]),_risk_units(row["filled_quantity"]),row["status"])
        if actual!=known:raise ValueError("account order book mismatch")
        position_net={}
        for row in positions:
            if (row.get("segment","FNO")!="FNO" or row.get("product")!="MIS"
                    or row.get("exchange") not in ("NSE","BSE")
                    or any(_risk_units(row[k])!=0 for k in ("net_carry_forward_quantity",
                        "carry_forward_credit_quantity","carry_forward_debit_quantity"))):
                raise ValueError("outside dedicated intraday position scope")
            key=(row["exchange"],_risk_identity(row["trading_symbol"]))
            if key in position_net:raise ValueError("duplicate account position")
            position_net[key]=_risk_units(row["quantity"])
        net={k:v for k,v in net.items() if v}
        if {k:v for k,v in position_net.items() if v}!=net:raise ValueError("account position mismatch")
        return net,cash


def evaluate_account_risk(policy,basis,marks,candidate,quote):
    """Actual fills + conservative liquidation marks; projected gross and
    current daily gross less explicit cost reserve. Not a worst-case loss model.
    """
    from decimal import localcontext
    with localcontext() as ctx:
        ctx.prec=60
        limits={k:_risk_decimal(policy[k],positive=True) for k in LIVE_RISK_FIELDS}
        if limits["daily_cost_reserve"]>=limits["max_daily_loss"] or limits["max_spread_bps"]>10000:
            raise ValueError("invalid live risk policy")
        net,cash=basis
        if set(marks)!=set(net):raise ValueError("account mark coverage mismatch")
        pnl=_risk_decimal(cash);gross=Decimal(0);prices={}
        for key,n in net.items():
            n=_risk_units(n)
            if not n or not isinstance(key,tuple) or len(key)!=2 or key[0] not in ("NSE","BSE"):
                raise ValueError("invalid account basis")
            _risk_identity(key[1])
            mark=marks[key]
            bid=_risk_decimal(mark["bid"],positive=True);ask=_risk_decimal(mark["ask"],positive=True)
            if bid>=ask:raise ValueError("invalid liquidation book")
            pnl+=n*(bid if n>0 else ask)
            prices[key]=ask
            gross+=abs(n)*ask
        contract=candidate["contract"];key=(contract["exchange"],_risk_identity(contract["trading_symbol"]))
        if key[0] not in ("NSE","BSE"):raise ValueError("invalid account risk exchange")
        if candidate["side"] not in ("buy","sell"):raise ValueError("invalid account risk side")
        units=_risk_units(candidate["quantity"])
        if units<=0:raise ValueError("invalid account risk quantity")
        bid=_risk_decimal(quote["bid"],positive=True);ask=_risk_decimal(quote["ask"],positive=True)
        price=_risk_decimal(quote["limit_price"],positive=True)
        if bid>=ask or price!=(ask if candidate["side"]=="buy" else bid):
            raise ValueError("execution quote mismatch")
        prior=net.get(key,0);after=prior+(units if candidate["side"]=="buy" else -units)
        reducing=bool(prior and abs(after)<abs(prior) and prior*after>=0)
        # For an existing contract use the higher of its observed ask and
        # current execution ask. No benefit from crossing into a new position.
        mark_price=max(prices.get(key,ask),ask)
        projected=gross-abs(prior)*prices.get(key,Decimal(0))+abs(after)*mark_price
        projected+=Decimal(0) # exact Decimal result, never float-rounded
        if prior:
            pnl+=prior*((bid if prior>0 else ask)-(
                _risk_decimal(marks[key]["bid"] if prior>0 else marks[key]["ask"],positive=True)))
        # Close existing exposure at its already-accounted liquidation mark.
        # Only newly opened exposure pays an additional immediate spread.
        opened=units-min(abs(prior),units) if prior and prior*(1 if candidate["side"]=="buy" else -1)<0 else units
        projected_pnl=pnl-opened*(ask-bid)
        loss_bound=max(Decimal(0),limits["daily_cost_reserve"]-min(projected_pnl,pnl-units*(ask-bid)))
        spread=(ask-bid)*10000/((ask+bid)/2)
        blockers=[]
        if not reducing:
            if projected>limits["max_account_gross"]:blockers.append("account_gross_limit_exceeded")
            if loss_bound>=limits["max_daily_loss"]:blockers.append("daily_loss_limit_reached")
        if spread>limits["max_spread_bps"]:blockers.append("spread_limit_exceeded")
        return dict(blockers=blockers,risk_reducing=reducing,account_gross=format(gross,"f"),
            projected_gross=format(projected,"f"),daily_gross_pnl=format(pnl,"f"),
            projected_gross_pnl=format(projected_pnl,"f"),new_exposure_quantity=opened,
            projected_loss_with_cost_reserve=format(loss_bound,"f"),spread_bps=format(spread,"f"))
