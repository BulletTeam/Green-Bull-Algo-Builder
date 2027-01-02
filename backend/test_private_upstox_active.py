"""Exact active contract normalization, no provider traffic or real data."""
from datetime import datetime,timezone,timedelta
from hashlib import sha256
from io import StringIO
from unittest import TestCase
import copy
import gzip
import json

from gb_backend.database import private_upstox_active as active
from gb_backend.database.reference_plans import session_row,digest

DAY="2025-01-01"
NOW=datetime(2025,1,2,6,tzinfo=timezone.utc)
MODIFIED="2025-01-01T23:52:40+00:00"
ACQUIRED="2025-01-02T01:00:00+00:00"
RECEIVED="2025-01-02T01:03:00+00:00"
URL="https://www.nseindia.com/market-data/holiday-calendar"

def bod_row(kind="FUT"):
    expiry_ms=int(datetime(2025,1,25,18,29,59,tzinfo=timezone.utc).timestamp()*1000)
    return dict(instrument_key="NSE_FO|990001",exchange_token="990001",underlying_key="NSE_INDEX|Nifty 50",
        underlying_type="INDEX",underlying_symbol="NIFTY",instrument_type=kind,segment="NSE_FO",exchange="NSE",
        expiry=expiry_ms,lot_size=65,trading_symbol="NIFTY FIXTURE "+kind,weekly=False,
        strike_price=0.0 if kind=="FUT" else 25000.0)

def proof(kind="FUT",*,row=None,extra=None):
    row=row if row is not None else bod_row(kind)
    raw=gzip.compress(json.dumps([row,*(extra or [])],allow_nan=False).encode(),mtime=0)
    return active.contract_from_bod("N50","NSE_FO|990001",raw,sha256(raw).hexdigest(),url=active.BOD["NSE_FNO"],
        last_modified_at=MODIFIED,acquired_at=ACQUIRED,now=NOW)

def review():
    row=session_row("NSE_FNO",DAY,"open",URL,[("09:15","15:45",URL)])
    return dict(row,batch_digest="1"*64,source_review=dict(fetched_at="2024-12-31T09:00:00+00:00",valid_from=DAY,valid_through=DAY))

def candles(close=100):
    first=datetime.fromisoformat(DAY+"T09:15:00+05:30")
    result=[]
    for n in reversed(range(390)):
        result.append([(first+timedelta(minutes=n)).isoformat(),100,102,99,close if n==389 else 101,0 if n==389 else 20,15 if n==389 else 14])
    return result

def batch(kind="FUT",*,rows=None,contract=None,calendar=None,close=100,received=RECEIVED,url=None):
    p=contract or proof(kind);r=review() if calendar is None else calendar
    raw=json.dumps(dict(status="success",data=dict(candles=candles(close) if rows is None else rows))).encode()
    return active.batch_from_response(p,DAY,r,raw,sha256(raw).hexdigest(),
        request_url=url or active.history_url(p["identity"],DAY),received_at=received,now=NOW)

class ActiveTests(TestCase):
    def test_exact_active_futures_and_options_namespace(self):
        f=proof();p=proof("CE")
        self.assertEqual(f["identity"]["kind"],"active_future")
        self.assertEqual(f["identity"]["expiry"],"2025-01-25")
        self.assertEqual(p["identity"]["kind"],"active_option")
        self.assertEqual(p["identity"]["strike"],"25000.00000000")
        self.assertEqual(f["identity"]["series_key"],digest([active.SOURCE,"NSE_FO|990001","2025-01-25"]))
        self.assertEqual(active.history_url(f["identity"],DAY),"https://api.upstox.com/v3/historical-candle/NSE_FO%7C990001/minutes/1/"+DAY+"/"+DAY)
        for change in (dict(exchange_token="999999"),dict(underlying_key="NSE_INDEX|Nifty Bank"),
                       dict(underlying_type="EQUITY"),dict(segment="BSE_FO"),dict(weekly="false"),
                       dict(expiry="2025-01-25"),dict(instrument_key="NSE_FO|990001|27-02-2025")):
            with self.assertRaises(ValueError):proof(row=dict(bod_row(),**change))
        with self.assertRaises(ValueError):proof(extra=[bod_row()])
        with self.assertRaises(ValueError):proof("CE",row=dict(bod_row("CE"),strike_price=None))
        altered=copy.deepcopy(f);altered["row"]["lot_size"]=1
        with self.assertRaises(ValueError):active.verify_contract(altered,now=NOW)

    def test_full_grid_sorted_real_volume_oi_and_receipt(self):
        f=batch();self.assertEqual(len(f["rows"]),390);self.assertEqual(f["rows"][0][-2:],[20,14]);self.assertEqual(f["rows"][-1][-2:],[0,15])
        self.assertFalse(f["live"]);self.assertFalse(f["execution_eligible"])
        self.assertFalse(f["listing_date_verified"]);self.assertFalse(f["whole_history_complete"])
        self.assertEqual(active.verify_batch(f,review(),now=NOW),f)
        later=batch(received="2025-01-02T01:04:00+00:00")
        self.assertEqual(f["content_sha256"],later["content_sha256"]);self.assertNotEqual(f["evidence_sha256"],later["evidence_sha256"])
        self.assertNotEqual(f["content_sha256"],batch(close=99)["content_sha256"])
        changed=copy.deepcopy(f);changed["rows"][0][-2]=500
        with self.assertRaises(ValueError):active.verify_batch(changed,review(),now=NOW)

    def test_missing_duplicate_outside_and_unknown_never_publish(self):
        rows=candles()
        for bad in (rows[:-1],[rows[1],*rows[1:]],[[DAY+"T09:14:00+05:30",*rows[0][1:]],*rows[1:]],
                    [[DAY+"T15:44:00",*rows[0][1:]],*rows[1:]],[[*rows[0][:-2],None,15],*rows[1:]],
                    [[*rows[0][:-1],None],*rows[1:]],[[DAY+"T15:44:00+05:30",100,99,102,100,10,1],*rows[1:]]):
            with self.subTest(bad=bad),self.assertRaises(ValueError):batch(rows=bad)
        with self.assertRaises(ValueError):batch(calendar=dict(review(),status="unknown"))
        with self.assertRaises(ValueError):batch(calendar=dict(review(),evidence_digest="2"*64))
        with self.assertRaises(ValueError):batch(url="https://api.upstox.com/v3/historical-candle/NSE_FO%7C1/minutes/1/"+DAY+"/"+DAY)
        with self.assertRaises(ValueError):batch(received="2025-01-01T18:00:00+00:00")
        stale=copy.deepcopy(proof());stale["last_modified_at"]="2024-12-29T01:00:00+00:00"
        with self.assertRaises(ValueError):active.verify_contract(stale,now=NOW)

    def test_migration_private_immutable_and_no_expired_table_edit(self):
        from alembic import command
        from pg_migrate import config_for
        out=StringIO();command.upgrade(config_for("core",output=out),"core_115:core_116",sql=True)
        sql=out.getvalue()
        self.assertIn("CREATE TABLE gb_private.upstox_active_minute_batches",sql)
        self.assertIn("FORCE ROW LEVEL SECURITY",sql)
        self.assertIn("GRANT SELECT,INSERT ON gb_private.upstox_active_minute_batches TO gb_core_runtime",sql)
        self.assertNotIn("GRANT UPDATE",sql);self.assertNotIn("ALTER TABLE gb_private.upstox_minute_batches",sql)

def exercise_active_archive(pools,owner,stranger):
    """Actual disposable PostgreSQL, account binding and separate immutable RLS."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from gb_backend.database.reference_store import apply_reference
    from gb_backend.database.reference_plans import report
    from gb_backend.database.private_upstox_archive import selected_account
    from gb_backend.database import private_upstox_archive as expired
    row=review();row.pop("batch_digest")
    plan=dict(version=1,kind="calendar",source="official_exchange_circular",
        scope=dict(first=DAY,last=DAY),observations=[row])
    applied=apply_reference(pools["ingest"],plan,report(plan)["sha256"])
    assert applied["state"] in ("imported","already_imported")
    reader,w=pools["reader"],pools["workspace"]
    reviewed=active.reviewed_day(reader,"N50",DAY)
    assert reviewed["spans"]==[[555,945]] and reviewed["source_review"]
    with w.workspace(owner) as c:
        account=c.execute(text("""SELECT account_id FROM gb_private.broker_accounts
            WHERE owner_id=:u AND canonical_account_id='FIXTUREPRIVATEUPX'"""),dict(u=owner)).scalar_one()
        c.execute(text("""UPDATE gb_private.routing_preferences SET data_mode='own',data_account_id=:a,revision=revision+1
            WHERE owner_id=:u"""),dict(u=owner,a=account))
        binding=selected_account(c,owner,account)
        before=c.execute(text("SELECT count(*) FROM gb_private.upstox_minute_batches")).scalar_one()
    assert binding is not None
    value=batch(calendar=reviewed)
    key=value["identity"]["series_key"]
    assert active.publish(w,reader,owner,account,(binding[0]-1,binding[1]),value,now=NOW)=="account_unavailable"
    assert active.publish(w,reader,owner,account,binding,value,now=NOW)=="stored"
    assert active.publish(w,reader,owner,account,binding,batch(calendar=reviewed,received="2025-01-02T01:04:00+00:00"),now=NOW)=="already_stored"
    assert active.publish(w,reader,owner,account,binding,batch(calendar=reviewed,close=99),now=NOW)=="archive_conflict"
    assert active.publish(w,reader,owner,account,binding,batch("PE",calendar=reviewed),now=NOW)=="archive_conflict"
    assert active.read_batch(w,reader,owner,account,"N50",DAY,"active_future",key,now=NOW)==value
    assert active.read_batch(w,reader,stranger,account,"N50",DAY,"active_future",key,now=NOW) is None
    with w.workspace(stranger) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.upstox_active_minute_batches")).scalar_one()==0
    for statement in ("UPDATE gb_private.upstox_active_minute_batches SET payload=payload",
                      "DELETE FROM gb_private.upstox_active_minute_batches"):
        try:
            with w.workspace(owner) as c:c.execute(text(statement))
        except DBAPIError:pass
        else:raise AssertionError("immutable active archive mutation accepted")
    with w.workspace(owner) as c:
        assert c.execute(text("SELECT count(*) FROM gb_private.upstox_minute_batches")).scalar_one()==before
        c.execute(text("""UPDATE gb_private.routing_preferences SET data_mode='central_groww',data_account_id=NULL,
            revision=revision+1 WHERE owner_id=:u"""),dict(u=owner))
    assert active.read_batch(w,reader,owner,account,"N50",DAY,"active_future",key,now=NOW) is None
    assert expired.status(w,owner,account)["state"]=="account_unavailable"
    print("ACTIVE HISTORICAL ARCHIVE PG PASS: synthetic Jan1 390-minute exact active key, owner binding, RLS, immutable dedup/conflict; expired archive untouched",flush=True)
