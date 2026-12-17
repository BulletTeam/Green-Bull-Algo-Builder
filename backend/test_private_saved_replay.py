"""Authenticated private worker tests; no external provider/production reads."""
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from uuid import UUID

from gb_backend.database import builder_history as bh
from gb_backend.database import continuous_replay_input as cr
from gb_backend.database import private_saved_replay as p
from gb_backend.database.derivative_plans import epoch_bounds
from gb_backend.database.private_upstox_archive import exact_option_identity, legacy_option_identity, minute_batch
from gb_backend.database.reference_plans import digest, session_row
from gb_backend.strategy.pg_strategy_library import _validate
from desk_auth import Denied

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"builder"))
import algo_builder as gb

FIRST=date(2026,10,5)
LAST=date(2026,10,6)
TODAY=date(2026,12,15)
OWNER=UUID(int=1)
OTHER=UUID(int=2)
ACCOUNT=UUID(int=3)
ALT=UUID(int=4)
STRATEGY=UUID(int=5)
UPDATED=datetime(2026,9,9,tzinfo=timezone.utc)
NOTICE="https://nsearchives.nseindia.com/content/circulars/FO_test_fixture.pdf"
SETTINGS={"general":{"tf":1,"win_from":"09:20","win_to":"09:30","sqoff":"09:35",
                     "max_trades":1,"lots":1},"ind":{},
          "cases":[{"trigger":"time","entry_time":"09:20","entry":[],"exit":[]}]}
_,_,REVISION=_validate("fixture","N50",SETTINGS)


def market_day(segment,day,close):
    return session_row(segment,day.isoformat(),"open",NOTICE,[("09:15",close,NOTICE)])


def candles(day,spans,option):
    start,_=epoch_bounds(day,day)
    rows=[]
    for a,b in spans:
        for i in range(a,b):
            v=100+(i-a)*3 if option else 24000
            rows.append((start+i*60,v,v+1,v-1,v,10000,10000))
    return rows


class Result:
    def __init__(self, rows):
        self.rows=rows

    def mappings(self):
        return self

    def first(self):
        return self.rows[0] if self.rows else None

    def one_or_none(self):
        if len(self.rows)>1:
            raise ValueError("unexpected duplicate")
        return self.first()

    def __iter__(self):
        return iter(self.rows)


class Fixture:
    def __init__(self):
        self.account=ACCOUNT
        self.credential_at=UPDATED
        self.market_reader=type("MarketReader",(),{"service":"reader","transaction":lambda _:nullcontext(object())})()
        self.sessions={}
        self.data=[]
        self.reads=[]
        self.force_page_rows=None
        self.principal_override=None
        self.strategy_visible=True
        self.settings=SETTINGS
        self.revision=REVISION
        identity=exact_option_identity("NSE_FO|99990|06-10-2026","N50",LAST.isoformat(),
                                       24000,"CE",False,65,"FIXTURE")
        sid=identity["series_id"]
        pinned=[]
        for day in (FIRST,LAST):
            eq=market_day("NSE_EQ",day,"15:30")
            fo=market_day("NSE_FNO",day,"15:45")
            self.sessions["NSE_EQ",day.isoformat()]=eq
            self.sessions["NSE_FNO",day.isoformat()]=fo
            spot=((555,930),)
            # The exact expiring contract closes earlier than its segment.
            op=((555,945 if day==FIRST else 930),)
            s=minute_batch("N50",day.isoformat(),eq["evidence_digest"],spot,candles(day,spot,False),today=TODAY)
            o=minute_batch("N50",day.isoformat(),fo["evidence_digest"],op,candles(day,op,True),
                           identity=identity,today=TODAY)
            self.data.extend(dict(owner_id=OWNER,account_id=ACCOUNT,instrument="N50",
                trade_day=day,kind=b["kind"],series_key=b["series_key"],digest=digest(b),payload=b)
                for b in (s,o))
            pinned.append(p.AttestedDay(day,eq["evidence_digest"],fo["evidence_digest"],spot,digest(s),
                (p.ContractWindow(sid,op,digest(["official-exact-fixture",day.isoformat(),sid,op]),digest(o)),),
                (LAST,),digest(["reviewed-listing-fixture",day.isoformat(),LAST.isoformat()])))
        self.attestation=p.Attestation(OWNER,ACCOUNT,1,str(STRATEGY),REVISION,"N50",FIRST,LAST,
                     "a"*64,(cr.Contract(sid,LAST,"CE",Decimal("24000"),65),),tuple(pinned))

    @contextmanager
    def workspace(self,token):
        principal=self.principal_override or (OWNER if token=="owner-fixture" else OTHER)
        yield self,principal

    def execution_options(self,**kwargs):
        if kwargs!={"yield_per":8}:
            raise AssertionError("private reader must stream")
        return self

    def execute(self,statement,params):
        sql=str(statement)
        if "strategy_library" in sql:
            if params["u"]!=OWNER or params["sid"]!=STRATEGY or not self.strategy_visible:
                return Result([])
            return Result([dict(strategy_id=STRATEGY,code="fixture",name="fixture",instrument="N50",
                revision_hash=self.revision,is_public=False,visibility_revision=1,settings=self.settings)])
        if "broker_credentials" in sql:
            return Result([(1,self.credential_at)] if params==dict(owner=OWNER,account=self.account) else [])
        if "routing_preferences" in sql:
            return Result([(self.account,1)] if params["owner"]==OWNER else [])
        if "upstox_minute_batches" in sql:
            self.reads.append((sql,params))
            need={(date.fromisoformat(r["trade_day"]),r["kind"],r["series_key"])
                  for r in json.loads(params["requested"])}
            if self.force_page_rows is not None:
                return Result(self.force_page_rows)
            return Result([r for r in self.data if (r["trade_day"],r["kind"],r["series_key"]) in need and
                (r["owner_id"],r["account_id"],r["instrument"])==(params["owner"],params["account"],params["instrument"])])
        raise AssertionError(sql)

    def use_legacy(self):
        attested = []
        new_sid = None
        for day in self.attestation.days:
            opt = day.options[0]
            row = next(r for r in self.data if r["trade_day"] == day.day and r["kind"] == "expired_option")
            # Same provider contract, independently fingerprinted retained slice for each day.
            identity = legacy_option_identity("NSE_FO|99990|06-10-2026","N50",LAST.isoformat(),
                         24000,"CE",0,65,"FIXTURE",digest(["legacy-slice",day.day.isoformat()]))
            new_sid = identity["series_id"]
            values = [tuple(x) for x in row["payload"]["rows"]]
            values[-1] = (*values[-1][:5], None, None)
            b = minute_batch("N50",day.day.isoformat(),day.option_segment_sha256,opt.spans,values,
                             identity=identity,today=TODAY)
            row.update(payload=b,digest=digest(b),series_key=new_sid)
            attested.append(replace(day,options=(replace(opt,series_id=new_sid,batch_sha256=digest(b)),)))
        self.attestation = replace(self.attestation,days=tuple(attested),
             contracts=(replace(self.attestation.contracts[0],series_id=new_sid),),
             option_family="private_legacy_sqlite_paise")

    def use_general(self, **overrides):
        self.settings={**SETTINGS,"general":{**SETTINGS["general"],**overrides}}
        _,_,self.revision=_validate("fixture","N50",self.settings)
        self.attestation=replace(self.attestation,revision_hash=self.revision)

    def run(self,token="owner-fixture",resolver=None,revision=None):
        with patch.object(p,"calendar_rows",return_value=self.sessions):
            return p.run_private_saved_replay(self,token,str(STRATEGY),revision or self.revision,FIRST,LAST,
                        resolve_attestation=resolver or (lambda *_:self.attestation),engine=gb,today=TODAY)

    def raw(self):
        spot,options=[],[]
        for r in self.data:
            is_option=r["kind"]=="expired_option"
            for ts,o,h,l,c,v,oi in r["payload"]["rows"]:
                if is_option:
                    options.append(dict(series_id=r["series_key"],ts=ts,open=o,high=h,low=l,close=c,
                        volume=v,oi=oi,volume_zero_ambiguous=False,oi_zero_ambiguous=False))
                else:
                    day=r["trade_day"]
                    midnight,_=epoch_bounds(day,day)
                    spot.append(dict(minute=gb.day_int(day.isoformat())*1440+(ts-midnight)//60,
                                     open=o,high=h,low=l,close=c,volume=v))
        c=self.attestation.contracts[0]
        return dict(spot=spot,options=options,contracts=[dict(series_id=c.series_id,
                    expiry=c.expiry.isoformat(),option_type=c.right,strike=str(c.strike),lot_size=c.lot)])


class PrivateSavedReplayTests(unittest.TestCase):
    def test_private_entry_point_exact_semantic_parity_and_shorter_contract_close(self):
        f=Fixture()
        actual=f.run()
        sql,params=f.reads[0]
        self.assertIn("b.owner_id=:owner AND b.account_id=:account AND b.instrument=:instrument",sql)
        self.assertEqual((params["owner"],params["account"],params["instrument"]),(OWNER,ACCOUNT,"N50"))
        self.assertFalse(actual["execution_eligible"])
        self.assertFalse(actual["live_orders_enabled"])
        self.assertEqual(actual["snapshot_hash"],REVISION)
        scope=dict(instrument="N50",first=FIRST.isoformat(),last=LAST.isoformat(),
                   spot_source=bh.UPSTOX_SOURCE,option_archive="upstox_option")
        saved=dict(instrument="N50",strategy_id=str(STRATEGY),snapshot_hash=REVISION,settings=SETTINGS)
        fixture=dict(f.raw(),scope=scope)
        with patch.object(bh,"read_dataset",return_value=(fixture,dict(state="stored_history"))):
            expected=bh.run_saved_backtest(None,saved,scope,today=TODAY)
        self.assertEqual(actual["result"],expected["result"])
        self.assertEqual(len(actual["result"]["trades"]),2)
        self.assertEqual(len(f.data[-1]["payload"]["rows"]),375)

    def test_legacy_batch_runs_one_continuous_replay_with_its_own_source(self):
        f=Fixture()
        f.use_legacy()
        r=f.run()
        self.assertTrue(r["backtest_performed"])
        self.assertEqual(r["archive_source"],"private_legacy")
        self.assertEqual(r["dataset"]["option_family"],"private_legacy_sqlite_paise")
        self.assertEqual(r["dataset"]["replay_mode"],"one_continuous_run")
        self.assertEqual(r["dataset"]["reviewed_open_dates"],[FIRST.isoformat(),LAST.isoformat()])
        self.assertFalse(r["live_orders_enabled"])
        self.assertTrue(all(params["option_family"]=="private_legacy_sqlite_paise" for _,params in f.reads))

    def test_legacy_rows_cannot_be_replayed_under_provider_family(self):
        f=Fixture()
        f.use_legacy()
        f.attestation=replace(f.attestation,option_family="private_provider_exact")
        with self.assertRaises(Denied) as exc:
            f.run()
        self.assertEqual(exc.exception.code,"archive_coverage_changed")

    def test_reviewed_uneligible_session_keeps_spot_without_option_bars(self):
        f=Fixture()
        f.use_general(min_dte=0,max_dte=0)
        first,last=f.attestation.days
        f.attestation=replace(f.attestation,days=(replace(first,options=()),last))
        f.data=[r for r in f.data if not (r["trade_day"]==FIRST and r["kind"]=="expired_option")]
        with patch.object(gb,"backtest",wraps=gb.backtest) as engine:
            actual=f.run()
        self.assertEqual(engine.call_count,1)
        self.assertEqual(engine.call_args.args[0].du.tolist(),[gb.day_int(d.isoformat()) for d in (FIRST,LAST)])
        self.assertEqual([t["date"] for t in actual["result"]["trades"]],[LAST.isoformat()])

    def test_missing_listed_eligible_expiry_cannot_substitute_another_contract(self):
        f=Fixture()
        first,last=f.attestation.days
        f.attestation=replace(f.attestation,days=(replace(first,listed_expiries=(FIRST,LAST)),last))
        with patch.object(gb,"backtest") as engine:
            with self.assertRaisesRegex(cr.ReplayInputError,"missing exact strategy expiry archive"):
                f.run()
        self.assertEqual(f.reads,[])
        engine.assert_not_called()

    def test_skip_expiry_day_cannot_switch_to_later_resident_contract(self):
        f=Fixture()
        f.use_general(skip_expiry_day=True)
        first,last=f.attestation.days
        f.attestation=replace(f.attestation,days=(replace(first,listed_expiries=(FIRST,LAST)),last))
        with self.assertRaisesRegex(cr.ReplayInputError,"selection differs from reviewed listing"):
            f.run()
        self.assertEqual(f.reads,[])

    def test_unreviewed_listing_and_iv_missing_warmup_do_not_yield_results(self):
        for invalid in ("no listing evidence","missing IV warmup"):
            with self.subTest(invalid=invalid):
                f=Fixture()
                first,last=f.attestation.days
                if invalid=="no listing evidence":
                    first=replace(first,listing_sha256=None)
                else:
                    f.use_general(max_dte=0,ivp_min=5)
                    first=replace(first,options=())
                f.attestation=replace(f.attestation,days=(first,last))
                with self.assertRaises((Denied,cr.ReplayInputError,ValueError)):
                    f.run()
                self.assertEqual(f.reads,[])

    def test_resolver_cannot_change_saved_strategy_settings(self):
        f=Fixture()
        expected=f.run()["result"]
        def resolve(_owner,_account,_route,saved,first,last):
            self.assertEqual((first,last),(FIRST,LAST))
            saved["settings"]["general"]["lots"]=10
            return f.attestation
        self.assertEqual(f.run(resolver=resolve)["result"],expected)

    def test_wrong_owner_revision_or_account_never_reads_or_executes_replay(self):
        for denied in ("wrong principal","wrong revision","wrong attested account","wrong attested owner"):
            f=Fixture()
            token="other-fixture" if denied=="wrong principal" else "owner-fixture"
            revision="9"*64 if denied=="wrong revision" else REVISION
            if denied=="wrong attested account":
                f.attestation=replace(f.attestation,account=ALT)
            if denied=="wrong attested owner":
                f.attestation=replace(f.attestation,owner=OTHER)
            with self.subTest(denied=denied),patch.object(gb,"backtest") as execution:
                with self.assertRaises(Denied):
                    f.run(token,revision=revision)
                self.assertEqual(f.reads,[])
                execution.assert_not_called()

    def test_gap_changed_archive_or_unattested_contract_never_executes(self):
        for bad in ("missing","foreign owner row","foreign account row","changed payload","segment only",
                    "wrong contract closing time","not attested","unreviewed day"):
            f=Fixture()
            resolver=None
            if bad=="missing":
                f.data.pop()
            elif bad=="foreign owner row":
                f.force_page_rows=[dict(f.data[0],owner_id=OTHER)]
            elif bad=="foreign account row":
                f.force_page_rows=[dict(f.data[0],account_id=ALT)]
            elif bad=="changed payload":
                f.data[-1]["payload"]["rows"][0][-1]+=1
            elif bad in ("segment only","wrong contract closing time"):
                last=f.attestation.days[-1]
                p0=last.options[0]
                changed=replace(p0,exact_clock_sha256=last.option_segment_sha256) if bad=="segment only" else replace(
                    p0,spans=((555,945),))
                f.attestation=replace(f.attestation,days=(f.attestation.days[0],replace(last,options=(changed,))))
            elif bad=="not attested":
                resolver=lambda *_:None
            else:
                del f.sessions["NSE_FNO",LAST.isoformat()]
            with self.subTest(bad=bad),patch.object(gb,"backtest") as execution:
                with self.assertRaises((Denied,ValueError)):
                    f.run(resolver=resolver)
                execution.assert_not_called()

    def test_rechecks_route_revision_and_calendar_before_results_can_leave_worker(self):
        for changed in ("account","credential","strategy","calendar","actor"):
            f=Fixture()
            backtest=gb.backtest
            def execute(*args,**kwargs):
                out=backtest(*args,**kwargs)
                if changed=="account":f.account=ALT
                elif changed=="credential":f.credential_at=UPDATED.replace(day=10)
                elif changed=="strategy":f.strategy_visible=False
                elif changed=="actor":f.principal_override=OTHER
                else:del f.sessions["NSE_FNO",LAST.isoformat()]
                return out
            with self.subTest(changed=changed),patch.object(gb,"backtest",side_effect=execute) as run:
                with self.assertRaises(Denied):
                    f.run()
                self.assertEqual(run.call_count,1)


if __name__=="__main__":
    unittest.main()
