"""Opt-in, owner-only informational notices from complete retained minutes.

A late provider-final lane can recheck read-only evidence within the same
due bucket, at bounded intervals. A qualified lane is consumed before any
notification write; uncertain mutation outcomes never trigger another write
attempt in that observer. Durable event IDs still deduplicate restarts.
"""
from datetime import datetime,time
from decimal import Decimal,DecimalException,localcontext
from threading import Lock
import re
from sqlalchemy import text
from .retained_index_stress import IST,LANES,MINUTE,collect_retained_index_stress,stress_clock
from .stress import additional_alerts,policy,DEFAULT_WARNING,DEFAULT_CRITICAL

READ_RECHECK_MS=10_000
MAX_READ_ATTEMPTS=6


def _display_pct(raw):
    return isinstance(raw,str) and re.fullmatch(r"-?\d{1,30}\.\d{4}",raw) is not None


def due_bucket(clock):
    if not isinstance(clock,datetime) or clock.utcoffset() is None:return None
    local=clock.astimezone(IST)
    if local.weekday()>=5 or not (555<=local.hour*60+local.minute<930):
        return None
    stamp=int(clock.timestamp()*1000)
    bucket=(stamp-65000)//MINUTE
    # The first minute must already be closed after the canonical grace.
    if local.hour==9 and (local.minute<16 or local.minute==16 and local.second<5):
        return None
    return bucket


def _lane_rows(bundle,clock,lane,symbol,label,warning,critical):
    """None = no qualifying receipt, [] = qualified without a notice."""
    from gb_backend.database.pg_index_minutes import PROVIDER_INDEX_KEYS,PROVIDER_FINAL_INDEX_SOURCE
    due=due_bucket(clock)
    if due is None or not isinstance(bundle,dict):return None
    if (bundle.get("as_of")!=clock.isoformat()
            or bundle.get("source_scope")!="canonical_mapped_upstox_closed_index_minutes"
            or bundle.get("read_snapshots_atomic") is not False
            or bundle.get("market_coverage_verified") is not False
            or bundle.get("live") is not False or bundle.get("execution_eligible") is not False
            or bundle.get("live_orders_enabled") is not False):return None
    readings=bundle.get("benchmarks" if lane=="benchmark" else "sectors")
    if not isinstance(readings,list) or len(readings)!=1 or not isinstance(readings[0],dict):return None
    r=readings[0]
    local=clock.astimezone(IST)
    first=int(datetime.combine(local.date(),time(9,15),IST).timestamp()*1000)//MINUTE
    expected=due-first+1
    digest=r.get("calendar_digest")
    if (r.get("scope")!=lane or r.get("key")!=symbol or r.get("coverage")!="observed"
            or r.get("source")!=PROVIDER_FINAL_INDEX_SOURCE or r.get("source_key")!=PROVIDER_INDEX_KEYS[symbol]
            or r.get("basis")!="stored_provider_final_closed_minutes" or r.get("archive_state")!="stored_closed_minutes"
            or not isinstance(digest,str) or len(digest)!=64 or any(ch not in "0123456789abcdef" for ch in digest)
            or not 1<=expected<=375 or type(r.get("expected_closed_minutes")) is not int
            or r["expected_closed_minutes"]!=expected or type(r.get("observed_closed_minutes")) is not int
            or r["observed_closed_minutes"]!=expected or type(r.get("missing_closed_minutes")) is not int
            or r["missing_closed_minutes"]!=0
            or type(r.get("last_closed_minute_start_ms")) is not int or r["last_closed_minute_start_ms"]!=due*MINUTE
            or type(r.get("closed_age_seconds")) is not int
            or r["closed_age_seconds"]!=(int(clock.timestamp()*1000)-due*MINUTE-MINUTE)//1000
            or r.get("trade_day")!=local.date().isoformat()
            or r.get("state") not in ("normal","warning","critical")
            or r.get("live") is not False or r.get("execution_eligible") is not False
            or r.get("live_orders_enabled") is not False):
        return None
    # A complete lane must carry the actual aligned evaluator receipts. A
    # bare claimed state, missing window or mismatched excursion is not a
    # qualifying read and cannot consume this lane's read budget terminally.
    windows=r.get("windows")
    if not isinstance(windows,list) or len(windows)!=2:return None
    for n,window in zip((1,5),windows):
        if not isinstance(window,dict) or type(window.get("minutes")) is not int or window["minutes"]!=n:return None
        if expected<n:
            if window.get("state")!="unavailable":return None
        elif (window.get("state") not in ("normal","warning","critical")
              or type(window.get("first_ms")) is not int or type(window.get("last_ms")) is not int
              or window["first_ms"]!=(due-n+1)*MINUTE or window["last_ms"]!=due*MINUTE
              or window.get("direction") not in ("up","down","flat")
              or any(window.get(k) not in ("normal","warning","critical") for k in ("up_state","down_state"))
              or not all(_display_pct(window.get(k)) for k in ("return_pct","close_return_pct","up_pct","down_pct"))):return None
    chosen=next((win for win in windows if win["minutes"]==r.get("minutes")),None)
    if (type(r.get("minutes")) is not int or chosen is None or any(k not in r or k not in chosen or r[k]!=chosen[k]
                            for k in ("state","direction","return_pct","close_return_pct","trigger_kind"))):
        return None
    gap=r.get("observed_gap")
    if not isinstance(gap,dict) or gap.get("policy")!="diagnostic_only" or gap.get("execution_eligible") is not False:return None
    if expected==1:
        if gap.get("state")!="unavailable":return None
    elif (gap.get("state") not in ("normal","warning","critical")
          or type(gap.get("previous_ms")) is not int or type(gap.get("current_ms")) is not int
          or gap["previous_ms"]!=(due-1)*MINUTE or gap["current_ms"]!=due*MINUTE
          or gap.get("direction") not in ("up","down","flat") or not _display_pct(gap.get("return_pct"))):return None
    try:
        w,c=policy(warning,critical)
        if (not all(isinstance(r.get(k),str) and 0<len(r[k])<=48 for k in ("warning_pct","critical_pct"))
                or Decimal(r["warning_pct"])!=w or Decimal(r["critical_pct"])!=c):return None
        alerts=additional_alerts(r)
        if r["state"] in ("warning","critical"):
            alerts.insert(0,dict(kind="primary",direction=r["direction"],state=r["state"],
                return_pct=r["return_pct"],minutes=r["minutes"],last_ms=r["last_closed_minute_start_ms"]))
        rows=[]
        for a in alerts:
            state,kind,direction,n=a["state"],a["kind"],a["direction"],a["minutes"]
            if (kind not in ("primary","observed_excursion","observed_opening_gap")
                    or state not in ("warning","critical") or direction not in ("up","down")
                    or type(n) is not int or n not in (1,5) or type(a["last_ms"]) is not int or a["last_ms"]!=due*MINUTE):return None
            threshold=c if state=="critical" else w
            raw=a["return_pct"]
            if not _display_pct(raw):return None
            change=Decimal(raw)
            # Evaluator uses unrounded values; display values have 4 places.
            if not change.is_finite():return None
            with localcontext() as ctx:
                ctx.prec=40
                if ((change<=0 if direction=="up" else change>=0)
                        or abs(change)+Decimal("0.00005")<threshold
                        or (state=="warning" and abs(change)-Decimal("0.00005")>=c)):return None
            when=datetime.fromtimestamp(a["last_ms"]/1000,IST).strftime("%Y-%m-%d %H:%M IST")
            eid=f"stress_retained_index:{symbol}:{kind}:{a['last_ms']//300000}:{direction}:{state}"
            msg=(f"{label} {direction} {kind}: {change:.4f}% / {n} minute(s), threshold {threshold}%; "
                 f"{expected}/{expected} stored closed minutes, {when}. Upstox provider-final; "
                 "alert only, market-wide and account risk unverified.")
            if len(msg)>256:return None
            rows.append(dict(e=eid,s=state,m=msg))
        return rows
    except (DecimalException,ValueError,TypeError,KeyError,OverflowError,AttributeError):return None


def notices(bundle,clock,*,warning=DEFAULT_WARNING,critical=DEFAULT_CRITICAL):
    rows=[]
    for lane,symbol,label in LANES:
        qualified=_lane_rows(bundle,clock,lane,symbol,label,warning,critical)
        if qualified is not None:rows.extend(qualified)
    return rows


class RetainedIndexAlerts:
    def __init__(self,auth,warning,critical):
        self.auth=auth;self.warning,self.critical=policy(warning,critical)
        self.last_due=None;self.lanes={};self.lock=Lock()
    def cycle(self):
        # No overlapping cycle can spend the same read budget or reopen a
        # consumed lane. The real observer runs one loop; this is defensive.
        if not self.lock.acquire(blocking=False):return
        try:return self._cycle()
        finally:self.lock.release()
    def _cycle(self):
        clock=stress_clock();due=due_bucket(clock)
        if due is None or (self.last_due is not None and due<self.last_due):return
        if due!=self.last_due:
            self.last_due=due
            self.lanes={symbol:dict(reads=0,last_read_ms=None,consumed=False) for _,symbol,_ in LANES}
        stamp=int(clock.timestamp()*1000)
        pending=[]
        for _,symbol,_ in LANES:
            lane=self.lanes[symbol]
            if lane["consumed"] or lane["reads"]>=MAX_READ_ATTEMPTS:continue
            last=lane["last_read_ms"]
            if last is not None and stamp-last<READ_RECHECK_MS:continue
            # Reserve the read attempt before I/O. A read exception can only
            # lead to another bounded read, never an uncertain write retry.
            lane["reads"]+=1;lane["last_read_ms"]=stamp
            pending.append(symbol)
        if not pending:return
        bundle=collect_retained_index_stress(self.auth.market_reader,now=clock,
            warning=self.warning,critical=self.critical,symbols=tuple(pending))
        rows=[]
        for lane,symbol,label in LANES:
            if symbol not in pending:continue
            qualified=_lane_rows(bundle,clock,lane,symbol,label,self.warning,self.critical)
            if qualified is None:continue
            # Qualifying normal is terminal too. Mark consumed BEFORE a
            # possible notification transaction; no repeated mutation after
            # an uncertain insert/commit, even on a later cycle in this bucket.
            self.lanes[symbol]["consumed"]=True
            rows.extend(qualified)
        if not rows or due_bucket(stress_clock())!=due:return
        # Recheck active role under lock, then write only matching RLS inbox.
        with self.auth.identity.transaction() as identity:
            owners=identity.execute(text("SELECT uid FROM gb_identity.users WHERE role='owner' AND active ORDER BY uid FOR SHARE")).scalars().all()
            for owner in owners:
                if due_bucket(stress_clock())!=due:break
                with self.auth.workspaces.workspace(owner) as c:
                    if due_bucket(stress_clock())!=due:break
                    for row in rows:
                        # A prior insert can have waited on the journal.
                        if due_bucket(stress_clock())!=due:break
                        c.execute(text("""INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,message)
                            VALUES(:u,:e,'market',:s,'informational',:m) ON CONFLICT DO NOTHING"""),dict(row,u=owner))
