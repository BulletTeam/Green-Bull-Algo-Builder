"""Actual SQLite schema fixtures and provider identity/normalization tests."""
import datetime as dt
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from gb_backend.brokers.dhan import dhan_ingest
from store import SCHEMA,OPT_SCHEMA
from gb_backend.database import derivative_identity as ident,derivative_plans as plans
from gb_backend.database import derivative_quality as quality,derivative_reader as reader
from gb_backend.database.reference_plans import session_row
from gb_backend.database.market_inspector import empty_calendar

FIRST="2026-11-26"
LAST="2026-11-27"
TODAY=dt.date(2026,12,6)
NOW=dt.datetime(2026,12,6,12,tzinfo=dt.timezone.utc)
URL="https://www.nseindia.com/market-data/holiday-calendar"


def wall(day,m):
    return (dt.date.fromisoformat(day)-plans.EPOCH).days*1440+m


def epoch(day,m):
    return plans.wall_timestamp(wall(day,m))[0]


def dhan_spec(endpoint,**fields):
    spec=dict(fields)
    if endpoint=="rollingoption":spec["requiredData"]=list(ident.DHAN_FIELDS)
    raw=json.dumps(spec,sort_keys=True,separators=(",",":"))
    return sha256((endpoint+raw).encode()).hexdigest(),endpoint,raw


def fixture_dhan(path):
    future=dhan_spec("intraday",securityId="101",exchangeSegment="NSE_FNO",instrument="FUTIDX",interval="1",oi=True)
    rolling=dhan_spec("rollingoption",securityId=13,exchangeSegment="NSE_FNO",instrument="OPTIDX",
                      interval="1",expiryFlag="WEEK",expiryCode=1,strike="ATM",drvOptionType="CALL")
    empty=dhan_spec("intraday",securityId="102",exchangeSegment="BSE_FNO",instrument="FUTIDX",interval="1",oi=True)
    with dhan_ingest.connect(path) as c:
        c.executemany("INSERT INTO series VALUES(?,?,?)",[future,rolling,empty])
        data=[]
        for m,v,oi in ((555,0,0),(556,10,15),(558,None,None),(559,20,25)):
            t=epoch(FIRST,m)
            data.append((future[0],t,100,105,95,102,v,None,oi,None,None,t+3600))
        for m,strike,oi in ((555,100,500),(556,105,550)):
            t=epoch(FIRST,m)
            data.append((rolling[0],t,4,6,3,5,100,20,oi,strike,102,t+3600))
        c.executemany("INSERT INTO bars VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",data)
        for key,status,n in ((future[0],"received",4),(rolling[0],"received",2),(empty[0],"empty",0)):
            c.execute("INSERT INTO jobs(series_id,start,end,status,attempts,rows) VALUES(?,?,?,?,?,?)",
                      (key,FIRST,"2026-11-28",status,1,n))
    return dict(future=future[0],rolling=rolling[0],empty=empty[0])


def attach_future_evidence(path):
    spec=dict(securityId="101",exchangeSegment="NSE_FNO",instrument="FUTIDX",interval="1",oi=True)
    evidence=dict(exchange_segment="NSE_FNO",security_id="101",instrument="FUTIDX",
                  underlying_security_id="13",underlying_symbol="NIFTY",symbol="NIFTY FUT",
                  expiry=LAST,lot_size=65,source=dict(kind="local_csv",url=None,sha256="a"*64,
                  observed_at="2026-11-26T02:00:00+00:00"))
    with dhan_ingest.connect(path) as c:
        dhan_ingest.persist_manifest_evidence(c,[dict(endpoint="intraday",spec=spec,start=FIRST,
                    end="2026-11-28",future_contract_evidence=evidence)])
    return evidence


def fixture_options(path,large=False):
    with sqlite3.connect(path) as c:
        for ddl in OPT_SCHEMA:c.execute(ddl)
        c.executemany("INSERT INTO contracts VALUES(?,?,?,?,?,?,?,?,?)",[
            (1,"NSE_FO|101|27-11-2026","N50",LAST,26000,"CE",1,65,"NIFTY 26000 CE"),
            (2,"NSE_FO|102|27-11-2026","N50",LAST,25900,"PE",1,65,"NIFTY 25900 PE")])
        rows=[(1,wall(FIRST,555),10000,10500,9500,10250,0,0),
              (1,wall(FIRST,556),10250,10600,10000,10400,9007199254740993,100),
              (1,wall(FIRST,557),10400,10800,10300,10700,5,120),
              (1,wall(FIRST,559),10700,10900,10500,10800,None,150)]
        if large:
            rows += [(1,wall(FIRST,m),10800,10900,10500,10800,2,150) for m in range(560,930)]
            rows += [(1,wall(LAST,m),10800,10900,10500,10800,2,150) for m in range(555,683)]
        c.executemany("INSERT INTO obars VALUES(?,?,?,?,?,?,?,?)",rows)
        c.execute("INSERT INTO ostate VALUES(1,1,?,?)",(len(rows),"2026-11-28T10:00:00"))
        c.execute("INSERT INTO ostate VALUES(2,0,0,'2026-11-28T10:00:00')")
    return len(rows)


def fixture_futures(path):
    with sqlite3.connect(path) as c:
        for ddl in SCHEMA:c.execute(ddl)
        c.executemany("INSERT INTO fvol VALUES(?,?,?,?)",[
            ("N50",wall(FIRST,555),0,0),("N50",wall(FIRST,556),100,1000),
            ("N50",wall(FIRST,557),None,None)])
        c.execute("INSERT INTO fstate VALUES('N50',?,1,3,'2026-11-28T10:00:00')",(LAST,))


def pages(path,archive,limit=2000):
    out=[];cursor=None
    for _ in range(100):
        p,cursor=plans.read_page(path,archive,FIRST,LAST,cursor,limit,today=TODAY,now=NOW)
        if p is None:
            if cursor is not None:raise AssertionError("invalid terminal page")
            return out
        out.append(p)
    raise AssertionError("archive keyset did not terminate")


class FuturesProxyTests(unittest.TestCase):
    def test_futures_catalog_uses_exact_matching_contract_and_rejects_ambiguity(self):
        import futures
        ex=dt.date(2026,11,26)
        key="NSE_INDEX|Nifty 50"
        right=dict(underlying_key=key,expiry=ex.isoformat(),instrument_type="FUT",
                   segment="NSE_FO",instrument_key="NSE_FO|12345|26-11-2026")
        wrong=dict(right,underlying_key="NSE_INDEX|Nifty Bank",instrument_key="NSE_FO|22345|26-11-2026")
        self.assertEqual(futures.select_expired_contract([wrong,right],key,ex),right["instrument_key"])
        self.assertIsNone(futures.select_expired_contract([wrong],key,ex))
        self.assertIsNone(futures.select_expired_contract(
            [right,dict(right,instrument_key="NSE_FO|32345|26-11-2026")],key,ex))

    def test_futures_candle_keeps_prices_and_unknown_counts(self):
        import futures
        ex=dt.date(2026,11,26)
        candle=["2026-11-26T09:15:00+05:30",100,105,95,102,None,0]
        rows=futures.parse_futures_candles([candle],ex,ex)
        self.assertEqual(rows[0][1:],(100,105,95,102,None,0))
        self.assertEqual(futures.keep_rows([candle])[0][1:],(None,0))
        self.assertEqual(futures.parse_futures_candles(
            [["2026-11-25T09:15:00+05:30",100,105,95,102,1,2]],ex,ex),[])
        with self.assertRaises(ValueError):
            futures.parse_futures_candles([candle, [*candle[:5],2,0]],ex,ex)

    def test_futures_partial_source_does_not_write_proxy_or_report_success(self):
        from unittest.mock import patch, Mock
        import futures
        ex=dt.date(2026,11,26)
        key=futures.INSTR["N50"]["key"]
        contract=dict(underlying_key=key,expiry=ex.isoformat(),instrument_type="FUT",
                      segment="NSE_FO",instrument_key="NSE_FO|12345|26-11-2026")
        with patch.object(futures.upstox,"get_expiries",return_value=[ex]), \
             patch.object(futures.upstox,"get_futures",return_value=(200,[contract])), \
             patch.object(futures.upstox,"fetch_option_1m",return_value=(
                 False,[["2026-11-26T09:15:00+05:30",100,105,95,102,1,2]])), \
             patch.object(futures,"last_complete_day",return_value=ex), \
             patch.object(futures.store,"conn",return_value=Mock()), \
             patch.object(futures.store,"fut_is_done",return_value=False), \
             patch.object(futures.store,"fut_save") as saved:
            self.assertIs(futures.run("N50"),False)
        saved.assert_not_called()


class OptionAcquisitionWiringTests(unittest.TestCase):
    def test_central_spot_does_not_open_empty_local_cache(self):
        from contextlib import nullcontext
        from unittest.mock import Mock, patch
        import options
        pool=Mock()
        c=Mock()
        pool.transaction.return_value=nullcontext(c)
        c.execute.return_value.all.return_value=[(20000,100,120)]
        with patch('equity_ingest.configured_price_runtime',return_value=nullcontext({'pool':pool})), patch.object(options.store,'conn',side_effect=AssertionError('legacy cache opened')):
            self.assertEqual(options.spot_days('N50'),{20000:(100.0,120.0)})
            self.assertEqual(c.execute.call_args.args[1]['s'],'upstox_spot')
            c.execute.return_value.all.return_value=[]
            self.assertEqual(options.spot_days('N50'),{})

    def test_recent_expiries_first_and_partial_is_failure(self):
        import datetime as dt
        from unittest.mock import Mock,patch
        import options
        first=dt.date(2025,10,1)
        second=dt.date(2025,10,8)
        oc=Mock()
        with patch.object(options.upstox,'get_expiries',return_value=[first,second]), patch.object(options,'spot_days',return_value={1:(100,120)}), patch.object(options.store,'opt_conn',return_value=oc), patch.object(options.store,'opt_expiry_complete',return_value=False), patch.object(options,'do_expiry',side_effect=[('partial',2,1),('ok',3,0)]) as work:
            self.assertFalse(options.run('N50'))
            self.assertEqual([c.args[1] for c in work.call_args_list],[second,first])
            oc.close.assert_called_once()

    def test_missing_spot_or_expiry_cannot_exit_success(self):
        import datetime as dt
        from unittest.mock import patch
        import options
        with patch.object(options.upstox,'get_expiries',return_value=[]):
            self.assertFalse(options.run('N50'))
        with patch.object(options.upstox,'get_expiries',return_value=[dt.date(2025,10,1)]), patch.object(options,'spot_days',return_value={}):
            self.assertFalse(options.run('N50'))
        with patch.object(options,'run',return_value=False),patch.object(options.sys,'argv',['options.py','N50']):
            self.assertEqual(options.main(),1)


class IdentityTests(unittest.TestCase):
    def test_dhan_option_master_identity_is_exact_metadata_not_candle_certification(self):
        spec=dict(securityId="70",exchangeSegment="NSE_FNO",instrument="OPTIDX",interval="1")
        evidence=dict(exchange_segment="NSE_FNO",security_id="70",instrument="OPTIDX",
            underlying_security_id="13",underlying_symbol="NIFTY",symbol="NIFTY 24000 CE",
            expiry="2026-12-31",lot_size=65,strike_price="24000",option_type="CE",
            source=dict(kind="local_csv",url=None,sha256="a"*64,observed_at="2026-11-26T02:00:00+00:00"))
        exact,endpoint,raw=dhan_spec('intraday',**spec)
        series=ident.dhan_identity(exact,endpoint,raw)
        result=ident.dhan_contract_master(evidence,source_series=series,now=NOW)
        self.assertEqual((result["source_series_id"],result["expiry"],result["strike"],result["lot_size"]),
                         (series["series_id"],"2026-12-31","24000",65))
        self.assertFalse(result["bars_verified"])
        self.assertFalse(result["order_authority"])
        self.assertIsNone(result["tick_size"])
        revised=dict(evidence,lot_size=75)
        self.assertEqual(ident.dhan_contract_master(revised,now=NOW)["contract_id"],result["contract_id"])
        self.assertNotEqual(ident.dhan_contract_master(revised,now=NOW)["evidence_digest"],result["evidence_digest"])
        with self.assertRaisesRegex(ValueError,"scope"):
            ident.dhan_contract_master(dict(evidence,security_id="71"),source_series=series,now=NOW)

    def test_rolling_candle_cannot_bind_exact_dhan_option_terms(self):
        k,endpoint,raw=dhan_spec('rollingoption',securityId="13",exchangeSegment="NSE_FNO",instrument="OPTIDX",
                 interval="1",expiryFlag="WEEK",expiryCode=1,strike="ATM",drvOptionType="CALL")
        rolling=ident.dhan_identity(k,endpoint,raw)
        evidence=dict(exchange_segment="NSE_FNO",security_id="13",instrument="OPTIDX",
            underlying_security_id="13",underlying_symbol="NIFTY",symbol="NIFTY 24000 CE",
            expiry="2026-12-31",lot_size=65,strike_price="24000",option_type="CE",
            source=dict(kind="local_csv",url=None,sha256="a"*64,observed_at="2026-11-26T02:00:00+00:00"))
        with self.assertRaisesRegex(ValueError,"proxy|rolling"):
            ident.dhan_contract_master(evidence,source_series=rolling,now=NOW)

    def test_dhan_digest_and_role(self):
        raw=dhan_spec("rollingoption",securityId=13,exchangeSegment="NSE_FNO",instrument="OPTIDX",
                      interval="1",expiryFlag="WEEK",expiryCode=1,strike="ATM-3",drvOptionType="PUT")
        i=ident.dhan_identity(*raw)
        self.assertEqual(i["identity_kind"],"rolling_relative")
        self.assertEqual(i["option_type"],"PE")
        self.assertIsNone(i["expiry"]);self.assertIsNone(i["strike"]);self.assertIsNone(i["underlying"])
        self.assertEqual(i,ident.verify_identity(i))
        for altered in (dict(i,expiry=LAST),dict(i,underlying="N50"),dict(i,source_key="a"*64)):
            with self.assertRaises(ValueError):ident.verify_identity(altered)
        with self.assertRaises(ValueError):ident.dhan_identity(raw[0],"intraday",raw[2])

    def test_strict_provider_spec(self):
        base=dict(securityId="101",exchangeSegment="NSE_FNO",instrument="FUTIDX",interval="1",oi=True)
        for changes in (dict(access_token="secret"),dict(securityId="0"),dict(interval="2"),
                        dict(exchangeSegment="NSE_EQ"),dict(oi=1),dict(securityId=True),
                        dict(fromDate=FIRST)):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):ident.dhan_identity(*dhan_spec("intraday",**dict(base,**changes)))
        daily=ident.dhan_identity(*dhan_spec("historical",securityId="13",exchangeSegment="IDX_I",instrument="INDEX",oi=False))
        self.assertEqual(daily["interval_minutes"],0)
        self.assertEqual(daily["identity_kind"],"provider_security")

    def test_option_metadata_and_proxy_separation(self):
        args=["NSE_FO|101|27-11-2026","N50",LAST,26000,"CE",1,65,"NIFTY 26000 CE"]
        option=ident.upstox_option_identity(*args)
        self.assertEqual(option["strike"],"26000.00000000")
        self.assertEqual(option["lot_size"],65)
        self.assertEqual(option,ident.verify_identity(option))
        for offset,v in ((0,"private_token"),(0,"BSE_FO|101"),(1,"FAKE"),(2,"2026-1-2"),
                         (3,0),(4,"CALL"),(5,2),(6,0),(7,"<script>")):
            changed=args[:];changed[offset]=v
            with self.assertRaises(ValueError):ident.upstox_option_identity(*changed)
        proxy=ident.upstox_future_identity("N50")
        self.assertNotEqual(proxy["series_id"],option["series_id"])
        self.assertIsNone(proxy["expiry"])
        self.assertFalse(proxy["metadata"]["prices_retained"])

    def test_exact_decimal_and_bigint(self):
        self.assertEqual(ident.count("9007199254740993"),9007199254740993)
        self.assertEqual(ident.decimal_number("0"),"0.00000000")
        self.assertEqual(ident.decimal_number("-0"),"0.00000000")
        for val in (True,-1,"NaN","Infinity","1.5",2**63):
            with self.assertRaises(ValueError):ident.count(val)
        for val in (True,"NaN","Infinity",-1,"999999999999.999999999"):
            with self.assertRaises(ValueError):ident.decimal_number(val)

    def test_canonical_identity_rejects_boolean_and_float_substitution(self):
        option=ident.upstox_option_identity("NSE_FO|101|27-11-2026","N50",LAST,26000,"CE",1,65,"NIFTY 26000 CE")
        self.assertEqual(ident.verify_identity(option),option)
        for row in (dict(option,interval_minutes=True),dict(option,lot_size=65.0),
                    dict(option,metadata=dict(option["metadata"],identity_certified=0)),
                    dict(option,metadata=dict(option["metadata"],weekly=1))):
            with self.subTest(row=row),self.assertRaises(ValueError):
                ident.verify_identity(row)
        for value in ("1"*1000,object()):
            with self.assertRaises(ValueError):ident.count(value)
            with self.assertRaises(ValueError):ident.decimal_number(value)


class ArchivePlanTests(unittest.TestCase):
    def test_exact_dhan_option_master_terms_flow_through_archive_plan_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'dhan.db'
            fixture_dhan(path)
            evidence=dict(exchange_segment="NSE_FNO",security_id="70",instrument="OPTIDX",
                underlying_security_id="13",underlying_symbol="NIFTY",symbol="NIFTY 24000 CE",
                expiry=LAST,lot_size=65,strike_price="24000",option_type="CE",
                source=dict(kind="local_csv",url=None,sha256="a"*64,observed_at="2026-11-26T02:00:00+00:00"))
            item=dict(endpoint="intraday",spec=dict(securityId="13",exchangeSegment="IDX_I",instrument="INDEX",interval="1"),
                      start=FIRST,option_contract_evidence=[evidence])
            exact,endpoint,raw=dhan_spec('intraday',securityId="70",exchangeSegment="NSE_FNO",instrument="OPTIDX",interval="1",oi=True)
            stamp=epoch(FIRST,555)
            with dhan_ingest.connect(path) as con:
                dhan_ingest.persist_manifest_evidence(con,[item])
                con.execute("INSERT INTO series VALUES(?,?,?)",(exact,endpoint,raw))
                con.execute("INSERT INTO bars VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (exact,stamp,10,12,9,11,2,3,0,24000,None,stamp+60))
            cursor=None;found={}
            for _ in range(8):
                page,cursor=plans.read_page(path,'dhan',FIRST,LAST,cursor,today=TODAY,now=NOW)
                if page is None:break
                found[page['identity']['source_key']]=page
            selected=found[exact]
            scoped=selected["scope"]["option_contract_evidence"]
            self.assertEqual(scoped[0]["evidence"],evidence)
            self.assertEqual(plans.verify_plan(selected,now=NOW,today=TODAY)["observations"],1)
            relative=next(p for p in found.values() if p["identity"]["identity_kind"]=="rolling_relative")
            self.assertNotIn("option_contract_evidence",relative["scope"])
            counterfeit=deepcopy(selected)
            counterfeit["scope"]["option_contract_evidence"][0]["evidence"]["lot_size"]=1
            with self.assertRaisesRegex(ValueError,"digest"):
                plans.verify_plan(counterfeit,now=NOW,today=TODAY)
            mismatch=deepcopy(selected)
            mismatch["observations"][0]["observed_strike"]="24100.00000000"
            with self.assertRaisesRegex(ValueError,"strike"):
                plans.verify_plan(mismatch,now=NOW,today=TODAY)

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()

    def test_dhan_read_only_keyset_and_job_evidence(self):
        path=self.root/"dhan.db";keys=fixture_dhan(path)
        original=path.read_bytes()
        out=pages(path,"dhan",limit=2)
        self.assertEqual(path.read_bytes(),original)
        self.assertEqual(sum(len(p["observations"]) for p in out),6)
        self.assertEqual({p["identity"]["source_key"] for p in out},set(keys.values()))
        for p in out:self.assertEqual(plans.verify_plan(p,now=NOW),plans.report(p))
        future=[p for p in out if p["identity"]["source_key"]==keys["future"]]
        self.assertEqual(len(future),2)
        self.assertEqual(future[0]["observations"][0]["oi"],0)
        self.assertFalse(future[0]["observations"][0]["oi_zero_ambiguous"])
        self.assertIsNone(future[1]["observations"][0]["volume"])
        self.assertEqual(future[0]["jobs"][0]["status"],"received")
        empty=[p for p in out if p["identity"]["source_key"]==keys["empty"]][0]
        self.assertEqual(empty["observations"],[])
        self.assertEqual(empty["jobs"][0]["status"],"empty")

    def test_future_metadata_archive_attachment_and_validation(self):
        path=self.root/"dhan.db";keys=fixture_dhan(path)
        evidence=attach_future_evidence(path)
        future=[p for p in pages(path,"dhan",limit=2) if p["identity"]["source_key"]==keys["future"]]
        self.assertEqual(len(future),2)
        for p in future:
            self.assertEqual(p["scope"]["future_contract_evidence"][0]["evidence"],evidence)
            self.assertEqual(plans.verify_plan(p,now=NOW),plans.report(p))
            self.assertIsNone(p["identity"]["expiry"])  # master acquisition does not rewrite series identity
        bad=deepcopy(future[0])
        bad["scope"]["future_contract_evidence"][0]["evidence"]["lot_size"]=75
        with self.assertRaisesRegex(ValueError,"digest mismatch"):
            plans.verify_plan(bad,now=NOW)
        rolling=next(p for p in pages(path,"dhan") if p["identity"]["source_key"]==keys["rolling"])
        self.assertNotIn("future_contract_evidence",rolling["scope"])
        rolling["scope"]["future_contract_evidence"]=future[0]["scope"]["future_contract_evidence"]
        with self.assertRaises(ValueError):plans.verify_plan(rolling,now=NOW)

    def test_option_paise_ist_and_legacy_zero(self):
        path=self.root/"option.db";fixture_options(path)
        out=pages(path,"upstox_option",limit=2)
        self.assertEqual(len(out),3)
        selected=[p for p in out if p["identity"]["option_type"]=="CE"]
        r=selected[0]["observations"][0]
        self.assertEqual(r["ts"],int(dt.datetime(2026,11,26,3,45,tzinfo=dt.timezone.utc).timestamp()))
        self.assertEqual(r["close"],"102.50000000")
        self.assertEqual(r["revision_epoch"],0)
        self.assertTrue(r["volume_zero_ambiguous"]);self.assertTrue(r["oi_zero_ambiguous"])
        self.assertEqual(selected[0]["observations"][1]["volume"],9007199254740993)
        self.assertEqual(selected[0]["scope"]["legacy_downloader_state"]["downloader_done"],True)
        for p in out:self.assertEqual(plans.verify_plan(p,now=NOW),plans.report(p))
        self.assertEqual([p["identity"]["option_type"] for p in out],["CE","CE","PE"])

    def test_proxy_keeps_no_prices_or_contract(self):
        path=self.root/"future.db";fixture_futures(path)
        p=pages(path,"upstox_future_proxy")[0]
        self.assertIsNone(p["identity"]["expiry"])
        self.assertEqual(p["identity"]["identity_kind"],"continuous_future_proxy")
        for row in p["observations"]:
            self.assertTrue(all(row[k] is None for k in ("open","high","low","close")))
        self.assertTrue(p["observations"][0]["oi_zero_ambiguous"])
        self.assertEqual(p["scope"]["legacy_downloader_state"]["recent_expiry_status"][0]["expiry"],LAST)
        self.assertFalse(p["scope"]["legacy_downloader_state"]["contract_mapping_available"])
        self.assertEqual(plans.verify_plan(p,now=NOW),plans.report(p))

    def test_reject_invalid_acquisition_payload_and_duplicate_rows(self):
        path=self.root/"dhan.db";keys=fixture_dhan(path)
        p=next(p for p in pages(path,"dhan") if p["identity"]["source_key"]==keys["future"])
        for change in (dict(revision_epoch=0),dict(trade_day=LAST),dict(volume_zero_ambiguous=True),
                       dict(high="1.00000000"),dict(ts=p["observations"][0]["ts"]+1)):
            bad=deepcopy(p);bad["observations"][0].update(change)
            with self.subTest(change=change):
                with self.assertRaises(ValueError):plans.verify_plan(bad,now=NOW)
        bad=deepcopy(p);bad["observations"].insert(1,bad["observations"][0])
        with self.assertRaises(ValueError):plans.verify_plan(bad,now=NOW)
        bad=deepcopy(p);bad["jobs"][0]["reported_rows"]+=1
        with self.assertRaises(ValueError):plans.verify_plan(bad,now=NOW)

    def test_reject_wrong_legacy_price_encoding_and_expired_bar(self):
        path=self.root/"option.db";fixture_options(path)
        with sqlite3.connect(path) as c:
            c.execute("UPDATE obars SET t=? WHERE cid=1 AND t=?",(wall(LAST,555),wall(FIRST,555)))
            c.execute("UPDATE contracts SET expiry=? WHERE cid=1",(FIRST,))
        with self.assertRaises(ValueError):pages(path,"upstox_option")
        with sqlite3.connect(path) as c:
            c.execute("ALTER TABLE obars RENAME TO oldbars")
            c.execute("CREATE TABLE obars(cid INTEGER,t INTEGER,o REAL,h REAL,l REAL,c REAL,v INTEGER,oi INTEGER)")
            c.execute("INSERT INTO obars SELECT * FROM oldbars")
        with self.assertRaises(ValueError):pages(path,"upstox_option")

    def test_cursor_and_scope_bounds(self):
        path=self.root/"option.db";fixture_options(path)
        for cursor in (dict(key=1,time=-1),dict(key="1",time=None),dict(key=1,time=0),
                       dict(key=1,time=None,token="secret")):
            with self.assertRaises(ValueError):plans.read_page(path,"upstox_option",FIRST,LAST,cursor,today=TODAY,now=NOW)
        with self.assertRaises(ValueError):plans.read_page(path,"upstox_option",FIRST,TODAY.isoformat(),today=TODAY,now=NOW)
        with self.assertRaises(ValueError):plans.read_page(path,"upstox_option",FIRST,LAST,limit=2001,today=TODAY,now=NOW)
        link=self.root/"alias.db";link.symlink_to(path)
        with self.assertRaises(FileNotFoundError):plans.read_page(link,"upstox_option",FIRST,LAST,today=TODAY,now=NOW)

    def test_reject_legacy_state_injection(self):
        path=self.root/"option.db";fixture_options(path)
        p=pages(path,"upstox_option")[0]
        p["scope"]["legacy_downloader_state"]["access_token"]="secret"
        with self.assertRaises(ValueError):plans.verify_plan(p,now=NOW)

    def test_plan_does_not_confuse_normalized_integers_and_booleans(self):
        path=self.root/"option.db";fixture_options(path)
        original=pages(path,"upstox_option")[0]
        self.assertEqual(plans.verify_plan(original,now=NOW),plans.report(original))
        for key,value in (("version",True),("version",1.0)):
            with self.subTest(value=value),self.assertRaises(ValueError):
                plans.verify_plan(dict(original,**{key:value}),now=NOW)
        for key,value in (("volume",0.0),("oi",0.0),("revision_epoch",0.0),
                          ("volume_zero_ambiguous",1),("oi_zero_ambiguous",1)):
            altered=deepcopy(original);altered["observations"][0][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                plans.verify_plan(altered,now=NOW)
        with self.assertRaises(ValueError):
            plans.verify_plan(original,now=NOW.replace(tzinfo=None))


class OptionStoreTests(unittest.TestCase):
    def setUp(self):
        from gb_backend.brokers.dhan.dhan_manifest import evidence_digest
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        path=Path(self.temp.name)/"exact-options.db"
        self.key,endpoint,raw=dhan_spec("intraday",securityId="70",exchangeSegment="NSE_FNO",
                                         instrument="OPTIDX",interval="1",oi=True)
        old=dict(exchange_segment="NSE_FNO",security_id="70",instrument="OPTIDX",
            underlying_security_id="13",underlying_symbol="NIFTY",symbol="NIFTY 24000 CE",
            expiry=LAST,lot_size=65,strike_price="24000",option_type="CE",
            source=dict(kind="local_csv",url=None,sha256="a"*64,observed_at="2026-11-26T02:00:00+00:00"))
        newer=dict(old,lot_size=75,source=dict(old["source"],sha256="b"*64,
                                             observed_at="2026-11-27T02:00:00+00:00"))
        self.entries=[dict(digest=evidence_digest(v),evidence=v) for v in (old,newer)]
        with dhan_ingest.connect(path) as c:
            spec=dict(securityId="13",exchangeSegment="IDX_I",instrument="INDEX",interval="1")
            dhan_ingest.persist_manifest_evidence(c,[dict(endpoint="intraday",spec=spec,start=FIRST,
                                                           option_contract_evidence=[old,newer])])
            c.execute("INSERT INTO series VALUES(?,?,?)",(self.key,endpoint,raw))
            t=epoch(FIRST,555)
            c.execute("INSERT INTO bars VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      (self.key,t,10,12,9,11,2,3,100,24000,None,t+60))
        cursor=None
        for _ in range(8):
            page,cursor=plans.read_page(path,"dhan",FIRST,LAST,cursor,today=TODAY,now=NOW)
            if page is None:
                self.fail("exact option source not present")
            if page["identity"]["source_key"]==self.key:
                self.plan=page
                break
        else:
            self.fail("exact option source page not found")
        self.series=self.plan["identity"]
        self.assertEqual(self.plan["scope"]["option_contract_evidence"],self.entries)

    def _apply(self, plan, evidence, retained=None, *, expect_error=None):
        from contextlib import nullcontext
        from unittest.mock import Mock,patch
        from gb_backend.database import derivative_store as storage
        retained=retained or self.series
        rows=[dict(series_id=retained["series_id"],source_key=retained["source_key"],
                   metadata=retained["metadata"],evidence=evidence)] if evidence else []
        queries=[]
        def sql(conn,statement,**params):
            self.assertIs(conn,c)
            queries.append((statement,params))
            result=Mock()
            if "SELECT 1 FROM gb_market.derivative_batches" in statement:
                result.scalar.return_value=None
            if "DISTINCT ON" in statement:
                result.mappings.return_value.all.return_value=rows
            if "SELECT count(*)" in statement:
                result.scalar_one.return_value=len(json.loads(params["rows"]))
            return result
        c=object()
        pool=Mock(service="ingest")
        pool.transaction.return_value=nullcontext(c)
        sha=plans.verify_plan(plan,now=NOW,today=TODAY)["sha256"]
        with patch.object(storage,"q",side_effect=sql),patch.object(storage,"datetime") as clock, \
                patch.object(storage,"verify_plan",side_effect=lambda p:plans.verify_plan(p,now=NOW,today=TODAY)):
            clock.now.return_value=NOW
            if expect_error:
                with self.assertRaisesRegex(ValueError,expect_error):
                    storage.apply_plan(pool,plan,sha)
                self.assertFalse(any("INSERT INTO" in statement for statement,_ in queries))
            else:
                self.assertEqual(storage.apply_plan(pool,plan,sha)["state"],"imported")
        return queries

    def test_option_store_cannot_replace_retained_revision(self):
        p=deepcopy(self.plan)
        p["scope"]["option_contract_evidence"]=self.entries[1:]
        self._apply(p,self.entries[:1],expect_error="option contract evidence history is not append-only")

    def test_option_store_rejects_conflicting_alternate_series(self):
        from gb_backend.brokers.dhan.dhan_manifest import evidence_digest
        other=ident.dhan_identity(*dhan_spec("intraday",securityId="70",exchangeSegment="NSE_FNO",
                                            instrument="OPTIDX",interval="5",oi=True))
        conflict=dict(self.entries[0]["evidence"],strike_price="24100")
        self._apply(self.plan,[dict(digest=evidence_digest(conflict),evidence=conflict)],
                    other,expect_error="conflicting retained option contract identity")

    def test_option_store_allows_append_after_lock_and_preserves_receipt(self):
        queries=self._apply(self.plan,self.entries[:1])
        i=next(i for i,(s,_) in enumerate(queries) if "DISTINCT ON" in s)
        self.assertIn("pg_advisory_xact_lock",queries[0][0])
        self.assertIn("LIMIT 65",queries[i][0])
        self.assertEqual(queries[i][1],dict(seg="NSE_FNO",sid="70"))
        insert=next((i,p) for i,(s,p) in enumerate(queries) if "INSERT INTO gb_market.derivative_batches" in s)
        self.assertGreater(insert[0],i)
        self.assertEqual(json.loads(insert[1]["scope"])["option_contract_evidence"],self.entries)


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.calendar={("NSE_FNO",FIRST):session_row("NSE_FNO",FIRST,"open",URL,[("09:15","09:20",URL)]),
                       ("NSE_FNO",LAST):session_row("NSE_FNO",LAST,"closed",URL,[])}
    def tearDown(self):self.temp.cleanup()

    def test_option_nominal_grid_and_oi_pairs(self):
        path=self.root/"option.db";fixture_options(path)
        p=pages(path,"upstox_option")[0]
        r=quality.summarize(p["identity"],[FIRST,LAST],p["observations"],self.calendar)
        d=r["days"][0]
        self.assertEqual(d["grid"]["missing_ranges"],[[558,559]])
        self.assertEqual(d["grid"]["state"],"nominal_grid_difference")
        self.assertEqual(d["volume"]["ambiguous_zero_observations"],1)
        self.assertEqual(d["volume"]["observed_known_sum"],"9007199254740998")
        self.assertIsNone(d["volume"]["all_observed_sum"])
        self.assertEqual(d["oi_changes"]["pairs"],1)
        self.assertEqual(d["oi_changes"]["missing_pairs"],2)
        self.assertEqual(d["oi_changes"]["net_change_units"],"20")
        self.assertEqual(d["prices"]["close"],"108.00000000")
        self.assertEqual(r["days"][1]["grid"]["state"],"closed")
        self.assertFalse(r["coverage_verified"])

    def test_rolling_and_proxy_oi_delta_never_inferred(self):
        path=self.root/"dhan.db";keys=fixture_dhan(path)
        p=next(x for x in pages(path,"dhan") if x["identity"]["source_key"]==keys["rolling"])
        r=quality.summarize_day(p["identity"],FIRST,p["observations"],self.calendar)
        self.assertEqual(r["observed_strikes"],["100.00000000","105.00000000"])
        self.assertEqual(r["iv_raw_min"],"20.00000000")
        self.assertEqual(r["oi_changes"]["state"],"identity_or_interval_unavailable")
        self.assertIsNone(r["oi_changes"]["net_change_units"])
        path=self.root/"future.db";fixture_futures(path)
        p=pages(path,"upstox_future_proxy")[0]
        r=quality.summarize_day(p["identity"],FIRST,p["observations"],self.calendar)
        self.assertIsNone(r["prices"]["open"])
        self.assertEqual(r["oi_changes"]["pairs"],0)
        self.assertEqual(r["oi"]["unknown_observations"],2)

    def test_dhan_known_zero_and_missing_grid(self):
        path=self.root/"dhan.db";keys=fixture_dhan(path)
        p=next(x for x in pages(path,"dhan") if x["identity"]["source_key"]==keys["future"])
        r=quality.summarize_day(p["identity"],FIRST,p["observations"],self.calendar)
        self.assertEqual(r["oi"]["known_zero_observations"],1)
        self.assertEqual(r["oi"]["ambiguous_zero_observations"],0)
        self.assertEqual(r["oi_changes"]["net_change_units"],"15")
        self.assertEqual(r["grid"]["missing_ranges"],[[557,558]])
        unknown=quality.summarize_day(p["identity"],FIRST,p["observations"],{})
        self.assertIsNone(unknown["grid"]["expected_minutes"])
        self.assertIsNone(unknown["grid"]["missing_ranges"])

    def test_quality_rejects_unrequested_days_and_timestamp_mismatches(self):
        path=self.root/"option.db";fixture_options(path)
        p=pages(path,"upstox_option")[0]
        with self.assertRaisesRegex(ValueError,"scope"):
            quality.summarize(p["identity"],[LAST],p["observations"],self.calendar)
        with self.assertRaisesRegex(ValueError,"scope"):
            quality.summarize(p["identity"],[FIRST,FIRST],p["observations"],self.calendar)
        row=dict(p["observations"][0],ts=epoch(LAST,555))
        with self.assertRaisesRegex(ValueError,"timestamp.*day"):
            quality.summarize_day(p["identity"],FIRST,[row],self.calendar)

    def test_partial_prices_are_unknown_and_oi_basis_is_explicit(self):
        path=self.root/"option.db";fixture_options(path)
        p=pages(path,"upstox_option")[0]
        rows=[dict(p["observations"][0],low=None)]
        day=quality.summarize_day(p["identity"],FIRST,rows,self.calendar)
        self.assertIsNone(day["prices"]["close"])
        self.assertEqual(day["prices"]["unknown_observations"],1)
        self.assertEqual(day["oi_changes"]["comparison_basis"],"archived_option_contract")
        self.assertFalse(day["oi_changes"]["contract_certified"])

    def test_reader_option_master_evidence_is_cutoff_scoped_and_not_certified(self):
        from unittest.mock import Mock,patch
        from gb_backend.brokers.dhan.dhan_manifest import evidence_digest
        exact,endpoint,raw=dhan_spec('intraday',securityId="70",exchangeSegment="NSE_FNO",instrument="OPTIDX",interval="1")
        identity=ident.dhan_identity(exact,endpoint,raw)
        evidence=dict(exchange_segment="NSE_FNO",security_id="70",instrument="OPTIDX",
            underlying_security_id="13",underlying_symbol="NIFTY",symbol="NIFTY 24000 CE",
            expiry=LAST,lot_size=65,strike_price="24000",option_type="CE",
            source=dict(kind="local_csv",url=None,sha256="a"*64,observed_at="2026-11-26T02:00:00+00:00"))
        changed=dict(evidence,lot_size=75,source=dict(evidence["source"],sha256="b"*64,
                                                   observed_at="2026-11-27T02:00:00+00:00"))
        rows=[dict(digest=evidence_digest(v),evidence=v) for v in (evidence,changed)]
        conn=Mock()
        with patch.object(reader,"q") as query:
            query.return_value.scalar_one_or_none.return_value=rows
            result=reader._option_evidence(conn,identity,dict(as_of="2026-11-26T12:00:00+00:00"),now=NOW)
            self.assertEqual([e["evidence"]["lot_size"] for e in result["items"]],[65])
            self.assertEqual(result["state"],"provider_master_observed")
            self.assertFalse(result["exchange_verified"])
            self.assertFalse(result["execution_eligible"])
            self.assertIn("LIMIT 1",query.call_args.args[1])
            self.assertEqual(query.call_args.kwargs["sid"],identity["series_id"])
            empty=reader._option_evidence(conn,identity,dict(as_of="2026-11-25T12:00:00+00:00"),now=NOW)
            self.assertEqual(empty["state"],"not_observed_at_cutoff")
            tampered=deepcopy(rows)
            tampered[0]["evidence"]["lot_size"]=1
            query.return_value.scalar_one_or_none.return_value=tampered
            with self.assertRaisesRegex(ValueError,"digest"):
                reader._option_evidence(conn,identity,dict(as_of=None),now=NOW)

    def test_reader_never_looks_up_exact_option_metadata_for_rolling_series(self):
        from unittest.mock import Mock,patch
        k,endpoint,raw=dhan_spec('rollingoption',securityId="13",exchangeSegment="NSE_FNO",instrument="OPTIDX",
                 interval="1",expiryFlag="WEEK",expiryCode=1,strike="ATM",drvOptionType="CALL")
        identity=ident.dhan_identity(k,endpoint,raw)
        with patch.object(reader,"q") as query:
            r=reader._option_evidence(Mock(),identity,dict(as_of=None),now=NOW)
        query.assert_not_called()
        self.assertEqual(r["state"],"not_applicable")
        self.assertFalse(r["exchange_verified"])

    def test_reader_scope_validation_and_legacy_cutoff(self):
        scope=dict(series_id="a"*64,first=FIRST,last=LAST,as_of="2026-11-26T18:00:00+05:30")
        normalized=reader.read_scope(scope,today=TODAY,now=NOW)
        self.assertEqual(normalized["as_of"],"2026-11-26T12:30:00+00:00")
        self.assertEqual(reader.cutoff_epoch(dict(archive="dhan"),normalized),
                         int(dt.datetime(2026,11,26,12,30,tzinfo=dt.timezone.utc).timestamp()))
        with self.assertRaises(ValueError):reader.cutoff_epoch(dict(archive="upstox_option"),normalized)
        for changes in (dict(last="2026-12-04"),dict(as_of="2026-11-26"),dict(as_of="2027-01-01T00:00:00+00:00"),
                        dict(series_id="bad"),dict(owner_id="foreign")):
            with self.assertRaises(ValueError):reader.read_scope(dict(scope,**changes),today=TODAY,now=NOW)
        catalog=dict(archive="dhan",identity_kind=None,underlying=None,instrument_kind=None,expiry=None,security_id="13",after=None)
        self.assertEqual(reader.archive_catalog_scope(catalog),catalog)
        with self.assertRaises(ValueError):reader.archive_catalog_scope(dict(catalog,archive="upstox_option"))
