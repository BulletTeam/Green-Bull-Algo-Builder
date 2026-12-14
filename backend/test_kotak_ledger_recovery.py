"""Fixture-only broker reads for the real owner-scoped Kotak recovery adapter."""
from contextlib import contextmanager
import datetime as dt
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock,Mock,patch
from uuid import UUID

from desk_auth import Denied
from kotak_sessions import COOLDOWN,KotakSessions
from gb_backend.execution.kotak_recovery import recover_saved_kotak_attempt

PG="gb_backend.execution.pg_order_lifecycle."
NATIVE="gb_backend.brokers.common.native_execution.request"
DISPATCH="gb_backend.execution.live_dispatch.dispatch_state"


class KotakLedgerRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.now=dt.datetime(2026,12,9,5,tzinfo=dt.timezone.utc)
        self.owner,self.account,self.run,self.attempt=(UUID(int=i) for i in (1,2,3,4))
        self.timer=0
        pool=KotakSessions(lambda:self.timer)
        self.envelope=b"fixture-envelope"
        pool.put("x"*43,self.account,self.owner,self.envelope,"https://cis.kotaksecurities.com",
                 {"Auth":"fixture-auth","Sid":"fixture-sid"},auto=True,account_verified=True)
        self.timer=COOLDOWN
        self.auth=SimpleNamespace(broker_key=b"fixture-vault",paper_worker_workspace=self.workspace,
                                  kotak_sessions=pool)
        terms=dict(reference="GB0123456789ABCDEF12",symbol="NIFTYTESTCE",exchange="NSE",
            segment="FNO",product="MIS",side="buy",quantity=50,limit_price="100.05",session_day="2026-12-09")
        canonical=dict(exchange="NSE",segment="FNO",underlying_symbol="NIFTY",expiry="2026-12-15",
            strike="25000",option_type="CE",lot_size=50,tick_size="0.05")
        canonical["trading_symbol"]=terms["symbol"]
        self.row=dict(run_id=self.run,account_id=self.account,terms=terms,contract=canonical)
        self.map=dict(canonical,provider="kotak",instrument_key="321",trading_symbol="NATIVE-CE",
            freeze_quantity=1000,tick_size_verified=True,master_day="2026-12-09")
        self.order=dict(GuiOrdId=terms["reference"],exSeg="nse_fo",prod="MIS",prcTp="L",vldt="DAY",
            trnsTp="B",tok="321",trdSym="NATIVE-CE",nOrdNo="OID",ordSt="cancelled",qty=50,fldQty=0,
            prc="100.05",ordDtTm="09-Dec-2026 10:29:30")
        self.session=MagicMock()
        self.session.return_value.__enter__.return_value=SimpleNamespace(trust_env=True)
        self.bind=Mock()
        self.record=Mock(side_effect=lambda *a:dict(version=1,observation=a[-1]))

    @contextmanager
    def workspace(self,owner):
        self.assertEqual(owner,self.owner)
        yield object()

    def query(self,c,sql,**bind):
        self.assertIn("a.provider='kotak'",sql)
        self.assertEqual(bind,{"u":self.owner,"a":self.account})
        return SimpleNamespace(mappings=lambda:SimpleNamespace(first=lambda:
            {"canonical_account_id":"ACCOUNT1","envelope":self.envelope}))

    def invoke(self,dispatch,evidence):
        with patch(PG+"read_live_attempt",return_value=self.row),patch(PG+"read_live_run_state",
                return_value={"pending_bindings":[str(self.attempt)]}),patch(PG+"q",side_effect=self.query),patch(
                PG+"read_observed_order",side_effect=Denied("not_found")),patch(PG+"bind_observed_order",self.bind),patch(
                PG+"record_observed_order",self.record),patch(DISPATCH,return_value=dispatch),patch(
                "requests.Session",self.session),patch(NATIVE,side_effect=evidence) as broker:
            result=recover_saved_kotak_attempt(self.auth,self.owner,self.run,self.attempt,self.map,clock=lambda:self.now)
        return result,broker

    def test_recovers_lost_ack_by_get_only_and_binds_existing_kotak_ledger(self):
        book={"stat":"Ok","data":[self.order]}
        no_trades=dict(stat="Not_Ok",stCode=5203)
        result,broker=self.invoke(dict(state="unknown",acknowledgement=None),[book,no_trades,book])
        self.assertEqual([x.args[1] for x in broker.call_args_list],["GET"]*3)
        self.bind.assert_called_once()
        self.assertEqual(self.bind.call_args.kwargs,{"expected_provider":"kotak"})
        self.assertEqual(self.bind.call_args.args[-1]["order_id"],"OID")
        self.assertEqual(result["observation"]["account_id"],str(self.account))
        self.assertEqual(result["observation"]["state"],"cancelled")
        self.assertFalse(result["live_orders_enabled"])
        self.assertFalse(result["execution_eligible"])

    def test_never_recovers_unclaimed_attempt_or_wrong_ack_order(self):
        with self.assertRaisesRegex(Denied,"kotak_attempt_not_dispatched"):
            self.invoke(dict(state="not_claimed",acknowledgement=None),[])
        ack={"reference":self.row["terms"]["reference"],"order_id":"DIFFERENT"}
        with self.assertRaisesRegex(Denied,"kotak_native_order_id_mismatch"):
            self.invoke(dict(state="acknowledged",acknowledgement=ack),[{"stat":"Ok","data":[self.order]}])
        self.bind.assert_not_called()
        self.record.assert_not_called()

    def test_rotation_during_broker_read_never_commits(self):
        responses=iter([{"stat":"Ok","data":[self.order]},{"stat":"Not_Ok","stCode":5203},
                        {"stat":"Ok","data":[self.order]}])
        def rotate(*a,**kw):
            self.envelope=b"rotated-envelope"
            return next(responses)
        with self.assertRaisesRegex(Denied,"kotak_kotak_account_identity_unverified"):
            self.invoke(dict(state="unknown",acknowledgement=None),rotate)
        self.bind.assert_not_called()
        self.record.assert_not_called()
