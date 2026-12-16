
"""Owner-private mutable organization for immutable saved strategy revisions."""
from unicodedata import category, normalize
from uuid import UUID, uuid4

from desk_auth import Denied
from .pg_strategy_library import FIELDS, _public, _q, export_owned, save

FOLDERS = "gb_private.strategy_library_folders"
ORGANIZATION = "gb_private.strategy_library_organization"
LIBRARY = "gb_private.strategy_library"
PREFIXED_FIELDS = ",".join("s."+f for f in FIELDS.split(","))
COPY_SUFFIX = " (copy)"
MAX_FOLDERS = 100
MAX_ITEMS = 100
ORGANIZE_FIELDS = {"strategy_id", "folder", "pinned", "note"}


def _name(x):
    if not isinstance(x,str):
        raise Denied("invalid_folder_name")
    x = normalize("NFC",x).strip()
    if not 1 <= len(x) <= 60 or x.startswith("#") or any(category(ch) in ("Cc","Cs") for ch in x):
        raise Denied("invalid_folder_name")
    return x


def _id(x):
    if not isinstance(x,str):
        raise Denied("invalid_id")
    try:
        return UUID(x)
    except ValueError:
        raise Denied("invalid_id") from None


def _note(x):
    if (not isinstance(x,str) or len(x)>500 or any(
            category(ch) in ("Cc","Cs") and ch not in ("\r","\n","\t") for ch in x)):
        raise Denied("invalid_strategy_note")
    return x


def _folder(c, owner, name, *, exclusive=False):
    lock = "FOR UPDATE" if exclusive else "FOR SHARE"
    row = _q(c,f"""SELECT folder_id,name FROM {FOLDERS}
                    WHERE owner_id=:u AND lower(name)=lower(:n) {lock}""",
             u=owner,n=_name(name)).mappings().first()
    if row is None:
        raise Denied("folder_not_found")
    return row


def _serialize_folders(c, owner):
    # Capacity and case-insensitive rename/create remain correct under two requests.
    _q(c,"""SELECT pg_advisory_xact_lock(
           hashtextextended('gb-library-folders:' || CAST(:u AS text),0))""",u=owner)


def _conflicting_name(c, owner, name, *, except_id=None):
    return _q(c,f"""SELECT 1 FROM {FOLDERS}
         WHERE owner_id=:u AND lower(name)=lower(:n)
           AND (CAST(:exclude AS uuid) IS NULL OR folder_id<>CAST(:exclude AS uuid))""",
              u=owner,n=name,exclude=except_id).scalar_one_or_none() is not None


def folder_create(c, owner, name):
    name = _name(name)
    _serialize_folders(c,owner)
    if _conflicting_name(c,owner,name):
        raise Denied("folder_already_exists")
    if _q(c,f"SELECT count(*) FROM {FOLDERS} WHERE owner_id=:u",u=owner).scalar_one() >= MAX_FOLDERS:
        raise Denied("folder_limit")
    _q(c,f"INSERT INTO {FOLDERS}(owner_id,folder_id,name) VALUES(:u,:fid,:n)",
       u=owner,fid=uuid4(),n=name)
    return {"name":name}


def folder_rename(c, owner, name, new_name):
    new_name = _name(new_name)
    _serialize_folders(c,owner)
    row = _folder(c,owner,name,exclusive=True)
    if _conflicting_name(c,owner,new_name,except_id=row["folder_id"]):
        raise Denied("folder_already_exists")
    _q(c,f"""UPDATE {FOLDERS} SET name=:n,updated_at=clock_timestamp()
                   WHERE owner_id=:u AND folder_id=:fid""",
       u=owner,fid=row["folder_id"],n=new_name)
    return {"name":new_name}


def folder_remove(c, owner, name):
    _serialize_folders(c,owner)
    row = _folder(c,owner,name,exclusive=True)
    # The FK does not cascade. Both active and archived items become unfiled.
    count = _q(c,f"""UPDATE {ORGANIZATION} SET folder_id=NULL,updated_at=clock_timestamp()
                        WHERE owner_id=:u AND folder_id=:fid""",
               u=owner,fid=row["folder_id"]).rowcount
    _q(c,f"DELETE FROM {FOLDERS} WHERE owner_id=:u AND folder_id=:fid",
       u=owner,fid=row["folder_id"])
    return {"name":row["name"],"unfiled":count}


def _active(c, owner, sid):
    row = _q(c,f"""SELECT {FIELDS} FROM {LIBRARY}
                WHERE owner_id=:u AND strategy_id=:sid AND archived_at IS NULL FOR SHARE""",
             u=owner,sid=sid).mappings().first()
    if row is None:
        raise Denied("not_found")
    return row


def _presentation(row):
    return {**_public(row),"folder":row["folder"],"pinned":row["pinned"],"note":row["note"],
            "archived":row["archived_at"] is not None}


def _list(c, owner, archived):
    condition = "IS NOT NULL" if archived else "IS NULL"
    rows = _q(c,f"""SELECT {PREFIXED_FIELDS},s.archived_at,f.name AS folder,
                        coalesce(o.pinned,false) AS pinned,coalesce(o.note,'') AS note
        FROM {LIBRARY} s
        LEFT JOIN {ORGANIZATION} o ON (o.owner_id,o.strategy_id)=(s.owner_id,s.strategy_id)
        LEFT JOIN {FOLDERS} f ON (f.owner_id,f.folder_id)=(o.owner_id,o.folder_id)
        WHERE s.owner_id=:u AND s.archived_at {condition}
        ORDER BY coalesce(o.pinned,false) DESC,s.created_at DESC,s.strategy_id
        LIMIT :lim""",u=owner,lim=MAX_ITEMS+1).mappings().all()
    return [_presentation(x) for x in rows[:MAX_ITEMS]],len(rows)>MAX_ITEMS


def list_vault(c, owner):
    active,truncated = _list(c,owner,False)
    archived,archived_truncated = _list(c,owner,True)
    folders = _q(c,f"""SELECT name FROM {FOLDERS} WHERE owner_id=:u
                        ORDER BY lower(name),folder_id LIMIT :lim""",
                 u=owner,lim=MAX_FOLDERS).mappings().all()
    return {"items":active,"folders":[{"name":x["name"]} for x in folders],
            "archived":archived,"truncated":truncated,"archived_truncated":archived_truncated}


def _write_organization(c, owner, sid, *, has_folder, folder_id, has_pinned, pinned, has_note, note):
    _q(c,f"""INSERT INTO {ORGANIZATION} AS old (owner_id,strategy_id,folder_id,pinned,note)
            VALUES(:u,:sid,CAST(:folder AS uuid),:p,:note)
        ON CONFLICT(owner_id,strategy_id) DO UPDATE SET
            folder_id=CASE WHEN :has_f THEN excluded.folder_id ELSE old.folder_id END,
            pinned=CASE WHEN :has_p THEN excluded.pinned ELSE old.pinned END,
            note=CASE WHEN :has_n THEN excluded.note ELSE old.note END,
            updated_at=clock_timestamp()""",u=owner,sid=sid,folder=folder_id,p=pinned,note=note,
          has_f=has_folder,has_p=has_pinned,has_n=has_note)


def _metadata(c,owner,sid):
    row = _q(c,f"""SELECT o.folder_id,o.pinned,o.note,f.name AS folder
        FROM {ORGANIZATION} o LEFT JOIN {FOLDERS} f
            ON (f.owner_id,f.folder_id)=(o.owner_id,o.folder_id)
        WHERE o.owner_id=:u AND o.strategy_id=:sid""",u=owner,sid=sid).mappings().first()
    if row is None:
        return {"folder":None,"folder_id":None,"pinned":False,"note":""}
    return dict(row)


def _attach_meta(base, meta):
    return {**base,**{k:meta[k] for k in ("folder","pinned","note")}}


def organize(c,owner,body):
    if not isinstance(body,dict) or not {"strategy_id"}<set(body)<=ORGANIZE_FIELDS:
        raise Denied("invalid_organization_scope")
    sid = _id(body["strategy_id"])
    pinned = body.get("pinned",False)
    if type(pinned) is not bool:
        raise Denied("invalid_pin")
    note = _note(body.get("note",""))
    source = _active(c,owner,sid)
    folder = body.get("folder")
    fid = _folder(c,owner,folder)["folder_id"] if folder is not None else None
    _write_organization(c,owner,sid,has_folder="folder" in body,folder_id=fid,
                        has_pinned="pinned" in body,pinned=pinned,has_note="note" in body,note=note)
    return _attach_meta(_public(source),_metadata(c,owner,sid))


def duplicate(c,owner,strategy_id):
    sid = _id(strategy_id)
    _active(c,owner,sid)
    original = export_owned(c,owner,str(sid))       # owner + immutable hash
    metadata = _metadata(c,owner,sid)
    fid = metadata["folder_id"]
    # Sanity lock on current folder ID, not its mutable name. If another request
    # just removed the folder, its copy stays unfiled instead of violating FK.
    if fid is not None:
        fid = _q(c,f"""SELECT folder_id FROM {FOLDERS}
              WHERE owner_id=:u AND folder_id=:fid FOR SHARE""",u=owner,fid=fid).scalar_one_or_none()
    label = original["name"][:100-len(COPY_SUFFIX)].rstrip()+COPY_SUFFIX
    copied = save(c,owner,label,original["instrument"],original["settings"])
    new = UUID(copied["strategy_id"])
    _write_organization(c,owner,new,has_folder=True,folder_id=fid,has_pinned=True,pinned=False,
                        has_note=True,note=metadata["note"])
    return _attach_meta(copied,_metadata(c,owner,new))


def restore(c,owner,strategy_id,revision):
    sid = _id(strategy_id)
    if type(revision) is not int or not 1<=revision<2_147_483_647:
        raise Denied("invalid_revision")
    row = _q(c,f"""UPDATE {LIBRARY}
            SET archived_at=NULL,is_public=false,visibility_revision=visibility_revision+1
        WHERE owner_id=:u AND strategy_id=:sid AND archived_at IS NOT NULL AND visibility_revision=:r
        RETURNING {FIELDS}""",u=owner,sid=sid,r=revision).mappings().first()
    if row is None:
        raise Denied("not_found")
    return _attach_meta(_public(row),_metadata(c,owner,sid))
