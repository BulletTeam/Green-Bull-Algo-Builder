"""Pure canonical Builder model order projection; no storage or broker I/O."""
import json
import re
from datetime import date
from decimal import Decimal,InvalidOperation
from uuid import uuid5

EPOCH=date(1970,1,1)
MAX_ORDERS=1000

def positive(value):
    if type(value) not in (int,float,str):raise ValueError("invalid model number")
    raw=str(value)
    if len(raw)>64:raise ValueError("invalid model number")
    try:n=Decimal(raw)
    except InvalidOperation:raise ValueError("invalid model number") from None
    if (not n.is_finite() or n<=0 or n>Decimal("100000000000000")
            or n.adjusted() < -12 or n.normalize().as_tuple().exponent < -12):
        raise ValueError("invalid model number")
    return n

def minute(day,clock):
    d=date.fromisoformat(day)
    if d.isoformat()!=day or not isinstance(clock,str) or not re.fullmatch(r"\d{2}:\d{2}",clock):
        raise ValueError("invalid model time")
    h,m=map(int,clock.split(":"))
    if h>23 or m>59:raise ValueError("invalid model time")
    return (d-EPOCH).days*1440+h*60+m

def quantity(v,lot):
    if type(v) is not int or not 0<v<=999999999 or v%lot:
        raise ValueError("invalid model lot quantity")
    return v

def model_legs(trades):
    """Expand the existing basket evaluator's actual leg evidence.
    Do not interpret basket credit, margin or MTM as an executable premium.
    Single-leg trades keep their existing IDs. Basket leg indices are stable
    in the evaluator's append-only leg sequence (including re-entry).
    """
    for t in trades:
        if not t.get("basket"):
            yield t
            continue
        legs=t["legs"]
        if not isinstance(legs,list) or not 2<=len(legs)<=128:
            raise ValueError("invalid basket leg evidence")
        if type(t["open"]) is not bool:raise ValueError("invalid basket state")
        if not t["open"] and any(lg["exit_is_mark"] for lg in legs):
            raise ValueError("basket open leg not reconciled")
        for index,lg in enumerate(legs):
            marked=lg["exit_is_mark"]
            if type(marked) is not bool:raise ValueError("invalid leg mark")
            # Partial basket exits use the same explicit exit evidence as
            # single legs. Existing all-or-nothing leg snapshots stay readable.
            if "exit_details" in lg:
                if not isinstance(lg["exit_details"],list) or not 1<=len(lg["exit_details"])<=128:
                    raise ValueError("invalid basket exit evidence")
                rem=lg["rem"]
                if type(rem) is not int or rem<0 or (rem>0)!=marked:
                    raise ValueError("invalid basket remaining lots")
                exit_details=lg["exit_details"]
            else:
                rem=lg["lots"] if marked else 0
                exit_details=[{"kind":"mark" if marked else "exit","minute":lg["exit_minute"],
                               "quantity":lg["qty"],"price":lg["exit"]}]
            yield {"date":t["date"],"case_index":t["case_index"],
                   "basket_entry_minute":t["entry_minute"],"basket_leg_index":index,
                   "side":f"{lg['act']} {lg['opt']} {lg['strike']}",
                   "option_type":lg["opt"],"option_strike":lg["strike"],"expiry":lg["expiry"],
                   "in":lg["in"],"entry_minute":lg["entry_minute"],"entry":lg["entry"],
                   "qty":lg["qty"],"lot_size":lg["lot_size"],"open":marked,
                   "rem":rem,"reason":lg["why"],"exit_details":exit_details}

def model_orders(run_id,snapshot,contracts,exchange):
    if exchange not in ("NSE","BSE") or not isinstance(contracts,list) or len(contracts)>10000:
        raise ValueError("invalid contract mapping")
    now=snapshot["now"];start=snapshot["execution_started_minute"]
    if type(now) is not int or type(start) is not int or not 0<start<=now or now//1440!=start//1440:
        raise ValueError("invalid model session")
    catalog={};symbols=set();tokens=set()
    for item in contracts:
        expiry=item["expiry"];exp=date.fromisoformat(expiry)
        typ=item["option_type"];strike=positive(item["strike"]);lot=item["lot_size"]
        symbol=item["groww_symbol"];token=item["exchange_token"]
        if (exp.isoformat()!=expiry or typ not in ("CE","PE") or type(lot) is not int or not 1<=lot<=10**7
                or not isinstance(symbol,str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",symbol)
                or not symbol.startswith(exchange+"-") or not isinstance(token,str)
                or not re.fullmatch(r"[0-9]{1,20}",token)):
            raise ValueError("invalid contract identity")
        key=(expiry,typ,strike)
        if key in catalog or symbol in symbols or token in tokens:
            raise ValueError("ambiguous contract")
        symbols.add(symbol);tokens.add(token)
        catalog[key]={"data_provider":"groww","exchange":exchange,"segment":"FNO",
                      "groww_symbol":symbol,"exchange_token":token,"expiry":expiry,
                      "option_type":typ,"strike":format(strike.normalize(),"f"),
                      "lot_size":lot,"tick_size":format(positive(item["tick_size"]).normalize(),"f")}
    trades=snapshot["closed"]+snapshot["today"]
    if len(trades)>MAX_ORDERS:raise ValueError("strategy order capacity exceeded")
    result={};trade_ids=set()
    for t in model_legs(trades):
        if len(result)>=MAX_ORDERS:raise ValueError("strategy order capacity exceeded")
        side=t["side"].split()[0];typ=t["option_type"]
        if side not in ("BUY","SELL") or t["side"].split()[1]!=typ:
            raise ValueError("unsupported model leg")
        contract=catalog.get((t["expiry"],typ,positive(t["option_strike"])))
        if contract is None:raise ValueError("exact option identity missing")
        if date.fromisoformat(contract["expiry"])<date.fromisoformat(t["date"]):
            raise ValueError("expired model contract")
        lot=contract["lot_size"];qty=quantity(t["qty"],lot)
        if t["lot_size"]!=lot or type(t["open"]) is not bool:
            raise ValueError("model lot mismatch")
        entry=t["entry_minute"]
        if (type(entry) is not int or entry!=minute(t["date"],t["in"])
                or not start<=entry<now or entry//1440!=now//1440):
            raise ValueError("historical or unobserved model entry")
        case=t["case_index"]
        if type(case) is not int or case<0:raise ValueError("invalid case identity")
        identity=[entry,case,side,contract["groww_symbol"],contract["expiry"]]
        if "basket_leg_index" in t:
            basket_start=t["basket_entry_minute"]
            if type(basket_start) is not int or not start<=basket_start<=entry:
                raise ValueError("invalid basket lineage")
            identity.extend(["basket",t["basket_entry_minute"],t["basket_leg_index"]])
        key=json.dumps(identity,separators=(",",":"))
        if key in trade_ids:raise ValueError("ambiguous model trade")
        trade_ids.add(key)
        def add(phase,index,when,n,price,action):
            if type(when) is not int or not entry<=when<now or when//1440!=now//1440:
                raise ValueError("unobserved model event")
            if len(result)>=MAX_ORDERS:raise ValueError("strategy order capacity exceeded")
            rid=uuid5(run_id,key+":"+str(index))
            result[rid]={"contract":contract,"side":action,"quantity":quantity(n,lot),
                        "price":format(positive(price).normalize(),"f"),
                        "event":{"source":"paper_model","trade_key":key,"phase":phase,
                                 "event_index":index,"minute":when,
                                 **({"basket_entry_minute":t["basket_entry_minute"],
                                     "basket_leg_index":t["basket_leg_index"]} if "basket_leg_index" in t else {})}}
        add("entry",0,entry,qty,t["entry"],side.lower())
        exited=0;index=0;previous=entry;marked=False
        for e in t["exit_details"]:
            if e.get("kind")=="mark":
                when=e.get("minute")
                if (marked or not t["open"] or type(e.get("quantity")) is not int
                        or e["quantity"]!=qty-exited or type(when) is not int or not previous<=when<now):
                    raise ValueError("invalid open model mark")
                marked=True
                continue
            if marked or e.get("kind")!="exit" or e["minute"]<previous:
                raise ValueError("invalid model exit sequence")
            index+=1;previous=e["minute"];n=quantity(e["quantity"],lot);exited+=n
            if exited>qty:raise ValueError("model over-exit")
            add("exit" if exited==qty else "partial",index,previous,n,e["price"],
                "sell" if side=="BUY" else "buy")
        if t["open"]!=(exited<qty) or marked!=t["open"]:
            raise ValueError("model position does not reconcile")
        if t["open"] and t["rem"]*lot!=qty-exited:
            raise ValueError("model remaining quantity mismatch")
        if not t["open"] and t.get("reason")=="Day End":
            raise ValueError("square-off candle not observed")
    if len(result)>MAX_ORDERS:raise ValueError("strategy order capacity exceeded")
    return result

