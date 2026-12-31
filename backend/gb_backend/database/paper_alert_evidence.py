"""Owner-bound stored Paper P&L alert evidence; no broker or execution authority."""
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal,DecimalException
from uuid import UUID
import re
from sqlalchemy import text
from desk_auth import Denied
from gb_backend.ai.research_evidence import canonical
from gb_backend.strategy.pg_paper_checkpoints import checkpoint_chart
from gb_backend.execution.strategy_model_orders import verify_model_checkpoint

HASH=re.compile(r"[a-f0-9]{64}")
KINDS=("gte","lte")
SOURCE="persisted_paper_model_ledger"
PINS=("run_id","strategy_id","saved_strategy_revision","engine_settings_sha256","dataset_sha256")
KEYS={"timeframe",*PINS,"operator","threshold"}

def _id(value):
    return isinstance(value,str) and str(UUID(value))==value

def _threshold(value):
    if type(value) not in (str,int,float):raise ValueError("invalid model threshold")
    v=Decimal(str(value))
    if not v.is_finite() or abs(v)>Decimal("1000000000000") or v!=v.quantize(Decimal(".01")):
        raise ValueError("invalid model threshold")
    return format(v.quantize(Decimal(".01")),"f")

def eligible(criteria):
    try:
        return (set(criteria)==KEYS and criteria["timeframe"]=="paper_run"
                and _id(criteria["run_id"]) and _id(criteria["strategy_id"])
                and all(HASH.fullmatch(criteria[k]) for k in PINS[2:])
                and criteria["operator"] in KINDS and _threshold(criteria["threshold"])==criteria["threshold"])
    except (ValueError,TypeError,KeyError,DecimalException,AttributeError):return False

def _read(c,owner,run_id,now):
    """Verify real stored synthetic orders and exact persisted model totals.

    A share lock fences the checkpoint version while the existing verify-only
    ledger reader takes the same owner lock order as the Paper save. It cannot
    insert a missing model intent/fill. No credentials, transport or live route.
    """
    row=c.execute(text("""SELECT snapshot,execution_mode,instrument,route_binding,status,version,
             strategy_id,strategy_revision,dataset_digest,updated_at
        FROM gb_private.strategy_runs WHERE owner_id=:u AND run_id=:r AND execution_mode='paper' FOR SHARE"""),
        dict(u=owner,r=run_id)).mappings().first()
    if row is None:raise Denied("not_found")
    snapshot=row["snapshot"];ev=snapshot["execution_evidence"];route=row["route_binding"]
    if (snapshot.get("execution_mode")!="paper" or snapshot.get("execution_eligible") is not False
            or snapshot.get("live_orders_enabled") is not False or snapshot.get("id")!=str(run_id)
            or snapshot.get("feed_binding",{}).get("owner")!=str(owner)
            or snapshot.get("feed_binding",{}).get("route")!=route
            or snapshot.get("inst")!=row["instrument"] or snapshot.get("status")!=row["status"]
            or snapshot.get("replay_data_sha256")!=row["dataset_digest"]
            or not HASH.fullmatch(row["dataset_digest"]) or row["updated_at"]>now
            or type(row["version"]) is not int or row["version"]<=0
            or ev.get("source")!="paper_model_ledger" or ev.get("synthetic_only") is not True
            or ev.get("live_orders_enabled") is not False or type(ev.get("committed_orders")) is not int
            or not 1<=ev["committed_orders"]<=1000):
        raise ValueError("unverified Paper ledger")
    # Contract definitions reconstructed only from this run's authorized
    # persisted model intents. The canonical verifier checks each exact
    # contract, phase, request ID, simulated fill, remaining position and
    # summary against the stored snapshot; no guessed provider/member data.
    contracts=c.execute(text("""SELECT DISTINCT contract_identity FROM gb_private.order_intents
        WHERE owner_id=:u AND strategy_run_id=:r LIMIT 1001"""),dict(u=owner,r=run_id)).scalars().all()
    if not contracts or len(contracts)>1000:raise ValueError("model contract evidence unavailable")
    exchanges={x["exchange"] for x in contracts}
    if len(exchanges)!=1 or next(iter(exchanges)) not in ("NSE","BSE"):raise ValueError("model exchange unavailable")
    required=("groww_symbol","exchange_token","expiry","option_type","strike","lot_size","tick_size")
    catalog=[{k:x[k] for k in required} for x in contracts]
    verified=verify_model_checkpoint(c,owner,run_id,UUID(route["execution_account_id"]),snapshot,catalog,next(iter(exchanges)))
    if verified!=ev:raise ValueError("model ledger mismatch")
    chart=checkpoint_chart(row,run_id);receipt=chart["paper_receipt"]
    minute=receipt.get("observed_minute")
    if (chart["marker_source"]!="paper_model_ledger" or chart["execution_mode"]!="paper"
            or chart["markers_truncated"] or receipt.get("state")!="reconciled_model_receipt"
            or receipt.get("synthetic_only") is not True or receipt.get("execution_eligible") is not False
            or receipt.get("live_orders_enabled") is not False or type(minute) is not int or minute<=0
            or minute!=snapshot.get("now")):raise ValueError("unreconciled model receipt")
    day=date(1970,1,1)+timedelta(days=minute//1440)
    ist=timezone(timedelta(hours=5,minutes=30))
    observed=datetime.combine(day,datetime.min.time(),tzinfo=ist)+timedelta(minutes=minute%1440)
    if observed>now:raise ValueError("future model checkpoint")
    pins=dict(run_id=str(run_id),strategy_id=receipt["strategy_id"],saved_strategy_revision=receipt["saved_strategy_revision"],
              engine_settings_sha256=receipt["engine_settings_sha256"],dataset_sha256=row["dataset_digest"])
    return dict(pins=pins,version=row["version"],model_day=day.isoformat(),observed_minute=observed.isoformat(),
                model_minute=minute,checkpoint_status=row["status"],updated_at=row["updated_at"].isoformat(),
                checkpoint_receipt_sha256=canonical(receipt)[1],ledger_sha256=canonical(ev)[1],
                committed_orders=ev["committed_orders"],total_pnl=_threshold(receipt["total_pnl"]),
                closed_trade_pnl=_threshold(receipt["closed_trade_pnl"]),open_trade_mtm=_threshold(receipt["open_trade_mtm"]))

def rule_definition(c,owner,body,now):
    if (not isinstance(body,dict) or set(body)!={"name","run_id","operator","threshold","timeframe"}
            or body["timeframe"]!="paper_run" or not _id(body["run_id"]) or body["operator"] not in KINDS
            or not isinstance(body["name"],str) or not 1<=len(body["name"].strip())<=100
            or any(ord(x)<32 for x in body["name"])):raise ValueError("invalid Paper alert rule")
    value=_threshold(body["threshold"])
    evidence=_read(c,owner,UUID(body["run_id"]),now)
    criteria=dict(evidence["pins"],timeframe="paper_run",operator=body["operator"],threshold=value)
    if not eligible(criteria):raise ValueError("invalid Paper alert binding")
    return body["name"].strip(),criteria

def unavailable(criteria):
    return dict(state="unavailable",reason="reconciled_paper_model_unavailable",source=SOURCE,timeframe="paper_run",
                criteria_sha256=canonical(criteria)[1],**{k:criteria[k] for k in PINS},
                observed_day=None,observed_minute=None,model_day=None,items=[],synthetic_only=True,
                live=False,execution_eligible=False,live_orders_enabled=False)

def evaluate_evidence(criteria,evidence):
    result=unavailable(criteria)
    try:
        if not eligible(criteria) or evidence["pins"]!={k:criteria[k] for k in PINS}:return result
        value=Decimal(evidence["total_pnl"]);threshold=Decimal(criteria["threshold"])
        matched=value>=threshold if criteria["operator"]=="gte" else value<=threshold
        result.update(state="match" if matched else "no_match",reason=None,
            observed_day=evidence["model_day"],observed_minute=evidence["observed_minute"],model_day=evidence["model_day"],
            **{k:v for k,v in evidence.items() if k not in ("pins","model_day","observed_minute","total_pnl")},
            items=[dict(state="match" if matched else "no_match",model_total_pnl=evidence["total_pnl"],
                        condition=dict(field="model_total_pnl",operator=criteria["operator"],threshold=criteria["threshold"],matched=matched))])
        return result
    except (ValueError,TypeError,KeyError,DecimalException):return result

def paper_receipt(c,owner,criteria,now):
    if not eligible(criteria):return unavailable(criteria)
    try:return evaluate_evidence(criteria,_read(c,owner,UUID(criteria["run_id"]),now))
    except (Denied,ValueError,TypeError,KeyError,AttributeError,DecimalException,OverflowError):return unavailable(criteria)
