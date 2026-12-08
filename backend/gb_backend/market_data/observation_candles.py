"""Single instrument OHLC of observed updates; no fabricated volume or gap bars."""
from decimal import Decimal, InvalidOperation


class ObservationCandles:
    def __init__(self, source, segment, token, interval_seconds=1):
        if interval_seconds not in (1,5,15,60,300,900,3600) or type(interval_seconds) is not int:
            raise ValueError('invalid interval')
        if any(not isinstance(x,str) or not 1<=len(x)<=128 for x in (source,segment,token)):
            raise ValueError('invalid identity')
        self.identity=(source,segment,token);self.interval=interval_seconds*1000
        self.current=None;self.last_time=None;self.last_price=None

    def push(self,row):
        if not isinstance(row,dict) or (row.get('source'),row.get('segment'),row.get('token'))!=self.identity or row.get('execution_eligible') is not False:
            raise ValueError('invalid observation scope')
        stamp=row.get('broker_time_ms');price=row.get('ltp')
        if type(stamp) is not int or not 946684800000<=stamp<=8640000000000000 or not isinstance(price,str) or len(price)>40:
            raise ValueError('invalid observation')
        try:
            px=Decimal(price)
            if not px.is_finite() or not Decimal('0')<px<=Decimal('1000000000') or px.as_tuple().exponent < -12:
                raise ValueError('invalid price')
        except InvalidOperation:raise ValueError('invalid price') from None
        if self.last_time is not None and stamp<self.last_time:
            raise ValueError('out of order observation')
        # An identical consecutive quote is a retransmission, not another
        # observed update. Equal timestamps with changed prices remain valid.
        if stamp==self.last_time and px==self.last_price:return None
        bucket=stamp//self.interval*self.interval
        closed=None
        if self.current is None or bucket!=self.current['start_ms']:
            if self.current is not None:closed=self.snapshot()
            self.current=dict(start_ms=bucket,open=px,high=px,low=px,close=px,observations=1,
                              first_observed_ms=stamp,last_observed_ms=stamp)
        else:
            c=self.current;c['high']=max(c['high'],px);c['low']=min(c['low'],px);c['close']=px;c['observations']+=1
            c['last_observed_ms']=stamp
        self.last_time=stamp;self.last_price=px
        return closed

    def snapshot(self):
        if self.current is None:return None
        return {**self.current,**{k:str(self.current[k]) for k in ('open','high','low','close')},
                'interval_ms':self.interval,'source':self.identity[0],'segment':self.identity[1],'token':self.identity[2],
                'volume':None,'complete':False,'continuity_verified':False,'execution_eligible':False}
