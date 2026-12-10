"""Live run diagnostics: explicit recipient grants, no delegated execution authority.

Only this service's fixed projection crosses owner scope. No raw snapshot,
broker credentials, account IDs, private strategy configuration or arbitrary
owner-supplied SQL. A viewer never starts/stops a feed or an execution worker.
"""
import hashlib
import secrets
from decimal import Decimal,InvalidOperation
from uuid import uuid4
from sqlalchemy import text
from desk_auth import Denied,username
from .shared import q,uid

ACTIVE="s.revoked_at IS NULL AND s.expires_at>clock_timestamp()"

def _digest(code):
    if not isinstance(code,str) or len(code)!=32 or not code.isascii() or not code.isdigit() or code[0]=="0":
        raise Denied("invalid_run_code")
    return hashlib.sha256(code.encode("ascii")).digest()

def _grant(c,viewer,share):
    row=q(c,f"""SELECT s.share_id,s.owner_id,s.run_id,s.expires_at
        FROM gb_private.run_diagnostic_shares s JOIN gb_private.run_diagnostic_imports i
          ON i.share_id=s.share_id AND i.recipient_id=s.recipient_id
        WHERE s.share_id=:s AND s.recipient_id=:u AND {ACTIVE}""",s=share,u=viewer).mappings().first()
    if row is None:raise Denied("not_found")
    return dict(row)

def _metadata(row):
    return {"share_id":str(row["share_id"]),"run_id":str(row["run_id"]),
            "expires_at":row["expires_at"].isoformat(),"permission":"read_only"}

def _fields(row,names):
    return {k:row[k] for k in names if k in row}

def _candle(row,interval):
    """Validate existing Decimal-string OHLC without exposing feed IDs."""
    if not isinstance(row,dict):return None
    start=row.get("start_ms")
    if type(start) is not int or start<946684800000 or start%interval:return None
    values={}
    for key in ("open","high","low","close"):
        raw=row.get(key)
        if type(raw) not in (int,float,str) or len(str(raw))>40:return None
        try:price=Decimal(str(raw))
        except InvalidOperation:return None
        if not price.is_finite() or not 0<price<=1000000000 or price.as_tuple().exponent<-12:return None
        values[key]=price
    if values["low"]>min(values["open"],values["close"]) or values["high"]<max(values["open"],values["close"]):return None
    return {"start_ms":start,**{k:str(v) for k,v in values.items()},
            "interval_ms":interval,"volume":None,"complete":False,"continuity_verified":False}

def _bars(chart):
    if not isinstance(chart,dict) or not isinstance(chart.get("closed"),list):return []
    result=[]
    for raw in chart["closed"][-400:]:
        bar=_candle(raw,60000)
        if bar is not None and (not result or bar["start_ms"]>result[-1]["start_ms"]):
            result.append(bar)
    return result


_DISPATCH={"not_claimed","unknown","acknowledged"}
_CANCEL={"not_requested","unknown","acknowledged","filled_confirmed","cancelled_confirmed","rejected_confirmed"}


def _public_status(value, allowed):
    return value if isinstance(value,str) and value in allowed else "unavailable"


def _public_gross(value):
    if type(value) not in (str,int,float) or len(str(value))>48:
        return None
    try:
        number=Decimal(str(value))
    except InvalidOperation:
        return None
    if not number.is_finite() or abs(number)>Decimal("1e20") or number.as_tuple().exponent<-8:
        return None
    return format(number,"f")


def shared_run_monitor(evidence,stop_requested):
    """Recipient-safe observed run summary; no account-wide or net P&L inference."""
    legs=evidence["legs"]
    pending=len(evidence["pending_bindings"])
    counts={}
    for status in evidence["dispatch_states"].values():
        status=_public_status(status,_DISPATCH)
        counts[status]=counts.get(status,0)+1
    cancels={}
    for receipt in evidence.get("cancel_states",{}).values():
        status=_public_status(receipt.get("state") if isinstance(receipt,dict) else None,_CANCEL)
        cancels[status]=cancels.get(status,0)+1
    observed=bool(legs) and evidence.get("state")!="awaiting_reconciliation"
    gross=_public_gross(evidence.get("realized_gross")) if observed else None
    pnl_state="unavailable" if gross is None else "partial" if pending else "observed_gross"
    return {
        "orders":{"recorded_attempts":evidence["recorded_attempts"],
                  "pending_reconciliation":pending,"dispatch_counts":counts,"cancel_counts":cancels},
        "positions":{"state":"unavailable" if not observed else "partial" if pending else "observed_run_only",
                     "open_legs":sum(l["remaining_quantity"]>0 for l in legs) if observed else None,
                     "account_scope_complete":evidence.get("complete_account_position") is True},
        "pnl":{"state":pnl_state,"realized_gross":gross,
               "unrealized":None,"net":None,"fees_included":evidence.get("fees_included") is True},
        "reconciliation":{"state":"pending" if pending else "unavailable" if not observed else "observed_run_only"},
        "broker_errors":{"state":"unavailable"},"latency":{"state":"unavailable"},
        "emergency":{"stop_requested":stop_requested is True,
                     "worker_acknowledged":None,"account_latch":"unavailable"},
        "execution_eligible":False
    }


class RunDiagnosticsMixin:
    def create_run_share(self,token,b):
        run_id=uid(b["run_id"]);name=username(b["recipient"])
        # Resolve the recipient under the existing authenticated identity lock.
        with self.identity.transaction() as identity:
            actor=self.principal(identity,token)
            recipient=identity.execute(text("""SELECT uid FROM gb_identity.users
                WHERE username=:n AND active FOR SHARE"""),{"n":name}).scalar()
            if recipient is None or recipient==actor["uid"]:raise Denied("not_found")
            with self.workspaces.workspace(actor["uid"]) as c:
                if not q(c,"""SELECT 1 FROM gb_private.strategy_runs
                   WHERE owner_id=:u AND run_id=:r AND execution_mode='live'""",
                   u=actor["uid"],r=run_id).scalar():raise Denied("not_found")
                # Serialize grant allocation for this owner. At most 32 active grants.
                q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:k,0))",k="run-share:"+str(actor["uid"]))
                count=q(c,f"SELECT count(*) FROM gb_private.run_diagnostic_shares s WHERE s.owner_id=:u AND {ACTIVE}",
                        u=actor["uid"]).scalar_one()
                if count>=32:raise Denied("run_share_capacity")
                for _ in range(5):
                    code=str(10**31+secrets.randbelow(9*10**31))
                    row=q(c,"""INSERT INTO gb_private.run_diagnostic_shares
                       (share_id,owner_id,run_id,recipient_id,code_digest,expires_at)
                       VALUES(:s,:u,:r,:v,:h,statement_timestamp()+interval '23 hours 59 minutes')
                       ON CONFLICT DO NOTHING RETURNING share_id,run_id,expires_at""",
                       s=uuid4(),u=actor["uid"],r=run_id,v=recipient,h=_digest(code)).mappings().first()
                    if row is not None:return {**_metadata(row),"code":code,"recipient":name}
                raise Denied("run_code_unavailable")

    def list_run_shares(self,token):
        with self.workspace(token) as (c,owner):
            outgoing=q(c,f"""SELECT s.share_id,s.run_id,s.expires_at FROM gb_private.run_diagnostic_shares s
                WHERE s.owner_id=:u AND {ACTIVE} ORDER BY s.created_at DESC LIMIT 32""",u=owner).mappings().all()
            incoming=q(c,f"""SELECT s.share_id,s.run_id,s.expires_at FROM gb_private.run_diagnostic_shares s
                JOIN gb_private.run_diagnostic_imports i ON i.share_id=s.share_id AND i.recipient_id=s.recipient_id
                WHERE s.recipient_id=:u AND {ACTIVE} ORDER BY i.imported_at DESC LIMIT 100""",u=owner).mappings().all()
            return {"outgoing":[_metadata(x) for x in outgoing],"incoming":[_metadata(x) for x in incoming]}

    def import_run_share(self,token,b):
        digest=_digest(b["code"])
        with self.workspace(token) as (c,viewer):
            row=q(c,f"""SELECT s.share_id,s.run_id,s.expires_at FROM gb_private.run_diagnostic_shares s
                WHERE s.code_digest=:h AND s.recipient_id=:u AND {ACTIVE}""",h=digest,u=viewer).mappings().first()
            if row is None:raise Denied("not_found")
            q(c,"""INSERT INTO gb_private.run_diagnostic_imports(share_id,recipient_id)
                VALUES(:s,:u) ON CONFLICT DO NOTHING""",s=row["share_id"],u=viewer)
            return _metadata(row)

    def revoke_run_share(self,token,b):
        share=uid(b["share_id"])
        with self.workspace(token) as (c,owner):
            changed=q(c,"""UPDATE gb_private.run_diagnostic_shares SET revoked_at=clock_timestamp()
                WHERE share_id=:s AND owner_id=:u AND revoked_at IS NULL RETURNING share_id""",
                s=share,u=owner).scalar()
            if changed is None:raise Denied("not_found")
            return {"share_id":str(share),"revoked":True}

    def read_shared_run(self,token,b):
        share=uid(b["share_id"])
        with self.workspace(token) as (c,viewer):
            grant=_grant(c,viewer,share)
        owner,run=grant["owner_id"],grant["run_id"]
        # Both UUIDs come ONLY from the recipient-bound DB grant, never the request.
        # This trusted owner transaction performs a fixed read projection only.
        with self.paper_worker_workspace(owner) as c:
            row=q(c,"""SELECT strategy_id,strategy_revision,execution_mode,instrument,status,
                version,updated_at,stop_requested,snapshot->>'session_day' AS session_day
                FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r AND execution_mode='live'""",
                u=owner,r=run).mappings().first()
            if row is None:raise Denied("not_found")
            from pg_paper_checkpoints import read_chart
            chart=read_chart(c,owner,run)
            evidence=chart["execution_evidence"]
            markers=[_fields(x,("kind","time_ms","contract_label","quantity","premium","source"))
                     for x in chart["markers"]]
            legs=[]
            for leg in evidence["legs"]:
                item=_fields(leg,("entry_side","entry_quantity","remaining_quantity","closed_quantity",
                                  "remaining_cost","realized_gross","average_entry_price","state"))
                item["exit_attempts"]=[_fields(a,("event_index","state","requested_quantity","filled_quantity",
                    "unfilled_requested_quantity","average_fill_price","observation_version","terminal",
                    "target_tag","target_quantity")) for a in leg.get("exit_attempts",[])]
                item["contract"]=_fields(leg["contract_identity"],("exchange","trading_symbol","expiry","lot_size","strike","option_type"))
                legs.append(item)
            strategy=q(c,"""SELECT name,code,settings FROM gb_private.strategy_library
                WHERE owner_id=:u AND strategy_id=:s AND revision_hash=:h AND is_public""",
                u=owner,s=row["strategy_id"],h=row["strategy_revision"]).mappings().first()
            allowed=getattr(self,"diagnostic_feed_sharing_authorized",False) is True
            feed={"state":"unavailable","bars":[],"current":None,"last_observed_second":None,
                  "market_data_authorized":allowed}
            try:
                key,rev,*_=self._run_observation_scope(c,owner,run)
                current=self.chart_sessions.snapshot(key,rev)
                # No viewer-initiated broker I/O, and no redistribution of private
                # market data unless the deployment has separately authorized it.
                cached=current.get("chart")
                feed["state"]=current["state"]
                if allowed and isinstance(cached,dict):
                    feed["bars"]=_bars(cached)
                    partial=_candle(cached.get("current"),60000)
                    if partial is not None and (not feed["bars"] or partial["start_ms"]>feed["bars"][-1]["start_ms"]):
                        feed["current"]=partial
                    feed["last_observed_second"]=_candle(cached.get("last_observed_second"),1000)
            except (Denied,ValueError,KeyError):
                pass
            feed["data_state"]="not_authorized" if not allowed else ("observed" if feed["bars"] or feed["current"] else "unavailable")
            result={**_metadata(grant),"execution_mode":"live","instrument":row["instrument"],
                    "status":row["status"],"checkpoint_version":row["version"],
                    "updated_at":row["updated_at"].isoformat(),"session_day":row["session_day"],
                    "stop_requested":row["stop_requested"],"worker_liveness":evidence["worker_liveness"],
                    "execution":{**_fields(evidence,("source","state","recorded_attempts","fees_included")),
                                 "realized_gross":_public_gross(evidence.get("realized_gross")),
                                 "pending_count":len(evidence["pending_bindings"]),"legs":legs,
                                 "dispatch_states":[_public_status(x,_DISPATCH) for x in evidence["dispatch_states"].values()]},
                    "monitor":shared_run_monitor(evidence,row["stop_requested"]),
                    "markers":markers,"markers_truncated":chart["markers_truncated"],
                    "signals":{"state":"unavailable","items":[]},
                    "feed":feed,"strategy":dict(strategy) if strategy is not None else None,
                    "execution_eligible":False,"live_orders_enabled":False}
        # Revalidate after reading; revocation, expiry, logout or recipient changes
        # cannot return new evidence on a stale authorization.
        with self.workspace(token) as (c,after):
            if after!=viewer or _grant(c,viewer,share)!=grant:raise Denied("not_found")
        return result
