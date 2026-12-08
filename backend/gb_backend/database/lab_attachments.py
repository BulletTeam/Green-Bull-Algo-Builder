"""Authenticated persistence for private notebook attachments.

Only this database connector handles file content. Attachments are opaque
download data, not executable or rendered markup. No filesystem path, external
URL, provider credential, cross-user sharing or order capability is accepted.
"""
import base64
import binascii
import hashlib
import re
import unicodedata
import uuid

from sqlalchemy import text
from desk_auth import Denied
from gb_backend.ai.lab_layout import ident

MAX_BYTES=262144
MAX_ENCODED=4*((MAX_BYTES+2)//3)
MAX_OWNER_FILES=64
MAX_PANEL_FILES=8
MAX_OWNER_BYTES=16*1024*1024
LOCK=573418702  # same owner lock as named lab project revision writes
TYPES={
    "text/plain":(".txt",),
    "text/csv":(".csv",),
    "application/pdf":(".pdf",),
    "image/png":(".png",),
    "image/jpeg":(".jpg",".jpeg"),
}
SCOPE={"project_id","lab_id","panel_id"}
UPLOAD=SCOPE|{"revision","attachment_id","filename","content_type","data"}
COLUMNS="""attachment_id,project_id,lab_id,panel_id,layout_revision,
    filename,content_type,size_bytes,sha256,created_at"""


def q(c,statement,**params):
    return c.execute(text(statement),params)


def scope(body):
    return dict(project_id=uuid.UUID(ident(body["project_id"])) if body["project_id"] is not None else None,
                lab_id=uuid.UUID(ident(body["lab_id"])),panel_id=uuid.UUID(ident(body["panel_id"])))


def validate_upload(body):
    if not isinstance(body,dict) or set(body)!=UPLOAD:
        raise ValueError("invalid attachment request")
    result=scope(body)
    revision=body["revision"]
    if type(revision) is not int or not 1<=revision<2**53-1:
        raise ValueError("invalid saved layout revision")
    name=body["filename"];kind=body["content_type"];encoded=body["data"]
    if (not isinstance(name,str) or not 1<=len(name)<=120 or name!=name.strip()
            or name in (".","..") or "/" in name or chr(92) in name
            or any(unicodedata.category(ch).startswith("C") for ch in name)):
        raise ValueError("invalid attachment filename")
    if not isinstance(kind,str) or kind not in TYPES or not name.lower().endswith(TYPES[kind]):
        raise ValueError("unsupported attachment type")
    if not isinstance(encoded,str) or not 1<=len(encoded)<=MAX_ENCODED:
        raise ValueError("attachment size bound")
    try:raw=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error):
        raise ValueError("invalid attachment encoding") from None
    if not 1<=len(raw)<=MAX_BYTES or base64.b64encode(raw).decode("ascii")!=encoded:
        raise ValueError("attachment size or encoding bound")
    if kind.startswith("text/"):
        try:decoded=raw.decode("utf-8")
        except UnicodeError:raise ValueError("attachment text must be UTF-8") from None
        if any(unicodedata.category(ch)=="Cc" and ch not in "\t\n\r" for ch in decoded):
            raise ValueError("attachment text contains control characters")
    else:
        signatures={"application/pdf":b"%PDF-","image/png":b"\x89PNG\r\n\x1a\n","image/jpeg":b"\xff\xd8\xff"}
        if not raw.startswith(signatures[kind]):
            raise ValueError("attachment signature mismatch")
    return dict(result,attachment_id=uuid.UUID(ident(body["attachment_id"])),
                layout_revision=revision,filename=name,content_type=kind,content=raw,
                size_bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())


def verified_content(row):
    raw=bytes(row["content"])
    if not 1<=len(raw)<=MAX_BYTES or len(raw)!=row["size_bytes"] or hashlib.sha256(raw).hexdigest()!=row["sha256"]:
        raise RuntimeError("attachment integrity mismatch")
    return raw


def public(row):
    # Explicit metadata projection prevents a query change from exposing bytes
    # or adding internal owner identifiers to a downloadable receipt.
    result={key:row[key] for key in (part.strip() for part in COLUMNS.split(","))}
    for key in ("attachment_id","project_id","lab_id","panel_id"):
        result[key]=str(result[key]) if result[key] is not None else None
    result["created_at"]=result["created_at"].isoformat()
    return result


def require_notebook(layout,lab,panel):
    # Existing validated saved layout is authoritative; never accept arbitrary
    # client panel IDs or attach bytes to a calculation/strategy panel.
    for item in layout["labs"]:
        if item["id"]==str(lab):
            if any(p["id"]==str(panel) and p["tool"]=="notes" for p in item["panels"]):
                return
    raise Denied("not_found")


class AttachmentMixin:
    def create_lab_attachment(self,token,body):
        data=validate_upload(body)
        with self.workspace(token) as (c,owner):
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:u,:lock))",u=str(owner),lock=LOCK)
            old=q(c,"SELECT "+COLUMNS+",content FROM gb_private.lab_attachments WHERE owner_id=:u AND attachment_id=:a",
                  u=owner,a=data["attachment_id"]).mappings().first()
            if old:
                if any(old[key]!=data[key] for key in data if key!="content"):
                    raise Denied("stale_or_missing")
                if verified_content(old)!=data["content"]:
                    raise Denied("stale_or_missing")
                return public(old)
            if data["project_id"] is None:
                parent=q(c,"SELECT revision,layout FROM gb_private.lab_layout WHERE owner_id=:u FOR SHARE",
                         u=owner).mappings().first()
            else:
                parent=q(c,"SELECT revision,layout FROM gb_private.lab_projects WHERE owner_id=:u AND project_id=:p FOR SHARE",
                         u=owner,p=data["project_id"]).mappings().first()
            if parent is None or parent["revision"]!=data["layout_revision"]:
                raise Denied("stale_or_missing")
            require_notebook(parent["layout"],data["lab_id"],data["panel_id"])
            counts=q(c,"""SELECT count(*) AS files,coalesce(sum(size_bytes),0) AS bytes,
                count(*) FILTER (WHERE project_id IS NOT DISTINCT FROM CAST(:project_id AS uuid)
                    AND lab_id=:lab_id AND panel_id=:panel_id) AS panel_files
                FROM gb_private.lab_attachments WHERE owner_id=:u""",
                u=owner,project_id=data["project_id"],lab_id=data["lab_id"],panel_id=data["panel_id"]).mappings().one()
            if counts["files"]>=MAX_OWNER_FILES or counts["panel_files"]>=MAX_PANEL_FILES or counts["bytes"]+data["size_bytes"]>MAX_OWNER_BYTES:
                raise Denied("attachment_limit")
            row=q(c,"""INSERT INTO gb_private.lab_attachments(owner_id,attachment_id,project_id,lab_id,panel_id,
                layout_revision,filename,content_type,content) VALUES(:u,:attachment_id,:project_id,:lab_id,:panel_id,
                :layout_revision,:filename,:content_type,:content) RETURNING """+COLUMNS,u=owner,
                **{k:v for k,v in data.items() if k not in ("size_bytes","sha256")}).mappings().one()
            if row["sha256"]!=data["sha256"] or row["size_bytes"]!=data["size_bytes"]:
                raise RuntimeError("attachment persistence mismatch")
            return public(row)

    def list_lab_attachments(self,token,body):
        if not isinstance(body,dict) or set(body)!=SCOPE:raise ValueError("invalid attachment scope")
        selected=scope(body)
        with self.workspace(token) as (c,owner):
            rows=q(c,"SELECT "+COLUMNS+""" FROM gb_private.lab_attachments
                WHERE owner_id=:u AND project_id IS NOT DISTINCT FROM CAST(:project_id AS uuid)
                    AND lab_id=:lab_id AND panel_id=:panel_id
                ORDER BY created_at DESC,attachment_id LIMIT 9""",u=owner,**selected).mappings().all()
            if len(rows)>MAX_PANEL_FILES:raise RuntimeError("attachment panel quota invariant violated")
        return dict(items=[public(row) for row in rows])

    def read_lab_attachment(self,token,body):
        if not isinstance(body,dict) or set(body)!={"attachment_id"}:raise ValueError("invalid attachment read")
        attachment=uuid.UUID(ident(body["attachment_id"]))
        with self.workspace(token) as (c,owner):
            row=q(c,"SELECT "+COLUMNS+""",content FROM gb_private.lab_attachments
                WHERE owner_id=:u AND attachment_id=:a""",u=owner,a=attachment).mappings().first()
            if row is None:raise Denied("not_found")
            raw=verified_content(row)
            meta=public(row)
            return dict(meta,data=base64.b64encode(raw).decode("ascii"),download_only=True)

    def delete_lab_attachment(self,token,body):
        if not isinstance(body,dict) or set(body)!={"attachment_id","sha256"}:raise ValueError("invalid attachment deletion")
        attachment=uuid.UUID(ident(body["attachment_id"]));checksum=body["sha256"]
        if not isinstance(checksum,str) or not re.fullmatch("[0-9a-f]{64}",checksum):raise ValueError("invalid attachment checksum")
        with self.workspace(token) as (c,owner):
            q(c,"SELECT pg_advisory_xact_lock(hashtextextended(:u,:lock))",u=str(owner),lock=LOCK)
            row=q(c,"DELETE FROM gb_private.lab_attachments WHERE owner_id=:u AND attachment_id=:a AND sha256=:d RETURNING attachment_id",
                  u=owner,a=attachment,d=checksum).scalar()
            if row is None:raise Denied("not_found")
        return dict(attachment_id=str(row),deleted=True)
