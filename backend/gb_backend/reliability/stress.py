"""Observed-price stress evidence, alert-only. No execution or prediction.

A bucket may contain only a few observations; continuity within each minute,
market identity, exchange calendar, breadth, volume and depth are not inferred.
"""
from datetime import datetime
from decimal import Decimal,InvalidOperation,localcontext
from hashlib import sha256
import logging
from threading import Event,Thread
from zoneinfo import ZoneInfo

from sqlalchemy import text

IST=ZoneInfo("Asia/Kolkata")
MINUTE=60000
WINDOWS=(1,5)
DEFAULT_WARNING=Decimal("0.75")
DEFAULT_CRITICAL=Decimal("1.50")
LOG=logging.getLogger(__name__)

def policy(warning=DEFAULT_WARNING,critical=DEFAULT_CRITICAL):
    try:
        w,c=Decimal(str(warning)),Decimal(str(critical))
        if not w.is_finite() or not c.is_finite() or not Decimal(".1")<=w<c<=20:
            raise ValueError("invalid stress thresholds")
        return w,c
    except InvalidOperation:raise ValueError("invalid stress thresholds") from None

def _session(t):
    when=datetime.fromtimestamp(t/1000,IST)
    return (when.date(), when.weekday()<5 and 555<=when.hour*60+when.minute<930)

def evaluate(rows,*,warning=DEFAULT_WARNING,critical=DEFAULT_CRITICAL):
    """Compare first observed open to last observed close over 1/5 minute buckets."""
    w,c=policy(warning,critical)
    output=dict(state="unavailable",direction=None,severity=None,windows=[],
                policy="alert_only",warning_pct=str(w),critical_pct=str(c),
                coverage_verified=False,execution_eligible=False)
    if not rows:return output
    valid=[]
    try:
        for r in rows[-5:]:
            t=r["start_ms"]
            if type(t) is not int or t%MINUTE or not 946684800000<=t<=4102444800000:raise ValueError()
            if valid and t<=valid[-1][0]:raise ValueError()
            o,h,l,p=(Decimal(str(r[k])) for k in ("open","high","low","close"))
            if not all(x.is_finite() and 0<x<Decimal("1e12") for x in (o,h,l,p)) or not l<=min(o,p)<=max(o,p)<=h:raise ValueError()
            valid.append((t,o,p))
    except (KeyError,ValueError,TypeError,InvalidOperation,OverflowError,OSError):
        return dict(output,reason="invalid_observations")
    t=valid[-1][0];session,inside=_session(t)
    if not inside:return dict(output,reason="outside_nominal_session")
    readings=[]
    with localcontext() as ctx:
        ctx.prec=40
        for n in WINDOWS:
            bars=valid[-n:]
            if len(bars)!=n or any(_session(r[0])!=(session,True) for r in bars) or any(b[0]-a[0]!=MINUTE for a,b in zip(bars,bars[1:])):
                output["windows"].append(dict(minutes=n,state="unavailable",reason="insufficient_or_gapped_buckets"))
                continue
            change=100*(bars[-1][2]/bars[0][1]-1)
            severity="critical" if abs(change)>=c else "warning" if abs(change)>=w else "normal"
            row=dict(minutes=n,state=severity,direction="down" if change<0 else "up" if change>0 else "flat",
                     return_pct=format(change,".4f"),first_ms=bars[0][0],last_ms=t,
                     first_price=str(bars[0][1]),last_price=str(bars[-1][2]))
            readings.append((change,row));output["windows"].append(row)
    if not readings:return output
    change,row=max(readings,key=lambda pair:abs(pair[0]))
    return dict(output,state=row["state"],severity=row["state"],direction=row["direction"],
                return_pct=row["return_pct"],minutes=row["minutes"],last_ms=t)

def evaluate_snapshot(snapshot,*,now_ms=None,**kwargs):
    """Only fresh, same-generation minute observations can produce a current alert."""
    def unavailable(reason):
        return dict(evaluate([],**kwargs),reason=reason)
    if not isinstance(snapshot,dict) or snapshot.get("state")!="receiving" or snapshot.get("interval_seconds")!=60:
        return unavailable("inactive_or_non_minute_feed")
    chart=snapshot.get("chart")
    if not isinstance(chart,dict) or not isinstance(chart.get("current"),dict):
        return unavailable("stale_or_missing_observation")
    current=chart["current"];closed=chart.get("closed")
    if chart.get("execution_eligible") is not False or chart.get("generation") is None or not isinstance(closed,list):
        return unavailable("unverified_observation_scope")
    rows=[*closed[-4:],current]
    if any(not isinstance(b,dict) for b in rows):
        return unavailable("invalid_observations")
    identity=tuple(current.get(k) for k in ("source","segment","token"))
    if not all(isinstance(v,str) and v for v in identity) or any(tuple(b.get(k) for k in ("source","segment","token"))!=identity for b in rows):
        return unavailable("observation_identity_changed")
    if any(b.get("execution_eligible") is not False or b.get("interval_ms")!=MINUTE for b in rows):
        return unavailable("unverified_observation_scope")
    for row in rows:
        start,first,last=(row.get(k) for k in ("start_ms","first_observed_ms","last_observed_ms"))
        if any(type(v) is not int for v in (start,first,last)) or not start<=first<=last<start+MINUTE:
            return unavailable("invalid_observations")
    if now_ms is None:now_ms=int(datetime.now(IST).timestamp()*1000)
    if type(now_ms) is not int or not 0<=now_ms-current["last_observed_ms"]<=2000:
        return unavailable("stale_or_missing_observation")
    return dict(evaluate(rows,**kwargs),source="authorized_observed_price",generation=chart["generation"],
                latest_observation_ms=current["last_observed_ms"],observation_age_ms=now_ms-current["last_observed_ms"])

def replay(rows,**kwargs):
    """Bounded archive replay. Never use it to announce a current crash."""
    samples=list(rows[-480:]);events=[];counts={"normal":0,"warning":0,"critical":0,"unavailable":0}
    for i in range(len(samples)):
        r=evaluate(samples[max(0,i-4):i+1],**kwargs)
        counts[r["state"]]+=1
        if r["state"] in ("warning","critical"):
            events.append({k:r[k] for k in ("state","direction","return_pct","minutes","last_ms")})
    return dict(samples=len(samples),counts=counts,events=events[-50:],live=False,
                coverage_verified=False,execution_eligible=False,policy="historical_replay_only")

class StressObserver:
    """One existing scoped chart per cycle, no new subscriptions or order calls."""
    def __init__(self,auth,*,warning=DEFAULT_WARNING,critical=DEFAULT_CRITICAL,interval=3):
        if type(interval) is not int or not 2<=interval<=30:raise ValueError("invalid interval")
        self.auth=auth;self.warning,self.critical=policy(warning,critical);self.interval=interval
        self.stop=Event();self.thread=None;self.cursor=0

    def cycle(self):
        sessions=self.auth.chart_sessions
        with sessions.lock:
            keys=list(sessions.sessions)
            if not keys:return
            key=keys[self.cursor%len(keys)];self.cursor+=1
            lease=sessions.sessions[key]
        revision,instrument,interval,mode=lease
        # Do not use run-bound chart sessions without revalidating the exact
        # immutable run/account scope; this observer covers diagnostics only.
        if interval!=60 or mode=="strategy_run_observation":return
        with self.auth.paper_worker_workspace(key.owner) as c:
            row=self.auth._chart_account(c,key.owner,key.account)
            if row is None:return
            if self.auth.groww_sessions.revision(bytes(row["groww_session"] or row["envelope"]))!=revision:return
            snapshot=sessions.snapshot(key,revision,expected=lease)
            evidence=evaluate_snapshot(snapshot,warning=self.warning,critical=self.critical)
            if evidence["state"] not in ("warning","critical"):return
            bucket=evidence["last_ms"]//300000
            scope=sha256(repr((key.owner,key.account,instrument,revision)).encode()).hexdigest()
            eid="stress:"+scope+":"+str(bucket)+":"+evidence["direction"]+":"+evidence["state"]
            label=" ".join(instrument)
            msg=("Observed "+label+" "+evidence["direction"]+" price stress: "+evidence["return_pct"]+
                 "% / "+str(evidence["minutes"])+" minute bucket(s). Groww diagnostic; alert only, incomplete observations.")
            c.execute(text("""INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,message)
                VALUES(:u,:e,'market',:s,'informational',:m) ON CONFLICT DO NOTHING"""),
                dict(u=key.owner,e=eid,s=evidence["state"],m=msg))

    def _loop(self):
        while not self.stop.is_set():
            try:self.cycle()
            except Exception:LOG.warning("Market stress observation unavailable")
            self.stop.wait(self.interval)

    def start(self):
        if self.thread is not None or self.stop.is_set():raise ValueError("observer already used")
        self.thread=Thread(target=self._loop,name="gb-market-stress-observer",daemon=True);self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread is not None:self.thread.join()
