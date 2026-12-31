"""Kotak account risk reconciliation against the existing confirmed-fill ledger."""
import datetime as dt
import re
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from gb_backend.execution.execution_safety import account_risk_basis
from kotak_readonly import NeoError, documented_empty

SEGMENTS={"nse_fo":"NSE","bse_fo":"BSE"}
TERMINAL={"COMPLETE":"filled","CANCELLED":"cancelled","REJECTED":"rejected"}
MAX_ROWS=512
IST=ZoneInfo("Asia/Kolkata")


def _book(raw,kind):
    if not isinstance(raw,dict):
        raise NeoError("kotak_account_book_missing")
    if documented_empty(raw,kind):
        return []
    data=raw.get("data")
    if (raw.get("stat")!="Ok" or type(raw.get("stCode")) is not int or raw["stCode"]!=200
            or raw.get("error") or raw.get("Error") or not isinstance(data,list)
            or len(data)>MAX_ROWS or any(not isinstance(row,dict) for row in data)):
        raise NeoError("kotak_account_book_incomplete")
    return data


def _key(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9&._ -]{0,127}",value):
        raise NeoError("invalid_kotak_account_identity")
    return value


def _qty(value):
    if type(value) is int:
        n=value
    elif isinstance(value,str) and re.fullmatch(r"[0-9]{1,9}",value):
        n=int(value)
    else:
        raise NeoError("invalid_kotak_account_quantity")
    if not 0<=n<=999999999:raise NeoError("invalid_kotak_account_quantity")
    return n


def _price(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,12})?",value):
        raise NeoError("invalid_kotak_account_price")
    out=Decimal(value)
    if out<=0:raise NeoError("invalid_kotak_account_price")
    return out


def _same_day(value,day):
    try:
        seen=dt.datetime.strptime(value,"%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)
    except (TypeError,ValueError):
        raise NeoError("kotak_account_observation_time_invalid") from None
    if seen.date()!=day:raise NeoError("kotak_account_session_changed")
    return seen.astimezone(dt.timezone.utc)


def _retained_fill_clock(value,day):
    """Canonical native reconciliation records an aware exchange-fill instant."""
    try:
        if not isinstance(value,str) or len(value)>64:raise ValueError()
        stamp=dt.datetime.fromisoformat(value)
        if stamp.utcoffset() is None or stamp.astimezone(IST).date()!=day:
            raise ValueError()
        return stamp.astimezone(dt.timezone.utc)
    except (TypeError,ValueError,OverflowError):
        raise NeoError("invalid_kotak_ledger_fill_time") from None


def _index(catalog,day):
    if not isinstance(catalog,dict) or len(catalog)>MAX_ROWS:
        raise NeoError("kotak_account_contracts_unavailable")
    reverse={}
    tokens=set()
    for key,contract in catalog.items():
        if (not isinstance(key,tuple) or len(key)!=2 or key[0] not in ("NSE","BSE")
                or not isinstance(contract,dict) or contract.get("provider")!="kotak"
                or contract.get("segment")!="FNO" or contract.get("exchange")!=key[0]
                or contract.get("master_day")!=day.isoformat()):
            raise NeoError("kotak_account_contract_mismatch")
        _key(key[1])
        symbol=_key(contract.get("trading_symbol"))
        token=contract.get("instrument_key")
        if not isinstance(token,str) or not re.fullmatch(r"[0-9]{1,20}",token):
            raise NeoError("kotak_account_contract_mismatch")
        seg=key[0].lower()+"_fo"
        if (seg,symbol) in reverse or (seg,token) in tokens:
            raise NeoError("kotak_account_contract_ambiguous")
        reverse[(seg,symbol)]=(key,token)
        tokens.add((seg,token))
    return reverse


def _mapped(row,reverse):
    seg=row.get("exSeg")
    if seg not in SEGMENTS or row.get("prod")!="MIS":
        raise NeoError("outside_kotak_dedicated_intraday_scope")
    key=(seg,_key(row.get("trdSym")))
    if key not in reverse:raise NeoError("kotak_account_contract_mismatch")
    return reverse[key]


def reconcile_intraday_basis(account_id,day,observations,catalog,*,orders,trades,positions):
    """Return exact positions and fill cash, not risk or order authorization.

    The host must use the dedicated account's authenticated complete book reads,
    a same-day verified Kotak contract catalog and the immutable GB order ledger.
    """
    if not isinstance(account_id,UUID) or type(day) is not dt.date or not isinstance(observations,list):
        raise NeoError("invalid_kotak_account_scope")
    if len(observations)>MAX_ROWS:raise NeoError("kotak_account_book_incomplete")
    reverse=_index(catalog,day)
    known={}
    expected_fills={}
    try:
        for entry in observations:
            terms=entry["terms"]
            obs=entry["observation"]
            oid=_key(terms["order_id"])
            if (oid in known or obs["account_id"]!=str(account_id)
                    or obs["source"]!="kotak_order_trade_observation"
                    or terms["session_day"]!=day.isoformat() or TERMINAL.get(obs["broker_status"])!=obs["state"]
                    or not isinstance(obs["fills"],list) or len(obs["fills"])>MAX_ROWS):
                raise NeoError("invalid_kotak_ledger_evidence")
            known[oid]=(terms,obs)
            for fill in obs["fills"]:
                fid=(terms["exchange"],_key(fill["exchange_trade_id"]))
                if fid in expected_fills or len(expected_fills)>=MAX_ROWS:
                    raise NeoError("invalid_kotak_ledger_evidence")
                expected_fills[fid]=(oid,_key(fill["exchange_order_id"]),_qty(fill["quantity"]),
                                     _price(fill["price"]),_retained_fill_clock(fill.get("timestamp"),day))
    except (KeyError,TypeError,AttributeError):
        raise NeoError("invalid_kotak_ledger_evidence") from None
    mapped_orders=[]
    for row in _book(orders,"orders"):
        key,token=_mapped(row,reverse)
        _same_day(row.get("ordDtTm"),day)
        oid=_key(row.get("nOrdNo"))
        if oid not in known:raise NeoError("untracked_kotak_order")
        terms,_=known[oid]
        status=row.get("ordSt")
        status=status.upper() if isinstance(status,str) else None
        if (status not in TERMINAL or row.get("tok")!=token or not terms.get("reference")
                or row.get("GuiOrdId")!=terms["reference"] or row.get("prcTp")!="L"
                or row.get("vldt")!="DAY" or (terms["exchange"],terms["symbol"])!=key
                or row.get("trnsTp")!={"buy":"B","sell":"S"}.get(terms["side"])
                or _price(row.get("prc"))!=_price(terms["limit_price"])):
            raise NeoError("kotak_order_evidence_mismatch")
        mapped_orders.append(dict(order_id=oid,symbol=key[1],quantity=_qty(row.get("qty")),
                                  filled_quantity=_qty(row.get("fldQty")),status=status,segment="FNO"))
    actual_fills={}
    for row in _book(trades,"trades"):
        key,_=_mapped(row,reverse)
        fill_clock=_same_day(f"{row.get('flDt')} {row.get('flTm')}",day)
        oid=_key(row.get("nOrdNo"))
        if oid not in known:raise NeoError("untracked_kotak_trade")
        terms,_=known[oid]
        fid=(key[0],_key(row.get("flId")))
        if (fid in actual_fills or row.get("rptTp")!="fill" or row.get("prcTp")!="L"
                or (terms["exchange"],terms["symbol"])!=key or row.get("GuiOrdId")!=terms["reference"]
                or row.get("trnsTp")!={"buy":"B","sell":"S"}.get(terms["side"])):
            raise NeoError("kotak_trade_evidence_mismatch")
        actual_fills[fid]=(oid,_key(row.get("exOrdId")),_qty(row.get("fldQty")),_price(row.get("avgPrc")),fill_clock)
    if actual_fills!=expected_fills:raise NeoError("kotak_trade_book_mismatch")
    # Net positions alone cannot distinguish an exactly reconciled book from
    # one with unexplained offsetting buy/sell quantities. The independently
    # observed full trade book already matched immutable fills above.
    confirmed_turnover={}
    for oid,_,quantity,_,_ in actual_fills.values():
        terms,_=known[oid]
        key=(terms["exchange"],terms["symbol"])
        side=terms["side"]
        if side not in ("buy","sell"):
            raise NeoError("invalid_kotak_ledger_evidence")
        turnover=confirmed_turnover.setdefault(key,{"buy":0,"sell":0})
        turnover[side]+=quantity
    mapped_positions=[]
    reported_turnover={}
    for row in _book(positions,"positions"):
        key,_=_mapped(row,reverse)
        if _qty(row.get("cfBuyQty")) or _qty(row.get("cfSellQty")):
            raise NeoError("outside_kotak_dedicated_intraday_scope")
        bought,sold=_qty(row.get("flBuyQty")),_qty(row.get("flSellQty"))
        reported_turnover[key]={"buy":bought,"sell":sold}
        qty=bought-sold
        mapped_positions.append(dict(segment="FNO",product="MIS",exchange=key[0],trading_symbol=key[1],
            quantity=qty,net_carry_forward_quantity=0,carry_forward_credit_quantity=0,carry_forward_debit_quantity=0))
    try:
        basis=account_risk_basis(observations,mapped_orders,mapped_positions)
    except (KeyError,TypeError,ValueError):
        raise NeoError("kotak_account_risk_reconciliation_failed") from None
    # Compare every reported position (including net-zero positions). A
    # missing fully closed position is still allowed: the complete reconciled
    # order and trade books prove its zero net and fill cash independently.
    for key,turnover in reported_turnover.items():
        if turnover!=confirmed_turnover.get(key,{"buy":0,"sell":0}):
            raise NeoError("kotak_account_position_turnover_mismatch")
    return basis
