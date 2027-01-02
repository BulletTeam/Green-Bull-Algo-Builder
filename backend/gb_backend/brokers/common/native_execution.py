"""Native broker order transports for the existing execution reducer.

Only exact, independently mapped broker instruments and saved account sessions
are accepted. A transport acknowledgement is never a fill. No network retry,
implicit routing, market order, slicing or AMO. Not a public order endpoint.
The active supervisor must supply a durable claim + risk authorization before
a mutation. Until that integration is certified these adapters are not enabled
by the active supervisor.
"""
import datetime as dt
import json
import re
from copy import deepcopy
from threading import Lock
from decimal import Decimal, localcontext
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from kotak_readonly import NeoError, request, secret, base_url, documented_empty
from gb_backend.execution import order_intents as _terms
from gb_backend.execution.order_intents import reduce_execution_transition


def _api_term(parser):
    def parse(value,**options):
        try:return parser(value,**options)
        except _terms.ExecutionTermsError as exc:raise NeoError(str(exc)) from None
    return parse


execution_binding=_api_term(_terms.execution_binding)
_order_id=_api_term(_terms.execution_order_id)
_exact_qty=_api_term(_terms.execution_quantity)
_exact_price=_api_term(_terms.execution_price)

IST=ZoneInfo("Asia/Kolkata")
DHAN="https://api.dhan.co/v2"
UPSTOX="https://api.upstox.com"
UPSTOX_ORDERS="https://api-hft.upstox.com"
PROVIDERS=frozenset(("dhan","upstox","kotak"))


def _account(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",value):
        raise NeoError("invalid_execution_account")
    return value


def _rows(value):
    if not isinstance(value,list) or len(value)>10000 or any(not isinstance(r,dict) for r in value):
        raise NeoError("invalid_execution_rows")
    return value


def _data(value,provider):
    if not isinstance(value,dict):raise NeoError("invalid_broker_response")
    if provider=="upstox" and value.get("status")=="success":return value.get("data")
    if provider=="kotak" and str(value.get("stat","")).lower()=="ok":return value.get("data")
    raise NeoError("broker_response_unavailable")


def _check(row,fields):
    if not isinstance(row,dict) or any(row.get(k)!=v for k,v in fields.items()):
        raise NeoError("native_order_identity_mismatch")


def _time(value,provider):
    try:
        if not isinstance(value,str) or len(value)>64:raise ValueError()
        if provider=="kotak":stamp=dt.datetime.strptime(value,"%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)
        else:
            stamp=dt.datetime.fromisoformat(value)
            if stamp.utcoffset() is None:stamp=stamp.replace(tzinfo=IST)
        return stamp.astimezone(dt.timezone.utc)
    except (TypeError,ValueError,OverflowError):raise NeoError("native_timestamp_invalid") from None


def _day(when,terms):
    if when.astimezone(IST).date().isoformat()!=terms["session_day"]:
        raise NeoError("native_session_mismatch")


def _limit_body(body,price):
    # Exact decimal JSON number; no float conversion of a tick-aligned price.
    return json.dumps(body,separators=(",",":"),allow_nan=False)[:-1]+',"price":'+price+'}'


def native_contract(provider,canonical,mapping):
    """Resolve the trusted execution catalog row against canonical contract.
    Mapping is produced by a provider-specific instrument master, never by a
    browser or by assuming Groww and another broker share instrument tokens.
    """
    keys=("exchange","segment","underlying_symbol","expiry","strike","option_type","lot_size","tick_size")
    if provider not in PROVIDERS or not isinstance(canonical,dict) or not isinstance(mapping,dict):
        raise NeoError("invalid_native_contract")
    if any(k not in canonical or k not in mapping for k in keys):
        raise NeoError("native_contract_mapping_missing")
    if any(canonical[k]!=mapping[k] for k in keys if k not in ("strike","tick_size")):
        raise NeoError("native_contract_mapping_mismatch")
    if any(_exact_price(canonical[k])!=_exact_price(mapping[k]) for k in ("strike","tick_size")):
        raise NeoError("native_contract_mapping_mismatch")
    if (mapping.get("provider")!=provider or canonical["segment"]!="FNO"
            or canonical["exchange"] not in ("NSE","BSE") or canonical["option_type"] not in ("CE","PE")
            or type(canonical["lot_size"]) is not int or canonical["lot_size"]<=0):
        raise NeoError("invalid_native_contract")
    key=mapping.get("instrument_key");symbol=mapping.get("trading_symbol")
    if not isinstance(key,str) or not isinstance(symbol,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9&._ -]{0,127}",symbol):
        raise NeoError("invalid_native_instrument")
    ex=canonical["exchange"]
    if provider=="upstox":
        if not re.fullmatch(ex+r"_FO\|[0-9]{1,20}",key):raise NeoError("invalid_native_instrument")
    elif not re.fullmatch(r"[0-9]{1,20}",key):raise NeoError("invalid_native_instrument")
    # Distinct broker trading symbols are allowed only when the independently
    # resolved canonical order symbol is present in the trusted catalog row.
    order_symbol=canonical.get("order_symbol",canonical.get("trading_symbol",symbol))
    if canonical.get("trading_symbol",order_symbol)!=order_symbol:
        raise NeoError("native_order_symbol_mismatch")
    if not isinstance(order_symbol,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9&._ -]{0,127}",order_symbol):
        raise NeoError("invalid_native_order_symbol")
    freeze=mapping.get("freeze_quantity")
    if type(freeze) is not int or freeze<canonical["lot_size"]:raise NeoError("native_freeze_quantity_unverified")
    return dict(provider=provider,instrument_key=key,trading_symbol=symbol,order_symbol=order_symbol,freeze_quantity=freeze,
        **{k:canonical[k] for k in keys})

 
class _RecoveryWirePermit:
    """Internal one-use result of the host's final, durable recovery certificate.

    No adapter option extends a session. Only the owner-scoped workspace
    callback creates this exact wire binding after its final DB/egress recheck.
    """
    def __init__(self,proof,account,action,terms,contract,order_id):
        if (not isinstance(proof,dict) or proof.get("authority")!="recovery"
                or proof.get("broker_whitelist_verified") is not True
                or proof.get("operator_approved") is not True or proof.get("claim_id") is None):
            raise NeoError("native_mutation_not_authorized")
        self._deadline=dt.datetime.fromisoformat(proof["permit_until"])
        self._scope=deepcopy((account,action,terms,contract,order_id))
        self._lock=Lock();self._used=False

    def consume(self,account,action,terms,contract,order_id,now):
        with self._lock:
            if self._used:return False
            self._used=True
            return (self._deadline.utcoffset() is not None
                    and now+dt.timedelta(seconds=5)<self._deadline
                    and self._scope==(account,action,terms,contract,order_id))


class NativeExecution:
    """One selected, independently verified account. No mutable global broker."""
    def __init__(self,provider,session,account,*,token=None,kotak_base=None,kotak_headers=None,
                 kotak_account_proof=None,clock=None,authorize=None):
        if provider not in PROVIDERS:raise NeoError("unsupported_execution_provider")
        self.provider=provider;self.session=session;self.account=_account(account)
        self.clock=clock or (lambda:dt.datetime.now(dt.timezone.utc));self.authorize=authorize
        self.kotak_account_proof=kotak_account_proof
        if provider=="dhan":
            self.headers={"access-token":secret(token),"Content-Type":"application/json","Accept":"application/json"}
        elif provider=="upstox":
            self.headers={"Authorization":"Bearer "+secret(token),"Content-Type":"application/json","Accept":"application/json"}
        else:
            self.base=base_url(kotak_base)
            if not isinstance(kotak_headers,dict):raise NeoError("invalid_kotak_session")
            self.headers={"Auth":secret(kotak_headers.get("Auth")),"Sid":secret(kotak_headers.get("Sid")),
                "neo-fin-key":"neotradeapi","Content-Type":"application/x-www-form-urlencoded","Accept":"application/json"}

    def verify(self):
        if self.provider=="dhan":
            profile=request(self.session,"GET",DHAN+"/profile",self.headers)
            _check(profile,{"dhanClientId":self.account})
        elif self.provider=="upstox":
            profile=_data(request(self.session,"GET",UPSTOX+"/v2/user/profile",self.headers),"upstox")
            _check(profile,{"user_id":self.account,"is_active":True,"broker":"UPSTOX"})
        else:
            # Login success alone is not independent UCC verification.
            if not callable(self.kotak_account_proof) or self.kotak_account_proof(
                    self.session,self.base,dict(self.headers),self.account) is not True:
                raise NeoError("kotak_account_identity_unverified")
        return True

    def _terms(self,original,contract):
        if not isinstance(original,dict) or set(original)!={"reference","symbol","exchange","segment","product",
                "side","quantity","limit_price","session_day"}:raise NeoError("invalid_native_terms")
        terms=execution_binding(dict(original,order_id="UNRESOLVED"))
        terms.pop("order_id")
        if not isinstance(contract,dict) or terms["symbol"] != contract.get("order_symbol",contract.get("trading_symbol")):
            raise NeoError("native_order_symbol_mismatch")
        if (contract.get("provider")!=self.provider or terms["exchange"]!=contract["exchange"]
                or terms["segment"]!="FNO" or terms["product"]!="MIS"
                or terms["quantity"]%contract["lot_size"] or terms["quantity"]>contract["freeze_quantity"]
                or _exact_price(terms["limit_price"])%_exact_price(contract["tick_size"])):
            raise NeoError("native_contract_terms_mismatch")
        if dt.date.fromisoformat(contract["expiry"])<dt.date.fromisoformat(terms["session_day"]):
            raise NeoError("expired_native_contract")
        now=self.clock()
        if not isinstance(now,dt.datetime) or now.utcoffset() is None:raise NeoError("invalid_native_clock")
        _day(now,terms)
        return terms

    def _permit(self,action,terms,contract,order_id=None):
        now=self.clock();_day(now,terms)
        local=now.astimezone(IST)
        minute=local.hour*60+local.minute
        regular=555<=minute<930
        # A post-15:30 exception is possible only for reviewed, nonexpiring
        # NSE Kotak recovery; the callback must issue a fresh one-use permit,
        # not a Boolean. Its deadline is the independently pinned earlier cutoff.
        extension=(self.provider=="kotak" and terms["exchange"]=="NSE" and
            930<=minute<945 and dt.date.fromisoformat(contract["expiry"])>
            dt.date.fromisoformat(terms["session_day"]))
        if local.weekday()>=5 or not (regular or extension):
            raise NeoError("outside_regular_session")
        if not callable(self.authorize):raise NeoError("native_mutation_not_authorized")
        permit=self.authorize(self.provider,self.account,action,dict(terms),dict(contract),order_id,now)
        if type(permit) is _RecoveryWirePermit and self.provider=="kotak":
            current=self.clock();_day(current,terms)
            last=current.astimezone(IST)
            last_minute=last.hour*60+last.minute
            expiring=dt.date.fromisoformat(contract["expiry"])<=dt.date.fromisoformat(terms["session_day"])
            if (last.weekday()>=5 or not 555<=last_minute<945 or
                    (last_minute>=930 and (terms["exchange"]!="NSE" or expiring))
                    or not permit.consume(self.account,action,terms,contract,order_id,current)):
                raise NeoError("native_mutation_not_authorized")
        elif not regular or permit is not True:
            raise NeoError("native_mutation_not_authorized")

    def _ack(self,terms,order_id,status):
        if not isinstance(status,str) or not re.fullmatch(r"[A-Z_]{1,40}",status):
            raise NeoError("invalid_native_acknowledgement")
        return dict(reference=terms["reference"],order_id=_order_id(order_id),broker_status=status,
            state="awaiting_reconciliation",confirmed_fill=False,execution_eligible=False)

    def submit(self,original,contract):
        terms=self._terms(original,contract);self.verify()
        self._permit("submit",terms,contract)
        ex=terms["exchange"];side=terms["side"].upper();qty=terms["quantity"];price=terms["limit_price"]
        if self.provider=="dhan":
            body=dict(dhanClientId=self.account,correlationId=terms["reference"],transactionType=side,
                exchangeSegment=ex+"_FNO",productType="INTRADAY",orderType="LIMIT",validity="DAY",
                securityId=contract["instrument_key"],quantity=qty,disclosedQuantity=0,triggerPrice=0,
                afterMarketOrder=False)
            raw=request(self.session,"POST",DHAN+"/orders",self.headers,data=_limit_body(body,price))
            return self._ack(terms,raw.get("orderId"),raw.get("orderStatus"))
        if self.provider=="upstox":
            body=dict(quantity=qty,product="I",validity="DAY",tag=terms["reference"],
                instrument_token=contract["instrument_key"],order_type="LIMIT",transaction_type=side,
                disclosed_quantity=0,trigger_price=0,is_amo=False,slice=False,market_protection=0)
            raw=_data(request(self.session,"POST",UPSTOX_ORDERS+"/v3/order/place",self.headers,
                data=_limit_body(body,price)),"upstox")
            ids=raw.get("order_ids") if isinstance(raw,dict) else None
            if not isinstance(ids,list) or len(ids)!=1:raise NeoError("native_order_id_ambiguous")
            return self._ack(terms,ids[0],"ACKNOWLEDGED")
        body=dict(am="NO",dq="0",es=ex.lower()+"_fo",mp="0",pc="MIS",pr=price,pt="L",
            qt=str(qty),rt="DAY",tp="0",ts=contract["trading_symbol"],tt=side[0],
            ig=terms["reference"],os="NEOTRADEAPI")
        raw=request(self.session,"POST",self.base+"/quick/order/rule/ms/place",self.headers,
            data={"jData":json.dumps(body,separators=(",",":"))})
        if str(raw.get("stat","")).lower()!="ok":raise NeoError("native_acknowledgement_unavailable")
        return self._ack(terms,raw.get("nOrdNo"),"ACKNOWLEDGED")

    def _order(self,terms,contract,order_id=None):
        p=self.provider;ref=terms["reference"];ex=terms["exchange"];side=terms["side"].upper()
        if p=="dhan":
            row=request(self.session,"GET",DHAN+"/orders/external/"+ref,self.headers)
            _check(row,dict(dhanClientId=self.account,correlationId=ref,exchangeSegment=ex+"_FNO",
                productType="INTRADAY",orderType="LIMIT",validity="DAY",transactionType=side,
                securityId=contract["instrument_key"]))
            oid=row.get("orderId");state=row.get("orderStatus");qty=row.get("quantity");filled=row.get("filledQty")
            price=row.get("price");when=row.get("createTime")
        elif p=="upstox":
            rows=_rows(_data(request(self.session,"GET",UPSTOX+"/v2/order/book",self.headers),"upstox"))
            matches=[r for r in rows if r.get("tag")==ref]
            if len(matches)!=1:raise NeoError("native_order_reference_unresolved")
            row=matches[0]
            _check(row,dict(tag=ref,exchange=ex,product="I",order_type="LIMIT",validity="DAY",
                transaction_type=side,instrument_token=contract["instrument_key"],is_amo=False))
            oid=row.get("order_id");state=row.get("status");qty=row.get("quantity");filled=row.get("filled_quantity")
            price=row.get("price");when=row.get("order_timestamp")
        else:
            rows=_rows(_data(request(self.session,"GET",self.base+"/quick/user/orders",self.headers),"kotak"))
            matches=[r for r in rows if r.get("GuiOrdId")==ref]
            if len(matches)!=1:raise NeoError("native_order_reference_unresolved")
            row=matches[0]
            _check(row,dict(GuiOrdId=ref,exSeg=ex.lower()+"_fo",prod="MIS",prcTp="L",vldt="DAY",
                trnsTp=side[0],tok=contract["instrument_key"],trdSym=contract["trading_symbol"]))
            oid=row.get("nOrdNo");state=row.get("ordSt");qty=row.get("qty");filled=row.get("fldQty")
            price=row.get("prc");when=row.get("ordDtTm")
        oid=_order_id(oid)
        if order_id is not None and oid!=order_id:raise NeoError("native_order_id_mismatch")
        if _exact_qty(qty,positive=True)!=terms["quantity"] or _exact_price(price)!=Decimal(terms["limit_price"]):
            raise NeoError("native_order_terms_mismatch")
        stamp=_time(when,p)
        _day(stamp,terms)
        if not isinstance(state,str) or not re.fullmatch(r"[A-Za-z_ ]{1,64}",state):
            raise NeoError("native_order_status_invalid")
        return oid,state.upper().replace(" ","_"),_exact_qty(filled),stamp

    def _fills(self,terms,contract,oid):
        p=self.provider;ex=terms["exchange"];side=terms["side"].upper()
        if p=="dhan":
            rows=_rows(request(self.session,"GET",DHAN+"/trades/"+oid,self.headers,allow_list=True))
        elif p=="upstox":
            rows=_rows(_data(request(self.session,"GET",UPSTOX+"/v2/order/trades",self.headers,
                params={"order_id":oid}),"upstox"))
        else:
            report=request(self.session,"GET",self.base+"/quick/user/trades",self.headers)
            # An empty trade book is not proof that an order was never sent.
            # recover() separately requires a stable matching order and an
            # observed filled quantity consistent with this empty result.
            if isinstance(report,dict) and documented_empty(report,"trades"):
                return []
            rows=_rows(_data(report,"kotak"))
            rows=[r for r in rows if r.get("nOrdNo")==oid]
        result=[];seen=set();exchange_orders=set()
        if len(rows)>400:raise NeoError("native_fill_capacity")
        for row in rows:
            if p=="dhan":
                _check(row,dict(dhanClientId=self.account,orderId=oid,exchangeSegment=ex+"_FNO",
                    productType="INTRADAY",orderType="LIMIT",transactionType=side,securityId=contract["instrument_key"]))
                fid,xid,qty,price,when=(row.get(k) for k in ("exchangeTradeId","exchangeOrderId","tradedQuantity","tradedPrice","exchangeTime"))
            elif p=="upstox":
                _check(row,dict(order_id=oid,exchange=ex,product="I",transaction_type=side,
                    instrument_token=contract["instrument_key"]))
                fid,xid,qty,price,when=(row.get(k) for k in ("trade_id","exchange_order_id","quantity","average_price","exchange_timestamp"))
            else:
                _check(row,dict(nOrdNo=oid,exSeg=ex.lower()+"_fo",prod="MIS",prcTp="L",trnsTp=side[0],
                    trdSym=contract["trading_symbol"],GuiOrdId=terms["reference"],rptTp="fill"))
                fid,xid,qty,price=(row.get(k) for k in ("flId","exOrdId","fldQty","avgPrc"))
                when=str(row.get("flDt"))+" "+str(row.get("flTm"))
            fid=_order_id(fid);xid=_order_id(xid)
            if fid in seen:raise NeoError("duplicate_native_fill")
            exchange_orders.add(xid)
            if len(exchange_orders)>1:raise NeoError("native_exchange_order_mismatch")
            seen.add(fid);stamp=_time(when,p);_day(stamp,terms)
            result.append(dict(fill_id=fid,exchange_trade_id=fid,exchange_order_id=xid,
                quantity=_exact_qty(qty,positive=True),price=format(_exact_price(price).normalize(),"f"),
                timestamp=stamp.isoformat()))
        return sorted(result,key=lambda f:(f["timestamp"],f["fill_id"]))

    def recover(self,original,contract,order_id=None):
        """Reference lookup and exact actual-fill reconciliation, no mutation."""
        terms=self._terms(original,contract);start=self.clock();self.verify()
        before=self._order(terms,contract,order_id);oid,status,filled,order_stamp=before
        fills=self._fills(terms,contract,oid)
        if self._order(terms,contract,oid)!=before:raise NeoError("native_order_changed")
        self.verify();now=self.clock();_day(now,terms)
        if order_stamp>now:raise NeoError("native_order_from_future")
        if not 0<=(now-start).total_seconds()<=60:raise NeoError("native_observation_stale")
        record=dict(intent=SimpleNamespace(quantity=terms["quantity"],side=terms["side"],
            limit_price=terms["limit_price"]),state="accepted",version=0,filled_quantity=0,filled_notional=Decimal(0))
        for fill in fills:
            fill_stamp=dt.datetime.fromisoformat(fill["timestamp"])
            if fill_stamp<order_stamp:raise NeoError("native_fill_before_order")
            if fill_stamp>now:raise NeoError("native_fill_from_future")
            record=reduce_execution_transition(record,SimpleNamespace(kind="fill",quantity=fill["quantity"],price=fill["price"]))
        n=record["filled_quantity"]
        if n!=filled:raise NeoError("native_fill_quantity_mismatch")
        p=self.provider
        terminal={"dhan":{"TRADED":"filled","CANCELLED":"cancelled","REJECTED":"rejected","EXPIRED":"cancelled"},
            "upstox":{"COMPLETE":"filled","CANCELLED":"cancelled","REJECTED":"rejected"},
            "kotak":{"COMPLETE":"filled","CANCELLED":"cancelled","REJECTED":"rejected"}}[p]
        state=terminal.get(status,"unknown")
        if state=="filled" and n!=terms["quantity"]:raise NeoError("native_terminal_quantity_mismatch")
        if state in ("cancelled","rejected"):
            record=reduce_execution_transition(record,SimpleNamespace(kind="cancel" if state=="cancelled" else "reject"))
            state=record["state"]
        elif state=="unknown" and status in ("OPEN","PENDING","PART_TRADED"):
            state=record["state"]
        return dict(source=p+"_order_trade_observation",account_ucc_matched=True,order_id=oid,
            reference=terms["reference"],order_binding=dict(terms,order_id=oid),broker_status=status,state=state,
            quantity=terms["quantity"],filled_quantity=n,remaining_quantity=terms["quantity"]-n,
            filled_notional=format(record["filled_notional"],"f"),fills=fills,observed_at=now.isoformat(),
            atomic_snapshot=False,execution_eligible=False,live_orders_enabled=False)

    def cancel(self,original,contract,order_id):
        terms=self._terms(original,contract);oid=_order_id(order_id)
        observed=self.recover(original,contract,oid)
        if observed["state"] not in ("accepted","partially_filled") or observed["remaining_quantity"]<=0:
            raise NeoError("native_order_not_open")
        self._permit("cancel",terms,contract,oid)
        if self.provider=="dhan":
            raw=request(self.session,"DELETE",DHAN+"/orders/"+oid,self.headers)
            if raw.get("orderId")!=oid:raise NeoError("native_cancel_id_mismatch")
            return self._ack(terms,oid,raw.get("orderStatus"))
        if self.provider=="upstox":
            raw=_data(request(self.session,"DELETE",UPSTOX_ORDERS+"/v3/order/cancel",self.headers,
                params={"order_id":oid}),"upstox")
            if not isinstance(raw,dict) or raw.get("order_id")!=oid:raise NeoError("native_cancel_id_mismatch")
            return self._ack(terms,oid,"ACKNOWLEDGED")
        raw=request(self.session,"POST",self.base+"/quick/order/cancel",self.headers,
            data={"jData":json.dumps(dict(on=oid,am="NO"),separators=(",",":"))})
        if str(raw.get("stat","")).lower()!="ok" or raw.get("nOrdNo")!=oid:
            raise NeoError("native_cancel_acknowledgement_unavailable")
        return self._ack(terms,oid,"ACKNOWLEDGED")
