"""Fake transport verifies futures identity, cadence and exact provider volume."""
from contextlib import nullcontext
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from gb_backend.database import private_upstox_futures as future
import private_upstox_future_intake as cli
from test_private_upstox_archive import DAY, TODAY, SLOT, WITNESS

KEY = "NSE_FO|47983|30-10-2025"
EXPIRY = "2025-10-30"
CODE = "BN"
SYMBOL = "BANKNIFTY 30 OCT 25 FUT"


def row(volume):
    return [datetime.fromtimestamp(SLOT, timezone.utc).isoformat(),10,12,8,10,volume,3]


class FutureTests(TestCase):
    def test_exact_contract_daily_volume_and_no_missing_inference(self):
        proof = future.contract(CODE,KEY,EXPIRY,30,SYMBOL)
        review = (WITNESS,[[555,556]])
        result=cli.as_batch(CODE,DAY,review,proof,[row(0)],today=TODAY)
        self.assertEqual(result["kind"],"expired_future")
        self.assertEqual(future.volume_receipt(result["rows"]),0)
        with self.assertRaisesRegex(ValueError,"volume unavailable"):
            cli.as_batch(CODE,DAY,review,proof,[row(None)],today=TODAY)
        with self.assertRaisesRegex(ValueError,"row count"):
            cli.as_batch(CODE,DAY,(WITNESS,[[555,557]]),proof,[row(100)],today=TODAY)
        with self.assertRaisesRegex(ValueError,"future evidence mismatch"):
            cli.as_batch(CODE,DAY,review,dict(proof,lot_size=31),[row(100)],today=TODAY)

    def test_exact_expired_future_lookup_matches_provider_before_candles(self):
        session=Mock()
        factory=Mock(return_value=nullcontext(session))
        listing=dict(instrument_key=KEY,expiry=EXPIRY,segment="NSE_FO",exchange_token="47983",
                     underlying_key="NSE_INDEX|Nifty Bank",underlying_type="INDEX",
                     instrument_type="FUT",lot_size=30,trading_symbol=SYMBOL)
        ok=lambda data:(200,dict(status="success",data=data))
        profile=ok(dict(user_id="FIXTURE",is_active=True))
        with patch.object(cli.upstox,"get",side_effect=[profile,ok([listing]),ok(dict(candles=[row(234)]))]) as send:
            result,rows=cli.fetch_exact("TEST-TOKEN","FIXTURE",CODE,KEY,EXPIRY,DAY,session_factory=factory)
            self.assertEqual((result["source_key"],rows[0][5]),(KEY,234))
            self.assertIn("/future/contract?",send.call_args_list[1].args[0])
            self.assertIn("/historical-candle/NSE_FO%7C47983%7C30-10-2025/1minute/",send.call_args_list[2].args[0])
            self.assertFalse(session.trust_env)
        listing["underlying_key"]="NSE_INDEX|Nifty 50"
        with patch.object(cli.upstox,"get",side_effect=[profile,ok([listing])]) as send:
            with self.assertRaisesRegex(ValueError,"identity mismatch"):
                cli.fetch_exact("TEST-TOKEN","FIXTURE",CODE,KEY,EXPIRY,DAY,session_factory=factory)
            self.assertEqual(send.call_count,2)

    def test_lost_provider_ownership_never_accesses_history(self):
        session=Mock()
        factory=Mock(return_value=nullcontext(session))
        with patch.object(cli.upstox,"get",return_value=(401,{})) as send:
            with self.assertRaises(cli.RejectedToken):
                cli.fetch_exact("TEST-TOKEN","FIXTURE",CODE,KEY,EXPIRY,DAY,session_factory=factory)
            send.assert_called_once()


class FutureResumeTests(TestCase):
    def test_verified_retained_exact_series_and_conflict_never_relabelled(self):
        owner,account=uuid4(),uuid4()
        binding=(1,datetime.now(timezone.utc))
        conn=Mock()
        pool=Mock(service="workspace")
        pool.workspace.return_value=nullcontext(conn)
        proof=future.contract(CODE,KEY,EXPIRY,30,SYMBOL)
        review=(WITNESS,[[555,556]])
        b=cli.as_batch(CODE,DAY,review,proof,[row(10)],today=TODAY)
        record=dict(digest=cli.digest(b),payload=b)
        conn.execute.return_value.mappings.return_value.all.return_value=[record]
        with patch.object(cli.archive,"selected_account",return_value=binding):
            self.assertEqual(cli.retained_status(pool,owner,account,binding,CODE,DAY,proof,review,today=TODAY),
                             "already_stored")
            self.assertEqual(cli.retained_status(pool,owner,account,binding,CODE,DAY,proof,
                              ("9"*64,review[1]),today=TODAY),"archive_conflict")
            conn.execute.return_value.mappings.return_value.all.return_value=[record,record]
            self.assertEqual(cli.retained_status(pool,owner,account,binding,CODE,DAY,proof,review,today=TODAY),
                             "archive_conflict")
        with patch.object(cli.archive,"selected_account",return_value=(2,binding[1])):
            self.assertEqual(cli.retained_status(pool,owner,account,binding,CODE,DAY,proof,review,today=TODAY),
                             "account_unavailable")

    def test_resume_and_binding_pin_before_any_provider(self):
        owner,account=uuid4(),uuid4()
        binding=(1,datetime.now(timezone.utc))
        proof=future.contract(CODE,KEY,EXPIRY,30,SYMBOL)
        review=(WITNESS,[[555,556]])
        ident=Mock();conn=Mock()
        ident.identity.transaction.return_value=nullcontext(conn)
        conn.execute.return_value.scalar_one_or_none.return_value="owner"
        f=Mock()
        with (patch.object(cli,"_review",return_value=review),
              patch.object(cli,"_binding",return_value=(account,"FIXTURE",binding,"fixture")),
              patch.object(cli.archive,"status",return_value={"coverage_verified":False}),
              patch.object(cli,"retained_status",return_value="already_stored")):
            result=cli.ingest(ident,owner,CODE,DAY,EXPIRY,KEY,today=TODAY,
                pin=(account,binding),expected_review=review,expected_identity=proof,resume=True,fetch=f)
            self.assertEqual(result["state"],"already_stored")
            result=cli.ingest(ident,owner,CODE,DAY,EXPIRY,KEY,today=TODAY,
                pin=(uuid4(),binding),expected_review=review,expected_identity=proof,resume=True,fetch=f)
            self.assertEqual(result["state"],"account_unavailable")
        f.assert_not_called()

    def test_sparse_exact_candles_have_distinct_noncomplete_receipt(self):
        owner,account=uuid4(),uuid4()
        binding=(1,datetime.now(timezone.utc))
        proof=future.contract(CODE,KEY,EXPIRY,30,SYMBOL)
        review=(WITNESS,[[555,557]])
        ident=Mock();conn=Mock()
        ident.identity.transaction.return_value=nullcontext(conn)
        conn.execute.return_value.scalar_one_or_none.return_value="owner"
        with (patch.object(cli,"_review",return_value=review),
              patch.object(cli,"_binding",return_value=(account,"FIXTURE",binding,"fixture")),
              patch.object(cli.archive,"status",return_value={"coverage_verified":False}),
              patch.object(cli.archive,"report_failure",return_value="provider_unavailable"),
              patch.object(cli.archive,"publish") as publish):
            r=cli.ingest(ident,owner,CODE,DAY,EXPIRY,KEY,today=TODAY,
                pin=(account,binding),expected_review=review,expected_identity=proof,
                fetch=lambda *_:(proof,[row(10)]))
            self.assertEqual(r["state"],"incomplete_candles")
            self.assertFalse(r["coverage_verified"])
            publish.assert_not_called()
