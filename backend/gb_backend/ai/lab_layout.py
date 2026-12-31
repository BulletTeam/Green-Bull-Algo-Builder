"""Bounded typed research layout. No credentials, broker actions or executable formulas."""
import re
import uuid
from decimal import Decimal, InvalidOperation, localcontext

TOOLS={
    "chart":("stock","portfolio"),
    **{key:("stock","portfolio") for key in ("trend_engine","fundamental_engine","participation_engine","cycle_engine","regime_engine","research_fusion")},
    "metrics":("stock","portfolio"),
    "allocation":("portfolio",),
    "performance":("portfolio",),
    "strategy":("options",),
    "saved_setup":("options",),
    "notes":("stock","portfolio","options"),
    "table":("stock","portfolio"),
    "sheet":("stock","portfolio","options"),
    "correlation":("portfolio",),
    "concentration":("portfolio",),
    "stress":("portfolio",),
    "payoff":("options",),
    "option_risk":("options",),
    "option_sensitivity":("options",),
    "greeks":("options",),
    "premium":("options",),
    "vol_scenario":("options",),
    "time_scenario":("options",),
    "exposure":("options",),
    "parity":("options",),
    "surface":("options",),
    "strikes":("options",),
    "depth":("options",),
    "microscope":("stock","portfolio"),
    "telescope":("stock","portfolio"),
    "dna":("stock","portfolio"),
    "movement":("stock","portfolio"),
    "distribution":("stock","portfolio"),
    "timeline":("stock","portfolio"),
    "replay":("stock","portfolio"),
    "workbench":("stock","portfolio","options"),
    "financial":("stock","portfolio"),
    "research_export":("stock","portfolio"),
    "scenario":("stock","portfolio","options"),
    "relative_strength":("stock","portfolio"),
    "saved_scan":("stock","portfolio"),
    "price_equation":("stock","portfolio"),
    "comparative":("stock","portfolio"),
    "straddle_chart":("options",),
    "historical_options":("options",),
    "oi_timeflow":("options",),
    "option_levels":("options",),
    "valuation_history":("stock","portfolio"),
    "event_replay":("stock","portfolio"),
    "transaction_cost":("stock","portfolio","options"),
}
TOOL_METADATA={
    "chart":("Advanced Chart","Chart"),
    "trend_engine":("Trend Genesis Engine","Research engines"),
    "fundamental_engine":("Fundamental & Financial Engine","Research engines"),
    "participation_engine":("Volume & Liquidity Engine","Research engines"),
    "cycle_engine":("Time & Cycle Engine","Research engines"),
    "regime_engine":("Volatility & Regime Engine","Research engines"),
    "research_fusion":("Research Fusion","Research engines"),
    "metrics":("Research Metrics","Market research"),
    "allocation":("Portfolio Allocation","Portfolio"),
    "performance":("Portfolio Performance","Portfolio"),
    "strategy":("Saved Strategy Configuration","Strategy"),
    "saved_setup":("Saved Strategy Historical Entry Conditions","Strategy"),
    "notes":("Research Notepad","Project"),
    "table":("Observation Data Table","Data"),
    "sheet":("Research Spreadsheet","Project"),
    "correlation":("Portfolio Correlation","Portfolio"),
    "concentration":("Portfolio Concentration","Portfolio"),
    "stress":("Portfolio Stress Scenarios","Portfolio"),
    "payoff":("Option Payoff & Scenario","Derivatives"),
    "option_risk":("Option Expiry Risk & Break-even","Derivatives"),
    "option_sensitivity":("Option Sensitivity Matrix","Derivatives"),
    "greeks":("Combined & Leg Greeks","Derivatives"),
    "premium":("Option Model Premium","Derivatives"),
    "vol_scenario":("IV Sensitivity","Derivatives"),
    "time_scenario":("Time Decay Scenarios","Derivatives"),
    "exposure":("Selected Option Exposure","Derivatives"),
    "parity":("Straddle & Model Parity","Derivatives"),
    "surface":("Forward Curve, IV Term & Skew","Derivatives"),
    "strikes":("Strike & Expiry Intelligence","Derivatives"),
    "depth":("Order Flow & Market Impact","Derivatives"),
    "microscope":("Market Microscope","Market research"),
    "telescope":("Market Telescope","Market research"),
    "dna":("Historical Market DNA","Market research"),
    "movement":("Market Movement Decomposition","Market research"),
    "distribution":("Return Distribution","Market research"),
    "timeline":("Evidence Timeline","Data"),
    "replay":("Historical Observation Replay","Data"),
    "workbench":("Cross-tool Data Workbench","Data"),
    "financial":("Financial Ratios","Market research"),
    "research_export":("Research Evidence Export","Data"),
    "scenario":("What-if Comparison","Scenario"),
    "relative_strength":("Relative Strength Matrix","Market research"),
    "saved_scan":("Saved Advanced Scan / Reverse Search","Market research"),
    "price_equation":("Market Equation Workbench","Mathematics"),
    "comparative":("Comparative & Synthetic Chart","Chart"),
    "straddle_chart":("Options Straddle & Synthetic Chart","Chart"),
    "historical_options":("Historical LTP Accuracy Replay","Derivatives"),
    "oi_timeflow":("Dynamic OI & Timeflow","Derivatives"),
    "option_levels":("Options-derived Levels & Reversal Research","Derivatives"),
    "valuation_history":("Earnings & Valuation Bands","Financial research"),
    "event_replay":("Market Event Replay","Financial research"),
    "transaction_cost":("Transaction Cost & Execution Quality","Execution research"),
}
# Required inputs describe the existing adapter contract, not live availability.
# A registered tool still requires authenticated source authorization and a
# consumer that can supply the indicated evidence.
def _requirements(tool):
    if tool=="notes":return ["explicit_authorized_references"]
    if tool=="saved_scan":return ["explicit_authorized_saved_scan_revision"]
    if tool=="sheet":return ["explicit_authorized_cells"]
    if tool=="strategy":return ["authorized_strategy_revision"]
    if tool=="saved_setup":return ["authorized_strategy_revision","explicit_closed_date_range","retained_legacy_spot_observations"]
    # The risk views consume a selected option draft and model terms, not
    # observed quotes. The cost view has two alternative entry points:
    # hypothetical assumptions, or an explicitly authorized existing run.
    if tool=="transaction_cost":return ["explicit_model_assumptions_or_authorized_run_receipt"]
    if tool in ("payoff","greeks","premium","vol_scenario","time_scenario","exposure","parity","surface","scenario","option_risk","option_sensitivity"):
        return ["compatible_selection","explicit_model_assumptions"]
    if tool in ("strikes","depth","straddle_chart","historical_options","oi_timeflow","option_levels"):
        return ["exact_contract_identity","authorized_derivative_evidence"]
    if tool in ("timeline","replay","workbench","research_export"):
        return ["selected_authorized_evidence"]
    return ["compatible_selection","authorized_observations"]


def tool_registry():
    return {key:dict(required_inputs=_requirements(key),
                    availability="conditional_on_authorized_inputs",
                    context_binding="explicit_reference" if key in ("notes","sheet","saved_scan") else "lab_or_override",title=TOOL_METADATA[key][0],category=TOOL_METADATA[key][1],
                    kinds=list(kinds),permission="authenticated_owner",execution_eligible=False,
                    freshness="stored observations or explicit model assumptions",
                    max_instances_per_lab=8, max_panels_per_lab=8) for key,kinds in TOOLS.items()}

def ident(value):
    if not isinstance(value,str) or len(value)!=36:raise ValueError("invalid layout id")
    try: normalized=str(uuid.UUID(value))
    except ValueError:raise ValueError("invalid layout id") from None
    if normalized!=value:raise ValueError("invalid layout id")
    return value

def label(value,limit):
    if not isinstance(value,str) or not 1<=len(value.strip())<=limit:raise ValueError("invalid label")
    return value.strip()

def member(row):
    if not isinstance(row,dict) or set(row)!={"exchange","symbol","weight"}:raise ValueError("invalid member")
    if row["exchange"] not in ("NSE","BSE") or not isinstance(row["symbol"],str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,39}",row["symbol"]):
        raise ValueError("invalid instrument")
    raw=row["weight"]
    if type(raw) not in (str,int,float,Decimal) or len(str(raw))>32:raise ValueError("invalid weight")
    try:w=Decimal(str(raw))
    except InvalidOperation:raise ValueError("invalid weight") from None
    if not w.is_finite() or not Decimal("0.01")<=w<=100 or w.as_tuple().exponent < -2:raise ValueError("invalid weight")
    return dict(exchange=row["exchange"],symbol=row["symbol"],weight=format(w,"f"))

def selection(kind,rows,strategy):
    if kind not in ("stock","portfolio","options") or not isinstance(rows,list) or len(rows)>8:
        raise ValueError("invalid lab context")
    members=[member(x) for x in rows]
    if len({(r["exchange"],r["symbol"]) for r in members})!=len(members):raise ValueError("duplicate instrument")
    if kind=="options":
        if members:raise ValueError("invalid options members")
        if strategy is not None:
            if not isinstance(strategy,dict) or set(strategy)!={"strategy_id","snapshot_hash"}:raise ValueError("invalid strategy revision")
            ident(strategy["strategy_id"])
            if not isinstance(strategy["snapshot_hash"],str) or not re.fullmatch("[a-f0-9]{64}",strategy["snapshot_hash"]):raise ValueError("invalid revision")
    elif strategy is not None:raise ValueError("invalid strategy context")
    return members,dict(strategy) if strategy is not None else None

def benchmark_selection(kind,value):
    if value is None:return None
    if kind!="portfolio" or not isinstance(value,dict) or set(value)!={"exchange","symbol"}:
        raise ValueError("invalid portfolio benchmark")
    selected=member(dict(value,weight="1"))
    return dict(exchange=selected["exchange"],symbol=selected["symbol"])

def context(kind,value):
    """An explicit selection override, not an observed-data snapshot."""
    if not isinstance(value,dict) or set(value)-{"draft","engine_scope","benchmark","book","risk_terms"}!={"members","strategy"}:
        raise ValueError("invalid tool context")
    members,strategy=selection(kind,value["members"],value["strategy"])
    result=dict(members=members,strategy=strategy)
    if "benchmark" in value:result["benchmark"]=benchmark_selection(kind,value["benchmark"])
    if "book" in value:
        from .portfolio_book import validate_book
        result["book"]=validate_book(kind,members,value["book"])
    if "engine_scope" in value:
        from .research_engine_views import engine_scope
        if kind=="options":raise ValueError("equity engine scope only")
        result["engine_scope"]=engine_scope(value["engine_scope"])
    if "draft" in value:
        if kind!="options":raise ValueError("invalid option scope")
        from .lab_analytics import validate_draft
        result["draft"]=validate_draft(value["draft"])
    if "risk_terms" in value:
        from .option_risk_terms import normalize_context
        result["risk_terms"]=normalize_context(kind,result.get("draft"),value["risk_terms"])
    return result

def strategy_references(layout):
    """Every persisted reference, including pinned tools, must remain authorized."""
    seen=set()
    for lab in layout["labs"]:
        for value in [lab]+[p["context"] for p in lab["panels"] if "context" in p]+[g["context"] for g in lab.get("groups",[])]:
            strategy=value["strategy"]
            if strategy:
                key=(strategy["strategy_id"],strategy["snapshot_hash"])
                if key not in seen:
                    seen.add(key)
                    yield dict(strategy)

def project_metadata(value):
    """Bounded authored metadata only, not private source data or credentials."""
    if not isinstance(value,dict) or set(value)!={'tags','favorite','checkpoint'} or type(value['favorite']) is not bool:
        raise ValueError('invalid project metadata')
    tags=value['tags'];checkpoint=value['checkpoint']
    if not isinstance(tags,list) or len(tags)>8 or not isinstance(checkpoint,str) or len(checkpoint)>60:
        raise ValueError('invalid project metadata')
    tags=[label(t,32) for t in tags]
    if len({t.casefold() for t in tags})!=len(tags):raise ValueError('duplicate project tags')
    return dict(tags=tags,favorite=value['favorite'],checkpoint=checkpoint.strip())


def validate(layout):
    if not isinstance(layout,dict) or set(layout)-{"project_meta"}!={"active","labs"} or not isinstance(layout["labs"],list) or not 1<=len(layout["labs"])<=4:raise ValueError("invalid layout")
    result=[];seen=set()
    for lab in layout["labs"]:
        if not isinstance(lab,dict) or set(lab)-{"draft","engine_scope","groups","benchmark","book","risk_terms"}!={"id","name","kind","members","strategy","panels"}:raise ValueError("invalid lab")
        i=ident(lab["id"])
        if i in seen:raise ValueError("duplicate lab")
        seen.add(i)
        members,strategy=selection(lab["kind"],lab["members"],lab["strategy"])
        if not isinstance(lab["panels"],list) or len(lab["panels"])>8:raise ValueError("too many tools")
        groups=[];gids=set();gnames=set()
        if "groups" in lab:
            if not isinstance(lab["groups"],list) or len(lab["groups"])>4:raise ValueError("too many linked groups")
            for g in lab["groups"]:
                if not isinstance(g,dict) or set(g)!={"id","name","context"}:raise ValueError("invalid linked group")
                gid=ident(g["id"]);name=label(g["name"],60)
                if gid in gids or name.casefold() in gnames:raise ValueError("duplicate linked group")
                gids.add(gid);gnames.add(name.casefold())
                groups.append(dict(id=gid,name=name,context=context(lab["kind"],g["context"])))
        panels=[];pids=set()
        for p in lab["panels"]:
            if not isinstance(p,dict) or set(p)-{"cells","context","collapsed","notebook","sheet_pins","sheet_name","sheet_settings","branches","group_id","height","saved_scan_ref"}!={"id","tool","wide","note"}:raise ValueError("invalid tool")
            pid=ident(p["id"]);tool=p["tool"]
            if pid in pids or not isinstance(tool,str) or tool not in TOOLS or lab["kind"] not in TOOLS[tool] or type(p["wide"]) is not bool or not isinstance(p["note"],str) or len(p["note"])>1000 or (tool!="notes" and p["note"]):raise ValueError("invalid panel state")
            item=dict(p)
            if "cells" in p:
                from .research_sheet import validate_cells
                if tool!="sheet":raise ValueError("invalid sheet scope")
                item["cells"]=validate_cells(p["cells"])
            from .research_artifacts import notebook,report_ids,branches
            from .research_sheet_settings import validate_settings as validate_sheet_settings
            for field,allowed,validator in (("notebook","notes",notebook),("sheet_pins","sheet",report_ids),("sheet_name","sheet",lambda v:label(v,60)),("sheet_settings","sheet",validate_sheet_settings),("branches","scenario",branches)):
                if field in p:
                    if tool!=allowed:raise ValueError("invalid artifact scope")
                    item[field]=validator(p[field])
            if "saved_scan_ref" in p:
                ref=p["saved_scan_ref"]
                if (tool!="saved_scan" or not isinstance(ref,dict) or set(ref)!={"scan_id","digest"}
                        or not isinstance(ref["digest"],str) or not re.fullmatch(r"[a-f0-9]{64}",ref["digest"])):
                    raise ValueError("invalid saved scan revision reference")
                item["saved_scan_ref"]=dict(scan_id=ident(ref["scan_id"]),digest=ref["digest"])
            if "collapsed" in p and type(p["collapsed"]) is not bool:raise ValueError("invalid collapsed state")
            if "height" in p and (not isinstance(p["height"],str) or p["height"] not in ("compact","regular","tall")):raise ValueError("invalid panel height")
            if "group_id" in p:
                if tool in ("notes","saved_scan") or "context" in p or not isinstance(p["group_id"],str) or p["group_id"] not in gids:
                    raise ValueError("invalid linked group reference")
            if "context" in p:
                if tool in ("notes","saved_scan"):raise ValueError("explicit reference tool does not inherit market context")
                item["context"]=context(lab["kind"],p["context"])
            pids.add(pid);panels.append(item)
        item=dict(id=i,name=label(lab["name"],60),kind=lab["kind"],members=members,strategy=strategy,panels=panels)
        if "benchmark" in lab:item["benchmark"]=benchmark_selection(lab["kind"],lab["benchmark"])
        if "book" in lab:
            from .portfolio_book import validate_book
            item["book"]=validate_book(lab["kind"],members,lab["book"])
        if "groups" in lab:item["groups"]=groups
        if "engine_scope" in lab:
            from .research_engine_views import engine_scope
            if lab["kind"]=="options":raise ValueError("equity engine scope only")
            item["engine_scope"]=engine_scope(lab["engine_scope"])
        if "draft" in lab:
            if lab["kind"]!="options":raise ValueError("invalid option scope")
            from .lab_analytics import validate_draft
            item["draft"]=validate_draft(lab["draft"])
        if "risk_terms" in lab:
            from .option_risk_terms import normalize_context
            item["risk_terms"]=normalize_context(lab["kind"],item.get("draft"),lab["risk_terms"])
        result.append(item)
    if ident(layout["active"]) not in seen:raise ValueError("invalid active lab")
    out=dict(active=layout["active"],labs=result)
    if "project_meta" in layout:out["project_meta"]=project_metadata(layout["project_meta"])
    return out

def _portfolio_histories(members,results):
    """Exact selected histories; preserve the internal close-only adapter."""
    from .portfolio_book import validated_close_history
    if not isinstance(results,list) or len(members)!=len(results):
        raise ValueError("portfolio evidence mismatch")
    histories=[]
    for member,result in zip(members,results):
        if not isinstance(result,dict):raise ValueError("invalid portfolio evidence")
        scoped=dict(exchange=member["exchange"],symbol=member["symbol"])
        scoped.update(result)
        histories.append(validated_close_history(scoped,member))
    return histories


def portfolio(members,results):
    """Fixed initial research weights, no rebalance; common exact observation dates only."""
    members,_=selection("portfolio",members,None)
    histories=_portfolio_histories(members,results)
    with localcontext() as ctx:
        ctx.prec=40
        total=sum(Decimal(m["weight"]) for m in members)
        if not total:return dict(allocation=[],series=[],return_pct=None,drawdown_pct=None,common_days=0)
        allocation=[dict(exchange=m["exchange"],symbol=m["symbol"],weight_pct=format(100*Decimal(m["weight"])/total,".4f")) for m in members]
        days=sorted(set.intersection(*(set(h) for h in histories))) if histories else []
        if len(days)<2:return dict(allocation=allocation,series=[],return_pct=None,drawdown_pct=None,common_days=len(days))
        first=days[0];peak=Decimal(100);drawdown=Decimal(0);series=[]
        for day in days:
            value=sum(100*Decimal(m["weight"])/total*h[day]/h[first] for m,h in zip(members,histories))
            peak=max(peak,value);drawdown=min(drawdown,100*(value/peak-1))
            series.append(dict(day=day,value=format(value,".4f")))
        return dict(allocation=allocation,series=series,return_pct=format(value-100,".4f"),drawdown_pct=format(drawdown,".4f"),common_days=len(days))
