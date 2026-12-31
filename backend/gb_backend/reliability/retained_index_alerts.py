"""Opt-in, owner-only informational notices from complete retained minutes."""
from datetime import datetime
from decimal import Decimal,InvalidOperation
from sqlalchemy import text
from .retained_index_stress import IST,LANES,MINUTE,collect_retained_index_stress,stress_clock
from .stress import additional_alerts

def due_bucket(clock):
    local=clock.astimezone(IST)
    if local.weekday()>=5 or not (555<=local.hour*60+local.minute<930):
        return None
    stamp=int(clock.timestamp()*1000)
    bucket=(stamp-65000)//MINUTE
    # The first minute must already be closed after the canonical grace.
    if local.hour==9 and (local.minute<16 or local.minute==16 and local.second<5):
        return None
    return bucket

def notices(bundle,clock):
    due=due_bucket(clock)
    if due is None:return []
    rows=[]
    for lane,symbol,label in LANES:
        readings=bundle["benchmarks" if lane=="benchmark" else "sectors"]
        if len(readings)!=1:continue
        r=readings[0]
        expected=r.get("expected_closed_minutes")
        if (r.get("scope")!=lane or r.get("key")!=symbol or r.get("coverage")!="observed"
                or type(expected) is not int or not 1<=expected<=375
                or r.get("observed_closed_minutes")!=expected or r.get("missing_closed_minutes")!=0
                or r.get("last_closed_minute_start_ms")!=due*MINUTE
                or r.get("trade_day")!=clock.astimezone(IST).date().isoformat()
                or r.get("live") is not False or r.get("execution_eligible") is not False):
            continue
        alerts=additional_alerts(r)
        if r["state"] in ("warning","critical"):
            alerts.insert(0,dict(kind="primary",direction=r["direction"],state=r["state"],
                return_pct=r["return_pct"],minutes=r["minutes"],last_ms=r["last_closed_minute_start_ms"]))
        for a in alerts:
            state,kind,direction,n=a["state"],a["kind"],a["direction"],a["minutes"]
            if (kind not in ("primary","observed_excursion","observed_opening_gap")
                or state not in ("warning","critical") or direction not in ("up","down")
                or n not in (1,5) or a["last_ms"]!=due*MINUTE):continue
            threshold=r["critical_pct" if state=="critical" else "warning_pct"]
            try:
                change=Decimal(a["return_pct"]);t=Decimal(threshold)
                if (not change.is_finite() or not t.is_finite() or (change<=0 if direction=="up" else change>=0)
                    or abs(change)+Decimal("0.00005")<t):continue
            except (InvalidOperation,ValueError,TypeError):continue
            when=datetime.fromtimestamp(a["last_ms"]/1000,IST).strftime("%Y-%m-%d %H:%M IST")
            eid=f"stress_retained_index:{symbol}:{kind}:{a['last_ms']//300000}:{direction}:{state}"
            msg=(f"{label} {direction} {kind}: {change:.4f}% / {n} minute(s), threshold {t}%; "
                 f"{expected}/{expected} stored closed minutes, {when}. Upstox provider-final; "
                 "alert only, market-wide and account risk unverified.")
            if len(msg)<=256:rows.append(dict(e=eid,s=state,m=msg))
    return rows

class RetainedIndexAlerts:
    def __init__(self,auth,warning,critical):
        self.auth=auth;self.warning=warning;self.critical=critical;self.last_due=None
    def cycle(self):
        clock=stress_clock();due=due_bucket(clock)
        if due is None or (self.last_due is not None and due<=self.last_due):return
        self.last_due=due
        bundle=collect_retained_index_stress(self.auth.market_reader,now=clock,
            warning=self.warning,critical=self.critical)
        rows=notices(bundle,clock)
        if not rows or due_bucket(stress_clock())!=due:return
        # Recheck the active role under lock, then write only the matching
        # owner's existing RLS workspace. No provider/account/session access.
        with self.auth.identity.transaction() as identity:
            owners=identity.execute(text("SELECT uid FROM gb_identity.users WHERE role='owner' AND active ORDER BY uid FOR SHARE")).scalars().all()
            for owner in owners:
                if due_bucket(stress_clock())!=due:break
                with self.auth.workspaces.workspace(owner) as c:
                    # A contended workspace lock may have advanced the ready
                    # minute since the owner-role lock. Fence once more after
                    # workspace admission and before the first insert.
                    if due_bucket(stress_clock())!=due:break
                    for row in rows:
                        c.execute(text("""INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,message)
                            VALUES(:u,:e,'market',:s,'informational',:m) ON CONFLICT DO NOTHING"""),dict(row,u=owner))
