import json
from contextlib import nullcontext
from datetime import date, datetime, timezone
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4
from sqlalchemy import text

from gb_backend.database import private_history_evidence as a
from gb_backend.database.continuous_history_plan import ExactSeries, HistoryGap, REGULAR_MINUTES
from gb_backend.database.derivative_plans import epoch_bounds
from gb_backend.database.private_upstox_archive import exact_option_identity, minute_batch, publish
from gb_backend.database.reference_plans import digest, session_row

DAY=date(2025,10,13)
TODAY=date(2025,11,1)
URI="https://www.nseindia.com/market-data/holiday-calendar"


def example():
    cal={(seg,DAY.isoformat()):session_row(seg,DAY.isoformat(),"open",URI,[("09:15","15:30",URI)])
         for seg in ("NSE_EQ","NSE_FNO")}
    contract=exact_option_identity("NSE_FO|12345|30-10-2025","BN","2025-10-30","50000","CE",False,30,"BANKNIFTY")
    schedule={DAY:(ExactSeries(contract["series_id"],date(2025,10,30),"CE"),)}
    source=[[epoch_bounds(DAY,DAY)[0]+m*60,10,12,8,10,0,0] for m in REGULAR_MINUTES]
    entries=[]
    for index,seg in enumerate(("NSE_EQ","NSE_FNO")):
        payload=minute_batch("BN",DAY.isoformat(),cal[(seg,DAY.isoformat())]["evidence_digest"],
                             ((555,930),),source,identity=contract if index else None,today=TODAY)
        entries.append(dict(digest=digest(payload),payload=payload,trade_day=DAY,
                            kind=payload["kind"],series_key=payload["series_key"]))
    return cal,schedule,entries


class PostgreSQLArchiveAdapterFixtures(TestCase):
    def setUp(self):
        self.owner,self.account=uuid4(),uuid4()
        self.revision=2
        self.clock=datetime(2025,10,1,tzinfo=timezone.utc)
        self.market,self.private,self.fresh=Mock(),Mock(),Mock()
        self.reader=Mock(service="reader")
        self.reader.archive_read_snapshot.return_value=nullcontext(self.market)
        self.workspace=Mock(service="workspace")
        self.workspace.archive_read_snapshot.side_effect=[nullcontext(c) for c in (self.private,self.fresh)]
        self.market.exec_driver_sql.return_value.scalar_one.return_value="1:2:"
        self.private.exec_driver_sql.return_value.scalar_one.return_value="1:3:2"
        self.private.execute.return_value.one_or_none.return_value=(self.revision,self.clock)
        self.fresh.execute.return_value.one_or_none.return_value=(self.revision,self.clock)
        self.calendar,self.schedule,rows=example()
        self.read=self.private.execution_options.return_value.execute
        self.read.return_value.mappings.return_value=rows

    def run_proof(self):
        with patch.object(a,"calendar_rows",return_value=self.calendar):
            return a.seal_private_archive(self.reader,self.workspace,self.owner,self.account,self.revision,
                                          "BN",self.schedule,DAY,DAY,TODAY)

    def test_bounded_query_pins_owner_account_family_key_and_clock(self):
        output=self.run_proof()
        self.assertEqual(output.reviewed_open_count,1)
        self.assertEqual(output.verified_pages,1)
        _,params=self.read.call_args.args
        self.assertEqual((params["owner"],params["account"],params["family"]),
                         (self.owner,self.account,"private_provider_exact"))
        self.assertEqual(params["cap"],3)
        self.assertEqual({r["kind"] for r in json.loads(params["requested"])},{"spot","expired_option"})
        self.assertEqual([c.args for c in self.workspace.archive_read_snapshot.call_args_list],[(self.owner,),(self.owner,)])

    def test_missing_private_contract_is_not_filled_from_market(self):
        self.read.return_value.mappings.return_value=example()[2][:1]
        with self.assertRaisesRegex(HistoryGap,"missing owner-private series"):self.run_proof()
        self.market.execute.assert_not_called()

    def test_changed_credential_after_proof_denies_release(self):
        self.fresh.execute.return_value.one_or_none.return_value=(self.revision,datetime.now(timezone.utc))
        with self.assertRaisesRegex(PermissionError,"credential changed"):self.run_proof()


def exercise_private_history_evidence_postgres(pools, owner, account, stranger, binding):
    # Synthetic calendar supplied offline; actual PG role, locks, snapshot,
    # JSON query and archive data paths are exercised by disposable CI.
    cal,schedule,rows=example()
    for row in rows:
        assert publish(pools["workspace"],owner,account,binding,row["payload"],today=TODAY)=="stored"
    with patch.object(a,"calendar_rows",return_value=cal):
        proof=a.seal_private_archive(pools["reader"],pools["workspace"],owner,account,binding[0],
                                    "BN",schedule,DAY,DAY,TODAY)
        assert proof.reviewed_open_count==1 and proof.verified_pages==1
        try:
            a.seal_private_archive(pools["reader"],pools["workspace"],stranger,account,binding[0],
                                   "BN",schedule,DAY,DAY,TODAY)
        except PermissionError:pass
        else:raise AssertionError("stranger could use owner-private archive")
    with pools["workspace"].archive_read_snapshot(owner) as conn:
        assert conn.execute(text("SHOW transaction_read_only")).scalar_one()=="on"
        assert conn.execute(text("SHOW transaction_isolation")).scalar_one()=="repeatable read"
