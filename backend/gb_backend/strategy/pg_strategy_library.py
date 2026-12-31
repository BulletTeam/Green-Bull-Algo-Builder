"""Immutable saved strategy revisions. Public codes expose settings only to signed-in users."""
from copy import deepcopy
import hashlib
import json
import secrets
from uuid import UUID,uuid4,uuid5
from sqlalchemy import text
from desk_auth import Denied

INSTRUMENTS=("N50","BN","SEN","FIN","MAPPED")
FIELDS="strategy_id,code,name,instrument,revision_hash,is_public,visibility_revision"
METADATA_FIELDS=FIELDS+",settings #>> '{general,secondary_index}' AS secondary_index"
FORBIDDEN={"apikey","accesstoken","refreshtoken","authtoken","token","totp","totpsecret",
           "password","secret","clientsecret","consumerkey","mpin","credentials",
           "ownerid","accountid","dataaccountid","backupaccountid","executionaccountid","routebinding"}

def _q(c,sql,**params):
    return c.execute(text(sql),params)

def _public(row):
    secondary=row.get("secondary_index")
    if secondary is None and isinstance(row.get("settings"),dict):secondary=row["settings"]["general"].get("secondary_index")
    return {**({"secondary_index":secondary,"research_only":True} if secondary is not None else {}),"source_id":str(row["strategy_id"]),"strategy_id":str(row["strategy_id"]),
            "snapshot_hash":row["revision_hash"],"name":row["name"],"instrument":row["instrument"],
            "code":row["code"],"is_public":row["is_public"],"visibility_revision":row["visibility_revision"]}

def _validate(name,instrument,settings):
    if not isinstance(name,str) or not 1<=len(name.strip())<=100 or instrument not in INSTRUMENTS:
        raise Denied("invalid_strategy")
    if (not isinstance(settings,dict) or set(settings)!={"general","ind","cases"}
            or not isinstance(settings["general"],dict) or not isinstance(settings["ind"],dict)
            or not isinstance(settings["cases"],list) or len(settings["cases"])>32
            or any(not isinstance(case,dict) for case in settings["cases"])):
        raise Denied("invalid_strategy")
    if instrument == "MAPPED":
        from .mapped_session import validate_binding
        try:
            validate_binding(settings["general"].get("mapped_series"))
        except ValueError:
            raise Denied("invalid_strategy") from None
    elif "mapped_series" in settings["general"]:
        raise Denied("invalid_strategy")
    secondary=settings["general"].get("secondary_index")
    if "secondary_index" in settings["general"]:
        if (not isinstance(secondary,str) or secondary not in INSTRUMENTS[:-1] or
                instrument not in INSTRUMENTS[:-1] or secondary==instrument or
                settings["general"].get("chart","spot")!="spot"):
            raise Denied("invalid_secondary_index")
    def walk(value,depth=0):
        if depth>24:raise Denied("invalid_strategy")
        if isinstance(value,dict):
            for k,v in value.items():
                if not isinstance(k,str) or "".join(x for x in k.lower() if x.isalnum()) in FORBIDDEN:
                    raise Denied("strategy_contains_private_configuration")
                walk(v,depth+1)
        elif isinstance(value,list):
            for v in value:walk(v,depth+1)
    walk(settings)
    # Formula fields have specific executable grammar. Existing legacy
    # snapshots retain their raw hash and are not re-normalized on load.
    for case in settings["cases"]:
        for part in ("entry","exit"):
            rows=case.get(part,[])
            if not isinstance(rows,list):continue
            for slot in rows:
                if not isinstance(slot,dict):continue
                references={slot[k] for k in ("l","r") if isinstance(slot.get(k),str)}
                if "left_formula" in slot or "right_formula" in slot:
                    from .setup_scan import engine_module
                    try:
                        engine=engine_module()
                        for side in ("left","right"):
                            formula=engine.condition_formula(slot,side)
                            if formula:references.update(engine.formula_tree(formula)[1])
                    except ValueError:
                        raise Denied("invalid_strategy_formula") from None
                if references & {"ref_open","ref_high","ref_low","ref_close","ref_volume"} and secondary is None:
                    raise Denied("secondary_index_binding_required")
    try:
        raw=json.dumps(settings,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
    except (TypeError,ValueError,RecursionError):
        raise Denied("invalid_strategy") from None
    if len(raw.encode("utf-8"))>128*1024:raise Denied("invalid_strategy")
    return name.strip(),raw,hashlib.sha256(raw.encode("utf-8")).hexdigest()


def revision_hash_valid(value):
    return (isinstance(value,str) and len(value)==64
            and all(ch in "0123456789abcdef" for ch in value))


def verify_saved_revision(row):
    """Fail closed if the retained settings no longer hash to their immutable revision."""
    _,_,actual=_validate(row["name"],row["instrument"],row["settings"])
    expected=row["revision_hash"]
    if not revision_hash_valid(expected) or actual!=expected:
        raise Denied("strategy_revision_conflict")
    return row


def own_items(c,owner):
    rows=_q(c,f"""SELECT {METADATA_FIELDS}
        FROM gb_private.strategy_library WHERE owner_id=:u AND archived_at IS NULL
        ORDER BY created_at DESC,strategy_id LIMIT 101""",u=owner).mappings().all()
    return {"items":[_public(x) for x in rows[:100]],
            "truncated":len(rows)>100}

def save(c,owner,name,instrument,settings,*,strategy_id=None):
    name,raw,digest=_validate(name,instrument,settings)
    sid=strategy_id or uuid4()
    for _ in range(5):
        code=str(10**23+secrets.randbelow(9*10**23))
        row=_q(c,f"""INSERT INTO gb_private.strategy_library
          (strategy_id,owner_id,code,name,instrument,revision_hash,settings)
          VALUES(:sid,:u,:code,:name,:inst,:hash,CAST(:raw AS jsonb))
          ON CONFLICT DO NOTHING RETURNING {METADATA_FIELDS}""",sid=sid,u=owner,code=code,
          name=name,inst=instrument,hash=digest,raw=raw).mappings().first()
        if row is not None:return _public(row)
        old=_q(c,f"""SELECT {METADATA_FIELDS},archived_at FROM gb_private.strategy_library
            WHERE owner_id=:u AND strategy_id=:sid""",u=owner,sid=sid).mappings().first()
        if old is not None:
            if old["archived_at"] is not None:raise Denied("strategy_archived")
            if old["revision_hash"]!=digest or old["instrument"]!=instrument:
                raise Denied("strategy_revision_conflict")
            return _public(old)
    raise Denied("strategy_code_unavailable")

def adopt(c,owner,source_id,strategy_id,snapshot_hash,template):
    # Repeated saves of the identical archive revision retain the same code.
    sid=uuid5(owner,"archive:"+str(source_id)+":"+strategy_id+":"+snapshot_hash)
    return save(c,owner,template["name"],template["instrument"],template["settings"],strategy_id=sid)

def visibility(c,owner,strategy_id,public,revision):
    try:sid=UUID(strategy_id)
    except (TypeError,ValueError,AttributeError):raise Denied("invalid_id") from None
    if type(public) is not bool or type(revision) is not int or not 1<=revision<2147483647:
        raise Denied("invalid_revision")
    row=_q(c,f"""UPDATE gb_private.strategy_library SET is_public=:p,visibility_revision=visibility_revision+1
       WHERE owner_id=:u AND strategy_id=:sid AND visibility_revision=:r AND archived_at IS NULL RETURNING {METADATA_FIELDS}""",
       u=owner,sid=sid,p=public,r=revision).mappings().first()
    if row is None:raise Denied("not_found")
    return _public(row)

def import_code(c,owner,code):
    if not isinstance(code,str) or len(code)!=24 or not code.isascii() or not code.isdigit() or code[0]=="0":
        raise Denied("invalid_strategy_code")
    row=_q(c,"""SELECT name,instrument,settings,revision_hash FROM gb_private.strategy_library
         WHERE code=:code AND is_public AND archived_at IS NULL""",code=code).mappings().first()
    if row is None:raise Denied("not_found")
    verify_saved_revision(row)
    return save(c,owner,row["name"],row["instrument"],row["settings"])

def export_owned(c,owner,strategy_id):
    try:sid=UUID(strategy_id)
    except (TypeError,ValueError,AttributeError):raise Denied("invalid_id") from None
    row=_q(c,f"""SELECT {FIELDS},settings FROM gb_private.strategy_library
       WHERE owner_id=:u AND strategy_id=:sid AND archived_at IS NULL""",u=owner,sid=sid).mappings().first()
    if row is None:raise Denied("not_found")
    verify_saved_revision(row)
    return {**_public(row),"settings":row["settings"]}

def own_selected(c,owner,source_id,strategy_id,snapshot_hash):
    if source_id!=strategy_id or not revision_hash_valid(snapshot_hash):return None
    try:sid=UUID(source_id)
    except (TypeError,ValueError,AttributeError):return None
    row=_q(c,"""SELECT strategy_id,name,instrument,settings,revision_hash FROM gb_private.strategy_library
       WHERE owner_id=:u AND strategy_id=:sid AND revision_hash=:h AND archived_at IS NULL""",
       u=owner,sid=sid,h=snapshot_hash).mappings().first()
    if row is None:return None
    verify_saved_revision(row)
    return {"strategy_id":str(row["strategy_id"]),"name":row["name"],
            "instrument":row["instrument"],"settings":deepcopy(row["settings"])}


def archive(c,owner,strategy_id,revision):
    """Remove from runnable library without destroying historical revisions."""
    try:sid=UUID(strategy_id)
    except (TypeError,ValueError,AttributeError):raise Denied("invalid_id") from None
    if type(revision) is not int or not 1<=revision<2147483647:
        raise Denied("invalid_revision")
    row=_q(c,f"""UPDATE gb_private.strategy_library
        SET archived_at=clock_timestamp(),is_public=false,visibility_revision=visibility_revision+1
        WHERE owner_id=:u AND strategy_id=:sid AND visibility_revision=:r AND archived_at IS NULL
        RETURNING {METADATA_FIELDS}""",u=owner,sid=sid,r=revision).mappings().first()
    if row is None:raise Denied("not_found")
    return {**_public(row),"archived":True}


def lock_active_revision(c,owner,strategy_id,revision_hash,*,instrument=None):
    """Linearize HTTP run creation with archive in the checkpoint transaction."""
    if not revision_hash_valid(revision_hash):raise Denied("invalid_strategy")
    row=_q(c,"""SELECT strategy_id,name,instrument,settings,revision_hash FROM gb_private.strategy_library
        WHERE owner_id=:u AND strategy_id=:sid AND revision_hash=:h AND archived_at IS NULL
        AND (CAST(:inst AS text) IS NULL OR instrument=:inst)
        FOR SHARE""",u=owner,sid=strategy_id,h=revision_hash,inst=instrument).mappings().first()
    if row is None:raise Denied("not_found")
    return verify_saved_revision(row)
