"""Read-only Kotak option depth and margin evidence; never an order permit."""
import datetime as dt
import json
import re
from decimal import Decimal, localcontext
from urllib.parse import quote
from zoneinfo import ZoneInfo

from kotak_readonly import NeoError, base_url, request, secret
from gb_backend.execution.execution_safety import valid_contract_size,valid_contract_price

IST=ZoneInfo("Asia/Kolkata")
MAX_QUOTE_AGE=2
MAX_PREFLIGHT_AGE=5


def _number(value,*,signed=False):
    pattern=r"-?[0-9]{1,14}(?:\.[0-9]{1,12})?" if signed else r"[0-9]{1,14}(?:\.[0-9]{1,12})?"
    if not isinstance(value,str) or not re.fullmatch(pattern,value):
        raise NeoError("invalid_kotak_preflight_number")
    return Decimal(value)


def _aware(clock):
    now=clock()
    if not isinstance(now,dt.datetime) or now.utcoffset() is None:
        raise NeoError("invalid_kotak_preflight_clock")
    return now


def _scope(contract,terms,maximum_spread_bps,today):
    if not isinstance(contract,dict) or not isinstance(terms,dict):
        raise NeoError("invalid_kotak_preflight_scope")
    exchange=contract.get("exchange")
    token=contract.get("instrument_key")
    symbol=contract.get("trading_symbol")
    side=terms.get("side")
    qty=terms.get("quantity")
    lot=contract.get("lot_size")
    freeze=contract.get("freeze_quantity")
    reference=terms.get("reference")
    if (contract.get("provider")!="kotak" or contract.get("segment")!="FNO"
            or exchange not in ("NSE","BSE") or contract.get("master_day")!=today
            or not isinstance(contract.get("expiry"),str) or contract["expiry"]<today
            or terms.get("exchange")!=exchange or terms.get("segment")!="FNO"
            or terms.get("session_day")!=today or terms.get("product")!="MIS"
            or side not in ("buy","sell") or type(freeze) is not int
            or not valid_contract_size(qty,lot,freeze_quantity=freeze)
            or not isinstance(token,str) or not re.fullmatch(r"[0-9]{1,20}",token)
            or not isinstance(symbol,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9&._ -]{0,127}",symbol)
            or not isinstance(reference,str) or not re.fullmatch(r"GB[A-Z0-9]{8,36}",reference)):
        raise NeoError("invalid_kotak_preflight_scope")
    try:
        if dt.date.fromisoformat(contract["expiry"]).isoformat()!=contract["expiry"]:
            raise ValueError()
    except ValueError:
        raise NeoError("invalid_kotak_preflight_scope") from None
    price=_number(terms.get("limit_price"))
    cap=_number(maximum_spread_bps)
    if price<=0 or not 0<cap<=10000:raise NeoError("invalid_kotak_preflight_scope")
    return exchange.lower()+"_fo",token,symbol,side,qty,price,cap,reference


def _margin(raw):
    if (not isinstance(raw,dict) or raw.get("stat")!="Ok"
            or type(raw.get("stCode")) is not int or raw["stCode"]!=200
            or raw.get("error") or raw.get("Error")):
        raise NeoError("kotak_margin_unavailable")
    # HTTP/API success is not permission to trade: the RMS decision is separate.
    if raw.get("rmsVldtd")!="OK":
        raise NeoError("kotak_margin_not_approved")
    remaining=_number(raw.get("avlMrgn"),signed=True)
    required=_number(raw.get("reqdMrgn"))
    deficit=_number(raw.get("insufFund"))
    if remaining<0 or deficit!=0:
        raise NeoError("kotak_margin_not_approved")
    return required,remaining


def _levels(raw,*,descending):
    if not isinstance(raw,list) or not 1<=len(raw)<=5:
        raise NeoError("kotak_depth_unavailable")
    result=[]
    empty=False
    for row in raw:
        if not isinstance(row,dict):raise NeoError("kotak_depth_unavailable")
        price=_number(row.get("price"))
        qty=row.get("quantity")
        if not isinstance(qty,str) or not re.fullmatch(r"[0-9]{1,9}",qty):
            raise NeoError("kotak_depth_unavailable")
        qty=int(qty)
        if price==0 and qty==0:
            empty=True
            continue
        if (empty or price<=0 or qty<=0 or
                (result and (price>=result[-1][0] if descending else price<=result[-1][0]))):
            raise NeoError("kotak_depth_unavailable")
        result.append((price,qty))
    if not result:raise NeoError("kotak_depth_unavailable")
    return result


def _depth_book(raw,scope,now):
    segment,token,symbol,_,_,_,cap,_=scope
    if not isinstance(raw,list) or len(raw)!=1 or not isinstance(raw[0],dict):
        raise NeoError("kotak_quote_unavailable")
    row=raw[0]
    if (row.get("exchange")!=segment or row.get("exchange_token")!=token
            or row.get("display_symbol")!=symbol):
        raise NeoError("kotak_quote_scope_mismatch")
    timestamp=row.get("lstup_time")
    if not isinstance(timestamp,str) or not re.fullmatch(r"[0-9]{10}",timestamp):
        raise NeoError("kotak_quote_stale")
    broker_time=dt.datetime.fromtimestamp(int(timestamp),dt.timezone.utc)
    if not 0<=(now-broker_time).total_seconds()<=MAX_QUOTE_AGE:
        raise NeoError("kotak_quote_stale")
    book=row.get("depth")
    if not isinstance(book,dict):raise NeoError("kotak_depth_unavailable")
    bids=_levels(book.get("buy"),descending=True)
    asks=_levels(book.get("sell"),descending=False)
    bid,ask=bids[0][0],asks[0][0]
    with localcontext() as ctx:
        ctx.prec=64
        if bid>=ask:raise NeoError("kotak_depth_crossed")
        if 20000*(ask-bid)>cap*(ask+bid):raise NeoError("kotak_depth_spread_exceeded")
    return bids,asks,broker_time


def _depth(raw,scope,now):
    _,_,_,side,qty,limit,_,_=scope
    bids,asks,broker_time=_depth_book(raw,scope,now)
    bid,ask=bids[0][0],asks[0][0]
    visible=sum(n for price,n in (asks if side=="buy" else bids)
                if (price<=limit if side=="buy" else price>=limit))
    if visible<qty:raise NeoError("kotak_depth_insufficient_at_limit")
    return bid,ask,visible,broker_time


def _read_market_depth(session,host,consumer,segment,token):
    return request(session,"GET",host+"/script-details/1.0/quotes/neosymbol/"+
                   quote(segment+"|"+token,safe="")+"/all",{"Authorization":secret(consumer)},
                   allow_list=True)


def read_bounded_limit_candidate(session,base,consumer,*,contract,terms,maximum_spread_bps,clock):
    """Choose the first visible price covering the full size inside a trusted bound.

    The supplied limit is the highest permitted buy or lowest permitted sell.
    No price rounding, margin claim, order request or execution authorization.
    """
    started=_aware(clock)
    day=started.astimezone(IST).date().isoformat()
    scope=_scope(contract,terms,maximum_spread_bps,day)
    segment,token,_,side,quantity,bound,_,reference=scope
    if contract.get("exchange")!="NSE" or contract.get("tick_size_verified") is not True:
        raise NeoError("kotak_candidate_tick_unverified")
    tick=_number(contract.get("tick_size"))
    if not valid_contract_price(bound,tick):
        raise NeoError("kotak_limit_off_tick")
    snapshot=_read_market_depth(session,base_url(base),consumer,segment,token)
    now=_aware(clock)
    if not 0<=(now-started).total_seconds()<=MAX_PREFLIGHT_AGE or now.astimezone(IST).date().isoformat()!=day:
        raise NeoError("kotak_preflight_stale")
    bids,asks,broker_time=_depth_book(snapshot,scope,now)
    visible=0
    for price,size in (asks if side=="buy" else bids):
        if (side=="buy" and price>bound) or (side=="sell" and price<bound):
            break
        if not valid_contract_price(price,tick):
            raise NeoError("kotak_quote_off_tick")
        visible+=size
        if visible>=quantity:
            return dict(source="kotak_bounded_limit_candidate",reference=reference,
                instrument_key=token,side=side,quantity=quantity,price_bound=format(bound,"f"),
                limit_price=format(price,"f"),visible_at_limit=visible,
                broker_observed_at=broker_time.isoformat(),observed_at=now.isoformat(),
                execution_eligible=False,live_orders_enabled=False)
    raise NeoError("kotak_depth_insufficient_at_limit")


def read_verified_liquidation_mark(session,base,consumer,*,contract,net_quantity,maximum_spread_bps,clock):
    """Fresh, exact and fully quoted liquidation-side mark for one held option.

    Never substitute an LTP/last trade, stale top-of-book, or an incomplete
    quote for account-wide position evidence.
    """
    started=_aware(clock)
    day=started.astimezone(IST).date().isoformat()
    if (not isinstance(contract,dict) or contract.get("provider")!="kotak"
            or contract.get("exchange")!="NSE" or contract.get("segment")!="FNO"
            or contract.get("master_day")!=day or contract.get("tick_size_verified") is not True
            or type(net_quantity) is not int or net_quantity==0
            or not valid_contract_size(abs(net_quantity),contract.get("lot_size"))):
        raise NeoError("kotak_liquidation_scope_unverified")
    token,symbol=contract.get("instrument_key"),contract.get("trading_symbol")
    if (not isinstance(token,str) or not re.fullmatch(r"[0-9]{1,20}",token)
            or not isinstance(symbol,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9&._ -]{0,127}",symbol)):
        raise NeoError("kotak_liquidation_scope_unverified")
    tick=_number(contract.get("tick_size"));cap=_number(maximum_spread_bps)
    if tick<=0 or not 0<cap<=10000:raise NeoError("kotak_liquidation_scope_unverified")
    side="sell" if net_quantity>0 else "buy"
    scope=("nse_fo",token,symbol,side,abs(net_quantity),None,cap,None)
    quotes=_read_market_depth(session,base_url(base),consumer,scope[0],token)
    now=_aware(clock)
    if not 0<=(now-started).total_seconds()<=MAX_PREFLIGHT_AGE or now.astimezone(IST).date().isoformat()!=day:
        raise NeoError("kotak_liquidation_evidence_stale")
    bids,asks,broker_time=_depth_book(quotes,scope,now)
    bid,bid_size=bids[0]
    ask,ask_size=asks[0]
    if not valid_contract_price(bid,tick) or not valid_contract_price(ask,tick):
        raise NeoError("kotak_quote_off_tick")
    if (bid_size if net_quantity>0 else ask_size)<abs(net_quantity):
        raise NeoError("kotak_liquidation_depth_insufficient")
    return dict(bid=format(bid,"f"),ask=format(ask,"f"),broker_observed_at=broker_time.isoformat(),
                observed_at=now.isoformat(),execution_eligible=False)


def read_limit_preflight(session,base,consumer,trade_headers,*,account,contract,terms,
                         maximum_spread_bps,verify_account,clock):
    """Trusted host adapter. Its margin POST only estimates; no order endpoint.

    The selected account must be proven for these session headers independently.
    Evidence here never attests tick units, account-wide exposure, or eligibility.
    """
    start=_aware(clock)
    day=start.astimezone(IST).date().isoformat()
    scope=_scope(contract,terms,maximum_spread_bps,day)
    host=base_url(base)
    if (not isinstance(account,str) or not re.fullmatch(r"[A-Za-z0-9]{1,32}",account)
            or not isinstance(trade_headers,dict) or not callable(verify_account)):
        raise NeoError("kotak_preflight_account_unverified")
    headers={"Auth":secret(trade_headers.get("Auth")),"Sid":secret(trade_headers.get("Sid")),
             "neo-fin-key":"neotradeapi","Content-Type":"application/x-www-form-urlencoded",
             "Accept":"application/json"}
    try:
        verified=verify_account(session,host,dict(headers),account) is True
    except Exception:
        raise NeoError("kotak_preflight_account_unverified") from None
    if not verified:raise NeoError("kotak_preflight_account_unverified")
    segment,token,_,side,qty,price,_,reference=scope
    params=dict(exSeg=segment,prc=format(price,"f"),prcTp="L",prod="MIS",
                qty=str(qty),tok=token,trnsTp=side[0].upper())
    cash=request(session,"POST",host+"/quick/user/check-margin",headers,
                 data={"jData":json.dumps(params,separators=(",",":"))})
    required,available=_margin(cash)
    market=_read_market_depth(session,host,consumer,segment,token)
    now=_aware(clock)
    if not 0<=(now-start).total_seconds()<=MAX_PREFLIGHT_AGE or now.astimezone(IST).date().isoformat()!=day:
        raise NeoError("kotak_preflight_stale")
    bid,ask,visible,broker_time=_depth(market,scope,now)
    return dict(source="kotak_rest_limit_preflight",reference=reference,exchange_segment=segment,
                instrument_key=token,side=side,quantity=qty,limit_price=format(price,"f"),
                best_bid=format(bid,"f"),best_ask=format(ask,"f"),visible_at_limit=visible,
                margin_required=format(required,"f"),margin_available=format(available,"f"),
                broker_observed_at=broker_time.isoformat(),observed_at=now.isoformat(),
                tick_size_verified=False,account_risk_verified=False,execution_eligible=False,
                live_orders_enabled=False)
