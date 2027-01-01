"""Observed-price stress evidence, alert-only. No execution or prediction.

A bucket may contain only a few observations; continuity within each minute,
market identity, exchange calendar, breadth, volume and depth are not inferred.
"""
from datetime import datetime
from decimal import Decimal,InvalidOperation,localcontext
from hashlib import sha256
import logging
from threading import Event,Thread
from time import time_ns
from zoneinfo import ZoneInfo

from sqlalchemy import text

IST=ZoneInfo("Asia/Kolkata")
MINUTE=60000
WINDOWS=(1,5)
DEFAULT_WARNING=Decimal("0.75")
DEFAULT_CRITICAL=Decimal("1.50")
LOG=logging.getLogger(__name__)

STRESS_MODES=("alert_only","block_new_orders")


def stress_gate(policy,evidence):
    """Shared prospective-entry review; never authority to trade or close."""
    policy=policy or {}
    mode=policy.get("mode","alert_only")
    authorized=policy.get("authorized") is True
    if mode not in STRESS_MODES:
        raise ValueError("invalid stress mode")
    state=evidence if evidence in ("normal","warning","critical") else "unavailable"
    result=dict(mode=mode,authorized=authorized,state=state,action="none",blockers=[],
                note="alert_only_default" if mode=="alert_only" else None)
    if mode=="block_new_orders" and authorized:
        if state in ("unavailable","critical"):
            blocker="stress_protection_block" if state=="critical" else "stress_evidence_unavailable"
            return dict(result,action="block",blockers=[blocker])
        if state=="warning":
            return dict(result,action="alert_only",note="warning_does_not_block")
    if state in ("warning","critical"):
        return dict(result,action="alert_only",note=result["note"] or "policy_not_authorized")
    return result


def run_stress_evidence(snapshot,*,route,data_account,instrument,now_ms):
    """Only current, exact run-scoped observations from the selected account.

    A data account may differ from the execution account. Today's observer
    cannot certify that relationship for protection, so do not transfer stress
    evidence across accounts, even when both belong to the same owner.
    """
    if not isinstance(route,dict):
        return dict(state="unavailable",reason="unverified_execution_route")
    role=route.get("source_role")
    selected={"primary":"data_account_id","backup":"backup_account_id"}.get(role)
    providers=route.get("providers")
    if (selected is None or not isinstance(providers,dict) or
            not data_account or route.get(selected)!=data_account or
            route.get("execution_account_id")!=data_account or
            providers.get(selected)!="groww" or providers.get("execution_account_id")!="groww"):
        return dict(state="unavailable",reason="unverified_execution_route")
    if (not isinstance(snapshot,dict) or snapshot.get("mode")!="strategy_run_observation" or
            snapshot.get("execution_eligible") is not False):
        return dict(state="unavailable",reason="missing_pinned_run_observation")
    return evaluate_snapshot(snapshot,expected_instrument=instrument,now_ms=now_ms)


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
    """Compare observed excursions from the first open over 1/5 minute buckets."""
    w,c=policy(warning,critical)
    output=dict(state="unavailable",direction=None,severity=None,windows=[],
                policy="alert_only",warning_pct=str(w),critical_pct=str(c),
                coverage_verified=False,execution_eligible=False,
                coverage=dict(benchmark="unavailable",sector="unavailable",breadth="unavailable",
                              depth="unavailable",exchange_halt="unavailable",account_exposure="unavailable"),
                observed_gap=dict(state="unavailable",reason="no_contiguous_same_session_previous_close",
                                  policy="diagnostic_only",execution_eligible=False))
    if not isinstance(rows,(list,tuple)):
        return dict(output,reason="invalid_observations")
    if not rows:return dict(output,reason="missing_observations")
    valid=[]
    try:
        for r in rows[-5:]:
            t=r["start_ms"]
            if type(t) is not int or t%MINUTE or not 946684800000<=t<=4102444800000:raise ValueError()
            if valid and t<=valid[-1][0]:raise ValueError()
            o,h,l,p=(Decimal(str(r[k])) for k in ("open","high","low","close"))
            if not all(x.is_finite() and 0<x<Decimal("1e12") for x in (o,h,l,p)) or not l<=min(o,p)<=max(o,p)<=h:raise ValueError()
            valid.append((t,o,p,h,l))
    except (KeyError,ValueError,TypeError,InvalidOperation,OverflowError,OSError):
        return dict(output,reason="invalid_observations")
    t=valid[-1][0];session,inside=_session(t)
    if not inside:return dict(output,reason="outside_nominal_session")
    readings=[]
    with localcontext() as ctx:
        ctx.prec=40
        # A price discontinuity is not a missing observation. Only compare
        # consecutive nominal-session buckets; do not infer an overnight gap
        # or a move across a missing bucket without reviewed session evidence.
        if len(valid)>=2 and valid[-1][0]-valid[-2][0]==MINUTE and _session(valid[-2][0])==(session,True):
            previous,current=valid[-2:]
            gap=100*(current[1]/previous[2]-1)
            output["observed_gap"]=dict(state="critical" if abs(gap)>=c else "warning" if abs(gap)>=w else "normal",
                direction="down" if gap<0 else "up" if gap>0 else "flat",return_pct=format(gap,".4f"),
                previous_ms=previous[0],current_ms=current[0],previous_close=str(previous[2]),current_open=str(current[1]),
                policy="diagnostic_only",execution_eligible=False)
        for n in WINDOWS:
            bars=valid[-n:]
            if len(bars)!=n or any(_session(r[0])!=(session,True) for r in bars) or any(b[0]-a[0]!=MINUTE for a,b in zip(bars,bars[1:])):
                output["windows"].append(dict(minutes=n,state="unavailable",reason="insufficient_or_gapped_buckets"))
                continue
            opening=bars[0][1]
            close_change=100*(bars[-1][2]/opening-1)
            up=100*(max(r[3] for r in bars)/opening-1)
            down=100*(min(r[4] for r in bars)/opening-1)
            def level(value):
                return "critical" if abs(value)>=c else "warning" if abs(value)>=w else "normal"
            # Prefer close evidence on a tie; otherwise retain the largest
            # observed excursion, even if the close has already recovered.
            change=max((close_change,up,down),key=abs)
            severity=level(change)
            kind="close_return" if change==close_change else "observed_excursion"
            row=dict(minutes=n,state=severity,direction="down" if change<0 else "up" if change>0 else "flat",
                     return_pct=format(change,".4f"),close_return_pct=format(close_change,".4f"),
                     close_direction=("down" if bars[-1][2]<opening else "up" if bars[-1][2]>opening else "flat"),
                     up_pct=format(up,".4f"),down_pct=format(down,".4f"),
                     up_state=level(up),down_state=level(down),trigger_kind=kind,
                     first_ms=bars[0][0],last_ms=t,first_price=str(opening),last_price=str(bars[-1][2]))
            readings.append((change,row));output["windows"].append(row)
    if not readings:return output
    change,row=max(readings,key=lambda pair:abs(pair[0]))
    return dict(output,state=row["state"],severity=row["state"],direction=row["direction"],
                return_pct=row["return_pct"],close_return_pct=row["close_return_pct"],
                trigger_kind=row["trigger_kind"],minutes=row["minutes"],last_ms=t)

def evaluate_snapshot(snapshot,*,expected_instrument=None,now_ms=None,**kwargs):
    """Check chart identity and, for live callers, the current minute bucket.

    A bucket timestamp is not a tick timestamp; the chart service separately
    checks the latest broker observation age before returning the snapshot.
    """
    def unavailable(reason):
        return dict(evaluate([],**kwargs),reason=reason)
    if not isinstance(snapshot,dict) or snapshot.get("state")!="receiving" or snapshot.get("interval_seconds")!=60:
        return unavailable("inactive_or_non_minute_feed")
    chart=snapshot.get("chart")
    if not isinstance(chart,dict) or not chart.get("current"):
        return unavailable("stale_or_missing_observation")
    closed=chart.get("closed",[])
    if not isinstance(closed,list) or not isinstance(chart["current"],dict):
        return unavailable("invalid_observations")
    rows=[*closed[-4:],chart["current"]]
    if any(not isinstance(b,dict) for b in rows):
        return unavailable("invalid_observations")
    identity=tuple(rows[-1].get(k) for k in ("source","segment","token"))
    if not all(isinstance(v,str) and v for v in identity) or any(tuple(b.get(k) for k in ("source","segment","token"))!=identity for b in rows):
        return unavailable("observation_identity_changed")
    if chart.get("execution_eligible") is not False:
        return unavailable("unverified_observation_scope")
    if expected_instrument is not None:
        if not isinstance(expected_instrument,(tuple,list)) or len(expected_instrument)!=3:
            return unavailable("invalid_expected_instrument")
        ex,seg,token=expected_instrument
        if ex not in ("NSE","BSE") or seg not in ("CASH","FNO") or not isinstance(token,str) or not token:
            return unavailable("invalid_expected_instrument")
        if snapshot.get("instrument")!=list(expected_instrument) or identity[1:]!=(ex.lower()+("_cm" if seg=="CASH" else "_fo"),token):
            return unavailable("observation_instrument_mismatch")
    if now_ms is not None:
        stamp=rows[-1].get("start_ms")
        if type(now_ms) is not int or type(stamp) is not int or not 946684800000<=now_ms<=4102444800000:
            return unavailable("invalid_observation_clock")
        if stamp>now_ms+2000 or now_ms-stamp>=MINUTE+2000:
            return unavailable("stale_or_future_bucket")
    return dict(evaluate(rows,**kwargs),source="authorized_observed_price",generation=chart.get("generation"),
                observation_source=identity[0],observation_segment=identity[1],observation_token=identity[2],
                scope="instrument_observation")


def evaluate_verified_scopes(snapshots,declared,*,now_ms,warning=DEFAULT_WARNING,critical=DEFAULT_CRITICAL):
    """Read-only evidence for an externally verified, explicitly named set.

    The trusted collector, not a browser, supplies its expected instruments
    and feed names. An unavailable lane remains an unavailable lane. No
    instrument excursion is promoted to a market event or verified halt.
    """
    categories=("benchmark","sector","instrument","derivatives")
    if (not isinstance(snapshots,dict) or not isinstance(declared,dict)
            or not 1<=len(declared)<=128 or set(snapshots)-set(declared)):
        raise ValueError("invalid stress bundle")
    if type(now_ms) is not int or not 946684800000<=now_ms<=4102444800000:
        raise ValueError("invalid stress bundle clock")
    ids=set()
    for scope_key,expected in declared.items():
        if (not isinstance(scope_key,tuple) or len(scope_key)!=2 or scope_key[0] not in categories
                or not isinstance(scope_key[1],str) or not 1<=len(scope_key[1])<=80
                or not isinstance(expected,dict) or set(expected)!={"instrument","source"}):
            raise ValueError("invalid stress bundle scope")
        ident=expected["instrument"]
        if (not isinstance(ident,tuple) or len(ident)!=3 or ident[0] not in ("NSE","BSE")
                or ident[1] not in ("CASH","FNO") or not isinstance(ident[2],str) or not ident[2]
                or (scope_key[0]=="derivatives")!=(ident[1]=="FNO")
                or not isinstance(expected["source"],str) or not expected["source"]
                or ident in ids):
            raise ValueError("invalid or duplicate stress instrument binding")
        ids.add(ident)
    by={key:[] for key in categories}
    for (scope,key),expected in sorted(declared.items()):
        e=evaluate_snapshot(snapshots.get((scope,key)),expected_instrument=expected["instrument"],
                            now_ms=now_ms,warning=warning,critical=critical)
        if e["state"]!="unavailable" and e.get("observation_source")!=expected["source"]:
            e=dict(state="unavailable",reason="observation_provider_mismatch")
        reading={"key":key,**{name:e[name] for name in
            ("state","direction","return_pct","close_return_pct","last_ms","reason") if name in e}}
        # Excursion severity can select different 1/5 minute windows for
        # different instruments. Basket breadth instead uses one shared
        # exact current-minute open/close direction, never rounded percentages.
        if e["state"]!="unavailable":
            minute=next((w for w in e["windows"] if w["minutes"]==1 and w["state"]!="unavailable"),None)
            if minute is not None:
                reading.update(one_minute_close_direction=minute["close_direction"],
                               one_minute_bucket_ms=minute["last_ms"])
        by[scope].append(reading)
    available=lambda rows:sum(row["state"]!="unavailable" for row in rows)
    coverage={k:"observed" if rows and available(rows)==len(rows) else "partial" if available(rows)
              else "unavailable" for k,rows in by.items()}
    instruments=by["instrument"]
    breadth=dict(state="unavailable",expected=len(instruments),observed=available(instruments))
    if len(instruments)>=3 and breadth["observed"]==len(instruments):
        stamps={row.get("one_minute_bucket_ms") for row in instruments}
        directions=[row.get("one_minute_close_direction") for row in instruments]
        if (len(stamps)==1 and None not in stamps and
                all(v in ("down","up","flat") for v in directions)):
            breadth.update(state="observed_universe_only",falling=directions.count("down"),
                           rising=directions.count("up"),flat=directions.count("flat"),
                           basis="same_observed_current_minute_close_vs_open",bucket_start_ms=next(iter(stamps)))
        else:
            breadth["reason"]="misaligned_current_minute_buckets"
    coverage.update(breadth=breadth["state"],depth="unavailable",exchange_halt="unavailable",
                    account_exposure="unavailable")
    return dict(coverage=coverage,breadth=breadth,instruments=instruments,
                benchmarks=by["benchmark"],sectors=by["sector"],derivatives=by["derivatives"],
                execution_eligible=False,live_orders_enabled=False,policy="diagnostic_only")


def collect_owner_diagnostic_scopes(auth, connection, owner, *, now_ms=None,
                                    warning=DEFAULT_WARNING, critical=DEFAULT_CRITICAL):
    """Read existing server-pinned observation leases only, never create feeds.

    Expected provider and instrument come from the authenticated chart service,
    not a browser declaration. Revalidate the account under the workspace lock.
    No credentials, private account IDs or account exposure appear in output.
    CASH is a generic observation lane, not a verified equity/sector/benchmark
    classification; any available breadth is just the observed chart basket.
    """
    sessions=auth.chart_sessions
    def eligible():
        if getattr(sessions,"closed",False):return {}
        return {key:lease for key,lease in sessions.sessions.items()
                if key.owner==owner and key.provider=="groww" and key not in sessions.revoked
                and lease[2]==60 and lease[3] in ("bounded_diagnostic","market_window_observation")}
    def diagnostic_scope(lease):
        instrument=lease[1]
        return ("derivatives" if instrument[1]=="FNO" else "instrument",":".join(instrument))
    with sessions.lock:
        initial=eligible()
        leased=list(initial.items())
    # Registry allows at most four workers per owner today; defensive bound
    # still applies if configured differently. Never silently truncate evidence.
    if len(leased)>16:raise ValueError("diagnostic session limit exceeded")
    declared={};snapshots={};duplicates=set();excluded=0;members={}
    for key,lease in sorted(leased,key=lambda item:str(item[0].account)):
        revision,instrument,_,_=lease
        row=auth._chart_account(connection,owner,key.account)
        if row is None or auth.groww_sessions.revision(bytes(row["groww_session"] or row["envelope"]))!=revision:
            excluded+=1
            continue
        scope=diagnostic_scope(lease)
        members.setdefault(scope,[]).append((key,lease))
        if scope in declared:
            # Two account observations of one instrument are not independent
            # market breadth and cannot be combined by picking the latest.
            duplicates.add(scope);snapshots.pop(scope,None)
            continue
        declared[scope]=dict(instrument=tuple(instrument),source="groww_sdk_snapshot")
        snapshots[scope]=sessions.snapshot(key,revision,expected=lease)
    # Snapshot reads are independent and can take time. A previously
    # valid lease may be revoked/replaced before the rest of the basket
    # is collected. Revalidate exact objects (not equal tuples) under the
    # registry lock at one cutoff; never reread or admit a new lease.
    with sessions.lock:
        final=eligible()
        changed_initial={key for key,lease in leased if final.get(key) is not lease}
        added_or_replaced={key for key,lease in final.items() if initial.get(key) is not lease}
        changed_scopes={scope for scope,items in members.items()
                        if any(key in changed_initial or final.get(key) is not lease for key,lease in items)}
        # A newly added duplicate is also ambiguous; keeping the earlier
        # observation would silently choose one of two independent accounts.
        changed_scopes.update(scope for key in added_or_replaced
                              if (scope:=diagnostic_scope(final[key])) in declared)
        for scope in changed_scopes:snapshots.pop(scope,None)
        membership_changed=bool(changed_initial or added_or_replaced)
        clock=time_ns()//1000000 if now_ms is None else now_ms
    if declared:
        out=evaluate_verified_scopes(snapshots,declared,now_ms=clock,warning=warning,critical=critical)
        for lane in ("instruments","derivatives"):
            for reading in out[lane]:
                scope=("derivatives" if lane=="derivatives" else "instrument",reading["key"])
                if scope in changed_scopes:
                    reading["reason"]="lease_changed_during_collection"
                elif scope in duplicates:
                    reading["reason"]="duplicate_account_observation"
        if membership_changed:
            # Keep the originally declared denominator and observed count,
            # but do not present a complete basket vote across memberships.
            out["breadth"]=dict(state="unavailable",expected=out["breadth"]["expected"],
                                observed=out["breadth"]["observed"],reason="lease_membership_changed_during_collection")
            out["coverage"]["breadth"]="unavailable"
    else:
        out=dict(coverage={k:"unavailable" for k in ("benchmark","sector","instrument","derivatives",
                    "breadth","depth","exchange_halt","account_exposure")},
                 breadth=dict(state="unavailable",expected=0,observed=0),instruments=[],benchmarks=[],
                 sectors=[],derivatives=[],execution_eligible=False,live_orders_enabled=False,
                 policy="diagnostic_only")
    return dict(out,declared_count=len(declared),excluded_unverified=excluded,
                duplicate_bindings=len(duplicates),source_scope="owner_existing_chart_diagnostics",
                excluded_changed_leases=len(changed_initial),lease_membership_changed=membership_changed,
                lease_revalidated_at_ms=clock,
                market_coverage_verified=False,breadth_scope="observed_cash_chart_basket_only")


def diagnostic_event_id(scope,kind,bucket,direction,state):
    """Never publish local instrument alerts into the legacy owner-wide gate."""
    return "stress_diagnostic:"+kind+":"+scope+":"+str(bucket)+":"+direction+":"+state


def additional_alerts(evidence):
    """Supplement the primary excursion without authorizing execution."""
    if evidence.get("state") not in ("normal","warning","critical"):
        return []
    best={}
    for window in evidence.get("windows",[]):
        for direction in ("up","down"):
            state=window.get(direction+"_state")
            if state not in ("warning","critical"):continue
            item=dict(kind="observed_excursion",direction=direction,state=state,
                      return_pct=window[direction+"_pct"],last_ms=window["last_ms"],
                      minutes=window["minutes"])
            previous=best.get(direction)
            # Display percentages are rounded to four places; two windows
            # can straddle a threshold yet display the same move. Preserve
            # the evaluator's unrounded severity before comparing magnitudes.
            rank=lambda a:(a["state"]=="critical",abs(Decimal(a["return_pct"])))
            if previous is None or rank(item)>rank(previous):
                best[direction]=item
    primary=evidence.get("direction")
    alerts=[v for k,v in best.items() if k!=primary or v["state"]!=evidence.get("state")]
    gap=evidence.get("observed_gap",{})
    if gap.get("state") in ("warning","critical"):
        alerts.append(dict(kind="observed_opening_gap",direction=gap["direction"],
                           state=gap["state"],return_pct=gap["return_pct"],
                           last_ms=gap["current_ms"],minutes=1))
    return alerts


def replay(rows,**kwargs):
    """Bounded archive replay. Never use it to announce a current crash."""
    if not isinstance(rows,(list,tuple)):
        raise ValueError("invalid replay observations")
    samples=list(rows[-480:]);events=[];diagnostics=[];counts={"normal":0,"warning":0,"critical":0,"unavailable":0}
    for i in range(len(samples)):
        r=evaluate(samples[max(0,i-4):i+1],**kwargs)
        counts[r["state"]]+=1
        diagnostics.extend(additional_alerts(r))
        if r["state"] in ("warning","critical"):
            events.append({k:r[k] for k in ("state","direction","return_pct","minutes","last_ms")})
    return dict(samples=len(samples),counts=counts,events=events[-50:],diagnostic_events=diagnostics[-50:],live=False,
                coverage_verified=False,execution_eligible=False,policy="historical_replay_only")

class StressObserver:
    """One existing scoped chart per cycle, no new subscriptions or order calls."""
    def __init__(self,auth,*,warning=DEFAULT_WARNING,critical=DEFAULT_CRITICAL,interval=3,retained_index_alerts=False):
        if type(interval) is not int or not 2<=interval<=30:raise ValueError("invalid interval")
        self.auth=auth;self.warning,self.critical=policy(warning,critical);self.interval=interval
        self.stop=Event();self.thread=None;self.cursor=0
        from .stress_health import StressHeartbeat
        self._heartbeat=StressHeartbeat(interval)
        if type(retained_index_alerts) is not bool:raise ValueError("invalid retained alert opt-in")
        self.retained_index_alerts=None
        if retained_index_alerts:
            from .retained_index_alerts import RetainedIndexAlerts
            self.retained_index_alerts=RetainedIndexAlerts(auth,self.warning,self.critical)

    def cycle(self):
        retained_unavailable=False
        if self.retained_index_alerts is not None:
            try:self.retained_index_alerts.cycle()
            except Exception:
                retained_unavailable=True
                LOG.warning("Retained index stress alerts unavailable")
        self._observe_charts()
        # Completion is process progress only. It does not certify a source
        # or a notice; retain the explicit partial failure if known.
        return "partial" if retained_unavailable else "completed"

    def _observe_charts(self):
        sessions=self.auth.chart_sessions
        with sessions.lock:
            if sessions.closed:return
            keys=[key for key,lease in sessions.sessions.items()
                  if key.provider=="groww" and key not in sessions.revoked
                  and lease[2]==60 and lease[3] in ("bounded_diagnostic","market_window_observation")]
            if not keys:return
            key=keys[self.cursor%len(keys)];self.cursor+=1
            lease=sessions.sessions[key]
        revision,instrument,interval,mode=lease
        # Only existing approved Groww diagnostic leases. Run-bound and
        # foreign-provider observations cannot enter this notification lane.
        with self.auth.paper_worker_workspace(key.owner) as c:
            row=self.auth._chart_account(c,key.owner,key.account)
            if row is None:return
            if self.auth.groww_sessions.revision(bytes(row["groww_session"] or row["envelope"]))!=revision:return
            snapshot=sessions.snapshot(key,revision,expected=lease)
            if not isinstance(snapshot,dict) or snapshot.get("mode")!=mode:return
            evidence=evaluate_snapshot(snapshot,expected_instrument=instrument,now_ms=time_ns()//1000000,
                                       warning=self.warning,critical=self.critical)
            if (evidence["state"] not in ("normal","warning","critical") or
                    evidence.get("observation_source")!="groww_sdk_snapshot"):return
            scope=sha256(repr((key.owner,key.account,instrument,revision)).encode()).hexdigest()
            alerts=additional_alerts(evidence)
            if evidence["state"] in ("warning","critical"):
                alerts.insert(0,dict(kind="primary",**{k:evidence[k] for k in
                    ("direction","state","return_pct","minutes","last_ms")}))
            if not alerts:return
            # Snapshot validity is checked under its own registry lock, then
            # the exact lease and time fence again at the write boundary.
            # Hold it only for the bounded informational insert set.
            with sessions.lock:
                if (sessions.closed or key in sessions.revoked or
                        sessions.sessions.get(key) is not lease):return
                now=time_ns()//1000000
                for alert in alerts:
                    if not -2000<=now-alert["last_ms"]<MINUTE+2000:return
                    bucket=alert["last_ms"]//300000
                    eid=diagnostic_event_id(scope,alert["kind"],bucket,alert["direction"],alert["state"])
                    threshold=evidence["critical_pct"] if alert["state"]=="critical" else evidence["warning_pct"]
                    msg=("Observed "+" ".join(instrument)+" "+alert["direction"]+" "+alert["kind"]+": "+
                         alert["return_pct"]+"% / "+str(alert["minutes"])+" minute bucket(s); threshold "+
                         threshold+"%; observation "+str(alert["last_ms"])+" ms UTC. Groww diagnostic; "+
                         "alert only, market-wide and account exposure unverified.")
                    c.execute(text("""INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,message)
                        VALUES(:u,:e,'market',:s,'informational',:m) ON CONFLICT DO NOTHING"""),
                        dict(u=key.owner,e=eid,s=alert["state"],m=msg))

    def health(self):
        return self._heartbeat.snapshot(self.thread,stop_requested=self.stop.is_set())

    def _supervised_cycle(self):
        if self.stop.is_set() or not self._heartbeat.begin():return
        try:outcome=self.cycle()
        except Exception:
            LOG.warning("Market stress observation unavailable")
            outcome="unavailable"
        self._heartbeat.finish(outcome)

    def _loop(self):
        while not self.stop.is_set():
            self._supervised_cycle()
            self.stop.wait(self.interval)

    def start(self):
        if self.thread is not None or self.stop.is_set():raise ValueError("observer already used")
        self._heartbeat.launched()
        self.thread=Thread(target=self._loop,name="gb-market-stress-observer",daemon=True);self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread is not None:self.thread.join()
