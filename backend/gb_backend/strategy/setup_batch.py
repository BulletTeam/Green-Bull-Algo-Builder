"""Explicit bounded batch of immutable saved revisions, never a universe substitution."""
from uuid import UUID
from gb_backend.ai.research_evidence import canonical
from gb_backend.ai.scan_receipts import seal_page
from .setup_scan import date_window
from .setup_context import context_window
from desk_auth import Denied

MAX_REVISIONS=8
MAX_ARCHIVE_DAYS=32
MAX_ROW_BYTES=1024*1024
MAX_BATCH_BYTES=4*1024*1024


def scope(body,today):
    if not isinstance(body,dict) or set(body)!={"items","start","end"} or not isinstance(body["items"],list) or not 1<=len(body["items"])<=MAX_REVISIONS:
        raise ValueError("choose one to eight exact saved revisions")
    start,end=date_window(body["start"],body["end"],today);seen=set();budget=0;requests=[]
    for item in body["items"]:
        required={"strategy_id","snapshot_hash"}
        if not isinstance(item,dict) or not required<=set(item)<=required|{"spot_source","context_start"}:
            raise ValueError("invalid explicit saved revision reference")
        ident=item["strategy_id"]
        try:
            if not isinstance(ident,str) or str(UUID(ident))!=ident:raise ValueError()
        except (TypeError,ValueError,AttributeError):raise ValueError("invalid saved revision identity") from None
        digest=item["snapshot_hash"]
        if not isinstance(digest,str) or len(digest)!=64 or any(c not in "0123456789abcdef" for c in digest) or ident in seen:
            raise ValueError("duplicate or invalid exact saved revision")
        seen.add(ident)
        if "spot_source" in item and item["spot_source"] not in ("legacy_gb_spot","upstox_spot"):
            raise ValueError("invalid selected spot archive")
        first=context_window(item["context_start"],start,end,today) if "context_start" in item else start
        budget+=(end-first).days+1
        requests.append(dict(item,start=start.isoformat(),end=end.isoformat()))
    if budget>MAX_ARCHIVE_DAYS:raise ValueError("batch archive calendar-day budget exceeded; reduce ranges or revisions")
    return requests


def unavailable(request,reason="revision_or_source_scope_unavailable"):
    return dict(request=request,state="unavailable",reason=reason,receipt=None,case_condition_occurrences=None,
                case_days_with_unknown_evidence=None,unknown_bars_observed=None)


def evaluate_row(request,run):
    try:r=run(request)
    except Denied:return unavailable(request)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,IndexError):
        return unavailable(request,"saved_setup_research_unavailable")
    if (not isinstance(r,dict) or r.get("strategy_id")!=request["strategy_id"] or r.get("snapshot_hash")!=request["snapshot_hash"] or
        r.get("start")!=request["start"] or r.get("end")!=request["end"] or r.get("execution_eligible") is not False or r.get("live") is not False or
        r!=seal_page(r)):
        return unavailable(request,"invalid_saved_setup_receipt")
    if "spot_source" in request and r.get("source")!=request["spot_source"] or request.get("context_start")!=r.get("context_start"):
        return unavailable(request,"invalid_saved_setup_source_scope")
    if len(canonical(r)[0].encode("utf-8"))>MAX_ROW_BYTES:
        return unavailable(request,"batch_receipt_size_limit_run_individually")
    try:
        cases=[c for day in r["days"] for c in day["cases"]]
        if any(type(c["matches"]) is not int or c["matches"]<0 or
               c["unknown_bars"] is not None and (type(c["unknown_bars"]) is not int or c["unknown_bars"]<0) for c in cases):
            return unavailable(request,"invalid_saved_setup_receipt")
        occurrences=sum(c["matches"] for c in cases)
        unknown_days=sum(c["unknown_bars"] is None or c["unknown_bars"]>0 for c in cases)
        unknown_bars=sum(c["unknown_bars"] or 0 for c in cases if c["unknown_bars"] is not None)
    except (TypeError,KeyError,ValueError):return unavailable(request,"invalid_saved_setup_receipt")
    return dict(request=request,state="receipt_available",reason=None,receipt=r,case_condition_occurrences=occurrences,
                case_days_with_unknown_evidence=unknown_days,unknown_bars_observed=unknown_bars)


def seal_batch(rows,start,end):
    # Keep exact row receipts intact. Never silently truncate evidence to meet
    # the response budget; report the affected revision unavailable instead.
    bounded=[];used=0
    for row in rows:
        size=len(canonical(row)[0].encode("utf-8"))
        if used+size>MAX_BATCH_BYTES-64*1024 and row["receipt"] is not None:
            row=unavailable(row["request"],"batch_receipt_size_limit_run_individually")
            size=len(canonical(row)[0].encode("utf-8"))
        used+=size;bounded.append(row)
    available=[r for r in bounded if r["state"]=="receipt_available"]
    return seal_page(dict(scope="explicit_saved_setup_revision_batch",start=start,end=end,rows=bounded,
      selected_revisions=len(bounded),receipt_available_revisions=len(available),unavailable_revisions=len(bounded)-len(available),
      case_condition_occurrences=sum(r["case_condition_occurrences"] for r in available),
      case_days_with_unknown_evidence=sum(r["case_days_with_unknown_evidence"] for r in available),
      unknown_bars_observed=sum(r["unknown_bars_observed"] for r in available),live=False,execution_eligible=False,
      limitations=["Each item is its own exact saved revision and instrument binding, evaluated separately. No rule transfer or automatic universe/contract selection.",
          "Counts are raw case-condition occurrences, not distinct instruments, full eligible setups, trades or fills. Unknown case-days and unavailable revisions remain separate.",
          "Receipt size and total archive date budget are bounded; oversized results can be run individually without truncation."]))
