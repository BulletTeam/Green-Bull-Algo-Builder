"""Explicitly enabled saved-scan alerts on retained daily, weekly and equity minute observations.

No provider transports, no execution authority, no client-supplied evaluator
receipt. The bounded worker only publishes when the exact reviewed latest
completed equity session and every named symbol agree with the stored page.
"""
from datetime import date, datetime, timedelta, timezone
from threading import Event, Lock, Thread
from zoneinfo import ZoneInfo
import json, logging, re, uuid

from sqlalchemy import text
from gb_backend.ai.research_evidence import canonical
from gb_backend.market_data.chart_sessions import reviewed_calendar_day
from gb_backend.database.market_inspector import calendar_rows
from desk_auth import Denied

IST=ZoneInfo("Asia/Kolkata")
LOG=logging.getLogger(__name__)
MAX_SYMBOLS=8
MAX_RULES=4
INTERVAL=900
OWNER_PAGE=8

def q(c,s,**p):return c.execute(text(s),p)
def _lock(c,owner):
    q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:u,710286211))",u=str(owner))
def _scope(c,owner,ident):
    return q(c,"""SELECT name,digest,criteria,archived_at FROM gb_private.saved_scans
        WHERE owner_id=:u AND scan_id=:i FOR SHARE""",u=owner,i=ident).mappings().first()
def _digest(row):return canonical({"name":row["name"],"criteria":row["criteria"]})[1]

def eligible(criteria):
    if isinstance(criteria,dict) and criteria.get("timeframe")=="paper_run":
        from .paper_alert_evidence import eligible as paper_eligible
        return paper_eligible(criteria)
    return (isinstance(criteria,dict) and criteria.get("as_of") is None
            and isinstance(criteria.get("symbols"),list)
            and 1<=len(criteria["symbols"])<=MAX_SYMBOLS
            and criteria.get("exchange") in ("NSE","BSE")
            and (criteria.get("timeframe","daily")=="daily"
                 or criteria.get("timeframe")=="weekly" and _explicit_condition(criteria)
                 or criteria.get("timeframe")=="intraday" and _explicit_condition(criteria)
                    and _intraday_condition(criteria)))

def _public(r):
    return dict(scan_id=str(r["scan_id"]),digest=r["digest"],enabled=r["enabled"],
                revision=r["revision"],checked_at=r["checked_at"].isoformat() if r["checked_at"] else None,
                latest=r["latest"])

def list_alerts(auth,token):
    with auth.workspace(token) as (c,u):
        rows=q(c,"""SELECT a.* FROM gb_private.saved_scan_alerts a
            JOIN gb_private.saved_scans s USING(owner_id,scan_id)
            WHERE a.owner_id=:u AND s.archived_at IS NULL ORDER BY a.scan_id""",u=u).mappings().all()
    return dict(items=[_public(r) for r in rows],live=False,execution_eligible=False)

def set_alert(auth,token,body):
    if (not isinstance(body,dict) or set(body)!={"scan_id","digest","enabled"}
            or not isinstance(body["scan_id"],str) or not isinstance(body["digest"],str)
            or not re.fullmatch("[0-9a-f]{64}",body["digest"]) or type(body["enabled"]) is not bool):
        raise ValueError("invalid stored scan alert binding")
    ident=uuid.UUID(body["scan_id"]);enabled=body["enabled"];digest=body["digest"]
    with auth.workspace(token) as (c,u):
        _lock(c,u)
        return _set_locked(c,u,ident,digest,enabled)

def _set_locked(c,u,ident,digest,enabled):
    s=_scope(c,u,ident)
    if s is None or s["archived_at"] is not None:raise Denied("not_found")
    if s["digest"]!=digest or _digest(s)!=digest:raise ValueError("saved scan digest mismatch")
    if enabled and not eligible(s["criteria"]):raise ValueError("alert requires retained daily, weekly, equity minute or exact Paper model rule")
    old=q(c,"SELECT * FROM gb_private.saved_scan_alerts WHERE owner_id=:u AND scan_id=:i",u=u,i=ident).mappings().first()
    if old is not None and old["digest"]!=digest:raise ValueError("stored alert digest mismatch")
    if enabled and (old is None or not old["enabled"]):
        count=q(c,"""SELECT count(*) FROM gb_private.saved_scan_alerts a
            JOIN gb_private.saved_scans s USING(owner_id,scan_id)
            WHERE a.owner_id=:u AND a.enabled AND s.archived_at IS NULL""",u=u).scalar_one()
        if count>=MAX_RULES:raise ValueError("enabled alert limit reached")
    if old is None:
        if not enabled:return dict(scan_id=str(ident),digest=digest,enabled=False,revision=0,checked_at=None,latest=None)
        out=q(c,"""INSERT INTO gb_private.saved_scan_alerts(owner_id,scan_id,digest,enabled,revision)
            VALUES(:u,:i,:d,true,1) RETURNING *""",u=u,i=ident,d=digest).mappings().one()
    elif old["enabled"]==enabled:out=old
    else:
        out=q(c,"""UPDATE gb_private.saved_scan_alerts SET enabled=:e,revision=revision+1,
            updated_at=clock_timestamp(),checked_at=NULL,latest=NULL WHERE owner_id=:u AND scan_id=:i RETURNING *""",
            u=u,i=ident,e=enabled).mappings().one()
    return _public(out)

# Alert Center creates the very same saved-scan revision and alert binding.
# No second evaluator or store; all positive notices still pass evaluate_page.
ALERT_FIELDS=("close","open","high","low","volume","sma20","sma50","rsi14","atr14",
              "rsi","adx","macd","macd_signal","macd_hist","bb_upper","bb_mid","bb_lower")
ALERT_OPS=("gt","gte","lt","lte","eq","cross_above","cross_below")

def rule_definition(body):
    from gb_backend.ai.advanced_scan import validate,validate_universe
    keys={"name","exchange","symbol","field","operator","threshold","params"}
    if not isinstance(body,dict) or set(body) not in (keys,keys|{"timeframe"}):
        raise ValueError("invalid alert rule")
    timeframe=body.get("timeframe","daily")
    if timeframe not in ("daily","weekly","intraday"):raise ValueError("invalid alert timeframe")
    name=body["name"]
    if not isinstance(name,str) or not 1<=len(name.strip())<=100 or any(ord(x)<32 for x in name):
        raise ValueError("invalid alert name")
    symbol=validate_universe([body["symbol"]])[0]
    field=body["field"];params=body["params"]
    if not isinstance(field,str) or field not in ALERT_FIELDS or body["operator"] not in ALERT_OPS or not isinstance(params,dict):
        raise ValueError("invalid alert operand")
    if field in ("rsi","adx","macd","macd_signal","macd_hist","bb_upper","bb_mid","bb_lower"):
        left=dict(indicator=field,params=params,offset=0)
    else:
        if params:raise ValueError("fixed alert fields have no parameters")
        left=dict(field=field,offset=0)
    filters=validate(dict(left=left,op=body["operator"],right=dict(number=body["threshold"])))
    if body["exchange"] not in ("NSE","BSE"):raise ValueError("invalid exchange")
    criteria=dict(exchange=body["exchange"],as_of=None,timeframe=timeframe,symbols=[symbol],filters=filters)
    if timeframe=="intraday" and not _intraday_condition(criteria):raise ValueError("intraday price or volume only")
    return name.strip(),criteria

def _intraday_condition(criteria):
    from .intraday_alert_evidence import literal_condition
    return literal_condition(criteria)

def _explicit_condition(criteria):
    """A single supported comparator; other saved-scan expressions still work."""
    f=criteria.get("filters")
    if not isinstance(f,dict) or set(f)!={"left","op","right"} or f.get("op") not in ALERT_OPS:return False
    left,right=f["left"],f["right"]
    return (isinstance(left,dict) and left.get("offset")==0
            and (left.get("field") in ALERT_FIELDS or left.get("indicator") in ALERT_FIELDS)
            and isinstance(right,dict) and set(right)=={"number"}
            and len(criteria.get("symbols",[]))==1)

def create_rule(auth,token,body):
    from decimal import DecimalException
    with auth.workspace(token) as (c,u):
        _lock(c,u)
        try:
            if isinstance(body,dict) and body.get("timeframe")=="paper_run":
                from .paper_alert_evidence import rule_definition as paper_definition
                name,criteria=paper_definition(c,u,body,datetime.now(timezone.utc))
            else:name,criteria=rule_definition(body)
        except (ValueError,TypeError,KeyError,AttributeError,DecimalException,OverflowError):
            raise Denied("invalid_alert_definition") from None
        digest=canonical(dict(name=name,criteria=criteria))[1]
        q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:u,573418702))",u=str(u))
        s=q(c,"SELECT scan_id,archived_at FROM gb_private.saved_scans WHERE owner_id=:u AND digest=:d FOR SHARE",u=u,d=digest).mappings().first()
        if s is None:
            if q(c,"SELECT count(*) FROM gb_private.saved_scans WHERE owner_id=:u",u=u).scalar_one()>=100:
                raise Denied("scan_library_full")
            ident=uuid.uuid4()
            q(c,"""INSERT INTO gb_private.saved_scans(owner_id,scan_id,name,digest,criteria)
                VALUES(:u,:i,:n,:d,CAST(:criteria AS jsonb))""",u=u,i=ident,n=name,d=digest,criteria=json.dumps(criteria))
        else:
            if s["archived_at"] is not None:raise Denied("scan_revision_archived")
            ident=s["scan_id"]
        # Same transaction: no orphan scan if activation intersects the rule cap.
        try:result=_set_locked(c,u,ident,digest,True)
        except ValueError as exc:
            raise Denied("alert_rule_limit" if str(exc)=="enabled alert limit reached" else "alert_rule_binding_mismatch") from None
        return dict(result,name=name,criteria=criteria,live=False,execution_eligible=False)

def _verified_receipt(receipt,row,positive=False):
    if receipt is None:return None
    if (not isinstance(receipt,dict) or receipt.get("scan_id")!=str(row["scan_id"])
            or receipt.get("scan_digest")!=row["digest"] or receipt.get("live") is not False
            or receipt.get("execution_eligible") is not False
            or receipt.get("state") not in (("match",) if positive else ("match","no_match","unavailable"))
            or canonical({k:v for k,v in receipt.items() if k!="receipt_sha256"})[1]!=receipt.get("receipt_sha256")):
        raise Denied("alert_receipt_integrity")
    if (row["criteria"].get("timeframe")=="weekly" and
            (receipt.get("timeframe")!="weekly" or receipt.get("dedup_day")!=receipt.get("week_start"))):
        raise Denied("alert_receipt_integrity")
    if (row["criteria"].get("timeframe")=="intraday" and
            (receipt.get("timeframe")!="intraday" or receipt.get("interval_seconds")!=60
             or receipt.get("dedup_day")!=receipt.get("trade_day")
             or (receipt["state"]=="match" and receipt.get("observed_day")!=receipt.get("trade_day")))):
        raise Denied("alert_receipt_integrity")
    if row["criteria"].get("timeframe")=="paper_run":
        from .paper_alert_evidence import PINS,SOURCE
        if (receipt.get("timeframe")!="paper_run" or receipt.get("source")!=SOURCE
                or receipt.get("synthetic_only") is not True or receipt.get("live_orders_enabled") is not False
                or any(receipt.get(k)!=row["criteria"][k] for k in PINS)
                or receipt.get("dedup_day")!=receipt.get("model_day")
                or (receipt["state"]=="match" and receipt.get("observed_day")!=receipt.get("model_day"))):
            raise Denied("alert_receipt_integrity")
    return receipt

def configured_rules(auth,token):
    """Private immutable positive receipts; never replace them with a later evaluation."""
    with auth.workspace(token) as (c,u):
        rows=q(c,"""SELECT a.*,s.name,s.criteria,e.receipt AS positive_receipt
            FROM gb_private.saved_scan_alerts a JOIN gb_private.saved_scans s USING(owner_id,scan_id)
            LEFT JOIN LATERAL (SELECT receipt FROM gb_private.saved_scan_alert_receipts r
                WHERE r.owner_id=a.owner_id AND r.scan_id=a.scan_id ORDER BY trade_day DESC LIMIT 1) e ON true
            WHERE a.owner_id=:u AND s.archived_at IS NULL ORDER BY a.scan_id""",u=u).mappings().all()
    items=[]
    for r in rows:
        if _digest(r)!=r["digest"]:raise Denied("alert_definition_integrity")
        items.append(dict(_public(r),name=r["name"],criteria=r["criteria"],
                          latest=_verified_receipt(r["latest"],r),
                          positive_receipt=_verified_receipt(r["positive_receipt"],r,True)))
    return dict(items=items,live=False,execution_eligible=False)

def latest_completed(reader,exchange,now):
    """Conservative: scan excludes today; unknown intervening days abstain."""
    yesterday=now.astimezone(IST).date()-timedelta(days=1);first=yesterday-timedelta(days=6)
    with reader.transaction() as c:
        rows=calendar_rows(c,first.isoformat(),yesterday.isoformat())
    for offset in range(7):
        day=(yesterday-timedelta(days=offset)).isoformat()
        r=reviewed_calendar_day(rows,exchange+"_EQ",day)
        if r["status"]=="unknown" or not r.get("batch_digest"):return None
        if r["status"]=="open":return r
        if r["status"]!="closed":return None
    return None

def evaluate_page(criteria,page,calendar,now):
    """Fail closed if page identity, exact reviewed date or freshness incomplete."""
    receipt=dict(state="unavailable",source="stored_yahoo_daily",calendar=calendar,
                 criteria_sha256=canonical(criteria)[1],observed_day=None,items=[],live=False,execution_eligible=False)
    if calendar is None:return receipt
    day=calendar["trade_day"];receipt["observed_day"]=day
    if (page.get("criteria_sha256")!=receipt["criteria_sha256"] or page.get("criteria")!=criteria
            or page.get("source")!="stored_yahoo_daily" or page.get("live") is not False
            or page.get("execution_eligible") is not False or page.get("next") or page.get("missing_catalog_symbols")
            or not page.get("page_snapshot_atomic") or page.get("timeframe")!="daily"):
        return receipt
    items=page.get("items",[])
    if not isinstance(items,list) or len(items)!=len(criteria["symbols"]) or {x["symbol"] for x in items}!=set(criteria["symbols"]):
        return receipt
    if len({x["instrument_id"] for x in items})!=len(items):return receipt
    receipts=[]
    for item in items:
        if (item["exchange"]!=criteria["exchange"] or item["day"]!=day
                or item["state"] not in ("match","no_match") or not item.get("fetched_at")
                or not re.fullmatch("[0-9a-f]{64}",item["observation_sha256"])):
            return receipt
        try:fetched=datetime.fromisoformat(item["fetched_at"])
        except (TypeError,ValueError):return receipt
        if fetched.utcoffset() is None or fetched>now:return receipt
        # Intraday or same-day acquisitions before reviewed close are not
        # completed-session evidence. Overnight revisions remain explicit.
        close_minute=calendar["spans"][-1][1]
        close=datetime.combine(date.fromisoformat(day),datetime.min.time(),tzinfo=IST)+timedelta(minutes=close_minute)
        if fetched<close:return receipt
        record={k:item[k] for k in ("instrument_id","symbol","exchange","day","fetched_at","state","observation_sha256")}
        if _explicit_condition(criteria):
            conditions=item.get("conditions")
            # This is an internal evaluator response with one literal condition.
            # Retain exact values and operands for owner inspection, not just a match label.
            if (not isinstance(conditions,list) or len(conditions)!=1
                    or not isinstance(conditions[0],dict)
                    or conditions[0].get("left_operand")!=criteria["filters"]["left"]
                    or conditions[0].get("right_operand")!=criteria["filters"]["right"]
                    or conditions[0].get("op")!=criteria["filters"]["op"]
                    or conditions[0].get("matched") is not (item["state"]=="match")):
                return receipt
            record["conditions"]=conditions
        receipts.append(record)
    reported=page.get("evidence_sha256")
    if not isinstance(reported,str) or canonical({k:v for k,v in page.items() if k!="evidence_sha256"})[1]!=reported:return receipt
    receipt.update(state="match" if any(x["state"]=="match" for x in receipts) else "no_match",
                   items=receipts,page_sha256=reported)
    return receipt

class SavedScanAlertWorker:
    """One bounded owner-keyset sweep; opt-in rules, durable dedup after restart."""
    def __init__(self,auth,*,clock=None,interval=INTERVAL):
        if type(interval) is not int or not 60<=interval<=INTERVAL:raise ValueError("invalid alert interval")
        self.auth=auth;self.clock=clock or (lambda:datetime.now(timezone.utc));self.interval=interval
        self.stop=Event();self.lock=Lock();self.thread=None;self.after=None
    def cycle(self):
        if self.stop.is_set() or not self.lock.acquire(blocking=False):return
        try:
            now=self.clock()
            if not isinstance(now,datetime) or now.utcoffset() is None:raise ValueError("aware worker clock required")
            with self.auth.identity.transaction() as c:
                owners=q(c,"""SELECT uid FROM gb_identity.users WHERE active
                    AND (CAST(:after AS uuid) IS NULL OR uid>CAST(:after AS uuid))
                    ORDER BY uid LIMIT :lim""",after=self.after,lim=OWNER_PAGE).scalars().all()
            for owner in owners:
                if self.stop.is_set():return
                self.after=owner
                try:self._owner(owner,now)
                except Exception:LOG.warning("Stored scan alert owner cycle unavailable")
            if len(owners)<OWNER_PAGE:self.after=None
        finally:self.lock.release()
    def _owner(self,u,now):
        with self.auth.paper_worker_workspace(u) as c:
            rows=q(c,"""SELECT a.scan_id,a.digest,a.revision,a.checked_at,s.name,s.criteria
                FROM gb_private.saved_scan_alerts a JOIN gb_private.saved_scans s USING(owner_id,scan_id)
                WHERE a.owner_id=:u AND a.enabled AND s.archived_at IS NULL
                    AND (a.checked_at IS NULL OR a.checked_at<=:due)
                ORDER BY a.scan_id LIMIT :lim""",u=u,due=now-timedelta(seconds=INTERVAL),lim=MAX_RULES).mappings().all()
        for r in rows:
            if self.stop.is_set():return
            if not eligible(r["criteria"]) or _digest(r)!=r["digest"]:continue
            criteria=r["criteria"];weekly=criteria.get("timeframe")=="weekly";intraday=criteria.get("timeframe")=="intraday";paper=criteria.get("timeframe")=="paper_run"
            try:
                if weekly:
                    from gb_backend.ai.gb_ai_walkforward import MAX_HISTORY
                    from .weekly_alert_evidence import weekly_receipt
                    data=self.auth._stored_instrument_research({"symbol":criteria["symbols"][0],"exchange":criteria["exchange"]},
                        history_limit=MAX_HISTORY,today=now.astimezone(IST).date(),include_calendar=True)
                    receipt=weekly_receipt(criteria,data,now)
                elif intraday:
                    from .intraday_alert_evidence import read_equity_minutes,intraday_receipt
                    receipt=intraday_receipt(criteria,read_equity_minutes(self.auth.market_reader,criteria,now),now)
                elif paper:
                    from .paper_alert_evidence import paper_receipt
                    with self.auth.paper_worker_workspace(u) as c:receipt=paper_receipt(c,u,criteria,now)
                else:
                    calendar=latest_completed(self.auth.market_reader,criteria["exchange"],now)
                    page=self.auth._scan_page_public(criteria,None) if calendar else {}
                    receipt=evaluate_page(criteria,page,calendar,now)
            except Exception:
                if weekly:
                    from .weekly_alert_evidence import unavailable
                    receipt=unavailable(criteria,now)
                elif intraday:
                    from .intraday_alert_evidence import unavailable
                    receipt=unavailable(criteria,now)
                elif paper:
                    from .paper_alert_evidence import unavailable
                    receipt=unavailable(criteria)
                else:
                    receipt=dict(state="unavailable",source="stored_yahoo_daily",calendar=None,
                        criteria_sha256=canonical(criteria)[1],observed_day=None,items=[],live=False,execution_eligible=False)
            if not self.stop.is_set():self._publish(u,r,receipt,now)
    def _publish(self,u,r,receipt,now):
        ident=r["scan_id"];digest=r["digest"]
        receipt=dict(receipt,scan_id=str(ident),scan_digest=digest,checked_at=now.isoformat())
        if r["criteria"].get("timeframe")=="weekly":
            # Stable week identity, not the last observed day (calendar corrections may shift it).
            receipt["dedup_day"]=receipt["week_start"]
        elif r["criteria"].get("timeframe")=="intraday":receipt["dedup_day"]=receipt["trade_day"]
        elif r["criteria"].get("timeframe")=="paper_run":receipt["dedup_day"]=receipt["model_day"]
        receipt["receipt_sha256"]=canonical(receipt)[1]
        with self.auth.paper_worker_workspace(u) as c:
            _lock(c,u)
            s=_scope(c,u,ident)
            if s is None or s["archived_at"] is not None or s["digest"]!=digest or _digest(s)!=digest:return
            current=q(c,"SELECT * FROM gb_private.saved_scan_alerts WHERE owner_id=:u AND scan_id=:i FOR UPDATE",u=u,i=ident).mappings().first()
            if (current is None or not current["enabled"] or current["digest"]!=digest
                    or current["revision"]!=r["revision"] or current["checked_at"]!=r["checked_at"]):return
            raw=json.dumps(receipt)
            if receipt["state"]=="match":
                day=receipt["observed_day"];bucket=receipt.get("dedup_day",day)
                event="scan:"+canonical([str(ident),digest,bucket])[1]
                count=sum(x["state"]=="match" for x in receipt["items"])
                if receipt.get("timeframe")=="weekly":
                    message="Saved weekly scan "+s["name"]+": "+str(count)+" match(es) for week starting "+bucket+" (last reviewed session "+day+"; stored only)"
                elif receipt.get("timeframe")=="intraday":
                    message="Stored equity minute rule "+s["name"]+" matched at "+receipt["observed_minute"]+" (at most once per reviewed day; stored only)"
                elif receipt.get("timeframe")=="paper_run":
                    message="Stored Paper model P&L rule "+s["name"]+" matched on "+day+" (synthetic only; not a trade or strategy exit)"
                else:
                    message="Saved daily scan "+s["name"]+": "+str(count)+" match(es) on "+day+" (stored observations only)"
                q(c,"""INSERT INTO gb_private.notifications(owner_id,event_id,category,severity,execution_mode,message)
                    VALUES(:u,:e,'market','info','informational',:m) ON CONFLICT DO NOTHING""",u=u,e=event,m=message)
                q(c,"""INSERT INTO gb_private.saved_scan_alert_receipts(owner_id,scan_id,event_id,trade_day,receipt)
                    VALUES(:u,:i,:e,:d,CAST(:r AS jsonb)) ON CONFLICT DO NOTHING""",u=u,i=ident,e=event,d=bucket,r=raw)
            q(c,"""UPDATE gb_private.saved_scan_alerts SET checked_at=:n,latest=CAST(:r AS jsonb)
                WHERE owner_id=:u AND scan_id=:i""",u=u,i=ident,n=now,r=raw)
    def _loop(self):
        while not self.stop.is_set():
            try:self.cycle()
            except Exception:LOG.warning("Stored scan alert cycle unavailable")
            self.stop.wait(self.interval)
    def start(self):
        if self.thread is not None or self.stop.is_set():raise ValueError("alert worker already used")
        self.thread=Thread(target=self._loop,name="gb-saved-scan-alerts",daemon=True);self.thread.start()
    def close(self):
        self.stop.set()
        if self.thread is not None:self.thread.join()
