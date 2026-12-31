"""Read-only linked historical replay over exact immutable owned reports.

The caller supplies authenticated project-revision and research-report readers;
this module has no market/provider/strategy execution access. Checkpoints bind
the immutable owned references, not uploaded prices or latest market data.
"""
from bisect import bisect_right
from datetime import date, datetime
from hashlib import sha256
import json
import re

from .instrument_research import MAX_BARS, _validated_ohlc
from .lab_layout import ident, validate
from .research_evidence import canonical
from .research_replay import Observation, ReplayClock
from .linked_engine_replay import ENGINES, engine_frames

VERSION=1
FORMAT="greenbull-linked-historical-replay-v1"
MODE="retrospective_observed_dates"
MAX_PANELS=8
MAX_PINS=12
MAX_FILE_BYTES=16384
SUPPORTED={"chart":"stored_chart_prefix_v1","table":"observation_table_prefix_v1","timeline":"evidence_timeline_prefix_v1",**ENGINES}
SCOPE={"project_id","project_revision","project_sha256","lab_id","group_id","panels"}
PANEL_FIELDS={"panel_id","report_id","report_sha256"}


def _fields(value,keys):
    if not isinstance(value,dict) or set(value)!=keys:
        raise ValueError("invalid linked replay fields")


def _digest(value):
    if not isinstance(value,str) or not re.fullmatch("[0-9a-f]{64}",value):
        raise ValueError("invalid linked replay evidence hash")
    return value


def _day(value):
    if not isinstance(value,str) or len(value)!=10:
        raise ValueError("invalid replay observation day")
    try:day=date.fromisoformat(value)
    except ValueError:raise ValueError("invalid replay observation day") from None
    if day.isoformat()!=value:
        raise ValueError("invalid replay observation day")
    return value


def _instant(day):
    # Date ordinal only, not an inferred exchange close or effective time.
    return _day(day)+"T00:00:00.000000+00:00"


def _timestamp(value):
    if value is None:return None
    if not isinstance(value,str) or len(value)>64:
        raise ValueError("invalid stored acquisition time")
    try:stamp=datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError:raise ValueError("invalid stored acquisition time") from None
    if stamp.utcoffset() is None:raise ValueError("unknown acquisition timezone")
    return value


def _scope(body):
    _fields(body,SCOPE)
    revision=body["project_revision"]
    if type(revision) is not int or not 1<=revision<2**53-1:
        raise ValueError("saved project revision required")
    selection=body["panels"]
    if not isinstance(selection,list) or not 2<=len(selection)<=MAX_PANELS:
        raise ValueError("select two to eight linked historical panels")
    refs={}
    for row in selection:
        _fields(row,PANEL_FIELDS)
        panel=ident(row["panel_id"])
        if panel in refs:raise ValueError("duplicate linked panel")
        refs[panel]=dict(panel_id=panel,report_id=ident(row["report_id"]),
                         report_sha256=_digest(row["report_sha256"]))
    return dict(project_id=ident(body["project_id"]),project_revision=revision,
                project_sha256=_digest(body["project_sha256"]),lab_id=ident(body["lab_id"]),
                group_id=ident(body["group_id"]),panels=refs)


def _project(scope,reader):
    project=reader(scope["project_id"],scope["project_revision"])
    if (not isinstance(project,dict) or project.get("project_id")!=scope["project_id"] or
            project.get("revision")!=scope["project_revision"] or
            project.get("evidence_sha256")!=scope["project_sha256"] or
            project.get("live") is not False or project.get("execution_eligible") is not False):
        raise ValueError("saved project revision mismatch")
    if canonical({k:v for k,v in project.items() if k not in ("current","evidence_sha256")})[1]!=scope["project_sha256"]:
        raise ValueError("saved project integrity failure")
    layout=validate(project["layout"])
    if layout!=project["layout"]:raise ValueError("noncanonical project layout")
    lab=next((x for x in layout["labs"] if x["id"]==scope["lab_id"]),None)
    if lab is None or lab["kind"] not in ("stock","portfolio"):
        raise ValueError("stock or portfolio historical linked Lab required")
    group=next((g for g in lab.get("groups",[]) if g["id"]==scope["group_id"]),None)
    if group is None:raise ValueError("saved linked panel group unavailable")
    selected=[]
    for position,panel in enumerate(lab["panels"]):
        if panel["id"] not in scope["panels"]:continue
        if panel.get("group_id")!=group["id"] or panel["tool"] not in SUPPORTED:
            raise ValueError("linked replay panel incompatible with stored group")
        selected.append((position,panel))
    if len(selected)!=len(scope["panels"]):
        raise ValueError("selected linked panel unavailable")
    return project,lab,group,selected


def _report(ref,group,reader):
    receipt=reader(ref["report_id"])
    if (not isinstance(receipt,dict) or receipt.get("report_id")!=ref["report_id"] or
            receipt.get("evidence_sha256")!=ref["report_sha256"] or receipt.get("private") is not True):
        raise ValueError("private immutable report mismatch")
    report=receipt.get("report")
    if not isinstance(report,dict):raise ValueError("invalid immutable report")
    raw,digest=canonical(report)
    if (digest!=ref["report_sha256"] or receipt.get("canonical_json")!=raw or len(raw.encode("utf-8"))>524288):
        raise ValueError("immutable research report integrity failure")
    if (_timestamp(receipt.get("created_at")) is None or report.get("timeframe")!="daily" or
            report.get("live") is not False or report.get("execution_eligible") is not False or
            report.get("status")!="stored_history"):
        raise ValueError("daily stored research report required")
    identity=report.get("instrument")
    if not isinstance(identity,dict) or set(identity)!={"id","isin"}:
        raise ValueError("exact saved instrument identity required")
    instrument_id=ident(identity["id"]);isin=identity["isin"]
    if not isinstance(isin,str) or not re.fullmatch("[A-Z]{2}[A-Z0-9]{9}[0-9]",isin):
        raise ValueError("invalid saved ISIN")
    allowed={(m["exchange"],m["symbol"]) for m in group["context"]["members"]}
    symbol,exchange=report.get("symbol"),report.get("exchange")
    if (exchange,symbol) not in allowed:raise ValueError("report outside saved linked selection")
    source=report.get("source")
    if not isinstance(source,str) or not 1<=len(source)<=128:
        raise ValueError("invalid saved source")
    bars=report.get("bars")
    if not isinstance(bars,list) or not 1<=len(bars)<=MAX_BARS or any(not isinstance(bar,dict) for bar in bars) or report.get("as_of")!=bars[-1].get("day"):
        raise ValueError("invalid saved observation scope")
    _validated_ohlc(bars)
    observations=[]
    for bar in bars:
        day=_day(bar["day"])
        acquisition=_timestamp(bar.get("fetched_at"))
        volume=bar.get("volume")
        if "volume" not in bar or (volume is not None and
                (not isinstance(volume,str) or not re.fullmatch("[0-9]{1,19}",volume) or int(volume)>2**63-1)):
            raise ValueError("invalid saved volume evidence")
        payload=canonical(bar)[0].encode("utf-8")
        observations.append(Observation(_instant(day),acquisition,None,payload,sha256(payload).hexdigest(),verified=False))
    meta=dict(exchange=exchange,symbol=symbol,instrument=dict(id=instrument_id,isin=isin),
              source=source,report_as_of=report["as_of"],report_created_at=receipt["created_at"])
    return meta,bars,tuple(observations),report


def _resolve(spec,project_read,report_read,*,cursor=None,pins=None):
    scope=_scope(spec)
    project,lab,group,selected=_project(scope,project_read)
    sources=[];panels=[];refs=[];by_report={};by_engine={}
    for position,panel in selected:
        ref=scope["panels"][panel["id"]]
        key=ref["report_id"],ref["report_sha256"]
        if key not in by_report:by_report[key]=_report(ref,group,report_read)
        meta,bars,observations,report=by_report[key]
        identity=dict(ref,**meta,tool=panel["tool"],tool_revision=SUPPORTED[panel["tool"]],
                      panel_layout_sha256=canonical(panel)[1],position=position)
        detail={}
        if panel["tool"] in ENGINES:
            engine_key=key,panel["tool"]
            if engine_key not in by_engine:
                by_engine[engine_key]=engine_frames(panel["tool"],bars,report,meta["report_created_at"])
            frames=by_engine[engine_key]
            identity["engine_frames_sha256"]=canonical(frames)[1]
            detail["engine_frames"]=frames
        refs.append(identity)
        panels.append(dict(identity,layout=panel,rows=bars,**detail))
        sources.append((panel["id"],observations))
    if sum(len(canonical(p.get("engine_frames",[]))[0].encode("utf-8")) for p in panels)>2097152:
        raise ValueError("linked research prefix response exceeds bound")
    timeline=sorted({row.observed_at[:10] for _,values in sources for row in values})
    selected_day=timeline[0] if cursor is None else _day(cursor)
    pins=[] if pins is None else pins
    if (selected_day not in timeline or not isinstance(pins,list) or len(pins)>MAX_PINS or
            any(_day(day) not in timeline for day in pins) or len(pins)!=len(set(pins))):
        raise ValueError("replay cursor or comparison pin outside frozen timeline")
    clock=ReplayClock(tuple(sources),_instant(selected_day),pins=tuple(_instant(p) for p in pins),
                      basis="retrospective_observed")
    if [t[:10] for t in clock.timeline]!=timeline:raise ValueError("linked replay timeline mismatch")
    # ReplayClock validates the immutable timeline, selected cursor and pins
    # once. Each retrospective frame is exactly the latest observed date at or
    # before the cursor, so use a precomputed sorted vector per panel instead
    # of rebuilding and revalidating every clock for every date.
    observed_days=[tuple(row.observed_at[:10] for row in values) for _,values in sources]
    prefix_counts=[[bisect_right(days,day) for days in observed_days] for day in timeline]
    checkpoint=dict(version=VERSION,format=FORMAT,mode=MODE,project_id=scope["project_id"],
                    project_revision=scope["project_revision"],project_sha256=scope["project_sha256"],
                    project_layout_sha256=canonical(project["layout"])[1],lab_id=lab["id"],group_id=group["id"],
                    group_context_sha256=canonical(group["context"])[1],panels=refs,cursor_day=selected_day,pins=pins,
                    point_in_time_verified=False,live=False,execution_eligible=False)
    if len(canonical(checkpoint)[0].encode("utf-8"))>MAX_FILE_BYTES-1024:
        raise ValueError("linked replay checkpoint exceeds bound")
    return dict(checkpoint=checkpoint,checkpoint_sha256=canonical(checkpoint)[1],timeline=timeline,
                prefix_counts=prefix_counts,panels=panels,project_name=project["name"],
                lab_name=lab["name"],group_name=group["name"],point_in_time_verified=False,
                live=False,execution_eligible=False)


def prepare(body,project_read,report_read):
    return _resolve(body,project_read,report_read)


def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError("duplicate checkpoint JSON key")
        result[key]=value
    return result


def _invalid_constant(_):
    raise ValueError("invalid checkpoint JSON constant")


def reopen(file,project_read,report_read):
    if not isinstance(file,str) or not 1<=len(file.encode("utf-8"))<=MAX_FILE_BYTES:
        raise ValueError("linked replay checkpoint file size bound")
    try:envelope=json.loads(file,object_pairs_hook=_unique,parse_constant=_invalid_constant)
    except (TypeError,ValueError,RecursionError) as exc:raise ValueError("invalid linked replay checkpoint file") from exc
    _fields(envelope,{"checkpoint","checkpoint_sha256"})
    c=envelope["checkpoint"];digest=_digest(envelope["checkpoint_sha256"])
    fields=SCOPE|{"version","format","mode","project_layout_sha256","group_context_sha256","cursor_day","pins",
                  "point_in_time_verified","live","execution_eligible"}
    _fields(c,fields)
    if (type(c["version"]) is not int or c["version"]!=VERSION or c["format"]!=FORMAT or c["mode"]!=MODE or
            any(c[k] is not False for k in ("point_in_time_verified","live","execution_eligible"))):
        raise ValueError("unsupported linked replay checkpoint version or mode")
    try:actual_digest=canonical(c)[1]
    except (ValueError,TypeError,RecursionError,UnicodeError) as exc:raise ValueError("invalid checkpoint values") from exc
    if actual_digest!=digest:raise ValueError("linked replay checkpoint integrity failure")
    if not isinstance(c["panels"],list) or not 2<=len(c["panels"])<=MAX_PANELS or any(not isinstance(x,dict) or not PANEL_FIELDS<=set(x) for x in c["panels"]):
        raise ValueError("invalid linked replay panel references")
    spec={key:c[key] for key in SCOPE if key!="panels"}
    spec["panels"]=[{k:p[k] for k in PANEL_FIELDS} for p in c["panels"]]
    result=_resolve(spec,project_read,report_read,cursor=_day(c["cursor_day"]),pins=c["pins"])
    # Reconstruct from authorized saved records to reject a changed project,
    # tool version, source, panel binding, or metadata even if rehashed.
    if result["checkpoint"]!=c or result["checkpoint_sha256"]!=digest:
        raise ValueError("linked replay checkpoint source or layout changed")
    return result
