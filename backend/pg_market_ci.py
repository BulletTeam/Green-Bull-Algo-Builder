"""Disposable real PG + production SQLite schema fixture."""
import hashlib
import json
import uuid
from datetime import date,timedelta
import sqlite3
from sqlalchemy import text
from starlette.testclient import TestClient
from pg_identity import PgIdentity
from desk_identity_api import create_app
from pg_market import read_plan,report,apply_plan,coverage,_insert_market_observations,daily_request_evidence,write_daily_request_evidence
from gb_ai_journal import snapshot
from gb_history_batch import prepare as prepare_history, execute as execute_history
from equity_ingest import SCHEMA
from normalize_data import connect as normalized, financial_rows, store as store_facts

def exercise_market(pools,root):
    path=root/"market-source.db"
    with sqlite3.connect(path) as c:
        c.executescript(SCHEMA)
        c.executemany("INSERT INTO universe VALUES(?,?,NULL,'EQ',NULL,1,'2026-01-01','{}')",[("INE000A01001","FIXTUREA"),("INE000B01002","FIXTUREB")])
        c.executemany("INSERT INTO daily_bars VALUES(?,?,'yahoo',100,110,90,105,?,104,0,0,'2026-01-06T18:00:00+05:30')",
                      [("INE000A01001","2026-01-05",1000),("INE000A01001","2026-01-06",None)])
    original=hashlib.sha256(path.read_bytes()).digest()
    pool=pools["ingest"];reader=pools["reader"]
    catalog=read_plan(path,"catalog")
    assert apply_plan(pool,catalog,report(catalog)["sha256"])["state"]=="imported"
    daily=read_plan(path,"daily",["INE000A01001","INE000B01002"],"2026-01-01","2026-01-06")
    r=report(daily)
    assert r["observations"]==2 and r["instruments_with_history"]==1
    assert daily["observations"][0]["source_fields"]==dict(adjusted_close="104.00000000",dividends="0.00000000",stock_splits="0.00000000")
    try:apply_plan(pool,daily,"wrong");raise AssertionError("Wrong plan accepted")
    except ValueError:pass
    assert apply_plan(pool,daily,r["sha256"])["state"]=="imported"
    assert apply_plan(pool,daily,r["sha256"])["state"]=="already_imported"
    assert hashlib.sha256(path.read_bytes()).digest()==original
    status=coverage(reader)
    assert status["registered_instruments"]==3 and status["history_instruments"]==1 and status["observations"]==2,status
    assert status["last_day"]=="2026-01-06" and status["instruments_on_last_day"]==1 and status["live"] is False
    with sqlite3.connect(path) as c:c.execute("UPDATE daily_bars SET close=106 WHERE day='2026-01-06'")
    conflict=read_plan(path,"daily",["INE000A01001"],"2026-01-01","2026-01-06")
    try:apply_plan(pool,conflict,report(conflict)["sha256"]);raise AssertionError("Conflicting observation overwritten")
    except ValueError:pass
    assert coverage(reader)["observations"]==2 and len(coverage(reader)["batches"])==2
    with reader.transaction() as c:
        assert c.execute(text("SELECT volume FROM gb_market.daily_observations WHERE trade_day='2026-01-06'")).scalar_one() is None
        assert c.execute(text("SELECT count(*) FROM gb_market.daily_source_fields")).scalar_one()==2
    # Exercise new exact evidence in a rollback-only disposable savepoint, so
    # subsequent independent schema/reference fixtures keep their baseline.
    with sqlite3.connect(path) as c:
        c.execute("INSERT INTO daily_price_basis VALUES(?,'2026-01-05','yahoo','2026-01-06T18:00:00+05:30','auto_adjust_false')",('INE000A01001',))
        window=dict(period="max",interval="1d",auto_adjust=False)
        c.execute("INSERT INTO daily_fetch_requests VALUES(?,'2026-01-05','yahoo','2026-01-06T18:00:00+05:30',?)",('INE000A01001',json.dumps(window)))
    plan=read_plan(path,'daily',['INE000A01001'],'2026-01-05','2026-01-05')
    source=report(plan)['sha256'];row=plan['observations'][0]
    with pool.transaction() as c:
        nested=c.begin_nested()
        try:
            for _ in range(2):
                _insert_market_observations(c,plan);write_daily_request_evidence(c,plan,source)
            assert c.execute(text("SELECT count(*) FROM gb_market.daily_price_basis")).scalar_one()==1
            evidence=daily_request_evidence(c,[uuid.UUID(row['instrument_id'])],'2026-01-05','2026-01-05')
            assert evidence[(row['instrument_id'],row['trade_day'],row['observed_at'])]==dict(request_window=window,source_digest=source)
            assert c.execute(text("SELECT count(*) FROM gb_market.sync_run_receipts WHERE source_digest=:d"),dict(d=source)).scalar_one()==1
            assert c.execute(text("SELECT d.close,f.adjusted_close FROM gb_market.daily_observations d JOIN gb_market.daily_source_fields f USING(instrument_id,trade_day,provider,observed_at) WHERE d.trade_day='2026-01-05'")).one()==(105,104)
            from gb_backend.database.market_inspector import _read_equities
            items=_read_equities(c,dict(first='2026-01-05',last='2026-01-05',isins=['INE000A01001']),{})
            observed=items[0]['days'][0]['observation']
            assert observed['price_basis']=='auto_adjust_false' and observed['acquisition_request']['request_window']==window
            assert observed['close']!=observed['adjusted_close']
            from central_archive_sync import config,initial_state,cycle,restore_checkpoint
            from contextlib import contextmanager
            from datetime import datetime,timezone
            from pathlib import Path
            class TransactionFixture:
                service='ingest'
                @contextmanager
                def transaction(self):yield c
            fixture=TransactionFixture();settings=config(dict(version=1,first='2026-01-01',datasets=['catalog'],reserve_bytes=10**9,steps_per_cycle=1),date(2026,12,6))
            checkpoint=root/'a02-pg-checkpoint.json';state=initial_state(settings)
            result=cycle(root,fixture,settings,state,checkpoint,clock=lambda:datetime(2026,12,6,tzinfo=timezone.utc),free=lambda:10**12,paused=lambda:False,plan_fn=lambda *a:({}, {},None),apply_fn=lambda *a:dict(state='already_imported',observations=1,sha256=source))
            assert result[0]['state']=='already_imported';checkpoint.unlink();assert restore_checkpoint(fixture,settings)==state
            # Guard before the write stops the real receipt/cursor path.
            blocked=initial_state(settings);free=iter([10**12,0])
            result=cycle(root,fixture,settings,blocked,checkpoint,clock=lambda:datetime(2026,12,6,0,1,tzinfo=timezone.utc),free=lambda:next(free),paused=lambda:False,plan_fn=lambda *a:({}, {},None),apply_fn=lambda *a:(_ for _ in ()).throw(AssertionError('guard bypass')))
            assert result[0]['state']=='low_storage' and restore_checkpoint(fixture,settings)==blocked
            checkpoint.unlink()
        finally:nested.rollback()
    assert coverage(reader)['explicit_price_basis_observations']==0
    print('A02 DAILY EVIDENCE PASS: basis, request, idempotency, PostgreSQL resume, storage stop, inspector',flush=True)
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=reader)
    origin="https://desk.example"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        command="/api/workspace/gb-ai/command"
        assert c.post(command,json={"command":"Hey GB","context":None}).status_code==401
        research="/api/workspace/instrument/research"
        assert c.post(research,json={"symbol":"FIXTUREA","exchange":"NSE"}).status_code==401
        assert c.get("/api/admin/data-center").status_code==401
        for name,code in (("alice",403),("owner",200)):
            assert c.post("/api/auth/login",json={"username":name,"password":"ci-fixture-password-123"}).status_code==200
            assert c.get("/api/admin/data-center").status_code==code
            response=c.post(research,json={"symbol":"FIXTUREA","exchange":"NSE"})
            assert response.status_code==200,response.text
            data=response.json()
            assert data["status"]=="stored_history" and len(data["bars"])==2
            assert data["instrument"]["isin"]=="INE000A01001"
            assert data["bars"][1]["volume"] is None and data["metrics"]["bar_count"]==2
            assert data["bars"][0]["adjusted_close"]=="104.00000000" and data["bars"][0]["close"]=="105.00000000"
            assert data["price_basis"]=="unknown" and not data["adjusted_prices_reconstructed"]
            assert data["explicit_price_basis_observations"]==0
            assert data["live"] is False and data["ai_status"]=="not_connected"
            assert data["metrics"]["sample_max_drawdown_pct"]=="0.0000"
            assert data["metrics"]["atr14"] is None and data["metrics"]["return_volatility20_pct"] is None
            assert data["chart_sma"]==[dict(day=b["day"],sma20=None,sma50=None) for b in data["bars"]]
            if name=="alice":
                # Actual authenticated endpoint, immutable optional numerical
                # restart cache and fresh process-local scheduler. No fixture
                # modifies retained source or preexisting production data.
                from pathlib import Path
                from tempfile import TemporaryDirectory
                from unittest.mock import patch
                from gb_backend.ai.prepared_math import PreparedMath
                from gb_backend.ai.prepared_public_store import PublicPreparedStore
                with TemporaryDirectory(dir=root) as cache_root:
                    store=PublicPreparedStore(Path(cache_root)/"public-math")
                    cold=PreparedMath();cold.set_public_store(store)
                    with patch("gb_backend.ai.prepared_math.PUBLIC_MATH",cold):
                        assert c.post(research,json={"symbol":"FIXTUREA","exchange":"NSE"}).json()==data
                        assert cold.stats()["durable_writes"]==2
                    fresh=PreparedMath();fresh.set_public_store(PublicPreparedStore(store.directory))
                    with patch("gb_backend.ai.prepared_math.PUBLIC_MATH",fresh):
                        assert c.post(research,json={"symbol":"FIXTUREA","exchange":"NSE"}).json()==data
                        assert fresh.stats()["durable_hits"]==2
                        before=fresh.stats()
                        with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as guest:
                            assert guest.post(research,json={"symbol":"FIXTUREA","exchange":"NSE"}).status_code==401
                        assert fresh.stats()==before
                print("PUBLIC PREPARED CACHE PG PASS: exact authenticated endpoint parity, restart numerical hits, anonymous denied before cache",flush=True)
            draw_read="/api/workspace/charts/drawings/read"
            draw_save="/api/workspace/charts/drawings/save"
            scope={"instrument_id":data["instrument"]["id"]}
            layout=c.post(draw_read,json=scope).json()
            assert layout["revision"]==0 and layout["drawings"]==[]
            drawing={"kind":"trendline","anchors":[{"time_ms":1767225600000,"price":100.5},{"time_ms":1767312000000,"price":105}]}
            if name=="alice":
                body={**scope,"revision":0,"drawings":[drawing]}
                saved=c.post(draw_save,json=body)
                assert saved.status_code==200,saved.text
                assert saved.json()["revision"]==1 and saved.json()["drawings"]==[drawing]
                assert c.post(draw_save,json=body).status_code==400
                assert c.post(draw_read,json=scope).json()==saved.json()
                assert c.post(draw_save,json={**body,"revision":1,"drawings":[{"kind":"trendline","anchors":[drawing["anchors"][0]]*2}]}).status_code==400
                assert c.post(draw_read,json={**scope,"owner_id":"other"}).status_code==400
            else:
                assert c.post(draw_save,json={**scope,"revision":1,"drawings":[]}).status_code==400
            gb=c.post(command,json={"command":"Hey GB risk","context":{"symbol":"FIXTUREA","exchange":"NSE"}})
            assert gb.status_code==200,gb.text
            assert gb.json()["brand"]=="GB AI" and gb.json()["as_of"]=="2026-01-06"
            assert gb.json()["model_connected"] is False and gb.json()["execution_eligible"] is False
            assert gb.json()["evidence"][0]["value"] is None
            bt=c.post(command,json={"command":"Hey GB backtest","context":{"symbol":"FIXTUREA","exchange":"NSE"}})
            assert bt.status_code==200,bt.text
            query={"command":"Hey GB research NSE:FIXTUREA","context":None}
            def historical(day):
                return c.post(command,json={**query,"through_day":day})
            # Both trade dates were first observed on Jan 6 at 18:00 IST.
            before=historical("2026-01-05").json()
            assert before["as_of"] is None and before["through_day"]=="2026-01-05",before
            on_day=historical("2026-01-06").json()
            assert on_day["as_of"]=="2026-01-06" and on_day["through_day"]=="2026-01-06",on_day
            for invalid in ("2099-01-01","2026-02-31",None):
                assert historical(invalid).status_code==400
            assert bt.json()["research_version"]=="v5_foundation"
            assert bt.json()["validation"]["status"]=="insufficient_history"
            assert bt.json()["validation"]["metrics"] is None and bt.json()["rule_analysis"] is None
            assert bt.json()["validation"]["execution_eligible"] is False
            assert bt.json()["validation"]["cost_sensitivity"]==[]
            lens=c.post(command,json={"command":"Hey GB structure NSE:FIXTUREA","context":None})
            assert lens.status_code==200,lens.text
            v=lens.json()["structure_analysis"]
            assert v["observations"]==2 and v["execution_eligible"] is False
            assert all(x is None for x in v["metrics"].values())
            assert len(bt.json()["quant_features"])==6
            assert all(v is None for v in bt.json()["quant_features"].values())
            wf=c.post(command,json={"command":"Hey GB walkforward NSE:FIXTUREA","context":None})
            assert wf.status_code==200,wf.text
            assert wf.json()["walkforward"]["status"]=="insufficient_history"
            assert wf.json()["walkforward"]["history_count"]==2
            assert wf.json()["walkforward"]["metrics"] is None
            assert wf.json()["walkforward"]["execution_eligible"] is False
            regime=c.post(command,json={"command":"Hey GB regime NSE:FIXTUREA","context":None})
            assert regime.status_code==200,regime.text
            audit=regime.json()["regime_analysis"]
            assert audit["regime"] is None and audit["quality"]["observations"]==2
            assert audit["quality"]["missing_volume"]==1 and audit["quality"]["review_required"] is True
            assert audit["execution_eligible"] is False
            assert c.post(command,json={"command":"Hey GB buy NSE:FIXTUREA","context":None}).json()["task"]=="unsupported"
            assert c.post(command,json={"command":"Hey GB","context":{"owner_id":"fake"}}).status_code==400
            assert c.post(research,json={"symbol":"FIXTUREB","exchange":"NSE"}).json()["status"]=="no_history"
            assert c.post(research,json={"symbol":"MISSING","exchange":"NSE"}).json()["status"]=="catalog_unavailable"
            assert c.post(research,json={"symbol":"FIXTUREA","exchange":"NSE","owner_id":"fake"}).status_code==400
            assert c.post("/api/auth/logout",json={}).status_code==200
        # Verify valuation through the existing authenticated holdings API.
        assert c.post("/api/auth/login",json={"username":"owner","password":"ci-fixture-password-123"}).status_code==200
        save="/api/workspace/holdings/save";get="/api/workspace/holdings"
        holding=c.post(save,json={"symbol":"FIXTUREA","exchange":"NSE","quantity":"2","average_price":"100"})
        assert holding.status_code==200,holding.text
        v=c.get(get).json()["valuation"]
        from decimal import Decimal
        assert v["state"]=="same_day_stored_close" and v["as_of"]=="2026-01-06"
        assert Decimal(v["invested_cost"])==200 and Decimal(v["market_value"])==210
        assert Decimal(v["unrealized_difference"])==10 and not v["live"] and not v["broker_verified"]
        missing=c.post(save,json={"symbol":"FIXTUREB","exchange":"NSE","quantity":"1","average_price":"80"})
        assert missing.status_code==200,missing.text
        v=c.get(get).json()["valuation"]
        assert v["covered"]==1 and v["total"]==2 and v["market_value"] is None and v["unrealized_difference"] is None
        assert {x["state"] for x in v["items"]}=={"stored_close","no_history"}
        imported=c.post("/api/workspace/labs/portfolio/import",json={"holding_ids":[holding.json()["id"],missing.json()["id"]]})
        assert imported.status_code==200,imported.text
        assert imported.json()["members"]==[dict(exchange="NSE",symbol="FIXTUREA",weight="71.43"),dict(exchange="NSE",symbol="FIXTUREB",weight="28.57")]
        assert imported.json()["source"]=="manual_unverified" and imported.json()["execution_eligible"] is False
        assert imported.json()["book"]==dict(cash="0",positions=[
            dict(instrument="NSE:FIXTUREA",quantity="2",entry_price="100",sector=None),
            dict(instrument="NSE:FIXTUREB",quantity="1",entry_price="80",sector=None)],scenarios=[])
        assert c.get(get).json()["valuation"]==v
        assert c.post("/api/workspace/labs/portfolio/import",json={"holding_ids":[holding.json()["id"]]*2}).status_code==400
        for response in (holding,missing):
            assert c.post("/api/workspace/holdings/delete",json={"id":response.json()["id"],"revision":response.json()["revision"]}).status_code==200
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.get(get).status_code==401
        assert c.post("/api/admin/data-center",json={}).status_code==405
        # Separate fixture on FIXTUREB after the original no-history assertions.
        with sqlite3.connect(path) as db:
            db.executemany("INSERT INTO daily_bars VALUES(?,?,'yahoo',?,?,?,?,1000,NULL,NULL,NULL,'2025-10-01T18:00:00+05:30')",
                           [("INE000B01002",(date(2025,1,1)+timedelta(days=i)).isoformat(),100+i,100+i,100+i,100+i) for i in range(266)])
        manifest,plans=prepare_history(path,["INE000B01002"],"2024-02-01","2025-09-30",
            date(2026,1,1),read=read_plan,report=report)
        assert manifest["observations"]==266 and len(plans)==2
        assert all(w["observations"]>0 for w in manifest["windows"])
        before=coverage(reader)["observations"]
        try:
            execute_history(manifest,plans,"wrong",report=report,apply=lambda p,h:apply_plan(pool,p,h))
            raise AssertionError("Unapproved manifest accepted")
        except ValueError:pass
        assert coverage(reader)["observations"]==before
        imported=execute_history(manifest,plans,manifest["sha256"],report=report,apply=lambda p,h:apply_plan(pool,p,h))
        assert imported["state"]=="complete" and all(w["state"]=="imported" for w in imported["windows"])
        retry=execute_history(manifest,plans,manifest["sha256"],report=report,apply=lambda p,h:apply_plan(pool,p,h))
        assert retry["state"]=="complete" and all(w["state"]=="already_imported" for w in retry["windows"])
        assert coverage(reader)["observations"]==before+266
        assert c.post("/api/auth/login",json={"username":"alice","password":"ci-fixture-password-123"}).status_code==200
        full=c.post(command,json={"command":"Hey GB walkforward NSE:FIXTUREB","context":None})
        assert full.status_code==200,full.text
        v=full.json()["walkforward"]
        assert v["history_count"]==266 and v["status"]=="walkforward_replay" and len(v["folds"])==5
        assert v["metrics"]["fold_counts"]=={"ahead":0,"tied":5,"behind":0}
        assert v["metrics"]["tested_periods"]==30 and v["metrics"]["excess_return_pp"]=="0.0000"
        assert v["bootstrap"]["status"]=="historical_resampling" and v["bootstrap"]["sample_periods"]==30
        assert v["bootstrap"]["metrics"]["excess_p95_pp"]=="0.0000"
        regime=c.post(command,json={"command":"Hey GB regime NSE:FIXTUREB","context":None})
        assert regime.status_code==200,regime.text
        audit=regime.json()["regime_analysis"]
        assert audit["regime"]=="BULL_CALM" and audit["scope"]=="instrument_only"
        assert audit["quality"]["observations"]==252 and audit["metrics"]["ma_window"]==200
        assert audit["quality"]["session_coverage_verified"] is False
        lens=c.post(command,json={"command":"Hey GB structure NSE:FIXTUREB","context":None})
        assert lens.status_code==200,lens.text
        v=lens.json()["structure_analysis"]
        assert v["observations"]==120 and v["metrics"]["volume_ratio5_50"]=="1.0000"
        assert v["metrics"]["amihud60_scaled"] is not None and v["metrics"]["ou_beta60"] is not None
        assert v["execution_eligible"] is False and v["live"] is False
        chart_sample=c.post(research,json={"symbol":"FIXTUREB","exchange":"NSE"}).json()
        assert len(chart_sample["bars"])==len(chart_sample["chart_sma"])==120
        assert chart_sample["chart_sma"][-1]["sma20"]==chart_sample["metrics"]["sma20"]
        assert chart_sample["chart_sma"][-1]["sma50"]==chart_sample["metrics"]["sma50"]
        lab="/api/workspace/research"
        selection=dict(symbol="FIXTUREB",exchange="NSE",timeframe="daily",window=120)
        source=root/"normalized.db"
        with normalized(source) as archive:
            raw=json.dumps({"trailingPE":12.5,"debtToEquity":0})
            version=hashlib.sha256(raw.encode()).hexdigest()
            assert store_facts(archive,"yahoo","info",version,financial_rows(
                "INE000B01002","info","2025-10-01T18:00:00+05:30",raw,version))
        args=(source,"financial",["INE000B01002"],"2025-10-01","2025-10-01")
        facts=read_plan(*args)
        receipt=report(facts)
        assert apply_plan(pool,facts,receipt["sha256"])["state"]=="imported"
        assert apply_plan(pool,facts,receipt["sha256"])["state"]=="already_imported"
        with normalized(source) as archive:
            archive.execute("UPDATE facts SET value=13 WHERE metric='pe'")
        conflict=read_plan(*args)
        try:apply_plan(pool,conflict,report(conflict)["sha256"])
        except ValueError:pass
        else:raise AssertionError("Conflicting financial revision accepted")
        lab_data=c.post(lab,json=selection).json()
        assert lab_data["fusion"]["available"]==5 and lab_data["technical"]["breakout"]=="above prior range"
        assert {f["metric"]:f["value"] for f in lab_data["financial"]}=={"pe":"12.5","debt_equity_percent":"0.0"}
        assert all(f["version"]==version and f["published_day"] is None for f in lab_data["financial"])
        assert lab_data["quality"]["observations"]==120 and not lab_data["live"] and not lab_data["execution_eligible"]
        from gb_backend.ai.research_evidence import canonical as evidence_canonical
        genesis=lab_data["trend_genesis"]
        assert genesis["history_count"]==266 and len(genesis["channels"])==30
        raw=genesis["source_history"]
        restored=[{k:v for j,(k,v) in enumerate(zip(raw["columns"],values))
                    if j not in raw["absent_columns"].get(str(i),[])} for i,values in enumerate(raw["rows"])]
        assert evidence_canonical(restored)[1]==genesis["source_history_sha256"]
        assert restored[-120:]==lab_data["bars"]
        assert lab_data["fundamental_evidence"]["status"]=="historical_facts"
        assert any(x["metric"]=="pe" and Decimal(x["value"])==Decimal("12.5")
                   for x in lab_data["fundamental_evidence"]["valuations"])
        assert sum(x["observations"] for x in lab_data["volume"]["direction_groups"])==120
        assert sum(x["count"] for x in lab_data["time"]["seasonality"])==120
        assert lab_data["volatility"]["risk"]["atr14"] is not None
        assert lab_data["volatility"]["implied_volatility"] is None
        assert len(lab_data["fusion"]["engine_states"])==5
        assert len(evidence_canonical(lab_data)[0].encode())<524288
        engines=c.post('/api/workspace/labs/engines',json=dict(kind='stock',members=[dict(exchange='NSE',symbol='FIXTUREB',weight='1')],scope=dict(timeframe='daily',window=120)))
        assert engines.status_code==200,engines.text
        er=engines.json();assert er['items'][0]['source_evidence_sha256']==lab_data['evidence_sha256']
        assert er['items'][0]['financial']['groups']['info'] and not er['execution_eligible']
        projected=er["items"][0]
        assert projected["trend"]["genesis"]["source_history_sha256"]==genesis["source_history_sha256"]
        assert projected["trend"]["genesis"]["source_history_in_canonical_report"]
        assert "source_history" not in projected["trend"]["genesis"]
        assert projected["financial"]["analysis"]==lab_data["fundamental_evidence"]
        assert projected["cycle"]==lab_data["time"] and projected["regime"]==lab_data["volatility"]
        assert projected["fusion"]==lab_data["fusion"]
        print("DEEP RESEARCH ENGINES PASS: extended canonical history, thirty channels, financial periods, participation, cycle, regime, fusion and evidence digest",flush=True)
        # Same canonical reader, no login/token or user-private records needed
        # for the server's public stored-market sweep.
        monitor=auth.make_research_monitor(batch=8)
        auth.research_monitor=monitor
        target=lab_data["instrument"]["id"]
        try:
            for _ in range(20):
                monitor.cycle()
                if monitor.snapshot([target])["completed_sweeps"]:break
            first=monitor.snapshot([target])
            assert first["completed_sweeps"]==1 and len(first["items"])==1,first
            item=first["items"][0]
            assert item["state"]=="checked" and item["result"]["report_sha256"]==lab_data["evidence_sha256"],item
            assert item["result"]["history_count"]==266
            assert item["result"]["engine_states"]==lab_data["fusion"]["engine_states"]
            monitored=c.post('/api/workspace/labs/engines',json=dict(kind='stock',
                members=[dict(exchange='NSE',symbol='FIXTUREB',weight='1')],scope=dict(timeframe='daily',window=120)))
            assert monitored.status_code==200,monitored.text
            receipt=monitored.json()
            assert receipt["monitor"]["items"]==first["items"]
            assert receipt["items"][0]["source_evidence_sha256"]==lab_data["evidence_sha256"]
            assert not receipt["monitor"]["execution_eligible"] and not receipt["monitor"]["live"]
            for _ in range(20):
                monitor.cycle()
                if monitor.snapshot([target])["completed_sweeps"]==2:break
            repeat=monitor.snapshot([target])
            assert repeat["completed_sweeps"]==2 and repeat["counters"]["unchanged"]>=1,repeat
            assert repeat["items"][0]["source_sha256"]==item["source_sha256"]
            print("CONTINUOUS RESEARCH PASS: canonical five-engine receipt, keyset sweep, unchanged evidence and authorized monitor projection",flush=True)
        finally:
            monitor.close()
            del auth.research_monitor

        assert c.post('/api/workspace/labs/engines',json=dict(kind='options',members=[],scope=dict(timeframe='daily',window=120))).status_code==400
        eq=c.post('/api/workspace/labs/equation',json=dict(kind='portfolio',members=[dict(exchange='NSE',symbol='FIXTUREB',weight='1')],assumptions=dict(mode='linear',coefficients={'NSE:FIXTUREB':'2'},offset='1',solve_for=None,target=None)))
        assert eq.status_code==200,eq.text
        eq=eq.json();assert eq['common_days']==120 and eq['execution_eligible'] is False
        assert Decimal(eq['rows'][-1]['value'])==2*Decimal(chart_sample['bars'][-1]['close'])+1
        financial=c.post('/api/workspace/labs/financial-history',json=dict(member=dict(exchange='NSE',symbol='FIXTUREB',weight='1')))
        assert financial.status_code==200,financial.text
        financial=financial.json()['report'];assert Decimal(financial['valuations'][0]['value'])==Decimal('12.5') and financial['bands'][0]['median'] is None
        assert all(e['kind']=='acquisition' for e in financial['events'])
        cost=c.post('/api/workspace/labs/cost',json=dict(assumptions=dict(side='BUY',quantity=2,reference_price='10',fill_price='11',brokerage='1',charges_pct='0',extra_cost='0')))
        assert cost.status_code==200,cost.text
        assert Decimal(cost.json()['total_cost'])==3 and cost.json()['actual_fill'] is None
        from gb_backend.ai.research_evidence import canonical
        digest=lab_data["evidence_sha256"]
        payload={k:v for k,v in lab_data.items() if k!="evidence_sha256"}
        assert canonical(payload)[1]==digest
        assert lab_data["advanced_evidence"]["distribution"]["samples"]==119
        save=lab+"/save";read=lab+"/read";library=lab+"/library";compare=lab+"/compare"
        body={"selection":selection,"evidence_sha256":digest}
        assert c.post(save,json={**body,"report":{}}).status_code==400
        assert c.post(save,json={**body,"report":payload}).status_code==413
        assert c.post(save,json={**body,"evidence_sha256":"0"*64}).status_code==400
        saved=c.post(save,json=body)
        assert saved.status_code==200,saved.text
        saved=saved.json()
        assert c.post(save,json=body).json()==saved
        assert len(c.get(library).json()["items"])==1
        stored=c.post(read,json={"report_id":saved["report_id"]}).json()
        assert stored["report"]==payload and stored["canonical_json"]==canonical(payload)[0]
        shares=lab+"/shares"
        share_body={"report_id":saved["report_id"],"recipient":"bob"}
        assert c.post(shares+"/create",json={**share_body,"recipient":"alice"}).status_code==404
        grant=c.post(shares+"/create",json=share_body)
        assert grant.status_code==200,grant.text
        grant=grant.json()
        assert c.post(shares+"/create",json=share_body).json()==grant
        assert c.get(shares).json()["items"][0]["direction"]=="outgoing"
        assert c.post(shares+"/read",json={"share_id":grant["share_id"]}).status_code==404
        comparison=c.post(compare,json={"left":{"symbol":"FIXTUREA","exchange":"NSE"},"right":{"symbol":"FIXTUREB","exchange":"NSE"}})
        assert comparison.status_code==200,comparison.text
        assert not comparison.json()["execution_eligible"]
        assert c.post(compare,json={"left":{"symbol":"FIXTUREB","exchange":"NSE"},"right":{"symbol":"FIXTUREB","exchange":"NSE"}}).status_code==400
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.get(library).status_code==401
        assert c.post("/api/auth/login",json={"username":"bob","password":"ci-fixture-password-123"}).status_code==200
        assert c.get(library).json()["items"]==[]
        assert c.post(read,json={"report_id":saved["report_id"]}).status_code==404
        assert c.get(shares).json()["items"][0]["direction"]=="incoming"
        received=c.post(shares+"/read",json={"share_id":grant["share_id"]})
        assert received.status_code==200,received.text
        assert received.json()["report"]==payload and received.json()["evidence_sha256"]==digest
        assert received.json()["execution_eligible"] is False
        assert c.post(shares+"/revoke",json={"share_id":grant["share_id"]}).status_code==404
        assert c.post(shares+"/create",json={**share_body,"recipient":"owner"}).status_code==404
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json={"username":"owner","password":"ci-fixture-password-123"}).status_code==200
        assert c.get(shares).json()["items"]==[]
        assert c.post(shares+"/read",json={"share_id":grant["share_id"]}).status_code==404
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json={"username":"alice","password":"ci-fixture-password-123"}).status_code==200
        assert c.post(shares+"/revoke",json={"share_id":grant["share_id"]}).status_code==200
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json={"username":"bob","password":"ci-fixture-password-123"}).status_code==200
        assert c.get(shares).json()["items"]==[]
        assert c.post(shares+"/read",json={"share_id":grant["share_id"]}).status_code==404
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json={"username":"alice","password":"ci-fixture-password-123"}).status_code==200
        from uuid import uuid4
        dock="/api/workspace/labs"
        assert c.get(dock+"/layout").json()=={"revision":0,"layout":None}
        assert any(x["symbol"]=="FIXTUREB" for x in c.post(dock+"/catalog",json={"exchange":"NSE","prefix":"FIXTURE"}).json()["items"])
        members=[{"exchange":"NSE","symbol":"FIXTUREB","weight":"1"}]
        lab_id=str(uuid4())
        state={"active":lab_id,"labs":[{"id":lab_id,"name":"Portfolio","kind":"portfolio","members":members,"strategy":None,
            "panels":[{"id":str(uuid4()),"tool":"notes","wide":False,"note":"private lab note"}]}]}
        result=c.post(dock+"/data",json={"kind":"portfolio","members":members,"strategy":None})
        assert result.status_code==200,result.text
        assert result.json()["portfolio"]["common_days"]==120 and not result.json()["execution_eligible"]
        assert result.json()["portfolio"]["allocation"][0]["weight_pct"]=="100.0000"
        assert float(result.json()["extras"]["concentration"]["hhi"])==1
        benchmark=dict(exchange="NSE",symbol="FIXTUREB")
        bench_body={"kind":"portfolio","members":members,"strategy":None,"benchmark":benchmark}
        benchmark_result=c.post(dock+"/data",json=bench_body)
        assert benchmark_result.status_code==200,benchmark_result.text
        comparison=benchmark_result.json()["comparison"]
        assert comparison["reference"]==benchmark and comparison["common_days"]==120
        assert comparison["excess_return_pp"]=="0.0000" and comparison["tracking_error_per_interval_pct"]=="0.0000"
        assert c.post(dock+"/data",json={**bench_body,"kind":"stock"}).status_code==400
        missing=c.post(dock+"/data",json={**bench_body,"benchmark":dict(exchange="NSE",symbol="NOTFOUND")})
        assert missing.status_code==200 and missing.json()["comparison"]["return_pct"] is None
        state["labs"][0]["benchmark"]=benchmark
        position=dict(instrument="NSE:FIXTUREB",quantity="2",entry_price="100",sector="Finance")
        book=dict(cash="100",positions=[position],scenarios=[
            dict(name="Stress",shocks={"NSE:FIXTUREB":"-10"},cost="5")])
        book_body=dict(bench_body,book=book)
        book_response=c.post(dock+"/data",json=book_body)
        assert book_response.status_code==200,book_response.text
        book_report=book_response.json()["position_book"]
        from gb_backend.ai.scan_receipts import seal_page
        assert book_report==seal_page(book_report) and not book_report["execution_eligible"]
        assert book_report["valuation"]["total_value"]=="830.0000"
        assert book_report["valuation"]["unrealized_pnl"]=="530.0000"
        assert book_report["scenarios"]["custom"][0]["net_change"]=="-78.0000"
        assert book_report["common_days"]==120
        assert book_report["concentration"]["sectors"][0]["classification"]=="user_assumption"
        assert not book_report["classification_verified"]
        assert c.post(dock+"/data",json=dict(book_body,kind="stock")).status_code==400
        invalid_book=dict(book,positions=[dict(position,instrument="NSE:OTHER")])
        assert c.post(dock+"/data",json=dict(book_body,book=invalid_book)).status_code==400
        no_position=c.post(dock+"/data",json=dict(book_body,book=dict(book,positions=[],scenarios=[])))
        assert no_position.status_code==200 and no_position.json()["position_book"]["valuation"] is None
        state["labs"][0]["book"]=book
        sheet_body={"kind":"portfolio","members":members,"cells":{"A1":"FIXTUREB","B1":"=GB.PRICE(A1)","B2":"=B1*2","C1":"=D1","D1":"=C1"}}
        sheet=c.post(dock+"/sheet",json=sheet_body)
        assert sheet.status_code==200,sheet.text
        assert float(sheet.json()["cells"]["B1"]["value"])==365
        assert float(sheet.json()["cells"]["B2"]["value"])==730
        assert sheet.json()["cells"]["C1"]["error"]=="CYCLE" and not sheet.json()["execution_eligible"]
        assert sheet.json()["evidence"]["B1"][0]["symbol"]=="FIXTUREB"
        assert c.post(dock+"/sheet",json={**sheet_body,"members":[]}).json()["cells"]["B1"]["error"]=="UNAVAILABLE"
        leg=dict(expiry="2026-12-31",option_type="CE",strike="26000",quantity=65,side="BUY",entry="100",iv_pct="20",exchange_token="2")
        draft=dict(underlying="NIFTY",spot="26000",valuation_day="2026-12-01",rate_pct="7",legs=[leg,{**leg,"side":"SELL"}])
        modeled=c.post(dock+"/options/model",json={"draft":draft})
        assert modeled.status_code==200,modeled.text
        model=modeled.json()
        assert model["model_only"] and not model["execution_eligible"] and not model["quotes_available"]
        assert model["model_pnl"]==0 and model["net_entry_cash"]==0
        assert set(model["greeks"])=={"delta","gamma","vega","theta","rho"}
        assert all(v==0 for v in model["greeks"].values())
        assert model["signed_model_value"]==0 and model["exposure"][0]["ce_units"]==0
        assert model["comparisons"][0]["state"]=="unavailable"
        assert model["surface"]["points"][0]["observed_iv_pct"] is None
        assert model["strike_comparison"]["rows"][0]["moneyness"]=="ATM"
        depth_request=dict(account_id=str(uuid4()),underlying="NIFTY",expiry=leg["expiry"],option_type="CE",strike="26000",exchange_token="2",side="BUY",quantity=65)
        assert c.post(dock+"/options/depth",json=depth_request).status_code==404
        assert c.post(dock+"/options/depth",json=dict(depth_request,quantity=True)).status_code==400
        assert all(x["model_pnl"]==0 and x["expiry_pnl"]==0 for x in model["curve"])
        assert all(x["pnl"]==0 for x in model["iv_scenarios"])
        mixed=c.post(dock+"/options/model",json={"draft":{**draft,"legs":[leg,{**leg,"expiry":"2027-01-07","side":"SELL"}]}}).json()
        assert not mixed["same_expiry"] and all(x["expiry_pnl"] is None for x in mixed["curve"])
        assert c.post(dock+"/options/model",json={"draft":{**draft,"spot":"NaN"}}).status_code==400
        from gb_backend.ai.option_risk_terms import default_terms
        from gb_backend.ai.lab_analytics import validate_draft
        risk_terms=default_terms(validate_draft(draft))
        risk_terms["legs"][0].update(role="primary",lot_size=65,entry_cost="20",exit_cost="10")
        risk_terms["legs"][1].update(role="hedge",lot_size=65,entry_cost="5",exit_cost="5")
        risk_terms["branches"]=[dict(name="IV skew",spot_shift_pct="0",elapsed_days=0,rate_shift_pp="0",iv_shifts_pp=["5","-5"]),
                               dict(name="Expired",spot_shift_pct="0",elapsed_days=31,rate_shift_pp="0",iv_shifts_pp=["0","0"])]
        risk_route=dock+"/options/risk"
        risk_body=dict(draft=draft,terms=risk_terms)
        risk_response=c.post(risk_route,json=risk_body)
        assert risk_response.status_code==200,risk_response.text
        risk=risk_response.json()
        assert risk==seal_page(risk) and risk["model_only"] and not risk["execution_eligible"]
        assert risk["baseline"]["gross_pnl"]=="0.000000"
        assert risk["baseline"]["net_pnl"]=="-40.000000"
        assert risk["expiry"]["basket"]["maximum_loss"]=="40.000000"
        assert risk["expiry"]["basket"]["maximum_profit"]=="0.000000"
        assert risk["branches"][0]["state"]=="modeled" and risk["branches"][1]["reason"]=="past_first_nominal_expiry"
        assert risk["grid"]["known_cells"]==45
        assert c.post(risk_route,json=dict(risk_body,account_id="not_allowed")).status_code==400
        assert c.post(risk_route,json=dict(risk_body,draft=dict(draft,legs=[dict(leg,quantity=130),draft["legs"][1]]))).status_code==400
        assert c.post(risk_route,json=dict(risk_body,terms=dict(risk_terms,grid=dict(risk_terms["grid"],spot_step_pct=1)))).status_code==400
        mixed_risk=c.post(risk_route,json=dict(draft=dict(draft,legs=[leg,{**leg,"expiry":"2027-01-07","side":"SELL"}]),terms=None))
        assert mixed_risk.status_code==200 and mixed_risk.json()["expiry"]["basket"] is None
        ev=c.post(dock+"/evidence",json={"kind":"stock","members":[{"exchange":"NSE","symbol":"FIXTUREB","weight":"1"}]})
        assert ev.status_code==200,ev.text
        item=ev.json()["items"][0]
        assert len(item["evidence_sha256"])==64 and item["report"]["timeline"] and not ev.json()["execution_eligible"]
        assumptions=dict(spot_shift_pct=-10,iv_shift_pp=0,elapsed_days=0,rate_shift_pp=0,cost=0)
        compare=c.post(dock+"/scenario",json={"kind":"options","members":[],"draft":draft,"assumptions":assumptions})
        assert compare.status_code==200 and compare.json()["delta_pnl"]==0,compare.text
        state["labs"][0]["panels"].append({"id":str(uuid4()),"tool":"sheet","wide":True,"note":"","cells":{"A1":"FIXTUREB","B1":"=GB.PRICE(A1)"}})

        option_lab_id=str(uuid4())
        state["labs"].append(dict(id=option_lab_id,name="Options risk",kind="options",members=[],strategy=None,
            draft=validate_draft(draft),risk_terms=risk_terms,
            panels=[dict(id=str(uuid4()),tool="option_risk",wide=False,note=""),
                    dict(id=str(uuid4()),tool="option_sensitivity",wide=True,note="")]))
        saved=c.post(dock+"/save",json={"revision":0,"layout":state})
        assert saved.status_code==200,saved.text
        assert saved.json()=={"revision":1,"layout":state}
        assert c.post(dock+"/save",json={"revision":0,"layout":state}).status_code==400
        assert c.get(dock+"/layout").json()==saved.json()
        import base64
        attachment_api=dock+"/attachments"
        file_scope=dict(project_id=None,lab_id=lab_id,panel_id=state["labs"][0]["panels"][0]["id"])
        file_body=dict(file_scope,revision=1,attachment_id=str(uuid4()),filename="evidence.txt",
                       content_type="text/plain",data=base64.b64encode(b"fixture research evidence").decode())
        attached=c.post(attachment_api+"/create",json=file_body)
        assert attached.status_code==200,attached.text
        meta=attached.json()
        assert meta["size_bytes"]==25 and meta["layout_revision"]==1
        assert c.post(attachment_api+"/create",json=file_body).json()==meta
        assert c.post(attachment_api+"/create",json=dict(file_body,filename="changed.txt")).status_code==400
        assert c.post(attachment_api+"/create",json=dict(file_body,attachment_id=str(uuid4()),revision=2)).status_code==400
        assert c.post(attachment_api+"/create",json=dict(file_body,attachment_id=str(uuid4()),panel_id=state["labs"][0]["panels"][1]["id"])).status_code==404
        assert c.post(attachment_api+"/list",json=file_scope).json()["items"]==[meta]
        downloaded=c.post(attachment_api+"/read",json={"attachment_id":meta["attachment_id"]})
        assert downloaded.status_code==200 and downloaded.json()["data"]==file_body["data"] and downloaded.json()["download_only"]
        assert downloaded.headers["cache-control"]=="no-store"
        assert c.post(attachment_api+"/create",json=dict(file_body,data="x"*360000)).status_code==413
        day=stored["report"]["bars"][-1]["day"]
        ds=c.post(dock+"/dataset",json={"report_id":stored["report_id"],"start":day,"end":day})
        assert ds.status_code==200,ds.text
        ds=ds.json();member=[dict(exchange="NSE",symbol="FIXTUREB",weight="1")]
        args=dict(kind="stock",members=member,cells=ds["cells"],report_ids=[ds["report_id"]])
        pinned=c.post(dock+"/sheet/snapshot",json=args)
        assert pinned.status_code==200,pinned.text
        from decimal import Decimal
        assert Decimal(pinned.json()["cells"]["C1"]["value"])==Decimal(ds["rows"][0]["close"])
        assert pinned.json()["lineage"]["C1"][0]["evidence_sha256"]==ds["evidence_sha256"]
        assert c.post(dock+"/sheet/snapshot",json={**args,"members":[]}).status_code==400
        assert c.post(dock+"/sheet/import",json={"csv":"=1+2"}).status_code==400
        assert c.post(dock+"/sheet/import",json={"csv":"A,12"}).json()["cells"]=={"A1":"A","B1":"12"}
        xlsx=c.post(dock+"/sheet/xlsx/export",json=args)
        assert xlsx.status_code==200,xlsx.text
        from gb_backend.ai.research_workbook import import_workbook
        values=import_workbook(xlsx.json()["workbook"])
        assert Decimal(values["C1"])==Decimal(ds["rows"][0]["close"])
        imported=c.post(dock+"/sheet/xlsx/import",json={"workbook":xlsx.json()["workbook"]})
        assert imported.status_code==200 and imported.json()["cells"]==values,imported.text
        # Immutable transform over an owner-stored dataset, actual PostgreSQL
        # read path: no newest-bar fallback or source table write.
        transform_args=dict(report_id=stored["report_id"],report_sha256=stored["evidence_sha256"],
            exchange="NSE",symbol="FIXTUREB",start=stored["report"]["bars"][0]["day"],end=day,
            min_close=None,max_close=None,volume_state="all",group_by="month",metrics=["close_mean","known_volume_sum"])
        transformed=c.post(dock+"/dataset/transform",json=transform_args)
        assert transformed.status_code==200,transformed.text
        transformed=transformed.json()
        assert transformed["source_evidence_sha256"]==stored["evidence_sha256"]
        assert transformed["selected_observations"]==len(stored["report"]["bars"])
        assert sum(g["observations"] for g in transformed["pivot"])==transformed["selected_observations"]
        from gb_backend.ai.research_evidence import canonical
        assert transformed["evidence_sha256"]==canonical({k:v for k,v in transformed.items() if k!="evidence_sha256"})[1]
        assert c.post(dock+"/dataset/transform",json=transform_args).json()==transformed
        assert c.post(dock+"/dataset/transform",json=dict(transform_args,report_sha256="0"*64)).status_code==400
        print("PINNED DATASET TRANSFORM PASS: exact owner stored daily snapshot, deterministic monthly pivot, digest and stale mismatch",flush=True)
        left_selection=dict(symbol="FIXTUREA",exchange="NSE",timeframe="daily",window=20)
        left_report=c.post("/api/workspace/research",json=left_selection).json()
        left_saved=c.post("/api/workspace/research/save",json=dict(selection=left_selection,evidence_sha256=left_report["evidence_sha256"]))
        assert left_saved.status_code==200,left_saved.text
        # Explicit exact selected candle prefix metrics from current and
        # owner immutable report. No future row enters the first prefix.
        xray_day=left_report["bars"][0]["day"]
        xray_args=dict(selection=left_selection,evidence_sha256=left_report["evidence_sha256"],report_id=None,day=xray_day)
        xray_reply=c.post("/api/workspace/research/xray",json=xray_args)
        assert xray_reply.status_code==200,xray_reply.text
        xray_payload=xray_reply.json();assert xray_payload["prefix_observations"]==1 and len(xray_payload["metrics"])==30 and not xray_payload["execution_eligible"]
        assert next(m for m in xray_payload["metrics"] if m["key"]=="sma20")["value"] is None
        assert xray_payload["prefix_sha256"]==canonical(left_report["bars"][:1])[1]
        xray_saved_args=dict(xray_args,report_id=left_saved.json()["report_id"])
        saved_x=c.post("/api/workspace/research/xray",json=xray_saved_args)
        assert saved_x.status_code==200,saved_x.text
        assert saved_x.json()["metrics"]==xray_payload["metrics"] and saved_x.json()["prefix_sha256"]==xray_payload["prefix_sha256"]
        assert c.post("/api/workspace/research/xray",json=dict(xray_args,evidence_sha256="0"*64)).status_code==400
        print("SELECTED MARKET X-RAY PREFIX PASS: exact current/immutable report, one observation, canonical 30 context fields, stale digest denied",flush=True)
        correlation_args=dict(left=dict(report_id=left_saved.json()["report_id"],report_sha256=left_saved.json()["evidence_sha256"],exchange="NSE",symbol="FIXTUREA"),
            right=dict(report_id=stored["report_id"],report_sha256=stored["evidence_sha256"],exchange="NSE",symbol="FIXTUREB"),
            start=min(left_report["bars"][0]["day"],stored["report"]["bars"][0]["day"]),end=max(left_report["as_of"],stored["report"]["as_of"]))
        correlation=c.post(dock+"/dataset/correlation",json=correlation_args)
        assert correlation.status_code==200,correlation.text
        from gb_backend.ai.research_evidence import relationships
        expected=relationships(left_report["bars"],stored["report"]["bars"])
        found=correlation.json()
        assert found["result"]["pairs"]==expected["pairs"] and found["result"]["correlation"]==expected["correlation"]
        assert found["left"]["selected_rows_sha256"]==canonical(left_report["bars"])[1]
        assert found["right"]["selected_rows_sha256"]==canonical(stored["report"]["bars"])[1]
        assert found["evidence_sha256"]==canonical({k:v for k,v in found.items() if k!="evidence_sha256"})[1]
        assert c.post(dock+"/dataset/correlation",json=correlation_args).json()==found
        stale=dict(correlation_args,right=dict(correlation_args["right"],report_sha256="0"*64))
        assert c.post(dock+"/dataset/correlation",json=stale).status_code==400
        print("PINNED DATASET CORRELATION PASS: two owner snapshots, exact source hashes and matched intervals",flush=True)

        branch=dict(name="Stress",assumptions=dict(spot_shift_pct=0,iv_shift_pp=0,elapsed_days=0,rate_shift_pp=0,cost=0),shocks={"NSE:FIXTUREB":-10})
        board=c.post(dock+"/scenario/board",json=dict(kind="portfolio",members=member,draft=None,branches=[branch]))
        assert board.status_code==200,board.text
        assert board.json()["branches"][0]["result"]["after_return_pct"]=="-10.000000"
        pid=str(uuid4())
        project_fields={"tags":["Research","Risk"],"favorite":True,"checkpoint":"First checkpoint"}
        named={"project_id":pid,"name":"Alice research project","revision":0,"layout":dict(state,project_meta=project_fields)}
        first=c.post(dock+"/projects/save",json=named)
        assert first.status_code==200,first.text
        assert first.json()["revision"]==1
        assert c.post(dock+"/projects/save",json=named).status_code==400
        assert c.post(dock+"/projects/read",json={"project_id":pid}).json()==first.json()
        assert c.get(dock+"/projects").json()["items"][0]["project_id"]==pid
        assert c.get(dock+"/projects").json()["items"][0]["project_meta"]==project_fields
        project_scope=dict(file_scope,project_id=pid)
        project_file=dict(file_body,project_id=pid,attachment_id=str(uuid4()))
        project_upload=c.post(attachment_api+"/create",json=project_file)
        assert project_upload.status_code==200,project_upload.text
        project_meta=project_upload.json()
        assert c.post(attachment_api+"/list",json=project_scope).json()["items"]==[project_meta]
        assert c.post(attachment_api+"/list",json=file_scope).json()["items"]==[meta]
        second=c.post(dock+"/projects/save",json={**named,"revision":1,"name":"Renamed research","layout":dict(state,project_meta=dict(project_fields,checkpoint="Second checkpoint"))})
        assert second.status_code==200 and second.json()["revision"]==2,second.text
        assert c.post(dock+"/projects/save",json={**named,"revision":1}).status_code==400
        history=c.post(dock+"/projects/history",json={"project_id":pid})
        assert history.status_code==200,history.text
        assert [(x["revision"],x["current"]) for x in history.json()["items"]]==[(2,True),(1,False)]
        assert [x["project_meta"]["checkpoint"] for x in history.json()["items"]]==["Second checkpoint","First checkpoint"]
        old=c.post(dock+"/projects/revision",json={"project_id":pid,"revision":1})
        assert old.status_code==200,old.text
        payload=old.json()
        assert payload["layout"]==first.json()["layout"] and payload["name"]==named["name"]
        assert payload["evidence_sha256"]==canonical({k:v for k,v in payload.items() if k not in ("current","evidence_sha256")})[1]
        assert c.post(dock+"/projects/revision",json={"project_id":pid,"revision":99}).status_code==404
        large_layout={"active":lab_id,"labs":[{**state["labs"][0],"panels":[{"id":str(uuid4()),"tool":"notes","wide":False,"note":"x"*1000} for _ in range(8)]}]}
        large=c.post(dock+"/projects/save",json={**named,"project_id":str(uuid4()),"name":"Large private layout","layout":large_layout})
        assert large.status_code==200,large.text
        assert c.post(dock+"/projects/save",json={**named,"layout":{"padding":"x"*33000}}).status_code==413
        assert c.post(dock+"/save",json={"revision":1,"layout":large_layout}).status_code==413
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.get(dock+"/layout").status_code==401
        assert c.post("/api/auth/login",json={"username":"bob","password":"ci-fixture-password-123"}).status_code==200
        assert c.get(dock+"/layout").json()=={"revision":0,"layout":None}
        assert c.get(dock+"/projects").json()=={"items":[]}
        assert c.post(dock+"/projects/read",json={"project_id":pid}).status_code==404
        assert c.post(dock+"/projects/history",json={"project_id":pid}).status_code==404
        assert c.post(dock+"/projects/revision",json={"project_id":pid,"revision":1}).status_code==404
        assert c.post(attachment_api+"/list",json=project_scope).json()["items"]==[]
        assert c.post(attachment_api+"/read",json={"attachment_id":project_meta["attachment_id"]}).status_code==404
        assert c.post(attachment_api+"/delete",json={"attachment_id":project_meta["attachment_id"],"sha256":project_meta["sha256"]}).status_code==404
        assert c.post(attachment_api+"/create",json=project_file).status_code==400
        assert c.post(dock+"/sheet/snapshot",json=args).status_code==404
        assert c.post(dock+"/dataset/transform",json=transform_args).status_code==404
        assert c.post(dock+"/dataset/correlation",json=correlation_args).status_code==404
        assert c.post("/api/workspace/research/xray",json=xray_saved_args).status_code==404
        assert c.post(dock+"/sheet/xlsx/export",json=args).status_code==404
        assert c.post(dock+"/dataset",json={"report_id":ds["report_id"],"start":day,"end":day}).status_code==404
        assert c.post(dock+"/projects/save",json={**named,"revision":2}).status_code==400
        assert c.post(dock+"/save",json={"revision":1,"layout":state}).status_code==400
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json={"username":"alice","password":"ci-fixture-password-123"}).status_code==200
        assert c.post(attachment_api+"/read",json={"attachment_id":project_meta["attachment_id"]}).json()["layout_revision"]==1
        assert c.post(attachment_api+"/delete",json={"attachment_id":project_meta["attachment_id"],"sha256":"0"*64}).status_code==404
        assert c.post(attachment_api+"/delete",json={"attachment_id":project_meta["attachment_id"],"sha256":project_meta["sha256"]}).json()["deleted"]
        assert c.post(attachment_api+"/read",json={"attachment_id":project_meta["attachment_id"]}).status_code==404
        # Leave the default-layout attachment for the actual backup rehearsal.
        scan="/api/workspace/scans"
        strategy_scope="/api/workspace/strategies"
        setup=scan+"/strategy-setup"
        setup_settings={"general":{"tf":5,"fresh":False},"ind":{},"cases":[{"name":"CI spot","entry":[{"l":"close","op":"above","r":"number","num":100}]}]}
        setup_saved=c.post(strategy_scope+"/save",json={"name":"CI setup evidence","instrument":"FIN","settings":setup_settings})
        assert setup_saved.status_code==200,setup_saved.text
        setup_item=setup_saved.json()
        setup_body={k:setup_item[k] for k in ("strategy_id","snapshot_hash")}
        setup_body.update(start="2025-10-01",end="2025-10-01")
        setup_response=c.post(setup,json=setup_body)
        assert setup_response.status_code==200,setup_response.text
        setup_result=setup_response.json()
        from gb_backend.ai.scan_receipts import seal_page
        assert setup_result==seal_page(setup_result) and not setup_result["execution_eligible"]
        assert setup_result["instrument"]=="FIN" and setup_result["scope"]=="spot_entry_condition_only"
        assert setup_result["method"]=="builder_session_local_v2"
        assert setup_result["cases"][0]["entry_conditions"][0]["num"]=="100.0"
        assert setup_result["cases"][0]["entry_conditions"][0]["mul"]=="1.0"
        assert c.post(setup,json={**setup_body,"snapshot_hash":"z"*64}).status_code==400
        assert c.post(setup,json={**setup_body,"end":"2025-10-08"}).status_code==400
        assert setup_result["days"][0]["cases"][0]["state"]=="missing_or_incomplete_nominal_session"
        assert c.post(setup,json={**setup_body,"snapshot_hash":"0"*64}).status_code==404
        assert c.post(setup,json={**setup_body,"instrument":"N50"}).status_code==400
        criteria={"exchange":"NSE","as_of":None,"filters":{"group":"all","children":[
            {"left":{"field":"close","offset":0},"op":"gt","right":{"number":"200"}},
            {"left":{"field":"sma20","offset":0},"op":"lt","right":{"field":"close","offset":0}}]}}
        body={"criteria":criteria,"scan_id":None,"after":None}
        response=c.post(scan+"/run",json=body)
        assert response.status_code==200,response.text
        scanned=response.json()
        from gb_backend.ai.scan_receipts import seal_page
        assert scanned==seal_page(scanned)
        assert all(len(r["observation_sha256"])==64 for r in scanned["items"])
        assert sum(scanned["counts"].values())==scanned["scanned"] and not scanned["execution_eligible"]
        assert next(r for r in scanned["items"] if r["symbol"]=="FIXTUREB")["state"]=="match"
        view=dict(tags=["Momentum"],columns=["symbol","state","volume"],sort="volume",state="all")
        arithmetic={"left":{"math":"multiply","left":{"field":"close","offset":0},"right":{"number":"2"}},"op":"gt","right":{"number":"400"}}
        extra_criteria={**criteria,"view":view,"filters":{"group":"all","children":[arithmetic,dict(criteria["filters"]["children"][0],enabled=False)]}}
        extra=c.post(scan+"/run",json={**body,"criteria":extra_criteria})
        assert extra.status_code==200,extra.text
        assert next(r for r in extra.json()["items"] if r["symbol"]=="FIXTUREB")["state"]=="match"
        extra_saved=c.post(scan+"/save",json={"name":"CI arithmetic scan","criteria":extra_criteria})
        assert extra_saved.status_code==200,extra_saved.text
        assert extra_saved.json()["criteria"]["view"]==view
        assert c.post(scan+"/run",json={"criteria":None,"scan_id":extra_saved.json()["scan_id"],"after":None}).json()["items"]==extra.json()["items"]
        assert c.post(scan+"/archive",json={"scan_id":extra_saved.json()["scan_id"]}).status_code==200
        # Reverse Market Search: real stored rising fixture vs independently
        # normalized uploaded/drawn numeric shape. Save/re-run uses exact DSL.
        pattern=dict(exchange="NSE",as_of=None,timeframe="daily",symbols=["FIXTUREB"],
            filters=dict(left=dict(pattern=[1,2,3,4],offset=0),op="lte",right=dict(number="0.01")))
        match=c.post(scan+"/run",json={**body,"criteria":pattern})
        assert match.status_code==200,match.text
        page=match.json();assert page==seal_page(page)
        item=page["items"][0];assert item["state"]=="match" and float(item["conditions"][0]["left"])==0
        assert item["conditions"][0]["left_operand"]==dict(pattern=["1","2","3","4"],offset=0)
        inverse=c.post(scan+"/run",json={**body,"criteria":dict(pattern,filters=dict(pattern["filters"],
            left=dict(pattern=[4,3,2,1],offset=0)))})
        assert inverse.status_code==200 and inverse.json()["items"][0]["state"]=="no_match"
        saved_pattern=c.post(scan+"/save",json={"name":"CI exact reverse pattern","criteria":pattern})
        assert saved_pattern.status_code==200,saved_pattern.text
        restored=c.post(scan+"/run",json={"criteria":None,"scan_id":saved_pattern.json()["scan_id"],"after":None})
        assert restored.status_code==200 and restored.json()["items"]==page["items"]
        assert c.post(scan+"/archive",json={"scan_id":saved_pattern.json()["scan_id"]}).status_code==200
        print("REVERSE PATTERN SEARCH PASS: real PostgreSQL stored observations, match/inverse and immutable saved revision",flush=True)
        scope={**criteria,"timeframe":"weekly","symbols":["FIXTUREB","UNKNOWN"]}
        weekly_scan=c.post(scan+"/run",json={**body,"criteria":scope})
        assert weekly_scan.status_code==200,weekly_scan.text
        assert weekly_scan.json()["timeframe"]=="weekly"
        assert [r["symbol"] for r in weekly_scan.json()["items"]]==["FIXTUREB"]
        assert weekly_scan.json()["missing_catalog_symbols"]==["UNKNOWN"]
        assert weekly_scan.json()["items"][0]["observations"]<120
        configured=dict(exchange="NSE",as_of=None,timeframe="daily",symbols=["FIXTUREB"],filters=dict(left=dict(indicator="rsi",params={"period":7},offset=0),op="gt",right={"number":"50"}))
        custom=c.post(scan+"/run",json={**body,"criteria":configured})
        assert custom.status_code==200,custom.text
        assert custom.json()["items"][0]["state"]=="match"
        assert custom.json()["items"][0]["conditions"][0]["left_operand"]["params"]=={"period":7}
        assert c.post(scan+"/run",json={**body,"criteria":{**configured,"filters":dict(configured["filters"],left=dict(indicator="rsi",params={"period":0},offset=0))}}).status_code==400
        assert c.post(scan+"/run",json={**body,"criteria":{**scope,"symbols":["FIXTUREB","FIXTUREB"]}}).status_code==400
        scope_saved=c.post(scan+"/save",json={"name":"CI weekly scope","criteria":scope})
        assert scope_saved.status_code==200,scope_saved.text
        scope_id=scope_saved.json()["scan_id"]
        assert c.post(scan+"/run",json={"criteria":None,"scan_id":scope_id,"after":None}).json()["items"]==weekly_scan.json()["items"]
        # Preserve the full historical/weekly scope, including view and tags, across a new session.
        scoped_historical={**scope,"as_of":"2025-10-01","view":view}
        saved_historical=c.post(scan+"/save",json={"name":"CI immutable historical weekly scope","criteria":scoped_historical})
        assert saved_historical.status_code==200,saved_historical.text
        historical_id=saved_historical.json()["scan_id"]
        assert c.post(scan+"/archive",json={"scan_id":scope_id}).status_code==200
        history_body={**body,"criteria":{**criteria,"symbols":["FIXTUREB"]},"start":"2025-09-29","end":"2025-10-01"}
        hist=c.post(scan+"/history",json=history_body)
        assert hist.status_code==200,hist.text
        days=hist.json()["days"]
        assert len(days)==3 and days[0]["items"][0]["state"]=="unknown" and days[1]["items"][0]["state"]=="unknown"
        assert all(r["fetched_at"] is None or r["fetched_at"][:10]<=d["cutoff_day"] for d in days for r in d["items"])
        assert all(sum(d["coverage"][k] for k in ("observed_on_cutoff","older_observation","unavailable"))==d["scanned"] for d in days)
        assert all(d["coverage"]["matched_on_cutoff"]+d["coverage"]["matched_older"]==d["counts"]["match"] for d in days)
        assert hist.json()["next_start"] is None
        from gb_backend.ai.research_evidence import canonical
        receipt=hist.json();assert receipt["evidence_sha256"]==canonical({k:v for k,v in receipt.items() if k!="evidence_sha256"})[1]
        for d in days:
            assert sum(d["transition_counts"].values())==d["scanned"]
            assert d["evidence_sha256"]==canonical({k:v for k,v in d.items() if k!="evidence_sha256"})[1]
            assert all(r["transition"]["prior_observation_day"] is None or r["transition"]["prior_observation_day"]<d["cutoff_day"] for r in d["items"])
            for r in d["items"]:
                transition=r["transition"]
                prior=transition["prior_observation_day"]
                assert transition["observation_advanced"]==bool(r["day"] and (not prior or r["day"]>prior))
                assert transition["on_cutoff_observation"]==(r["day"]==d["cutoff_day"])
                if transition["state"]=="new_observation_match":
                    assert transition["observation_advanced"] and transition["prior_state"]=="no_match"
        long_body={**history_body,"end":"2025-10-08"}
        first=c.post(scan+"/history",json=long_body)
        assert first.status_code==200,first.text
        window=first.json()
        assert len(window["days"])==7 and window["window_end"]=="2025-10-05" and window["next_start"]=="2025-10-06"
        second=c.post(scan+"/history",json={**long_body,"start":window["next_start"]})
        assert second.status_code==200,second.text
        assert [d["cutoff_day"] for d in second.json()["days"]]==["2025-10-06","2025-10-07","2025-10-08"]
        assert second.json()["next_start"] is None
        assert c.post(scan+"/history",json={**history_body,"start":"2024-01-01"}).status_code==400
        saved_scan=c.post(scan+"/save",json={"name":"CI daily scan","criteria":criteria})
        assert saved_scan.status_code==200,saved_scan.text
        scan_id=saved_scan.json()["scan_id"]
        assert c.post(scan+"/save",json={"name":"CI daily scan","criteria":criteria}).json()==saved_scan.json()
        # Typed citations: owner-only immutable source identities, not scan recomputation.
        scan_meta=next(x for x in c.get(scan+"/library").json()["items"] if x["scan_id"]==scan_id)
        first_day=stored["report"]["bars"][0]["day"];last_day=stored["report"]["bars"][-1]["day"]
        references=[dict(kind="strategy_revision",**{k:setup_item[k] for k in ("strategy_id","snapshot_hash")}),
                    dict(kind="scan_definition",scan_id=scan_id,digest=scan_meta["digest"],created_at=scan_meta["created_at"]),
                    dict(kind="research_range",report_id=stored["report_id"],evidence_sha256=stored["evidence_sha256"],created_at=stored["created_at"],first=first_day,last=last_day)]
        # Exact older drawing state survives an edit. Only actual committed
        # revisions can be cited; an arbitrary prior revision is unavailable.
        chart_refs=c.get(dock+"/citations/chart-drawings").json()["items"]
        original_chart=next(x for x in chart_refs if x["revision"]==1)
        chart_cite={k:v for k,v in original_chart.items() if k!="kind"}
        chart_before=c.post(dock+"/citations/chart-drawing",json=chart_cite)
        assert chart_before.status_code==200,chart_before.text
        assert chart_before.json()["drawings"] and chart_before.json()["execution_eligible"] is False
        changed_chart=c.post("/api/workspace/charts/drawings/save",json=dict(
            instrument_id=original_chart["instrument_id"],revision=1,drawings=[]))
        assert changed_chart.status_code==200,changed_chart.text
        assert changed_chart.json()["revision"]==2
        assert c.post(dock+"/citations/chart-drawing",json=chart_cite).json()==chart_before.json()
        assert c.post(dock+"/citations/chart-drawing",json=dict(chart_cite,evidence_sha256="f"*64)).status_code==404
        assert c.post(dock+"/citations/chart-drawing",json=dict(chart_cite,revision=100)).status_code==404
        references.append(original_chart)
        strategy_cite={k:setup_item[k] for k in ("strategy_id","snapshot_hash")}
        identity=c.post(dock+"/citations/strategy",json=strategy_cite)
        assert identity.status_code==200,identity.text
        assert identity.json()["execution_eligible"] is False and "settings" not in identity.json()
        assert c.post(dock+"/citations/strategy",json={**strategy_cite,"snapshot_hash":"f"*64}).status_code==404
        cite_panel=dict(state["labs"][0]["panels"][0],notebook=dict(title="Exact citations",tags=[],hypothesis="",decision="",tasks=[],reports=[],citations=references))
        cite_layout={"active":lab_id,"labs":[dict(state["labs"][0],panels=[cite_panel]) ]}
        cite_project={"project_id":pid,"name":"Citation project","revision":2,"layout":cite_layout}
        cite=c.post(dock+"/projects/save",json=cite_project)
        assert cite.status_code==200,cite.text
        assert c.post(dock+"/projects/read",json={"project_id":pid}).json()["layout"]==cite_layout
        from copy import deepcopy
        forged=deepcopy(cite_project);forged["revision"]=3;forged["layout"]["labs"][0]["panels"][0]["notebook"]["citations"][2]["evidence_sha256"]="f"*64
        assert c.post(dock+"/projects/save",json=forged).status_code==404
        assert c.post(dock+"/projects/read",json={"project_id":pid}).json()["revision"]==3
        saved_body={"criteria":None,"scan_id":scan_id,"after":None}
        assert c.post(scan+"/run",json=saved_body).json()["items"]==scanned["items"]
        scan_lab=dict(id=str(uuid4()),name="Pinned scan Lab",kind="stock",members=[],strategy=None,
            panels=[dict(id=str(uuid4()),tool="saved_scan",wide=False,note="",saved_scan_ref=dict(scan_id=scan_id,digest=saved_scan.json()["digest"]))])
        scan_layout=dict(active=scan_lab["id"],labs=[scan_lab])
        scan_project=dict(project_id=str(uuid4()),revision=0,name="Pinned scan project",layout=scan_layout)
        persisted=c.post(dock+"/projects/save",json=scan_project)
        assert persisted.status_code==200,persisted.text
        wrong=json.loads(json.dumps(scan_project))
        wrong["project_id"]=str(uuid4());wrong["layout"]["labs"][0]["panels"][0]["saved_scan_ref"]["digest"]="0"*64
        assert c.post(dock+"/projects/save",json=wrong).status_code==404
        exact_page=c.post(scan+"/run",json=saved_body).json()
        selected_row=next(r for r in exact_page["items"] if r["symbol"]=="FIXTUREB")
        snapshot_body=dict(saved_body,expected_page_sha256=exact_page["evidence_sha256"],selected_ids=[selected_row["instrument_id"]])
        selected_snapshot=c.post(scan+"/snapshot",json=snapshot_body)
        assert selected_snapshot.status_code==200,selected_snapshot.text
        selected_snapshot=selected_snapshot.json()
        assert c.post(scan+"/snapshot",json=snapshot_body).json()==selected_snapshot
        assert c.post(scan+"/snapshot",json=dict(snapshot_body,expected_page_sha256="0"*64)).status_code==400
        assert c.post(scan+"/snapshot",json=dict(snapshot_body,selected_ids=[str(uuid4())])).status_code==400
        matches=c.post(dock+"/citations/scan-matches",json=dict(report_id=selected_snapshot["report_id"]))
        assert matches.status_code==200,matches.text
        assert selected_row["state"]=="match" and len(matches.json()["items"])==1
        retained_match=matches.json()["items"][0]
        assert retained_match["row"]==selected_row
        assert retained_match["scan_page_sha256"]==exact_page["evidence_sha256"]
        match_cite={k:v for k,v in retained_match["ref"].items() if k!="kind"}
        assert c.post(dock+"/citations/scan-match",json=match_cite).json()["row"]==selected_row
        assert c.post(dock+"/citations/scan-match",json=dict(match_cite,row_sha256="0"*64)).status_code==404
        assert c.post(dock+"/citations/scan-match",json=dict(match_cite,instrument_id=str(uuid4()))).status_code==404
        exact_project=deepcopy(cite_project);exact_project["revision"]=3
        exact_project["layout"]["labs"][0]["panels"][0]["notebook"]["citations"].append(retained_match["ref"])
        linked=c.post(dock+"/projects/save",json=exact_project)
        assert linked.status_code==200,linked.text
        assert c.post(dock+"/projects/read",json=dict(project_id=pid)).json()["layout"]==exact_project["layout"]
        invalid=deepcopy(exact_project);invalid["revision"]=4
        invalid["layout"]["labs"][0]["panels"][0]["notebook"]["citations"][-1]["row_sha256"]="0"*64
        assert c.post(dock+"/projects/save",json=invalid).status_code==404
        print("EXACT HISTORICAL NOTEBOOK CITATIONS PG PASS: old chart revision after edit, selected retained match row/hash, persisted reopen and tamper denial",flush=True)
        mapping_args=dict(kind="stock",members=member,report_id=selected_snapshot["report_id"],report_sha256=selected_snapshot["evidence_sha256"])
        mapped=c.post(dock+"/dataset/scan",json=mapping_args)
        assert mapped.status_code==200,mapped.text
        mapped=mapped.json()
        assert mapped["cells"]["A1"]=="NSE:FIXTUREB" and mapped["lineage"]["C1"][0]["observation_sha256"]==selected_row["observation_sha256"]
        assert c.post(dock+"/dataset/scan",json=dict(mapping_args,report_sha256="0"*64)).status_code==400
        assert c.post(dock+"/dataset/scan",json=dict(mapping_args,members=[])).status_code==400
        scan_sheet=dict(kind="stock",members=member,cells=dict(mapped["cells"],F2="=C1*2"),report_ids=[mapped["report_id"]])
        pinned_literal=c.post(dock+"/sheet/snapshot",json=scan_sheet)
        assert pinned_literal.status_code==200,pinned_literal.text
        pl=pinned_literal.json()
        assert pl["lineage"]["F2"][0]["scan_page_sha256"]==exact_page["evidence_sha256"]
        assert Decimal(pl["cells"]["F2"]["value"])==Decimal(mapped["cells"]["C1"])*2
        edited=c.post(dock+"/sheet/snapshot",json=dict(scan_sheet,cells=dict(scan_sheet["cells"],C1="1")))
        assert edited.status_code==200 and "C1" not in edited.json()["lineage"] and "F2" not in edited.json()["lineage"]
        print("PINNED SCAN MAPPING PASS: exact selected page, private literal grid and transitive lineage, edits invalidate source",flush=True)
        # A separate named same-Lab sheet links the exact mapped cell. No
        # reread of latest scan/daily data or synthetic implied value.
        graph_lab,source_sheet,target_sheet,project=[str(uuid4()) for _ in range(4)]
        source_panel=dict(id=source_sheet,tool="sheet",wide=False,note="",sheet_name="Exact scan source",
                          cells=dict(mapped["cells"]),sheet_pins=[mapped["report_id"]])
        target_panel=dict(id=target_sheet,tool="sheet",wide=False,note="",sheet_name="Linked calculation",
                          cells={"A1":f'=GB.CELL("{source_sheet}","C1")',"B1":"=A1*2"})
        graph=dict(lab=dict(id=graph_lab,name="Exact linked workbook",kind="stock",members=member,
                           strategy=None,panels=[source_panel,target_panel]))
        response=c.post(dock+"/sheet/graph",json=graph);assert response.status_code==200,response.text
        graph_receipt=response.json()
        assert graph_receipt["evidence_sha256"]==canonical({k:v for k,v in graph_receipt.items() if k!="evidence_sha256"})[1]
        destination=next(s for s in graph_receipt["sheets"] if s["sheet"]["sheet_id"]==target_sheet)
        result=destination["result"]
        assert Decimal(result["cells"]["B1"]["value"])==Decimal(mapped["cells"]["C1"])*2
        assert result["lineage"]["B1"][0]["scan_page_sha256"]==exact_page["evidence_sha256"]
        assert destination["references"]["A1"][0]["sheet_id"]==source_sheet
        graph_export=c.post(dock+"/sheet/graph/xlsx",json=dict(graph,expected_sha256=graph_receipt["evidence_sha256"]))
        assert graph_export.status_code==200 and graph_export.json()["evidence_sha256"]==graph_receipt["evidence_sha256"],graph_export.text
        assert c.post(dock+"/sheet/graph/xlsx",json=dict(graph,expected_sha256="0"*64)).status_code==400
        layout_graph=dict(active=graph_lab,labs=[graph["lab"]])
        saved_graph=c.post(dock+"/projects/save",json=dict(project_id=project,name="Exact linked workbook",revision=0,layout=layout_graph))
        assert saved_graph.status_code==200,saved_graph.text
        reopen=c.post(dock+"/projects/revision",json=dict(project_id=project,revision=1))
        assert reopen.status_code==200,reopen.text
        persisted=reopen.json()["layout"]["labs"][0]
        assert c.post(dock+"/sheet/graph",json=dict(lab=persisted)).json()==graph_receipt
        cycle_graph=dict(lab=dict(graph["lab"],panels=[dict(source_panel,cells=dict(source_panel["cells"],
                    C1=f'=GB.CELL("{target_sheet}","A1")')),target_panel]))
        cycle=c.post(dock+"/sheet/graph",json=cycle_graph)
        assert cycle.status_code==200,cycle.text
        for z in cycle.json()["sheets"]:
            if z["sheet"]["sheet_id"]==target_sheet:assert z["result"]["cells"]["A1"]["error"]=="CYCLE"
        print("LINKED SHEET GRAPH PASS: exact saved scan literal lineage across cells, persisted reopen and cycle",flush=True)


        assert c.post(scan+"/run",json={**body,"owner_id":"other"}).status_code==400
        historical=c.post(scan+"/run",json={**body,"criteria":{**criteria,"as_of":"2025-09-30"}}).json()
        assert next(r for r in historical["items"] if r["symbol"]=="FIXTUREB")["state"]=="unknown"
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.get(scan+"/library").status_code==401
        assert c.post(setup,json=setup_body).status_code==401
        assert c.post("/api/auth/login",json={"username":"bob","password":"ci-fixture-password-123"}).status_code==200
        assert c.get(scan+"/library").json()["items"]==[]
        assert c.post(dock+"/projects/save",json={**cite_project,"project_id":str(uuid4()),"revision":0}).status_code==404
        assert c.post(dock+"/citations/strategy",json=strategy_cite).status_code==404
        assert c.get(dock+"/citations/chart-drawings").json()["items"]==[]
        assert c.post(dock+"/citations/chart-drawing",json=chart_cite).status_code==404
        assert c.post(dock+"/citations/scan-match",json=match_cite).status_code==404
        assert c.post(dock+"/citations/scan-matches",json=dict(report_id=selected_snapshot["report_id"])).status_code==404
        assert c.post(setup,json=setup_body).status_code==404
        assert c.post(scan+"/run",json=saved_body).status_code==404
        assert c.post(dock+"/projects/save",json=dict(scan_project,project_id=str(uuid4()))).status_code==404
        assert c.post(scan+"/snapshot",json=snapshot_body).status_code==404
        assert c.post(dock+"/dataset/scan",json=mapping_args).status_code==404
        assert c.post(dock+"/sheet/snapshot",json=scan_sheet).status_code==404
        assert c.post(dock+"/sheet/graph",json=graph).status_code==404

        assert c.post(scan+"/history",json={**saved_body,"start":"2025-09-29","end":"2025-10-01"}).status_code==404
        assert c.post(scan+"/archive",json={"scan_id":scan_id}).status_code==404
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json={"username":"alice","password":"ci-fixture-password-123"}).status_code==200
        assert c.post(strategy_scope+"/archive",json={"strategy_id":setup_item["strategy_id"],"visibility_revision":setup_item["visibility_revision"]}).status_code==200
        assert c.post(setup,json=setup_body).status_code==404
        recovered=next(r for r in c.get(scan+"/library").json()["items"] if r["scan_id"]==historical_id)
        assert recovered["criteria"]==saved_historical.json()["criteria"]
        assert recovered["digest"]==saved_historical.json()["digest"]
        rerun=c.post(scan+"/run",json={"criteria":None,"scan_id":historical_id,"after":None})
        assert rerun.status_code==200,rerun.text
        assert rerun.json()["criteria"]==recovered["criteria"]
        assert rerun.json()["timeframe"]=="weekly"
        assert rerun.json()["as_of_cutoff_exclusive"]=="2025-10-02"
        assert c.post(scan+"/archive",json={"scan_id":historical_id}).status_code==200
        assert c.post(scan+"/archive",json={"scan_id":scan_id}).json()["archived"]
        assert c.post(scan+"/run",json=saved_body).status_code==404
        archived_ref=c.post(dock+"/projects/revision",json=dict(project_id=scan_project["project_id"],revision=1))
        assert archived_ref.status_code==200 and archived_ref.json()["layout"]["labs"][0]["panels"][0]["saved_scan_ref"]==scan_lab["panels"][0]["saved_scan_ref"]
        print("SAVED SCAN DOCK REFERENCE PASS: private exact persisted hash, foreign/wrong refs denied, archived owned ref reopen without run",flush=True)
        assert c.post(dock+"/dataset/scan",json=mapping_args).json()==mapped
        assert c.post(dock+"/sheet/snapshot",json=scan_sheet).json()==pl

        assert c.post(lab,json={**selection,"owner_id":"other"}).status_code==400
        assert c.post(lab,json={**selection,"window":21}).status_code==400
        weekly=c.post(lab,json={**selection,"timeframe":"weekly","window":20}).json()
        assert weekly["bars"]==[] and weekly["period_quality"]["rejected"]
        missing=c.post(lab,json={**selection,"symbol":"MISSING"}).json()
        assert missing["financial"]==[] and missing["status"]=="catalog_unavailable"


        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post(lab,json=selection).status_code==401
        assert c.post(command,json={"command":"Hey GB walkforward NSE:FIXTUREB","context":None}).status_code==401
        journal="/api/workspace/gb-ai/journal"
        scorecard="/api/workspace/gb-ai/scorecard"
        assert c.get(journal).status_code==401
        assert c.get(scorecard).status_code==401
        assert c.post("/api/auth/login",json={"username":"alice","password":"ci-fixture-password-123"}).status_code==200
        assert c.post(journal,json={"symbol":"FIXTUREA","exchange":"NSE"}).status_code==400
        body={"symbol":"FIXTUREB","exchange":"NSE"}
        saved=c.post(journal,json=body)
        assert saved.status_code==200,saved.text
        entry=saved.json()
        assert entry["evidence_count"]==50 and entry["rule"]["signal"]=="long" and entry["execution_eligible"] is False
        assert c.post(journal,json=body).json()["entry_id"]==entry["entry_id"]
        assert c.post(journal,json=body).json()["already_recorded"] is True
        assert len(c.get(journal).json()["items"])==1
        score=c.get(scorecard)
        assert score.status_code==200,score.text
        assert score.json()["counts"]["saved"]==1 and score.json()["counts"]["pending"]==1
        assert score.json()["active_profit_rate_pct"] is None and score.json()["mean_rule_return_pct"] is None
        assert c.post(journal,json={**body,"signal":"cash"}).status_code==400
        assert c.post(journal+"/evaluate",json={"entry_id":entry["entry_id"]}).json()["outcome"]["status"]=="awaiting_observations"
        assert c.post("/api/auth/logout",json={}).status_code==200
        assert c.post("/api/auth/login",json={"username":"owner","password":"ci-fixture-password-123"}).status_code==200
        assert c.get(journal).json()["items"]==[]
        assert c.get(scorecard).json()["counts"]["saved"]==0
        assert c.post(journal+"/evaluate",json={"entry_id":entry["entry_id"]}).status_code==404
        # Test-only old capture for a positive completed-outcome case.
        # The runtime API cannot backdate records. Synthetic rows are not real predictions.
        owner_id=uuid.UUID(c.get("/api/auth/me").json()["uid"])
        stored=c.post(research,json=body).json()
        capture=date(2025,2,20)
        historical=[]
        for i in range(50):
            day=date(2025,1,1)+timedelta(days=i)
            historical.append(dict(day=day.isoformat(),fetched_at=day.isoformat()+"T18:00:00+05:30",
                                   open=str(100+i),high=str(100+i),low=str(100+i),close=str(100+i)))
        payload,digest=snapshot({**stored,"bars":historical})
        old_id=uuid.uuid4()
        with pools["workspace"].workspace(owner_id) as w:
            w.execute(text("""INSERT INTO gb_private.gb_ai_journal(owner_id,entry_id,instrument_id,symbol,exchange,
                recorded_day,evidence_digest,payload) VALUES(:u,:id,:i,'FIXTUREB','NSE',:day,:h,CAST(:p AS jsonb))"""),
                dict(u=owner_id,id=old_id,i=uuid.UUID(stored["instrument"]["id"]),day=capture,h=digest,p=json.dumps(payload)))
        individual=c.post(journal+"/evaluate",json={"entry_id":str(old_id)})
        assert individual.status_code==200,individual.text
        outcome=individual.json()["outcome"]
        assert outcome["status"]=="historical_outcome" and outcome["metrics"]["active_profitable"] is True
        score=c.get(scorecard)
        assert score.status_code==200,score.text
        result=score.json()
        assert result["counts"]["saved"]==1 and result["counts"]["completed"]==1
        assert result["active_profit_rate_pct"]=="100.0000"
        assert result["mean_rule_return_pct"]==outcome["metrics"]["rule_return_pct"]
        assert result["mean_excess_return_pp"]==outcome["metrics"]["excess_return_pp"]
        # Filing-qualified snapshots: later acquisition, later filing and unknown
        # statement publication are excluded independently. Disposable data only.
        from gb_backend.database.financial_facts import latest_facts,research_history
        instrument=uuid.UUID(c.post(research,json=dict(symbol='FIXTUREA',exchange='NSE')).json()['instrument']['id'])
        def fact(dataset,metric,observed,published,value,source='yahoo'):
            return dict(isin='INE000A01001',source=source,dataset=dataset,metric=metric,
                        period='2025-09-30',observed_at=observed,published_day=published,
                        version='a'*64,value=str(value),unit=None)
        from gb_backend.database.financial_facts import insert_facts
        with pool.transaction() as conn:
            insert_facts(conn,[fact('info','pe','2025-10-01T18:00:00+05:30',None,12.5),fact('income_stmt','Net Income','2025-10-03T00:00:00+05:30','2025-10-02',100),
                fact('income_stmt','Net Income','2025-10-05T00:00:00+05:30','2025-10-02',120),
                fact('balance_sheet','Total Assets','2025-10-04T00:00:00+05:30',None,500),
                fact('cashflow','Operating Cash Flow','2025-10-04T00:00:00+05:30','2025-10-03',50),
                fact('ownership','promoter_pct','2025-10-04T00:00:00+05:30','2025-10-04',60,'nse')])
        with reader.transaction() as conn:
            assert not latest_facts(conn,instrument,through_day=date(2025,9,30))
            first=latest_facts(conn,instrument,through_day=date(2025,10,2))
            assert {x['dataset'] for x in first}=={'info'},first
            middle=latest_facts(conn,instrument,through_day=date(2025,10,4))
            assert {x['dataset'] for x in middle}=={'info','income_stmt','cashflow','ownership'},middle
            assert next(x for x in middle if x['dataset']=='income_stmt')['value']=='100'
            end=research_history(conn,instrument,through_day=date(2025,10,5))['facts']
            assert {x['value'] for x in end if x['dataset']=='income_stmt'}=={'100','120'}
            assert not any(x['dataset']=='balance_sheet' for x in end)
        payload=dict(member=dict(exchange='NSE',symbol='FIXTUREA',weight='1'),through_day='2025-10-02')
        result=c.post('/api/workspace/labs/financial-history',json=payload)
        assert result.status_code==200,result.text
        assert result.json()['through_day']=='2025-10-02' and not result.json()['report']['earnings']
        assert c.post('/api/workspace/labs/financial-history',json=dict(payload,through_day=None)).status_code==400
        assert c.post('/api/workspace/labs/financial-history',json=dict(payload,through_day='9999-12-31')).status_code==400
        print('A03 FINANCIAL CUTOFF PASS: filing and acquisition, unknown statement dates, authenticated query',flush=True)
        assert c.post("/api/auth/logout",json={}).status_code==200
    exercise_linked_replay(pools)
    exercise_scoped_financial_import(pools)
    print("CENTRAL MARKET PASS: production SQLite schema, append-only OHLCV, exact retry, conflict rollback, coverage, owner-only HTTP",flush=True)


def _save_linked_report(c,symbol,*,ist_day=None):
    """Fixture only: allow one fresh recomputation on a measured IST rollover."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    if ist_day is None:
        ist=ZoneInfo("Asia/Kolkata")
        ist_day=lambda:datetime.now(ist).date()
    selection=dict(symbol=symbol,exchange="NSE",timeframe="daily",window=20)
    for attempt in range(2):
        before=ist_day()
        response=c.post("/api/workspace/research",json=selection)
        assert response.status_code==200,response.text
        report=response.json()
        response=c.post("/api/workspace/research/save",json=dict(
            selection=selection,evidence_sha256=report["evidence_sha256"]))
        after=ist_day()
        if response.status_code==200:
            return report,response.json()
        # The server deliberately hashes calendar age and date into research
        # evidence, so a crossing midnight can invalidate an otherwise exact
        # preview. Never reuse the old hash or retry another failure kind.
        if (attempt==0 and after==before+timedelta(days=1) and response.status_code==400
                and response.json()=={"error":"research_changed_refresh"}):
            continue
        raise AssertionError(response.text)


def _exercise_linked_report_midnight_retry():
    """Deterministic control-flow probe; actual saved reports below use PG."""
    from types import SimpleNamespace
    day=date(2027,1,1)
    next_day=day+timedelta(days=1)
    def response(status,body):
        return SimpleNamespace(status_code=status,text=json.dumps(body),json=lambda:body)
    preview_a=response(200,{"evidence_sha256":"a"*64})
    preview_b=response(200,{"evidence_sha256":"b"*64})
    saved=response(200,{"report_id":"fixture"})
    stale=response(400,{"error":"research_changed_refresh"})
    other=response(400,{"error":"not_found"})
    def run(replies,dates,success):
        calls=[]
        sequence=iter(replies)
        def post(path,*,json):
            calls.append((path,json))
            return next(sequence)
        try:
            result=_save_linked_report(SimpleNamespace(post=post),"FIXTURE",ist_day=iter(dates).__next__)
        except AssertionError:
            assert not success
        else:
            assert success and result==(preview_b.json(),saved.json())
        assert len(calls)==len(replies)
        return calls
    calls=run([preview_a,stale,preview_b,saved],[day,next_day,next_day,next_day],True)
    assert [c[1]["evidence_sha256"] for c in calls if c[0].endswith("/save")]==["a"*64,"b"*64]
    run([preview_a,stale],[day,day],False)
    run([preview_a,other],[day,next_day],False)
    run([preview_a,stale,preview_b,stale],[day,next_day,next_day,next_day],False)
    print("LINKED REPLAY IST ROLLOVER FIXTURE PASS: fresh hash once, same-day stale and other errors reject",flush=True)

def exercise_linked_replay(pools):
    """Owned immutable reports/revision over actual isolated PostgreSQL/HTTPS."""
    import os
    from copy import deepcopy
    from unittest.mock import patch
    from gb_backend.ai.research_evidence import canonical
    if os.environ.get("GB_PG_DISPOSABLE")!="yes" or os.environ.get("GITHUB_ACTIONS")!="true":
        raise RuntimeError("disposable CI cluster required")
    # The preceding integration suite intentionally exercises many sessions.
    # Reset only the disposable fixture counters; no production policy changes.
    with pools["identity"].transaction() as conn:conn.execute(text("DELETE FROM gb_identity.attempts"))
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    origin="https://desk.example";endpoint="/api/workspace/labs/replay"
    project,lab,group,panel_a,panel_b,engine_panel,foreign_panel=[str(uuid.uuid4()) for _ in range(7)]
    members=[dict(exchange="NSE",symbol=s,weight="1") for s in ("FIXTUREA","FIXTUREB")]
    layout=dict(active=lab,labs=[dict(id=lab,name="Linked evidence",kind="portfolio",members=members,strategy=None,
        groups=[dict(id=group,name="Replay group",context=dict(members=members,strategy=None))],
        panels=[dict(id=i,tool=tool,wide=False,note="",group_id=group)
                for i,tool in ((panel_a,"chart"),(panel_b,"table"),(engine_panel,"trend_engine"),(foreign_panel,"microscope"))])])
    def login(c,name):
        response=c.post("/api/auth/login",json=dict(username=name,password="ci-fixture-password-123"))
        assert response.status_code==200,response.text
    _exercise_linked_report_midnight_retry()
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        assert c.post(endpoint+"/prepare",json=dict(project_id=project,project_revision=1,project_sha256="0"*64,lab_id=lab,group_id=group,panels=[])).status_code==401
        login(c,"alice")
        a,sa=_save_linked_report(c,"FIXTUREA");b,sb=_save_linked_report(c,"FIXTUREB")
        named=dict(project_id=project,name="Exact linked evidence",revision=0,layout=layout)
        saved=c.post("/api/workspace/labs/projects/save",json=named)
        assert saved.status_code==200,saved.text
        revision=c.post("/api/workspace/labs/projects/revision",json=dict(project_id=project,revision=1))
        assert revision.status_code==200,revision.text
        spec=dict(project_id=project,project_revision=1,project_sha256=revision.json()["evidence_sha256"],
                  lab_id=lab,group_id=group,panels=[dict(panel_id=pid,report_id=r["report_id"],report_sha256=r["evidence_sha256"])
                                               for pid,r in ((panel_a,sa),(panel_b,sb),(engine_panel,sb))])
        # Prevent latest market lookups, even if a future refactor introduces one.
        with patch.object(auth,"_stored_instrument_research",side_effect=AssertionError("latest market substitution")),patch.object(auth,"workspace_research",side_effect=AssertionError("latest research substitution")):
            prepared=c.post(endpoint+"/prepare",json=spec)
            assert prepared.status_code==200,prepared.text
            r=prepared.json();timeline=sorted({x["day"] for x in a["bars"]+b["bars"]})
            assert r["timeline"]==timeline and not r["point_in_time_verified"] and not r["execution_eligible"]
            assert r["panels"][0]["rows"]==a["bars"] and r["panels"][1]["rows"]==b["bars"]
            assert r["prefix_counts"]==[[sum(x["day"]<=day for x in report["bars"]) for report in (a,b,b)] for day in timeline]
            assert any(0 in row for row in r["prefix_counts"]),r["prefix_counts"]
            engine=r["panels"][2]
            assert engine["tool"]=="trend_engine" and engine["engine_frames_sha256"]==canonical(engine["engine_frames"])[1]
            from gb_backend.ai.instrument_research import summarize
            assert engine["engine_frames"][-1]["summary"]["sma20"]==summarize(b["bars"])["sma20"]
            assert engine["engine_frames"][0]["summary"]["sma20"] is None
            assert r["checkpoint_sha256"]==canonical(r["checkpoint"])[1]
            checkpoint=dict(r["checkpoint"],cursor_day=timeline[-1],pins=[timeline[0],timeline[-1]])
            envelope=lambda item,digest=None:canonical(dict(checkpoint=item,checkpoint_sha256=digest or canonical(item)[1]))[0]
            file=envelope(checkpoint)
            corrupt=dict(checkpoint,cursor_day=timeline[0])
            assert c.post(endpoint+"/reopen",json=dict(file=envelope(corrupt,canonical(checkpoint)[1]))).status_code==400
            corrupt=deepcopy(checkpoint);corrupt["panels"][0]["tool_revision"]="forged"
            assert c.post(endpoint+"/reopen",json=dict(file=envelope(corrupt))).status_code==400
            wrong=deepcopy(spec);wrong["panels"][0]["panel_id"]=foreign_panel
            assert c.post(endpoint+"/prepare",json=wrong).status_code==400
            # Exercise real browser controls over the authorized PostgreSQL
            # endpoints. Unrelated normal latest panels are empty synthetic
            # views here; replay requests must never substitute those results.
            acquired_spec=dict(spec,panels=spec["panels"][:2])
            acquired=c.post(endpoint+"/acquired/prepare",json=acquired_spec)
            assert acquired.status_code==200,acquired.text
            ar=acquired.json()
            assert ar["checkpoint"]["mode"]=="retained_acquisition_instants" and not ar["point_in_time_verified"]
            assert ar["timeline"]==sorted({row["available_at"] for p in ar["panels"] for row in p["rows"]})
            assert ar["prefix_counts"]==[[sum(row["available_at"]<=t for row in p["rows"]) for p in ar["panels"]] for t in ar["timeline"]]
            assert all(p["known_acquisition_rows_sha256"]==canonical(p["rows"])[1] for p in ar["panels"])
            acq_checkpoint=dict(ar["checkpoint"],cursor_at=ar["timeline"][-1],pins=[ar["timeline"][0]])
            acq_file=envelope(acq_checkpoint)
            restored_acq=c.post(endpoint+"/acquired/reopen",json=dict(file=acq_file))
            assert restored_acq.status_code==200 and restored_acq.json()["panels"]==ar["panels"]
            from test_linked_replay import exercise_linked_browser
            browser_paths={"/api/workspace/labs/projects","/api/workspace/labs/projects/read",
                           "/api/workspace/labs/projects/revision","/api/workspace/research/library",
                           endpoint+"/prepare",endpoint+"/reopen",endpoint+"/acquired/prepare",endpoint+"/acquired/reopen"}
            def browser_api(path,body):
                if path in browser_paths:
                    response=c.get(path) if body is None else c.post(path,json=body)
                    return response.json()
                if path.endswith("/data"):return dict(kind=body["kind"],results=[],live=False,execution_eligible=False)
                if path.endswith("/evidence"):return dict(items=[],live=False,execution_eligible=False)
                return dict(error="not part of linked replay fixture")
            exercise_linked_browser(browser_api,project,[sa["report_id"],sb["report_id"],sb["report_id"]],r,acquired=ar)
            # Exact previously saved revision is now archived, not the latest.
            edited=c.post("/api/workspace/labs/projects/save",json=dict(named,revision=1,name="Changed latest project"))
            assert edited.status_code==200,edited.text
            assert c.post("/api/auth/logout",json={}).status_code==200
            assert c.post(endpoint+"/reopen",json=dict(file=file)).status_code==401
            login(c,"bob")
            assert c.post(endpoint+"/reopen",json=dict(file=file)).status_code==404
            assert c.post(endpoint+"/prepare",json=spec).status_code==404
            assert c.post(endpoint+"/acquired/prepare",json=acquired_spec).status_code==404
            assert c.post(endpoint+"/acquired/reopen",json=dict(file=acq_file)).status_code==404

            assert c.post("/api/auth/logout",json={}).status_code==200
            login(c,"alice")
            reopened=c.post(endpoint+"/reopen",json=dict(file=file))
            assert reopened.status_code==200,reopened.text
            restored=reopened.json()
            assert restored["checkpoint"]==checkpoint and restored["checkpoint_sha256"]==canonical(checkpoint)[1]
            archived_acquired=c.post(endpoint+"/acquired/reopen",json=dict(file=acq_file))
            assert archived_acquired.status_code==200 and archived_acquired.json()["checkpoint"]==acq_checkpoint

            assert all(restored[k]==r[k] for k in ("timeline","prefix_counts","panels","project_name","lab_name","group_name"))
        assert c.post("/api/auth/logout",json={}).status_code==200
        login(c,"bob")
        _,foreign=_save_linked_report(c,"FIXTUREA")
        assert foreign["report_id"]!=sa["report_id"]
        assert c.post("/api/auth/logout",json={}).status_code==200
        login(c,"alice")
        wrong=deepcopy(spec);wrong["panels"][0].update(report_id=foreign["report_id"],report_sha256=foreign["evidence_sha256"])
        assert c.post(endpoint+"/prepare",json=wrong).status_code==404
        assert c.post("/api/auth/logout",json={}).status_code==200
    with pools["identity"].transaction() as conn:conn.execute(text("DELETE FROM gb_identity.attempts"))
    print("LINKED HISTORICAL REPLAY PASS: staggered immutable own reports, Trend engine prefix, exact archived layout, export/reopen, foreign project/report and tamper refused, no latest research",flush=True)


def exercise_universe_catalog(pool, identity, first, renamed, absent, relisted, digests):
    """Assert point-in-time reads and retained prices from the real market fixture."""
    from gb_backend.database.pg_market import instrument_catalog,instrument_history
    def catalog(day,include=False):
        return {r['instrument_id']:r for r in instrument_catalog(pool,day,include)}
    assert identity not in catalog((date.fromisoformat(first)-timedelta(days=1)).isoformat(),True)
    old=catalog(first)[identity];new=catalog(renamed)[identity]
    assert old['symbol']=='FIXTUREA' and new['symbol']=='FIXTUREA-NEW'
    assert old['active'] and old['absent_from'] is None and old['symbol_valid_to'] is None
    assert old['symbol_source_digest']==digests[0] and new['symbol_source_digest']==digests[1]
    assert old['snapshot_digest']==digests[0] and new['snapshot_digest']==digests[1]
    assert old['metadata_source_digest']==new['metadata_source_digest']==digests[0]
    assert old['paid_up_value']=='5' and old['market_lot']==1 and old['face_value'] is None
    assert identity not in catalog(absent)
    gone=catalog(absent,True)[identity]
    assert not gone['active'] and gone['listing_state']=='inactive_snapshot'
    assert gone['symbol']=='FIXTUREA-NEW' and gone['absent_from']==absent
    assert gone['evidence_digest_from']==digests[0] and gone['evidence_digest_to']==digests[2]
    assert gone['snapshot_digest']==digests[2] and gone['symbol_valid_to']==absent
    current=catalog(relisted)[identity]
    assert current['active'] and current['listed_from']==relisted and current['evidence_digest_from']==digests[3]
    assert current['symbol']=='FIXTUREA-NEW' and current['market_lot']==2
    assert current['metadata_source_digest']==digests[3] and current['face_value'] is None
    history=instrument_history(pool,identity)
    assert history['instrument']['isin']=='INE000A01001'
    intervals=history['listing_intervals'];symbols=history['symbol_history'];metadata=history['exchange_metadata']
    assert [(r['listed_from'],r['absent_from']) for r in intervals]==[(first,absent),(relisted,None)]
    assert [(r['symbol'],r['valid_from'],r['valid_to']) for r in symbols]==[
        ('FIXTUREA',first,renamed),('FIXTUREA-NEW',renamed,absent),('FIXTUREA-NEW',relisted,None)]
    assert [r['source_digest'] for r in metadata]==[digests[0],digests[3]]
    assert [r['trade_day'] for r in history['daily_observations']]==['2026-01-05','2026-01-06']
    assert history['daily_next'] is None
    page=instrument_history(pool,identity,daily_limit=1)
    assert page['daily_next'] is not None
    next_page=instrument_history(pool,identity,daily_limit=1,daily_after=page['daily_next'])
    assert next_page['daily_observations']==history['daily_observations'][1:] and next_page['daily_next'] is None



def exercise_scoped_financial_import(pools):
    """Persist only exact financial scope and verify real archive cutoff and HTTP."""
    from copy import deepcopy
    from gb_backend.database.financial_facts import latest_facts
    from gb_backend.database.pg_market import instrument

    ingest,reader=pools["ingest"],pools["reader"]
    isin="INE777Z01009"
    identity=instrument(isin,"FIN-FIXTURE")
    with ingest.transaction() as c:
        c.execute(text("""INSERT INTO gb_market.instruments
                          (instrument_id,exchange,canonical_key,symbol,isin)
                          VALUES(:instrument_id,:exchange,:canonical_key,:symbol,:isin)"""),identity)

    fact=dict(isin=isin,source="nse",dataset="ownership",metric="promoter_pct",
              period="2025-03-31",published_day="2025-05-02",observed_at="2025-05-01T20:00:00+00:00",
              value="0",unit="percent",version="a"*64)
    approved=dict(version=1,kind="financial",instruments=[isin],start="2025-03-01",
                  end="2025-03-31",observations=[fact])
    wrong=deepcopy(approved)
    wrong["observations"][0]["period"]="2025-04-01"
    duplicated=deepcopy(approved)
    duplicated["observations"].append(dict(fact,observed_at="2025-05-02T01:30:00+05:30"))
    for candidate,reason in ((wrong,"Invalid financial import scope"),(duplicated,"Duplicate financial observation")):
        checksum=report(candidate)["sha256"]
        try:apply_plan(ingest,candidate,checksum)
        except ValueError as exc:assert reason in str(exc),str(exc)
        else:raise AssertionError("Out-of-scope or duplicate financial observation accepted")
        with reader.transaction() as c:
            assert not c.execute(text("SELECT 1 FROM gb_market.import_batches WHERE digest=:d"),{"d":checksum}).scalar()
            assert not c.execute(text("SELECT 1 FROM gb_market.financial_facts WHERE instrument_id=:i"),
                                 {"i":uuid.UUID(identity["instrument_id"])}).scalar()

    checksum=report(approved)["sha256"]
    assert apply_plan(ingest,approved,checksum)["state"]=="imported"
    assert apply_plan(ingest,approved,checksum)["state"]=="already_imported"
    with reader.transaction() as c:
        key=uuid.UUID(identity["instrument_id"])
        assert not latest_facts(c,key,through_day=date(2025,5,1))
        (actual,)=latest_facts(c,key,through_day=date(2025,5,2))
        assert actual["value"]=="0" and actual["published_day"]=="2025-05-02"

    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=reader)
    origin="https://desk.example"
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as c:
        endpoint="/api/workspace/labs/financial-history"
        payload=dict(member=dict(exchange="NSE",symbol=identity["symbol"],weight="1"),through_day="2025-05-02")
        assert c.post(endpoint,json=payload).status_code==401
        assert c.post("/api/auth/login",json=dict(username="alice",password="ci-fixture-password-123")).status_code==200
        response=c.post(endpoint,json=payload)
        assert response.status_code==200,response.text
        measured=response.json()
        assert measured["snapshot_atomic"] and measured["through_day"]=="2025-05-02"
        assert not measured["live"] and not measured["execution_eligible"]
        assert c.post("/api/auth/logout",json={}).status_code==200
    print("SCOPED FINANCIAL IMPORT PASS: hash-bound writes, UTC-equivalent duplicates, IST filing cutoff and atomic HTTP snapshot",flush=True)

def exercise_calendar_chart(pools):
    origin="https://desk.example"
    auth=PgIdentity(pools["identity"],pools["workspace"],market_reader=pools["reader"])
    with TestClient(create_app(None,origin,auth=auth),base_url=origin,headers={"Origin":origin}) as client:
        scope=dict(symbol="PERIODFIXTURE",exchange="BSE",timeframe="monthly",window=20)
        assert client.post("/api/workspace/research",json=scope).status_code==401
        assert client.post("/api/workspace/charts/stress-replay",json=dict(instrument="SEN",day="2024-03-18",source="legacy_gb_spot")).status_code==401
        assert client.post("/api/auth/login",json=dict(username="alice",password="ci-fixture-password-123")).status_code==200
        _exercise_calendar_chart(pools,client)


def _exercise_calendar_chart(pools,client):
    """Real authorized PG/HTTPS reads over controlled calendar/bars, no providers."""
    from gb_backend.database.reference_plans import session_row,calendar_source_review,report
    from gb_backend.database.reference_store import apply_reference
    start,finish=date(2024,2,1),date(2024,4,1)
    days=[start+timedelta(days=i) for i in range((finish-start).days)]
    symbol,ident="PERIODFIXTURE",uuid.uuid4()
    source="https://www.bseindia.com/calendar"
    acquired="2024-04-01T08:00:00+00:00"
    sessions=[]
    ingest=pools["ingest"]
    with ingest.transaction() as c:
        c.execute(text("""INSERT INTO gb_market.instruments(instrument_id,exchange,canonical_key,symbol,isin)
             VALUES(:i,'BSE','BSE:PERIODFIXTURE',:s,'INE123Z01001')"""),dict(i=ident,s=symbol))
        for day in days:
            opened=day.weekday()<5 and day!=date(2024,2,20)
            key=day.isoformat()
            row=session_row("BSE_EQ",key,"open" if opened else "closed",source,
                            [("09:15","15:30",source)] if opened else [])
            row["source_review"]=calendar_source_review(key,dict(fetched_at=acquired,valid_from=start.isoformat(),valid_through=days[-1].isoformat()))
            sessions.append(row)
            if not opened or day==date(2024,3,18):continue
            c.execute(text("""INSERT INTO gb_market.daily_observations(instrument_id,trade_day,provider,observed_at,open,high,low,close,volume)
                 VALUES(:i,:day,'yahoo',:at,100,115,90,110,25)"""),dict(i=ident,day=day,at=acquired))
            c.execute(text("""INSERT INTO gb_market.daily_price_basis(instrument_id,trade_day,provider,observed_at,basis)
                 VALUES(:i,:day,'yahoo',:at,'auto_adjust_false')"""),dict(i=ident,day=day,at=acquired))
    plan=dict(version=1,kind="calendar",source="official_exchange_circular",
              scope=dict(first=start.isoformat(),last=days[-1].isoformat()),observations=sessions)
    assert apply_reference(ingest,plan,report(plan)["sha256"])["state"]=="imported"
    member=dict(exchange="BSE",symbol=symbol)
    history=client.post("/api/workspace/labs/data",json=dict(kind="stock",members=[dict(member,weight="1")],strategy=None))
    assert history.status_code==200,history.text
    chart=history.json()["results"][0]
    assert chart["chart_period_quality"]["daily"]=="stored_observations_only"
    assert [b["period_start"] for b in chart["chart_months"]]==["2024-02-01"]
    feb=chart["chart_months"][0]
    assert feb["period_end"]=="2024-03-01" and feb["day"]=="2024-02-29"
    assert feb["source_bars"]==feb["expected_sessions"]==20 and feb["volume"]=="500"
    assert (feb["open"],feb["high"],feb["low"],feb["close"])==("100.00000000","115.00000000","90.00000000","110.00000000")
    assert chart["chart_period_quality"]["monthly"]["rejected"]==[dict(period_start="2024-03-01",reason="session_observations_mismatch")]
    report=client.post("/api/workspace/research",json=dict(member,timeframe="monthly",window=20))
    assert report.status_code==200,report.text
    monthly=report.json()
    assert monthly["bars"]==chart["chart_months"] and monthly["quality"]["observations"]==1
    assert not monthly["live"] and not monthly["execution_eligible"]
    weekly=client.post("/api/workspace/research",json=dict(member,timeframe="weekly",window=20)).json()
    assert [w["period_start"] for w in weekly["bars"]]==["2024-03-25"]
    assert weekly["period_quality"]["completed"]>len(weekly["bars"]) and weekly["period_quality"]["current_period_excluded"]
    assert len(chart["chart_weeks"])==weekly["period_quality"]["completed"]
    print("CALENDAR CHART PASS: daily observed vs reviewed week/month, leap date, explicit holiday, missing session, same scoped research bars",flush=True)
    from gb_backend.database.pg_index_minutes import research_calendar_periods, EPOCH
    with ingest.transaction() as c:
        sql=text("""INSERT INTO gb_market.index_minute_bars(instrument,source,minute,open,high,low,close,volume)
              SELECT 'SEN',:source,:base+m,100,115,90,110,0 FROM generate_series(555,:last) m""")
        for row in sessions:
            if row["status"]!="open":continue
            key=date.fromisoformat(row["trade_day"])
            base=(key-EPOCH).days*1440
            c.execute(sql,dict(source="legacy_gb_spot",base=base,last=928 if key==date(2024,3,18) else 929))
            if key==date(2024,3,18):
                c.execute(sql,dict(source="upstox_spot",base=base,last=929))
    today=date(2024,4,1)
    reader=pools["reader"]
    monthly=research_calendar_periods(reader,"SEN","monthly",20,today)
    assert monthly["source"]=="legacy_gb_spot" and monthly["chart_periods"]==monthly["bars"]
    assert [b["period_start"] for b in monthly["bars"]]==["2024-02-01"] and monthly["bars"][0]["source_bars"]==20
    assert monthly["period_quality"]["rejected_day_counts"]["minute_grid_incomplete"]==1
    assert monthly["technical"]["bar_count"]==1 and monthly["bars"][0]["fetched_at"] is None
    daily=research_calendar_periods(reader,"SEN","daily",60,today)
    assert all(b["source_bars"]==375 and b["expected_minutes"]==375 and b["fetched_at"] is None for b in daily["chart_periods"])
    assert "2024-03-18" not in [b["day"] for b in daily["chart_periods"]]
    assert daily["bars"][0]["day"]=="2024-03-19" and daily["as_of"]=="2024-03-29"
    route="/api/workspace/research"
    result=client.post(route,json=dict(symbol="SEN",exchange="INDEX",timeframe="monthly",window=20))
    assert result.status_code==200 and not result.json()["live"] and not result.json()["execution_eligible"],result.text
    assert client.post(route,json=dict(symbol="OPT:123",exchange="INDEX",timeframe="monthly",window=20)).status_code==400
    print("INDEX CALENDAR CHART PASS: 375 exact legacy source minutes, no alternate fill, read-only and honest acquisition clock",flush=True)
    stress_route="/api/workspace/charts/stress-replay"
    scope=dict(instrument="SEN",day="2024-03-18",source="legacy_gb_spot")
    legacy=client.post(stress_route,json=scope)
    assert legacy.status_code==200,legacy.text
    a=legacy.json()
    assert a["state"]=="stored_with_gaps" and a["observed_minutes"]==374 and a["missing_minutes"]==1
    assert a["window_counts"]["1"]["critical"]==374 and a["window_counts"]["5"]["unavailable"]==5
    assert a["event_count"]==374 and len(a["events"])==50
    assert a==client.post(stress_route,json=scope).json()
    alternate=client.post(stress_route,json=dict(scope,source="upstox_spot")).json()
    assert alternate["state"]=="stored_complete_grid" and alternate["observed_minutes"]==375 and alternate["missing_minutes"]==0
    assert alternate["evidence_sha256"]!=a["evidence_sha256"] and alternate["calendar_digest"]==a["calendar_digest"]
    assert alternate["coverage_verified"] and not alternate["provider_verified"] and not alternate["execution_eligible"] and not alternate["live_orders_enabled"]
    closed=client.post(stress_route,json=dict(scope,day="2024-02-20")).json()
    assert closed["state"]=="reviewed_closed" and closed["event_count"]==0 and closed["expected_minutes"]==0
    unknown=client.post(stress_route,json=dict(scope,day="2000-01-03")).json()
    assert unknown["state"]=="calendar_unreviewed" and unknown["expected_minutes"] is None
    for invalid_scope in (dict(scope,source="another"),dict(scope,day="2099-01-01"),dict(scope,rows=[])):
        assert client.post(stress_route,json=invalid_scope).status_code==400
    assert client.post(stress_route,json=scope,headers={"Origin":"https://other.example"}).status_code==403
    assert client.post(stress_route,json=scope,headers={"X-GB-Principal":str(uuid.uuid4())}).status_code==409
    print("HISTORICAL STRESS REPLAY PG PASS: exact date/source 374 vs 375, reviewed grid, no fallback, stable digest, closed/unknown calendar, session guards",flush=True)
