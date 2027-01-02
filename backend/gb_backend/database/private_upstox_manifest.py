"""Internal source-pinned pages for owner-private Backtest archives.

No HTTP route, engine, provider transport, or archive writer. Capture small immutable
keys in one SQL statement, then read only those exact keys and reviewed evidence.
A later append is never folded silently into a running model. Before completion,
a trusted caller must revalidate the captured source manifest and saved revision.
"""
from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
from uuid import UUID

from sqlalchemy import text

from . import private_upstox_archive as archived
from . import private_upstox_active as active
from .derivative_plans import IST
from .market_inspector import INDEX_SEGMENTS, calendar_rows
from .reference_plans import digest, hash_text
from ..market_data.chart_sessions import reviewed_calendar_day
from desk_auth import Denied

FAMILIES = frozenset(("private_provider_exact", "private_legacy_sqlite_paise", active.SOURCE))
MAX_DAYS = 732
MAX_ENTRIES = 20000
MAX_PAGE = 32


@dataclass(frozen=True, slots=True)
class ManifestEntry:
    day: date
    kind: str
    series_key: str
    content_digest: str
    evidence_digest: str | None
    calendar_digest: str
    review_sha256: str

    def identity(self):
        return self.day, self.kind, self.series_key

    def canonical(self):
        return [self.day.isoformat(),self.kind,self.series_key,self.content_digest,
                self.evidence_digest,self.calendar_digest,self.review_sha256]


@dataclass(frozen=True, slots=True)
class PrivateManifest:
    owner: UUID
    account: UUID
    binding: tuple
    instrument: str
    first: date
    last: date
    today: date
    family: str
    entry_limit: int
    entries: tuple
    source_sha256: str

    def canonical(self):
        return dict(version=1,owner=str(self.owner),account=str(self.account),
            binding=[self.binding[0],self.binding[1].astimezone(timezone.utc).isoformat()],
            instrument=self.instrument,first=self.first.isoformat(),last=self.last.isoformat(),
            today=self.today.isoformat(),family=self.family,entry_limit=self.entry_limit,
            entries=[entry.canonical() for entry in self.entries])


def _scope(pool,owner,account,binding,instrument,first,last,today,family,max_entries):
    archived._scope(pool,owner,account)
    archived._binding(binding)
    if (type(instrument) is not str or instrument not in INDEX_SEGMENTS
            or type(family) is not str or family not in FAMILIES or type(today) is not date
            or type(first) is not str or type(last) is not str or today>datetime.now(IST).date()):
        raise ValueError("invalid private manifest scope")
    # A manifest describes the full bounded two-year selection, not a provider
    # or derivative import request (those retain their existing smaller caps).
    a,b=date.fromisoformat(first),date.fromisoformat(last)
    if (a.isoformat(),b.isoformat())!=(first,last) or not date(1990,1,1)<=a<=b<today:
        raise ValueError("completed private manifest dates required")
    if ((b-a).days+1>MAX_DAYS or type(max_entries) is not int
            or not 1<=max_entries<=MAX_ENTRIES):
        raise ValueError("private manifest bounds exceeded")
    return a,b


def _require_binding(c,owner,account,binding):
    if archived.selected_account(c,owner,account)!=binding:
        raise Denied("archive_coverage_changed")


def _descriptors(c,owner,account,instrument,first,last,family,max_entries):
    params=dict(owner=owner,account=account,instrument=instrument,first=first,last=last,
                family=family,cap=max_entries+1)
    if family==active.SOURCE:
        query="""SELECT trade_day,kind,series_key,content_digest,evidence_digest,
                 payload->'calendar'->>'evidence_digest' AS calendar_digest
            FROM gb_private.upstox_active_minute_batches
            WHERE owner_id=:owner AND account_id=:account AND instrument=:instrument
              AND kind='active_option' AND trade_day BETWEEN :first AND :last
            ORDER BY trade_day,kind,series_key LIMIT :cap"""
    else:
        query="""SELECT trade_day,kind,series_key,digest AS content_digest,
                 NULL::text AS evidence_digest,payload->>'calendar_digest' AS calendar_digest
            FROM gb_private.upstox_minute_batches
            WHERE owner_id=:owner AND account_id=:account AND instrument=:instrument
              AND trade_day BETWEEN :first AND :last
              AND (kind='spot' OR (kind='expired_option' AND payload->'identity'->'metadata'->>'selection'=:family))
            ORDER BY trade_day,kind,series_key LIMIT :cap"""
    rows=c.execute(text(query),params).mappings().all()
    if len(rows)>max_entries:raise ValueError("private manifest entry limit exceeded")
    return tuple(ManifestEntry(row["trade_day"],row["kind"],row["series_key"],
        row["content_digest"],row["evidence_digest"],row["calendar_digest"],"") for row in rows)


def _validate_manifest(pool,owner,account,binding,manifest):
    if type(manifest) is not PrivateManifest:
        raise ValueError("trusted private manifest required")
    if (owner,account,binding)!=(manifest.owner,manifest.account,manifest.binding):
        raise Denied("archive_coverage_changed")
    if type(manifest.first) is not date or type(manifest.last) is not date:
        raise ValueError("invalid private manifest date")
    _scope(pool,owner,account,binding,manifest.instrument,manifest.first.isoformat(),
          manifest.last.isoformat(),manifest.today,manifest.family,manifest.entry_limit)
    if type(manifest.entries) is not tuple or len(manifest.entries)>manifest.entry_limit:
        raise ValueError("invalid private manifest entries")
    previous=None
    for entry in manifest.entries:
        if (type(entry) is not ManifestEntry or type(entry.day) is not date
                or not manifest.first<=entry.day<=manifest.last):
            raise ValueError("invalid private manifest entry")
        key=entry.identity()
        if previous is not None and key<=previous:raise ValueError("unordered private manifest")
        previous=key
        hash_text(entry.content_digest);hash_text(entry.calendar_digest);hash_text(entry.review_sha256)
        if manifest.family==active.SOURCE:
            if entry.kind!="active_option":raise ValueError("invalid active manifest kind")
            hash_text(entry.series_key);hash_text(entry.evidence_digest)
        elif entry.kind=="spot":
            if entry.series_key!=manifest.instrument or entry.evidence_digest is not None:
                raise ValueError("invalid private spot manifest")
        elif entry.kind=="expired_option":
            hash_text(entry.series_key)
            if entry.evidence_digest is not None:raise ValueError("mixed private manifest family")
        else:raise ValueError("unsupported private manifest kind")
    if hash_text(manifest.source_sha256)!=digest(manifest.canonical()):
        raise ValueError("private source manifest digest mismatch")


def _review_for(calendar,instrument,entry):
    segment=INDEX_SEGMENTS[instrument]
    if entry.kind!="spot":segment=segment.replace("_EQ","_FNO")
    review=reviewed_calendar_day(calendar,segment,entry.day.isoformat())
    if (review["status"]!="open" or not review["source_review"]
            or review["evidence_digest"]!=entry.calendar_digest):
        raise Denied("archive_coverage_changed")
    return review


def _pin_reviews(reader,instrument,entries,first,last):
    from dataclasses import replace
    if reader.service!="reader":raise ValueError("trusted market reader required")
    if not entries:return ()
    with reader.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        calendar=calendar_rows(c,first.isoformat(),last.isoformat())
    pins={}
    result=[]
    for entry in entries:
        key=(entry.day,entry.kind=="spot")
        if key not in pins:
            reviewed=_review_for(calendar,instrument,entry)
            pins[key]=(reviewed["evidence_digest"],digest(reviewed))
        evidence,seal=pins[key]
        if evidence!=entry.calendar_digest:raise Denied("archive_coverage_changed")
        result.append(replace(entry,review_sha256=seal))
    return tuple(result)


def capture_manifest(pool,reader,owner,account,binding,instrument,first,last,*,family,
                     today=None,max_entries=MAX_ENTRIES):
    """One ordered metadata snapshot, scoped by the actual selected binding."""
    from dataclasses import replace
    if today is None:today=datetime.now(IST).date()
    a,b=_scope(pool,owner,account,binding,instrument,first,last,today,family,max_entries)
    with pool.workspace(owner) as c:
        _require_binding(c,owner,account,binding)
        entries=_descriptors(c,owner,account,instrument,a,b,family,max_entries)
    entries=_pin_reviews(reader,instrument,entries,a,b)
    value=PrivateManifest(owner,account,binding,instrument,a,b,today,family,max_entries,entries,"")
    sealed=replace(value,source_sha256=digest(value.canonical()))
    _validate_manifest(pool,owner,account,binding,sealed)
    return sealed


def assert_current_manifest_locked(pool,c,reader,owner,account,binding,manifest):
    """Final source fence in the caller's authenticated publication transaction.

    Existing private archive writers take FOR SHARE on the same routing row
    through selected_account before inserting. This stronger short lock fences
    those writers until the caller publishes or rolls back its owner-owned result.
    The caller must also freshly verify the active saved strategy revision.
    """
    _validate_manifest(pool,owner,account,binding,manifest)
    route=c.execute(text("""SELECT revision FROM gb_private.routing_preferences
        WHERE owner_id=:owner AND data_mode='own' AND data_account_id=:account FOR UPDATE"""),
        dict(owner=owner,account=account)).scalar_one_or_none()
    if route!=binding[0]:raise Denied("archive_coverage_changed")
    _require_binding(c,owner,account,binding)
    fresh=_descriptors(c,owner,account,manifest.instrument,manifest.first,manifest.last,
                       manifest.family,manifest.entry_limit)
    fresh=_pin_reviews(reader,manifest.instrument,fresh,manifest.first,manifest.last)
    if fresh!=manifest.entries:raise Denied("archive_coverage_changed")
    return True


def _payload_rows(c,manifest,wanted):
    params=dict(owner=manifest.owner,account=manifest.account,instrument=manifest.instrument,
                wanted=json.dumps([dict(day=e.day.isoformat(),kind=e.kind,series_key=e.series_key)
                                   for e in wanted],separators=(",",":")))
    if manifest.family==active.SOURCE:
        query="""SELECT b.trade_day,b.kind,b.series_key,b.content_digest,b.evidence_digest,b.payload
          FROM gb_private.upstox_active_minute_batches b
          JOIN jsonb_to_recordset(CAST(:wanted AS jsonb)) AS k(day date,kind text,series_key text)
            ON(b.trade_day,b.kind,b.series_key)=(k.day,k.kind,k.series_key)
          WHERE b.owner_id=:owner AND b.account_id=:account AND b.instrument=:instrument
          ORDER BY b.trade_day,b.kind,b.series_key"""
    else:
        query="""SELECT b.trade_day,b.kind,b.series_key,b.digest AS content_digest,
                     NULL::text AS evidence_digest,b.payload
          FROM gb_private.upstox_minute_batches b
          JOIN jsonb_to_recordset(CAST(:wanted AS jsonb)) AS k(day date,kind text,series_key text)
            ON(b.trade_day,b.kind,b.series_key)=(k.day,k.kind,k.series_key)
          WHERE b.owner_id=:owner AND b.account_id=:account AND b.instrument=:instrument
          ORDER BY b.trade_day,b.kind,b.series_key"""
    return c.execute(text(query),params).mappings().all()


@dataclass(frozen=True, slots=True)
class PrivateManifestReader:
    """Verify a frozen manifest once, then reuse it for bounded internal pages.

    No mutable arrays or private payloads are retained across calls. The caller
    owns ordering and must invoke assert_current_manifest_locked at result release.
    """
    pool: object
    market_reader: object
    owner: UUID
    account: UUID
    binding: tuple
    manifest: PrivateManifest

    def __post_init__(self):
        _validate_manifest(self.pool,self.owner,self.account,self.binding,self.manifest)
        if self.market_reader.service!="reader":raise ValueError("trusted market reader required")

    def read_page(self,*,offset,size=MAX_PAGE,now=None):
        return _read_page(self.pool,self.market_reader,self.owner,self.account,self.binding,
            self.manifest,offset=offset,size=size,now=now)


def _read_page(pool,reader,owner,account,binding,manifest,*,offset,size,now):
    """Read exact pinned keys only; revalidate real reviewed calendar and payload."""
    if (reader.service!="reader" or type(offset) is not int or not 0<=offset<=len(manifest.entries)
            or type(size) is not int or not 1<=size<=MAX_PAGE):
        raise ValueError("invalid private manifest page")
    if now is not None and (not isinstance(now,datetime) or now.utcoffset() is None
            or now>datetime.now(timezone.utc)):
        raise ValueError("invalid private manifest replay clock")
    wanted=manifest.entries[offset:offset+size]
    with pool.workspace(owner) as c:
        _require_binding(c,owner,account,binding)
        rows=_payload_rows(c,manifest,wanted) if wanted else []
    if len(rows)!=len(wanted):raise Denied("archive_coverage_changed")
    if not wanted:return ()
    with reader.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        calendar=calendar_rows(c,wanted[0].day.isoformat(),wanted[-1].day.isoformat())
    result=[]
    for row,entry in zip(rows,wanted):
        if ((row["trade_day"],row["kind"],row["series_key"])!=entry.identity()
                or row["content_digest"]!=entry.content_digest or row["evidence_digest"]!=entry.evidence_digest):
            raise Denied("archive_coverage_changed")
        day=entry.day.isoformat()
        review=_review_for(calendar,manifest.instrument,entry)
        if digest(review)!=entry.review_sha256:raise Denied("archive_coverage_changed")
        payload=row["payload"]
        if manifest.family==active.SOURCE:
            checked=active.verify_batch(payload,review,now=now)
            identity=checked["identity"]
            if (checked["content_sha256"]!=entry.content_digest or checked["evidence_sha256"]!=entry.evidence_digest
                    or identity["instrument"]!=manifest.instrument or identity["kind"]!=entry.kind
                    or identity["series_key"]!=entry.series_key or checked["trade_day"]!=day):
                raise ValueError("private active manifest evidence mismatch")
        else:
            checked=archived.minute_batch(manifest.instrument,day,entry.calendar_digest,
                review["spans"],payload["rows"],identity=payload["identity"],today=manifest.today)
            if (digest(checked)!=entry.content_digest or digest(payload)!=entry.content_digest
                    or checked["kind"]!=entry.kind or checked["series_key"]!=entry.series_key
                    or (entry.kind=="expired_option" and
                        checked["identity"]["metadata"]["selection"]!=manifest.family)):
                raise ValueError("private manifest payload evidence mismatch")
        result.append(checked)
    # Owner/account/revision may change during independent market validation.
    # Validate fresh binding again, before exposing even internal payloads.
    with pool.workspace(owner) as c:_require_binding(c,owner,account,binding)
    return tuple(result)
