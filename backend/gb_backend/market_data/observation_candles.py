"""Single instrument OHLC of observed updates; no fabricated volume or gap bars."""
from decimal import Decimal, InvalidOperation


class ObservationCandles:
    def __init__(self, source, segment, token, interval_seconds=1, *, session_bounds=None):
        if interval_seconds not in (1,5,15,60,300,900,3600) or type(interval_seconds) is not int:
            raise ValueError('invalid interval')
        if any(not isinstance(x,str) or not 1<=len(x)<=128 for x in (source,segment,token)):
            raise ValueError('invalid identity')
        if session_bounds is not None and not callable(session_bounds):
            raise ValueError('invalid session resolver')
        self.identity=(source,segment,token);self.interval=interval_seconds*1000
        self.current=None;self.last_time=None
        self.session_bounds=session_bounds
        self.session=None

    def push(self,row):
        if (row.get('source'),row.get('segment'),row.get('token'))!=self.identity or row.get('execution_eligible') is not False:
            raise ValueError('invalid observation scope')
        stamp=row.get('broker_time_ms');price=row.get('ltp')
        if type(stamp) is not int or stamp<946684800000 or not isinstance(price,str) or len(price)>40:
            raise ValueError('invalid observation')
        try:
            px=Decimal(price)
            if not px.is_finite() or not Decimal('0')<px<=Decimal('1000000000') or px.as_tuple().exponent < -12:
                raise ValueError('invalid price')
        except InvalidOperation:raise ValueError('invalid price') from None
        if self.last_time is not None and stamp<self.last_time:
            raise ValueError('out of order observation')
        session=None
        if self.session_bounds is not None:
            bounds=self.session_bounds(stamp)
            if (not isinstance(bounds,(tuple,list)) or len(bounds)!=2 or
                    any(type(x) is not int for x in bounds) or not bounds[0]<=stamp<bounds[1]):
                raise ValueError('missing or invalid session evidence')
            session=tuple(bounds)
            if self.session is not None and session!=self.session and session[0]<self.session[1]:
                raise ValueError('overlapping session evidence')
        origin=session[0] if session is not None else 0
        bucket=origin+(stamp-origin)//self.interval*self.interval
        closed=None
        if self.current is None or bucket!=self.current['start_ms'] or session!=self.session:
            skipped=None
            if self.current is not None:
                closed=self.snapshot()
                if session==self.session:
                    skipped=max(0,(bucket-self.current['start_ms'])//self.interval-1)
            self.current=dict(start_ms=bucket,open=px,high=px,low=px,close=px,observations=1,
                              first_observed_ms=stamp,last_observed_ms=stamp,unobserved_buckets_before=skipped)
            self.session=session
        else:
            c=self.current;c['high']=max(c['high'],px);c['low']=min(c['low'],px);c['close']=px;c['observations']+=1
            c['last_observed_ms']=stamp
        self.last_time=stamp
        return closed

    def snapshot(self):
        if self.current is None:return None
        end=self.current['start_ms']+self.interval
        if self.session is not None:end=min(end,self.session[1])
        return {**self.current,**{k:str(self.current[k]) for k in ('open','high','low','close')},
                'interval_ms':self.interval,'source':self.identity[0],'segment':self.identity[1],'token':self.identity[2],
                'end_ms':end,'session_bounds_ms':list(self.session) if self.session is not None else None,
                'volume':None,'complete':False,'continuity_verified':False,'execution_eligible':False}
