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
        for row in instruments:
            if not isinstance(row,dict) or set(row)!={'exchange','segment','exchange_token'}:
                raise ValueError('invalid subscription')
            ex,seg,token=(row[k] for k in ('exchange','segment','exchange_token'))
            if (ex,seg) not in SEGMENTS or not isinstance(token,str) or not re.fullmatch('[0-9]{1,20}',token):
                raise ValueError('invalid instrument')
            key=(ex,seg,token)
            if key in self.keys:raise ValueError('duplicate instrument')
            self.keys.add(key)

    def subscriptions(self):
        return [dict(exchange=e,segment=s,exchange_token=t) for e,s,t in sorted(self.keys)]

    def normalize(self,snapshot,now_ms):
        if type(now_ms) is not int or now_ms<946684800000:
            raise ValueError('invalid receipt time')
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
        return result

    def read(self,feed,now_ms):
        """Injected authenticated SDK feed, already subscribed by its owner."""
        return self.normalize(feed.get_ltp(),now_ms)
