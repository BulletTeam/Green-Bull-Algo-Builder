"""Independent private source manifest and bounded page tests.

The PostgreSQL entry point runs only in the repository disposable cluster. All
candles, contract metadata and account identities below are synthetic fixtures.
"""
from dataclasses import replace
from datetime import date, datetime, timezone
from unittest import TestCase
from unittest.mock import Mock
from uuid import uuid4

from sqlalchemy import text

from gb_backend.database import private_upstox_manifest as source
from gb_backend.database import private_upstox_archive as expired
from gb_backend.database import private_upstox_active as active
from gb_backend.database.derivative_plans import epoch_bounds
from gb_backend.database.reference_plans import digest,session_row,report
from gb_backend.database.reference_store import apply_reference
from desk_auth import Denied


FIRST="2023-01-09"
MIDDLE="2023-01-10"
END="2023-01-11"
AFTER="2023-01-12"
FULL_END="2025-01-09"  # exactly 732 inclusive calendar days
TODAY=date(2025,1,10)
URL="https://www.nseindia.com/market-data/holiday-calendar"


class PrivateManifestTests(TestCase):
    def test_manifest_bounds_are_distinct_from_provider_page_bounds(self):
        pool=Mock(service="workspace");owner,account=uuid4(),uuid4()
        binding=(1,datetime(2024,1,1,tzinfo=timezone.utc))
        a,b=source._scope(pool,owner,account,binding,"FIN",FIRST,FULL_END,TODAY,
                          "private_provider_exact",source.MAX_ENTRIES)
        self.assertEqual((b-a).days+1,732)
        for first,last,cap in (("2023-01-08",FULL_END,source.MAX_ENTRIES),
                                 (FIRST,FULL_END,source.MAX_ENTRIES+1),
                                 (FIRST,TODAY.isoformat(),1)):
            with self.assertRaises(ValueError):
                source._scope(pool,owner,account,binding,"FIN",first,last,TODAY,
                              "private_provider_exact",cap)
        pool.workspace.assert_not_called()


def exercise_private_manifest(pools,owner,stranger):
    """Use actual private RLS, immutable writes and exact market reviews."""
    from test_private_upstox_active import (DAY as ACTIVE_DAY,NOW as ACTIVE_NOW,
        ACQUIRED,MODIFIED,bod_row,batch as active_batch)
    from hashlib import sha256
    import gzip,json

    pool,reader,ingest=pools["workspace"],pools["reader"],pools["ingest"]
    def rejects(call,kind=Denied):
        try:call()
        except kind:return
        raise AssertionError("unsafe private source operation accepted")

    def selected_binding(who,account):
        with pool.workspace(who) as c:
            binding=expired.selected_account(c,who,account)
        assert binding is not None
        return binding

    with pool.workspace(owner) as c:
        account=c.execute(text("""SELECT account_id FROM gb_private.broker_accounts
            WHERE owner_id=:u AND canonical_account_id='FIXTUREPRIVATEUPX'"""),dict(u=owner)).scalar_one()
        c.execute(text("""UPDATE gb_private.routing_preferences SET data_mode='own',
            data_account_id=:a,revision=revision+1 WHERE owner_id=:u"""),dict(u=owner,a=account))
    binding=selected_binding(owner,account)
    foreign_account=uuid4()
    with pools["account"].transaction() as c:
        c.execute(text("SELECT gb_private.register_verified_broker(:u,:a,'upstox','FIXTUREMANIFESTFOREIGN',:v)"),
                  dict(u=stranger,a=foreign_account,v=bytes(64)))
    with pool.workspace(stranger) as c:
        c.execute(text("""INSERT INTO gb_private.routing_preferences(owner_id,data_mode,data_account_id,execution_account_id)
            VALUES(:u,'own',:a,:a)"""),dict(u=stranger,a=foreign_account))
    foreign_binding=selected_binding(stranger,foreign_account)

    calendar={}
    for day in (FIRST,MIDDLE,END,AFTER):
        for segment in ("NSE_EQ","NSE_FNO"):
            row=session_row(segment,day,"open",URL,[("09:15","09:17",URL)])
            row["source_review"]=dict(fetched_at="2023-01-13T00:00:00+00:00",
                valid_from=day,valid_through=day)
            calendar[segment,day]=row
    plan=dict(version=1,kind="calendar",source="official_exchange_circular",
              scope=dict(first=FIRST,last=AFTER),
              observations=[calendar[key] for key in sorted(calendar)])
    assert apply_reference(ingest,plan,report(plan)["sha256"])["state"]=="imported"

    contract=expired.exact_option_identity("NSE_FO|977001|26-01-2023","FIN","2023-01-26",
                                           "10000","CE",False,40,"FINNIFTY FIXTURE CE")
    def packet(day,*,spot=False,price=100):
        d=date.fromisoformat(day);start=epoch_bounds(d,d)[0]+555*60
        witness=calendar["NSE_EQ" if spot else "NSE_FNO",day]["evidence_digest"]
        return expired.minute_batch("FIN",day,witness,[[555,557]],
            [(start+n*60,price,price+1,price-1,price,0,None if spot else 2) for n in range(2)],
            identity=None if spot else contract,today=TODAY)
    one,spot,last,middle,foreign=(packet(FIRST),packet(FIRST,spot=True),
                                   packet(END),packet(MIDDLE),packet(FIRST,price=200))
    for value in (one,spot,last):
        assert expired.publish(pool,owner,account,binding,value,today=TODAY)=="stored"
    assert expired.publish(pool,stranger,foreign_account,foreign_binding,foreign,today=TODAY)=="stored"

    def capture(who=owner,acct=account,pin=binding,*,family="private_provider_exact",cap=source.MAX_ENTRIES):
        return source.capture_manifest(pool,reader,who,acct,pin,"FIN",FIRST,FULL_END,
            family=family,today=TODAY,max_entries=cap)
    old=capture()
    assert (old.last-old.first).days+1==732
    assert [e.day.isoformat() for e in old.entries]==[FIRST,FIRST,END]
    assert [e.kind for e in old.entries]==["expired_option","spot","expired_option"]
    assert len({e.content_digest for e in old.entries})==3
    assert capture().source_sha256==old.source_sha256
    rejects(lambda:capture(cap=2),ValueError)
    rejects(lambda:capture(stranger,account,foreign_binding))
    other=capture(stranger,foreign_account,foreign_binding)
    assert len(other.entries)==1 and other.source_sha256!=old.source_sha256
    rejects(lambda:source.PrivateManifestReader(pool,reader,stranger,foreign_account,foreign_binding,old))
    rejects(lambda:source.PrivateManifestReader(pool,reader,owner,account,(binding[0]-1,binding[1]),old))
    rejects(lambda:source.PrivateManifestReader(pool,reader,owner,account,binding,
                                               replace(old,source_sha256="0"*64)),ValueError)
    with pool.workspace(stranger) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.upstox_minute_batches WHERE owner_id=:u"),
            dict(u=owner)).scalar_one()==0
    read=source.PrivateManifestReader(pool,reader,owner,account,binding,old)
    assert read.read_page(offset=0,size=1)==(one,)
    assert source.PrivateManifestReader(pool,reader,stranger,foreign_account,foreign_binding,other).read_page(offset=0)==(foreign,)
    assert expired.publish(pool,owner,account,binding,middle,today=TODAY)=="stored"
    # The inserted middle key is absent from the frozen old enumeration,
    # including if the caller reopens later chunks or requests the same run.
    assert read.read_page(offset=1,size=2)==(spot,last)
    assert read.read_page(offset=3)==()
    assert read.read_page(offset=0,size=1)==(one,)
    rejects(lambda:read.read_page(offset=0,size=source.MAX_PAGE+1),ValueError)
    fresh=capture()
    assert fresh.source_sha256!=old.source_sha256
    assert [e.day.isoformat() for e in fresh.entries]==[FIRST,FIRST,MIDDLE,END]
    # Final fence is inside the owner workspace transaction and locks the
    # same routing row that trusted private batch publishers pin.
    def final(manifest):
        with pool.workspace(owner) as c:
            return source.assert_current_manifest_locked(pool,c,reader,owner,account,binding,manifest)
    rejects(lambda:final(old))
    assert final(fresh)
    # A second actual workspace-role connection attempts a trusted append
    # while the final publication transaction holds its route row lock.
    # Observe PostgreSQL's real blocking PID, not elapsed time alone.
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic,sleep
    after=packet(AFTER)
    started=Event()
    def append_during_publish():
        started.set()
        return expired.publish(pool,owner,account,binding,after,today=TODAY)
    with ThreadPoolExecutor(max_workers=1) as workers:
        with pool.workspace(owner) as c:
            assert source.assert_current_manifest_locked(pool,c,reader,owner,account,binding,fresh)
            future=workers.submit(append_during_publish)
            assert started.wait(2)
            until=monotonic()+2
            blocked=False
            while monotonic()<until:
                c.execute(text("SELECT pg_stat_clear_snapshot()"))
                blocked=c.execute(text("""SELECT EXISTS(SELECT 1 FROM pg_stat_activity
                    WHERE pid<>pg_backend_pid() AND usename=current_user
                      AND pg_backend_pid()=ANY(pg_blocking_pids(pid)))""")).scalar_one()
                if blocked:break
                assert not future.done(),"trusted append bypassed publication fence"
                sleep(.01)
            assert blocked and not future.done(),"no actual PostgreSQL publication-lock contention observed"
        assert future.result(timeout=5)=="stored"
    assert capture().source_sha256!=fresh.source_sha256
    # For a re-sealed but forged review witness the actual stored calendar
    # check still denies, independent of the manifest envelope checksum.
    changed=replace(fresh,entries=(replace(fresh.entries[0],review_sha256="c"*64),*fresh.entries[1:]))
    changed=replace(changed,source_sha256=digest(changed.canonical()))
    rejects(lambda:source.PrivateManifestReader(pool,reader,owner,account,binding,changed).read_page(offset=0))
    wrong_payload=replace(fresh,entries=(replace(fresh.entries[0],content_digest="d"*64),*fresh.entries[1:]))
    wrong_payload=replace(wrong_payload,source_sha256=digest(wrong_payload.canonical()))
    rejects(lambda:source.PrivateManifestReader(pool,reader,owner,account,binding,wrong_payload).read_page(offset=0))
    legacy=capture(family="private_legacy_sqlite_paise")
    assert [e.kind for e in legacy.entries]==["spot"]

    # Active options use independently retained catalogue/response proofs and
    # a distinct table/namespace. The earlier active fixture has a FUT, which
    # must not appear in the active option manifest.
    review=active.reviewed_day(reader,"N50",ACTIVE_DAY)
    def active_option(kind,token):
        row=dict(bod_row(kind),instrument_key="NSE_FO|"+token,exchange_token=token)
        raw=gzip.compress(json.dumps([row],allow_nan=False).encode(),mtime=0)
        proof=active.contract_from_bod("N50",row["instrument_key"],raw,sha256(raw).hexdigest(),
            url=active.BOD["NSE_FNO"],last_modified_at=MODIFIED,acquired_at=ACQUIRED,now=ACTIVE_NOW)
        return active_batch(kind,contract=proof,calendar=review)
    ce,pe=active_option("CE","990002"),active_option("PE","990003")
    assert active.publish(pool,reader,owner,account,binding,ce,now=ACTIVE_NOW)=="stored"
    def active_capture():
        return source.capture_manifest(pool,reader,owner,account,binding,"N50",ACTIVE_DAY,ACTIVE_DAY,
            family=active.SOURCE,today=TODAY)
    active_old=active_capture()
    assert len(active_old.entries)==1 and active_old.entries[0].kind=="active_option"
    active_reader=source.PrivateManifestReader(pool,reader,owner,account,binding,active_old)
    assert active_reader.read_page(offset=0,now=ACTIVE_NOW)==(ce,)
    assert active.publish(pool,reader,owner,account,binding,pe,now=ACTIVE_NOW)=="stored"
    assert active_reader.read_page(offset=0,now=ACTIVE_NOW)==(ce,)
    assert active_reader.read_page(offset=1,now=ACTIVE_NOW)==()
    active_new=active_capture()
    assert active_new.source_sha256!=active_old.source_sha256 and len(active_new.entries)==2
    rejects(lambda:final(active_old))
    assert final(active_new)
    new_read=source.PrivateManifestReader(pool,reader,owner,account,binding,active_new)
    assert {v["identity"]["series_key"] for v in new_read.read_page(offset=0,now=ACTIVE_NOW)}=={
        ce["identity"]["series_key"],pe["identity"]["series_key"]}
    assert source.capture_manifest(pool,reader,owner,account,binding,"N50",ACTIVE_DAY,ACTIVE_DAY,
        family="private_provider_exact",today=TODAY).entries==()
    with pool.workspace(stranger) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.upstox_active_minute_batches")).scalar_one()==0

    # Exercise the separately source-discriminated typed input on actual
    # full-session provider-exact archive rows before changing the route.
    from test_private_backtest_typed_input import exercise_private_typed_history
    exercise_private_typed_history(pool,reader,ingest,owner,account,binding)

    # Stale binding is rejected on re-opening a page even though its packet
    # was once present and immutable; no stale result can be published.
    with pool.workspace(owner) as c:
        c.execute(text("""UPDATE gb_private.routing_preferences SET data_mode='central_groww',
            data_account_id=NULL,revision=revision+1 WHERE owner_id=:u"""),dict(u=owner))
    rejects(lambda:read.read_page(offset=0))
    rejects(lambda:final(fresh))
    with pool.workspace(stranger) as c:
        c.execute(text("""UPDATE gb_private.routing_preferences SET data_mode='central_groww',
            data_account_id=NULL,revision=revision+1 WHERE owner_id=:u"""),dict(u=stranger))
    print("PRIVATE ARCHIVE MANIFEST PG PASS: exact 732-day metadata scope, immutable old pages after append, "
          "fresh publication fence, separate active/expired/legacy, owner/account RLS and stale binding",flush=True)
