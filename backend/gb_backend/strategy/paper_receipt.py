"""Read-only owner-bound Paper checkpoint receipt; no feed or order authority."""
from datetime import date,datetime
from decimal import Decimal,InvalidOperation
from hashlib import sha256
import json
import math
import re
from uuid import UUID


def _hash(value):
    return isinstance(value,str) and re.fullmatch(r"[0-9a-f]{64}",value) is not None


def _money(value):
    if type(value) not in (int,float) or not math.isfinite(value):
        raise ValueError("invalid model money")
    amount=Decimal(str(value))
    if abs(amount)>Decimal("1000000000000") or amount!=amount.quantize(Decimal(".01")):
        raise ValueError("invalid model money")
    return amount


def _model_minute(day,clock):
    """Use the engine's IST calendar minute encoding, without a timezone shift."""
    if not isinstance(day,str) or not isinstance(clock,str):
        raise ValueError("invalid model trade time")
    d=date.fromisoformat(day)
    t=datetime.strptime(clock,"%H:%M")
    if d.isoformat()!=day or t.strftime("%H:%M")!=clock:
        raise ValueError("invalid model trade time")
    return (d-date(1970,1,1)).days*1440+t.hour*60+t.minute


def _scope(row,snapshot):
    strategy=str(row.get("strategy_id",""))
    saved=snapshot.get("saved_strategy_revision")
    normalized=row.get("strategy_revision")
    settings=snapshot.get("settings")
    if (str(UUID(strategy))!=strategy or snapshot.get("strategy_id")!=strategy
            or not _hash(saved) or not _hash(normalized)
            or snapshot.get("strategy_revision")!=normalized or not isinstance(settings,dict)
            or sha256(json.dumps(settings,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()!=normalized
            or not isinstance(settings.get("cases"),list) or len(settings["cases"])>32):
        raise ValueError("unverified saved revision")
    return strategy,saved,normalized,settings["cases"]


def validate_trade_case_identity(trade,cases):
    """Resolve a modeled trade to its original enabled normalized case."""
    if not isinstance(trade,dict) or not isinstance(cases,list):
        raise ValueError("invalid trade case identity")
    ci=trade.get("case_index");case=trade.get("case")
    if (type(ci) is not int or not 0<=ci<len(cases) or not isinstance(cases[ci],dict)
            or cases[ci].get("on") is not True or case!=cases[ci].get("name")
            or not isinstance(case,str) or not 1<=len(case)<=100):
        raise ValueError("invalid trade case identity")
    return ci,case


def project_paper_receipt(row,marker_source):
    """Current *stored model* totals reconcile to its last MTM, not live market.

    Saved Library hash is retained separately from the normalized engine
    input hash. Legacy/incomplete snapshots do not invent missing positions
    or advertise simulated order evidence as actual execution.
    """
    base=dict(source="persisted_paper_model",synthetic_only=True,
              execution_eligible=False,live_orders_enabled=False)
    s=row["snapshot"]
    try:
        strategy,saved,normalized,cases=_scope(row,s)
    except (ValueError,TypeError,OverflowError):
        return dict(base,state="revision_unavailable")
    base.update(strategy_id=strategy,saved_strategy_revision=saved,
                engine_settings_sha256=normalized)
    now=s.get("now")
    if now==0:return dict(base,state="not_sampled")
    try:
        if type(now) is not int or now<=0:raise ValueError("invalid model checkpoint time")
        closed,today=s.get("closed"),s.get("today")
        if (not isinstance(closed,list) or not isinstance(today,list)
                or len(closed)+len(today)>1000):raise ValueError("incomplete trade ledger")
        seen=set();groups={};open_rows=[];closed_total=Decimal(0);open_total=Decimal(0)
        day=(date.fromordinal(date(1970,1,1).toordinal()+now//1440)).isoformat()
        for prior,items in ((True,closed),(False,today)):
            for t in items:
                ci,case=validate_trade_case_identity(t,cases)
                side=t["side"];day_str=t["date"];clock=t["in"]
                if (not isinstance(side,str) or not 1<=len(side)<=100
                        or type(t["open"]) is not bool or (prior and t["open"])):
                    raise ValueError("invalid trade identity")
                entry=_model_minute(day_str,clock)
                if entry>now or (not prior and day_str!=day):
                    raise ValueError("trade entry outside observed checkpoint")
                # Older retained records may omit these native fields, but
                # contradictory supplied chronology is never an exact receipt.
                for key in ("entry_minute","te_abs"):  # native single-leg / basket forms
                    if key in t and (type(t[key]) is not int or t[key]!=entry):
                        raise ValueError("model entry timestamp mismatch")
                if "out" in t and not entry<=_model_minute(day_str,t["out"])<=now:
                    raise ValueError("trade exit or mark outside observed checkpoint")
                key=(day_str,clock,side,ci)
                if key in seen:raise ValueError("duplicate modeled trade")
                seen.add(key)
                net=_money(t["net"])
                group=groups.setdefault(ci,dict(case_index=ci,case_name=case,closed_count=0,open_count=0,
                    closed_trade_pnl=Decimal(0),open_trade_mtm=Decimal(0)))
                if t["open"]:
                    group["open_count"]+=1;group["open_trade_mtm"]+=net;open_total+=net
                    open_rows.append(dict(case_index=ci,trade_date=day_str,entry_time=clock,side=side,net=float(net)))
                else:
                    group["closed_count"]+=1;group["closed_trade_pnl"]+=net;closed_total+=net
        if len(open_rows)>128:raise ValueError("open trade capacity exceeded")
        actual_open=[t for t in today if t["open"]]
        if s.get("open")!=(actual_open[0] if actual_open else None):
            raise ValueError("legacy or conflicting open trade summary")
        mtm=s.get("mtm");total=closed_total+open_total
        if (not isinstance(mtm,list) or not mtm or not isinstance(mtm[-1],list) or len(mtm[-1])!=2
                or mtm[-1][0]!=now or _money(mtm[-1][1])!=total):
            raise ValueError("stored model MTM not reconciled")
        if today and _money(s.get("day_pnl"))!=sum((_money(t["net"]) for t in today),Decimal(0)):
            raise ValueError("stored daily model P&L not reconciled")
        if any(abs(x)>Decimal("1000000000000") for x in (closed_total,open_total,total)):
            raise ValueError("model total magnitude exceeded")
        output=[]
        for ci,g in sorted(groups.items()):
            if any(abs(g[k])>Decimal("1000000000000") for k in ("closed_trade_pnl","open_trade_mtm")):
                raise ValueError("case total magnitude exceeded")
            output.append(dict(g,closed_trade_pnl=float(g["closed_trade_pnl"]),open_trade_mtm=float(g["open_trade_mtm"])))
        # Even when a legacy snapshot has complete totals, the absence of
        # reconciled synthetic ledger markers limits its provenance.
        state="reconciled_model_receipt" if marker_source=="paper_model_ledger" else "retained_model_summary"
        return dict(base,state=state,observed_minute=now,closed_trade_pnl=float(closed_total),
                    open_trade_mtm=float(open_total),total_pnl=float(total),
                    closed_count=len(seen)-len(open_rows),open_count=len(open_rows),
                    cases=output,open_trades=open_rows)
    except (KeyError,ValueError,TypeError,OverflowError,InvalidOperation):
        return dict(base,state="model_evidence_incomplete")
