"""Read-only deployment evidence for private active Upstox archive.

This is a catalogue/schema *report*, never a runtime admission gate, migration,
data reader, provider client, or authorization. It accepts an already-authorized
read-only psycopg transaction and internally supplied metadata; no credentials,
network, staged file, or production table payload is requested here.
"""
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from hashlib import sha256
from pathlib import Path
import json
import re
from urllib.parse import quote

from alembic.script import ScriptDirectory
from pg_migrate import HEADS, ROOT, config_for

HEX=re.compile(r"[0-9a-f]{64}\Z")
ACTIVE="upstox_active_minute_batches"
LEGACY="upstox_minute_batches"
PACKED="packed_option_archive"
CORE_ROLES=("gb_core_runtime","gb_identity_runtime","gb_account_admin","gb_market_reader","gb_market_ingest")
MARKET_ROLES=("gb_market_reader","gb_market_ingest","gb_core_runtime")
PRIVILEGES=("SELECT","INSERT","UPDATE","DELETE","TRUNCATE","REFERENCES","TRIGGER")
ACTIVE_COLUMNS=(
    ("owner_id","uuid"),("account_id","uuid"),("instrument","text"),("kind","text"),
    ("series_key","text"),("trade_day","date"),("content_digest","text"),
    ("evidence_digest","text"),("payload","jsonb"),("stored_at","timestamp with time zone"),
)
LEGACY_KINDS=frozenset(("spot","expired_option","expired_future"))
ACTIVE_KINDS=frozenset(("active_future","active_option"))

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)

def digest(value):
    return sha256(canonical(value).encode()).hexdigest()

def _parents(value):
    if value is None:return []
    return sorted(value if isinstance(value,(tuple,list)) else [value])

def repository_lineage(target):
    """Exact repo migration sources only; never inspect external directories."""
    if target not in HEADS:raise ValueError("unknown migration target")
    root=(ROOT/target/"versions").resolve()
    rows=[]
    for item in ScriptDirectory.from_config(config_for(target)).walk_revisions():
        path=Path(item.path)
        if path.is_symlink() or path.resolve().parent!=root or path.suffix!=".py":
            raise ValueError("unexpected repository migration source")
        rows.append(dict(revision=item.revision,parents=_parents(item.down_revision),
                         filename=path.name,sha256=sha256(path.read_bytes()).hexdigest()))
    return sorted(rows,key=lambda x:x["revision"])

def _manifest(rows):
    if not isinstance(rows,list) or not rows or len(rows)>512:
        raise ValueError("invalid migration evidence manifest")
    result={}
    for row in rows:
        if not isinstance(row,dict) or set(row)!={"revision","parents","filename","sha256"}:
            raise ValueError("invalid migration evidence row")
        label,parents,name,checksum=(row[k] for k in ("revision","parents","filename","sha256"))
        if (not isinstance(label,str) or not re.fullmatch(r"(?:core|market)_[a-zA-Z0-9_]{3,96}",label)
                or not isinstance(parents,list) or len(parents)>8 or any(
                    not isinstance(p,str) or not re.fullmatch(r"(?:core|market)_[a-zA-Z0-9_]{3,96}",p) for p in parents)
                or len(set(parents))!=len(parents) or label in parents or label in result
                or not isinstance(name,str) or not re.fullmatch(r"[a-zA-Z0-9_]{1,120}\.py",name)
                or not isinstance(checksum,str) or not HEX.fullmatch(checksum)):
            raise ValueError("invalid migration evidence row")
        result[label]=dict(row,parents=sorted(parents))
    return result

def compare_lineage(target,observed,*,reference=None):
    """Same numeric revision alone is never evidence of same schema lineage."""
    expected=_manifest(repository_lineage(target) if reference is None else reference)
    if observed is None:return dict(state="unverified",same=[],different=[],unknown=[],missing=sorted(expected))
    actual=_manifest(observed)
    if any(not label.startswith(target+"_") or any(not p.startswith(target+"_") for p in row["parents"])
           for label,row in actual.items()):
        raise ValueError("cross-database migration evidence")
    common=set(expected)&set(actual)
    same=sorted(k for k in common if expected[k]==actual[k])
    different=sorted(k for k in common if expected[k]!=actual[k])
    unknown=sorted(set(actual)-set(expected));missing=sorted(set(expected)-set(actual))
    state="diverged" if different or unknown else "incomplete" if missing else "matches"
    return dict(state=state,same=same,different=different,unknown=unknown,missing=missing)

def _require_read_only(connection):
    value=connection.execute("SHOW transaction_read_only").fetchone()
    if value!=("on",):raise ValueError("explicit read-only transaction required")

def _table(connection,schema,name,roles):
    found=connection.execute("""SELECT c.oid,c.relkind::text,c.relrowsecurity,c.relforcerowsecurity
        FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=%s AND c.relname=%s""",(schema,name)).fetchone()
    if found is None:return None
    oid,kind,rls,forced=found
    columns=[list(row) for row in connection.execute("""SELECT a.attname,pg_catalog.format_type(a.atttypid,a.atttypmod),
        a.attnotnull,coalesce(pg_catalog.pg_get_expr(d.adbin,d.adrelid),'')
        FROM pg_catalog.pg_attribute a LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
        WHERE a.attrelid=%s AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum""",(oid,)).fetchall()]
    constraints=[list(row) for row in connection.execute("""SELECT conname,contype::text,convalidated,
        pg_catalog.pg_get_constraintdef(oid)
        FROM pg_catalog.pg_constraint WHERE conrelid=%s ORDER BY conname""",(oid,)).fetchall()]
    policies=[list(row) for row in connection.execute("""SELECT polname,polcmd::text,polpermissive,
        ARRAY(SELECT CASE WHEN r=0 THEN 'PUBLIC' ELSE pg_catalog.pg_get_userbyid(r) END
            FROM unnest(polroles) r ORDER BY 1),
        pg_catalog.pg_get_expr(polqual,polrelid),pg_catalog.pg_get_expr(polwithcheck,polrelid)
        FROM pg_catalog.pg_policy WHERE polrelid=%s ORDER BY polname""",(oid,)).fetchall()]
    indexes=[list(row) for row in connection.execute("""SELECT i.relname,pg_catalog.pg_get_indexdef(i.oid),
        x.indisvalid,x.indisready FROM pg_catalog.pg_index x
        JOIN pg_catalog.pg_class i ON i.oid=x.indexrelid WHERE x.indrelid=%s ORDER BY i.relname""",(oid,)).fetchall()]
    triggers=[list(row) for row in connection.execute("""SELECT tgname,tgenabled::text,pg_catalog.pg_get_triggerdef(oid)
        FROM pg_catalog.pg_trigger WHERE tgrelid=%s AND NOT tgisinternal ORDER BY tgname""",(oid,)).fetchall()]
    public=[row[0] for row in connection.execute("""SELECT privilege_type FROM pg_catalog.pg_class c,
        LATERAL pg_catalog.aclexplode(coalesce(c.relacl,pg_catalog.acldefault('r',c.relowner))) a
        WHERE c.oid=%s AND a.grantee=0 ORDER BY privilege_type""",(oid,)).fetchall()]
    public_columns=[list(row) for row in connection.execute("""SELECT a.attname,x.privilege_type
        FROM pg_catalog.pg_attribute a,LATERAL pg_catalog.aclexplode(a.attacl) x
        WHERE a.attrelid=%s AND a.attnum>0 AND NOT a.attisdropped AND x.grantee=0 ORDER BY a.attname,x.privilege_type""",(oid,)).fetchall()]
    rights={}
    for role in roles:
        if connection.execute("SELECT 1 FROM pg_catalog.pg_roles WHERE rolname=%s",(role,)).fetchone() is None:
            rights[role]=None;continue
        allowed=[]
        for privilege in PRIVILEGES:
            if connection.execute("SELECT pg_catalog.has_table_privilege(%s::name,%s::oid,%s::text)",(role,oid,privilege)).fetchone()[0]:
                allowed.append(privilege)
        column_rights=[]
        for privilege in ("SELECT","INSERT","UPDATE","REFERENCES"):
            if connection.execute("SELECT pg_catalog.has_any_column_privilege(%s::name,%s::oid,%s::text)",(role,oid,privilege)).fetchone()[0]:
                column_rights.append(privilege)
        rights[role]=dict(table=allowed,any_column=column_rights)
    witness=dict(kind=kind,rls=rls,forced=forced,columns=columns,constraints=constraints,policies=policies,
                 indexes=indexes,triggers=triggers,public=public,public_columns=public_columns,rights=rights)
    return dict(witness,sha256=digest(witness))

def inspect_catalogue(connection,target):
    """Catalogue/version rows only. No account/user/market/staged payload reads."""
    if target not in HEADS:raise ValueError("unknown catalogue target")
    _require_read_only(connection)
    revisions=connection.execute("SELECT version_num FROM public.alembic_version ORDER BY version_num").fetchall()
    revision=revisions[0][0] if len(revisions)==1 else None
    if target=="core":
        return dict(target=target,revision=revision,legacy=_table(connection,"gb_private",LEGACY,CORE_ROLES),
                    active=_table(connection,"gb_private",ACTIVE,CORE_ROLES))
    return dict(target=target,revision=revision,packed=_table(connection,"gb_market",PACKED,MARKET_ROLES),
                calendar_days=_table(connection,"gb_market","reviewed_session_days",MARKET_ROLES),
                calendar_sources=_table(connection,"gb_market","reviewed_session_sources",MARKET_ROLES))

def table_digest_valid(value):
    return (isinstance(value,dict) and isinstance(value.get("sha256"),str) and HEX.fullmatch(value["sha256"])
            and digest({k:v for k,v in value.items() if k!="sha256"})==value["sha256"])

def _kind_values(table):
    if not isinstance(table,dict):return None
    checks=[c[3] for c in table.get("constraints",[]) if len(c)==4 and c[1]=="c" and c[2] is True
            and (c[0]=="upx_batch_kind" or "kind = ANY" in c[3])]
    if len(checks)!=1:return None
    collapsed=re.sub(r"\s+"," ",checks[0])
    match=re.fullmatch(r"CHECK \(\(kind = ANY \(ARRAY\[(.*)\]\)\)\)",collapsed)
    if not match:return None
    values=match.group(1).split(", ")
    if not all(re.fullmatch(r"'[a-z_]+'::text",x) for x in values):return None
    return frozenset(x.split("'")[1] for x in values)

def _active_minimum(table):
    if not table_digest_valid(table) or table.get("kind")!="r" or table.get("rls") is not True or table.get("forced") is not True:
        return False
    cols=table.get("columns")
    if not isinstance(cols,list) or len(cols)!=len(ACTIVE_COLUMNS) or any(
            len(row)!=4 or tuple(row[:2])!=expected or row[2] is not True
            for row,expected in zip(cols,ACTIVE_COLUMNS)):
        return False
    if table.get("public") or table.get("public_columns") or _kind_values(table)!=ACTIVE_KINDS:
        return False
    rights=table.get("rights",{})
    if rights.get("gb_core_runtime")!={"table":["SELECT","INSERT"],"any_column":["SELECT","INSERT"]}:
        return False
    if any(rights.get(role)!={"table":[],"any_column":[]} for role in CORE_ROLES if role!="gb_core_runtime"):
        return False
    constraints=table.get("constraints",[])
    if any(c[2] is not True for c in constraints):return False
    definitions={c[3] for c in constraints}
    if not {"PRIMARY KEY (owner_id, account_id, instrument, kind, series_key, trade_day)",
            "UNIQUE (owner_id, account_id, series_key, trade_day)",
            "FOREIGN KEY (owner_id, account_id) REFERENCES gb_private.broker_accounts(owner_id, account_id) ON DELETE CASCADE"}<=definitions:
        return False
    policy=table.get("policies")
    if not isinstance(policy,list) or len(policy)!=1:return False
    row=policy[0]
    if len(row)!=6 or row[:4]!=["scoped_owner","*",True,["gb_core_runtime"]] or not isinstance(row[4],str) or row[4]!=row[5]:
        return False
    # Structural minimum only. Exact fingerprint comparison to trusted
    # reversible disposable reference is still mandatory below.
    return "owner_id" in row[4] and "gb.user_id" in row[4]

def _aware(value):
    try:
        when=datetime.fromisoformat(value)
        return when if when.utcoffset() is not None else None
    except (TypeError,ValueError):return None

def artifact_blockers(metadata,*,now=None):
    """Metadata admission gaps only; never certify raw bytes or account proof."""
    if metadata is None:return ["artifact_metadata_missing"]
    if not isinstance(metadata,dict):raise ValueError("invalid artifact metadata")
    now=now or datetime.now(timezone.utc)
    if not isinstance(now,datetime) or now.utcoffset() is None:raise ValueError("aware clock required")
    failures=[]
    if metadata.get("response_scope")!="raw_exact_day":
        failures.append("raw_exact_day_required")
    for key in ("bod_sha256","raw_response_sha256","profile_receipt_sha256","persistent_budget_receipt_sha256"):
        if not isinstance(metadata.get(key),str) or not HEX.fullmatch(metadata[key]):
            failures.append(key+"_missing")
    modified=_aware(metadata.get("bod_last_modified_at"));acquired=_aware(metadata.get("bod_acquired_at"))
    received=_aware(metadata.get("response_received_at"))
    for key,value in (("bod_last_modified_at",modified),("bod_acquired_at",acquired),("response_received_at",received)):
        if value is None:failures.append(key+"_missing")
    if modified and acquired and received and (not modified<=acquired<=received<=now
            or acquired-modified>timedelta(hours=48) or received-acquired>timedelta(hours=48)):
        failures.append("acquisition_chronology_invalid")
    day,key=metadata.get("trade_day"),metadata.get("source_key")
    try:
        valid_day=isinstance(day,str) and datetime.strptime(day,"%Y-%m-%d").date().isoformat()==day
    except ValueError:valid_day=False
    if not valid_day or not isinstance(key,str) or not re.fullmatch(r"(?:NSE|BSE)_FO\|[0-9]{1,20}",key):
        failures.append("exact_request_scope_missing")
    elif metadata.get("request_url")!="https://api.upstox.com/v3/historical-candle/"+quote(key,safe="")+"/minutes/1/"+day+"/"+day:
        failures.append("exact_request_scope_mismatch")
    if valid_day and received and day>=received.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat():
        failures.append("completed_historical_day_required")
    binding=metadata.get("selected_account_binding")
    if (not isinstance(binding,dict) or type(binding.get("routing_revision")) is not int or binding["routing_revision"]<0
            or _aware(binding.get("credential_updated_at")) is None):
        failures.append("selected_account_binding_missing")
    elif received and _aware(binding["credential_updated_at"])>received:
        failures.append("selected_account_binding_chronology_invalid")
    return failures

def classify(core,market,*,observed_lineage=None,reference_catalogue=None,artifact=None,now=None):
    """Explain compatibility gaps. Never authorize publication or deployment."""
    if core.get("target")!="core" or market.get("target")!="market":raise ValueError("unexpected catalogue targets")
    failures=[];lineage={}
    observed_lineage=observed_lineage or {}
    for target,observed in (("core",core),("market",market)):
        if observed.get("revision")!=HEADS[target]:
            failures.append(target+"_revision_mismatch")
        result=compare_lineage(target,observed_lineage.get(target));lineage[target]=result
        if result["state"]!="matches":failures.append(target+"_lineage_"+result["state"])
    legacy=core.get("legacy")
    if legacy is None:failures.append("legacy_archive_missing")
    elif not table_digest_valid(legacy):failures.append("legacy_catalogue_witness_invalid")
    if _kind_values(legacy)==LEGACY_KINDS:legacy_scope="spot_and_expired_only"
    elif _kind_values(legacy)==LEGACY_KINDS|ACTIVE_KINDS:legacy_scope="legacy_active_format_not_compatible"
    else:legacy_scope="unknown"
    active=core.get("active")
    if active is None:
        failures.extend(("separate_active_archive_missing","legacy_archive_not_active_namespace"))
    elif not _active_minimum(active):
        failures.append("active_archive_structural_mismatch")
    if not isinstance(reference_catalogue,dict) or not all(isinstance(reference_catalogue.get(k),dict) for k in ("core","market")):
        failures.append("trusted_disposable_catalogue_reference_missing")
    else:
        for target,catalogue,keys in (("core",core,("legacy","active")),
                                     ("market",market,("calendar_days","calendar_sources"))):
            for key in keys:
                expected=reference_catalogue[target].get(key);actual=catalogue.get(key)
                if not table_digest_valid(expected) or not table_digest_valid(actual) or expected["sha256"]!=actual["sha256"]:
                    failures.append(key+"_catalogue_fingerprint_mismatch")
    artifacts=artifact_blockers(artifact,now=now)
    return dict(state="blocked" if failures or artifacts else "catalogue_metadata_matches_only",
                schema_blockers=failures,artifact_blockers=artifacts,
                revisions=dict(core=core.get("revision"),market=market.get("revision")),lineage=lineage,
                legacy_scope=legacy_scope,packed_market_present=market.get("packed") is not None,
                allowed_storage="separate_active_archive_only",artifact_bytes_verified=False,
                profile_binding_verified=False,budget_witness_verified=False,
                authorizes_mutation=False,authorizes_deployment=False,live=False,execution_eligible=False)
