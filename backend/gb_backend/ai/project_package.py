"""Exact selected visible project revision package, no hidden or broker data."""
import ast
import io
import re
import tokenize
from copy import deepcopy
from .lab_layout import ident,validate
from .research_evidence import canonical
from .project_package_source import project_source
from .sheet_model_iv import KIND as MODEL_IV_KIND
from .project_package_model_iv import project_model_iv,model_formula_display
from .project_package_citations import project_notebook_citation

KIND="selected_lab_project_package_v1"
MAX_REPORT=524288
_SECRET_KEY=re.compile(r"^(?:password|access[_-]?token|refresh[_-]?token|api[_-]?key|client[_-]?secret|private[_-]?key|mpin|otp|totp[_-]?(?:seed|secret)|authorization|broker[_-]?payload|raw[_-]?broker[_-]?payload|account[_-]?id|owner[_-]?id|recipient[_-]?id|strategy[_-]?id|run[_-]?id|attachment[_-]?id|blob[_-]?id|session[_-]?id)$",re.I)
_SECRET_TEXT=re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bauthorization\s*:\s*bearer\s+\S+|\b(?:password|access[_ -]?token|refresh[_ -]?token|api[_ -]?key|client[_ -]?secret|mpin|totp[_ -]?(?:seed|secret)|private[_ -]?(?:strategy|run|account)[_ -]?id|attachment[_ -]?(?:id|filename)|blob[_ -]?id)\s*[:=]\s*\S+",re.I)
_CELL=re.compile(r"[A-F](?:[1-9]|1[0-2])")
_ALLOWED_KINDS={"index_archive_snapshot_v1","option_archive_snapshot_v1","scan_result_snapshot_v1"}

def _secret_guard(value):
    """Reject obvious credential-like authored text/fields; no credential lookup."""
    if isinstance(value,dict):
        for k,v in value.items():
            if _SECRET_KEY.fullmatch(k) and v not in (None,"",[],{}):
                raise ValueError("selected artifact contains a sensitive field; remove it before export")
            _secret_guard(v)
    elif isinstance(value,list):
        for item in value:_secret_guard(item)
    elif isinstance(value,str) and _SECRET_TEXT.search(value):
        raise ValueError("selected artifact contains credential-like text; remove it before export")

def validate_scope(body):
    required={"project_id","revision","project_sha256","selections","expected_sha256"}
    if (not isinstance(body,dict) or not required<=set(body)<=required|{"citation_selections"}
            or type(body["revision"]) is not int or not 1<=body["revision"]<2**53-1
            or not isinstance(body["project_sha256"],str) or not re.fullmatch("[0-9a-f]{64}",body["project_sha256"])
            or body["expected_sha256"] is not None and (not isinstance(body["expected_sha256"],str)
                or not re.fullmatch("[0-9a-f]{64}",body["expected_sha256"]))
            or not isinstance(body["selections"],list) or not 1<=len(body["selections"])<=8):
        raise ValueError("invalid selected project package scope")
    project=ident(body["project_id"]);selected=[];seen=set()
    for pair in body["selections"]:
        if not isinstance(pair,dict) or set(pair)!={"lab_id","panel_id"}:raise ValueError("invalid package panel selection")
        key=(ident(pair["lab_id"]),ident(pair["panel_id"]))
        if key in seen:raise ValueError("duplicate package panel")
        seen.add(key);selected.append(dict(lab_id=key[0],panel_id=key[1]))
    scope=dict(body,project_id=project,selections=sorted(selected,key=lambda x:(x["lab_id"],x["panel_id"])))
    citations=body.get("citation_selections",[])
    if not isinstance(citations,list) or len(citations)>8:raise ValueError("select at most eight explicit citation summaries")
    checked=[];seen_citations=set()
    for ref in citations:
        if (not isinstance(ref,dict) or set(ref)!={"lab_id","panel_id","index","ref_sha256"}
                or type(ref["index"]) is not int or not 0<=ref["index"]<8
                or not isinstance(ref["ref_sha256"],str) or not re.fullmatch("[0-9a-f]{64}",ref["ref_sha256"])):
            raise ValueError("invalid explicit citation selection")
        parent=(ident(ref["lab_id"]),ident(ref["panel_id"]))
        key=parent+(ref["index"],)
        if parent not in seen or key in seen_citations:raise ValueError("citation selection must belong to a selected panel and be unique")
        seen_citations.add(key)
        checked.append(dict(lab_id=parent[0],panel_id=parent[1],index=ref["index"],ref_sha256=ref["ref_sha256"]))
    if "citation_selections" in body:
        scope["citation_selections"]=sorted(checked,key=lambda x:(x["lab_id"],x["panel_id"],x["index"]))
    return scope

def _report(receipt,rid):
    if (not isinstance(receipt,dict) or receipt.get("private") is not True or receipt.get("report_id")!=rid
            or not isinstance(receipt.get("report"),dict)):
        raise ValueError("exact private saved source required")
    report=receipt["report"];digest=receipt.get("evidence_sha256")
    if not isinstance(digest,str) or canonical(report)[1]!=digest or report.get("live") is not False or report.get("execution_eligible") is not False:
        raise ValueError("saved source integrity mismatch")
    kind=report.get("snapshot_kind")
    if kind is not None:
        if kind not in _ALLOWED_KINDS:raise ValueError("unsupported or nested project package source")
    elif report.get("timeframe") not in ("daily","weekly","monthly") or report.get("exchange") not in ("NSE","BSE","INDEX"):
        raise ValueError("only exact stored market research sources may be included")
    projection=project_source(report)
    _secret_guard(projection)
    return dict(report_id=rid,evidence_sha256=digest,created_at=receipt["created_at"],
                projection_sha256=canonical(projection)[1],source_report_complete=False,report=projection)

def _linked_sheet_ids(raw):
    """Tokenize formulas, including ranges; never treat quoted text as a reference."""
    if not raw.startswith("="):return []
    try:
        tokens=[t for t in tokenize.generate_tokens(io.StringIO(raw[1:]).readline)
                if t.type not in (tokenize.NL,tokenize.NEWLINE,tokenize.INDENT,tokenize.DEDENT,tokenize.ENDMARKER)]
    except (tokenize.TokenError,IndentationError):
        if re.search(r"GB\s*\.\s*CELL",raw):raise ValueError("invalid linked sheet formula")
        return []
    targets=[]
    for i in range(len(tokens)-2):
        if [t.string for t in tokens[i:i+3]]!=["GB",".","CELL"]:continue
        tail=tokens[i+3:i+8]
        if len(tail)!=5 or [tail[j].string for j in (0,2,4)]!=["(",",",")"] or any(tail[j].type!=tokenize.STRING for j in (1,3)):
            raise ValueError("invalid linked sheet formula")
        try:sheet,cell=(ast.literal_eval(tail[j].string) for j in (1,3))
        except (SyntaxError,ValueError):raise ValueError("invalid linked sheet formula") from None
        if not isinstance(cell,str) or not _CELL.fullmatch(cell):raise ValueError("invalid linked sheet formula")
        targets.append(ident(sheet))
    return targets

def build_package(body,project,load_report,*,load_chart=None):
    scope=validate_scope(body)
    if (project.get("project_id")!=scope["project_id"] or project.get("revision")!=scope["revision"]
            or project.get("evidence_sha256")!=scope["project_sha256"]
            or canonical({k:v for k,v in project.items() if k not in ("evidence_sha256","current")})[1]!=scope["project_sha256"]):
        raise ValueError("saved project revision changed; reload selection")
    layout=validate(project["layout"])
    labs={l["id"]:l for l in layout["labs"]}
    selected={(x["lab_id"],x["panel_id"]) for x in scope["selections"]}
    selected_sheets={(lab["id"],p["id"]) for lab in labs.values() for p in lab["panels"]
                     if p["tool"]=="sheet" and not p.get("collapsed") and (lab["id"],p["id"]) in selected}
    artifacts=[];report_ids=set();expected_reports={}
    citation_selections=scope.get("citation_selections",[])
    citation_private_ids=set();citation_source_ids=set()
    for entry in scope["selections"]:
        lab=labs.get(entry["lab_id"])
        p=next((x for x in (lab or {}).get("panels",[]) if x["id"]==entry["panel_id"]),None)
        if p is None or p.get("collapsed") is True:raise ValueError("selected panel absent or hidden in saved revision")
        group=next((g["context"] for g in lab.get("groups",[]) if g["id"]==p.get("group_id")),None)
        context=group or p.get("context") or lab
        # Never include authoritative manual holdings/book quantities, private
        # strategy/account IDs, other panels, group lists or whole Lab layout.
        model_context=dict(kind=lab["kind"],members=deepcopy(context["members"])) if p["tool"]!="notes" else None
        for key in ("draft","engine_scope","benchmark","risk_terms"):
            if model_context is not None and key in context:model_context[key]=deepcopy(context[key])
        omissions=[]
        if context.get("strategy") is not None:omissions.append("private saved strategy reference excluded")
        if context.get("book") is not None:omissions.append("private holdings book excluded")
        item=dict(lab_id=lab["id"],lab_name=lab["name"],panel_id=p["id"],tool=p["tool"],
                  context=model_context,presentation={k:p[k] for k in ("wide","height") if k in p},omissions=omissions)
        refs=[]
        if p["tool"]=="notes":
            notebook=p.get("notebook",{})
            # Structured authored note content only; no attachment/blob reads,
            # run receipts or broker/raw citation payloads.
            item["note"]=p["note"]
            item["notebook"]={k:deepcopy(notebook[k]) for k in ("title","tags","hypothesis","decision","tasks","blocks") if k in notebook}
            refs=list(notebook.get("reports",[]))
            omissions.append("structured attachment records/bytes and private run/chart citation records excluded; selected authored free text may mention personal content")
            chosen=[x for x in citation_selections if (x["lab_id"],x["panel_id"])==(lab["id"],p["id"])]
            if chosen:
                from .research_artifacts import notebook_citations
                saved_refs=notebook_citations(notebook.get("citations",[]))
                summaries=[]
                for chosen_ref in chosen:
                    index=chosen_ref["index"]
                    if index>=len(saved_refs) or canonical(saved_refs[index])[1]!=chosen_ref["ref_sha256"]:
                        raise ValueError("saved citation changed; reload explicit selection")
                    ref=saved_refs[index]
                    projection,private_ids=project_notebook_citation(ref,load_report,load_chart=load_chart)
                    citation_private_ids.update(private_ids)
                    if "report_id" in ref:citation_source_ids.add(ref["report_id"])
                    _secret_guard(projection)
                    summaries.append(dict(index=index,ref_sha256=chosen_ref["ref_sha256"],
                                          projection_sha256=canonical(projection)[1],summary=projection))
                item["citation_summaries"]=summaries
                omissions.append("Only explicitly selected redacted citation summaries included; private citation records and source rows excluded.")
        elif p["tool"]=="sheet":
            item["sheet"]={k:deepcopy(p[k]) for k in ("sheet_name","cells","sheet_settings") if k in p}
            for raw in p.get("cells",{}).values():
                if any((lab["id"],target) not in selected_sheets for target in _linked_sheet_ids(raw)):
                    raise ValueError("linked sheet depends on an unselected panel; explicitly select all visible sheet dependencies")
            refs=list(p.get("sheet_pins",[]))
            if not refs:omissions.append("unpinned market formula inputs not materialized")
        elif p["tool"]=="scenario":
            item["branches"]=deepcopy(p.get("branches",[]))
            for branch in item["branches"]:
                risk=branch.get("assumptions",{}).get("portfolio_inputs",{}).get("risk_scope")
                if risk:
                    for r in risk["reports"]:
                        rid=r["report_id"];refs.append(rid)
                        if rid in expected_reports and expected_reports[rid]!=r["report_sha256"]:raise ValueError("conflicting source digests")
                        expected_reports[rid]=r["report_sha256"]
            if not refs:omissions.append("hypothetical assumptions only; no observed market source substituted")
        else:
            omissions.append("configuration only: no pinned materialized tool results in saved panel")
        if p["tool"]!="notes" and any(x["lab_id"]==lab["id"] and x["panel_id"]==p["id"] for x in citation_selections):
            raise ValueError("citation selection requires a visible selected Notebook")
        item["report_ids"]=sorted(set(refs))
        report_ids.update(refs)
        _secret_guard(item);artifacts.append(item)
    if report_ids&citation_source_ids:
        raise ValueError("remove direct source-report pin before including its redacted citation summary")
    if len(report_ids)>8:raise ValueError("selected package exceeds eight exact saved report sources")
    # Model IV is a narrow exception ONLY for exact visible sheet pins,
    # not a new generic report allowlist entry. Its private model and upstream
    # report UUIDs must not enter the shared package.
    receipts={rid:load_report(rid) for rid in sorted(report_ids)}
    model_ids={rid for rid,r in receipts.items() if isinstance(r,dict)
               and isinstance(r.get("report"),dict) and r["report"].get("snapshot_kind")==MODEL_IV_KIND}
    model_sources={};aliases={};upstream_ids=set()
    for rid in sorted(model_ids):
        owners=[a for a in artifacts if rid in a["report_ids"]]
        if not owners or any(a["tool"]!="sheet" for a in owners):
            raise ValueError("modeled IV package sources require selected visible sheet pins only")
        receipt=receipts[rid]
        if receipt.get("report_id")!=rid:raise ValueError("exact modeled IV source receipt required")
        projected,upstream_id=project_model_iv(receipt,load_report)
        if upstream_id in report_ids:
            raise ValueError("remove direct upstream archive pin before sharing modeled IV only")
        if projected["source_ref"] in aliases.values():raise ValueError("ambiguous modeled IV package source")
        aliases[rid]=projected["source_ref"];model_sources[rid]=projected;upstream_ids.add(upstream_id)
    for a in artifacts:
        pins=set(a["report_ids"])&model_ids
        if not pins:continue
        allowed={rid:aliases[rid] for rid in pins}
        rewritten={};used=set()
        for cell,raw in a["sheet"].get("cells",{}).items():
            display,found=model_formula_display(raw,allowed);rewritten[cell]=display;used.update(found)
        if used!=pins:raise ValueError("each modeled IV package pin must be explicitly referenced by an exact GB.IV formula")
        a["sheet"]["cells"]=rewritten
        a["sheet"]["formula_mode"]="package_local_display_only"
        a["report_ids"]=[rid for rid in a["report_ids"] if rid not in pins]
        a["model_source_refs"]=sorted(allowed.values())
        a["omissions"].append("Private model source identity replaced by non-executable package-local alias; original archived spot/option rows excluded.")
    sources=[];size=0
    for rid in sorted(report_ids):
        r=model_sources[rid] if rid in model_sources else _report(receipts[rid],rid)
        if rid in expected_reports and r["evidence_sha256"]!=expected_reports[rid]:
            raise ValueError("scenario pinned report digest mismatch")
        size+=len(canonical(r)[0].encode("utf-8"))
        if size>MAX_REPORT:raise ValueError("selected package sources exceed 512 KiB; select fewer panels")
        sources.append(r)
    report=dict(snapshot_kind=KIND,exchange="WORKSPACE",symbol="Selected project: "+project["name"],
                timeframe="project_package",as_of=project["saved_at"],bars=[],source="immutable_selected_project_revision",
                project=dict(project_id=scope["project_id"],revision=scope["revision"],name=project["name"],
                             saved_at=project["saved_at"],project_sha256=scope["project_sha256"]),
                selections=scope["selections"],artifacts=artifacts,source_reports=sources,
                complete_project=False,live=False,execution_eligible=False,
                limitations=["Selected visible panels only. Not a whole-layout export or a current market result.",
                    "Private holdings books, structured broker/account/strategy/attachment records, unselected panels and attachment bytes excluded. Selected authored free text may contain personal content; review it explicitly.",
                    "Owner-pinned source report SHA identifies original receipt; included typed source projection has its own SHA and is not a full original report. Omitted original bytes cannot be verified from this package. Unpinned tools remain configuration."])
    if citation_selections:
        report["citation_selections"]=citation_selections
        report["limitations"].append("Only explicitly chosen Notebook citation summaries are included. Private citation identities and original source observations/rules are omitted; receipt and projection digests are not complete original source bytes.")
    if model_ids:
        report["limitations"].append("Modeled IV aliases identify selected derived receipt projections only; all package formulas are display-only, not runnable GB.IV references. Private model/upstream report identities and raw underlying rows are excluded.")
    _secret_guard(report)
    raw,digest=canonical(report)
    # Reject an incidental model/upstream UUID in authored text, an unpinned
    # expression or any other selected object rather than silently exposing it.
    if any(rid.casefold() in raw.casefold() for rid in model_ids|upstream_ids):
        raise ValueError("selected package contains private modeled IV source identity; remove it before sharing")
    if any(rid.casefold() in raw.casefold() for rid in citation_private_ids):
        raise ValueError("selected package contains private citation identity; remove it before sharing")
    if len(raw.encode("utf-8"))>MAX_REPORT:raise ValueError("selected package exceeds 512 KiB; select fewer panels")
    return report,raw,digest
