"""Normalize official Groww SDK latest-LTP snapshots, not a lossless tick tape."""
from decimal import Decimal, InvalidOperation
import re

SEGMENTS = {('NSE','CASH'):'nse_cm', ('NSE','FNO'):'nse_fo',
            ('BSE','CASH'):'bse_cm', ('BSE','FNO'):'bse_fo'}


class GrowwLtpSnapshots:
    def __init__(self, instruments, max_age_ms=2000):
        if not isinstance(instruments,list) or not 1<=len(instruments)<=100:
            raise ValueError('invalid subscription count')
        if type(max_age_ms) is not int or not 1<=max_age_ms<=60000:
            raise ValueError('invalid age')
        self.keys=set()
        self.max_age_ms=max_age_ms
        self.seen={}
        self.last_receipt_ms=None
        for row in instruments:
            if not isinstance(row,dict) or set(row)!={'exchange','segment','exchange_token'}:
                raise ValueError('invalid subscription')
            ex,seg,token=(row[k] for k in ('exchange','segment','exchange_token'))
            if not isinstance(ex,str) or not isinstance(seg,str) or (ex,seg) not in SEGMENTS or not isinstance(token,str) or not re.fullmatch('[0-9]{1,20}',token):
                raise ValueError('invalid instrument')
            key=(ex,seg,token)
            if key in self.keys:raise ValueError('duplicate instrument')
            self.keys.add(key)

    def subscriptions(self):
        return [dict(exchange=e,segment=s,exchange_token=t) for e,s,t in sorted(self.keys)]

    def normalize(self,snapshot,now_ms):
        if type(now_ms) is not int or now_ms<946684800000 or now_ms>9007199254740991:
            raise ValueError('invalid receipt time')
        if self.last_receipt_ms is not None and now_ms<self.last_receipt_ms:
            raise ValueError('receipt clock regressed')
        if not isinstance(snapshot,dict) or not isinstance(snapshot.get('ltp'),dict):
            raise ValueError('invalid snapshot')
        result=[]; next_seen=dict(self.seen)
        for ex,seg,token in sorted(self.keys):
            branch=snapshot['ltp'].get(ex,{})
            if not isinstance(branch,dict):raise ValueError('invalid exchange')
            branch=branch.get(seg,{})
            if not isinstance(branch,dict):raise ValueError('invalid segment')
            if token not in branch:continue
            row=branch[token]
            if not isinstance(row,dict):raise ValueError('invalid observation')
            raw=row.get('tsInMillis'); price=row.get('ltp')
            if type(raw) not in (int,float) or not 946684800000<=raw<=now_ms or raw!=int(raw):
                raise ValueError('invalid broker timestamp')
            if type(price) not in (int,float,str) or len(str(price))>40:
                raise ValueError('invalid price')
            try:
                px=Decimal(str(price))
                if not px.is_finite() or not Decimal('0')<px<=Decimal('1000000000') or px.as_tuple().exponent < -12:
                    raise ValueError('invalid price')
            except InvalidOperation:raise ValueError('invalid price') from None
            stamp=int(raw);key=(ex,seg,token);old=next_seen.get(key)
            if old and (stamp<old[0] or (stamp==old[0] and px==old[1])):continue
            if now_ms-stamp>self.max_age_ms:continue
            next_seen[key]=(stamp,px)
            result.append(dict(source='groww_sdk_snapshot',segment=SEGMENTS[(ex,seg)],token=token,
                               ltp=str(px),broker_time_ms=stamp,received_time_ms=now_ms,
                               freshness='recent_broker_snapshot',continuity_verified=False,execution_eligible=False))
        self.seen=next_seen
        self.last_receipt_ms=now_ms
        return result

    def read(self,feed,now_ms):
        """Injected authenticated SDK feed, already subscribed by its owner."""
        return self.normalize(feed.get_ltp(),now_ms)


def normalize_execution_depth(snapshot,contract,now_ms,*,max_age_ms=2000):
    """Official SDK get_market_depth; exact exchange/segment/token only.
    Provider book time, NOT last traded time or locally invented timestamp.
    Reject malformed, crossed, stale or seconds-valued timestamps.
    """
    ex,seg,token=(contract[k] for k in ("exchange","segment","exchange_token"))
    if (ex,seg) not in SEGMENTS or seg!="FNO" or not isinstance(token,str) or not re.fullmatch(r"[0-9]{1,20}",token):
        raise ValueError("invalid depth contract")
    if type(now_ms) is not int or now_ms<946684800000 or type(max_age_ms) is not int or not 1<=max_age_ms<=5000:
        raise ValueError("invalid depth clock")
    if not isinstance(snapshot,dict):raise ValueError("invalid depth snapshot")
    # SDK versions may wrap the documented exchange tree in market_depth.
    if "market_depth" in snapshot:snapshot=snapshot["market_depth"]
    try:row=snapshot[ex][seg][token]
    except (KeyError,TypeError):raise ValueError("depth contract unavailable") from None
    if not isinstance(row,dict):raise ValueError("invalid depth row")
    stamp=row.get("tsInMillis")
    if type(stamp) not in (int,float) or not 946684800000<=stamp<=now_ms or stamp!=int(stamp) or now_ms-int(stamp)>max_age_ms:
        raise ValueError("depth timestamp stale or invalid")
    def px(value):
        if type(value) not in (str,int,float) or len(str(value))>40:raise ValueError("invalid depth price")
        try:v=Decimal(str(value))
        except InvalidOperation:raise ValueError("invalid depth price") from None
        if not v.is_finite() or not 0<v<=Decimal("1000000000"):raise ValueError("invalid depth price")
        return v
    tick=px(contract["tick_size"])
    def levels(book,reverse):
        if not isinstance(book,dict) or not 1<=len(book)<=20:raise ValueError("invalid depth levels")
        out=[]
        for rank,level in book.items():
            if not re.fullmatch(r"(?:[1-9]|1[0-9]|20)",str(rank)) or not isinstance(level,dict):
                raise ValueError("invalid depth level")
            price=px(level.get("price"));qty=px(level.get("qty"))
            if price%tick or qty!=qty.to_integral_value() or qty>999999999:raise ValueError("invalid depth tick or quantity")
            out.append((int(rank),price,int(qty)))
        out.sort()
        if [x[0] for x in out]!=list(range(1,len(out)+1)):raise ValueError("depth levels missing")
        values=[x[1] for x in out]
        if len(set(values))!=len(values) or values!=sorted(values,reverse=reverse):raise ValueError("depth level ordering")
        return out[0][1:]
    bid,bq=levels(row.get("buyBook"),True);ask,aq=levels(row.get("sellBook"),False)
    if bid>=ask:raise ValueError("crossed depth")
    return dict(source="groww_sdk_market_depth",exchange=ex,segment=seg,exchange_token=token,
        broker_time_ms=int(stamp),received_time_ms=now_ms,bid=format(bid,"f"),ask=format(ask,"f"),
        bid_quantity=bq,ask_quantity=aq)
