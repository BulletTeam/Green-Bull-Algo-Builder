"""Synthetic full-window and actual disposable PostgreSQL private typed input tests."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timezone
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from gb_backend.database import builder_history as history
from gb_backend.database import private_upstox_archive as archive
from gb_backend.database import private_upstox_manifest as source
from gb_backend.database.derivative_plans import epoch_bounds
from gb_backend.database.reference_plans import digest, session_row, report
from gb_backend.database.reference_store import apply_reference
from gb_backend.strategy import private_backtest_typed_input as typed
from gb_backend.strategy.backtest_long_input_policy import LongInputPolicy
from desk_auth import Denied

TODAY = date(2025,1,10)
FIRST = date(2023,1,9)
LAST = date(2025,1,9) # 732 inclusive calendar days
URL = "https://www.nseindia.com/market-data/holiday-calendar"
POLICY = LongInputPolicy(732, 28, 1500, 4, 4*1024*1024, 2*1024*1024, 1500)


def packet(day, review, contract=None, price=100):
    start=epoch_bounds(day,day)[0]+555*60
    return archive.minute_batch("FIN",day.isoformat(),review["evidence_digest"],
        [[555,930]], [(start+n*60,price,price+1,price-1,price,0,2 if contract else None)
                        for n in range(375)], identity=contract,today=TODAY)


def contract(day, token):
    return archive.exact_option_identity("NSE_FO|"+token+"|"+day.strftime("%d-%m-%Y"),
        "FIN",day.isoformat(),"10000","CE",False,40,"FINNIFTY TYPED CE")


class PrivateTypedInputTests(TestCase):
    def _fixture(self):
        from datetime import timedelta
        owner,account=uuid4(),uuid4()
        binding=(1,datetime(2023,1,1,tzinfo=timezone.utc))
        reviews, packets, entries = {}, [], []
        open_days={FIRST,LAST}
        for i in range((LAST-FIRST).days+1):
            day=FIRST+timedelta(days=i)
            for seg in ("NSE_EQ","NSE_FNO"):
                opened=day in open_days
                row=session_row(seg,day.isoformat(),"open" if opened else "closed",
                    URL,[("09:15","15:30",URL)] if opened else [])
                row["source_review"]=dict(fetched_at="2025-01-09T23:59:00+00:00",
                    valid_from=day.isoformat(),valid_through=day.isoformat())
                row["batch_digest"]="1"*64
                reviews[seg,day.isoformat()]=row
        for day,token in ((FIRST,"991001"),(LAST,"991002")):
            option=packet(day,reviews["NSE_FNO",day.isoformat()],contract(day,token))
            spot=packet(day,reviews["NSE_EQ",day.isoformat()])
            for item in (option,spot):
                review=reviews["NSE_EQ" if item["kind"]=="spot" else "NSE_FNO",day.isoformat()]
                entries.append(source.ManifestEntry(day,item["kind"],item["series_key"],
                    digest(item),None,item["calendar_digest"],digest(review)))
                packets.append(item)
        m=source.PrivateManifest(owner,account,binding,"FIN",FIRST,LAST,TODAY,
            typed.FAMILY,source.MAX_ENTRIES,tuple(entries),"")
        m=replace(m,source_sha256=digest(m.canonical()))
        pool,reader=Mock(service="workspace"),Mock(service="reader")
        @contextmanager
        def transaction():
            yield Mock()
        reader.transaction.side_effect=transaction
        return pool,reader,owner,account,binding,m,reviews,packets

    def test_full_732_day_scope_is_one_pinned_typed_input(self):
        p,r,u,a,b,m,cal,packets=self._fixture()
        with patch.object(typed,"calendar_rows",return_value=cal), \
             patch.object(source.PrivateManifestReader,"read_page",
                 side_effect=lambda *,offset,size,**_:tuple(packets[offset:offset+size])) as page:
            prepared=typed.read_private_provider_manifest_history(p,r,u,a,b,m,POLICY)
        self.assertEqual(prepared.receipt["reviewed_open_dates"],[FIRST.isoformat(),LAST.isoformat()])
        self.assertEqual(prepared.receipt["scope"]["first"],FIRST.isoformat())
        self.assertEqual(prepared.receipt["scope"]["last"],LAST.isoformat())
        self.assertEqual(prepared.receipt["spot_rows"],750)
        self.assertEqual(prepared.receipt["option_rows"],750)
        self.assertEqual(len(prepared.receipt["calendar_evidence"]),732)
        self.assertEqual(prepared.receipt["private_manifest_sha256"],m.source_sha256)
        self.assertFalse(prepared.receipt["coverage_verified"])
        self.assertNotIn("options",prepared.data)
        self.assertEqual(prepared.data["_typed_series"].evidence()["dataset_sha256"],
                         prepared.receipt["dataset_sha256"])
        self.assertEqual([c.kwargs for c in page.call_args_list],
                         [dict(offset=0,size=2),dict(offset=2,size=2)])
        self.assertEqual({row["batch_digest"] for row in prepared.data["spot"]},
                         {m.entries[1].content_digest,m.entries[3].content_digest})

    def test_family_missing_day_coverage_and_bounds_fail_closed(self):
        p,r,u,a,b,m,cal,packets=self._fixture()
        with patch.object(typed,"calendar_rows",return_value=cal), \
             patch.object(source.PrivateManifestReader,"read_page") as page:
            for family in ("private_legacy_sqlite_paise", source.active.SOURCE):
                with self.assertRaises(ValueError):
                    typed.read_private_provider_manifest_history(p,r,u,a,b,replace(m,family=family),POLICY)
            with self.assertRaises(ValueError):
                typed.read_private_provider_manifest_history(p,r,u,a,b,m,replace(POLICY,calendar_days=31))
            missing=replace(m,entries=m.entries[:2],source_sha256="")
            missing=replace(missing,source_sha256=digest(missing.canonical()))
            with self.assertRaises(ValueError):
                typed.read_private_provider_manifest_history(p,r,u,a,b,missing,POLICY)
            wrong=replace(m,entries=(replace(m.entries[0],review_sha256="a"*64),*m.entries[1:]),source_sha256="")
            wrong=replace(wrong,source_sha256=digest(wrong.canonical()))
            with self.assertRaises(Denied):
                typed.read_private_provider_manifest_history(p,r,u,a,b,wrong,POLICY)
            page.assert_not_called()

    def test_closed_date_calendar_change_and_corrupt_page_refuse_release(self):
        p,r,u,a,b,m,cal,packets=self._fixture()
        with patch.object(typed,"calendar_rows",return_value=cal), \
             patch.object(source.PrivateManifestReader,"read_page",
                 side_effect=lambda *,offset,size,**_:tuple(packets[offset:offset+size])):
            prepared=typed.read_private_provider_manifest_history(p,r,u,a,b,m,POLICY)
        with patch.object(typed,"calendar_rows",return_value=cal), \
             patch.object(source,"assert_current_manifest_locked",return_value=True):
            self.assertTrue(typed.assert_current_private_source_locked(p,Mock(),r,u,a,b,prepared))
            # A closed day is not represented by a manifest entry; changing
            # its review must still invalidate the full-window proof.
            day="2023-01-10"
            for seg in ("NSE_EQ","NSE_FNO"):
                cal[seg,day]["source_review"]["fetched_at"]="2025-01-09T22:59:00+00:00"
            with self.assertRaises(Denied):
                typed.assert_current_private_source_locked(p,Mock(),r,u,a,b,prepared)
        corrupt=dict(packets[0],rows=[*packets[0]["rows"][:-1]])
        with patch.object(typed,"calendar_rows",return_value=cal), \
             patch.object(source.PrivateManifestReader,"read_page",return_value=(corrupt,packets[1])):
            with self.assertRaises(Denied):
                typed.read_private_provider_manifest_history(p,r,u,a,b,m,POLICY)


def exercise_private_typed_history(pool, reader, ingest, owner, account, binding):
    """Run only in #824's real disposable PostgreSQL fixture."""
    import sys
    from pathlib import Path
    from gb_backend.database.private_upstox_backtest import load_batches

    first,last=date(2011,7,4),date(2011,7,5)
    days=(first,last)
    reviews={}
    for day in days:
        for seg in ("NSE_EQ","NSE_FNO"):
            row=session_row(seg,day.isoformat(),"open",URL,[("09:15","15:30",URL)])
            row["source_review"]=dict(fetched_at="2011-07-06T00:00:00+00:00",
                valid_from=day.isoformat(),valid_through=day.isoformat())
            reviews[seg,day.isoformat()]=row
    plan=dict(version=1,kind="calendar",source="official_exchange_circular",
        scope=dict(first=first.isoformat(),last=last.isoformat()),
        observations=[reviews[k] for k in sorted(reviews)])
    assert apply_reference(ingest,plan,report(plan)["sha256"])["state"]=="imported"
    identity=contract(date(2011,7,28),"991003")
    for day in days:
        for item in (packet(day,reviews["NSE_EQ",day.isoformat()]),
                     packet(day,reviews["NSE_FNO",day.isoformat()],identity)):
            assert archive.publish(pool,owner,account,binding,item,today=TODAY)=="stored"
    def capture():
        return source.capture_manifest(pool,reader,owner,account,binding,"FIN",first.isoformat(),
            last.isoformat(),family=typed.FAMILY,today=TODAY)
    old=capture()
    prepared=typed.read_private_provider_manifest_history(pool,reader,owner,account,binding,old,POLICY)
    assert prepared.receipt["option_rows"]==prepared.receipt["spot_rows"]==750
    # Compare the existing eager private helper and the same shared Builder
    # model; the verified private path is not a second engine.
    @contextmanager
    def workspace():
        with pool.workspace(owner) as c:
            yield c,owner
    with reader.transaction() as c:
        calendar=typed.calendar_rows(c,first.isoformat(),last.isoformat())
    spot,contracts,options=load_batches(workspace,owner,(account,binding[0]),"FIN",
        set(days),calendar,"NSE_EQ",TODAY)
    builder=str(Path(__file__).resolve().parents[1]/"builder")
    if builder not in sys.path:sys.path.insert(0,builder)
    import algo_builder as engine
    eager=history.builder_input(dict(spot=spot,contracts=contracts,options=options),engine)
    streamed=history.builder_input(prepared.data,engine,typed_series=prepared.data["_typed_series"])
    assert engine.np.array_equal(eager.t,streamed.t)
    for name in ("o","h","l","c","v"):
        assert engine.np.array_equal(getattr(eager,name),getattr(streamed,name),equal_nan=True)
    assert eager.opt_contract_lot==streamed.opt_contract_lot and set(eager.opt)==set(streamed.opt)
    for key in eager.opt:
        for a,b in zip(eager.opt[key],streamed.opt[key]):
            assert engine.np.array_equal(a,b,equal_nan=True)
        for a,b in zip(eager.opt_liq[key][:2],streamed.opt_liq[key][:2]):
            assert engine.np.array_equal(a,b,equal_nan=True)
    with pool.workspace(owner) as c:
        assert typed.assert_current_private_source_locked(pool,c,reader,owner,account,binding,prepared)
    other=archive.exact_option_identity("NSE_FO|991004|28-07-2011","FIN","2011-07-28",
        "10050","CE",False,40,"FINNIFTY OTHER CE")
    assert archive.publish(pool,owner,account,binding,
        packet(first,reviews["NSE_FNO",first.isoformat()],other),today=TODAY)=="stored"
    replay=typed.read_private_provider_manifest_history(pool,reader,owner,account,binding,old,POLICY)
    assert replay.receipt["dataset_sha256"]==prepared.receipt["dataset_sha256"]
    try:
        with pool.workspace(owner) as c:
            typed.assert_current_private_source_locked(pool,c,reader,owner,account,binding,prepared)
    except Denied:pass
    else:raise AssertionError("stale private manifest accepted")
    fresh=typed.read_private_provider_manifest_history(pool,reader,owner,account,binding,capture(),POLICY)
    assert fresh.receipt["option_rows"]==1125
    assert fresh.receipt["dataset_sha256"]!=prepared.receipt["dataset_sha256"]
    print("PRIVATE TYPED BACKTEST PG PASS: pinned exact pages and batch digests, shared Builder model parity, "
          "append exclusion and stale final fence; no route admission",flush=True)
