"""Distinct common retained acquisition clock for saved daily reports.

Only known source acquisition timestamps participate; observed date order and
acquisition order can differ. Latest retained revisions are not a complete
historical version archive and effective exchange-close time is unknown, so
this mode never claims point-in-time verification or trading evidence.
"""
from bisect import bisect_right
from datetime import date,datetime,timezone
from zoneinfo import ZoneInfo
import json
from .research_evidence import canonical
from .linked_replay import (_scope,_project,_report,_fields,_digest,_unique,_invalid_constant,
                            SCOPE,PANEL_FIELDS,MAX_PANELS,MAX_PINS,MAX_FILE_BYTES)

VERSION=1
FORMAT="greenbull-acquired-linked-replay-v1"
MODE="retained_acquisition_instants"
TOOLS={t:t+"_acquired_rows_v1" for t in ("chart","table","timeline")}
IST=ZoneInfo("Asia/Kolkata")


def _instant(value):
    if not isinstance(value,str) or len(value)!=32:
        raise ValueError("canonical UTC acquisition instant required")
    try:stamp=datetime.fromisoformat(value)
    except ValueError:raise ValueError("invalid acquisition instant") from None
    if stamp.utcoffset() is None or stamp.astimezone(timezone.utc).isoformat(timespec="microseconds")!=value:
        raise ValueError("canonical UTC acquisition instant required")
    return value


def _known_rows(bars,observations,created):
    created_at=datetime.fromisoformat(created.replace("Z","+00:00"))
    known=[];unknown=0
    for row,obs in zip(bars,observations):
        acquired=obs.acquired_at
        if acquired is None:
            unknown+=1;continue
        stamp=datetime.fromisoformat(acquired)
        if stamp.astimezone(IST).date()<date.fromisoformat(row["day"]) or stamp>created_at:
            raise ValueError("retained acquisition chronology conflicts with observation or report")
        known.append(dict(row,available_at=_instant(acquired)))
    known.sort(key=lambda r:(r["available_at"],r["day"]))
    return known,unknown


def _resolve(spec,project_read,report_read,*,cursor=None,pins=None):
    scope=_scope(spec)
    project,lab,group,selected=_project(scope,project_read)
    panels=[];refs=[];by_report={}
    for position,panel in selected:
        if panel["tool"] not in TOOLS:
            raise ValueError("acquisition replay supports chart, table and timeline only")
        ref=scope["panels"][panel["id"]];key=(ref["report_id"],ref["report_sha256"])
        if key not in by_report:
            meta,bars,observations,_=_report(ref,group,report_read)
            known,unknown=_known_rows(bars,observations,meta["report_created_at"])
            by_report[key]=meta,known,unknown
        meta,known,unknown=by_report[key]
        data=dict(ref,**meta,tool=panel["tool"],tool_revision=TOOLS[panel["tool"]],
            panel_layout_sha256=canonical(panel)[1],position=position,
            known_acquisition_rows_sha256=canonical(known)[1],
            known_acquisition_observations=len(known),unknown_acquisition_observations=unknown)
        refs.append(data);panels.append(dict(data,layout=panel,rows=known))
    timeline=sorted({row["available_at"] for p in panels for row in p["rows"]})
    if not timeline:raise ValueError("no known retained acquisition timestamps in selected reports")
    cursor_at=timeline[0] if cursor is None else _instant(cursor)
    pins=[] if pins is None else pins
    if (cursor_at not in timeline or not isinstance(pins,list) or len(pins)>MAX_PINS or
            any(_instant(p) not in timeline for p in pins) or len(set(pins))!=len(pins)):
        raise ValueError("acquisition cursor or pin outside exact timeline")
    vectors=[tuple(r["available_at"] for r in p["rows"]) for p in panels]
    counts=[[bisect_right(v,t) for v in vectors] for t in timeline]
    checkpoint=dict(version=VERSION,format=FORMAT,mode=MODE,project_id=scope["project_id"],
        project_revision=scope["project_revision"],project_sha256=scope["project_sha256"],
        project_layout_sha256=canonical(project["layout"])[1],lab_id=lab["id"],group_id=group["id"],
        group_context_sha256=canonical(group["context"])[1],panels=refs,cursor_at=cursor_at,pins=pins,
        point_in_time_verified=False,live=False,execution_eligible=False)
    if len(canonical(checkpoint)[0].encode("utf-8"))>MAX_FILE_BYTES-1024:
        raise ValueError("retained acquisition checkpoint exceeds bound")
    return dict(checkpoint=checkpoint,checkpoint_sha256=canonical(checkpoint)[1],timeline=timeline,prefix_counts=counts,panels=panels,
        project_name=project["name"],lab_name=lab["name"],group_name=group["name"],point_in_time_verified=False,live=False,execution_eligible=False,
        availability_basis="known retained acquired_at <= cursor; unknown acquisition excluded; observed data resorted by date for display",
        limitations="Latest retained revisions only. Missing original revisions or exact effective exchange close cannot be inferred; not a point-in-time market archive.")


def prepare(body,project_read,report_read):
    return _resolve(body,project_read,report_read)


def reopen(file,project_read,report_read):
    if not isinstance(file,str) or not 1<=len(file.encode("utf-8"))<=MAX_FILE_BYTES:
        raise ValueError("acquisition checkpoint size bound")
    try:envelope=json.loads(file,object_pairs_hook=_unique,parse_constant=_invalid_constant)
    except (TypeError,ValueError,RecursionError) as exc:raise ValueError("invalid acquisition checkpoint JSON") from exc
    _fields(envelope,{"checkpoint","checkpoint_sha256"})
    c=envelope["checkpoint"];digest=_digest(envelope["checkpoint_sha256"])
    fields=SCOPE|{"version","format","mode","project_layout_sha256","group_context_sha256","cursor_at","pins",
                  "point_in_time_verified","live","execution_eligible"}
    _fields(c,fields)
    if (type(c["version"]) is not int or c["version"]!=VERSION or c["format"]!=FORMAT or c["mode"]!=MODE or
            any(c[k] is not False for k in ("point_in_time_verified","live","execution_eligible"))):
        raise ValueError("unsupported acquisition checkpoint")
    try:actual_digest=canonical(c)[1]
    except (ValueError,TypeError,RecursionError,UnicodeError) as exc:raise ValueError("invalid acquisition checkpoint values") from exc
    if actual_digest!=digest:raise ValueError("acquisition checkpoint digest mismatch")
    if not isinstance(c["panels"],list) or not 2<=len(c["panels"])<=MAX_PANELS or any(not isinstance(x,dict) or not PANEL_FIELDS<=set(x) for x in c["panels"]):
        raise ValueError("invalid acquisition panel references")
    spec={k:c[k] for k in SCOPE if k!="panels"}
    spec["panels"]=[{k:p[k] for k in PANEL_FIELDS} for p in c["panels"]]
    result=_resolve(spec,project_read,report_read,cursor=_instant(c["cursor_at"]),pins=c["pins"])
    if result["checkpoint"]!=c or result["checkpoint_sha256"]!=digest:
        raise ValueError("acquisition checkpoint source or layout changed")
    return result
