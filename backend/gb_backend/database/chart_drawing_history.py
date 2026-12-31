"""Retain actual owner chart revisions without inventing older drawing state."""
import json
from uuid import UUID
from sqlalchemy import text
from desk_auth import Denied
from gb_backend.ai.research_evidence import canonical

def q(c,sql,**values):
    return c.execute(text(sql),values)

def _receipt(instrument,row):
    payload=dict(instrument_id=str(instrument),revision=row['revision'],
                 drawings=row['drawings'],created_at=row['updated_at'].isoformat())
    digest=canonical(payload)[1]
    return dict(ref=dict(kind='chart_drawing_revision',instrument_id=payload['instrument_id'],
                         revision=payload['revision'],created_at=payload['created_at'],evidence_sha256=digest),
                drawings=payload['drawings'],private=True,execution_eligible=False)

def retain(c,owner,instrument,row):
    """Append exact committed state inside the same chart edit transaction."""
    q(c,"""INSERT INTO gb_private.chart_drawing_revisions(owner_id,instrument_id,revision,drawings,updated_at)
        VALUES(:u,:i,:r,CAST(:d AS jsonb),:t) ON CONFLICT DO NOTHING""",
        u=owner,i=instrument,r=row['revision'],d=json.dumps(row['drawings'],allow_nan=False),t=row['updated_at'])
    saved=q(c,"""SELECT revision,drawings,updated_at FROM gb_private.chart_drawing_revisions
        WHERE owner_id=:u AND instrument_id=:i AND revision=:r""",
        u=owner,i=instrument,r=row['revision']).mappings().one()
    if _receipt(instrument,saved)!=_receipt(instrument,row):
        raise Denied('research_integrity_failure')

def list_owned(c,owner):
    # The pre-migration current revision is available, but prior states were
    # not retained then. No promise that this bounded list is complete.
    rows=q(c,"""SELECT instrument_id,revision,drawings,updated_at FROM gb_private.chart_drawing_revisions
        WHERE owner_id=:u UNION SELECT instrument_id,revision,drawings,updated_at FROM gb_private.chart_drawings
        WHERE owner_id=:u ORDER BY updated_at DESC,instrument_id,revision DESC LIMIT 100""",u=owner).mappings().all()
    items=[];seen=set()
    for row in rows:
        ref=_receipt(row['instrument_id'],row)['ref']
        key=(ref['instrument_id'],ref['revision'])
        if key in seen:raise Denied('research_integrity_failure')
        seen.add(key);items.append(ref)
    return items

def inspect(c,owner,ref):
    instrument=UUID(ref['instrument_id']);revision=ref['revision']
    rows=q(c,"""SELECT revision,drawings,updated_at FROM gb_private.chart_drawing_revisions
        WHERE owner_id=:u AND instrument_id=:i AND revision=:r
        UNION SELECT revision,drawings,updated_at FROM gb_private.chart_drawings
        WHERE owner_id=:u AND instrument_id=:i AND revision=:r""",
        u=owner,i=instrument,r=revision).mappings().all()
    if len(rows)!=1:raise Denied('not_found')
    result=_receipt(instrument,rows[0])
    if result['ref']!=ref:raise Denied('not_found')
    return result
