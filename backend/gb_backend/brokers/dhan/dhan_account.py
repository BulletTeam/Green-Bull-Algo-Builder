"""Owner-scoped Dhan read-only portfolio, using the existing native order adapter.

All reports are observations, not an execution certification. No order sends here.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import UUID
import hmac
import re
from ..kotak.kotak_readonly import NeoError, request, secret
from ..common.native_execution import NativeExecution, native_contract

BASE="https://api.dhan.co/v2"
PATHS={"holdings":"/holdings","positions":"/positions","orders":"/orders",
       "trades":"/trades","limits":"/fundlimit"}
MAX_ROWS=10000
FATAL={"authentication_denied","rate_limited","transport_or_response_failure",
       "response_timeout","broker_http_failure"}

def _id(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}",value):
        raise NeoError("invalid_account_or_instrument_identity")
    return value

def _num(value,integer=False,nonnegative=False):
    if isinstance(value,bool) or not isinstance(value,(str,int,float,Decimal)):
        raise NeoError("invalid_report_number")
    try:n=Decimal(str(value))
    except InvalidOperation:raise NeoError("invalid_report_number") from None
    if not n.is_finite() or abs(n)>Decimal("1e20") or nonnegative and n<0 or integer and n!=n.to_integral_value():
        raise NeoError("invalid_report_number")
    return int(n) if integer else format(n,"f")

def _match(row,account,required=True):
    value=row.get("dhanClientId")
    if value is None and not required:return
    if not hmac.compare_digest(_id(value),account):raise NeoError("account_mismatch")

def _normalize(kind,body,account):
    if kind=="limits":
        if not isinstance(body,dict):raise NeoError("invalid_report")
        _match(body,account)
        fields={"available_balance":"availabelBalance","utilized_amount":"utilizedAmount",
                "withdrawable_balance":"withdrawableBalance","collateral":"collateralAmount"}
        result={k:_num(body[v]) if v in body and body[v] is not None else None for k,v in fields.items()}
        if result["available_balance"] is None:raise NeoError("missing_funds_evidence")
        return result
    if not isinstance(body,list) or len(body)>MAX_ROWS or any(not isinstance(r,dict) for r in body):
        raise NeoError("invalid_report_rows")
    out=[];seen=set()
    for r in body:
        _match(r,account,required=kind!="holdings")
        if kind=="holdings":
            isin=_id(r.get("isin"));security=_id(r.get("securityId"))
            exchange=r.get("exchange")
            if exchange not in ("NSE","BSE","ALL"):raise NeoError("invalid_exchange")
            row=dict(isin=isin,security_id=security,exchange=exchange,symbol=_id(r.get("tradingSymbol")),
                     quantity=_num(r.get("totalQty"),True,True),average_price=_num(r.get("avgCostPrice"),nonnegative=True))
            key=(isin,exchange,security)
        elif kind=="positions":
            row=dict(security_id=_id(r.get("securityId")),symbol=_id(r.get("tradingSymbol")),
                     segment=_id(r.get("exchangeSegment")),product=_id(r.get("productType")),
                     quantity=_num(r.get("netQty"),True))
            key=(row["segment"],row["security_id"],row["product"])
        elif kind=="orders":
            row=dict(order_id=_id(r.get("orderId")),security_id=_id(r.get("securityId")),
                     segment=_id(r.get("exchangeSegment")),status=_id(r.get("orderStatus")),
                     quantity=_num(r.get("quantity"),True,True),filled_quantity=_num(r.get("filledQty"),True,True))
            if row["filled_quantity"]>row["quantity"]:raise NeoError("invalid_fill_quantity")
            key=row["order_id"]
        else:
            row=dict(order_id=_id(r.get("orderId")),trade_id=_id(r.get("exchangeTradeId")),
                     security_id=_id(r.get("securityId")),segment=_id(r.get("exchangeSegment")),
                     quantity=_num(r.get("tradedQuantity"),True,True),price=_num(r.get("tradedPrice"),nonnegative=True))
            if not row["quantity"] or Decimal(row["price"])<=0:raise NeoError("invalid_fill")
            key=(row["segment"],row["trade_id"])
        if key in seen:raise NeoError("duplicate_report_identity")
        seen.add(key);out.append(row)
    return out

class DhanAccount:
    def __init__(self,session,owner,account_id,client_id,token,*,clock=None):
        if not isinstance(owner,UUID) or not isinstance(account_id,UUID):
            raise NeoError("invalid_account_scope")
        self.owner=owner;self.account_id=account_id;self.client_id=_id(client_id)
        self._session=session;self._headers={"access-token":secret(token),"Accept":"application/json"}
        self._clock=clock or (lambda:datetime.now(timezone.utc))

    def _verify(self):
        profile=request(self._session,"GET",BASE+"/profile",self._headers)
        if not isinstance(profile,dict):raise NeoError("invalid_profile")
        _match(profile,self.client_id)

    def snapshot(self):
        self._verify()
        reports={};stopped=False
        for kind,path in PATHS.items():
            if stopped:
                reports[kind]=dict(state="unavailable",complete=False,data=None,reason="skipped_after_broker_failure")
                continue
            try:
                body=request(self._session,"GET",BASE+path,self._headers,allow_list=kind!="limits")
                rows=_normalize(kind,body,self.client_id)
                reports[kind]=dict(state="observed",complete=True,data=rows)
            except NeoError as exc:
                code=str(exc)
                if code=="account_mismatch":raise
                stopped=code in FATAL
                reports[kind]=dict(state="unavailable",complete=False,data=None,
                    reason=code if code in FATAL else "invalid_or_unavailable_report")
        self._verify()
        stamp=self._clock()
        if not isinstance(stamp,datetime) or stamp.utcoffset() is None:raise NeoError("invalid_clock")
        return dict(source="dhan_account_observation",account_id=str(self.account_id),
            account_ucc_matched=True,observed_at=stamp.isoformat(),reports=reports,
            complete=all(r["complete"] for r in reports.values()),atomic_snapshot=False,
            execution_eligible=False,live_orders_enabled=False)

    def recover_order(self,original,canonical,mapping,order_id=None):
        """Reuse native read-only reconciliation; never submit/cancel here."""
        contract=native_contract("dhan",canonical,mapping)
        adapter=NativeExecution("dhan",self._session,self.client_id,
            token=self._headers["access-token"],clock=self._clock)
        result=adapter.recover(original,contract,order_id)
        return dict(result,account_id=str(self.account_id))
