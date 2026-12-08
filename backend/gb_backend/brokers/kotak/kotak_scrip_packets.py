"""Read-only native_batch stock/F&O decoder; timestamps and continuity unverified."""
import re
import struct
from decimal import Decimal

SEGMENTS={1:"nse_cm",2:"nse_fo",5:"bse_cm",6:"bse_fo"}
MAX_FRAME=1024*1024


def parse_subscriptions(values):
    if not isinstance(values,(list,tuple,set,frozenset)) or not 1<=len(values)<=100:
        raise ValueError("invalid_subscription_count")
    result=set()
    for value in values:
        if not isinstance(value,str):raise ValueError("invalid_subscription")
        match=re.fullmatch(r"(nse_cm|nse_fo|bse_cm|bse_fo):([1-9][0-9]{0,9})",value)
        if not match or int(match[2])>0xffffffff:raise ValueError("invalid_subscription")
        key=(match[1],int(match[2]))
        if key in result:raise ValueError("duplicate_subscription")
        result.add(key)
    return frozenset(result)


def decode_scrips(frame,scales,requested,received_at,*,depth=False):
    if not isinstance(frame,bytes) or not 0<len(frame)<=MAX_FRAME:
        raise ValueError("invalid_feed_frame")
    if (type(depth) is not bool or not isinstance(requested,(set,frozenset)) or
            not 1<=len(requested)<=100 or any(
                not isinstance(key,tuple) or len(key)!=2 or key[0] not in SEGMENTS.values() or
                type(key[1]) is not int or not 1<=key[1]<=0xffffffff for key in requested)):
        raise ValueError("invalid_observation_subscription_scope")
    result=[];offset=0
    while offset<len(frame):
        if len(frame)-offset<9:raise ValueError("truncated_feed_packet")
        size,code,exchange,level,_,seq,mask=struct.unpack_from("<HHbBBBB",frame,offset)
        if size<9 or offset+size>len(frame):raise ValueError("invalid_feed_packet_size")
        packet=memoryview(frame)[offset:offset+size];offset+=size
        if code!=7208:continue
        if mask or size<13:raise ValueError("invalid_scrip_packet")
        segment=SEGMENTS.get(exchange)
        token=struct.unpack_from("<I",packet,9)[0]
        if (segment,token) not in requested:continue
        scale=scales.get(segment)
        if type(scale) is not int or not 1<=scale<=100000000:
            raise ValueError("missing_feed_divider")
        def price(raw):return str(Decimal(raw)/scale)
        if level==1 and not depth:
            if size!=54:raise ValueError("invalid_mini_packet")
            stamp,raw,qty=struct.unpack_from("<qIq",packet,13)
            extra={}
        elif level==8 and depth:
            if size<144 or (size-144)%16:raise ValueError("invalid_depth_packet")
            volume,stamp,updated=struct.unpack_from("<qqq",packet,29)
            op,close,high,low,raw=struct.unpack_from("<IIIII",packet,53)
            qty=struct.unpack_from("<q",packet,73)[0]
            bids,asks=struct.unpack_from("<II",packet,89)
            available=(size-144)//16
            if bids+asks!=available or available>100 or volume<0:
                raise ValueError("incomplete_or_invalid_depth")
            rows=[]
            for i in range(available):
                units,px,orders=struct.unpack_from("<qii",packet,144+i*16)
                if min(units,px,orders)<0:raise ValueError("invalid_depth_row")
                rows.append({"quantity":units,"price":price(px),"orders":orders})
            extra={"volume_today":volume,"open":price(op),"previous_close":price(close),
                   "high":price(high),"low":price(low),"open_interest":struct.unpack_from("<I",packet,103)[0],
                   "exchange_update_time_raw":str(updated),"bids":rows[:bids],"asks":rows[bids:]}
        else:raise ValueError("unexpected_scrip_level")
        if raw<=0 or qty<0 or stamp<0:raise ValueError("invalid_scrip_price_or_quantity")
        result.append({"source":"kotak_native_batch","segment":segment,"token":str(token),
                       "ltp":price(raw),"last_trade_qty":qty,"exchange_time_raw":str(stamp),
                       "received_at":received_at,"sequence_raw":seq,"freshness":"unverified_exchange_timestamp",
                       "continuity_verified":False,"execution_eligible":False,**extra})
    return result
