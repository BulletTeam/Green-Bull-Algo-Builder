"""Disposable PostgreSQL end-to-end acceptance for provider archive evidence."""
from copy import deepcopy
import datetime as dt
import sqlite3
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from starlette.testclient import TestClient

from desk_identity_api import create_app
from pg_identity import PgIdentity
from gb_backend.database import derivative_plans as plans,derivative_store as store,derivative_reader as reader
from gb_backend.database.reference_plans import digest,session_row,report as reference_report
from gb_backend.database.reference_store import apply_reference
from test_derivative_archive import FIRST,LAST,URL,fixture_dhan,fixture_options,fixture_futures,pages,epoch,attach_future_evidence


def reject(fn):
    try:fn()
    except ValueError:return
    raise AssertionError("invalid derivative evidence accepted")


def verify_receipt(r):
    assert r["evidence_sha256"]==digest({k:v for k,v in r.items() if k!="evidence_sha256"})


def catalog_scope(**filters):
    return dict({"archive":None,"identity_kind":None,"underlying":None,"instrument_kind":None,
                 "expiry":None,"security_id":None,"after":None},**filters)


def exercise_derivatives(pools,root):
    ingest=pools["ingest"];read=pools["reader"]
    dhan=root/"dhan-fixture.db";keys=fixture_dhan(dhan)
    contract_evidence=attach_future_evidence(dhan)
    option=root/"option-fixture.db";n=fixture_options(option,large=True)
    future=root/"future-fixture.db";fixture_futures(future)
    imported={}
    for path,archive in ((dhan,"dhan"),(option,"upstox_option"),(future,"upstox_future_proxy")):
        for p in pages(path,archive,limit=200):
            r=plans.report(p)
            reject(lambda:store.apply_plan(read,p,r["sha256"]))
            reject(lambda:store.apply_plan(ingest,p,"wrong"))
            assert store.apply_plan(ingest,p,r["sha256"])["state"]=="imported"
            assert store.apply_plan(ingest,p,r["sha256"])["state"]=="already_imported"
            imported.setdefault(p["identity"]["series_id"],[]).append(p)
    assert len(imported)==6
    by_kind={}
    for sid,group in imported.items():
        i=group[0]["identity"]
        by_kind[(i["archive"],i["source_key"])]=sid
    df=by_kind[("dhan",keys["future"])]
    dr=by_kind[("dhan",keys["rolling"])]
    de=by_kind[("dhan",keys["empty"])]
    oc=by_kind[("upstox_option","NSE_FO|101|27-11-2026")]
    op=by_kind[("upstox_option","NSE_FO|102|27-11-2026")]
    fv=by_kind[("upstox_future_proxy","N50")]
    with read.transaction() as c:
        assert c.execute(text("SELECT count(*) FROM gb_market.derivative_observations")).scalar_one()==n+9
        assert c.execute(text("SELECT count(*) FROM gb_market.derivative_source_jobs")).scalar_one()==3
    # A genuinely new Dhan acquisition is append-only; identical source
    # acquisition timestamp with different OHLC is a conflict.
    original=imported[df][0]
    first_ts=original["observations"][0]["ts"]
    changed=deepcopy(original);changed["observations"][0]["close"]="103.00000000"
    reject(lambda:store.apply_plan(ingest,changed,plans.report(changed)["sha256"]))
    with sqlite3.connect(dhan) as c:
        c.execute("UPDATE bars SET c=103,fetched_at=fetched_at+60 WHERE series_id=? AND ts=?",(keys["future"],first_ts))
    revised=next(p for p in pages(dhan,"dhan") if p["identity"]["source_key"]==keys["future"])
    assert store.apply_plan(ingest,revised,plans.report(revised)["sha256"])["state"]=="imported"
    with read.transaction() as c:
        assert c.execute(text("SELECT count(*) FROM gb_market.derivative_observations")).scalar_one()==n+10
    # Legacy option archive cannot invent an acquisition revision to overwrite
    # an earlier imported observation. Even metadata changes fail closed.
    bad=deepcopy(imported[oc][0]);bad["observations"][0]["close"]="103.00000000"
    reject(lambda:store.apply_plan(ingest,bad,plans.report(bad)["sha256"]))
    bad=deepcopy(imported[oc][0]);i=bad["identity"]
    from gb_backend.database.derivative_identity import upstox_option_identity
    bad["identity"]=upstox_option_identity(i["source_key"],i["underlying"],i["expiry"],i["strike"],i["option_type"],
                                           1,130,i["metadata"]["trading_symbol"])
    reject(lambda:store.apply_plan(ingest,bad,plans.report(bad)["sha256"]))
    # Explicit reviewed derivative session grid, not equity-calendar substitution.
    calendar=dict(version=1,kind="calendar",source="reviewed_sqlite_sessions",scope=dict(first=FIRST,last=LAST),
                  observations=[session_row("NSE_FNO",FIRST,"open",URL,[("09:15","09:20",URL)]),
                                session_row("NSE_FNO",LAST,"open",URL,[("09:15","09:20",URL)])])
    apply_reference(ingest,calendar,reference_report(calendar)["sha256"])
    summary=reader.overview(read)
    assert sum(x["series"] for x in summary["series"])==6 and not summary["coverage_verified"]
    catalog=reader.catalog(read,catalog_scope(archive="upstox_option",underlying="N50",expiry=LAST))
    verify_receipt(catalog)
    assert {x["identity"]["series_id"] for x in catalog["items"]}=={oc,op}
    assert any(x["last_ts"] is None for x in catalog["items"])
    rolling=reader.catalog(read,catalog_scope(archive="dhan",security_id="13"))
    assert rolling["items"][0]["relative_selector"] and rolling["items"][0]["identity"]["series_id"]==dr
    scope=dict(series_id=df,first=FIRST,last=LAST,as_of=None)
    current=reader.bars(read,dict(scope,after=None))
    assert current["items"][0]["close"]=="103.00000000"
    cutoff=dt.datetime.fromtimestamp(original["observations"][0]["revision_epoch"],dt.timezone.utc).isoformat()
    previous=reader.bars(read,dict(scope,as_of=cutoff,after=None))
    assert previous["items"][0]["close"]=="102.00000000"
    assert previous["items"][0]["observed_at"]==cutoff
    for r in (current,previous):verify_receipt(r)
    d=reader.inspect(read,scope)
    verify_receipt(d)
    retained=d["retained_revisions"]["days"]
    assert len(retained)==2 and retained[0]["retained_rows"]==5 and retained[0]["distinct_timestamps"]==4
    assert retained[0]["additional_revision_keys"]==1 and retained[0]["duplicate_exact_keys"]==0
    assert retained[0]["unknown_acquisition_rows"]==0 and retained[0]["first_acquired_at"]==cutoff
    assert retained[1]["state"]=="no_retained_observations" and retained[1]["latest_acquired_at"] is None
    old=reader.inspect(read,dict(scope,as_of=cutoff))
    assert old["retained_revisions"]["cutoff_applied"]
    assert old["retained_revisions"]["days"][0]["retained_rows"]==len(previous["items"])==1
    assert old["retained_revisions"]["days"][0]["additional_revision_keys"]==0
    assert not d["retained_revisions"]["import_attempt_counts_included"]
    assert d["future_contract_evidence"]["state"]=="provider_master_observed"
    assert d["future_contract_evidence"]["items"][0]["evidence"]==contract_evidence
    assert not d["future_contract_evidence"]["exchange_verified"]
    old_scope=dict(scope,as_of="2026-11-26T01:59:00+00:00")
    assert reader.inspect(read,old_scope)["future_contract_evidence"]["state"]=="not_observed_at_cutoff"
    bad=deepcopy(original)
    from gb_backend.brokers.dhan.dhan_manifest import evidence_digest
    entry=bad["scope"]["future_contract_evidence"][0]
    entry["evidence"]["expiry"]="2026-12-31"
    entry["digest"]=evidence_digest(entry["evidence"])
    reject(lambda:store.apply_plan(ingest,bad,plans.report(bad)["sha256"]))
    assert d["quality"]["days"][0]["grid"]["missing_ranges"]==[[557,558]]
    assert d["quality"]["days"][0]["oi_changes"]["net_change_units"]=="15"
    assert d["jobs"]["items"][0]["status"]=="received" and not d["jobs"]["coverage_verified"]
    assert reader.inspect(read,dict(scope,series_id=de))["quality"]["observations"]==0
    assert reader.inspect(read,dict(scope,series_id=dr))["quality"]["days"][0]["oi_changes"]["net_change_units"] is None
    proxy=reader.inspect(read,dict(scope,series_id=fv))
    assert proxy["quality"]["days"][0]["prices"]["close"] is None and proxy["future_proxy"]
    unknown=proxy["retained_revisions"]["days"][0]
    assert unknown["state"]=="acquisition_unknown" and unknown["unknown_acquisition_rows"]==unknown["retained_rows"]>0
    assert unknown["first_acquired_at"] is None and unknown["latest_acquired_at"] is None
    print("DERIVATIVE RETAINED REVISION DATE AND CUTOFF PASS")
    opt=reader.bars(read,dict(scope,series_id=oc,after=None))
    assert len(opt["items"])==500 and opt["next"] is not None
    assert opt["items"][1]["volume"]=="9007199254740993"
    assert opt["items"][0]["oi_zero_ambiguous"] and opt["items"][0]["observed_at"] is None
    second=reader.bars(read,dict(scope,series_id=oc,after=opt["next"]))
    assert len(second["items"])==n-500 and second["next"] is None
    assert second["items"][0]["ts"]>opt["items"][-1]["ts"]
    assert reader.inspect(read,dict(scope,series_id=oc))["quality"]["observations"]==n
    reject(lambda:reader.bars(read,dict(scope,series_id=oc,as_of=cutoff,after=None)))
    # The shared Builder now accepts the exact same PostgreSQL archive without
    # materializing a SQLite mirror or implicitly selecting another provider.
    from gb_backend.database.builder_history import read_dataset,load_builder_dataset
    from gb_backend.database.pg_index_minutes import SOURCE,UPSTOX_SOURCE
    dataset_request=dict(instrument="N50",first=FIRST,last=LAST,spot_source=SOURCE,option_archive="upstox_option")
    raw,dataset=read_dataset(read,dataset_request)
    assert dataset["spot_rows"]==750 and dataset["option_rows"]==n
    assert dataset["option_contracts"]==1 and dataset["option_volume_precision_limited"]==1
    assert dataset["dataset_sha256"]==digest(raw) and not dataset["execution_eligible"]
    gb,loaded,receipt=load_builder_dataset(read,dataset_request)
    assert receipt==dataset and loaded.base==1 and len(loaded.t)==750
    k=(gb.day_int(LAST),"CE",26000.0)
    assert loaded.opt[k][4][0]==102.5 and loaded.opt_contract_lot[k]==65
    assert gb.np.isnan(loaded.opt_liq[k][0][0]) and gb.np.isnan(loaded.opt_liq[k][0][1])
    assert gb.np.isnan(loaded.opt_liq[k][1][0])
    missing=dict(dataset_request,spot_source=UPSTOX_SOURCE)
    assert read_dataset(read,missing)[1]["state"]=="no_spot_history"
    reject(lambda:load_builder_dataset(read,missing))
    reject(lambda:read_dataset(ingest,dataset_request))
    reject(lambda:read_dataset(read,dict(dataset_request,option_archive="dhan")))
    assert read_dataset(read,dict(dataset_request,option_archive=None))[1]["option_rows"]==0
    # Real, read-only SQL proof on the existing exact two-day fixture. Spy on
    # the executed query arguments (wraps, not a synthetic query result) so
    # the observation timestamps must be local even while both expiry
    # predicates preserve the same whole-range contract-selection horizon.
    from gb_backend.database import builder_history as bh
    from unittest.mock import patch as spy_patch
    f,l=dt.date.fromisoformat(FIRST),dt.date.fromisoformat(LAST)
    cursor_witness=[]
    original_query=bh.q
    def witnessed_query(c,sql,**params):
        result=original_query(c,sql,**params)
        if "ORDER BY b.series_id,b.ts,b.revision_epoch LIMIT :cap" in sql:
            cursor_witness.append((getattr(result.cursor,"name",None),
                                  dict(result.context.execution_options),result))
        return result
    with read.transaction() as c:
        c.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        with spy_patch.object(bh,"q",side_effect=witnessed_query):
            expected_contracts,expected_rows=bh._option_rows(c,dataset_request,f,l)
        actual_contracts={};actual_rows=[]
        partition_day=f
        while partition_day<=l:
            with spy_patch.object(bh,"q",side_effect=witnessed_query) as queries:
                these_contracts,these_rows=bh._option_rows(
                    c,dataset_request,partition_day,partition_day,expiry_scope=(f,l))
            assert len(queries.call_args_list)==2,queries.call_args_list
            lo,hi=plans.epoch_bounds(partition_day,partition_day)
            assert all(call.kwargs["lo"]==lo and call.kwargs["hi"]==hi
                       for call in queries.call_args_list)
            assert queries.call_args_list[0].kwargs["first"]==f
            assert queries.call_args_list[0].kwargs["expiry_limit"]==l+dt.timedelta(days=45)
            assert queries.call_args_list[0].kwargs["cap"]==bh.MAX_CONTRACTS+1
            assert queries.call_args_list[1].kwargs["cap"]==bh.MAX_OPTION_ROWS+1
            actual_contracts.update({r["series_id"]:r for r in these_contracts})
            actual_rows.extend(these_rows)
            partition_day+=dt.timedelta(days=1)
        assert actual_contracts=={r["series_id"]:r for r in expected_contracts}
        assert sorted(actual_rows,key=lambda r:(r["series_id"],r["ts"],r["revision_epoch"]))==expected_rows
        assert len(actual_rows)==n
        assert len(cursor_witness)==(l-f).days+2
        name,opts,_=cursor_witness[0]
        assert not name and not opts.get("stream_results") and not opts.get("yield_per"),(name,opts)
        for name,opts,result in cursor_witness[1:]:
            assert isinstance(name,str) and name,("partition must use psycopg named cursor",name)
            assert opts.get("yield_per")==opts.get("max_row_buffer")==2048
            assert opts.get("stream_results") is True and result.closed
        # Compare compact eligibility evidence against the independently
        # read raw rows and exact contract identities in real disposable PG.
        checked_days={f+dt.timedelta(days=i) for i in range((l-f).days+1)}
        expected_counts={}
        for row in expected_rows:
            key=(row["trade_day"],row["series_id"])
            expected_counts[key]=expected_counts.get(key,0)+1
        with spy_patch.object(bh,"q",side_effect=witnessed_query) as count_queries:
            summary_contracts,summary=bh._option_rows(c,dataset_request,f,l,
                reviewed_days=checked_days,expiry_scope=(f,l),eligibility_counts=True)
        assert summary_contracts==expected_contracts and summary==expected_counts and sum(summary.values())==n
        assert len(count_queries.call_args_list)==2
        name,opts,result=cursor_witness[-1]
        assert name and result.closed and opts.get("yield_per")==2048
        print("CENTRAL ELIGIBILITY COUNTS PG PASS: exact per-day/series counts and canonical contract rights, same bounded named cursor, no raw option list",flush=True)
        # Real overflow must fail with the bounded raw-cap reason, close its
        # server cursor, and not poison the existing read-only transaction.
        with spy_patch.object(bh,"MAX_OPTION_ROWS",1),spy_patch.object(bh,"q",side_effect=witnessed_query):
            try:bh._option_rows(c,dataset_request,f,f,expiry_scope=(f,l))
            except ValueError as exc:assert str(exc)=="historical option candle budget exceeded",str(exc)
            else:raise AssertionError("oversized streamed option rows admitted")
        name,opts,result=cursor_witness[-1]
        assert name and result.closed and opts.get("yield_per")==2048
        assert c.exec_driver_sql("SELECT 1").scalar_one()==1
    print("BOUNDED OPTION STREAM CURSOR PG PASS: named partition cursor, fixed 2048 batch, exact raw rows, overflow closure and ordinary reader unchanged",flush=True)
    print("BOUNDED OPTION PARTITION SQL PASS: local observation timestamps, global expiry horizon, exact retained rows",flush=True)
    print("BUILDER HISTORY PASS: exact canonical PostgreSQL sources, shared engine input, unknown liquidity and no fallback",flush=True)
    # Existing historical pricing/OI/levels engine now reads the central
    # archive via the same API, not a parallel model implementation.
    from gb_backend.ai.derivative_research import historical_research
    listed=reader.lab_expiries(read,"NIFTY",2026,11)
    assert listed["expiries"]==[LAST]
    contracts=reader.lab_contracts(read,"NIFTY",LAST,"26000",0)
    assert [x["symbol"] for x in contracts["contracts"]]==[oc]
    bundle=reader.lab_session(read,"NIFTY",LAST,[oc],FIRST)
    report=historical_research(bundle,dict(iv_pct="20",rate_pct="5"))
    assert report["archive_session"] and report["spot_observations"]==375
    sample=report["series"][0]
    assert sample["observations"]==4 and sample["expected_minutes"]==5 and sample["missing_minutes"]==1
    assert sample["points"][0]["oi"] is None and sample["points"][1]["volume"]=="9007199254740993"
    assert sample["points"][2]["oi_delta"]==20 and sample["accuracy"]["paired"]==4
    assert report["source_acquisition_available"] is False and report["batch_digests"]
    reject(lambda:reader.lab_session(read,"BANKNIFTY",LAST,[oc],FIRST))
    reject(lambda:reader.lab_session(read,"NIFTY",LAST,[dr],FIRST))
    r=reader.receipt(read,dict(digest=opt["items"][0]["batch_digest"]))
    verify_receipt(r)
    assert r["series_id"]==oc and r["source_scope"]["source_native_key"]==1
    for pool,sql in ((read,"DELETE FROM gb_market.derivative_observations"),
                     (ingest,"UPDATE gb_market.derivative_observations SET oi=0"),
                     (ingest,"DELETE FROM gb_market.derivative_series"),
                     (read,"DELETE FROM gb_market.derivative_batches"),
                     (ingest,"DELETE FROM gb_market.derivative_source_jobs")):
        try:
            with pool.transaction() as c:c.execute(text(sql))
        except DBAPIError:pass
        else:raise AssertionError("archive write privilege escaped append-only role")
    # Real archive -> canonical importer -> shared research API, using the
    # existing BN spot fixture with the first minute deliberately missing.
    # Imported option observations are explicit fixtures, not live quotes.
    from store import OPT_SCHEMA
    from test_derivative_archive import wall
    paired=root/"paired-options-fixture.db"
    with sqlite3.connect(paired) as c:
        for ddl in OPT_SCHEMA:c.execute(ddl)
        c.executemany("INSERT INTO contracts VALUES(?,?,?,?,?,?,?,?,?)",[
            (1,"NSE_FO|301|27-11-2026","BN",LAST,24000,"CE",1,30,"BANKNIFTY 24000 CE"),
            (2,"NSE_FO|302|27-11-2026","BN",LAST,24000,"PE",1,30,"BANKNIFTY 24000 PE")])
        for key,premium,oi in ((1,10000,120),(2,8000,80)):
            c.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",[
                (key,wall(FIRST,m),premium,premium+100,premium-100,premium,10,oi if m!=558 else None)
                for m in (555,556,558)])
            c.execute("INSERT INTO ostate VALUES(?,?,?,?)",(key,1,3,"2026-11-28T10:00:00"))
        # A second exact BN expiry on the same archived session, not a rolling selector.
        c.executemany("INSERT INTO contracts VALUES(?,?,?,?,?,?,?,?,?)",[
            (10,"NSE_FO|310|26-11-2026","BN",FIRST,24000,"CE",1,30,"BANKNIFTY 24000 CE nearer expiry"),
            (11,"NSE_FO|311|26-11-2026","BN",FIRST,24000,"PE",1,30,"BANKNIFTY 24000 PE nearer expiry")])
        for key,premium,oi in ((10,9000,100),(11,7000,75)):
            c.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",[
                (key,wall(FIRST,m),premium,premium+100,premium-100,premium,10,oi)
                for m in (555,556,558)])
            c.execute("INSERT INTO ostate VALUES(?,?,?,?)",(key,1,3,"2026-11-28T10:00:00"))
        # Separate FIN fixture: three same-side exact archive strikes with
        # known convex completed-close premiums; never a market quote.
        for key,strike,premium in ((7,90,1500),(8,100,800),(9,110,400)):
            c.execute("INSERT INTO contracts VALUES(?,?,?,?,?,?,?,?,?)",
                      (key,f"NSE_FO|{93000+key}|27-11-2026","FIN",LAST,strike,"CE",1,65,f"FIXTURE FIN {strike} CE"))
            c.execute("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",
                      (key,wall(FIRST,556),premium,premium,premium,premium,10,20))
            c.execute("INSERT INTO ostate VALUES(?,?,?,?)",(key,1,1,"2026-11-28T10:00:00"))
        automatic_day=(dt.date.fromisoformat("2026-10-13")-plans.EPOCH).days*1440
        c.execute("INSERT INTO contracts VALUES(?,?,?,?,?,?,?,?,?)",
                  (3,"NSE_FO|91301|15-10-2026","N50","2026-10-15",26000,"CE",1,65,"FIXTURE NIFTY 26000 CE"))
        c.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",[
            (3,automatic_day+m,10000,10100,9900,10000,500,1500) for m in range(555,930)])
        c.execute("INSERT INTO ostate VALUES(3,1,375,?)",("2026-10-16T10:00:00",))
        # Other valid retained contracts deliberately form the cross-product
        # of two later selected setup keys without satisfying either full tuple.
        for key,expiry,strike,side in ((4,"2026-10-15",25900,"PE"),(5,"2026-10-22",26000,"CE")):
            c.execute("INSERT INTO contracts VALUES(?,?,?,?,?,?,?,?,?)",
                      (key,f"NSE_FO|9130{key}|{expiry}","N50",expiry,strike,side,1,65,"FIXTURE CROSS PRODUCT"))
            c.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",[
                (key,automatic_day+m,8000,8100,7900,8000,500,1500) for m in range(555,930)])
            c.execute("INSERT INTO ostate VALUES(?,?,375,?)",(key,1,"2026-10-23T10:00:00"))
        # Reuse this existing disposable archive for the independent September
        # weekly-partition proof. Its expiry and observation range do not
        # intersect the October/November fixture queries below.
        weekly_days=[dt.date(2026,9,1)+dt.timedelta(days=i) for i in range(9)]
        weekly_rows=[(12,wall(d.isoformat(),m),10000,10100,9900,10000,500,1500)
                     for d in weekly_days if d.weekday()<5 for m in range(555,930)]
        # One retained non-continuous-session print must be counted, not used.
        weekly_rows.append((12,wall("2026-09-01",931),10000,10100,9900,10000,500,1500))
        c.execute("INSERT INTO contracts VALUES(?,?,?,?,?,?,?,?,?)",
                  (12,"NSE_FO|91401|10-09-2026","N50","2026-09-10",26000,
                   "CE",1,65,"SYNTHETIC CI NIFTY 26000 CE"))
        c.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",weekly_rows)
        c.execute("INSERT INTO ostate VALUES(12,1,?,?)",(len(weekly_rows),"2026-09-11T10:00:00"))
    paired_ids=[];term_ids=[];density_ids=[]
    for plan in pages(paired,"upstox_option"):
        assert store.apply_plan(ingest,plan,plans.report(plan)["sha256"])["state"]=="imported"
        if plan["identity"]["underlying"]=="BN":
            (paired_ids if plan["identity"]["expiry"]==LAST else term_ids).append(plan["identity"]["series_id"])
        elif plan["identity"]["underlying"]=="FIN":density_ids.append(plan["identity"]["series_id"])
    assert len(set(paired_ids))==2 and len(set(term_ids))==2 and len(set(density_ids))==3
    from gb_backend.database.pg_index_minutes import apply_plan as apply_spot, report as spot_report
    fin_spot=dict(version=1,source=SOURCE,instrument="FIN",first=FIRST,last=FIRST,rows=[
        dict(minute=wall(FIRST,m),open="100",high="100",low="100",close="100",volume=100)
        for m in (555,556,558)])
    assert apply_spot(ingest,fin_spot,spot_report(fin_spot)["sha256"])["state"]=="imported"
    density_request=dict(account_id=None,underlying="FINNIFTY",expiry=LAST,contracts=density_ids,
                         day=FIRST,assumptions=dict(iv_pct="20",rate_pct="0"))
    paired_request=dict(account_id=None,underlying="BANKNIFTY",expiry=LAST,contracts=paired_ids,
                        day=FIRST,assumptions=dict(iv_pct="20",rate_pct="5"))
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=read)
    origin="https://desk.example";base="/api/admin/data-center/derivatives"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        assert c.get(base).status_code==401
        history_inspect="/api/workspace/backtest/history/inspect"
        assert c.post(history_inspect,json=dataset_request).status_code==401
        assert c.post("/api/workspace/labs/options/history/read",json=paired_request).status_code==401
        for name,status in (("alice",403),("owner",200)):
            assert c.post("/api/auth/login",json=dict(username=name,password="ci-fixture-password-123")).status_code==200
            assert c.get(base).status_code==status
            history_receipt=c.post(history_inspect,json=dataset_request)
            assert history_receipt.status_code==200,history_receipt.text
            assert history_receipt.json()==dataset
            assert c.post(history_inspect,json=dict(dataset_request,option_archive="dhan")).status_code==400
            history="/api/workspace/labs/options/history"
            assert c.post(history+"/expiries",json=dict(account_id=None,underlying="NIFTY",year=2026,month=11)).json()["expiries"]==[LAST]
            assert c.post(history+"/contracts",json=dict(account_id=None,underlying="NIFTY",expiry=LAST,prefix="26000",after=0)).json()["contracts"][0]["symbol"]==oc
            request=dict(account_id=None,underlying="NIFTY",expiry=LAST,contracts=[oc],day=FIRST,assumptions=dict(iv_pct="20",rate_pct="5"))
            replay=c.post(history+"/read",json=request)
            assert replay.status_code==200,replay.text
            evidence=replay.json()
            assert evidence["archive_source"] and evidence["acquired_at"] is None and evidence["account_id"] is None
            assert evidence["report"]["series"][0]["observations"]==4
            attribution=evidence["report"]["series"][0]["premium_attribution"]
            assert (attribution["eligible_pairs"],attribution["nonconsecutive_pairs"],attribution["unmatched_spot_pairs"])==(2,1,0),attribution
            components=attribution["component_sums"]
            from decimal import Decimal
            assert Decimal(components["observed_change"])==Decimal("4.5")
            assert Decimal(components["observed_change"])==sum(Decimal(components[key]) for key in ("model_spot_change","model_time_change","unexplained_change"))
            assert not attribution["execution_eligible"] and not attribution["calibrated"]
            print("HISTORICAL PREMIUM ATTRIBUTION PG PASS: exact consecutive NIFTY pairs, gap excluded, matched-close model residual",flush=True)
            paired_response=c.post(history+"/read",json=paired_request)
            assert paired_response.status_code==200,paired_response.text
            pair_report=paired_response.json()["report"]
            curves=pair_report["selected_curve_diagnostics"]
            assert not curves["observed_forward_quote"] and not curves["multi_expiry_term_structure"]
            forward=curves["parity_implied_forward"][0]
            assert forward["call_contract"]["option_type"]=="CE" and forward["put_contract"]["option_type"]=="PE"
            assert forward["exact_minute_pairs"]==3 and forward["positive_preexpiry_pairs"]==3
            assert forward["latest"]["close_time"]==pair_report["straddles"][0]["points"][-1]["close_time"]
            pair=pair_report["straddles"][0];assert pair["matched"]==3 and pair["spot_matched"]==2
            first=pair["points"][0];assert first["observed_straddle"]=="180.00000000"
            assert first["observed_difference"]=="20.00000000" and first["spot_close"] is None
            assert first["parity_residual"] is None and first["parity_state"]=="spot_unavailable"
            assert pair_report["parity_summary"][0]["missing_spot"]==1
            for series in pair_report["series"]:
                attribution=series["premium_attribution"]
                assert (attribution["eligible_pairs"],attribution["nonconsecutive_pairs"],attribution["unmatched_spot_pairs"])==(0,1,1),attribution
                assert attribution["latest_pair"] is None and all(v is None for v in attribution["component_sums"].values())
                assert not attribution["execution_eligible"] and not attribution["calibrated"]
            exp=pair_report["exposure_map"];assert not exp["market_wide"] and not exp["signed_positions_available"]
            assert exp["strikes"][0]["points"][0]["call_oi"]==120 and exp["strikes"][0]["points"][0]["put_oi"]==80
            assert exp["strikes"][0]["points"][2]["call_oi"] is None
            assert not pair_report["execution_eligible"] and not pair_report["observed_tick_ltp_available"]
            # Exact owner-only central archive snapshot preview/save/read.
            snapshot_args=dict(underlying="BANKNIFTY",expiry=LAST,day=FIRST,contracts=paired_ids,expected_sha256=None)
            preview=c.post(history+"/snapshot",json=snapshot_args)
            assert preview.status_code==200,preview.text
            p=preview.json();saved_body=dict(snapshot_args,expected_sha256=p["evidence_sha256"])
            from gb_backend.ai.research_evidence import canonical
            assert p["evidence_sha256"]==canonical(p["report"])[1]
            assert p["report"]["snapshot_kind"]=="option_archive_snapshot_v1" and not p["report"]["point_in_time_verified"]
            assert len(p["report"]["pairs"][0]["points"])==3
            assert p["report"]["pairs"][0]["points"][0]["observed_straddle"]=="180.00000000"
            assert p["report"]["pairs"][0]["points"][0]["spot_close"] is None
            assert p["report"]["series"][0]["points"][0]["source_acquired_at"] is None
            assert c.post(history+"/snapshot",json=dict(saved_body,expected_sha256="0"*64)).status_code==400
            assert c.post(history+"/snapshot",json=dict(snapshot_args,account_id="not_allowed")).status_code==400
            if name=="owner":
                assert c.post("/api/workspace/research/read",json={"report_id":alice_archive_snapshot}).status_code==404
            saved=c.post(history+"/snapshot",json=saved_body)
            assert saved.status_code==200,saved.text
            receipt=saved.json()
            assert c.post(history+"/snapshot",json=saved_body).json()==receipt
            stored=c.post("/api/workspace/research/read",json={"report_id":receipt["report_id"]})
            assert stored.status_code==200 and stored.json()["private"] is True
            assert stored.json()["report"]==p["report"] and stored.json()["evidence_sha256"]==p["evidence_sha256"]
            if name=="alice":alice_archive_snapshot=receipt["report_id"]
            # Compare two saved exact expiries only. Verify private same-owner IDs/hashes.
            near_args=dict(snapshot_args,expiry=FIRST,contracts=term_ids)
            near_preview=c.post(history+"/snapshot",json=near_args)
            assert near_preview.status_code==200,near_preview.text
            near_saved=c.post(history+"/snapshot",json=dict(near_args,expected_sha256=near_preview.json()["evidence_sha256"]))
            assert near_saved.status_code==200,near_saved.text
            near=near_saved.json()
            refs=[{k:x[k] for k in ("report_id","evidence_sha256")} for x in (near,receipt)]
            term_body=dict(reports=refs,strike="24000",side="CE",rate_pct="5",expiry_cutoff="15:30")
            term=c.post(history+"/term",json=term_body)
            assert term.status_code==200,term.text
            t=term.json();verify_receipt(t)
            assert [x["expiry"] for x in t["rows"]]==[FIRST,LAST] and t["common_retained_preexpiry_minutes"]==2
            assert all(x["pair_state"]=="parity_implied_from_completed_closes" for x in t["rows"])
            assert not t["observed_forward_quote"] and not t["execution_eligible"]
            assert c.post(history+"/term",json=dict(term_body,reports=[dict(refs[0],evidence_sha256="0"*64),refs[1]])).status_code==400
            assert c.post(history+"/term",json=dict(term_body,account_id="forbidden")).status_code==400
            library=c.get("/api/workspace/research/library").json()["items"]
            assert {(x["option_day"],x["option_expiry"]) for x in library if x["report_id"] in {r["report_id"] for r in refs}}=={(FIRST,FIRST),(FIRST,LAST)}
            if name=="alice":alice_term_refs=refs
            else:assert c.post(history+"/term",json=dict(term_body,reports=alice_term_refs)).status_code==404
            print("RETAINED OPTION TERM COMPARE PASS: real same-owner archive snapshots, exact common close, hash/owner and no account path",flush=True)
            print("OPTION ARCHIVE SNAPSHOT PASS: private exact central rows, paired closes, source hash and idempotence",flush=True)
            density_response=c.post(history+"/read",json=density_request)
            assert density_response.status_code==200,density_response.text
            density_report=density_response.json()["report"]["probability_distribution_evidence"]
            assert density_report["state"]=="finite_strike_diagnostic",density_report
            assert density_report["empirical"]["samples"]==1 and density_report["empirical"]["gap_pairs_skipped"]==1
            side,=density_report["sides"];point,=side["points"]
            assert point["implied_local_density_per_inr"]=="0.03000000"
            assert point["triangular_weighted_mass_diagnostic"]=="0.30000000"
            assert len(side["exact_option_rows"])==3
            assert {r["series_id"] for r in side["exact_option_rows"]}==set(density_ids)
            assert all(r["source_batch_sha256"] in density_report["batch_digests"] and r["source_acquired_at"] is None for r in side["exact_option_rows"])
            assert not density_report["terminal_distribution_complete"] and not density_report["execution_eligible"]
            assert density_report["tail_probability"] is None and not density_report["simultaneous_executable_quotes"]
            assert c.post(history+"/read",json=dict(paired_request,underlying="NIFTY")).status_code==400
            assert c.post(history+"/read",json=dict(request,contracts=[dr])).status_code==400
            assert c.post(base+"/catalog",json=catalog_scope(archive="upstox_option")).status_code==status
            assert c.post(base+"/inspect",json=scope).status_code==status
            assert c.post(base+"/bars",json=dict(scope,after=None)).status_code==status
            assert c.post(base+"/receipt",json=dict(digest=opt["items"][0]["batch_digest"])).status_code==status
            if name=="owner":
                assert c.post(base+"/bars",json=dict(scope,after=None,owner_id="foreign")).status_code==400
                assert c.post(base+"/inspect",json=dict(scope,series_id="f"*64)).status_code==400
                assert c.post(base+"/inspect",json=dict(scope,series_id=oc,as_of=cutoff)).status_code==400
                assert c.post(base+"/catalog",json=dict(catalog_scope(),security_id="13")).status_code==400
            assert c.post("/api/auth/logout",json={}).status_code==200
    print("GB-04-04 RETAINED FINITE STRIKE DENSITY PASS: authenticated PostgreSQL fixture; no terminal normalization",flush=True)
    print("A3 EXACT PAIR PASS: canonical archive, authenticated synthetic/straddle, missing spot, selected OI and descriptive parity",flush=True)
    exercise_dhan_option_receipts(pools)
    exercise_automatic_saved_backtest(pools,root,paired)
    exercise_typed_seven_day_partitions(pools,paired)
    print("DERIVATIVE ARCHIVE PASS: exact provider identities, immutable revisions, null/OI provenance, bounded reads and owner authorization",flush=True)



def exercise_automatic_saved_backtest(pools,root,archive):
    """Actual saved revision, HTTPS authentication, PostgreSQL and shared evaluator."""
    from broker_vault import load_key
    from gb_backend.database.pg_index_minutes import SOURCE,apply_plan,report as spot_report

    first="2026-10-13"
    day=(dt.date.fromisoformat(first)-plans.EPOCH).days*1440
    ingest=pools["ingest"]
    calendar=dict(version=1,kind="calendar",source="reviewed_sqlite_sessions",
                  scope=dict(first=first,last=first),observations=[
                  session_row(segment,first,"open",URL,[("09:15","15:30",URL)])
                  for segment in ("NSE_EQ","NSE_FNO")])
    apply_reference(ingest,calendar,reference_report(calendar)["sha256"])
    spot=dict(version=1,source=SOURCE,instrument="N50",first=first,last=first,rows=[
        dict(minute=day+m,open="26000",high="26001",low="25999",close="26000",volume=100)
        for m in range(555,930)])
    assert apply_plan(ingest,spot,spot_report(spot)["sha256"])["state"]=="imported"
    cursor=None
    while True:
        page,cursor=plans.read_page(archive,"upstox_option",first,first,cursor,200,
                                   today=dt.date(2026,12,6),now=dt.datetime(2026,12,6,12,tzinfo=dt.timezone.utc))
        if not page:break
        assert store.apply_plan(ingest,page,plans.report(page)["sha256"])["state"]=="imported"
        if cursor is None:break
    # Real reviewed-calendar/spot/option PostgreSQL receipt, not a
    # transport simulation. Existing one-day automatic archive fixture is
    # sufficient to prove the partition reader is connected to these exact
    # retained rows; no route changes or new fixture records.
    from gb_backend.database import builder_history as bh
    from gb_backend.strategy.backtest_partition_input import read_partitioned_saved_history
    partition_scope=dict(instrument="N50",first=first,last=first)
    selected=dt.date.fromisoformat(first);clock=dt.date(2026,12,6)
    monolithic,mono_receipt=bh._automatic_history(pools["reader"],partition_scope,
                                                selected,selected,clock)
    segmented,split_receipt=read_partitioned_saved_history(
        pools["reader"],partition_scope,today=clock,partition_days=1)
    assert segmented is not None and segmented==monolithic
    assert split_receipt==mono_receipt and split_receipt["spot_rows"]==375
    assert split_receipt["option_rows"]>0 and not split_receipt["execution_eligible"]
    # Private typed source is explicitly opt-in and never returns the
    # materialized options collection. The real PG receipt is identical.
    typed_data,typed_receipt=read_partitioned_saved_history(
        pools["reader"],partition_scope,today=clock,partition_days=1,typed_source=True)
    assert typed_receipt==split_receipt and "options" not in typed_data
    assert typed_data["spot"]==segmented["spot"] and typed_data["contracts"]==segmented["contracts"]
    # Compare to the original canonical encoder independently; comparing the
    # two receipt readers alone would also pass if both hashed different bytes.
    coverage_keys={"calendar_verified","source_policy","reviewed_open_dates","calendar_evidence",
                   "reviewed_spot_minutes","excluded_outside_reviewed_session",
                   "excluded_spot_outside_reviewed_session","gaps"}
    coverage={key:split_receipt[key] for key in coverage_keys if key in split_receipt}
    candidate=dict(segmented,coverage=coverage)
    from gb_backend.database.reference_plans import canonical
    from gb_backend.database.retained_dataset_digest import canonical_dataset_chunks
    original=canonical(candidate).encode("utf-8")
    assert b"".join(canonical_dataset_chunks(candidate))==original
    assert split_receipt["dataset_sha256"]==digest(candidate)
    print("STREAMED DATASET DIGEST PG PASS: original canonical bytes and SHA-256 of actual reviewed retained archive",flush=True)
    print("PARTITIONED SAVED HISTORY PG PASS: reviewed calendar, exact single spot source, global canonical receipt",flush=True)
    auth=PgIdentity(pools["identity"],pools["workspace"],pools["account"],load_key(root/"runtime"),pools["reader"])
    origin="https://desk.example"
    app=create_app(None,origin,auth=auth)
    with TestClient(app,base_url=origin,headers={"Origin":origin}) as alice:
        login=alice.post("/api/auth/login",json={"username":"alice","password":"ci-fixture-password-123"})
        assert login.status_code==200,login.text
        fixture_settings={"general":{"from":first,"to":first,"tf":1,"win_from":"09:15","win_to":"09:20","sqoff":"09:25"},
                          "ind":{},"cases":[{"trigger":"time","entry_time":"09:16","action":"BUY","opt":"CE",
                          "entry":[],"exit":[],"strike":{"mode":"offset","off":0},
                          "sl":{"mode":"none"},"tp":{"mode":"none"},"time_stop":1}]}
        saved=alice.post("/api/workspace/strategies/save",json={
            "name":"Automatic archive fixture","instrument":"N50","settings":fixture_settings})
        assert saved.status_code==200,saved.text
        item=saved.json()
        identity={k:item[k] for k in ("strategy_id","snapshot_hash")}
        # Explicit internal compact-model opt-in against the same actual
        # reviewed PostgreSQL archive; the public route below stays eager.
        model_saved=dict(identity,instrument="N50",settings=fixture_settings)
        eager=bh.run_saved_backtest(pools["reader"],model_saved,partition_scope,today=clock,capture_report=True)
        compact=bh.run_saved_backtest(pools["reader"],model_saved,partition_scope,today=clock,
                                      capture_report=True,compressed_prices=True)
        assert eager==compact and eager["backtest_performed"] and eager["result"]["trades"]
        assert eager["_completed_charts"] and all(c.get("spot") and c.get("prem")
                                                 for c in eager["_completed_charts"].values())
        print("CENTRAL COMPRESSED MODEL OPT-IN PG PASS: eager and compact actual engine, exact report and chart parity",flush=True)
        typed_result=bh.run_saved_backtest(pools["reader"],model_saved,partition_scope,today=clock,
                                      capture_report=True,compressed_prices=True,typed_source=True)
        assert typed_result==eager and typed_result["_completed_charts"]
        import algo_builder as model_engine
        previous_tf=model_engine.BASE_TF
        try:
            model_engine.BASE_TF=1
            eager_model=bh.builder_input(segmented,model_engine)
            sink=typed_data["_typed_series"]
            by_id={r["series_id"]:model_engine.day_int(r["expiry"]) for r in segmented["contracts"]}
            assert {(by_id[d.series_id],day) for d in sink.descriptors() for day in d.trade_days}=={
                (by_id[r["series_id"]],r["trade_day"]) for r in segmented["options"]}
            typed_model=bh.builder_input(typed_data,model_engine,compressed_prices=True,typed_series=sink)
            assert model_engine.replay_dataset_digest(eager_model)==model_engine.replay_dataset_digest(typed_model)
            assert eager_model.exp_lot==typed_model.exp_lot and eager_model.exp_range==typed_model.exp_range
            assert sink.storage_info()["state"]=="consumed"
            assert sink.storage_info()["remaining_typed_payload_bytes"]==0
        finally:
            model_engine.BASE_TF=previous_tf
        print("CENTRAL TYPED SOURCE OPT-IN PG PASS: exact canonical receipt, model digest, expiry evidence, actual saved trades and charts, no raw options list",flush=True)
        del eager,compact,typed_result,eager_model,typed_model,typed_data
        preflight=alice.post("/api/workspace/backtest/coverage",json=identity)
        assert preflight.status_code==200,preflight.text
        coverage=preflight.json()
        assert (coverage["state"],coverage["through_date"],coverage["max_days"])==("verified",first,1),coverage
        assert coverage["spot_source"]==SOURCE and coverage["covered_dates"]==[first]
        params=dict(identity,days=1,coverage_token=coverage["coverage_token"])
        oversized=alice.post("/api/workspace/backtest/saved",json=dict(params,days=2))
        assert oversized.status_code==400 and oversized.json()["error"]=="backtest_duration_exceeds_archive",oversized.text
        stale=alice.post("/api/workspace/backtest/saved",json=dict(params,coverage_token="0"*64))
        assert stale.status_code==400 and stale.json()["error"]=="archive_coverage_changed",stale.text
        r=alice.post("/api/workspace/backtest/saved",json=params)
        assert r.status_code==200,r.text
        result=r.json()
        assert result["backtest_performed"] and result["result"]["trades"],result
        assert result["dataset"]["scope"]["spot_source"]==SOURCE
        assert result["dataset"]["scope"]["option_archive"]=="upstox_option"
        assert result["dataset"]["calendar_verified"] and result["dataset"]["reviewed_spot_minutes"]==375
        assert result["dataset"]["reviewed_open_dates"]==[first]
        assert result["execution_eligible"] is False and result["live_orders_enabled"] is False
        assert not alice.post("/api/workspace/backtest/saved",json={**params,"spot_source":SOURCE}).is_success
        # Actual internal saved route -> durable paged PostgreSQL store ->
        # existing HTTPS read/list/chart. No public paged selector or new
        # archive fixture: use the reviewed one-day rows above.
        from unittest.mock import patch
        from uuid import uuid4
        from desk_identity_api import COOKIE
        from desk_auth import Denied
        from gb_backend.strategy import pg_backtest_paged as paged_store
        token=alice.cookies.get(COOKIE)
        assert isinstance(token,str) and token
        rid=str(uuid4())
        limits=dict(max_archive_bytes=128*1024*1024,max_charts=2500,
                    max_legs_per_trade=8,max_trades=2500)
        request=dict(params,run_id=rid)
        with patch.object(model_engine,"backtest",wraps=model_engine.backtest) as evaluate, \
             patch.object(model_engine,"completed_backtest_charts",wraps=model_engine.completed_backtest_charts) as render, \
             patch.object(paged_store,"retain_paged",wraps=paged_store.retain_paged) as retain:
            try:
                auth.backtest_saved_strategy(token,dict(request,coverage_token="0"*64),paged_limits=limits)
            except Denied as e:
                assert str(e)=="archive_coverage_changed",str(e)
            else:
                raise AssertionError("stale token reached paged retention")
            assert (evaluate.call_count,retain.call_count,render.call_count)==(1,0,0)
            paged=auth.backtest_saved_strategy(token,request,paged_limits=limits)
            assert paged["run_id"]==rid and paged["backtest_performed"]
            assert not paged["execution_eligible"] and not paged["live_orders_enabled"]
            assert paged["dataset"]==result["dataset"] and paged["result"]==result["result"]
            assert paged["input_snapshot"]==result["input_snapshot"]
            assert paged["input_snapshot_canonical_json"]==result["input_snapshot_canonical_json"]
            assert (evaluate.call_count,retain.call_count,render.call_count)==(2,1,len(paged["result"]["trades"]))
            page=alice.post("/api/workspace/backtest/report",json=dict(run_id=rid))
            assert page.status_code==200 and page.json()==paged,page.text
            history=alice.post("/api/workspace/backtest/reports",json=identity)
            assert history.status_code==200,history.text
            item_page=next(x for x in history.json()["items"] if x["run_id"]==rid)
            assert item_page["stats"]==paged["result"]["stats"]["all"]
            assert item_page["meta"]==paged["result"]["meta"]
            chart_path="/api/workspace/backtest/report/chart"
            for index,trade in enumerate(paged["result"]["trades"]):
                for leg in range(len(trade["legs"]) if trade.get("basket") else 1):
                    body=dict(trade_index=index,leg_index=leg)
                    chart=alice.post(chart_path,json=dict(body,run_id=rid))
                    legacy_chart=alice.post(chart_path,json=dict(body,run_id=result["run_id"]))
                    assert chart.status_code==200 and chart.json()==legacy_chart.json(),chart.text
            with auth.workspace(token) as (c,owner):
                evidence=c.execute(text("""SELECT storage_format,octet_length(charts),attempt_id
                  FROM gb_private.completed_backtest_reports WHERE owner_id=:u AND run_id=:r"""),
                  {"u":owner,"r":rid}).one()
                assert evidence[0]=="paged_v1" and evidence[1]==0 and evidence[2] is not None,evidence
            with TestClient(app,base_url=origin,headers={"Origin":origin}) as other:
                assert other.post("/api/auth/login",json={"username":"bob","password":"ci-fixture-password-123"}).status_code==200
                assert other.post("/api/workspace/backtest/report",json=dict(run_id=rid)).status_code==404
                assert other.post(chart_path,json=dict(run_id=rid,trade_index=0,leg_index=0)).status_code==404
            assert auth.backtest_saved_strategy(token,request,paged_limits=limits)==paged
            assert (evaluate.call_count,retain.call_count,render.call_count)==(2,1,len(paged["result"]["trades"]))
        # Reuse the existing archive action below, then verify the immutable
        # paged request replay/read even though it cannot be re-evaluated.
        print("PAGED SAVED BACKTEST ROUTE PG PASS: real archive, shared evaluator, immutable paged report/chart/history and stale-token rejection",flush=True)
        archived=alice.post("/api/workspace/strategies/archive",json={
            "strategy_id":item["strategy_id"],"visibility_revision":item["visibility_revision"]})
        assert archived.is_success,archived.text
        assert alice.post("/api/workspace/backtest/saved",json=params).status_code==404
        assert auth.backtest_saved_strategy(token,request,paged_limits=limits)==paged
        assert alice.post("/api/workspace/backtest/report",json=dict(run_id=rid)).json()==paged
        premium=alice.post("/api/workspace/strategies/save",json={
            "name":"Exact premium setup fixture","instrument":"N50",
            "settings":{"general":{"chart":"prem","tf":1,"fresh":False,"win_from":"09:16","win_to":"09:18"},
                        "ind":{},"cases":[{"trigger":"cond","action":"BUY","opt":"CE","exp":"selected",
                        "expiry_date":"2026-10-15","entry":[{"l":"close","op":"above","r":"number","num":90}],
                        "strike":{"mode":"fixed","fixed":26000},"exit":[]}]}})
        assert premium.status_code==200,premium.text
        premium_id=premium.json()
        setup_body={k:premium_id[k] for k in ("strategy_id","snapshot_hash")}
        setup_body.update(start=first,end=first)
        path="/api/workspace/scans/strategy-setup"
        setup=alice.post(path,json=setup_body)
        assert setup.status_code==200,setup.text
        receipt=setup.json()
        from gb_backend.ai.scan_receipts import seal_page
        assert receipt==seal_page(receipt) and not receipt["execution_eligible"]
        assert receipt["scope"]=="saved_entry_condition_research" and receipt["option_archive"]=="upstox_option"
        case,=receipt["days"][0]["cases"]
        assert (case["state"],case["matches"])==("premium_condition_matches",3),case
        assert case["samples"][0]["conditions"][0]["left"]=="100.0"
        evidence,=case["contract_evidence"]
        assert evidence["state"]=="complete_nominal_contract_session" and evidence["observed_minutes"]==375
        assert case["full_setup_state"]=="unknown_contract_and_execution_evidence"
        with TestClient(app,base_url=origin,headers={"Origin":origin}) as bob:
            assert bob.post(path,json=setup_body).status_code==401
            assert bob.post("/api/auth/login",json={"username":"bob","password":"ci-fixture-password-123"}).status_code==200
            assert bob.post(path,json=setup_body).status_code==404
        assert alice.post(path,json={**setup_body,"snapshot_hash":"0"*64}).status_code==404
        # Exact selected keys: CE 26000 / Oct15 (present) and PE 25900 /
        # Oct22 (absent). The two other actual PG series are cross-products
        # and must not be returned, even when the broad contract cap is one.
        mixed=alice.post("/api/workspace/strategies/save",json={
            "name":"Exact multi-leg setup fixture","instrument":"N50",
            "settings":{"general":{"tf":1,"fresh":False,"win_from":"09:16","win_to":"09:18"},
                        "ind":{},"cases":[{"trigger":"cond","entry":[{"l":"close","op":"above","r":"number","num":90}],
                          "exit":[],"legs":[
                           {"action":"BUY","opt":"CE","exp":"selected","expiry_date":"2026-10-15",
                            "strike":{"mode":"fixed","fixed":26000}},
                           {"action":"SELL","opt":"PE","exp":"selected","expiry_date":"2026-10-22",
                            "strike":{"mode":"fixed","fixed":25900}}]}]}})
        assert mixed.status_code==200,mixed.text
        mixed_body={k:mixed.json()[k] for k in ("strategy_id","snapshot_hash")}
        mixed_body.update(start=first,end=first)
        from unittest.mock import patch
        with patch("gb_backend.database.builder_history.MAX_CONTRACTS",1):
            response=alice.post(path,json=mixed_body)
        assert response.status_code==200,response.text
        case,=response.json()["days"][0]["cases"]
        assert case["state"]=="spot_condition_matches" and case["matches"]==3
        assert [r["state"] for r in case["contract_evidence"]]==[
            "complete_nominal_contract_session","exact_archived_contract_unavailable"],case
        assert len(case["contract_evidence"][0]["sample_closes"])==3
        assert case["contract_evidence"][0]["sample_closes"][0]["close"]=="100.00000000"
        assert case["full_setup_state"]=="unknown_contract_and_execution_evidence"
        print("EXACT PREMIUM SETUP PASS: actual PostgreSQL retained contract, private saved revision, shared evaluator and no execution authority",flush=True)
    print("AUTOMATIC SAVED BACKTEST PASS: actual HTTPS, PostgreSQL, shared evaluator; forged and stale limits rejected",flush=True)



def exercise_typed_seven_day_partitions(pools,archive):
    """Actual disposable PG rows crossing a seven-calendar-day boundary."""
    from unittest.mock import patch
    from test_derivative_archive import wall
    from gb_backend.database import builder_history as bh
    from gb_backend.database.pg_index_minutes import SOURCE,apply_plan,report as spot_report
    first,last="2026-09-01","2026-09-09"
    a,b=map(dt.date.fromisoformat,(first,last))
    clock=dt.date(2026,12,6)
    all_days=[a+dt.timedelta(days=i) for i in range((b-a).days+1)]
    opens=[d for d in all_days if d.weekday()<5]
    assert len(opens)==7 and opens[-1]>a+dt.timedelta(days=6)
    ingest=pools["ingest"]; read=pools["reader"]
    # Synthetic test-only calendar and exact minute bars, never provider claims.
    calendar=dict(version=1,kind="calendar",source="reviewed_sqlite_sessions",
                  scope=dict(first=first,last=last),observations=[
        session_row(segment,d.isoformat(),"open" if d in opens else "closed",URL,
                    [("09:15","15:30",URL)] if d in opens else [])
        for segment in ("NSE_EQ","NSE_FNO") for d in all_days])
    apply_reference(ingest,calendar,reference_report(calendar)["sha256"])
    spot=dict(version=1,source=SOURCE,instrument="N50",first=first,last=last,rows=[
        dict(minute=wall(d.isoformat(),m),open="26000",high="26001",
             low="25999",close="26000",volume=100)
        for d in opens for m in range(555,930)])
    assert apply_plan(ingest,spot,spot_report(spot)["sha256"])["state"]=="imported"
    cursor=None
    while True:
        page,cursor=plans.read_page(archive,"upstox_option",first,last,cursor,200,
                                   today=clock,now=dt.datetime(2026,12,6,12,tzinfo=dt.timezone.utc))
        if page is None:break
        assert store.apply_plan(ingest,page,plans.report(page)["sha256"])["state"]=="imported"
        if cursor is None:break
    scope=dict(instrument="N50",first=first,last=last)
    saved=dict(strategy_id="fixture-seven-day",snapshot_hash="a"*64,instrument="N50",
        settings={"general":{"from":first,"to":last,"tf":1,"win_from":"09:15",
                  "win_to":"09:20","sqoff":"09:25","chart":"spot","min_dte":0,"max_dte":30},
                  "ind":{},"cases":[{"trigger":"time","entry_time":"09:16",
                  "action":"BUY","opt":"CE","entry":[],"exit":[],
                  "strike":{"mode":"offset","off":0},
                  "sl":{"mode":"none"},"tp":{"mode":"none"},"time_stop":1}]})
    # Actual SQL calls run through the same read-only pool/Repeatable Read.
    # Spot falls back from empty Upstox to complete legacy source. Each spot
    # partition issues minute rows and outside-session count queries. Each
    # option partition issues distinct contracts and observations queries.
    outputs=[]
    model_digests=[]
    original_query=bh.q
    original_option_rows=bh._option_rows
    original_model=bh.builder_input
    for typed,weekly,direct in ((False,False,False),(True,False,False),
                                (True,True,False),(True,True,True)):
        cursors=[]
        transport_rows=[]
        class ObservedMappings:
            def __init__(self,mappings,record):
                self.mappings=mappings
                self.record=record
            def yield_per(self,batch):
                self.record["batch"]=batch
                for row in self.mappings.yield_per(batch):
                    self.record["yielded"]+=1
                    yield row
            def all(self):
                raise AssertionError("option cursor must not use buffered all()")
        class ObservedResult:
            def __init__(self,result):
                self.result=result
                self.record=dict(batch=None,yielded=0,closed=0)
                cursors.append(self.record)
            def mappings(self):
                return ObservedMappings(self.result.mappings(),self.record)
            def close(self):
                self.record["closed"]+=1
                return self.result.close()
        def query(connection,statement,**params):
            result=original_query(connection,statement,**params)
            if "SELECT b.series_id,b.ts,b.trade_day" in statement:
                return ObservedResult(result)
            return result
        def observe_options(*args,**kwargs):
            contracts,rows=original_option_rows(*args,**kwargs)
            if direct:
                assert kwargs.get("typed_consumer") is not None and isinstance(rows,dict)
                transport_rows.append(None)
            else:
                assert isinstance(rows,list)
                transport_rows.append(len(rows))
            return contracts,rows
        def observe_model(data,engine,**kwargs):
            model=original_model(data,engine,**kwargs)
            model_digests.append(engine.replay_dataset_digest(model))
            return model
        with (patch.object(bh,"q",side_effect=query) as sql,
              patch.object(bh,"_option_rows",side_effect=observe_options) as options,
              patch.object(bh,"builder_input",side_effect=observe_model)):
            result=bh.run_saved_backtest(read,saved,scope,today=clock,capture_report=True,
                    **({"typed_source":True,"compressed_prices":True,
                        "experimental_weekly_typed":weekly,
                        "experimental_stream_typed":direct} if typed else {}))
        bounds=[(call.args[2],call.args[3]) for call in options.call_args_list]
        assert bounds==([(a,a+dt.timedelta(days=6)),(a+dt.timedelta(days=7),b)]
                         if weekly else [(a,b)]),bounds
        assert all(call.kwargs["expiry_scope"]==(a,b)
                   and call.kwargs["reviewed_days"]=={
                       day for day in opens if call.args[2]<=day<=call.args[3]}
                   for call in options.call_args_list)
        statement=[(call.args[1],call.kwargs) for call in sql.call_args_list]
        spot_sql=[(stmt,params) for stmt,params in statement if "gb_market.index_minute_bars" in stmt]
        contract_sql=[(stmt,params) for stmt,params in statement if "gb_market.derivative_series s" in stmt]
        bar_sql=[(stmt,params) for stmt,params in statement if "SELECT b.series_id,b.ts,b.trade_day" in stmt]
        assert len(spot_sql)==(8 if weekly else 4)
        assert len(contract_sql)==len(bar_sql)==(2 if weekly else 1)
        assert all(params["first"]==a and params["expiry_limit"]==b+dt.timedelta(days=45)
                   for _,params in contract_sql)
        assert all((params["lo"],params["hi"])==plans.epoch_bounds(*bound)
                   for (_,params),bound in zip(bar_sql,bounds))
        assert len(cursors)==len(bounds) and all(c["batch"]==2048 and c["closed"]==1 for c in cursors)
        assert sum(c["yielded"] for c in cursors)==len(opens)*375+1
        assert (transport_rows==[None,None] if direct else sum(transport_rows)==len(opens)*375)
        assert result["backtest_performed"] and result["dataset"]["option_rows"]==len(opens)*375
        assert result["dataset"]["excluded_outside_reviewed_session"]=={first:1}
        assert result["result"]["trades"] and result["_completed_charts"]
        outputs.append(result)
    assert outputs[0]==outputs[1]==outputs[2]==outputs[3]
    assert len(model_digests)==4 and len(set(model_digests))==1
    # Preview and full token proof through the same route implementation.
    original_run=bh.run_saved_backtest
    eager=bh.saved_backtest_availability(read,saved,today=clock)
    assert eager["state"]=="verified" and eager["max_days"]==len(opens),eager
    req=(len(opens),eager["coverage_token"])
    eager_full=bh.saved_backtest_availability(read,saved,today=clock,full_window_request=req)
    def typed_run(*args,**kwargs):
        return original_run(*args,typed_source=True,compressed_prices=True,
                            experimental_weekly_typed=True,experimental_stream_typed=True,**kwargs)
    with patch.object(bh,"run_saved_backtest",side_effect=typed_run):
        typed=bh.saved_backtest_availability(read,saved,today=clock)
        typed_full=bh.saved_backtest_availability(read,saved,today=clock,full_window_request=req)
    assert eager==typed and eager_full==typed_full and eager_full["_full_window_candidate"]
    print("TYPED SEVEN-DAY PG PARTITION PASS: exact separate timestamp SQL, global expiry, tokens, canonical receipt, saved report/charts",flush=True)
    print("TYPED DIRECT STREAM PG PASS: actual yield_per2048, cursor close, no raw transport list, excluded evidence, exact model/receipt/tokens/report/charts",flush=True)


def exercise_dhan_option_receipts(pools):
    """Durable SQL proof for exact option-master append and as-of contracts."""
    from test_derivative_archive import OptionStoreTests

    fixture=OptionStoreTests()
    fixture.setUp()
    try:
        ingest,read=pools["ingest"],pools["reader"]
        latest=fixture.plan
        series=fixture.series["series_id"]
        first=deepcopy(latest)
        first["scope"]["option_contract_evidence"]=fixture.entries[:1]
        replacement=deepcopy(latest)
        replacement["scope"]["option_contract_evidence"]=fixture.entries[1:]

        def apply(plan):
            return store.apply_plan(ingest,plan,plans.verify_plan(plan)["sha256"])

        assert apply(first)["state"]=="imported"
        reject(lambda:apply(replacement))
        with read.transaction() as c:
            n=c.execute(text("""SELECT count(*) FROM gb_market.derivative_batches
                               WHERE series_id=:id"""),{"id":series}).scalar_one()
            assert n==1,"rejected revision left a receipt"
        assert apply(latest)["state"]=="imported"
        assert apply(latest)["state"]=="already_imported"
        first_instant=fixture.entries[0]["evidence"]["source"]["observed_at"]
        old=reader.inspect(read,dict(series_id=series,first=FIRST,last=LAST,as_of=first_instant))
        new=reader.inspect(read,dict(series_id=series,first=FIRST,last=LAST,as_of=None))
        for receipt,expected in ((old,[65]),(new,[65,75])):
            option=receipt["option_contract_evidence"]
            verify_receipt(receipt)
            assert option["state"]=="provider_master_observed"
            assert [r["evidence"]["lot_size"] for r in option["items"]]==expected
            assert not option["exchange_verified"] and not option["execution_eligible"]
        print("DHAN EXACT OPTION RECEIPTS PASS: rejected replacement, idempotence and as-of lot evidence",flush=True)
    finally:
        fixture.doCleanups()
